"""scripts/governance.py: the rule → enforcement table and the twice rule."""

from __future__ import annotations

from pathlib import Path

import pytest

import governance as g
from paths import REPO_ROOT

HEADER = (
    "# AGENTS.md\n\n## Rule → enforcement\n\n"
    "| Rule | Class | Layer | Enforced by | Proven by |\n|---|---|---|---|---|\n"
)


def _repo(tmp_path: Path, rows: str, notes: str = "") -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "AGENTS.md").write_text(HEADER + rows + "\n## Next section\n", encoding="utf-8")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "check.sh").write_text("true\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_x.py").write_text("def test_real() -> None:\n    pass\n")
    if notes:
        path = tmp_path / "openspec" / "changes" / "c" / "notes.md"
        path.parent.mkdir(parents=True)
        path.write_text(notes, encoding="utf-8")
    return tmp_path


GOOD_ROW = "| Rule A | leakage | test | `scripts/check.sh` | `tests/test_x.py::test_real` |\n"


def test_repo_table_is_valid() -> None:
    assert g.check_table(REPO_ROOT) == []


@pytest.mark.scenario("Dangling enforcement reference")
def test_table_paths_exist(tmp_path: Path) -> None:
    assert g.check_table(_repo(tmp_path, GOOD_ROW)) == []
    bad = "| Rule B | — | test | `scripts/gone.sh` | `tests/test_x.py::test_real` |\n"
    problems = g.check_table(_repo(tmp_path / "b", bad))
    assert len(problems) == 1
    assert "Rule B" in problems[0] and "scripts/gone.sh" in problems[0]


@pytest.mark.scenario("Dangling enforcement reference")
def test_table_tests_exist(tmp_path: Path) -> None:
    bad = "| Rule C | — | test | `scripts/check.sh` | `tests/test_x.py::test_missing` |\n"
    problems = g.check_table(_repo(tmp_path, bad))
    assert len(problems) == 1
    assert "Rule C" in problems[0] and "test_missing" in problems[0]


