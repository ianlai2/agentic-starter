"""The example checks a project copies must run green as shipped."""

from __future__ import annotations

import os
import subprocess
import sys

from paths import REPO_ROOT


def test_examples_pass() -> None:
    kit = REPO_ROOT / "kits" / "ml"
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "ml_checks/examples"],
        cwd=kit,
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPATH": str(kit)},
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "6 passed" in result.stdout, result.stdout
