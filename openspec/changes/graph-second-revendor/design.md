## Context

`graph/` is vendored on the experiment-graph branch (PR 3) at agentgraph `56005bb` (`vendor/graph.json`, commit `41d89ba` of that branch). agentgraph's migration note for the next re-vendor (its commit `ba9cbd7`, in the archived runner-hardening change's notes) lists two breaks for a template; the two commits after it add a finishing node's `fail` (`ea6e1bd`) and keep a refusal whole in the run record (`387e5b1`).

## What was measured before this proposal (no commit, no pin change)

On 2026-12-11, experiment-graph at `e29cd635` was copied to a scratch worktree, its `graph/` replaced by agentgraph's `graph/` at `ea6e1bd`, and the `graph` and `live` test shards run there:

- As the note says, the template fails at import: `ImportError: cannot import name 'SHA' from 'agentgraph.runners.worktree'` (break 1).
- With break 1 shimmed in the scratch copy only (`parse_commit` for `SHA.fullmatch`), the `graph` shard gave `6 failed, 69 passed` and the `live` shard `3 failed, 46 passed`.
  - All six `graph` failures and two `live` ones are break 2: `InvalidAction: finisher may not finish the run yet: verifier 'verifier' declares no 'handoff', so its verdict is for no handoff`. The finisher's message is dead-lettered and the run ends `dead_lettered`, so the clean run, the seed-freshness labels, the one-writer test and the control's rehearsal fail.
  - The third `live` failure is change 4: the lowered-threshold rehearsal ends `NOT APPROVED ... run dead_lettered` instead of REFUSED, because a quiet run with a dead letter now ends `dead_lettered`, not `stalled` with "(N dead-lettered)".
  - The leaky and below-threshold cases still pass: without change 3 their FAIL runs end `stalled` as today.
- An agent's own `fail` can't end a run at the new pin today: `Gate.clean` builds each gated action from `notes`, `send`, `artifacts` and `final` only, so a `fail` key an agent writes is dropped. agentgraph's `ACTION_SCHEMA` now requires `fail` in the reply it shows every agent; its orchestrator reads `action.get("fail", "")`, so a gate's action without the key is valid.

The other shards (`rest`, `mutants-1`, `mutants-2`) were not run at the new pin; task 1.2 runs the whole suite there.

## Decisions

### The pin is named at the owner's word

The proposal pins "agentgraph's `runner-hardening` head named by steering at the time of the owner's word", and names no commit until steering sends one; `ea6e1bd` below is where the breaks were measured on 2026-12-11, not a candidate. Two product items bear on the template:

