"""Write a runs.db like the experiment graph's, through agentgraph's own RunRecords.

Each `FakeRun` becomes the run records a scripted graph run writes (one ok call per
node), so a schema change upstream breaks these tests at re-vendor rather than
letting hand-written SQL drift from it. `test_fixture_matches_a_real_graph_run`
checks the shape against a real scripted run.
"""

from __future__ import annotations

import itertools
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agentgraph.core.records import RunRecords

from experiment_graph.registry import Registry

_ids = itertools.count(1)


@dataclass(frozen=True)
class FakeRun:
    implementer: tuple[str, str] = ("v-impl", "m-impl")  # vendor, model
    gate: str | None = "pass"  # the gate's result; None: the verifier was never reached
    agent_verdict: str = "pass"  # what the verifier agent said
    finished: bool = True
    mean_improvement: float = 0.3
    tokens: int = 100
    refusals: int = 0  # invalid_action calls by the implementer before its ok call
    verifier_outcome: str = "ok"  # how the verifier call ended (a rejected call keeps its fields)
    run_id: str = ""


def write_runs(path: Path, runs: Iterable[FakeRun]) -> list[str]:
    records = RunRecords(str(path))
    registry = Registry(path)
    ids = []
    try:
        for run in runs:
            run_id = run.run_id or f"run{next(_ids):04d}"
            ids.append(run_id)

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
                    {"sha": "e" * 40, "gate_result": run.gate, "verdict": verdict},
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
                    )
    finally:
        records.close()  # type: ignore[no-untyped-call]
    return ids


def write_planned(path: Path, runs: Iterable[FakeRun], arm: str = "") -> list[str]:
    """write_runs, plus the routing plan each run was started from (its implementer as
    the plan chose it), the way a routed launcher records them."""
    from experiment_graph import routing

    runs = list(runs)
    ids = write_runs(path, runs)
    if not ids:
        with sqlite3.connect(path) as db:
            db.executescript(routing.SCHEMA)
        return ids
    for run_id, run in zip(ids, runs, strict=True):
        roles = {r: routing.Choice("fixed", "m", "fixed by config") for r in routing.ROLES}
        roles["implementer"] = routing.Choice(*run.implementer, "test")
        routing.record(path, run_id, routing.Plan(roles, 0, arm))
    return ids
