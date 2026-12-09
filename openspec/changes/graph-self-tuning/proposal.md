## Why

`experiment-graph` runs the experiment lifecycle with every gate in code. It is verified end to end with scripted runners (see its `notes.md`). It still uses whichever agent the caller wires to each role, and nobody can see how each agent does across runs. The run records already hold that: vendor, model, tokens, wall time, outcome, and the gate result per call. This change reads them, so the graph can tune itself without loosening a gate.

## What Changes

- **Metrics:** `python -m experiment_graph.metrics --runs data/runs.db [--json]` reports, per role and runner (vendor, model):
  - calls, and outcomes by kind
  - the refusal rate
  - tokens and wall time
  - the share of finished runs whose gate passed

  It fails closed: a missing database, or one with no run records, is an error, not an empty report.
- **Routing:** `experiment_graph.routing` picks the implementer for the next run from candidates in `experiments/routing.toml`, with a seeded Thompson-sampling bandit.
  - **What it learns from:** the gate's code-made result for each finished run, never an agent's verdict.
  - **What it never learns:** who verifies. It picks the first configured verifier whose vendor differs from the chosen implementer's, and refuses if there is none (unless `allow_same_vendor`).
  - **Every decision is written to a `routing` table in `runs.db`,** with the numbers behind it.
- **Ablation report:** `python -m experiment_graph.ablate --runs data/runs.db` compares gate outcomes between runs planned with an ablation arm (a component switched off, recorded with the routing plan) and runs without one.
  - Below a minimum number of finished runs per arm, it says so and proposes nothing.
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
- Changed: `AGENTS.md` and the README describe the commands. The registry schema is unchanged.
