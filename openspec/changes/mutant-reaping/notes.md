## Corrections

- [nondeterminism] Codex, row 3 of the review of 995264c..77fb5b5: the reaper scanned for the run's marker, then signalled those pids by number later, and a pid can be reused in between → it takes a handle on each process (a pidfd on Linux, a process handle on Windows), checks the marker again once it holds it, and signals only through the handle (`_held`, `HANDLES`); `test_the_reaper_never_signals_a_pid_that_no_longer_carries_the_runs_marker` (the scan stood in for, so it holds on both systems), a mutant. Sweep: the kit's `_kill_tree` signals the group while its leader is unreaped (the pid and group id can't be reused then); the SIGTERM test's clean-up killed its grandchild by number → by a pidfd opened while it is known to run; `test_mutants._end` (a red run's clean-up, after the reaper failed) still signals by number.
- [masked-failure] Codex, row 4: the mutant "the harness ends nothing a run leaves" was caught only by a wait running out → the reaper records the processes it found alive once the run ended (`Probe.reaped`: by marker on Linux, in the job on Windows) and the test asserts both children are in that record before it waits; the mutant re-anchored and caught by that assertion.

## Proofs that checks fail

- Before the fix (2026-12-12): `test_a_tests_children_dont_outlive_the_harnesss_run` failed with `AssertionError: left running after the harness's run: [1639, 1640]` (both children, the one in the run's group and the one in a session of its own); the test then ended them itself.
- The past mistake itself: the mutant "the live-run driver kills only its child, not the tree", run through the old harness (a scratch worktree at d9abd2f7), left one `python -c "import threading; threading.Event().wait()"` running with parent 1; through the new harness, none.
- The mutant "the harness ends nothing a run leaves", caught under the strict harness (with the harness's other mutants: `13 passed`).
- Codex's rows 3 and 4 of the review of 995264c..77fb5b5, before the fixes (2026-12-12): the old reaper, its scan pointed at a process that never carried the marker, ended it (`returncode -9`); the new tests failed `2 failed` (no `_scan`; `'Probe' object has no attribute 'reaped'`). At the WIP commit, `still_matches`, the re-anchored "ends nothing" mutant and row 3's mutant (the marker not checked again through the handle): `5 passed` with two older mutants the filter matched.

## Spec gaps not closed

- What the reaper can end, by system (codex, row 3): Linux, the group (its leader unreaped, so its id isn't reused) and each process carrying the run's marker, through a pidfd checked after it was opened; without pidfds (a kernel before 5.3) only the group. Windows, the job, through its handle (a process that breaks away from the job is not ended; no environment is read, so the marker finds nothing there). macOS, the group only: a process that starts its own session survives. On POSIX a process that starts its own session and drops `MUTANT_RUN` is not ended. CI runs Linux and Windows.
- A run that doesn't end within its polls (600 s for a mutant, 3600 s for the baseline) now fails with "never happened: pytest ended within N s" from `waits.until_sync`, after its tree is ended, where `subprocess.run` raised `TimeoutExpired`.

## Decisions made while user away

- The harness uses agentgraph's vendored `ProcessTree` (already on the tests' path) rather than new process code; Linux adds a scan for the run's environment marker, for a child that starts a session of its own, as the live-run driver's does.

## 2026-12-12 — Claude Code (agentic-starter cloud session), steering's item 3
- Done: 1.1 and 1.2, test-first, a mutant; the past mistake shown leaving a process under the old harness and none under the new.
- Next: 2.1 (records, the run before a push, the report).
- Watch out: the harness imports agentgraph's `ProcessTree` from the vendored `graph/` (on pytest's path); a re-vendor that changes it is seen by this test.
