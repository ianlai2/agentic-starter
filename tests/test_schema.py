"""The ml-experiment OpenSpec schema: pre-registration gates tasks; no drift from upstream."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

import build_ml_schema
from paths import REPO_ROOT

SCHEMA = REPO_ROOT / "kits" / "ml" / "openspec" / "schemas" / "ml-experiment"
PROPOSAL = (
    "# Proposal\n\n## Why\nx\n\n## What Changes\n- x\n\n## Capabilities\n\n"
    "### New Capabilities\n- `model`: m\n\n## Impact\nx\n"
)
SPEC = (
    "# Spec Delta\n\n## Purpose\nThe model capability for this toy experiment, long enough.\n\n"
    "## ADDED Requirements\n\n### Requirement: R\nThe model SHALL work.\n\n"
    "#### Scenario: S\n- **WHEN** x\n- **THEN** y\n"
)


def _openspec(repo: Path, *args: str) -> str:
    return subprocess.run(
        [shutil.which("openspec") or "openspec", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def _tasks_status(repo: Path) -> dict[str, Any]:
    data = json.loads(_openspec(repo, "status", "--change", "exp", "--json"))
    tasks: dict[str, Any] = next(a for a in data["artifacts"] if a["id"] == "tasks")
    return tasks


@pytest.mark.scenario("Tasks blocked without pre-registration")
def test_tasks_blocked_without_preregistration(scratch_repo: Path) -> None:
    _openspec(scratch_repo, "init", "--tools", "none")
    shutil.copytree(SCHEMA, scratch_repo / "openspec" / "schemas" / "ml-experiment")
    config = scratch_repo / "openspec" / "config.yaml"
    config.write_text(config.read_text().replace("schema: spec-driven", "schema: ml-experiment"))
    _openspec(scratch_repo, "new", "change", "exp")
    change = scratch_repo / "openspec" / "changes" / "exp"
    (change / "proposal.md").write_text(PROPOSAL)
    (change / "specs" / "model").mkdir(parents=True)
    (change / "specs" / "model" / "spec.md").write_text(SPEC)
    (change / "design.md").write_text("# Design\n")

    tasks = _tasks_status(scratch_repo)
    assert tasks["status"] == "blocked"
    assert tasks["missingDeps"] == ["preregistration"]

    (change / "experiment.md").write_text((SCHEMA / "templates" / "experiment.md").read_text())
    assert _tasks_status(scratch_repo)["status"] == "ready"


def test_fork_matches_upstream_except_preregistration(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    upstream = build_ml_schema.fork_upstream(tmp_path)
    expected = build_ml_schema.build((upstream / "schema.yaml").read_text(encoding="utf-8"))
    assert (SCHEMA / "schema.yaml").read_text(encoding="utf-8") == expected, (
        "kits/ml/openspec/schemas/ml-experiment drifted from upstream spec-driven. "
        "Run: python scripts/build_ml_schema.py"
    )
    ours = {p.name for p in (SCHEMA / "templates").iterdir()}
    theirs = {p.name for p in (upstream / "templates").iterdir()}
    assert ours - theirs == {"experiment.md"}
    for name in theirs:
        assert (SCHEMA / "templates" / name).read_text() == (
            upstream / "templates" / name
        ).read_text()
