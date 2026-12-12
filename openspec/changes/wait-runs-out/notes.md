## Corrections

- [masked-failure] Steering's audit, item 1: `tests/waits.py` raised `AssertionError` when a wait's polls ran out, and the mutant harness counts an assertion raised in `tests/`, so a mutant whose only effect was that a state never arrived counted as caught → the helpers raise `waits.WaitedOut` (an `Exception`, not an `AssertionError`), and `judge` and `expect_problems` refuse it by name; a mutant of each layer.
- [masked-failure] The kill test as reworked for task 1.3 (`63ff926c`) asserted `all(...)` over the pids it read, which passes on an empty list; `tests/test_tooling.py::test_no_test_can_pass_by_checking_nothing` failed on it ("line 471 passes when `procs` is empty") before any push → the test asserts the two pids, the child's and its grandchild's, first.

## Proofs that checks fail

- Before the fix (2026-12-12): `test_a_target_that_fails_only_because_a_wait_ran_out_is_not_counted` failed with `AssertionError: assert 'a wait ran out' in ''` (the harness's `judge` counted the small repository's target, whose only failure was `until_sync` running out, as caught: its row read `'exception': 'AssertionError', 'assertion': True, 'in_tests': True`); `test_the_waits_exception_is_no_assertion_and_no_expect_may_name_it` failed with `AttributeError: module 'waits' has no attribute 'WaitedOut'`; `2 failed`.
- At the WIP commit, `still_matches` and the three new mutants (the exception an `AssertionError` again; `judge`'s check by name gone; `expect` allowed to name it): `4 passed`.
- The sweep (task 1.3), the run before a push of `954adf83` (every mutant, every shard, from a depth-1 clone): of all the mutants whose targets reach a wait, two stopped counting, both of `tests/graph/test_live_run.py::test_the_driver_kills_the_whole_tree_at_its_own_limit` and both in `mutants-4` (`2 failed, 56 passed`): "the live-run driver kills only its child, not the tree" (the grandchild lived, and the test's wait for it to be gone ran out) and "the kill test's child trips its limit before publishing its pids" (the driver ended the child before it published, and the wait for `pids.json` ran out). Each now dies on a state: a driver that has stopped must already have seen the pids published (the child publishes before it commits anything the driver reacts to), asserted at once, and a grandchild the kill missed answers a probe file the test touches once the driver returns, so the test waits for every process gone or the answer, then asserts which. Both mutants: `2 passed` at the WIP commit, with `still_matches`; the five cases of the test: `5 passed`. No mutant is listed as backed only by a wait.

## Spec gaps not closed

## Decisions made while user away

- A new change rather than a task in mutant-reaping, whose proposal puts "what the harness counts as caught" out of scope.
- `judge` refuses the wait's exception by its name, not its class: a test may import the helper as `waits` or `tests.waits`, two different class objects.
