"""The signed ledger: the only rows routing and ablation learn from (task 6.1b).

Gates sign each stage outcome with an HMAC key kept outside every git work tree, each
row chained to the one before it, so a row an agent writes, edits or reorders in
runs.db fails the integrity check instead of becoming a reward.
"""

from __future__ import annotations

import sqlite3
import subprocess
from pathlib import Path

import pytest
from test_experiment_graph import (
    _approve_when_asked,
    _rewrite_judge,
    cooperative,
    implement,
    run_graph,
    toy,  # noqa: F401 - the module-scoped adopted project fixture
)
from toy_helpers import Project, copy_project

from experiment_graph.registry import LedgerError, Registry, read_ledger


def key(tmp_path: Path) -> Path:
    path = tmp_path / "keys" / "ledger.key"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"k" * 32)
    return path


def ledger(tmp_path: Path) -> tuple[Registry, Path, Path]:
    db, k = tmp_path / "state" / "runs.db", key(tmp_path)
    reg = Registry(db, key_file=k)
    assert reg.sign("r1", "approved", arm="")
    assert reg.sign("r1", "gate", result="fail", code_sha="c" * 40, mean_improvement=-0.1)
    return reg, db, k


def test_signed_rows_read_back(tmp_path: Path) -> None:
    _, db, k = ledger(tmp_path)
    rows = read_ledger(db, k)
    assert [(r.run_id, r.event) for r in rows] == [("r1", "approved"), ("r1", "gate")]
    assert rows[1].detail == {"result": "fail", "code_sha": "c" * 40, "mean_improvement": -0.1}


def test_a_row_written_without_the_key_fails_the_check(tmp_path: Path) -> None:
    _, db, k = ledger(tmp_path)
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO ledger(run_id, event, detail, ts, mac) VALUES(?, ?, ?, ?, ?)",
            ("r2", "gate", '{"result": "pass"}', 1.0, "0" * 64),
        )
    conn.close()
    with pytest.raises(LedgerError, match="integrity"):
        read_ledger(db, k)


def test_an_edited_row_fails_the_check(tmp_path: Path) -> None:
    _, db, k = ledger(tmp_path)
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE ledger SET detail = replace(detail, 'fail', 'pass')")
    conn.close()
    with pytest.raises(LedgerError, match="integrity"):
        read_ledger(db, k)


def test_a_deleted_middle_row_fails_the_check(tmp_path: Path) -> None:
    reg, db, k = ledger(tmp_path)
    assert reg.sign("r1", "gate", result="pass", code_sha="c" * 40, mean_improvement=0.2)
    with sqlite3.connect(db) as conn:
        conn.execute("DELETE FROM ledger WHERE id = 2")
    conn.close()
    with pytest.raises(LedgerError, match="integrity"):
        read_ledger(db, k)


def test_another_key_fails_the_check(tmp_path: Path) -> None:
    _, db, _ = ledger(tmp_path)
    other = tmp_path / "other.key"
    other.write_bytes(b"o" * 32)
    with pytest.raises(LedgerError, match="integrity"):
        read_ledger(db, other)


def test_no_key_signs_nothing(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "runs.db")
    assert reg.sign("r1", "approved", arm="") is False
    assert read_ledger(tmp_path / "runs.db", key(tmp_path)) == []


@pytest.mark.parametrize("git", ["dir", "file"])
def test_a_key_inside_a_work_tree_is_refused(tmp_path: Path, git: str) -> None:
    tree = tmp_path / "checkout"
    tree.mkdir()
    if git == "dir":
        subprocess.run(["git", "init", "-q", str(tree)], check=True)
    else:
        pointer = "gitdir: /elsewhere\n"
        (tree / ".git").write_text(pointer, encoding="utf-8")  # a new file, not one git made
    inside = tree / "ledger.key"
    inside.write_bytes(b"k" * 32)
    with pytest.raises(LedgerError, match="work tree"):
        Registry(tmp_path / "state" / "runs.db", key_file=inside)
    with pytest.raises(LedgerError, match="work tree"):
        read_ledger(tmp_path / "state" / "runs.db", inside)


@pytest.mark.parametrize("content", [b"", b"short"])
def test_a_short_key_is_refused(tmp_path: Path, content: bytes) -> None:
    k = tmp_path / "ledger.key"
    k.write_bytes(content)
    with pytest.raises(LedgerError, match="at least 32"):
        Registry(tmp_path / "runs.db", key_file=k)


