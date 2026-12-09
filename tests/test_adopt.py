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
