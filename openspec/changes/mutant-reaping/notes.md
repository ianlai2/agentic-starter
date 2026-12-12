## Corrections

## Proofs that checks fail

- Before the fix (2026-12-12): `test_a_tests_children_dont_outlive_the_harnesss_run` failed with `AssertionError: left running after the harness's run: [1639, 1640]` (both children, the one in the run's group and the one in a session of its own); the test then ended them itself.
- The past mistake itself: the mutant "the live-run driver kills only its child, not the tree", run through the old harness (a scratch worktree at d9abd2f7), left one `python -c "import threading; threading.Event().wait()"` running with parent 1; through the new harness, none.
- The mutant "the harness ends nothing a run leaves", caught under the strict harness (with the harness's other mutants: `13 passed`).

## Spec gaps not closed

- On POSIX a process that starts a session of its own and drops `MUTANT_RUN` from its environment is not ended; on macOS (no `/proc`) none that starts its own session is; on Windows one that breaks away from the job is not. CI runs Linux and Windows.
- A run that doesn't end within its polls (600 s for a mutant, 3600 s for the baseline) now fails with "never happened: pytest ended within N s" from `waits.until_sync`, after its tree is ended, where `subprocess.run` raised `TimeoutExpired`.

## Decisions made while user away

- The harness uses agentgraph's vendored `ProcessTree` (already on the tests' path) rather than new process code; Linux adds a scan for the run's environment marker, for a child that starts a session of its own, as the live-run driver's does.

## 2026-12-12 — Claude Code (agentic-starter cloud session), steering's item 3
- Done: 1.1 and 1.2, test-first, a mutant; the past mistake shown leaving a process under the old harness and none under the new.
- Next: 2.1 (records, the run before a push, the report).
- Watch out: the harness imports agentgraph's `ProcessTree` from the vendored `graph/` (on pytest's path); a re-vendor that changes it is seen by this test.
