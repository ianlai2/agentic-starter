"""The one way a test waits: until a state it names holds, never for a stretch of time.

`tests/test_tooling.py::test_tests_never_sleep_or_read_the_clock` allows a sleep or a
clock read in this module only. A wait here is bounded by a number of polls and fails
naming the state that never arrived, so a slow machine makes a test slower, never wrong;
nothing a test asserts depends on how long something took. It fails with `WaitedOut`, never
an `AssertionError`: a wait that runs out shows that a state didn't arrive, not which state
the code got wrong, so the mutant harness never counts it as a catch (steering's audit,
item 1). A test waits for the state it expects or an end the code can reach instead, then
asserts which it got.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable

POLL = 0.05


class WaitedOut(Exception):
    """A wait's polls ran out before the state it names arrived. Not an `AssertionError`."""


async def until(what: str, check: Callable[[], bool], polls: int = 2400) -> None:
    """Return once `check()` is true; fail naming `what` after `polls` polls."""
    for _ in range(polls):
        if check():
            return
        await asyncio.sleep(POLL)
    raise WaitedOut(f"never happened: {what}")


def until_sync(what: str, check: Callable[[], bool], polls: int = 400) -> None:
    """`until` for code that isn't async (a subprocess, a file another process writes)."""
    for _ in range(polls):
        if check():
            return
        time.sleep(POLL)
    raise WaitedOut(f"never happened: {what}")
