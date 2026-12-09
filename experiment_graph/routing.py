"""routing: pick who plays each role in the next graph run.

Only the implementer is chosen from results, and the only result it learns from is
the gate's code-made ``gate_result`` over the runs it planned (``metrics.planned_runs``):
a planned run that never finished is a failure, ablation runs are left out, and an
agent's verdict never counts. Candidates with no planned runs are tried first, in
config order; after that, a seeded Thompson-sampling draw from Beta(1 + passes,
1 + failures) picks one, so the same records and seed give the same plan.

The verifier is never learned: it is the first configured verifier whose vendor
differs from the chosen implementer's, and routing refuses if there is none unless
``allow_same_vendor`` is set. The coordinator, proposer and finisher are fixed by the
config. ``record`` writes each plan to a ``routing`` table in runs.db, with the reason
for every choice and the ablation arm (empty for a normal run).

Config: ``experiments/routing.toml`` (``load_config``).
"""

from __future__ import annotations

import random
import sqlite3
import time
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .metrics import MetricsError, connect, planned_runs

ROLES = ("coordinator", "proposer", "implementer", "verifier", "finisher")
FIXED = ("coordinator", "proposer", "finisher")
_KEYS = {"routing", "implementer", "verifier", "fixed"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS routing(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL, role TEXT NOT NULL, vendor TEXT NOT NULL, model TEXT NOT NULL,
  arm TEXT NOT NULL, reason TEXT NOT NULL, ts REAL NOT NULL);
"""


class RoutingError(Exception):
    """The routing config or history can't give a plan; the message names the fix."""


@dataclass(frozen=True)
class Candidate:
    vendor: str
    model: str


@dataclass(frozen=True)
class Config:
    implementers: tuple[Candidate, ...]
    verifiers: tuple[Candidate, ...]
    fixed: dict[str, Candidate] = field(hash=False)
    allow_same_vendor: bool = False


@dataclass(frozen=True)
class Choice:
    vendor: str
    model: str
    reason: str


@dataclass(frozen=True)
class Plan:
    roles: dict[str, Choice] = field(hash=False)
    seed: int = 0
    arm: str = ""


def _candidate(where: str, raw: Any) -> Candidate:
    if not isinstance(raw, dict):
        raise RoutingError(f"{where} must be a table with 'vendor' and 'model'")
    for key in ("vendor", "model"):
        if key not in raw:
            raise RoutingError(f"{where} needs '{key}'")
        if not isinstance(raw[key], str) or not raw[key].strip():
            raise RoutingError(f"{where} '{key}' must be a non-empty string")
    if extra := sorted(set(raw) - {"vendor", "model"}):
        raise RoutingError(f"{where} has unknown key(s) {extra}")
    return Candidate(raw["vendor"].strip(), raw["model"].strip())


def same_vendor(a: str, b: str) -> bool:
    """Vendors compare case- and space-insensitively ("Anthropic " is "anthropic"), so a
    spelling difference can't make a same-vendor verifier look independent."""
    return a.strip().casefold() == b.strip().casefold()


def _candidates(data: dict[str, Any], role: str) -> tuple[Candidate, ...]:
    raw = data.get(role)
    if not isinstance(raw, list) or not raw:
        raise RoutingError(f"routing config needs at least one [[{role}]] candidate")
    out = tuple(_candidate(f"{role}[{i}]", c) for i, c in enumerate(raw))
    keys = [(c.vendor.casefold(), c.model) for c in out]
    if dupes := sorted(
        {f"{c.vendor}/{c.model}" for c, k in zip(out, keys, strict=True) if keys.count(k) > 1}
    ):
        raise RoutingError(f"[[{role}]] lists {dupes} more than once: list each candidate once")
    return out


def load_config(path: Path) -> Config:
    """Read and validate a routing config; every problem names the key to fix."""
    if not path.is_file():
        raise RoutingError(f"{path} not found: copy experiments/routing.toml from the template")
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        raise RoutingError(f"{path} is empty: it needs [[implementer]], [[verifier]] and [fixed]")
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as err:
        raise RoutingError(f"{path} can't be parsed as TOML: {err}") from err
    if extra := sorted(set(data) - _KEYS):
        raise RoutingError(f"{path}: unknown key {extra[0]!r} (expected {sorted(_KEYS)})")
    settings = data.get("routing", {})
    if not isinstance(settings, dict) or set(settings) - {"allow_same_vendor"}:
        raise RoutingError(f"{path}: [routing] takes only allow_same_vendor")
    allow = settings.get("allow_same_vendor", False)
    if not isinstance(allow, bool):
        raise RoutingError(f"{path}: allow_same_vendor must be true or false")
    fixed_raw = data.get("fixed")
    if not isinstance(fixed_raw, dict):
        raise RoutingError(f"{path}: [fixed] needs {list(FIXED)}")
    fixed = {}
    for role in FIXED:
        if role not in fixed_raw:
            raise RoutingError(f"{path}: fixed needs '{role}'")
        fixed[role] = _candidate(f"fixed.{role}", fixed_raw[role])
    if extra := sorted(set(fixed_raw) - set(FIXED)):
        raise RoutingError(f"{path}: fixed has unknown role(s) {extra}; roles are {list(FIXED)}")
    return Config(_candidates(data, "implementer"), _candidates(data, "verifier"), fixed, allow)


def outside_work_trees(runs_db: Path) -> Path:
    """Refuse a routing registry inside any git work tree.

    Implementers work in git worktrees. A runs.db under a work tree (`data/runs.db` in
    the checkout, or anywhere in a worktree) is a file an agent could reach and write
    its own reward into, so routing reads and writes only a registry outside them.
    """
    path = runs_db.resolve()
    for parent in path.parents:
        if (parent / ".git").exists():
            raise RoutingError(
                f"{runs_db}: the routing registry is inside the git work tree {parent}, where"
                " an implementer's worktree could reach it and write its own reward. Keep it"
                " outside any git work tree, e.g. ~/.local/state/<project>/runs.db"
            )
    return path


def rewards(runs_db: Path) -> dict[tuple[str, str], tuple[int, int]]:
    """(passes, failures) per implementer (vendor, model), over the runs routing planned.

    The implementer is the one the plan chose, not what a runner reported. A planned
    run that never finished (budget spent, a dead letter, the watchdog) is a failure.
    Ablation runs are left out: a component was switched off, so they don't say how
    good the implementer is. A plan recorded before any run record lands still counts
    (as unfinished). No history yet (no file, no routing table) gives no rewards rather
    than an error; an unreadable file is an error. A registry inside a git work tree is
    refused (`outside_work_trees`).
    """
    outside_work_trees(runs_db)
    if not runs_db.exists():
        return {}
    try:
        db = connect(runs_db, require_records=False)
    except MetricsError as err:
        raise RoutingError(str(err)) from err
    try:
        planned = planned_runs(db)
    except MetricsError as err:
        raise RoutingError(str(err)) from err
    finally:
        db.close()
    out: dict[tuple[str, str], tuple[int, int]] = {}
    for run in planned or []:
        if run.arm:
            continue
        passes, fails = out.get(run.implementer, (0, 0))
        out[run.implementer] = (passes + run.passed, fails + (not run.passed))
    return out


def _implementer(config: Config, runs_db: Path, rng: random.Random, seed: int) -> Choice:
    history = rewards(runs_db)
    for c in config.implementers:
        if (c.vendor, c.model) not in history:
            return Choice(c.vendor, c.model, "untried: no planned runs yet")
    draws = []
    for c in config.implementers:
        passes, fails = history[(c.vendor, c.model)]
        draws.append((rng.betavariate(1 + passes, 1 + fails), c, passes, passes + fails))
    best = max(draws, key=lambda d: d[0])  # max keeps the first of equal draws: config order
    shown = ", ".join(f"{c.vendor}/{c.model} {p}/{n} draw={d:.3f}" for d, c, p, n in draws)
    return Choice(best[1].vendor, best[1].model, f"thompson seed={seed}: {shown}")


def _verifier(config: Config, implementer: Choice) -> Choice:
    for c in config.verifiers:
        if not same_vendor(c.vendor, implementer.vendor):
            return Choice(
                c.vendor,
                c.model,
                f"first configured verifier with a vendor other than {implementer.vendor}",
            )
    if config.allow_same_vendor:
        c = config.verifiers[0]
        return Choice(c.vendor, c.model, "same vendor as the implementer: allow_same_vendor")
    raise RoutingError(
        f"no verifier candidate has a vendor other than the implementer's ({implementer.vendor});"
        " add one to [[verifier]], or set allow_same_vendor = true under [routing] to accept"
        " a same-vendor verifier knowingly"
    )


def plan(config: Config, runs_db: Path, seed: int, arm: str = "") -> Plan:
    rng = random.Random(seed)
    implementer = _implementer(config, runs_db, rng, seed)
    roles = {
        **{r: Choice(c.vendor, c.model, "fixed by config") for r, c in config.fixed.items()},
        "implementer": implementer,
        "verifier": _verifier(config, implementer),
    }
    return Plan({r: roles[r] for r in ROLES}, seed, arm)


def record(runs_db: Path, run_id: str, plan: Plan) -> None:
    """Write one routing row per role for this run."""
    if not run_id:
        raise RoutingError("record needs the run_id the plan was used for")
    outside_work_trees(runs_db)
    runs_db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(runs_db, timeout=30) as db:
        db.executescript(SCHEMA)
        if db.execute("SELECT 1 FROM routing WHERE run_id = ?", (run_id,)).fetchone():
            raise RoutingError(
                f"run {run_id} already has a routing plan: each run gets one plan and one arm"
            )
        now = time.time()
        db.executemany(
            "INSERT INTO routing(run_id, role, vendor, model, arm, reason, ts)"
            " VALUES(?, ?, ?, ?, ?, ?, ?)",
            [
                (run_id, r, c.vendor, c.model, plan.arm, c.reason, now)
                for r, c in plan.roles.items()
            ],
        )
    db.close()


def factory(plan: Plan, runner_for: Callable[[Choice, str, str], Any]) -> Callable[[str, str], Any]:
    """The `make(agent, permission)` that `graph.build` takes, from a plan.

    `runner_for(choice, agent, permission)` turns a choice into a runner; routing
    itself starts nothing.
    """

    def make(agent: str, permission: str) -> Any:
        if agent not in plan.roles:
            raise RoutingError(f"the plan has no runner for {agent!r}; roles are {list(ROLES)}")
        return runner_for(plan.roles[agent], agent, permission)

    return make
