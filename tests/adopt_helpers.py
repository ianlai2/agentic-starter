"""Helpers for running scripts/adopt.sh against scratch repos."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

from paths import REPO_ROOT

PYTHON_SUFFIXES = {".py", ".pyi", ".ipynb"}
GRAPH_ONLY_PATHS = [
    "graph",
    "experiment_graph",
    "vendor",
    "ml_checks",
    "experiments",
    "openspec/schemas/ml-experiment",
]


def bash() -> str:
    """bash on PATH; on Windows CI this is Git Bash."""
    found = shutil.which("bash")
    assert found, "bash is required to run adopt.sh"
    return found


def run_adopt(
    target: Path,
    *args: str,
    template: Path = REPO_ROOT,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    script = (template / "scripts" / "adopt.sh").as_posix()
    full_env = {**os.environ, **(env or {})}
    return subprocess.run(
        [bash(), script, *args, target.as_posix()],
        capture_output=True,
        text=True,
        env=full_env,
        check=False,
    )


def tracked_files(root: Path) -> list[Path]:
    """Every file under root except .git, as paths relative to root."""
    return sorted(
        p.relative_to(root) for p in root.rglob("*") if ".git" not in p.parts and not p.is_dir()
    )


def file_hashes(root: Path) -> dict[Path, str]:
    return {
        rel: hashlib.sha256((root / rel).read_bytes()).hexdigest() for rel in tracked_files(root)
    }
