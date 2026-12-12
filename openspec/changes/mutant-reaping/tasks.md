## 1. The harness ends what a run leaves

- [x] 1.1 Test first (red in `notes.md`): a target test that starts two children that outlive it, one in its process group and one in a session (POSIX) or process group (Windows) of its own, with output sent elsewhere; after the harness's `_probe` of it returns, neither is alive. A mutant of the harness that skips the reaping.
- [x] 1.2 `_probe`: the run as an agentgraph `ProcessTree` with `MUTANT_RUN=<token>`; wait for the leader without reaping it; end the group or job, then on Linux each process whose environment holds the token; wait until each is gone.
- [x] 1.3 Codex's rows 3 and 4 of the review of 995264c..77fb5b5: signal only through a handle that keeps the process's identity, the marker checked again once it is held; the reaper's record asserted, not a wait; red first, a mutant each.

## 2. Records

- [ ] 2.1 The agent-governance spec, the AGENTS harness row, the prereg-hypothesis-baseline notes (the gap closed), `notes.md`; the run before a push; one report with head and run.
