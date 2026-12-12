## Why

The mutant harness counts a mutant as caught only when its target fails by an assertion in the tests (or pytest, `pytest.fail`, or an exception `expect` names), never by a loading error or a wait that ran out. That rule reads how the parent test failed. Many targets start child processes (the live-run driver, the rehearsals, the scripts) and assert on their exit code or output, so a child that died of an `ImportError` or a `TypeError` the mutation caused made the parent's assertion fail, and the mutant counted whatever the child's cause. Codex's second round on PR 5, row 1, found it; it was kept as a stated limit, and is open again.

## What Changes

- **The probe records each child** the target starts: `tests/mutant_probe.py` lists, with each call's row, the processes the test started (argv, pid, exit status, read and never waited for), and `tests/mutant_child/sitecustomize.py`, which the harness puts first on each child's `PYTHONPATH` (also when the test gives the child an environment of its own), records a Python child's uncaught exception: its type, whether it is an assertion, and where it was raised.
- **A child's failure counts as the parent's would**: the harness refuses a mutant whose target failed while a child it started died by a loading error or a wait that ran out, or by an exception that is neither an assertion raised in the tests nor one `expect` names. A child failure the unchanged run's children had too is not the mutant's.
- **Red first** in the harness's small repository; a mutant of each part; the sweep runs every mutant under the new rule, and each that stops counting is made to die on a state or brought to steering.

## Out of scope

- A child run with `-I` or `-E` (none in this repository), or one that is not Python: its exit status is recorded, its cause is not.

## Impact

- `tests/mutant_probe.py`, `tests/mutant_child/sitecustomize.py`, `tests/test_mutants.py`, `tests/mutants.toml`, the agent-governance spec (one scenario), AGENTS.md (the mutant row).
