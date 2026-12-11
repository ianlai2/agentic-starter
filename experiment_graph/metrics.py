"""metrics: what each agent and runner did across graph runs, from runs.db.

    python -m experiment_graph.metrics --runs data/runs.db [--json]

Reads agentgraph's ``run_records``. For each agent and runner (vendor, model) it
reports calls, outcomes by kind, the refusal rate, tokens and wall time, and for the
implementer the share of its finished runs whose gate passed. A run is finished once
the finisher has an ``ok`` call; its gate passed only if the verifier's call recorded
``gate_result = pass`` (code-made). An agent's verdict never counts as a pass.

It fails closed: a missing or unreadable database, or one with no run records, is an
error, never an empty report.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REFUSALS = ("invalid_action", "edge_violation", "precondition_missing")


class MetricsError(Exception):
    """runs.db can't be summarised; the message says why."""


class NoRunRecords(MetricsError):
    """runs.db is readable but holds no run records yet."""


@dataclass(frozen=True)
class Finished:
    """One finished run: who implemented it and whether the gate passed."""

    run_id: str
    passed: bool
    implementer: tuple[str, str] | None  # (vendor, model) of its last ok implementer call


def connect(runs_db: Path, require_records: bool = True) -> sqlite3.Connection:
    """Open runs.db read-only, refusing a missing file or one without run records.

    `require_records=False` (routing) accepts a database with no run records yet: a
    run can be planned before its first call returns and writes one.
    """
    if not runs_db.is_file():
        raise MetricsError(f"{runs_db} not found: pass the graph's runs.db (--runs)")
    try:
        db = sqlite3.connect(f"file:{runs_db.as_posix()}?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    except sqlite3.DatabaseError as err:
        raise MetricsError(f"{runs_db} can't be read as a database: {err}") from err
    if not require_records:
        return db
    if "run_records" not in tables:
        db.close()
        raise NoRunRecords(f"{runs_db} has no run_records table: is it the graph's runs.db?")
    if db.execute("SELECT COUNT(*) FROM run_records").fetchone()[0] == 0:
        db.close()
        raise NoRunRecords(f"{runs_db} has no run records yet: run the graph first")
    return db


def finished_runs(db: sqlite3.Connection) -> list[Finished]:
    """Every finished run, in order of its first record."""
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "run_records" not in tables:
        return []
    rows = db.execute(
        "SELECT run_id, agent, outcome, vendor, model, gate_result FROM run_records ORDER BY id"
    ).fetchall()
    order: list[str] = []
    done: set[str] = set()
    gate: dict[str, str | None] = {}
    implementer: dict[str, tuple[str, str]] = {}
    for r in rows:
        run_id = r["run_id"]
        if run_id not in gate:
            order.append(run_id)
            gate[run_id] = None
        if r["agent"] == "finisher" and r["outcome"] == "ok":
            done.add(run_id)
        elif r["agent"] == "verifier" and r["outcome"] == "ok" and r["gate_result"] is not None:
            gate[run_id] = r["gate_result"]
        elif r["agent"] == "implementer" and r["outcome"] == "ok":
            implementer[run_id] = (str(r["vendor"]), str(r["model"]))
    return [
        Finished(run_id, gate[run_id] == "pass", implementer.get(run_id))
        for run_id in order
        if run_id in done
    ]


@dataclass(frozen=True)
class Planned:
    """One run that routing planned: its arm, its planned implementer, and how it ended.

    `passed` is False for a run that never finished (budget spent, a dead letter, the
    watchdog): a planned run counts, whatever stopped it.
    """

    run_id: str
    arm: str
    implementer: tuple[str, str]  # (vendor, model) as routing chose them, not as reported
    finished: bool
    passed: bool


def planned_runs(db: sqlite3.Connection) -> list[Planned] | None:
    """Every run in the routing table, in plan order; None when there is no routing table.

    Fails closed on a run planned twice (two implementer rows, or rows with two arms).
    """
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "routing" not in tables:
        return None
    rows = db.execute("SELECT run_id, role, vendor, model, arm FROM routing ORDER BY id").fetchall()
    arms: dict[str, set[str]] = {}
    impl: dict[str, list[tuple[str, str]]] = {}
    for r in rows:
        arms.setdefault(r["run_id"], set()).add(r["arm"])
        if r["role"] == "implementer":
            impl.setdefault(r["run_id"], []).append((r["vendor"], r["model"]))
    for run_id in arms:
        if len(arms[run_id]) != 1 or len(impl.get(run_id, [])) != 1:
            raise MetricsError(
                f"run {run_id} is planned {len(impl.get(run_id, []))} time(s) with arm(s)"
                f" {sorted(arms[run_id])}: each run needs exactly one routing plan"
            )
    finished = {f.run_id: f for f in finished_runs(db)}
    return [
        Planned(
            run_id,
            next(iter(arms[run_id])),
            impl[run_id][0],
            run_id in finished,
            run_id in finished and finished[run_id].passed,
        )
        for run_id in arms
    ]


def summary(runs_db: Path) -> dict[str, Any]:
    db = connect(runs_db)
    try:
        rows = db.execute(
            "SELECT agent, vendor, model, outcome, tokens_in, tokens_out, wall_seconds "
            "FROM run_records ORDER BY id"
        ).fetchall()
        finished = finished_runs(db)
    finally:
        db.close()
    runners: dict[tuple[str, str, str], dict[str, Any]] = {}
    for r in rows:
        key = (str(r["agent"]), str(r["vendor"]), str(r["model"]))
        m = runners.setdefault(
            key,
            {
                "agent": key[0],
                "vendor": key[1],
                "model": key[2],
                "calls": 0,
                "outcomes": {},
                "tokens_in": 0,
                "tokens_out": 0,
                "wall_seconds": 0.0,
            },
        )
        m["calls"] += 1
        m["outcomes"][r["outcome"]] = m["outcomes"].get(r["outcome"], 0) + 1
        m["tokens_in"] += r["tokens_in"] or 0
        m["tokens_out"] += r["tokens_out"] or 0
        m["wall_seconds"] = round(m["wall_seconds"] + (r["wall_seconds"] or 0.0), 3)
    for m in runners.values():
        m["outcomes"] = dict(sorted(m["outcomes"].items()))
        m["refusal_rate"] = sum(m["outcomes"].get(k, 0) for k in REFUSALS) / m["calls"]
        if m["agent"] == "implementer":
            mine = [f for f in finished if f.implementer == (m["vendor"], m["model"])]
            m["runs"] = len(mine)
            m["gate_pass_rate"] = (sum(f.passed for f in mine) / len(mine)) if mine else None
    return {
        "runners": list(runners.values()),
        "runs": {"finished": len(finished), "passed": sum(f.passed for f in finished)},
    }


def _table(s: dict[str, Any]) -> str:
    lines = [f"finished runs: {s['runs']['finished']}, gate passed: {s['runs']['passed']}", ""]
    for m in s["runners"]:
        rate = m.get("gate_pass_rate")
        gate = (
            ""
            if "runs" not in m
            else f"  runs={m['runs']} pass_rate={rate if rate is None else f'{rate:.2f}'}"
        )
        lines.append(
            f"{m['agent']:12} {m['vendor']}/{m['model']}  calls={m['calls']}"
            f" refusals={m['refusal_rate']:.2f} tokens={m['tokens_in']}+{m['tokens_out']}"
            f" wall={m['wall_seconds']}s{gate}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m experiment_graph.metrics", description=__doc__)
    parser.add_argument("--runs", required=True, type=Path, help="the graph's runs.db")
    parser.add_argument("--json", action="store_true", help="print JSON")
    args = parser.parse_args(argv)
    try:
        s = summary(args.runs)
    except MetricsError as err:
        print(f"metrics: {err}", file=sys.stderr)
        return 1
    print(json.dumps(s, indent=1) if args.json else _table(s))
    return 0


if __name__ == "__main__":
    sys.exit(main())
