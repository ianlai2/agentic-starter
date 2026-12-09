## Why

`experiment-graph` runs the experiment lifecycle with every gate in code. It is verified end to end with scripted runners (see its `notes.md`). It still uses whichever agent the caller wires to each role, and nobody can see how each agent does across runs. The run records already hold that: vendor, model, tokens, wall time, outcome, and the gate result per call. This change reads them, so the graph can tune itself without loosening a gate.

## What Changes

- **Metrics:** `python -m experiment_graph.metrics --runs data/runs.db [--json]` reports, per role and runner (vendor, model):
  - calls, and outcomes by kind
  - the refusal rate
  - tokens and wall time
  - the share of finished runs whose gate passed

  It fails closed: a missing database, or one with no run records, is an error, not an empty report.
- **Routing:** `experiment_graph.routing` draws the implementer for a run from the shares in `experiments/routing.toml`, with a seed. It is built and tested, but the graph doesn't call it, so it changes no real run until a human wires a launcher.
  - **What can change it:** only a human editing the shares. `python -m experiment_graph.routing` proposes a bounded change (an OpenSpec change) from the gates' signed results, counting only implementer-stage outcomes; it never edits the config.
  - **What it never learns:** who verifies. It picks the first configured verifier whose vendor differs from the chosen implementer's, and refuses if there is none (unless `allow_same_vendor`).
  - **Every plan is written to a `routing` table in `runs.db`,** with its seed, code SHA and config digest, for a run the orchestrator started.
- **Signed ledger:** the gates sign each stage outcome with a key kept outside every git work tree; routing and ablation read only rows that pass the integrity check.
- **Ablation report:** `python -m experiment_graph.ablate --runs <runs.db> --key <ledger.key>` pairs runs planned with an ablation arm with normal runs of the same seed and implementer, and compares their signed gate outcomes.
  - Below a minimum number of counted pairs per arm, it says so and proposes nothing.
  - Otherwise it writes a proposal-only OpenSpec change, like `reflect`. It never applies anything.
  - Scheduling it weekly is the user's own scheduled task; the graph doesn't schedule itself.

## Out of scope

- **Metrics in `graph status --json`:** that is upstream's CLI (`ianlai2/agentgraph`, one writer). This change reads `runs.db` itself, and requests the upstream addition separately.
- **Skill-edit evals:** backlog item `skill-evals`.
- **Significance tests:** reserve item `stats-verdict`. Ablation reports counts and means, and makes no significance claim.
- **Runs with real agent CLIs:** deferred until upstream's `runner-containment` is vendored. Tests use scripted runners only.
- **Routing the verifier, coordinator, proposer or finisher by outcome.**

## Impact

- New: `experiment_graph/metrics.py`, `routing.py`, `ablate.py`; tests in `tests/graph/`; `experiments/routing.toml` template (installed by `--with-graph`).
- Changed: `AGENTS.md` and the README describe the commands. The registry gains a `ledger` table; `experiments` is unchanged. `graph.build` takes an `arm`, and every gate signs its stage outcome.
