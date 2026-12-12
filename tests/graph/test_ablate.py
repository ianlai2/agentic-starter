"""experiment_graph.ablate: paired, stratified comparison from signed rows; only proposes."""

from __future__ import annotations

import dataclasses
import os
import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest
from runs_fixture import FakeRun, key_file, record_plan, write_planned, write_runs
from test_reflect import DATE, _repo, _status

from experiment_graph import ablate, routing

A, B = ("A", "a1"), ("B", "b1")


def _pairs(
    db: Path,
    arm: str,
    arm_runs: list[FakeRun],
    normal_runs: list[FakeRun],
    first_seed: int = 0,
) -> None:
    """Normal and `arm` runs, the i-th of each sharing seed first_seed + i."""

    def seeded(runs: list[FakeRun]) -> list[FakeRun]:
        return [dataclasses.replace(r, seed=first_seed + i) for i, r in enumerate(runs)]

    write_planned(db, seeded(normal_runs))
    write_planned(db, seeded(arm_runs), arm=arm)


def _runs(passes: int, fails: int, gain: float = 0.3, impl: tuple[str, str] = A) -> list[FakeRun]:
    return [FakeRun(implementer=impl, gate="pass", mean_improvement=gain)] * passes + [
        FakeRun(implementer=impl, gate="fail", mean_improvement=-0.1)
    ] * fails


def run_ablate(repo: Path, db: Path) -> ablate.Result:
    return ablate.ablate(repo, db, key_file(db.parent), date=DATE)


def compare(db: Path) -> ablate.Comparison:
    return ablate.compare(db, key_file(db.parent))


@pytest.mark.scenario("Too few runs")
def test_too_few_pairs(tmp_path: Path) -> None:
    repo, db = _repo(tmp_path), tmp_path / "runs.db"
    _pairs(db, "no-skill-x", _runs(2, 1), _runs(3, 0))
    result = run_ablate(repo, db)
    assert result.proposal is None
    assert "no-skill-x has 3 counted pair(s); at least 5 are needed" in result.message
    assert _status(repo) == []


@pytest.mark.scenario("Enough runs")
def test_enough_pairs(tmp_path: Path) -> None:
    repo, db = _repo(tmp_path), tmp_path / "runs.db"
    _pairs(db, "no-skill-x", _runs(5, 0, gain=0.25), _runs(4, 1, gain=0.30))
    result = run_ablate(repo, db)
    change = f"openspec/changes/ablate-{DATE}"
    assert result.proposal == repo / change / "proposal.md", result.message
    assert _status(repo) == [f"{change}/.openspec.yaml", f"{change}/proposal.md"]
    text = result.proposal.read_text(encoding="utf-8")
    # differences: four pairs pass/pass (0.25 - 0.30), one pass/fail (0.25 - -0.1)
    assert "| no-skill-x | A/a1 | 5 | 5 | 5 | 4 | +0.0300 (5) |" in text, text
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
    again = run_ablate(repo, db)
    assert again.proposal == repo / f"{change}-2" / "proposal.md"  # never overwrites


@pytest.mark.scenario("No normal runs to compare with")
def test_an_ablation_without_normal_runs_proposes_nothing(tmp_path: Path) -> None:
    """Review blocker 1: there must be a normal run to compare with, pair by pair."""
    repo, db = _repo(tmp_path), tmp_path / "runs.db"
    write_planned(db, _runs(6, 0), arm="no-skill-x")
    result = run_ablate(repo, db)
    assert result.proposal is None, result.message
    assert "no-skill-x has 0 counted pair(s)" in result.message
    assert result.comparison.unpaired == {"no-skill-x": 6}
    assert _status(repo) == []


@pytest.mark.scenario("Pairs share a seed and an implementer")
def test_pairs_share_a_seed_and_an_implementer(tmp_path: Path) -> None:
    """batch-5 item 6 (ablate.py): an ablation run is compared only with a normal run of
    the same seed and implementer, and results are reported per implementer."""
    db = tmp_path / "runs.db"
    _pairs(db, "no-skill-x", _runs(3, 0, impl=A), _runs(3, 0, impl=A))
    _pairs(db, "no-skill-x", _runs(2, 0, impl=B), _runs(0, 2, impl=B), first_seed=10)
    write_planned(db, [FakeRun(implementer=A, seed=99)], arm="no-skill-x")  # no seed 99
    write_planned(db, [FakeRun(implementer=A, seed=5)])  # a normal run of A's at seed 5
    write_planned(db, [FakeRun(implementer=B, seed=5)], arm="no-skill-x")  # not B's: unpaired
    c = compare(db)
    got = {(s.arm, s.implementer): (s.pairs, s.arm_passes, s.normal_passes) for s in c.strata}
    assert got == {("no-skill-x", A): (3, 3, 3), ("no-skill-x", B): (2, 2, 0)}
    assert c.unpaired == {"no-skill-x": 2}


