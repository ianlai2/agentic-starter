"""Commits the evidence names: the live-run evidence index lists each with its tree, and a
PR body names only commits its head holds, or says that it does not (steering's audit,
item 5: the live-run evidence named template commits that every restack since had left on
no branch)."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

import governance
from paths import REPO_ROOT

LIVE_RUN = "openspec/changes/archive/2026-12-09-experiment-graph/live-run"
INDEX = f"{LIVE_RUN}/README.md"
REPORTS_FLOOR = 8  # the driver reports committed when the index got its table
FULL = re.compile(r"\b[0-9a-f]{40}\b")


# Fixed dates, so the commits a test makes have the same ids on every run and system: a
# random id's 12-digit prefix holds no letter about once in 280 runs, and a short id with
# no letter is no commit id to the body check.
DATES = {"GIT_AUTHOR_DATE": "1700000000 +0000", "GIT_COMMITTER_DATE": "1700000000 +0000"}


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        encoding="utf-8",
        check=True,
        env={**os.environ, **DATES},
    ).stdout.strip()


def _indexed(index: str) -> set[str]:
    """The full ids in the index's table of commits (its rows start with `|`)."""
    return {
        sha for line in index.splitlines() if line.startswith("|") for sha in FULL.findall(line)
    }


@pytest.mark.scenario("A commit the live-run evidence names is in the evidence index")
def test_every_commit_the_live_run_evidence_names_is_in_its_index() -> None:
    """Each driver report under `live-run/` names the template commit it ran from and the
    commit of its own clone; the index's table lists both, with what they were."""
    tracked = _git(REPO_ROOT, "ls-files", f"{LIVE_RUN}/*report.json").splitlines()
    assert len(tracked) >= REPORTS_FLOOR, f"read {len(tracked)} reports: {tracked}"
    listed = _indexed((REPO_ROOT / INDEX).read_text(encoding="utf-8"))
    missing = []
    for path in tracked:
        report = json.loads((REPO_ROOT / path).read_text(encoding="utf-8"))
        for key in ("template_sha", "clone_sha"):
            sha = report.get(key)
            if isinstance(sha, str) and sha and sha not in listed:
                missing.append(f"{path}: {key} {sha}")
    assert not missing, f"commits the evidence names that {INDEX} doesn't list: {missing}"


@pytest.mark.scenario(
    "A cited commit the head can't reach fails the body check unless the body says so"
)
def test_a_cited_commit_the_head_cant_reach_fails_the_body_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A commit on no branch, and one the checkout doesn't hold (CI never fetches a commit
    on no branch), are named until their lines say so; a commit the head holds, a tree,
    and a run id (all digits) pass."""
    repo = tmp_path / "r"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@example.invalid")
    _git(repo, "config", "user.name", "t")
    (repo / "a.txt").write_text("a\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "a")
    held = _git(repo, "rev-parse", "HEAD")
    tree = _git(repo, "rev-parse", "HEAD^{tree}")
    _git(repo, "checkout", "-qb", "gone")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "on a branch deleted later")
    dangling = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", "main")
    _git(repo, "branch", "-qD", "gone")
    absent = "0123456789abcdef0123456789abcdef01234567"
    for cited in (held[:12], dangling[:12]):  # what the body check reads as a short id
        assert re.search("[a-f]", cited) and re.search("[0-9]", cited), cited
    body = "\n".join(
        [
            f"- ran at `{held[:12]}`, the head's own; its tree `{tree}`; run 48999180151",
            f"- the evidence ran from `{dangling[:12]}`",
            f"- and from {absent}",
        ]
    )
    problems = governance.cited_commit_problems(body, repo, held)
    assert len(problems) == 2, problems
    assert dangling[:12] in problems[0] and absent in problems[1], problems
    said = body.replace(
        f"`{dangling[:12]}`", f"`{dangling[:12]}` (not reachable from the head: restacked)"
    ).replace(absent, f"{absent}, not a commit of this repository")
    assert governance.cited_commit_problems(said, repo, held) == []
    # The workflow's command reads the body and the head and judges at the checkout's root.
    (tmp_path / "body.md").write_text(body, encoding="utf-8")
    monkeypatch.chdir(repo)
    assert governance.main(["governance.py", "--pr-body", str(tmp_path / "body.md")]) == 1
    assert dangling[:12] not in capsys.readouterr().err, "judged only with the head"
    args = ["governance.py", "--pr-body", str(tmp_path / "body.md"), "--head", held]
    assert governance.main(args) == 1
    err = capsys.readouterr().err
    assert dangling[:12] in err and absent in err, err