def test_table_must_exist(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_text("# AGENTS.md\n", encoding="utf-8")
    assert "no rule → enforcement table" in g.check_table(tmp_path)[0]


@pytest.mark.scenario("First occurrence is allowed")
@pytest.mark.scenario("Second occurrence without a check")
def test_repeated_class_needs_row(tmp_path: Path) -> None:
    twice = "## Corrections\n- [shape] one → fixed\n- [shape] two → fixed\n"
    problems = g.check_repeated(_repo(tmp_path, GOOD_ROW, twice))
    assert len(problems) == 1
    assert "shape" in problems[0] and "add a check" in problems[0]

    once = "## Corrections\n- [shape] one → fixed\n"
    assert g.check_repeated(_repo(tmp_path / "once", GOOD_ROW, once)) == []

    covered = "## Corrections\n- [leakage] one → fixed\n- [leakage] two → fixed\n"
    assert g.check_repeated(_repo(tmp_path / "covered", GOOD_ROW, covered)) == []


def test_repo_has_no_uncovered_repeated_class() -> None:
    assert g.check_repeated(REPO_ROOT) == []


@pytest.mark.scenario("PR template asks for the verdict")
def test_pr_template_has_review_fields() -> None:
    text = (REPO_ROOT / ".github" / "pull_request_template.md").read_text(encoding="utf-8")
    for field in ["Reviewing vendor:", "Verdict (PASS/FAIL):", "Head SHA:"]:
        assert field in text, f"PR template is missing '{field}'"


# --- every spec scenario names its test ---------------------------------------------

SPEC = (
    "## ADDED Requirements\n\n### Requirement: R\nText SHALL hold.\n\n"
    "#### Scenario: Evidence at a later commit\n- **GIVEN** a\n- **WHEN** b\n- **THEN** c\n"
)


def _spec_repo(tmp_path: Path, test_body: str, tasks: str = "- [x] 1.1 done\n") -> Path:
    change = tmp_path / "openspec" / "changes" / "c"
    (change / "specs" / "cap").mkdir(parents=True)
    (change / "specs" / "cap" / "spec.md").write_text(SPEC, encoding="utf-8")
    (change / "tasks.md").write_text(tasks, encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_y.py").write_text(test_body, encoding="utf-8")
    return tmp_path


MARKED = '@pytest.mark.scenario("Evidence at a later commit")\ndef test_y() -> None:\n    pass\n'


@pytest.mark.scenario("Scenario with no test")
def test_scenario_without_a_test_is_reported(tmp_path: Path) -> None:
    root = _spec_repo(tmp_path, "def test_y() -> None:\n    pass\n")
    problems = g.check_scenarios(root)
    assert len(problems) == 1
    assert "Evidence at a later commit" in problems[0]
    assert '@pytest.mark.scenario("Evidence at a later commit")' in problems[0]


def test_marked_scenario_passes(tmp_path: Path) -> None:
    assert g.check_scenarios(_spec_repo(tmp_path, MARKED)) == []


def test_marker_for_a_scenario_that_no_longer_exists(tmp_path: Path) -> None:
    root = _spec_repo(tmp_path, MARKED.replace("later commit", "renamed thing"))
    problems = g.check_scenarios(root)
    assert any("renamed thing" in p and "no scenario" in p for p in problems)


def test_unfinished_change_is_not_checked_yet(tmp_path: Path) -> None:
    root = _spec_repo(tmp_path, "def test_y() -> None:\n    pass\n", tasks="- [ ] 1.1 todo\n")
    assert g.check_scenarios(root) == []
    assert len(g.check_scenarios(root, include_unfinished=True)) == 1


def test_ci_workflow_comment_counts(tmp_path: Path) -> None:
    root = _spec_repo(tmp_path, "def test_y() -> None:\n    pass\n")
    (root / ".github" / "workflows").mkdir(parents=True)
    (root / ".github" / "workflows" / "ci.yml").write_text(
        "jobs: {}  # scenario: Evidence at a later commit\n", encoding="utf-8"
    )
    assert g.check_scenarios(root) == []


def test_repo_scenarios_all_name_a_test() -> None:
    assert g.check_scenarios(REPO_ROOT) == []


# --- steering code review at 3f759b1 (defect 6) -------------------------------------


def test_indented_row_is_an_error_not_the_end_of_the_table(tmp_path: Path) -> None:
    rows = GOOD_ROW + "  | Rule B | — | test | `scripts/gone.sh` | `tests/test_x.py::test_real` |\n"
    problems = g.check_table(_repo(tmp_path, rows))
    assert any("Rule B" in p for p in problems), problems


def test_row_with_wrong_cell_count_is_an_error(tmp_path: Path) -> None:
    rows = GOOD_ROW + "| Rule C | — | test | `scripts/gone.sh` |\n"
    problems = g.check_table(_repo(tmp_path, rows))
    assert any("Rule C" in p and "5 cells" in p for p in problems), problems


def test_text_between_rows_does_not_hide_later_rows(tmp_path: Path) -> None:
    rows = (
        GOOD_ROW
        + "\nsome note\n\n"
        + "| Rule D | — | test | `scripts/gone.sh` | `tests/test_x.py::test_real` |\n"
    )
    problems = g.check_table(_repo(tmp_path, rows))
    assert any("Rule D" in p for p in problems), problems


# --- steering batch-2 review (governance.py:54, :58) ---------------------------------


def test_row_without_leading_pipe_is_an_error(tmp_path: Path) -> None:
    rows = GOOD_ROW + "Rule F | — | test | `scripts/gone.sh` | `tests/test_x.py::test_real` |\n"
    problems = g.check_table(_repo(tmp_path, rows))
    assert any("Rule F" in p and "|" in p for p in problems), problems


def test_row_of_empty_cells_is_an_error_not_a_separator(tmp_path: Path) -> None:
    rows = GOOD_ROW + "|  |  |  |  |  |\n"
    problems = g.check_table(_repo(tmp_path, rows))
    assert any("empty" in p for p in problems), problems


def test_proven_by_must_name_a_test(tmp_path: Path) -> None:
    rows = "| Rule E | — | test | `scripts/check.sh` | `tests/test_x.py` |\n"
    problems = g.check_table(_repo(tmp_path, rows))
    assert any("Rule E" in p and "::" in p for p in problems), problems


def test_scenarios_at_any_heading_level_count(tmp_path: Path) -> None:
    root = _spec_repo(tmp_path, "def test_y() -> None:\n    pass\n")
    spec = root / "openspec" / "changes" / "c" / "specs" / "cap" / "spec.md"
    spec.write_text(spec.read_text().replace("#### Scenario:", "### Scenario:"))
    assert len(g.check_scenarios(root)) == 1
