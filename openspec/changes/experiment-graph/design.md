## Context

agentgraph runs agents as nodes that message each other through a durable mailbox. Edges are permissions. Each runner returns an action (`send`, `artifacts`, `final`), and the orchestrator's `_validate` checks its shape and edges. `ImplementerHandoff` commits the implementer's worktree and publishes a `handoff` artifact (branch, SHA); `VerifierHandoff` checks out exactly that SHA read-only and runs a test command as an objective gate. Upstream is adding, after `f018e56`, a rule that a message to the verifier is rejected unless a `handoff` exists, and that a missing precondition is rejected once with no retry. The first real run failed because the coordinator pinged the verifier before any handoff existed.

## Decisions

### G1. Vendor verbatim, check it by tree id

`graph/` is copied unchanged and `vendor/graph.json` records the repo, branch, commit and the git tree id of `graph/` at that commit. A test compares `git rev-parse HEAD:graph` with the recorded tree id and refuses uncommitted edits under `graph/`.
- Rejected: **a git submodule.** `adopt.sh` copies files into projects, and submodules complicate that and Windows checkouts.
- Rejected: **patching `graph/` locally.** Two writers would diverge; fixes go upstream through the agentgraph session.

### G2. Our lifecycle lives in `experiment_graph/`, wrapping runners

Gates are runner wrappers (like upstream's `ImplementerHandoff`) that raise `InvalidAction` when a precondition fails, or rewrite the action from code-made facts. This needs no change to vendored code, and it composes with upstream's handoff gate.
- Rejected: **subclassing `Orchestrator._validate`.** Private API; it would break on re-vendor.

### G3. Strict pipeline

Edges: coordinator → proposer; proposer → human, implementer; implementer → job; job → verifier; verifier → finisher, implementer (one rework loop); finisher finishes. The coordinator has no edge to the verifier, and a test asserts the edge set.

### G4. Facts travel as code-written artifacts

`preregistration` (TOML, parsed by code), `approval` (written by code when the human's reply approves; holds the SHA-256 of the pre-registration it approves), `handoff`, `evidence` (written by the job wrapper: code SHA, evidence path, evidence commit), `gate` (written by the verifier wrapper). Agents read them but can't forge them: a wrapper overwrites any agent-written artifact with a reserved key.

### G5. The verdict is the gate's

The verifier wrapper runs `verify check-evidence` and the judge command at the evidence commit. If either fails, the recorded verdict is `fail` whatever the agent said, and the disagreement is recorded. The finisher's wrapper refuses `final` success unless the gate passed.

### G6. Registry in `runs.db`

An `experiments` table beside upstream's `run_records`, written by the finisher wrapper in one transaction. `reflect` reads both.

## Riskiest assumption

That the gates hold under real agents that ignore instructions. Scripted agents in `tests/graph/` play the adversary: messaging out of order, forging artifacts, claiming pass on a failing gate, moving the threshold. Each must be refused.

## Risks

- Upstream changes the handoff gate's exception type on re-vendor. The tests pin our behaviour (refused, no success), not the exception class.
- `graph/` adds a second lint/type config; template lint skips it, and `graph/`'s own checks run in CI as upstream's `vendored` job does.
