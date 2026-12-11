"""experiment_graph.metrics: what each agent and runner did, from runs.db."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from runs_fixture import FakeRun, write_runs

from experiment_graph import metrics


def _by(summary: dict, agent: str, vendor: str) -> dict:  # type: ignore[type-arg]
    (row,) = [r for r in summary["runners"] if r["agent"] == agent and r["vendor"] == vendor]
    return row  # type: ignore[no-any-return]


@pytest.mark.scenario("Metrics from run records")
def test_metrics_from_run_records(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    write_runs(
        db,
        [
            FakeRun(implementer=("A", "a1"), gate="pass", tokens=100),
            FakeRun(implementer=("B", "b1"), gate="fail", tokens=50, refusals=1),
            FakeRun(implementer=("B", "b1"), gate="pass", finished=False),  # still running
        ],
    )
    s = metrics.summary(db)
    a, b = _by(s, "implementer", "A"), _by(s, "implementer", "B")
    assert (a["model"], a["calls"], a["runs"], a["gate_pass_rate"]) == ("a1", 1, 1, 1.0)
    assert (b["calls"], b["runs"], b["gate_pass_rate"]) == (3, 1, 0.0)
    assert b["outcomes"] == {"invalid_action": 1, "ok": 2}
    assert b["refusal_rate"] == pytest.approx(1 / 3)
    assert a["tokens_in"] == 100 and b["tokens_in"] == 50 + 50 + 100
    assert a["wall_seconds"] == 1.0
    assert s["runs"] == {"finished": 2, "passed": 1}
    verifier = _by(s, "verifier", "v-verifier")
    assert verifier["calls"] == 3 and "gate_pass_rate" not in verifier  # the unfinished run too


def test_unreached_verifier_is_a_failed_gate(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    write_runs(db, [FakeRun(implementer=("A", "a1"), gate=None)])
    assert _by(metrics.summary(db), "implementer", "A")["gate_pass_rate"] == 0.0


def test_agent_verdict_does_not_count_as_a_pass(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    write_runs(db, [FakeRun(implementer=("A", "a1"), gate="fail", agent_verdict="pass")])
    assert _by(metrics.summary(db), "implementer", "A")["gate_pass_rate"] == 0.0


@pytest.mark.scenario("Metrics on an empty database")
def test_metrics_on_an_empty_database(tmp_path: Path) -> None:
    empty = tmp_path / "empty.db"
    write_runs(empty, [])
    with pytest.raises(metrics.MetricsError, match="no run records"):
        metrics.summary(empty)
    with pytest.raises(metrics.MetricsError, match="not found"):
        metrics.summary(tmp_path / "missing.db")
    other = tmp_path / "other.db"
    sqlite3.connect(other).execute("CREATE TABLE t(x)").connection.close()
    with pytest.raises(metrics.MetricsError, match="no run_records table"):
        metrics.summary(other)
    garbage = tmp_path / "garbage.db"
    garbage.write_text("not a database")
    with pytest.raises(metrics.MetricsError, match="can't be read"):
        metrics.summary(garbage)


def test_metrics_cli_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "runs.db"
    write_runs(db, [FakeRun(implementer=("A", "a1"))])
    assert metrics.main(["--runs", str(db), "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == metrics.summary(db)
    assert metrics.main(["--runs", str(db)]) == 0
    assert "implementer" in capsys.readouterr().out
    empty = tmp_path / "empty.db"
    write_runs(empty, [])
    assert metrics.main(["--runs", str(empty)]) == 1
    assert "no run records" in capsys.readouterr().err
