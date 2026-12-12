"""A pytest plugin the mutant harness loads into the pytest it starts (`-p mutant_probe`):
for each test report it writes one JSON line to the file `MUTANT_PROBE` names, saying how
the test ended and, for a failure, which exception ended it and where it was raised. The
harness reads it to count a mutant as caught only when its test failed by an assertion
(codex, PR 4 row 7: a mutant that died with `NameError` counted as caught).

Each call's row also lists the child processes the test started (`children`): each one's
argv, pid and exit status, and, for a Python child that ended by an uncaught exception, that
exception and where it was raised, which `mutant_child/sitecustomize.py` records in the file
`MUTANT_CHILD` names (codex's second round on PR 5, row 1)."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

TESTS = Path(__file__).resolve().parent
PYTEST = Path(pytest.__file__).resolve().parent.parent / "_pytest"
TAIL = 12  # lines of a failing report kept
STARTED: list[subprocess.Popen[Any]] = []  # the processes started since the last call's row
SEEN = [0]  # the lines of the `MUTANT_CHILD` file already given to a row
_popen_init = subprocess.Popen.__init__


def _tracked(self: subprocess.Popen[Any], *args: Any, **kwargs: Any) -> None:
    env, out = kwargs.get("env"), os.environ.get("MUTANT_CHILD", "")
    if isinstance(env, dict) and out and "MUTANT_CHILD" not in env:
        # A child given an environment of its own still records how it ended.
        path = os.pathsep.join(p for p in (str(TESTS / "mutant_child"), env.get("PYTHONPATH")) if p)
        kwargs["env"] = {**env, "MUTANT_CHILD": out, "PYTHONPATH": path}
    _popen_init(self, *args, **kwargs)
    STARTED.append(self)


if os.environ.get("MUTANT_PROBE"):
    setattr(subprocess.Popen, "__init__", _tracked)  # noqa: B010


def _children() -> list[dict[str, Any]]:
    """The processes started since the last call's row, with their exit status (read, never
    waited for: the test owns them), and each uncaught exception a child recorded."""
    lines: list[str] = []
    out = os.environ.get("MUTANT_CHILD", "")
    if out and os.path.exists(out):
        with open(out, encoding="utf-8") as f:
            lines = f.read().splitlines()
    failures = [json.loads(x) for x in lines[SEEN[0] :] if x]
    SEEN[0] = len(lines)
    by_pid = {int(r.pop("pid")): r for r in failures}
    rows = []
    for proc in STARTED:
        argv = proc.args if isinstance(proc.args, list | tuple) else [proc.args]
        row = {"argv": [str(a) for a in argv][:6], "pid": proc.pid, "returncode": proc.returncode}
        rows.append({**row, **by_pid.pop(proc.pid, {})})
    STARTED.clear()
    # A failure no tracked process accounts for (a grandchild, a process started otherwise).
    rows.extend({"argv": [], "pid": pid, "returncode": None, **r} for pid, r in by_pid.items())
    return rows


def _record(rep: pytest.TestReport, call: pytest.CallInfo[Any]) -> dict[str, Any]:
    row: dict[str, Any] = {"nodeid": rep.nodeid, "when": rep.when, "outcome": rep.outcome}
    if rep.when == "call":
        row["children"] = _children()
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
