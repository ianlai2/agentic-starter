## Why

`graph-foundation` built the guard rails (ML check kit, `verify`, governance) and `toy-experiment` proved rung 1 of the trust ladder: one experiment, by hand, through the whole lifecycle. Phase 1 (`ianlai2/agentgraph`, branch `terminal-runners`) now has headless runners, a job runner, handoff by branch and SHA, run records, and the `graph` CLI, with green CI at `f018e56`. This change brings that orchestrator into the template and puts the experiment lifecycle on it, with every gate written as code rather than prose.

## What Changes

- **Vendor `graph/`** byte for byte from `ianlai2/agentgraph` at a recorded SHA. A test checks that the committed `graph/` tree is exactly the upstream tree at that SHA, so nobody edits it in place. Re-vendor once the upstream verifier-handoff fix is green, and record the new SHA.
- **`experiment_graph/`** (template code, outside `graph/`): the experiment lifecycle as a strict pipeline: coordinator → proposer → human approval → implementer → job → verifier → finisher. The coordinator never messages the verifier.
- **Gates as code**, wrapping the runners on top of upstream's own checks:
  - The proposer must produce a parseable pre-registration (metric, `min_improvement`, seeds, compute budget).
  - The implementer runs only after a human approved that exact pre-registration, and can't change the threshold.
  - The job node runs `verify` doctor → launch → drive → evidence at the handoff SHA and commits the evidence on top.
  - The verifier's gate runs `check-evidence` and the project's judge. An agent's "pass" can't override a failing gate.
  - The finisher can finish with success only after a passing gate. It never merges, deploys or pushes.
- **Experiment registry:** one row per successful finish in `runs.db` (a run that fails writes none; its run records still show it) (change, code SHA, evidence path, metric, mean improvement, threshold, gate, verdict).
- **`reflect`:** reads run records and the registry, and writes a proposed OpenSpec change for a human to review. It never applies anything.
- **`adopt.sh --with-graph`** copies `graph/` and `experiment_graph/`, as `graph-foundation` promised.

## Out of scope

- Changes to `ianlai2/agentgraph` (one writer per repo: the agentgraph session).
- A real paid or live CLI run in CI. Tests use scripted agents and real `verify`/judge jobs on `examples/toy-experiment`; a by-hand live run with signed-in CLIs is recorded if one is available.
- Routing, metrics dashboards, skill evals (`graph-self-tuning`); significance tests (`stats-verdict`).

## Impact

- New: `graph/` (vendored), `vendor/graph.json`, `experiment_graph/`, `tests/graph/`.
- Changed: `scripts/adopt.sh` (`--with-graph` copies the graph), `pyproject.toml` (lint and types skip vendored `graph/`; `experiment_graph` is checked), CI (`graph/`'s own tests run in their own job), `AGENTS.md` (Orchestrated mode is real now), README.
