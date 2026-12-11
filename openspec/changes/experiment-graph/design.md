## Context

agentgraph runs agents as nodes that message each other through a durable mailbox. Edges are permissions. Each runner returns an action (`send`, `artifacts`, `final`), and the orchestrator's `_validate` checks its shape and edges. `ImplementerHandoff` commits the implementer's worktree and publishes a `handoff` artifact (branch, SHA); `VerifierHandoff` checks out exactly that SHA read-only and runs a test command as an objective gate. Upstream is adding, after `f018e56`, a rule that a message to the verifier is rejected unless a `handoff` exists, and that a missing precondition is rejected once with no retry. The first real run failed because the coordinator pinged the verifier before any handoff existed.

## Decisions

### G1. Vendor verbatim, check it by tree id

`graph/` is copied unchanged with `git archive <sha> graph | tar -x` (so file modes match), and `vendor/graph.json` records the repo, branch, commit and the git tree id of `graph/` at that commit. A test compares `git rev-parse HEAD:graph` with the recorded tree id and refuses uncommitted edits under `graph/`.
- Rejected: **a git submodule.** `adopt.sh` copies files into projects, and submodules complicate that and Windows checkouts.
- Rejected: **patching `graph/` locally.** Two writers would diverge; fixes go upstream through the agentgraph session.

### G2. Our lifecycle lives in `experiment_graph/`, wrapping runners

