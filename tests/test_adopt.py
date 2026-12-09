"""scripts/adopt.sh: language-agnostic by default, never overwrites, works on Windows."""

from __future__ import annotations

from pathlib import Path

from adopt_helpers import GRAPH_ONLY_PATHS, PYTHON_SUFFIXES, run_adopt, tracked_files


def test_plain_adopt_adds_no_python_or_graph(scratch_repo: Path) -> None:
    result = run_adopt(scratch_repo)
    assert result.returncode == 0, result.stdout + result.stderr

    python_files = [p for p in tracked_files(scratch_repo) if p.suffix in PYTHON_SUFFIXES]
    assert python_files == [], (
        "A plain adopt.sh must stay language-agnostic, but it added Python files: "
        f"{python_files}. Move them behind --with-graph."
    )
    graph_paths = [p for p in GRAPH_ONLY_PATHS if (scratch_repo / p).exists()]
    assert graph_paths == [], (
        f"A plain adopt.sh added {graph_paths}, which belong behind --with-graph."
    )
    assert (scratch_repo / "AGENTS.md").is_file()


def test_adopt_preserves_existing_files(scratch_repo: Path) -> None:
    from adopt_helpers import file_hashes

    (scratch_repo / "AGENTS.md").write_text("# my agents file\n")
    (scratch_repo / "CLAUDE.md").write_text("# my claude file\n")
    (scratch_repo / ".gitignore").write_text("node_modules/\n")
    (scratch_repo / ".gemini").mkdir()
    (scratch_repo / ".gemini" / "settings.json").write_text('{"mine": true}\n')
    (scratch_repo / "src").mkdir()
    (scratch_repo / "src" / "main.go").write_text("package main\n")
    before = file_hashes(scratch_repo)

    result = run_adopt(scratch_repo)
    assert result.returncode == 0, result.stdout + result.stderr

    after = file_hashes(scratch_repo)
    changed = [p for p, h in before.items() if after.get(p) != h and p != Path(".gitignore")]
    assert changed == [], f"adopt.sh modified existing files: {changed}"
    gitignore = (scratch_repo / ".gitignore").read_text()
    assert gitignore.startswith("node_modules/\n"), "adopt.sh may only append to .gitignore"
    assert ".worktrees/" in gitignore
    for name in ["AGENTS.md", "CLAUDE.md", ".gemini/settings.json"]:
        assert f"{name} exists" in result.stdout, result.stdout


def _frontmatter(skill_md: Path) -> dict[str, str]:
    text = skill_md.read_text(encoding="utf-8")
    assert text.startswith("---\n"), f"{skill_md} has no frontmatter (a broken symlink stub?)"
    block = text.split("---\n", 2)[1]
    fields = {}
    for line in block.splitlines():
        key, sep, value = line.partition(":")
        if sep and not line.startswith(" "):
            fields[key.strip()] = value.strip()
    return fields


def _assert_claude_skills_readable(repo: Path) -> list[Path]:
    skills = sorted((repo / ".claude" / "skills").iterdir())
    assert skills, "adopt.sh installed no Claude Code skills"
    for skill in skills:
        skill_md = skill / "SKILL.md"
        assert skill_md.is_file(), f"{skill_md} is not a readable file"
        fields = _frontmatter(skill_md)
        assert fields.get("name") and fields.get("description"), f"{skill_md}: {fields}"
    return skills


def test_skills_are_readable_files(scratch_repo: Path) -> None:
    result = run_adopt(scratch_repo)
    assert result.returncode == 0, result.stdout + result.stderr
    _assert_claude_skills_readable(scratch_repo)


def test_copies_when_symlinks_unsupported(scratch_repo: Path) -> None:
    result = run_adopt(scratch_repo, env={"AGENTIC_STARTER_NO_SYMLINKS": "1"})
    assert result.returncode == 0, result.stdout + result.stderr
    skills = _assert_claude_skills_readable(scratch_repo)
    linked = [s.name for s in skills if s.is_symlink()]
    assert linked == [], f"symlinks were left in place without symlink support: {linked}"


def test_adopted_agents_md_has_empty_enforcement_table(scratch_repo: Path) -> None:
    import governance
    from conftest import REPO_ROOT

    result = run_adopt(scratch_repo)
    assert result.returncode == 0, result.stdout + result.stderr
    text = (scratch_repo / "AGENTS.md").read_text(encoding="utf-8")
    rows = governance.parse_table(text)
    assert rows == [], (
        f"a new project should start with no rows, got {[r.rule for r in rows or []]}"
    )
    assert governance.check_table(scratch_repo) == []
    assert "template-only" not in text
    assert "scripts/governance.py" not in text, "plain projects don't get governance.py"
    template_rows = governance.parse_table((REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8"))
    assert template_rows, "the template's own table must keep its rows"
