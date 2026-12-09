"""bind's fail-closed paths and its check of the committed pre-registration."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from experiment_graph import bind, gates
from paths import REPO_ROOT

THRESHOLD = 'metric = "accuracy"\nmin_improvement = 0.01\nhigher_is_better = true\n'


def test_committed_threshold_must_agree_with_the_approved_text(tmp_path: Path) -> None:
    (tmp_path / "threshold.toml").write_text(THRESHOLD)
    assert (
        bind._committed_preregistration(tmp_path, ["threshold.toml"], "accuracy", 0.01, True) == []
    )
    found = bind._committed_preregistration(tmp_path, ["threshold.toml"], "accuracy", 0.05, True)
    assert len(found) == 1 and "min_improvement 0.01" in found[0], found
    found = bind._committed_preregistration(tmp_path, ["threshold.toml"], "auc", 0.01, True)
    assert len(found) == 1 and "metric 'accuracy'" in found[0], found
    found = bind._committed_preregistration(tmp_path, ["threshold.toml"], "accuracy", 0.01, False)
    assert len(found) == 1 and "higher_is_better True" in found[0], found


def test_unreadable_committed_threshold_is_a_problem(tmp_path: Path) -> None:
    (tmp_path / "threshold.toml").write_text("min_improvement = = 1\n")
    found = bind._committed_preregistration(tmp_path, ["threshold.toml"], "accuracy", 0.01, True)
    assert found and "can't be read" in found[0]
    found = bind._committed_preregistration(tmp_path, ["missing.toml"], "accuracy", 0.01, True)
    assert found and "can't be read" in found[0]


@pytest.mark.parametrize("evidence", [None, [], "x", 3])
def test_evidence_that_is_not_an_object_is_a_problem(tmp_path: Path, evidence: object) -> None:
    assert bind.problems(tmp_path, evidence, "accuracy", [3], tmp_path) == [
        "the evidence is not a JSON object"
    ]


def test_a_base_without_settings_is_a_problem(tmp_path: Path) -> None:
    found = bind.problems(tmp_path, {}, "accuracy", [3], tmp_path)
    assert len(found) == 1 and "approved base's settings" in found[0], found


@pytest.mark.parametrize("text", ["", "{not json", "[1, 2]"])
def test_cli_fails_on_empty_or_unparseable_evidence(
    tmp_path: Path, text: str, capsys: pytest.CaptureFixture[str]
) -> None:
    evidence = tmp_path / "evidence.json"
    evidence.write_text(text)
    argv = ["--base", str(tmp_path), "--evidence", str(evidence), "--metric", "accuracy"]
    assert bind.main([*argv, "--seeds", "3"]) == 1
    assert "✗" in capsys.readouterr().out


def test_a_toml_preregistration_must_state_what_it_fixes(tmp_path: Path) -> None:
    (tmp_path / "threshold.toml").write_text('metric = "accuracy"\n')
    found = bind._committed_preregistration(tmp_path, ["threshold.toml"], "accuracy", 0.01, True)
    assert len(found) == 1 and "doesn't state ['min_improvement', 'higher_is_better']" in found[0]


def _run_bind(tmp_path: Path, env: dict[str, str]) -> subprocess.CompletedProcess[bytes]:
    evidence = tmp_path / "evidence.json"
    evidence.write_text("[]")
    argv, _ = gates.trusted_python(
        sys.executable, REPO_ROOT, "experiment_graph.bind",
        "--base", str(tmp_path), "--evidence", str(evidence), "--metric", "m", "--seeds", "3",
    )  # fmt: skip
    kit = str(REPO_ROOT / "kits" / "ml")  # an adopted project has ml_checks at its root
    env = {**env, "PYTHONPATH": os.pathsep.join([env["PYTHONPATH"], kit])}
    return subprocess.run(argv, cwd=REPO_ROOT, env=env, capture_output=True, timeout=120)


def test_bind_reports_on_a_console_that_cannot_show_check_marks(tmp_path: Path) -> None:
    """Windows CI: with a cp1252 stdout, printing ✗ raised UnicodeEncodeError, so the
    binding read as a crash instead of naming the problem."""
    _, env = gates.trusted_python(sys.executable, REPO_ROOT, "experiment_graph.bind")
    res = _run_bind(tmp_path, {**env, "PYTHONIOENCODING": "cp1252"})
    out = res.stdout.decode("cp1252") + res.stderr.decode("cp1252", errors="replace")
    assert res.returncode == 1 and "Traceback" not in out, out
    assert "the evidence is not a JSON object" in out, out


def test_children_of_the_graph_write_utf8(tmp_path: Path) -> None:
    _, env = gates.trusted_python(sys.executable, REPO_ROOT, "experiment_graph.bind")
    assert env["PYTHONIOENCODING"] == "utf-8"
    res = _run_bind(tmp_path, env)
    assert "✗ the evidence is not a JSON object" in res.stdout.decode("utf-8"), res
