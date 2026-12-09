"""The scratch_repo fixture must give each test an empty git repo and an isolated HOME."""

import os
import subprocess
from pathlib import Path

import pytest


def test_scratch_repo_is_isolated_empty_git_repo(scratch_repo: Path) -> None:
    out = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=scratch_repo,
        capture_output=True,
        text=True,
        check=True,
    )
    assert out.stdout == ""
    assert [p.name for p in scratch_repo.iterdir()] == [".git"]
    assert os.environ["HOME"].startswith(str(scratch_repo.parent))
    assert os.environ["XDG_CONFIG_HOME"].startswith(str(scratch_repo.parent))
    assert os.environ["OPENSPEC_TELEMETRY"] == "0"


def test_shell_scripts_keep_lf_endings() -> None:
    """Git Bash on Windows fails on CRLF; .gitattributes must pin *.sh to LF."""
    import subprocess

    from paths import REPO_ROOT

    out = subprocess.run(
        ["git", "check-attr", "eol", "scripts/adopt.sh", "scripts/install-superpowers.sh"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert out.count("eol: lf") == 2, out


def test_workflow_actions_are_pinned_by_commit_sha() -> None:
    """Review risk 25: a tag like @v4 can be moved to different code; a commit SHA can't."""
    import re

    from paths import REPO_ROOT

    unpinned = []
    for workflow in sorted((REPO_ROOT / ".github" / "workflows").glob("*.y*ml")):
        for n, line in enumerate(workflow.read_text().splitlines(), 1):
            m = re.match(r"\s*-?\s*uses:\s*(\S+)", line)
            if (
                m
                and not m.group(1).startswith("./")
                and not re.search(r"@[0-9a-f]{40}$", m.group(1))
            ):
                unpinned.append(f"{workflow.name}:{n}: {m.group(1)}")
    assert not unpinned, (
        "pin each action to a full commit SHA, with the tag in a comment, e.g. "
        "`uses: actions/checkout@<sha>  # v4.4.0`: " + ", ".join(unpinned)
    )


@pytest.mark.parametrize(
    "path", ["pkg.egg-info/PKG-INFO", "src/__pycache__/m.cpython-312.pyc", ".venv/bin/python"]
)
def test_build_outputs_are_gitignored(path: str) -> None:
    """[artifact] twice: build output (an egg-info folder) was committed once."""
    from paths import REPO_ROOT

    ignored = subprocess.run(
        ["git", "check-ignore", "-q", "--no-index", path], cwd=REPO_ROOT, check=False
    )
    assert ignored.returncode == 0, f"{path} is not gitignored: add its pattern to .gitignore"