Gates are runner wrappers (like upstream's `ImplementerHandoff`) that raise `InvalidAction` when a precondition fails, or rewrite the action from code-made facts. This needs no change to vendored code, and it composes with upstream's handoff gate.
- Rejected: **subclassing `Orchestrator._validate`.** Private API; it would break on re-vendor.

### G3. Strict pipeline, enforced on the sending side

Edges: coordinator → proposer; proposer → human, implementer, finisher (a declined proposal); implementer → job; job → verifier, finisher (a refused handoff or a failed launch, reported by code); verifier → finisher, implementer (one rework loop); finisher finishes. The coordinator has no edge to the verifier: its send is dropped on the sending side, like every other send a gate would refuse. A test asserts the edge set, and another that nothing from the coordinator reaches the verifier.

At `f018e56` a refused action is retried with backoff up to `max_attempts`, spending a call each time; that is how the first real run used up its budget. So every wrapper also checks preconditions on the *sending* side: it drops a `send` the next node would refuse (for example to the implementer before an approval exists) and records why in `notes`, so the refusal costs nothing. The receiving side still refuses, as a backstop. Tests pin "the inner agent was never invoked" and "no success row", not an exception class.

### G4. Facts travel as code-written artifacts

`preregistration` (TOML, parsed by code), `approval`, `handoff`, `evidence` (written by the job wrapper: code SHA, evidence path, evidence commit), `gate` (written by the verifier wrapper). Agents read them but can't forge them: **every** node is wrapped, coordinator and finisher included, and the wrapper strips any agent-written artifact with a reserved key.

Approval is a question code asks, not a hash an agent could compute and claim. When the proposer publishes a valid pre-registration, its wrapper sends `human` a message with the pre-registration and a code: the SHA-256 of the pre-registration, the run id and the base commit together (`gates.approval_code`; steering's item (1) after the fourth live attempt, where two runs on different bases asked for the same code), with the run and base it covers. An approval counts only if it arrives from sender `human` and reads `approve <first 12 hex of that code>`, for this run at the base as it is when the reply arrives. The wrapper then writes `approval` with the pre-registration's hash, the base, the run and the full code, from the board as it was when the reply arrived, and refuses a `preregistration` change in the same action.

### G4b. What the implementer may not touch

The verifier's gate runs code from the implementer's own tree, so that tree must not be able to change the gate. A handoff whose diff from the approved base commit touches a protected path is refused: the judge, `threshold.toml`, `experiments/verify.toml`, `ml_checks/`, `experiment_graph/`, `graph/`, and `experiment.md`. `min_improvement` comes from the approved `preregistration` artifact, not from a file in the worktree.

### G5. The verdict is the gate's

The verifier wrapper runs `verify check-evidence` and the judge at the evidence commit, with the approved threshold. If either fails, the recorded verdict is `fail` whatever the agent said, and the disagreement is recorded. The finisher's wrapper refuses `final` success unless the gate passed for the SHA named in `gate`, and refuses if `handoff` has moved past that SHA. Success means a registry row, not `done`: `done` only says some node set `final`.

### G5c. The gate trusts nothing the implementer can write (review of `5bf57d8`)

Each project lists what scores its candidate (scoring code, eval config, data) under `protected` in `experiments/verify.toml`; the gate reads that list at the approved base, refuses a missing or empty one, and refuses a handoff that changes a listed path or adds a module next to a listed script (`python train.py` imports from its own directory first). The toy lists `train.py`, `configs/eval.toml`, `data/` and `make_data.py`, and keeps the knobs a candidate tunes in `configs/model.toml`. A project may list less, so as a second layer the gate also binds the evidence to the approved base: `experiment_graph.bind` re-runs the base's baseline command at a read-only checkout of the base and compares it per seed (tolerance 1e-9), compares the data hash with the base's data, and compares the approved metric and bar with the base's committed `threshold.toml`. The other option steering offered was to record the baseline output and data hash at the human gate and compare against those. It would avoid re-running the baseline on every verifier call, and would work with a gitignored dataset. It was not taken, because it needs the human gate to run the baseline before approval. Every interpreter the graph starts goes through `gates.trusted_python` (`-P`, the trusted tree on `PYTHONPATH`, started in the trusted repo). The handoff is read from the implementer's worktree, not the agent's artifact. A refusal reaches the finisher through the job, since the implementer has no edge to it.

### G5b. Files the graph leaves in a project

Worktrees live in `.worktrees/` (already gitignored), the job runner writes `.agentgraph-job.json` into its working directory while a job runs, and the databases default to `data/agentgraph.db` and `data/runs.db`. `adopt.sh --with-graph` gitignores the last three, or `verify` would see an untracked file and refuse. Jobs run `verify` with the orchestrator's own interpreter; the eval commands inside `verify.toml` use `python` from `PATH`, which `child_env()` passes through.

### G6. Registry in `runs.db`

An `experiments` table beside upstream's `run_records`, written by the finisher wrapper in one transaction. `reflect` reads both.

## Riskiest assumption

That the gates hold under real agents that ignore instructions. Scripted agents in `tests/graph/` play the adversary: messaging out of order, forging artifacts, claiming pass on a failing gate, moving the threshold. Each must be refused.

## Risks

- Upstream changes the handoff gate's exception type on re-vendor. The tests pin our behaviour (refused, inner agent not invoked, no success row), not the exception class.
- The graph-foundation scenario "Graph not yet available" stops being true once `graph/` exists; its test and spec move to "`--with-graph` copies the graph".
- `graph/` adds a second lint/type config; template lint skips it, and `graph/`'s own checks run in CI as upstream's `vendored` job does.

## Run end states (landed with the re-vendor at `56005bb`)

Today every template run ends `stalled`: a run the gate blocked, a run whose agent died and
a run waiting for the human all look the same, and "accepted by the human gate (test gate
inconclusive)" can't be reached through the lifecycle. Upstream's `gate-isolation` branch
adds the states to land on: `awaiting_acceptance` (a passing gate that isn't isolated,
stopped until `Control.accept` or `reject`) and `accepted` (never `done`, never a pass).

- **Not isolated → the human gate.** With the re-vendored graph, the finisher of a run whose
  checks all passed on a gate not proven isolated returns its `final` ("INCONCLUSIVE (gate
  not isolated): ..."), and the verifier's record carries a passing verdict from a gate
  that declares no isolation proof, so upstream's `_final_gate_mark` stops the run at
  `awaiting_acceptance`; `accept` ends it `accepted`, with upstream's "[accepted by the
  human gate (test gate inconclusive)]". No pass record either way.
- **Blocked is not dead.** Upstream still ends both a blocked and a dead run `stalled`. The
  template decides between them from the finisher's `outcome`, as the live-run driver
  does: `gates.run_end(row, artifacts)` is `blocked` for a FAIL outcome, `dead` for a run
  with none, and follows the status otherwise. A distinct upstream status for a run a
  node ended on purpose (a `failed` with the finisher's reason) would be better, and is an
  agentgraph request, not a change here.

The tests were written first and failed on the old copy (`'stalled' == 'awaiting_acceptance'`,
no `gates.run_end`); with the re-vendor they are `tests/graph/test_run_ends.py` and pass. To
get there the verifier's record carries the agent's pass with the gate's NOT_ISOLATED result
(upstream's `PASSABLE`), and the finisher returns its INCONCLUSIVE final instead of none.
