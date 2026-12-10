"""routing: who plays each role in a graph run, and proposals to change it.

Nothing here changes a run on its own. ``plan`` draws the implementer from the shares
in ``experiments/routing.toml`` with a seeded draw (the same config and seed give the
same plan) and never reads results; ``graph.build`` doesn't call it, so routing changes
no run until a launcher a human writes calls ``plan``, ``record`` and ``factory``.

Results only ever feed ``propose``, which writes a proposal-only OpenSpec change for a
human: it moves at most ``max_shift`` of share from the worst implementer to the best,
never below ``exploration_floor``, and proposes nothing until every implementer has
``min_runs`` counted runs. It never edits ``routing.toml``.

The results it reads are only the gates' signed ledger rows (``registry.read_ledger``),
attributed to the implementer the plan chose; a run record, the registry's
``experiments`` table and any agent's verdict never count. ``outcome`` gives the rule
for each stage a run stopped at; only implementer-stage outcomes count against the
implementer. Ablation runs are left out.

The verifier is never learned: it is the first configured verifier whose vendor
differs from the chosen implementer's, and routing refuses if there is none unless
``allow_same_vendor`` is set. The coordinator, proposer and finisher are fixed by the
config. ``record`` writes each plan to a ``routing`` table in runs.db with the seed,
the code SHA, the config's digest, the reason for every choice and the ablation arm,
and only for a run the orchestrator's store has.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
import random
import re
import sqlite3
import sys
import time
import tomllib
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .metrics import MetricsError, connect, planned_runs
from .reflect import new_change
from .registry import LedgerError, Registry, Signed, read_ledger, work_tree_of

ROLES = ("coordinator", "proposer", "implementer", "verifier", "finisher")
FIXED = ("coordinator", "proposer", "finisher")
_KEYS = {"routing", "implementer", "verifier", "fixed"}
_SETTINGS = {"allow_same_vendor", "exploration_floor", "min_runs", "max_shift"}
SHA = re.compile(r"[0-9a-f]{40}")

SCHEMA = """
CREATE TABLE IF NOT EXISTS routing(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL, role TEXT NOT NULL, vendor TEXT NOT NULL, model TEXT NOT NULL,
  arm TEXT NOT NULL, reason TEXT NOT NULL, seed INTEGER NOT NULL, code_sha TEXT NOT NULL,
  config_digest TEXT NOT NULL, ts REAL NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS routing_one_plan ON routing(run_id, role);
"""
COLUMNS = ("seed", "code_sha", "config_digest")  # added by batch 5; older tables lack them


class RoutingError(Exception):
    """The routing config or history can't give a plan; the message names the fix."""


@dataclass(frozen=True)
class Candidate:
    vendor: str
    model: str


@dataclass(frozen=True)
class Bounds:
    """How far one proposal may move routing (design: routing is proposed, not applied)."""

    exploration_floor: float  # no implementer's share goes below this
    min_runs: int  # counted runs every implementer needs before any shift is proposed
    max_shift: float  # most share one proposal moves


@dataclass(frozen=True)
class Config:
    implementers: tuple[Candidate, ...]
    verifiers: tuple[Candidate, ...]
    fixed: dict[str, Candidate] = field(hash=False)
    allow_same_vendor: bool = False
    shares: tuple[float, ...] = ()  # one per implementer, summing to 1
    bounds: Bounds = Bounds(0.0, 1, 1.0)
    digest: str = ""  # sha256 of the parsed config: which routing table a plan came from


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
    config_digest: str = ""


def _candidate(where: str, raw: Any, extra_keys: Iterable[str] = ()) -> Candidate:
    if not isinstance(raw, dict):
        raise RoutingError(f"{where} must be a table with 'vendor' and 'model'")
    for key in ("vendor", "model"):
        if key not in raw:
            raise RoutingError(f"{where} needs '{key}'")
        if not isinstance(raw[key], str) or not raw[key].strip():
            raise RoutingError(f"{where} '{key}' must be a non-empty string")
    if extra := sorted(set(raw) - {"vendor", "model", *extra_keys}):
        raise RoutingError(f"{where} has unknown key(s) {extra}")
    return Candidate(raw["vendor"].strip(), raw["model"].strip())


def _number(where: str, value: Any, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise RoutingError(f"{where} must be a number")
    if not low <= value <= high:
        raise RoutingError(f"{where} is {value}; it must be between {low} and {high}")
    return float(value)


def _bounds(path: Path, settings: dict[str, Any], n: int) -> Bounds:
    for key in ("exploration_floor", "min_runs", "max_shift"):
        if key not in settings:
            raise RoutingError(
                f"{path}: [routing] needs {key}: the bounds on how far a proposal may move"
                " routing are part of the config (see the template)"
            )
    floor = _number(f"{path}: exploration_floor", settings["exploration_floor"], 0.0, 1.0 / n)
    runs = settings["min_runs"]
    if isinstance(runs, bool) or not isinstance(runs, int) or runs < 1:
        raise RoutingError(f"{path}: min_runs must be a whole number of at least 1")
    shift = _number(f"{path}: max_shift", settings["max_shift"], 0.0, 1.0)
    if shift == 0.0:
        raise RoutingError(f"{path}: max_shift is 0, so no proposal could move anything")
    return Bounds(floor, runs, shift)


def _shares(path: Path, raw: list[Any], floor: float) -> tuple[float, ...]:
    shares = []
    for i, c in enumerate(raw):
        if "share" not in c:
            raise RoutingError(f"{path}: implementer[{i}] needs 'share' (its chance of a run)")
        shares.append(_number(f"{path}: implementer[{i}] share", c["share"], 0.0, 1.0))
    if abs(sum(shares) - 1.0) > 1e-9:
        raise RoutingError(f"{path}: implementer shares add up to {sum(shares)}; they must be 1")
    if low := [i for i, s in enumerate(shares) if s < floor]:
        raise RoutingError(
            f"{path}: implementer{low} share is below exploration_floor {floor}: every"
            " implementer keeps at least the floor so it is still tried"
        )
    return tuple(shares)


def same_vendor(a: str, b: str) -> bool:
    """Vendors compare case- and space-insensitively ("Anthropic " is "anthropic"), so a
    spelling difference can't make a same-vendor verifier look independent."""
    return a.strip().casefold() == b.strip().casefold()


def _candidates(data: dict[str, Any], role: str) -> tuple[Candidate, ...]:
    raw = data.get(role)
    if not isinstance(raw, list) or not raw:
        raise RoutingError(f"routing config needs at least one [[{role}]] candidate")
    extra = ("share",) if role == "implementer" else ()
    out = tuple(_candidate(f"{role}[{i}]", c, extra) for i, c in enumerate(raw))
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
    if not isinstance(settings, dict) or set(settings) - _SETTINGS:
        raise RoutingError(f"{path}: [routing] takes only {sorted(_SETTINGS)}")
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
    implementers = _candidates(data, "implementer")
    bounds = _bounds(path, settings, len(implementers))
    shares = _shares(path, data["implementer"], bounds.exploration_floor)
    canon = json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)
    return Config(
        implementers,
        _candidates(data, "verifier"),
        fixed,
        allow,
        shares,
        bounds,
        hashlib.sha256(canon.encode("utf-8")).hexdigest(),
    )


def outside_work_trees(runs_db: Path) -> Path:
    """Refuse a routing registry inside any git work tree.

    Implementers work in git worktrees. A runs.db under a work tree (`data/runs.db` in
    the checkout, or anywhere in a worktree) is a file an agent could reach and write
    its own reward into, so routing reads and writes only a registry outside them.
    """
    if (tree := work_tree_of(runs_db)) is not None:
        raise RoutingError(
            f"{runs_db}: the routing registry is inside the git work tree {tree}, where"
            " an implementer's worktree could reach it and write its own reward. Keep it"
            " outside any git work tree, e.g. ~/.local/state/<project>/runs.db"
        )
    return runs_db.resolve()


def outcome(events: list[Signed]) -> str | None:
    """How one run counts for its implementer, from its signed ledger rows in order.

    Nothing counts until the run's signed ``end`` marker (the finisher signs it, with the
    number of the run's stage rows before it) is its last stage row and counts them all: a run still
    computing, or one whose tail was cut, counts neither way (codex round 2, rows 2, 4).
    Then the latest decisive row wins, in order (row 3: a reworked handoff whose job
    fails after an earlier gate pass is a failure):

    - ``gate``: ``pass`` or ``fail``; ``inconclusive`` doesn't count;
    - ``job`` failed, or a ``handoff`` was refused: a failure;
    - a new accepted handoff or a passing job reopens the run: it counts only if a later
      gate decides it;
    - approved, and the implementer never handed anything off: a failure.
    """
    events = [e for e in events if e.event != "plan"]  # the plan may be signed any time
    if not events or events[-1].event != "end":
        return None
    if events[-1].detail.get("rows") != len(events) - 1:
        return None
    state: str | None = None
    approved = handed = False
    for e in events[:-1]:
        result = e.detail.get("result")
        if e.event == "approved":
            approved = True
        elif e.event == "handoff":
            handed = True
            state = "fail" if result == "refused" else None
        elif e.event == "job":
            state = "fail" if result == "fail" else None
        elif e.event == "gate":
            state = result if result in ("pass", "fail") else None
    if approved and not handed:
        return "fail"
    return state


def signed_plan(events: list[Signed]) -> dict[str, Any] | None:
    """The plan the ledger signed for this run (`record`): implementer, arm, seed."""
    plans = [e.detail for e in events if e.event == "plan"]
    return plans[0] if len(plans) == 1 else None


def signed_runs(runs_db: Path, key_file: Path) -> dict[str, list[Signed]]:
    """The verified ledger rows of each run (`registry.read_ledger`), by run id."""
    try:
        rows = read_ledger(runs_db, key_file)
    except LedgerError as err:
        raise RoutingError(str(err)) from err
    out: dict[str, list[Signed]] = {}
    for r in rows:
        out.setdefault(r.run_id, []).append(r)
    return out


def signed_arm(events: list[Signed]) -> str | None:
    """The arm the gates were built with, as the proposer gate signed it at approval."""
    arms = [e.detail.get("arm") for e in events if e.event == "approved"]
    return str(arms[-1]) if arms else None


def rewards(runs_db: Path, key_file: Path) -> dict[tuple[str, str], tuple[int, int]]:
    """(passes, failures) per implementer (vendor, model), over the normal runs the ledger
    signed a plan for, from signed ledger rows only (`outcome`).

    The runs, and each run's implementer, come from the signed plan, never from the
    unsigned routing table: deleting or editing its rows moves no credit and hides no
    failure. Ablation runs are left out, and so is a run whose signed arm isn't its
    planned arm. No history yet (no file) gives no rewards rather than an error; an
    unreadable file, or a ledger that fails its integrity check, is an error. A registry
    inside a git work tree is refused (`outside_work_trees`).
    """
    outside_work_trees(runs_db)
    if not runs_db.exists():
        return {}
    try:
        db = connect(runs_db, require_records=False)
    except MetricsError as err:
        raise RoutingError(str(err)) from err
    try:
        planned_runs(db)  # a routing table that plans a run twice is refused
    except MetricsError as err:
        raise RoutingError(str(err)) from err
    finally:
        db.close()
    signed = signed_runs(runs_db, key_file)
    out: dict[tuple[str, str], tuple[int, int]] = {}
    for events in signed.values():
        plan = signed_plan(events)
        if plan is None or plan.get("arm") or signed_arm(events) not in (None, ""):
            continue  # no signed plan, or an ablation run
        result = outcome(events)
        if result is None:
            continue
        who = (str(plan.get("vendor")), str(plan.get("model")))
        passes, fails = out.get(who, (0, 0))
        out[who] = (passes + (result == "pass"), fails + (result == "fail"))
    return out


def _implementer(config: Config, rng: random.Random, seed: int) -> Choice:
    draw = rng.random()
    total = 0.0
    chosen = config.implementers[-1]
    for c, share in zip(config.implementers, config.shares, strict=True):
        total += share
        if draw < total:
            chosen = c
            break
    shown = ", ".join(
        f"{c.vendor}/{c.model} {s:.2f}"
        for c, s in zip(config.implementers, config.shares, strict=True)
    )
    return Choice(chosen.vendor, chosen.model, f"seed={seed} draw={draw:.3f} from shares {shown}")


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


def plan(config: Config, seed: int, arm: str = "") -> Plan:
    """The roles for one run: a seeded draw from the configured shares, results unread."""
    implementer = _implementer(config, random.Random(seed), seed)
    roles = {
        **{r: Choice(c.vendor, c.model, "fixed by config") for r, c in config.fixed.items()},
        "implementer": implementer,
        "verifier": _verifier(config, implementer),
    }
    return Plan({r: roles[r] for r in ROLES}, seed, arm, config.digest)


def _run_exists(mailbox: Path, run_id: str) -> bool:
    if not mailbox.is_file():
        raise RoutingError(f"{mailbox} not found: pass the orchestrator's store (its db_path)")
    try:
        db = sqlite3.connect(f"file:{mailbox.as_posix()}?mode=ro", uri=True)
        try:
            row = db.execute("SELECT 1 FROM runs WHERE id = ?", (run_id,)).fetchone()
        finally:
            db.close()
    except sqlite3.DatabaseError as err:
        raise RoutingError(f"{mailbox} isn't an orchestrator store: {err}") from err
    return row is not None


def record(
    runs_db: Path, run_id: str, plan: Plan, *, code_sha: str, mailbox: Path, key_file: Path
) -> None:
    """Write one routing row per role for this run, with its seed, code SHA and config
    digest, and sign the implementer, arm and seed into the ledger (`key_file`): rewards
    and ablation read only the signed copy. The run must exist in the orchestrator's
    store (`mailbox`, the db_path the Orchestrator was given): a plan for a run that
    never started is refused. One plan per run is a uniqueness constraint."""
    if not run_id:
        raise RoutingError("record needs the run_id the plan was used for")
    if not SHA.fullmatch(code_sha):
        raise RoutingError(f"code_sha {code_sha!r} must be the 40-hex commit the run starts from")
    if not plan.config_digest:
        raise RoutingError("the plan has no config digest: make it with routing.plan")
    outside_work_trees(runs_db)
    if not _run_exists(mailbox, run_id):
        raise RoutingError(
            f"run {run_id} isn't in the orchestrator's store {mailbox}: record a plan only"
            " for a run id Orchestrator.start_run returned"
        )
    try:
        ledger = Registry(runs_db, key_file=key_file)
    except LedgerError as err:
        raise RoutingError(str(err)) from err
    runs_db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(runs_db, timeout=30) as db:
        db.executescript(SCHEMA)
        db.execute("BEGIN IMMEDIATE")
        have = {r[1] for r in db.execute("PRAGMA table_info(routing)")}
        if missing := [c for c in COLUMNS if c not in have]:
            raise RoutingError(
                f"{runs_db}: its routing table predates the {missing} column(s): move this"
                " runs.db aside and start a new one, so every plan has its seed and code SHA"
            )
        if db.execute("SELECT 1 FROM routing WHERE run_id = ?", (run_id,)).fetchone():
            raise RoutingError(
                f"run {run_id} already has a routing plan: each run gets one plan and one arm"
            )
        now = time.time()
        db.executemany(
            "INSERT INTO routing(run_id, role, vendor, model, arm, reason, seed, code_sha,"
            " config_digest, ts) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (run_id, r, c.vendor, c.model, plan.arm, c.reason, plan.seed, code_sha,
                 plan.config_digest, now)
                for r, c in plan.roles.items()
            ],
        )  # fmt: skip
    db.close()
    implementer = plan.roles["implementer"]
    if not ledger.sign(
        run_id, "plan", vendor=implementer.vendor, model=implementer.model, arm=plan.arm,
        seed=plan.seed, code_sha=code_sha, config_digest=plan.config_digest,
    ):  # fmt: skip
        raise RoutingError(f"run {run_id}: the plan couldn't be signed into {runs_db}'s ledger")


