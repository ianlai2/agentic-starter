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
    assert "| (normal) | 6 | 4 | 0.67 | +0.3000 |" in text, text
    assert "| no-skill-x | 5 | 5 | 1.00 | +0.2500 |" in text, text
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
