## Corrections

- [masked-failure] Codex's second round on PR 5, row 1, kept as a stated limit until steering reopened it: the mutant probe recorded how the parent test failed, not why a child process it started exited, so a target asserting on a child's exit code counted the child's failure whatever its cause (an `ImportError` or a `TypeError` the mutation caused in the child) → the probe lists each child the test started with its exit status, a child hook records a Python child's uncaught exception (also under an environment of its own), and `judge` holds a child's failure to the parent's rule, less what the unchanged run's children did too; a mutant of each part.

## Proofs that checks fail

- Before the hook (2026-12-12), `test_the_probe_sees_how_each_child_the_test_started_ended`: `AssertionError: {'tests/test_c.py::test_a_child_dies_of_an_import_error': [], 'tests/test_c.py::test_a_child_dies_of_a_value_error': [], 'tests/test_c.py::test_a_child_exits_one': [], 'tests/test_c.py::test_a_child_asserts_in_the_tests': []}` (`1 failed`, before the fifth case was added): no row listed a child.
- With the hook and the rule: the test passes, with the harness's other small-repository tests (`6 passed`).

## Spec gaps not closed

- A Python child run with `-I` or `-E` (none in this repository), or a child that isn't Python, is seen by its exit status only.

## Decisions made while user away

- A child's failure is judged by the parent's rule rather than a new one, so `expect` names an exception the child may die by as it does for the parent; and a child failure the unchanged run had too is left out, since a target may start a child that is meant to fail.
- The child hook chains to the `sitecustomize` it shadows, so a system's own start-up code still runs in the children.