@dataclass(frozen=True)
class Proposal:
    message: str
    path: Path | None
    shares: tuple[float, ...] | None = None  # the proposed shares, in config order


def _proposal_text(
    config: Config, counts: list[tuple[int, int]], new: tuple[float, ...], date: str
) -> str:
    rows = [
        "| Implementer | Counted runs | Passes | Pass rate | Share now | Proposed share |",
        "|---|---|---|---|---|---|",
    ]
    for c, (p, f), old, share in zip(config.implementers, counts, config.shares, new, strict=True):
        rate = f"{p / (p + f):.2f}"
        rows.append(f"| {c.vendor}/{c.model} | {p + f} | {p} | {rate} | {old:.3f} | {share:.3f} |")
    toml = []
    for c, share in zip(config.implementers, new, strict=True):
        toml += ["[[implementer]]", f'vendor = "{c.vendor}"', f'model = "{c.model}"']
        toml += [f"share = {share!r}", ""]  # full precision: the loader needs a sum of 1
    return "\n".join(
        [
            f"# Routing {date}",
            "",
            "Written by `experiment_graph.routing.propose` from the gates' signed ledger rows",
            "(only implementer-stage outcomes; ablation runs left out). It only proposes:",
            "`experiments/routing.toml` is unchanged until a human edits it.",
            "",
            "## Why",
            "",
            *rows,
            "",
            f"Bounds from the config: at most {config.bounds.max_shift} of share moves per",
            f"proposal, no share below {config.bounds.exploration_floor}, and at least",
            f"{config.bounds.min_runs} counted runs per implementer first. One change per",
            "proposal: share moves from the lowest pass rate to the highest only. These are",
            "counts, with no significance claim.",
            "",
            "## What Changes",
            "",
            "If a human agrees, set these shares in `experiments/routing.toml`:",
            "",
            "```toml",
            *toml,
            "```",
            "",
        ]
    )


