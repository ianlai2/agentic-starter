"""scripts/governance.py: the rule → enforcement table and the twice rule."""

from __future__ import annotations

from pathlib import Path

import governance as g
from conftest import REPO_ROOT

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


def test_table_paths_exist(tmp_path: Path) -> None:
    assert g.check_table(_repo(tmp_path, GOOD_ROW)) == []
    bad = "| Rule B | — | test | `scripts/gone.sh` | `tests/test_x.py::test_real` |\n"
    problems = g.check_table(_repo(tmp_path / "b", bad))
    assert len(problems) == 1
    assert "Rule B" in problems[0] and "scripts/gone.sh" in problems[0]


def test_table_tests_exist(tmp_path: Path) -> None:
    bad = "| Rule C | — | test | `scripts/check.sh` | `tests/test_x.py::test_missing` |\n"
    problems = g.check_table(_repo(tmp_path, bad))
    assert len(problems) == 1
    assert "Rule C" in problems[0] and "test_missing" in problems[0]


def test_table_must_exist(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_text("# AGENTS.md\n", encoding="utf-8")
    assert "no rule → enforcement table" in g.check_table(tmp_path)[0]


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


def test_pr_template_has_review_fields() -> None:
    text = (REPO_ROOT / ".github" / "pull_request_template.md").read_text(encoding="utf-8")
    for field in ["Reviewing vendor:", "Verdict (PASS/FAIL):", "Head SHA:"]:
        assert field in text, f"PR template is missing '{field}'"
