"""scripts/adopt.sh: language-agnostic by default, never overwrites, works on Windows."""

from __future__ import annotations

from pathlib import Path

import pytest

from adopt_helpers import GRAPH_ONLY_PATHS, PYTHON_SUFFIXES, run_adopt, tracked_files
from paths import REPO_ROOT


@pytest.mark.scenario("Adopt without the flag")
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


@pytest.mark.scenario("Adopt on a filesystem without symlinks")
def test_copies_when_symlinks_unsupported(scratch_repo: Path) -> None:
    result = run_adopt(scratch_repo, env={"AGENTIC_STARTER_NO_SYMLINKS": "1"})
    assert result.returncode == 0, result.stdout + result.stderr
    skills = _assert_claude_skills_readable(scratch_repo)
    linked = [s.name for s in skills if s.is_symlink()]
    assert linked == [], f"symlinks were left in place without symlink support: {linked}"


@pytest.mark.scenario("Fresh project table")
def test_adopted_agents_md_has_empty_enforcement_table(scratch_repo: Path) -> None:
    import governance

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


WITH_GRAPH_FILES = [
    "ml_checks/__init__.py",
    "ml_checks/leakage.py",
    "ml_checks/verify.py",
    "experiments/README.md",
    "experiments/verify.toml",
    ".agents/skills/verify-experiment/SKILL.md",
    "openspec/schemas/ml-experiment/schema.yaml",
    "openspec/schemas/ml-experiment/templates/experiment.md",
    "scripts/governance.py",
    "scripts/corrections.py",
]


@pytest.mark.scenario("Adopt with the flag")
def test_with_graph_installs_kit(scratch_repo: Path) -> None:
    result = run_adopt(scratch_repo, "--with-graph")
    assert result.returncode == 0, result.stdout + result.stderr
    missing = [f for f in WITH_GRAPH_FILES if not (scratch_repo / f).is_file()]
    assert missing == [], f"--with-graph did not install {missing}"
    assert not list(scratch_repo.rglob("__pycache__")), "copied __pycache__ into the project"
    config = (scratch_repo / "openspec" / "config.yaml").read_text()
    assert "schema: ml-experiment" in config
    skills = _assert_claude_skills_readable(scratch_repo)
    assert "verify-experiment" in [s.name for s in skills]


def test_with_graph_copies_skill_without_symlinks(scratch_repo: Path) -> None:
    result = run_adopt(scratch_repo, "--with-graph", env={"AGENTIC_STARTER_NO_SYMLINKS": "1"})
    assert result.returncode == 0, result.stdout + result.stderr
    skill = scratch_repo / ".claude" / "skills" / "verify-experiment"
    assert skill.is_dir() and not skill.is_symlink()
    assert _frontmatter(skill / "SKILL.md")["name"] == "verify-experiment"


@pytest.mark.scenario("Existing files are preserved")
def test_with_graph_never_overwrites(scratch_repo: Path) -> None:
    from adopt_helpers import file_hashes

    (scratch_repo / "AGENTS.md").write_text("# mine\n")
    (scratch_repo / "experiments").mkdir()
    (scratch_repo / "experiments" / "README.md").write_text("# my experiments\n")
    (scratch_repo / "ml_checks").mkdir()
    (scratch_repo / "ml_checks" / "__init__.py").write_text("# my own package\n")
    (scratch_repo / "openspec").mkdir()
    (scratch_repo / "openspec" / "config.yaml").write_text("schema: spec-driven\n")
    before = file_hashes(scratch_repo)

    result = run_adopt(scratch_repo, "--with-graph")
    assert result.returncode == 0, result.stdout + result.stderr
    after = file_hashes(scratch_repo)
    changed = [p for p, h in before.items() if after.get(p) != h]
    assert changed == [], f"--with-graph modified existing files: {changed}"
    assert not (scratch_repo / "ml_checks" / "leakage.py").exists(), "merged into an existing dir"
    out = result.stdout + result.stderr
    for name in ["experiments/README.md", "ml_checks", "openspec/config.yaml"]:
        assert name in out, f"no skip notice for {name}:\n{out}"


