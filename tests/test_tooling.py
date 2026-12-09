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


# What keeps CI from burning runner minutes. Each entry: what it is, and a pattern that
# must match in ci.yml. Removing any of them makes every push of a stack of draft PRs
# run the whole matrix again.
CI_COST_CONTROLS = (
    (
        "concurrency keyed on workflow and ref",
        r"^concurrency:\n\s+group: \$\{\{ github\.workflow \}\}-\$\{\{ github\.ref \}\}",
    ),
    ("cancel-in-progress: true", r"^\s+cancel-in-progress: true$"),
    (
        "ready_for_review and labeled in the pull_request types",
        r"types: \[[^\]]*ready_for_review[^\]]*labeled[^\]]*\]",
    ),
    (
        "the draft gate (the changes job reads pull_request.draft)",
        r"DRAFT: \$\{\{ github\.event\.pull_request\.draft \}\}",
    ),
    ("the full-ci label", r"contains\(github\.event\.pull_request\.labels\.\*\.name, 'full-ci'\)"),
    (
        "the test matrix from the changes job",
        r"os: \$\{\{ fromJSON\(needs\.changes\.outputs\.os\) \}\}",
    ),
    ("the docs-only filter", r"grep -Ev '\^openspec/\|\\\.md\$'"),
)


def ci_cost_gaps(ci: str) -> list[str]:
    """The cost controls `ci` lacks, plus each job without `timeout-minutes`."""
    import re

    gaps = [what for what, pattern in CI_COST_CONTROLS if not re.search(pattern, ci, re.M)]
    jobs = ci.split("\njobs:\n", 1)[-1]
    for block in re.split(r"\n(?=  [A-Za-z][\w-]*:\n)", "\n" + jobs):
        name = re.match(r"\n?  ([A-Za-z][\w-]*):\n", block)
        if name and "timeout-minutes:" not in block:
            gaps.append(f"timeout-minutes on job {name.group(1)}")
    return gaps


def test_ci_keeps_its_cost_controls() -> None:
    """[ci-cost] Five stacked draft PRs ran the full matrix, Windows included, on every
    push. ci.yml now gates the expensive jobs; this fails if a control is dropped."""
    from paths import REPO_ROOT

    gaps = ci_cost_gaps((REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text())
    assert not gaps, f"ci.yml lost cost controls: {gaps}; restore them (see the comment at its top)"


def test_the_cost_check_catches_the_old_ci() -> None:
    """The check fails on the workflow that burned the minutes (its shape before the fix)."""
    old = (
        "on:\n  push:\n    branches: [main]\n  pull_request:\n\njobs:\n"
        "  lint:\n    runs-on: ubuntu-latest\n    steps:\n      - run: ruff check .\n"
        "  test:\n    strategy:\n      matrix:\n        os: [ubuntu-latest, windows-latest]\n"
        "    runs-on: ${{ matrix.os }}\n    timeout-minutes: 30\n"
    )
    gaps = ci_cost_gaps(old)
    assert "cancel-in-progress: true" in gaps
    assert "the draft gate (the changes job reads pull_request.draft)" in gaps
    assert "timeout-minutes on job lint" in gaps
    assert "timeout-minutes on job test" not in gaps
