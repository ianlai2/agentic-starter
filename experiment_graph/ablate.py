"""ablate: compare runs of an ablation arm against paired normal runs, and propose.

    python -m experiment_graph.ablate --runs <runs.db> --key <ledger.key> [--repo .]

Each run's arm is the one recorded with its routing plan (``routing.record``): an empty
arm is a normal run, any other names a component. ``graph.build(arm=...)`` records the
arm and switches nothing off yet, so today an arm is a label and the proposal says so.
A run counts only if the ledger signed its plan (``routing.record``) with the same arm,
seed and implementer as the routing table, and the arm the gates signed at approval is
that arm; a mismatch is left out and reported.

Every ablation run is paired with a normal run that has the same seed and the same
planned implementer, so the comparison is within an implementer (strata) and never
between a lucky draw and an unlucky one. Outcomes come only from the gates' signed
ledger rows (``routing.outcome``). The paired difference is the gate's mean
improvement of the ablation run minus its normal run's, over every pair where both
have a gate result, passing or not.

While any arm has fewer than ``MIN_PAIRS`` counted pairs it says so and writes nothing.
Otherwise it writes one proposal-only change, ``openspec/changes/ablate-<date>/``, for
a human to decide. It reports counts and means and never says a component "helps":
there is no significance test here. Scheduling it, say weekly, is the user's own
scheduled task: the graph doesn't schedule itself.
"""

from __future__ import annotations

import argparse
import datetime
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path

from .metrics import MetricsError, Planned, connect, planned_runs
from .reflect import new_change
from .registry import Signed
from .routing import (
    COLUMNS,
    RoutingError,
    outcome,
    outside_work_trees,
    signed_arm,
    signed_plan,
    signed_runs,
)

MIN_PAIRS = 5


class AblationError(Exception):
    """runs.db can't be compared; the message says why."""


@dataclass(frozen=True)
class Pair:
    arm: str
    implementer: tuple[str, str]
    seed: int
    arm_run: str
    normal_run: str
    arm_outcome: str | None  # routing.outcome; None: doesn't count
    normal_outcome: str | None
    difference: float | None  # arm minus normal gate mean improvement; None without both

    @property
    def counted(self) -> bool:
        return self.arm_outcome is not None and self.normal_outcome is not None


@dataclass(frozen=True)
class Stratum:
    arm: str
    implementer: tuple[str, str]
    pairs: int
    counted: int  # pairs where both runs count
    arm_passes: int  # over counted pairs
    normal_passes: int
    mean_difference: float | None  # over counted pairs with a difference
    differences: int


@dataclass(frozen=True)
class Comparison:
    strata: tuple[Stratum, ...]  # by arm, then implementer
    unpaired: dict[str, int]  # ablation runs per arm with no normal run of the same seed
    mismatched: tuple[str, ...]  # signed arm or plan isn't the routing table's, or no row

    def arms(self) -> list[str]:
        return sorted({s.arm for s in self.strata} | set(self.unpaired))

    def counted(self, arm: str) -> int:
        return sum(s.counted for s in self.strata if s.arm == arm)


@dataclass(frozen=True)
class Result:
    comparison: Comparison
    message: str
    proposal: Path | None


def _seeds(db: sqlite3.Connection) -> dict[str, int]:
    have = {r[1] for r in db.execute("PRAGMA table_info(routing)")}
    if missing := [c for c in COLUMNS if c not in have]:
        raise AblationError(
            f"the routing table predates the {missing} column(s): plans without a seed"
            " can't be paired; start a new runs.db"
        )
    rows = db.execute("SELECT run_id, seed FROM routing WHERE role = 'implementer'").fetchall()
    return {str(r[0]): int(r[1]) for r in rows}


def _gain(events: list[Signed]) -> float | None:
    gates = [e.detail for e in events if e.event == "gate"]
    value = gates[-1].get("mean_improvement") if gates else None
    return float(value) if isinstance(value, (int, float)) else None


def compare(runs_db: Path, key_file: Path) -> Comparison:
    try:
        outside_work_trees(runs_db)  # the routing table's arms and seeds aren't signed
    except RoutingError as err:
        raise AblationError(str(err)) from err
    try:
        db = connect(runs_db, require_records=False)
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
        seeds = _seeds(db)
    except MetricsError as err:
        raise AblationError(str(err)) from err
    except sqlite3.DatabaseError as err:
        raise AblationError(f"{runs_db} can't be read: {err}") from err
    finally:
        db.close()
    try:
        signed = signed_runs(runs_db, key_file)
    except RoutingError as err:
        raise AblationError(str(err)) from err

    # The runs come from the signed plans as well as the routing table: a run the ledger
    # planned whose unsigned routing rows are gone is reported, never silently dropped.
    listed = {p.run_id for p in planned}
    mismatched: list[str] = [
        run_id for run_id, events in signed.items()
        if run_id not in listed and signed_plan(events) is not None
    ]  # fmt: skip
    normal: dict[tuple[int, tuple[str, str]], list[Planned]] = {}
    ablated: list[Planned] = []
    for p in planned:
        events = signed.get(p.run_id, [])
        plan = signed_plan(events)
        said = signed_arm(events)
        if (
            plan is None
            or plan.get("arm") != p.arm
            or plan.get("seed") != seeds[p.run_id]
            or (plan.get("vendor"), plan.get("model")) != p.implementer
            or (said is not None and said != p.arm)
        ):
            mismatched.append(p.run_id)
            continue
        if p.arm:
            ablated.append(p)
        else:
            normal.setdefault((seeds[p.run_id], p.implementer), []).append(p)

    pairs: list[Pair] = []
    unpaired: dict[str, int] = {}
    for p in ablated:
        matches = normal.get((seeds[p.run_id], p.implementer), [])
        if not matches:
            unpaired[p.arm] = unpaired.get(p.arm, 0) + 1
            continue
        n = matches.pop(0)  # each normal run pairs once
        ea, en = signed.get(p.run_id, []), signed.get(n.run_id, [])
        ga, gn = _gain(ea), _gain(en)
        pairs.append(
            Pair(
                p.arm, p.implementer, seeds[p.run_id], p.run_id, n.run_id,
                outcome(ea), outcome(en), None if ga is None or gn is None else ga - gn,
            )
        )  # fmt: skip

    strata = []
    for key in sorted({(q.arm, q.implementer) for q in pairs}):
        group = [q for q in pairs if (q.arm, q.implementer) == key]
        counted = [q for q in group if q.counted]
        # Only pairs whose runs both ended and count (codex, PR 4 row 4).
        diffs = [q.difference for q in counted if q.difference is not None]
        strata.append(
            Stratum(
                key[0], key[1], len(group), len(counted),
                sum(q.arm_outcome == "pass" for q in counted),
                sum(q.normal_outcome == "pass" for q in counted),
                sum(diffs) / len(diffs) if diffs else None, len(diffs),
            )
        )  # fmt: skip
    return Comparison(tuple(strata), unpaired, tuple(mismatched))


