"""Run the broken variants in tests/mutants.toml: each must make its named test fail."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
MUTANTS: list[dict[str, Any]] = tomllib.loads(
    (ROOT / "tests" / "mutants.toml").read_text(encoding="utf-8")
)["mutant"]
SKIP = shutil.ignore_patterns(".git", ".venv", ".worktrees", "__pycache__", "node_modules")


@pytest.fixture(scope="session")
def copy(tmp_path_factory: pytest.TempPathFactory) -> Path:
    dest = tmp_path_factory.mktemp("mutants") / "repo"
    shutil.copytree(ROOT, dest, ignore=SKIP)
    return dest


def test_every_mutant_still_matches_the_code() -> None:
    stale = [
        m["name"]
        for m in MUTANTS
        if (ROOT / m["file"]).read_text(encoding="utf-8").count(m["find"]) != 1
    ]
    assert not stale, (
        f"{stale}: `find` must match its file exactly once. The code moved: update the"
        " mutant in tests/mutants.toml so it still puts the same mistake back"
    )


@pytest.mark.parametrize("mutant", MUTANTS, ids=[m["name"] for m in MUTANTS])
def test_mutant_is_caught(copy: Path, mutant: dict[str, Any]) -> None:
    target = copy / mutant["file"]
    original = target.read_text(encoding="utf-8")
    assert original.count(mutant["find"]) == 1, "stale mutant: see the test above"
    target.write_text(original.replace(mutant["find"], mutant["replace"]), encoding="utf-8")
    try:
        res = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", mutant["test"]],
            cwd=copy,
            capture_output=True,
            text=True,
            timeout=600,
        )
    finally:
        target.write_text(original, encoding="utf-8")
    out = res.stdout + res.stderr
    # Exit code 1 means tests ran and some failed; 2-5 are collection or usage errors,
    # which would mean the mutant broke the import, not the behaviour under test.
    assert res.returncode == 1 and " failed" in out, (
        f"{mutant['name']}: {mutant['test']} didn't fail with the mistake put back"
        f" (exit {res.returncode}):\n{out[-2000:]}"
    )
