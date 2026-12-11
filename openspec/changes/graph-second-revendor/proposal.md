## Why

The experiment graph runs on agentgraph vendored at `runner-hardening` `56005bb`. Steering's item (5) after the fourth live attempt found that a run whose finisher writes a FAIL `outcome` can't be closed as failed at that commit: agentgraph accepts a `final` only after a passing verdict, `Control.set_status` takes only paused, running and cancelled, and `reject` only an awaiting run, so an undriven FAIL run ends `stalled`, revivable, in agentgraph's words, not the FAIL's. The template half of that item is done (the driver waits for agentgraph to close the run and reports its status and result). The `graph/` half needs a newer agentgraph: its `runner-hardening` line adds a finishing node's `fail` (the run ends `goal_failed` with its text), keeps a refusal whole in the run record, and adds `timed_out` and `dead_lettered` ends and a wall clock for the whole run.

This change is a proposal only. Nothing here is built, and the pin does not move, until the owner's word.

## What Changes

- **The pin.** `graph/` is re-vendored with `scripts/vendor_graph.py vendor` at agentgraph's `runner-hardening` head **named by steering at the time of the owner's word**. Today that value is `ea6e1bd52f1a07756a34bbb2a59aee8422f6242c` (tree of `graph/` `48010809e2d56d497f431220e439494b35b13f4a`), 42 commits after `56005bb`. Its different-vendor verdict is FAIL (codex round 15, posted on agentgraph PR 5: two findings, in the readiness checker and the workflow lint, none in `graph/`), so it is vendored only on the owner's decision, recorded in `vendor/graph.json` as for `56005bb`.
- **The candidate may move.** agentgraph has two product items in hand on that line: a lock race on Windows, and the prompt index that shows each artifact's first 80 characters (the cause of the finisher seeing only the start of `gate`, `verdict` and `approval`, steering's item (3)). If either lands before the owner's word, the pin is that later head, and the design says which template changes it affects.
- **Template changes** (in `experiment_graph/`, each test-first with a mutant), set out in `design.md`:
  1. `worktree.SHA` is gone: the gates read a commit id with `agentgraph.core.types.parse_commit` (a full 40-character lowercase id only).
  2. A verifier must declare `handoff`, and its verdict's `sha` must be the handoff's full id: the verifier's gate declares `handoff`, checks the evidence's `code_sha` against it, and records it as the verdict's `sha`.
  3. A FAIL ends the run `goal_failed` with the outcome's text, set by the finisher's gate only.
  4. `dead_lettered` and `timed_out` are ends the driver reads by name.
  5. A refusal is whole in the run record, and the driver's REFUSED end carries it whole.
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
