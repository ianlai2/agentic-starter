"""bind's fail-closed paths and its check of the committed pre-registration."""

from __future__ import annotations

from pathlib import Path

import pytest

from experiment_graph import bind


def test_committed_threshold_must_agree_with_the_approved_text(tmp_path: Path) -> None:
    (tmp_path / "threshold.toml").write_text('metric = "accuracy"\nmin_improvement = 0.01\n')
    assert bind._committed_preregistration(tmp_path, ["threshold.toml"], "accuracy", 0.01) == []
    found = bind._committed_preregistration(tmp_path, ["threshold.toml"], "accuracy", 0.05)
    assert len(found) == 1 and "min_improvement 0.01" in found[0], found
    found = bind._committed_preregistration(tmp_path, ["threshold.toml"], "auc", 0.01)
    assert len(found) == 1 and "metric 'accuracy'" in found[0], found


def test_unreadable_committed_threshold_is_a_problem(tmp_path: Path) -> None:
    (tmp_path / "threshold.toml").write_text("min_improvement = = 1\n")
    found = bind._committed_preregistration(tmp_path, ["threshold.toml"], "accuracy", 0.01)
    assert found and "can't be read" in found[0]
    found = bind._committed_preregistration(tmp_path, ["missing.toml"], "accuracy", 0.01)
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
    found = bind._committed_preregistration(tmp_path, ["threshold.toml"], "accuracy", 0.01)
    assert len(found) == 1 and "doesn't state ['min_improvement']" in found[0], found
