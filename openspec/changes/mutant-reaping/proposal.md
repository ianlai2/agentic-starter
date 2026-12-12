## Why

The mutant harness (`tests/test_mutants.py`) starts one pytest per run with `subprocess.run` and reads what it reports, but never ends what that pytest leaves running. A mutant that breaks the code a test uses to end its children (the live-run driver's tree kill, for one) leaves those children running with no parent once the run ends. CI throws its runner away, so CI never shows it; a local run before a push left 37 such processes over a day, stopped by hand. The prereg-hypothesis-baseline notes list this as a gap seen outside that change.

## What Changes

- **Each pytest run the harness starts is an owned process tree**: started with agentgraph's `ProcessTree` (a new process group on POSIX, a Windows job object with kill-on-close), so everything it starts belongs to the run.
- **After the run, the harness ends what is left**: the whole group or job, and on Linux every process carrying the run's own marker in its environment (`MUTANT_RUN=<token>`), which also finds one that left the group by starting a session of its own (the live-run driver starts its child that way). It waits, a bounded number of polls, until each is gone.
- **A test, red first**: a target test that starts two children that outlive it, one in its group and one in a session of its own, and the harness's run of it leaves neither running. A mutant of the harness that skips the reaping.

## Out of scope

- What the harness counts as caught: unchanged.
- Processes that leave the group and clear their environment on POSIX, or break away from the job on Windows, and macOS's lack of `/proc`: stated limits in the spec.
- Any change to `graph/`, the pin, or a live run.

## Impact

- `tests/test_mutants.py` (the probe and a test), `tests/mutants.toml` (one mutant), the agent-governance spec (one requirement), AGENTS.md (the harness row), the prereg-hypothesis-baseline notes (the gap closed).