def _table(c: Comparison) -> list[str]:
    lines = [
        "| Arm | Implementer | Pairs | Counted pairs | Arm passes | Normal passes"
        " | Mean paired difference (n) |",
        "|---|---|---|---|---|---|---|",
    ]
    for s in c.strata:
        mean = "—" if s.mean_difference is None else f"{s.mean_difference:+.4f}"
        who = f"{s.implementer[0]}/{s.implementer[1]}"
        lines.append(
            f"| {s.arm} | {who} | {s.pairs} | {s.counted} | {s.arm_passes} | {s.normal_passes}"
            f" | {mean} ({s.differences}) |"
        )
    for arm, n in sorted(c.unpaired.items()):
        lines.append(f"\n{n} run(s) of arm {arm} had no normal run with the same seed and"
                     " implementer, and are left out.")  # fmt: skip
    if c.mismatched:
        lines += [
            "",
            f"{len(c.mismatched)} run(s) are left out because the arm the gates signed isn't"
            f" the planned arm: {', '.join(c.mismatched)}.",
        ]
    lines += [
        "",
        "A pair is an ablation run and a normal run with the same seed and implementer.",
        "Passes are over counted pairs (both runs ended and count by `routing.outcome`); the",
        "paired difference is over counted pairs with two gate results, passing or not.",
    ]
    return lines


def _proposal(c: Comparison, date: str) -> str:
    lines = [
        f"# Ablation {date}",
        "",
        "Written by `experiment_graph.ablate` from the gates' signed ledger rows and the",
        "routing plans. It only proposes: a human decides what, if anything, to change,",
        "and adds spec deltas.",
        "",
        "## Why",
        "",
        "Each ablation arm is a label recorded with its runs: `graph.build(arm=...)`",
        "switches nothing off yet, so until it does these pairs compare runs that differ",
        "only in their label, and say nothing about the component itself.",
        "",
        *_table(c),
        "",
        "These are counts and means, with no significance claim: nothing here says a",
        "component helps, and with this few pairs a difference can be chance.",
        "",
        "## What Changes",
        "",
        "For each arm, decide one of: keep the component; remove it in a change of its own;",
        "or run more pairs before deciding.",
        "",
    ]
    return "\n".join(lines)


def ablate(repo: Path, runs_db: Path, key_file: Path, *, date: str | None = None) -> Result:
    c = compare(runs_db, key_file)
    if c.mismatched:  # a deleted or changed routing row blocks, never drops (PR 4 row 5)
        return Result(
            c,
            f"not proposing: the routing table doesn't match the signed plan of run(s)"
            f" {', '.join(c.mismatched)} (rows deleted or changed, or a signed arm that"
            " isn't the planned one); find what changed the routing table, then rerun",
            None,
        )
    arms = c.arms()
    if not arms:
        return Result(c, "no ablation arm in the routing plans: nothing to compare", None)
    short = [a for a in arms if c.counted(a) < MIN_PAIRS]
    if short:
        why = "; ".join(
            f"{a} has {c.counted(a)} counted pair(s); at least {MIN_PAIRS} are needed"
            for a in short
        )
        return Result(c, f"not enough pairs to compare: {why}", None)
    date = date or datetime.date.today().isoformat()
    path = new_change(repo, "ablate", date, _proposal(c, date))
    return Result(c, f"proposed {path}", path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m experiment_graph.ablate", description=__doc__)
    parser.add_argument("--runs", required=True, type=Path, help="the graph's runs.db")
    parser.add_argument("--key", required=True, type=Path, help="the ledger key file")
    parser.add_argument("--repo", default=Path("."), type=Path)
    args = parser.parse_args(argv)
    try:
        result = ablate(args.repo, args.runs, args.key)
    except (AblationError, FileNotFoundError) as err:
        print(f"ablate: {err}", file=sys.stderr)
        return 1
    print("\n".join(_table(result.comparison)))
    print(result.message)
    return 0


if __name__ == "__main__":
    sys.exit(main())
