"""experiment_graph.ablate: compare ablation arms from runs.db, and only propose."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from runs_fixture import FakeRun, write_runs
from test_reflect import DATE, _repo, _status

from experiment_graph import ablate, routing

PLAN = routing.Plan(
    {r: routing.Choice("A", "a1", "fixed by config") for r in routing.ROLES}, seed=0
)


def _arm(db: Path, arm: str, runs: list[FakeRun]) -> None:
    for run_id in write_runs(db, runs):
        routing.record(db, run_id, routing.Plan(PLAN.roles, 0, arm))


def _runs(passes: int, fails: int, gain: float = 0.3) -> list[FakeRun]:
    return [FakeRun(gate="pass", mean_improvement=gain)] * passes + [FakeRun(gate="fail")] * fails


@pytest.mark.scenario("Too few runs")
def test_too_few_runs(tmp_path: Path) -> None:
    repo, db = _repo(tmp_path), tmp_path / "runs.db"
    _arm(db, "", _runs(5, 1))
    _arm(db, "no-skill-x", _runs(2, 1))
    result = ablate.ablate(repo, db, date=DATE)
    assert result.proposal is None
    assert "no-skill-x has 3 finished run(s); at least 5 are needed" in result.message
    assert _status(repo) == []


@pytest.mark.scenario("Enough runs")
def test_enough_runs(tmp_path: Path) -> None:
    repo, db = _repo(tmp_path), tmp_path / "runs.db"
    _arm(db, "", _runs(4, 2, gain=0.30))
    _arm(db, "no-skill-x", _runs(5, 0, gain=0.25))
    result = ablate.ablate(repo, db, date=DATE)
    change = f"openspec/changes/ablate-{DATE}"
    assert result.proposal == repo / change / "proposal.md"
    assert _status(repo) == [f"{change}/.openspec.yaml", f"{change}/proposal.md"]
    text = result.proposal.read_text(encoding="utf-8")
    assert "| (normal) | 6 | 6 | 4 | 0.67 | +0.3000 |" in text, text
    assert "| no-skill-x | 5 | 5 | 5 | 1.00 | +0.2500 |" in text, text
    assert "no significance claim" in text
    openspec = shutil.which("openspec")
    assert openspec, "openspec CLI not on PATH"
    valid = subprocess.run(
        [openspec, "validate", "--all"],
        cwd=repo,
        capture_output=True,
        text=True,
        env={**os.environ, "OPENSPEC_TELEMETRY": "0"},
    )
    assert valid.returncode == 0, valid.stdout + valid.stderr
    again = ablate.ablate(repo, db, date=DATE)
    assert again.proposal == repo / f"{change}-2" / "proposal.md"  # never overwrites


def test_runs_without_routing_rows_are_counted_as_left_out(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    _arm(db, "", _runs(5, 0))
    _arm(db, "no-skill-x", _runs(5, 0))
    write_runs(db, _runs(1, 1))  # wired by hand: no routing rows
    write_runs(db, [FakeRun(finished=False)])  # still running: not finished, not left out
    comparison = ablate.compare(db)
    assert comparison.left_out == 2
    assert {a.arm: a.finished for a in comparison.arms} == {"": 5, "no-skill-x": 5}


@pytest.mark.scenario("No normal runs to compare with")
def test_an_ablation_without_normal_runs_proposes_nothing(tmp_path: Path) -> None:
    """Review blocker 1: there must be a normal arm to compare with."""
    repo, db = _repo(tmp_path), tmp_path / "runs.db"
    _arm(db, "no-skill-x", _runs(6, 0))
    result = ablate.ablate(repo, db, date=DATE)
    assert result.proposal is None, result.message
    assert "(normal) has 0 finished run(s)" in result.message
    assert result.comparison.arms[0].arm == "" and result.comparison.arms[0].planned == 0
    assert _status(repo) == []


def test_planned_runs_that_never_finished_are_shown_and_count_as_failed(tmp_path: Path) -> None:
    """Review blocker 1: an arm whose runs all stopped early is visible, and short."""
    repo, db = _repo(tmp_path), tmp_path / "runs.db"
    _arm(db, "", _runs(5, 0))
    _arm(db, "no-skill-x", [FakeRun(gate=None, finished=False)] * 6)
    result = ablate.ablate(repo, db, date=DATE)
    arms = {a.arm: a for a in result.comparison.arms}
    assert (arms["no-skill-x"].planned, arms["no-skill-x"].finished) == (6, 0)
    assert arms["no-skill-x"].passed == 0
    assert result.proposal is None and "no-skill-x has 0 finished run(s)" in result.message
    _arm(db, "no-skill-x", _runs(5, 0))
    arms = {a.arm: a for a in ablate.compare(db).arms}
    assert (arms["no-skill-x"].planned, arms["no-skill-x"].passed) == (11, 5)


def test_a_run_planned_twice_is_refused(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    (run_id,) = write_runs(db, _runs(1, 0))
    routing.record(db, run_id, PLAN)
    with pytest.raises(routing.RoutingError, match="already has a routing plan"):
        routing.record(db, run_id, routing.Plan(PLAN.roles, 0, "no-skill-x"))
    import sqlite3

    with sqlite3.connect(db) as raw:  # written around routing.record, by hand
        raw.execute(
            "INSERT INTO routing(run_id, role, vendor, model, arm, reason, ts)"
            " VALUES(?, 'implementer', 'A', 'a1', 'no-skill-x', 'hand', 0)",
            (run_id,),
        )
    raw.close()
    with pytest.raises(ablate.AblationError, match="exactly one routing plan"):
        ablate.compare(db)
    with pytest.raises(routing.RoutingError, match="exactly one routing plan"):
        routing.rewards(db)


def test_an_empty_routing_table_is_not_a_missing_one(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    write_runs(db, _runs(1, 0))
    import sqlite3

    with sqlite3.connect(db) as raw:
        raw.executescript(routing.SCHEMA)
    raw.close()
    with pytest.raises(ablate.AblationError, match="no plans in it yet"):
        ablate.compare(db)


def test_no_ablation_arm_proposes_nothing(tmp_path: Path) -> None:
    repo, db = _repo(tmp_path), tmp_path / "runs.db"
    _arm(db, "", _runs(6, 0))
    result = ablate.ablate(repo, db, date=DATE)
    assert result.proposal is None and "no ablation arm" in result.message


def test_without_routing_rows_or_records_it_fails(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    write_runs(db, _runs(1, 0))
    with pytest.raises(ablate.AblationError, match="no routing table"):
        ablate.compare(db)
    with pytest.raises(ablate.AblationError, match="not found"):
        ablate.compare(tmp_path / "missing.db")


def test_ablate_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo, db = _repo(tmp_path), tmp_path / "runs.db"
    _arm(db, "", _runs(1, 0))
    _arm(db, "no-skill-x", _runs(1, 0))
    assert ablate.main(["--runs", str(db), "--repo", str(repo)]) == 0
    assert "at least 5 are needed" in capsys.readouterr().out
    assert ablate.main(["--runs", str(tmp_path / "missing.db"), "--repo", str(repo)]) == 1
    assert "not found" in capsys.readouterr().err
