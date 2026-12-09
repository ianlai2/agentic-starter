"""D10: each ml_checks module loads only its own heavy dependency."""

from __future__ import annotations

import subprocess
import sys

import pytest

from paths import REPO_ROOT

BLOCKER = """
import sys
class _Block:
    def find_spec(self, name, path=None, target=None):
        if name.split('.')[0] in {blocked}:
            raise ImportError('blocked for test: ' + name)
        return None
sys.meta_path.insert(0, _Block())
sys.path.insert(0, {kit!r})
"""


def _run(code: str, blocked: set[str]) -> subprocess.CompletedProcess[str]:
    prelude = BLOCKER.format(blocked=sorted(blocked), kit=str(REPO_ROOT / "kits" / "ml"))
    return subprocess.run(
        [sys.executable, "-c", prelude + code], capture_output=True, text=True, check=False
    )


OPTIONAL = {"pandera", "jaxtyping", "beartype", "pydantic", "sklearn"}


@pytest.mark.scenario("Leakage checks without the optional libraries")
def test_leakage_and_regression_work_without_optional_libraries() -> None:
    result = _run(
        "import pandas as pd\n"
        "from ml_checks.leakage import assert_no_group_overlap\n"
        "from ml_checks.regression import assert_golden_metric\n"
        "import ml_checks\n"
        "assert_no_group_overlap([1, 2], [3])\n"
        "assert_golden_metric(0.9, golden=0.9, tolerance=0.0)\n"
        "print('ok')\n",
        OPTIONAL,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"


def test_blocker_actually_blocks() -> None:
    result = _run("import ml_checks.config\n", OPTIONAL)
    assert result.returncode != 0 and "blocked for test: pydantic" in result.stderr
