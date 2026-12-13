"""Write a runs.db like the experiment graph's, through agentgraph's own RunRecords.

Each `FakeRun` becomes the run records a scripted graph run writes (one ok call per
node), so a schema change upstream breaks these tests at re-vendor rather than
letting hand-written SQL drift from it. `test_fixture_matches_a_real_graph_run`
checks the shape against a real scripted run.

With a ledger key it also signs the stage rows the gates would sign
(`registry.Registry.sign`), up to the stage the run stopped at; routing and ablation
read only those. `tests/graph/test_ledger.py` checks the gates sign the same events.
"""

from __future__ import annotations

import itertools
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agentgraph.core.records import RunRecords
from agentgraph.core.store import Store

from experiment_graph.registry import Registry

_ids = itertools.count(1)


@dataclass(frozen=True)
class FakeRun:
    implementer: tuple[str, str] = ("v-impl", "m-impl")  # vendor, model
    gate: str | None = "pass"  # the gate's result; None: the verifier was never reached
    # The verifier record's gate_result when agentgraph rewrites it: at 56005bb no gate is
    # on upstream's isolated list, so a real run's "pass" is recorded as
    # "inconclusive (gate not isolated)". None: recorded as `gate`.
    recorded_gate: str | None = None
    agent_verdict: str = "pass"  # what the verifier agent said
    finished: bool = True
    mean_improvement: float = 0.3
    tokens: int = 100
    refusals: int = 0  # invalid_action calls by the implementer before its ok call
    verifier_outcome: str = "ok"  # how the verifier call ended (a rejected call keeps its fields)
    run_id: str = ""
    seed: int = 0  # the routing plan's seed (ablation pairs runs by seed and implementer)
    # How far the signed ledger goes: "proposer" (nothing signed), "implementer" (approved
    # only), "refused" (handoff refused), "job" (verify failed on the code), "verifier"
    # (job passed, no gate) or "gate". Empty: "gate" when `gate` is set, else "verifier".
    stage: str = ""
    signed_arm: str | None = None  # the arm the gates sign; None: the planned arm
    ended: bool = True  # the finisher signed the run's end marker

    @property
    def signed_stage(self) -> str:
        return self.stage or ("gate" if self.gate is not None else "verifier")


def key_file(tmp: Path) -> Path:
    """A ledger key outside any work tree (pytest's tmp dirs are)."""
    path = tmp / "keys" / "ledger.key"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_bytes(b"t" * 32)
    return path


def _sign(registry: Registry, run_id: str, run: FakeRun, arm: str) -> None:
    stage = run.signed_stage
    if stage == "proposer":
        return
    registry.sign(run_id, "approved", arm=arm if run.signed_arm is None else run.signed_arm,
                  digest="d" * 64)  # fmt: skip
    if stage == "implementer":
        return
    if stage == "refused":
        registry.sign(run_id, "handoff", result="refused", reason="changes protected paths")
        return
    registry.sign(run_id, "handoff", result="accepted", sha="c" * 40)
    if stage == "job":
        registry.sign(run_id, "job", result="fail", reason="FAIL: verify train failed")
        return
    registry.sign(run_id, "job", result="pass")
    if stage == "gate":
        registry.sign(run_id, "gate", result=run.gate, code_sha="c" * 40,
                      mean_improvement=run.mean_improvement)  # fmt: skip


def write_runs(
    path: Path, runs: Iterable[FakeRun], key: Path | None = None, arm: str = "", end: bool = True
) -> list[str]:
    records = RunRecords(str(path))
    registry = Registry(path, key_file=key)
    ids = []
    try:
        for run in runs:
            run_id = run.run_id or f"run{next(_ids):04d}"
            ids.append(run_id)
            _sign(registry, run_id, run, arm)
            if end and run.ended:
                registry.sign(run_id, "end")

            def call(
                agent: str,
                outcome: str = "ok",
                meta: dict[str, Any] | None = None,
                run_id: str = run_id,
            ) -> None:
                records.append(
                    run_id=run_id,
                    agent=agent,
                    attempt=1,
                    runner="scripted",
                    outcome=outcome,
                    wall_seconds=1.0,
                    meta={"vendor": f"v-{agent}", "model": "scripted", **(meta or {})},
                )

            call("coordinator")
            call("proposer")
            call("proposer")
            vendor, model = run.implementer
            impl: dict[str, Any] = {
                "vendor": vendor,
                "model": model,
                "tokens_in": run.tokens,
                "tokens_out": 10,
            }
            for _ in range(run.refusals):
                call("implementer", "invalid_action", impl)
            call("implementer", meta=impl)
            call("job", meta={"vendor": "local", "model": None, "sha": "c" * 40})
            if run.gate is not None:
                verdict = "pass" if run.gate == "pass" and run.agent_verdict == "pass" else "fail"
                call(
                    "verifier",
                    run.verifier_outcome,
                    {
                        "sha": "e" * 40,
                        "gate_result": run.recorded_gate or run.gate,
                        "verdict": verdict,
                    },
                )
            if run.finished:
                call("finisher")
                if run.gate == "pass" and run.agent_verdict == "pass":
                    registry.record(
                        run_id=run_id,
                        change="c",
                        code_sha="c" * 40,
                        evidence_sha="e" * 40,
                        evidence_path="experiments/runs/x/evidence.json",
                        metric="accuracy",
                        mean_improvement=run.mean_improvement,
                        min_improvement=0.15,
                        verdict="pass",
                        label="exploratory",  # the toy's seeds are all used
                    )
    finally:
        records.close()  # type: ignore[no-untyped-call]
    return ids


def mailbox(path: Path) -> Path:
    """The orchestrator store beside runs.db: routing.record checks a run exists there."""
    return path.parent / "mailbox.db"


def start(path: Path, run_id: str) -> None:
    """Put `run_id` in the store as Control.start_run does (its ids are random, so a
    fixture that names its runs writes the row itself)."""
    store = Store(str(mailbox(path)))
    with store.tx() as db:  # type: ignore[no-untyped-call]
        db.execute(
            "INSERT OR IGNORE INTO runs(id, goal, status, updated) VALUES(?, ?, ?, ?)",
            (run_id, "fixture", "done", 0.0),
        )
    store.db.close()


def record_plan(
    path: Path, run_id: str, implementer: tuple[str, str], arm: str = "", seed: int = 0
) -> None:
    """Record a routing plan for `run_id` that chose `implementer`, as a launcher would."""
    from experiment_graph import routing

    start(path, run_id)
    roles = {r: routing.Choice("fixed", "m", "fixed by config") for r in routing.ROLES}
    roles["implementer"] = routing.Choice(*implementer, "test")
    plan = routing.Plan(roles, seed, arm, "f" * 64)
    routing.record(
        path, run_id, plan, code_sha="c" * 40, mailbox=mailbox(path), key_file=key_file(path.parent)
    )


def write_planned(path: Path, runs: Iterable[FakeRun], arm: str = "") -> list[str]:
    """write_runs with signed ledger rows (key `key_file(path.parent)`), plus the routing
    plan each run was started from (its implementer as the plan chose it)."""
    from experiment_graph import routing

    runs = list(runs)
    ids = write_runs(path, runs, key_file(path.parent), arm, end=False)
    if not ids:
        with sqlite3.connect(path) as db:
            db.executescript(routing.SCHEMA)
        db.close()
        return ids
    registry = Registry(path, key_file=key_file(path.parent))
    for run_id, run in zip(ids, runs, strict=True):
        record_plan(path, run_id, run.implementer, arm, run.seed)
        if run.ended:
            registry.sign(run_id, "end")  # the finisher signs it last
    return ids