def propose(
    repo: Path, runs_db: Path, key_file: Path, config_path: Path, *, date: str | None = None
) -> Proposal:
    """Propose one bounded change of implementer shares, or say why not; never apply it."""
    config = load_config(config_path)
    history = rewards(runs_db, key_file)
    keys = [(c.vendor, c.model) for c in config.implementers]
    counts = [history.get(k, (0, 0)) for k in keys]
    if short := [
        f"{v}/{m} has {p + f}" for (v, m), (p, f) in zip(keys, counts, strict=True)
        if p + f < config.bounds.min_runs
    ]:  # fmt: skip
        return Proposal(
            f"not enough counted runs to propose (min_runs {config.bounds.min_runs}):"
            f" {'; '.join(short)}",
            None,
        )
    if len(keys) < 2:
        return Proposal("one implementer: nothing to shift", None)
    rates = [p / (p + f) for p, f in counts]
    best = max(range(len(rates)), key=lambda i: (rates[i], -i))
    worst = min(range(len(rates)), key=lambda i: (rates[i], -i))
    if rates[best] == rates[worst]:
        return Proposal("every implementer has the same pass rate: nothing to propose", None)
    room = config.shares[worst] - config.bounds.exploration_floor
    shift = min(config.bounds.max_shift, room)
    if shift <= 1e-12:
        return Proposal(
            f"{keys[worst][0]}/{keys[worst][1]} is already at the exploration floor:"
            " nothing to propose",
            None,
        )
    new = list(config.shares)
    new[worst] -= shift
    new[best] += shift
    date = date or datetime.date.today().isoformat()
    path = new_change(repo, "routing", date, _proposal_text(config, counts, tuple(new), date))
    return Proposal(f"proposed {path}", path, tuple(new))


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m experiment_graph.routing",
        description="Propose (never apply) one bounded change of implementer shares.",
    )
    parser.add_argument("--runs", required=True, type=Path, help="the graph's runs.db")
    parser.add_argument("--key", required=True, type=Path, help="the ledger key file")
    parser.add_argument("--config", default=Path("experiments/routing.toml"), type=Path)
    parser.add_argument("--repo", default=Path("."), type=Path)
    args = parser.parse_args(argv)
    try:
        result = propose(args.repo, args.runs, args.key, args.config)
    except (RoutingError, FileNotFoundError) as err:
        print(f"routing: {err}", file=sys.stderr)
        return 1
    print(result.message)
    return 0


if __name__ == "__main__":
    sys.exit(main())