def test_a_missing_key_is_refused(tmp_path: Path) -> None:
    with pytest.raises(LedgerError, match="not found"):
        read_ledger(tmp_path / "runs.db", tmp_path / "nope.key")


def test_a_failed_write_signs_nothing_and_does_not_raise(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "runs.db", key_file=key(tmp_path))
    with sqlite3.connect(tmp_path / "runs.db") as conn:
        conn.execute("DROP TABLE ledger")
    conn.close()
    assert reg.sign("r1", "approved", arm="") is False


# --- the gates sign each stage ---------------------------------------------------------


def events(db: Path, k: Path, run_id: str) -> list[tuple[str, dict[str, object]]]:
    return [(r.event, r.detail) for r in read_ledger(db, k) if r.run_id == run_id]


@pytest.mark.scenario("Gates sign each stage")
def test_a_passing_run_signs_every_stage(toy: Project, tmp_path: Path) -> None:  # noqa: F811
    k = key(tmp_path)
    run = run_graph(
        copy_project(toy, tmp_path / "p"), tmp_path, cooperative(), _approve_when_asked(),
        key_file=k, arm="no-reflect",
    )  # fmt: skip
    assert run.result.startswith("PASS"), run.result
    got = events(tmp_path / "runs.db", k, run.run_id)
    assert [e for e, _ in got] == ["approved", "handoff", "seeds", "job", "gate", "end"]
    assert got[5][1] == {"rows": 5}  # the end marker counts the stage rows before it
    assert got[0][1]["arm"] == "no-reflect"
    assert got[1][1]["result"] == "accepted"
    assert got[2][1] == {"seeds": [3, 4, 5, 6, 7]}  # the toy's seeds, signed before the job
    assert got[3][1]["result"] == "pass"
    gate = got[4][1]
    assert gate["result"] == "pass" and isinstance(gate["mean_improvement"], float)
    assert gate["code_sha"] == got[1][1]["sha"]


def test_a_refused_handoff_is_signed(toy: Project, tmp_path: Path) -> None:  # noqa: F811
    k = key(tmp_path)
    run = run_graph(
        copy_project(toy, tmp_path / "p"), tmp_path,
        cooperative(implementer=implement(_rewrite_judge)), _approve_when_asked(), key_file=k,
    )  # fmt: skip
    assert run.result.startswith("FAIL"), run.result
    got = events(tmp_path / "runs.db", k, run.run_id)
    assert [e for e, _ in got] == ["approved", "handoff", "job", "end"]
    assert got[1][1]["result"] == "refused" and "protected" in str(got[1][1]["reason"])
    assert got[2][1]["result"] == "fail"


@pytest.mark.scenario("A pass row from before labels reads as exploratory")
def test_a_pass_row_from_before_labels_reads_as_exploratory(tmp_path: Path) -> None:
    """Steering's item 5a: the registry's pass row carries the result's label. A registry
    written before the column existed gets it on opening, and its old rows read as
    exploratory, as a gate artifact without a label does; a new row must name its label."""
    db = tmp_path / "runs.db"
    with sqlite3.connect(db) as con:
        con.execute(
            "CREATE TABLE experiments(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL,"
            " change TEXT NOT NULL, ts REAL NOT NULL, code_sha TEXT NOT NULL,"
            " evidence_sha TEXT NOT NULL, evidence_path TEXT NOT NULL, metric TEXT NOT NULL,"
            " mean_improvement REAL NOT NULL, min_improvement REAL NOT NULL,"
            " verdict TEXT NOT NULL)"
        )
        con.execute(
            "INSERT INTO experiments(run_id, change, ts, code_sha, evidence_sha, evidence_path,"
            " metric, mean_improvement, min_improvement, verdict)"
            " VALUES('old', 'c', 1, 'a', 'b', 'p', 'accuracy', 0.2, 0.15, 'pass')"
        )
    con.close()
    reg = Registry(db)
    assert [(r["run_id"], r.get("label")) for r in reg.rows()] == [("old", "exploratory")]
    row = {
        "run_id": "new", "change": "c", "code_sha": "a", "evidence_sha": "b",
        "evidence_path": "p", "metric": "accuracy", "mean_improvement": 0.2,
        "min_improvement": 0.15, "verdict": "pass",
    }  # fmt: skip
    with pytest.raises(ValueError, match="label"):
        reg.record(**row)
    with pytest.raises(ValueError, match="label"):
        reg.record(**row, label="confirmed")
    reg.record(**row, label="confirmatory")
    assert [r["label"] for r in Registry(db).rows()] == ["exploratory", "confirmatory"]