@pytest.mark.scenario("Differences include failing runs")
def test_the_paired_difference_is_over_every_gated_pair(tmp_path: Path) -> None:
    """batch-5 item 6: no passing-only means. A failing run's gate improvement counts."""
    db = tmp_path / "runs.db"
    _pairs(
        db, "no-skill-x",
        [FakeRun(implementer=A, gate="fail", mean_improvement=-0.2)],
        [FakeRun(implementer=A, gate="pass", mean_improvement=0.3)],
    )  # fmt: skip
    (stratum,) = compare(db).strata
    assert stratum.mean_difference == pytest.approx(-0.5) and stratum.differences == 1


@pytest.mark.scenario("The arm switch is verified")
def test_a_run_whose_signed_arm_isnt_its_plan_is_left_out(tmp_path: Path) -> None:
    """batch-5 item 6: the arm the gates signed at approval must be the planned arm, or
    the run can't be shown to have switched anything off."""
    db = tmp_path / "runs.db"
    _pairs(db, "no-skill-x", [FakeRun(implementer=A, signed_arm="")], [FakeRun(implementer=A)])
    c = compare(db)
    assert len(c.mismatched) == 1 and c.strata == () and c.unpaired == {}


@pytest.mark.scenario("Deleting routing rows hides no signed failure")
def test_a_signed_run_missing_from_the_routing_table_is_reported(tmp_path: Path) -> None:
    """Sweep of PR 4 row 1: the runs come from the signed plans, so a normal run whose
    unsigned routing rows were deleted is reported as mismatched, not silently dropped."""
    db = tmp_path / "runs.db"
    (normal,) = write_planned(db, [FakeRun(implementer=A, gate="fail")])
    write_planned(db, [FakeRun(implementer=A)], arm="no-skill-x")
    with sqlite3.connect(db) as con:
        con.execute("DELETE FROM routing WHERE run_id = ?", (normal,))
    con.close()
    c = compare(db)
    assert c.mismatched == (normal,) and c.strata == ()


@pytest.mark.scenario("Ablation means only over ended pairs")
def test_ablation_means_only_over_ended_counted_pairs(tmp_path: Path) -> None:
    """Codex, PR 4 row 4: the mean paired difference took every pair with two gate
    results, so a pair whose arm run never ended moved it. Only counted pairs (both runs
    ended and counted) enter the mean."""
    db = tmp_path / "runs.db"
    open_run = FakeRun(implementer=A, gate="pass", mean_improvement=5.0, ended=False)
    _pairs(db, "no-skill-x", [*_runs(5, 0, gain=0.25), open_run], _runs(6, 0, gain=0.30))
    (stratum,) = compare(db).strata
    assert (stratum.pairs, stratum.counted) == (6, 5), stratum
    assert stratum.differences == 5, stratum
    assert stratum.mean_difference == pytest.approx(-0.05), stratum


@pytest.mark.scenario("Deleted routing rows block the proposal")
def test_deleted_routing_rows_block_the_proposal(tmp_path: Path) -> None:
    """Codex, PR 4 row 5: deleting an unfavourable run's unsigned routing rows left it out
    of the pairs, and the proposal was still written with enough pairs. A run the ledger
    planned that the routing table doesn't match blocks the proposal, naming it."""
    repo, db = _repo(tmp_path), tmp_path / "runs.db"
    _pairs(db, "no-skill-x", _runs(6, 0, gain=0.25), _runs(6, 0, gain=0.30))
    with sqlite3.connect(db) as con:
        (gone,) = con.execute(
            "SELECT run_id FROM routing WHERE arm = 'no-skill-x' ORDER BY run_id LIMIT 1"
        ).fetchone()
        con.execute("DELETE FROM routing WHERE run_id = ?", (gone,))
    con.close()
    result = run_ablate(repo, db)
    assert result.proposal is None, result.message
    assert gone in result.message and "routing table" in result.message, result.message
    assert _status(repo) == []


