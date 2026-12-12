"""A pytest plugin the mutant harness loads into the pytest it starts (`-p mutant_probe`):
for each test report it writes one JSON line to the file `MUTANT_PROBE` names, saying how
the test ended and, for a failure, which exception ended it and where it was raised. The
harness reads it to count a mutant as caught only when its test failed by an assertion
(codex, PR 4 row 7: a mutant that died with `NameError` counted as caught)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

TESTS = Path(__file__).resolve().parent
PYTEST = Path(pytest.__file__).resolve().parent.parent / "_pytest"
TAIL = 12  # lines of a failing report kept


def _record(rep: pytest.TestReport, call: pytest.CallInfo[Any]) -> dict[str, Any]:
    row: dict[str, Any] = {"nodeid": rep.nodeid, "when": rep.when, "outcome": rep.outcome}
    if rep.failed:
        # The end of the report, so a target that fails unchanged is shown with its cause.
        row["tail"] = "\n".join(rep.longreprtext.splitlines()[-TAIL:])
    if rep.failed and call.excinfo is not None:
        tb = call.excinfo.traceback
        raised = Path(str(tb[-1].path)).resolve() if len(tb) else Path()
        row["exception"] = call.excinfo.type.__name__
        row["assertion"] = isinstance(call.excinfo.value, AssertionError)
        row["in_tests"] = raised.is_relative_to(TESTS)
        row["in_pytest"] = raised.is_relative_to(PYTEST)  # raises(match=...), approx
        row["pytest_fail"] = isinstance(call.excinfo.value, pytest.fail.Exception)
    return row


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[Any]) -> Any:
    outcome = yield
    rep: pytest.TestReport = outcome.get_result()
    out = os.environ.get("MUTANT_PROBE", "")
    if out and (rep.when == "call" or rep.failed or rep.skipped):
        with open(out, "a", encoding="utf-8") as f:
            f.write(json.dumps(_record(rep, call)) + "\n")


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """The session's own end, as its last line: the harness counts the rows above only when
    this line is there and says what the process's exit code says (codex's second round on
    PR 5, row 2: a run that died before its end was read as if it had finished)."""
    out = os.environ.get("MUTANT_PROBE", "")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(json.dumps({"session": int(exitstatus)}) + "\n")
