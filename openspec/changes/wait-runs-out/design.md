## Context

`waits.until` and `waits.until_sync` poll a check and, after `polls` polls, `raise AssertionError(f"never happened: {what}")`. The probe plugin (`tests/mutant_probe.py`) records, for a failed test, the exception's type name, whether it is an `AssertionError`, and whether its last frame is under `tests/` or pytest. `judge` counts a failure that is an assertion raised in the tests, so the wait's `AssertionError` (raised in `tests/waits.py`) counts.

## Decisions

1. **A named exception, not a subclass of `AssertionError`.** `class WaitedOut(Exception)`: the probe's `isinstance(..., AssertionError)` is then false, so it is not counted as an assertion.
2. **Refused by name too.** `judge` refuses a failure whose exception is named `WaitedOut` before it reads `expect` or the assertion flag, and `expect_problems` refuses an `expect` that names it. By name, because a test may import the helper as `waits` or `tests.waits`, and the two are different class objects. Either layer alone keeps the hole shut, so each is tested on its own (a row the probe could write with the assertion flag set; the class's bases) and a mutant of each is caught.
3. **Mutants that stop counting.** Found by running each mutant whose target reaches a wait under the new harness: one now reported "a wait ran out" is reworked so its test waits for the expected state or an end the run can reach instead, then asserts which; where no such end can be observed, the mutant is listed in `notes.md` with the claim it backed.