- **The prompt index cut at 80 characters.** If agentgraph shows an artifact whole wherever the agent needs it, the finisher's whole copy from code (`gates.finisher_record`, steering's item (3)) may become unnecessary. It is not removed without a test that the graph, by itself, delivers `gate`, `verdict` and `approval` whole to the finisher; until then both stand, and `test_agentgraph_inlines_no_cut_copy_beside_the_finishers_record` is re-read against the new `render_prompt` (if agentgraph inlines whole copies, the record's reason for naming no key in backticks changes, and the test with it). The verifier's diff (`gates.verifier_diff`, item (2)) is not affected: no artifact holds it.
- **The registry lock (agentgraph's `registry-os-lock`, landed after `ea6e1bd`).** The lock on the worktree registry becomes the system's (`flock` on POSIX, `msvcrt.locking` on Windows) on a `<registry>.oslock` file that is never deleted; an old-style `.lock` naming a live process is refused by name at start, and a wait that runs out names the holder. No template code takes the lock, but the template hands `Worktrees` its state directory (`gates`, the live run's `state`), so: the re-vendor happens with no run in progress; `test_worktrees_keep_their_record_in_the_state_directory` and any test that lists that directory take the `.oslock` file; the state directory is never on a network file system (stated in AGENTS.md); the template forks nothing without exec while a run is in progress (checked by a grep for `os.fork` and `multiprocessing` at task 1.1); and the driver's end for a run whose lock wait ran out carries agentgraph's text naming the holder (a rehearsal case if the wait can be reached, else a stated limit). The Windows CI shards are run green on attempt 1 before any claim.

### Change 1: `parse_commit` for `SHA`

`gates.py` imports `Worktrees` from `agentgraph.runners.worktree` and `parse_commit` from `agentgraph.core.types`. The implementer's handoff check (`ImplementerGate`) and the job's check (`ExperimentJob`) become `parse_commit(sha) is None` → refused. This is stricter than `SHA` (7 to 40 hex characters): a 12-character prefix and an upper-case id are refused, each a test.

### Change 2: the verifier declares `handoff`

- `VerifierGate.needs` adds `HANDOFF: ["branch", "sha"]`, with `HANDOFF` from `agentgraph.core.types`.
- The gate refuses, before any check runs, when the evidence's `code_sha` is not the handoff's `sha`, compared as parsed full ids, and names both ids in its message. Test: evidence whose `code_sha` differs from the handoff's sha is refused, with both ids in the message.
- A handoff whose `sha` is a 12-character prefix is refused by `parse_commit` (test).
- The verdict's `meta["sha"]` is the handoff's full id; the evidence commit (`evidence_sha`) stays in the gate's own record. `FinisherGate`'s checks (the handoff is the gate's `code_sha`; the board's evidence is the gate's `sha`) read the gate artifact, so they stand.
- agentgraph now checks every artifact a verifier requires for its declared fields as the finishing action leaves the board (its C94). The verifier's `approval` needs (`digest`, `base`, `run`, `code`, `by`) are on the board when the finisher acts; a test checks it.
- Test: the control ends `awaiting_acceptance` at the new pin.

### Change 3: a FAIL ends the run `goal_failed`

- On a FAIL, `FinisherGate` sets `action["fail"]` to its outcome text (the `outcome` artifact's text), never `final`.
- Only the finisher's gate sets `fail`: `Gate.clean` keeps building actions without an agent's `fail` (measured above), and a test with a mutant keeps it so.
- `gates.run_end` and the driver read `goal_failed` as the gate's block (with the outcome), never as dead. The driver's wait for the close (item (5)'s template half) then ends at `goal_failed` instead of `stalled`.
- The experiment-graph spec's sentence that a failed run "ends without it, stalled for a human" changes to `goal_failed` with the FAIL's text.

### Change 4: `dead_lettered` and `timed_out`

`live_run.dead()` becomes `snap.status in ("dead", "dead_lettered")`; the old reading ("stalled" with "(N dead-lettered)") never matches at the new pin. `ENDED` takes the new ends from agentgraph's `RUN_ENDS`. A `dead_lettered` run is quiet, not final (the console can revive it), so the driver ends it as DEAD, as it does a dead-lettered stall today, and never waits for a revive. A run the proposer gate refused must still end REFUSED with the refusal's text when agentgraph ends it `dead_lettered`; measured above, the lowered-threshold rehearsal read NOT APPROVED instead, so its test is red first and the driver's reading of a refused run changes with this change.

### Change 5: the refusal kept whole

The run record keeps a refusal whole (`387e5b1`); only the retry prompt keeps 500 characters. The driver's REFUSED end carries the whole refusal, and the experiment-graph notes' gap about the cut closes for the record. The proposer gate keeps its fix-first order, because the retry still sees 500 characters.

### No change needed (from agentgraph's note)

`Limits.sleep`, the job runner's clock, `LocalBackend.runs_agent_code`, containment's `NOTHING_TO_RUN`, read-only marking, and the mailbox's two new columns: `live_run.read_run`'s `SELECT *` reads take them without harm (a test reads a run record at the new pin).

### Where it goes

The re-vendor and changes 1 and 2 go in one commit on experiment-graph, where `graph/` is vendored: without them the suite can't import or no run ends. Changes 3, 4 and 5 follow there one by one. graph-self-tuning and stats-verdict are restacked onto it. This change's folder moves with it to experiment-graph then; it is on stats-verdict now only so that nothing below it moves before the owner's word.

## Risks

- The candidate moves after this text: the order's first task re-reads agentgraph's notes at the named head and runs the suite there before any template change, so a break the note misses shows as a red test, not a claim.
- Windows: the measured run above is Linux only; the Windows shards are run in CI before any claim.
- The rehearsal stands in only the model. What a real model does at the new pin is unknown until a live run.
