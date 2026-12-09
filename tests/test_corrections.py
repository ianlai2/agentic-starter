"""scripts/corrections.py: parse the Corrections log across changes."""

from __future__ import annotations

from pathlib import Path

import pytest

import corrections as c

CLASSES = "platform — OS or filesystem differences\nleakage — train/test leakage\n"


def _change(root: Path, rel: str, body: str) -> None:
    path = root / "openspec" / "changes" / rel / "notes.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def _classes(root: Path) -> Path:
    path = root / "classes.txt"
    path.write_text(CLASSES, encoding="utf-8")
    return path


def test_parses_entries_only_inside_corrections_section(tmp_path: Path) -> None:
    _change(
        tmp_path,
        "a",
        "# Notes\n\n## Corrections\n\n<!-- comment -->\n"
        "- [platform] symlinks broke on Windows → copy fallback\n\n"
        "## Handoffs\n- [leakage] not a correction, wrong section → ignored\n",
    )
    found = c.collect(tmp_path)
    assert [(x.cls, x.what, x.fix) for x in found.corrections] == [
        ("platform", "symlinks broke on Windows", "copy fallback")
    ]
    assert found.malformed == []


def test_archived_changes_are_included(tmp_path: Path) -> None:
    _change(tmp_path, "a", "## Corrections\n- [leakage] one → fixed\n")
    _change(tmp_path, "archive/2026-01-01-b", "## Corrections\n- [leakage] two -> fixed\n")
    counts = c.count(c.collect(tmp_path).corrections)
    assert counts["leakage"] == 2


def test_malformed_lines_are_reported(tmp_path: Path) -> None:
    _change(
        tmp_path, "a", "## Corrections\n- platform without brackets → x\n- [leakage] no arrow\n"
    )
    found = c.collect(tmp_path)
    assert found.corrections == []
    assert len(found.malformed) == 2
    assert "notes.md:2" in found.malformed[0]


@pytest.mark.scenario("Unknown class")
def test_unknown_class_message_names_the_fix(tmp_path: Path) -> None:
    _change(tmp_path, "a", "## Corrections\n- [leak] synonym of leakage → fixed\n")
    problems = c.check(tmp_path, _classes(tmp_path))
    assert len(problems) == 1
    assert "leak" in problems[0]
    assert "reuse an existing class or add" in problems[0]
    assert "correction-classes.txt" in problems[0] or "classes.txt" in problems[0]


def test_known_classes_pass(tmp_path: Path) -> None:
    _change(tmp_path, "a", "## Corrections\n- [leakage] fine → fixed\n")
    assert c.check(tmp_path, _classes(tmp_path)) == []


def test_repo_class_list_covers_repo_corrections() -> None:
    from paths import REPO_ROOT

    assert c.check(REPO_ROOT, REPO_ROOT / "scripts" / "correction-classes.txt") == []