def test_stage_rules_decide_counted_pairs(tmp_path: Path) -> None:
    """A pair counts only when both runs count by routing.outcome (signed rows)."""
    db = tmp_path / "runs.db"
    _pairs(
        db, "no-skill-x",
        [FakeRun(implementer=A, stage="verifier"), FakeRun(implementer=A, stage="refused")],
        [FakeRun(implementer=A), FakeRun(implementer=A)],
    )  # fmt: skip
    (stratum,) = compare(db).strata
    assert (stratum.pairs, stratum.counted, stratum.arm_passes) == (2, 1, 0)


def test_unsigned_runs_dont_count(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    for seed, arm in ((0, ""), (0, "no-skill-x")):
        (run_id,) = write_runs(db, [FakeRun(implementer=A)])  # no key: nothing signed
        record_plan(db, run_id, A, arm, seed)
    (stratum,) = compare(db).strata
    assert (stratum.pairs, stratum.counted, stratum.differences) == (1, 0, 0)


def test_a_forged_row_refuses_the_comparison(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    _pairs(db, "no-skill-x", _runs(1, 0), _runs(1, 0))
    with sqlite3.connect(db) as raw:
        raw.execute("DELETE FROM ledger WHERE id = 2")
    raw.close()
    with pytest.raises(ablate.AblationError, match="integrity check"):
        compare(db)


def test_a_run_planned_twice_is_refused(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    (run_id,) = write_planned(db, _runs(1, 0))
    with pytest.raises(Exception) as second:  # the refusal names the fix, not the index
        record_plan(db, run_id, A, "no-skill-x")
    assert isinstance(second.value, routing.RoutingError), repr(second.value)
    assert "already has a routing plan" in str(second.value), second.value
    hand = (
        "INSERT INTO routing(run_id, role, vendor, model, arm, reason, seed, code_sha,"
        " config_digest, ts) VALUES(?, 'implementer', 'A', 'a1', 'no-skill-x', 'hand',"
        " 0, 'c', 'f', 0)"
    )
    with sqlite3.connect(db) as raw, pytest.raises(sqlite3.IntegrityError):  # by hand
        raw.execute(hand, (run_id,))
    raw.close()
    with sqlite3.connect(db) as raw:  # an older runs.db without the constraint
        raw.execute("DROP INDEX routing_one_plan")
        raw.execute(hand, (run_id,))
    raw.close()
    with pytest.raises(ablate.AblationError, match="exactly one routing plan"):
        compare(db)
    with pytest.raises(routing.RoutingError, match="exactly one routing plan"):
        routing.rewards(db, key_file(tmp_path))


def test_an_empty_routing_table_is_not_a_missing_one(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    write_planned(db, [])
    with pytest.raises(ablate.AblationError, match="no plans in it yet"):
        compare(db)


def test_an_old_routing_table_is_refused(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    with sqlite3.connect(db) as raw:
        raw.execute(
            "CREATE TABLE routing(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, role TEXT,"
            " vendor TEXT, model TEXT, arm TEXT, reason TEXT, ts REAL)"
        )
        raw.execute("INSERT INTO routing VALUES(1, 'r', 'implementer', 'A', 'a1', '', 'x', 0)")
    raw.close()
    with pytest.raises(ablate.AblationError, match="predates"):
        compare(db)


def test_no_ablation_arm_proposes_nothing(tmp_path: Path) -> None:
    repo, db = _repo(tmp_path), tmp_path / "runs.db"
    write_planned(db, _runs(6, 0))
    result = run_ablate(repo, db)
    assert result.proposal is None and "no ablation arm" in result.message


def test_without_routing_rows_it_fails(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    write_runs(db, _runs(1, 0))
    with pytest.raises(ablate.AblationError, match="no routing table"):
        compare(db)
    with pytest.raises(ablate.AblationError, match="not found"):
        compare(tmp_path / "missing.db")


def test_ablate_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo, db = _repo(tmp_path), tmp_path / "runs.db"
    _pairs(db, "no-skill-x", _runs(1, 0), _runs(1, 0))
    k = str(key_file(tmp_path))
    assert ablate.main(["--runs", str(db), "--key", k, "--repo", str(repo)]) == 0
    assert "at least 5 are needed" in capsys.readouterr().out
    assert ablate.main(["--runs", str(tmp_path / "missing.db"), "--key", k]) == 1
    assert "not found" in capsys.readouterr().err
