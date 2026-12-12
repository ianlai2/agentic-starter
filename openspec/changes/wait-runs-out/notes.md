## Corrections

- [masked-failure] Steering's audit, item 1: `tests/waits.py` raised `AssertionError` when a wait's polls ran out, and the mutant harness counts an assertion raised in `tests/`, so a mutant whose only effect was that a state never arrived counted as caught → the helpers raise `waits.WaitedOut` (an `Exception`, not an `AssertionError`), and `judge` and `expect_problems` refuse it by name; a mutant of each layer.

## Proofs that checks fail

- Before the fix (2026-12-12): `test_a_target_that_fails_only_because_a_wait_ran_out_is_not_counted` failed with `AssertionError: assert 'a wait ran out' in ''` (the harness's `judge` counted the small repository's target, whose only failure was `until_sync` running out, as caught: its row read `'exception': 'AssertionError', 'assertion': True, 'in_tests': True`); `test_the_waits_exception_is_no_assertion_and_no_expect_may_name_it` failed with `AttributeError: module 'waits' has no attribute 'WaitedOut'`; `2 failed`.
- At the WIP commit, `still_matches` and the three new mutants (the exception an `AssertionError` again; `judge`'s check by name gone; `expect` allowed to name it): `4 passed`.

## Spec gaps not closed

## Decisions made while user away

- A new change rather than a task in mutant-reaping, whose proposal puts "what the harness counts as caught" out of scope.
- `judge` refuses the wait's exception by its name, not its class: a test may import the helper as `waits` or `tests.waits`, two different class objects.
