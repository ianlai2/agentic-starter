"""graph/ is vendored verbatim from ianlai2/agentgraph at the commit in vendor/graph.json."""

from __future__ import annotations

import json
import subprocess

import pytest

from paths import REPO_ROOT

RECORD = REPO_ROOT / "vendor" / "graph.json"


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()


@pytest.mark.scenario("Edited vendored file")
def test_graph_tree_matches_the_recorded_upstream_tree() -> None:
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    assert set(record) >= {"repo", "branch", "commit", "tree"}, record
    committed = _git("rev-parse", "HEAD:graph")
    assert committed == record["tree"], (
        f"graph/ differs from {record['repo']} at {record['commit'][:12]} "
        f"(tree {record['tree'][:12]}, committed {committed[:12]}). Don't edit graph/ here: "
        "fix it upstream, then re-vendor with "
        f"`git -C <agentgraph> archive <sha> graph | tar -x` and update {RECORD.name}"
    )


def test_vendored_graph_is_clean() -> None:
    dirty = _git("status", "--porcelain", "--untracked-files=all", "--", "graph")
    assert not dirty, f"uncommitted changes under graph/: {dirty.splitlines()[:5]}"