def test_with_graph_project_validates(scratch_repo: Path) -> None:
    import shutil
    import subprocess

    assert run_adopt(scratch_repo, "--with-graph").returncode == 0
    # On Windows npm installs openspec.cmd, which a bare "openspec" doesn't find.
    openspec = shutil.which("openspec")
    assert openspec, "openspec CLI not on PATH"
    result = subprocess.run(
        [openspec, "validate", "--all"], cwd=scratch_repo, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stdout + result.stderr


def _template_without_graph(dest: Path) -> Path:
    """A copy of this template as it was before experiment-graph (no graph/, experiment_graph/)."""
    import shutil

    skip = {".git", ".venv", "graph", "experiment_graph", ".worktrees", "node_modules"}
    caches = {"__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache"}
    shutil.copytree(
        REPO_ROOT,
        dest,
        ignore=lambda d, names: [
            n for n in names if n in caches or (Path(d) == REPO_ROOT and n in skip)
        ],
    )
    return dest


@pytest.mark.scenario("Graph not yet available")
def test_with_graph_notice_without_graph(scratch_repo: Path, tmp_path: Path) -> None:
    template = _template_without_graph(tmp_path / "template")
    result = run_adopt(scratch_repo, "--with-graph", template=template)
    assert result.returncode == 0, result.stderr
    assert "graph/ arrives with the experiment-graph change" in result.stderr
    assert (scratch_repo / "ml_checks").is_dir()
    assert not (scratch_repo / "graph").exists()


@pytest.mark.scenario("Adopting with the graph")
def test_with_graph_installs_the_graph(scratch_repo: Path) -> None:
    result = run_adopt(scratch_repo, "--with-graph")
    assert result.returncode == 0, result.stderr
    assert "arrives with the experiment-graph change" not in result.stderr
    assert (scratch_repo / "graph" / "agentgraph" / "core").is_dir()
    assert (scratch_repo / "experiment_graph" / "gates.py").is_file()
    assert (scratch_repo / "vendor" / "graph.json").is_file()
    assert (scratch_repo / "experiments" / "routing.toml").is_file()
    ignored = (scratch_repo / ".gitignore").read_text(encoding="utf-8").splitlines()
    for line in (".agentgraph-job.json", "data/agentgraph.db*", "data/runs.db*"):
        assert line in ignored, f"{line} missing from .gitignore"


def test_with_graph_keeps_a_gitignore_without_final_newline(scratch_repo: Path) -> None:
    (scratch_repo / ".gitignore").write_text("secrets.env", encoding="utf-8")
    assert run_adopt(scratch_repo, "--with-graph").returncode == 0
    ignored = (scratch_repo / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "secrets.env" in ignored and ".agentgraph-job.json" in ignored


def test_unknown_flag_is_rejected(scratch_repo: Path) -> None:
    result = run_adopt(scratch_repo, "--with-grpah")
    assert result.returncode != 0
    assert "unknown option" in result.stderr


# OpenSpec owns and regenerates these; everything else adopt.sh writes must be preserved.
OPENSPEC_MANAGED = (
    ".agents/skills/openspec",
    ".claude/skills/openspec",
    ".agents/skills/.openspec",
)


def _written_by_adopt(tmp: Path, *args: str) -> list[Path]:
    import subprocess

    probe = tmp / "probe"
    probe.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=probe, check=True)
    assert run_adopt(probe, *args).returncode == 0
    return [
        p
        for p in tracked_files(probe)
        if not p.as_posix().startswith(OPENSPEC_MANAGED) and p != Path(".gitignore")
    ]


def test_adopt_never_overwrites_any_file_it_writes(scratch_repo: Path) -> None:
    """Generic guard: pre-create every file adopt.sh (with --with-graph) can write."""
    from adopt_helpers import file_hashes

    written = _written_by_adopt(scratch_repo.parent, "--with-graph")
    assert len(written) > 20
    for rel in written:
        (scratch_repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (scratch_repo / rel).write_text(f"pre-existing {rel.as_posix()}\n")
    before = file_hashes(scratch_repo)

    result = run_adopt(scratch_repo, "--with-graph")
    assert result.returncode == 0, result.stdout + result.stderr
    after = file_hashes(scratch_repo)
    changed = sorted(p.as_posix() for p, h in before.items() if after.get(p) != h)
    assert changed == [], f"adopt.sh overwrote files that already existed: {changed}"


@pytest.mark.scenario("openspec init fails")
def test_failed_init_restores_config_and_leaves_no_probe(
    scratch_repo: Path, tmp_path: Path
) -> None:
    import os
    import stat

    original = "schema: spec-driven\ncontext: mine\n"
    (scratch_repo / "openspec").mkdir()
    (scratch_repo / "openspec" / "config.yaml").write_text(original)
    fake_bin = tmp_path / "fake-bin"
    fake_bin.mkdir()
    fake = fake_bin / "openspec"
    fake.write_text(
        "#!/usr/bin/env bash\n"
        'if [[ "$1" == init ]]; then\n'
        '  echo "schema: clobbered" > "$2/openspec/config.yaml"\n'
        "  exit 1\n"
        "fi\n"
    )
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    result = run_adopt(
        scratch_repo, env={"PATH": f"{fake_bin.as_posix()}{os.pathsep}{os.environ['PATH']}"}
    )
    assert result.returncode != 0, "a failed openspec init must fail adopt.sh"
    assert (scratch_repo / "openspec" / "config.yaml").read_text() == original
    assert not list(scratch_repo.glob(".adopt-symlink-probe*"))


@pytest.mark.parametrize(
    "name",
    ["AGENTS.md", "CLAUDE.md", ".gemini/settings.json", ".gitignore", "openspec/config.yaml"],
)
@pytest.mark.scenario("Dangling symlink in the target")
def test_dangling_symlink_stops_adopt_before_any_write(
    scratch_repo: Path, tmp_path: Path, name: str
) -> None:
    target = tmp_path / "outside" / "target.md"
    link = scratch_repo / name
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symlinks not available")
    before = tracked_files(scratch_repo)
    result = run_adopt(scratch_repo)
    assert result.returncode != 0
    assert name in result.stderr and "symlink" in result.stderr
    assert link.is_symlink()
    assert not target.exists(), f"adopt.sh wrote through the {name} symlink to {target}"
    assert tracked_files(scratch_repo) == before, "adopt.sh wrote files before refusing"


@pytest.mark.parametrize("name", [".gitignore", "openspec/config.yaml"])
def test_a_file_adopt_rewrites_may_not_be_a_symlink(
    scratch_repo: Path, tmp_path: Path, name: str
) -> None:
    """Codex round 2: openspec init rewrites config.yaml and adopt copies the saved one
    back through whatever is at that path, so a link to a file outside the project is
    written to. A link is refused even when its target exists, as for .gitignore."""
    target = tmp_path / "outside" / "config.yaml"
    target.parent.mkdir()
    target.write_text("schema: spec-driven\n# the other project's own config\n")
    original = target.read_text()
    link = scratch_repo / name
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symlinks not available")
    before = tracked_files(scratch_repo)
    result = run_adopt(scratch_repo, "--with-graph")
    assert result.returncode != 0, result.stdout
    assert name in result.stderr and "symlink" in result.stderr, result.stderr
    assert target.read_text() == original, f"adopt.sh wrote through the {name} symlink"
    assert tracked_files(scratch_repo) == before, "adopt.sh wrote files before refusing"


@pytest.mark.scenario("Symlinked directory in the target")
@pytest.mark.parametrize(
    "directory",
    [
        ".claude",
        ".claude/skills",
        ".agents",
        "openspec",
        "openspec/changes",
        "scripts",
        "ml_checks",
    ],
)
def test_symlinked_directory_is_refused(scratch_repo: Path, tmp_path: Path, directory: str) -> None:
    """Review risk 20: a symlinked directory would let adopt's writes land outside the project."""
    outside = tmp_path / "outside"
    outside.mkdir()
    link = scratch_repo / directory
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks not available")
    result = run_adopt(scratch_repo, "--with-graph")
    assert result.returncode != 0
    assert directory in result.stderr and "symlink" in result.stderr
    assert list(outside.iterdir()) == [], "adopt.sh wrote through the directory symlink"


@pytest.mark.parametrize("directory", ["experiments", "ml_checks", "graph"])
def test_plain_adopt_accepts_symlinked_ml_directories(
    scratch_repo: Path, tmp_path: Path, directory: str
) -> None:
    """Plain adopt never writes to these, and a symlinked experiments/ is common in ML repos."""
    outside = tmp_path / "outside"
    outside.mkdir()
    try:
        (scratch_repo / directory).symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks not available")
    result = run_adopt(scratch_repo)
    assert result.returncode == 0, result.stderr
    assert list(outside.iterdir()) == []


def test_symlinked_gitignore_is_refused(scratch_repo: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside.gitignore"
    outside.write_text("node_modules/\n")
    try:
        (scratch_repo / ".gitignore").symlink_to(outside)
    except OSError:
        pytest.skip("symlinks not available")
    result = run_adopt(scratch_repo)
    assert result.returncode != 0
    assert ".gitignore" in result.stderr
    assert outside.read_text() == "node_modules/\n"


def test_with_graph_ignores_pycache_so_doctor_sees_a_clean_tree(scratch_repo: Path) -> None:
    import os
    import subprocess
    import sys

    assert run_adopt(scratch_repo, "--with-graph").returncode == 0
    subprocess.run(["git", "add", "-A"], cwd=scratch_repo, check=True)
    subprocess.run(["git", "commit", "-qm", "adopt"], cwd=scratch_repo, check=True)
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    result = subprocess.run(
        [sys.executable, "-m", "ml_checks.verify", "doctor"],
        cwd=scratch_repo,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert (scratch_repo / "ml_checks" / "__pycache__").is_dir(), "the adopted ml_checks ran"
    assert "uncommitted changes" not in result.stdout + result.stderr


def test_plain_adopt_does_not_add_python_ignores(scratch_repo: Path) -> None:
    assert run_adopt(scratch_repo).returncode == 0
    assert "__pycache__" not in (scratch_repo / ".gitignore").read_text()


@pytest.mark.parametrize("kind", ["dir", "file"])
def test_user_content_under_openspec_skill_names_is_moved_aside_not_deleted(
    scratch_repo: Path, kind: str
) -> None:
    entry = scratch_repo / ".claude" / "skills" / "openspec-propose"
    entry.parent.mkdir(parents=True)
    if kind == "dir":
        entry.mkdir()
        (entry / "my-notes.txt").write_text("mine\n")
    else:
        entry.write_text("my own file\n")
    result = run_adopt(scratch_repo, env={"AGENTIC_STARTER_NO_SYMLINKS": "1"})
    assert result.returncode == 0, result.stdout + result.stderr
    kept = [
        p
        for p in (scratch_repo / ".claude" / "skills").rglob("*")
        if p.is_file() and p.read_text(errors="replace") in ("mine\n", "my own file\n")
    ]
    assert kept, "adopt.sh deleted the user's content under .claude/skills/openspec-propose"
    assert (entry / "SKILL.md").is_file(), "the skill itself must still be installed"


def test_rerunning_adopt_leaves_openspec_skills_in_place(scratch_repo: Path) -> None:
    env = {"AGENTIC_STARTER_NO_SYMLINKS": "1"}
    assert run_adopt(scratch_repo, env=env).returncode == 0
    second = run_adopt(scratch_repo, env=env)
    assert second.returncode == 0, second.stdout + second.stderr
    assert not list(scratch_repo.glob(".*/skills/*.bak*")), "generated skills were moved aside"


@pytest.mark.parametrize("existed", [True, False])
def test_global_openspec_config_is_restored(scratch_repo: Path, existed: bool) -> None:
    import os

    config = Path(os.environ["XDG_CONFIG_HOME"]) / "openspec" / "config.json"
    original = '{\n  "featureFlags": {},\n  "profile": "core"\n}\n'
    if existed:
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(original)
    result = run_adopt(scratch_repo)
    assert result.returncode == 0, result.stdout + result.stderr
    if existed:
        assert config.read_text() == original
    else:
        assert not config.exists()
    assert "global OpenSpec config" in result.stdout


def test_global_openspec_config_is_never_changed(scratch_repo: Path, tmp_path: Path) -> None:
    """Batch-2 review: borrowing the global config and restoring it in an EXIT trap
    leaves it changed if adopt.sh is killed. It must not be touched at all, so a
    snapshot taken while `openspec init` runs must still equal the original."""
    import os
    import shutil

    config = Path(os.environ["XDG_CONFIG_HOME"]) / "openspec" / "config.json"
    original = '{\n  "featureFlags": {},\n  "profile": "core"\n}\n'
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(original)
    real = shutil.which("openspec")
    assert real, "openspec CLI not on PATH"
    shims = tmp_path / "shims"
    shims.mkdir()
    snapshot = tmp_path / "during-init.json"
    shim = shims / "openspec"
    shim.write_text(
        "#!/usr/bin/env bash\n"
        f'if [[ "$1" == init ]]; then cp "{config.as_posix()}" "{snapshot.as_posix()}"; fi\n'
        f'exec "{Path(real).as_posix()}" "$@"\n'
    )
    shim.chmod(0o755)
    env = {"PATH": f"{shims}{os.pathsep}{os.environ['PATH']}"}
    result = run_adopt(scratch_repo, env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert snapshot.read_text() == original, "the global config was changed while init ran"
    assert config.read_text() == original


def test_adopt_keeps_the_project_license_and_adds_the_template_notice(scratch_repo: Path) -> None:
    """The copied files are MIT-licensed: adopt.sh puts the template's license beside them
    and never writes the project's own LICENSE, whatever it says."""
    from paths import REPO_ROOT

    own = "Proprietary. All rights reserved.\n"
    (scratch_repo / "LICENSE").write_text(own)
    result = run_adopt(scratch_repo)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (scratch_repo / "LICENSE").read_text() == own
    notice = scratch_repo / ".agents" / "AGENTIC-STARTER-LICENSE"
    assert notice.read_bytes() == (REPO_ROOT / "LICENSE").read_bytes()


def test_adopt_adds_no_license_of_its_own_at_the_root(scratch_repo: Path) -> None:
    result = run_adopt(scratch_repo)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (scratch_repo / "LICENSE").exists()
    assert "MIT License" in (scratch_repo / ".agents" / "AGENTIC-STARTER-LICENSE").read_text()
