"""ablate: compare runs with a component switched off against normal runs, and propose.

    python -m experiment_graph.ablate --runs data/runs.db [--repo .]

Runs are grouped by the ablation arm recorded with their routing plan
(``routing.record``): an empty arm is a normal run, any other names the component
that run switched off. For each arm it counts finished runs and gate passes (the
verifier's code-made ``gate_result``, as in ``metrics``) and averages the registry's
mean improvement over the passing runs.

While any arm has fewer than ``MIN_RUNS`` finished runs it says so and writes
nothing. Otherwise it writes one proposal-only change,
``openspec/changes/ablate-<date>/``, for a human to decide whether each component
earns its keep. It reports counts and means and makes no significance claim (that
is the ``stats-verdict`` item). Scheduling it, say weekly, is the user's own
scheduled task: the graph doesn't schedule itself.
"""

from __future__ import annotations

import argparse
import datetime
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path

from .metrics import MetricsError, Planned, connect, finished_runs, planned_runs
from .reflect import new_change

MIN_RUNS = 5


class AblationError(Exception):
    """runs.db can't be compared; the message says why."""


@dataclass(frozen=True)
class Arm:
    arm: str  # "" for normal runs
    planned: int  # runs routing planned in this arm, finished or not
    finished: int
    passed: int  # a planned run that never finished counts as not passed
    mean_improvement: float | None  # over passing runs; None without any

    @property
    def label(self) -> str:
        return self.arm or "(normal)"


@dataclass(frozen=True)
class Comparison:
    arms: tuple[Arm, ...]  # the normal arm first (always, even with no runs), then by name
    left_out: int  # finished runs with no routing rows (wired by hand)


@dataclass(frozen=True)
class Result:
    comparison: Comparison
    message: str
    proposal: Path | None


def compare(runs_db: Path) -> Comparison:
    try:
        db = connect(runs_db)
    except MetricsError as err:
        raise AblationError(str(err)) from err
    try:
        planned = planned_runs(db)
        if planned is None:
            raise AblationError(
                f"{runs_db} has no routing table: plan runs with experiment_graph.routing"
                " (routing.record) so each run has an arm"
            )
        if not planned:
            raise AblationError(f"{runs_db} has a routing table with no plans in it yet")
        finished = finished_runs(db)
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        gains: dict[str, float] = {}
        if "experiments" in tables:
            gains = dict(db.execute("SELECT run_id, mean_improvement FROM experiments").fetchall())
    except MetricsError as err:
        raise AblationError(str(err)) from err
    except sqlite3.DatabaseError as err:
        raise AblationError(f"{runs_db} can't be read: {err}") from err
    finally:
        db.close()
    known = {p.run_id for p in planned}
    left_out = sum(1 for f in finished if f.run_id not in known)
    grouped: dict[str, list[Planned]] = {"": []}
    for p in planned:
        grouped.setdefault(p.arm, []).append(p)
    out = []
    for arm in sorted(grouped, key=lambda a: (a != "", a)):
        runs = grouped[arm]
        passing = [g for p in runs if p.passed and (g := gains.get(p.run_id)) is not None]
        out.append(
            Arm(
                arm,
                len(runs),
                sum(p.finished for p in runs),
                sum(p.passed for p in runs),
                sum(passing) / len(passing) if passing else None,
            )
        )
    return Comparison(tuple(out), left_out)


def _table(c: Comparison) -> list[str]:
    lines = [
        "| Arm | Planned runs | Finished | Gate passed | Pass rate | Mean improvement of passes |",
        "|---|---|---|---|---|---|",
    ]
    for a in c.arms:
        mean = "—" if a.mean_improvement is None else f"{a.mean_improvement:+.4f}"
        rate = f"{a.passed / a.planned:.2f}" if a.planned else "—"
        lines.append(f"| {a.label} | {a.planned} | {a.finished} | {a.passed} | {rate} | {mean} |")
    if c.left_out:
        lines += ["", f"{c.left_out} finished run(s) had no routing rows and are left out."]
    lines += ["", "The pass rate is over planned runs: a run that never finished counts as failed."]
    return lines


def _proposal(c: Comparison, date: str) -> str:
    lines = [
        f"# Ablation {date}",
        "",
        "Written by `experiment_graph.ablate` from the graph's run records, routing plans",
        "and experiment registry. It only proposes: a human decides what, if anything, to",
        "change, and adds spec deltas.",
        "",
        "## Why",
        "",
        "Each ablation arm ran the graph with one component switched off. Compare it with",
        "the normal runs to see whether the component earns its keep.",
        "",
        *_table(c),
        "",
        "These are counts and means, with no significance claim: with this few runs a",
        "difference can be chance.",
        "",
        "## What Changes",
        "",
        "For each arm, decide one of: keep the component; remove it in a change of its own;",
        "or run more of both arms before deciding.",
        "",
    ]
    return "\n".join(lines)


def ablate(repo: Path, runs_db: Path, *, date: str | None = None) -> Result:
    c = compare(runs_db)
    if not any(a.arm for a in c.arms):
        return Result(c, "no ablation arm in the routing plans: nothing to compare", None)
    # Every arm, the normal one included, needs enough finished runs: an arm whose
    # runs all stopped early, or no normal runs at all, is nothing to compare with.
    short = [a for a in c.arms if a.finished < MIN_RUNS]
    if short:
        why = "; ".join(
            f"{a.label} has {a.finished} finished run(s); at least {MIN_RUNS} are needed"
            for a in short
        )
        return Result(c, f"not enough runs to compare: {why}", None)
    date = date or datetime.date.today().isoformat()
    path = new_change(repo, "ablate", date, _proposal(c, date))
    return Result(c, f"proposed {path}", path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m experiment_graph.ablate", description=__doc__)
    parser.add_argument("--runs", required=True, type=Path, help="the graph's runs.db")
    parser.add_argument("--repo", default=Path("."), type=Path)
    args = parser.parse_args(argv)
    try:
        result = ablate(args.repo, args.runs)
    except (AblationError, FileNotFoundError) as err:
        print(f"ablate: {err}", file=sys.stderr)
        return 1
    print("\n".join(_table(result.comparison)))
    print(result.message)
    return 0


if __name__ == "__main__":
    sys.exit(main())
