## Why

The experiment graph runs on agentgraph vendored at `runner-hardening` `56005bb`. Steering's item (5) after the fourth live attempt found that a run whose finisher writes a FAIL `outcome` can't be closed as failed at that commit: agentgraph accepts a `final` only after a passing verdict, `Control.set_status` takes only paused, running and cancelled, and `reject` only an awaiting run, so an undriven FAIL run ends `stalled`, revivable, in agentgraph's words, not the FAIL's. The template half of that item is done (the driver waits for agentgraph to close the run and reports its status and result). The `graph/` half needs a newer agentgraph: its `runner-hardening` line adds a finishing node's `fail` (the run ends `goal_failed` with its text), keeps a refusal whole in the run record, and adds `timed_out` and `dead_lettered` ends and a wall clock for the whole run.

This change is a proposal only. Nothing here is built, and the pin does not move, until the owner's word.

## What Changes

- **The pin.** `graph/` is re-vendored with `scripts/vendor_graph.py vendor` at agentgraph's `runner-hardening` head **named by steering at the time of the owner's word**. This proposal names no commit until steering sends one: the commits it cites below are where breaks were measured, never a candidate pin. The different-vendor verdict at the named commit decides how it is vendored: a FAIL only on the owner's decision, recorded in `vendor/graph.json` as for `56005bb`.
- **The line moves until then.** Since `56005bb` that line has gained agentgraph's `registry-os-lock` change (the worktree registry's lock becomes the system's), and the prompt index that shows each artifact's first 80 characters (the cause of the finisher seeing only the start of `gate`, `verdict` and `approval`, steering's item (3)) is in hand. The design says which template changes each affects; task 1.1 reads every commit up to the named head.
- **Template changes** (in `experiment_graph/`, each test-first with a mutant), set out in `design.md`:
  1. `worktree.SHA` is gone: the gates read a commit id with `agentgraph.core.types.parse_commit` (a full 40-character lowercase id only).
  2. A verifier must declare `handoff`, and its verdict's `sha` must be the handoff's full id: the verifier's gate declares `handoff`, checks the evidence's `code_sha` against it, and records it as the verdict's `sha`.
  3. A FAIL ends the run `goal_failed` with the outcome's text, set by the finisher's gate only.
  4. `dead_lettered` and `timed_out` are ends the driver reads by name.
  5. A refusal is whole in the run record, and the driver's REFUSED end carries it whole.
  6. **The registry lock.** agentgraph's worktree registry lock becomes `flock` (POSIX) or `msvcrt.locking` (Windows) on a `<registry>.oslock` file that stays on disk, never broken as stale. The migration must handle: no run in progress across the re-vendor (an older agentgraph does not see the new lock, and an old-style `.lock` naming a live process is refused at start); the state directory the template hands `Worktrees` (`gates`, and the live run's `state`) holding the `.oslock` file from then on, which the tests that read that directory take; that directory on no network file system; no fork without exec while a run is in progress (the template starts processes with `subprocess` only, which task 1.1 checks); and a lock wait that runs out, which now names its holder, read by the driver as the run's end with that text.
- **Docs and checks that name the pin**: the AGENTS.md banner (`56005bb`, codex round 8), `vendor/graph.json`, CI's `graph` job time (`MEASURED`) if it changes, and each PR body's Spec gaps line about the open findings at the vendored commit.

## Live evidence

The live-run evidence so far, attempts 1 to 4, was produced on agentgraph `56005bb`. After the re-vendor there is no live evidence for the new graph until another live run, which needs the owner's word and a new delegation; the rehearsal (only the model stood in) is what this change proves at the new pin.

## Out of scope

- Any live run.
- Any edit to `graph/` except by `scripts/vendor_graph.py`, and any change to agentgraph.
- Gate isolation (agentgraph PR 6): "Ready to merge: no (test gate not isolated)" stays.
- `Limits.max_run_seconds` in `live_child` (an inner clock under the driver's 900 s): optional, not proposed for this step.

## Impact

- `vendor/graph.json`, `graph/` (by the script only), `experiment_graph/gates.py`, `experiment_graph/live_run.py`, `tests/graph/`, `tests/mutants.toml`, `AGENTS.md`, and the experiment-graph spec where it names `stalled` for a FAIL run.
- Every PR from the one that vendors `graph/` up is restacked.
