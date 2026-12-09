"""CI fails when a test is skipped, so a platform can't go untested behind a green check."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from paths import REPO_ROOT

SKIPS = "import pytest\n\ndef test_skipped():\n    pytest.skip('symlinks not available')\n"
PASSES = "def test_passes():\n    assert True\n"


def _run(tmp_path: Path, body: str, flag: str | None) -> subprocess.CompletedProcess[str]:
    (tmp_path / "test_x.py").write_text(body)
    env = {k: v for k, v in os.environ.items() if k != "FAIL_ON_SKIP"}
    if flag is not None:
        env["FAIL_ON_SKIP"] = flag
    env["PYTHONPATH"] = str(REPO_ROOT / "tests")
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            "-p",
            "fail_on_skip",
            "--rootdir",
            str(tmp_path),
            str(tmp_path),
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize("flag", ["1", "true", "yes"])
def test_skip_fails_the_run_when_flag_is_set(tmp_path: Path, flag: str) -> None:
    result = _run(tmp_path, SKIPS, flag)
    assert result.returncode == 1, result.stdout
    assert "FAIL_ON_SKIP: 1 test(s) skipped" in result.stdout
    assert "test_x.py::test_skipped" in result.stdout


@pytest.mark.parametrize("flag", [None, "", "0"])
def test_skip_is_allowed_without_the_flag(tmp_path: Path, flag: str | None) -> None:
    assert _run(tmp_path, SKIPS, flag).returncode == 0


def test_no_skips_passes_with_the_flag(tmp_path: Path) -> None:
    result = _run(tmp_path, PASSES, "1")
    assert result.returncode == 0, result.stdout


def test_ci_sets_the_flag() -> None:
    ci = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert 'FAIL_ON_SKIP: "1"' in ci
