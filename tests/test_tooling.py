"""The scratch_repo fixture must give each test an empty git repo and an isolated HOME."""

import os
import subprocess
from pathlib import Path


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
