"""Fail the test run when any test is skipped and FAIL_ON_SKIP is set (CI sets it).

A skip hides an untested platform behind a green check: the symlink tests skip on
a Windows runner without Developer Mode, and a missing tool skips its tests. An xfail
does the same, so it counts too. Any
value other than empty or "0" turns it on, so a typo like "true" can't turn it off.
"""

from __future__ import annotations

import os

import pytest

NOT_PASSED = ("skipped", "xfailed", "xpassed")


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if os.environ.get("FAIL_ON_SKIP", "") in ("", "0"):
        return
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    stats = reporter.stats if reporter is not None else {}
    # An xfail is a test CI didn't count as passing: run=False never runs it, and an
    # expected failure (or an unexpected pass) is a result nobody checks.
    skipped = [r for key in NOT_PASSED for r in stats.get(key, [])]
    if not skipped:
        return
    names = ", ".join(str(getattr(r, "nodeid", "?")) for r in skipped[:10])
    print(
        f"\nFAIL_ON_SKIP: {len(skipped)} test(s) skipped or xfail, CI must run them all"
        f" and see them pass: {names}"
    )
    if session.exitstatus == pytest.ExitCode.OK:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
