## Context

`_probe` runs `python -m pytest -p mutant_probe <tests>` in the harness's copy with `subprocess.run(..., capture_output=True, timeout=...)` and judges the rows the probe plugin writes. A child a test starts and doesn't end lives on after pytest exits: with its output sent elsewhere it doesn't even hold the pipes, so the harness never waits for it.

## Decisions

1. **Use agentgraph's `ProcessTree`, not new process code.** It is vendored, imported by the tests already (`graph` is on pytest's path), and does both systems: on POSIX the child leads a new session, and its kill signals that group only while the leader is unreaped (no reused id is signalled); on Windows the child starts suspended, is put in a job object with kill-on-close, then resumed, so nothing it starts can be outside the job unless it breaks away.
2. **Wait for the leader without reaping it.** The harness polls `leader_exited` (a `waitid` with `WNOWAIT` on POSIX) through `tests/waits.until_sync`, the one place a test may wait, so the group kill still sees the leader's group. The polls stand for the old timeout (600 s for a mutant, 3600 s for the baseline); a run that doesn't end in them is ended and fails with the state it never reached.
3. **A marker for what left the group.** On POSIX a child may start a session of its own (the live-run driver's `ProcessTree` does), which a group kill misses. Each run gets `MUTANT_RUN=<random token>` in its environment; after the group kill, on Linux, the harness reads `/proc/<pid>/environ` of every process it can read and kills each whose environment holds that exact entry, never itself. A child inherits the entry unless it builds an environment without it.
4. **Wait until they are gone.** After the kills the harness waits (`until_sync`, `pid_alive`) until no process it killed is alive; zombies count as gone.
5. **Output.** The run's stdout and stderr go to temporary files, read after the run, as `subprocess.run` captured them; nothing reads them today but the harness's own messages.

## Ends this can't see

- On POSIX, a process that starts its own session and builds its environment without `MUTANT_RUN`; on macOS (no `/proc`), any process that starts its own session.
- On Windows, a process created with `CREATE_BREAKAWAY_FROM_JOB` where the job allows it (the job doesn't).
