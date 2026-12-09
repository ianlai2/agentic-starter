# Proposal

## Why

The user does mainly ML/AI work and wants the agentgraph orchestrator folded into
this template as an opt-in `graph/`, driving terminal coding agents rather than
LLM APIs. That orchestrator (Phase 1, `ianlai2/agentgraph` branch
`terminal-runners`) is not on GitHub yet; its only branch is `main`, at
`9df26ec`, which still calls the provider SDKs.

Steering principle 1 is "trust first, then parallel", so Phase 2 is split into
three OpenSpec changes, each verified before the next starts:

| Change | Scope | Depends on |
|---|---|---|
| **`graph-foundation` (this one)** | The guard rails the graph will run inside: the opt-in ML check kit, ML proposal rules, the `verify-experiment` skill, `experiments/` map, CI, the AGENTS.md governance sections, `adopt.sh --with-graph` and the language-agnostic guarantee | Nothing |
| `experiment-graph` | Vendor `graph/` from the verified Phase 1 SHA; the experiment-lifecycle graph with gates in `_validate`; `reflect`; `runs.db` and the experiment registry | Phase 1 verified |
| `graph-self-tuning` | Routing bandit, metrics in `graph status --json`, skill-edit evals, weekly ablation | `experiment-graph` verified end to end |

This change builds everything that doesn't wait on Phase 1, so the checks exist
before any agent writes graph code (principle 3: add the check first to stop
spread).

## What Changes

- **Language-agnostic guarantee.** A CI test runs `adopt.sh` without flags on a
  scratch repo and fails if any Python file or `graph/` appears.
- **`adopt.sh --with-graph`.** Copies the ML check kit, `experiments/` map and
  `verify-experiment` skill into a project, never overwriting. (It copies
  `graph/` too once `experiment-graph` lands; until then the flag says so.)
- **ML check kit (`kits/ml/`, Python, opt-in).** Pytest checks and helpers for:
  train/test leakage, pandera data schemas, jaxtyping + beartype tensor shapes,
  pydantic run configs, a golden-metric regression test, a determinism test, and
  a `smoke-run` target. Each check ships with a test proving it fails on a
  seeded real-world mistake.
- **ML rules in `openspec/config.yaml`,** applied only in `--with-graph`
  projects: every proposal pre-registers hypothesis, metric, baseline, success
  threshold and compute budget.
- **`verify-experiment` skill** with Launch, Doctor, Drive, Evidence, Cleanup,
  backed by a small CLI. Evidence is a JSON record of metrics, config, data
  hash, seeds and git SHA.
- **`experiments/` map:** where runs, configs and evidence live, and how to find
  them.
- **AGENTS.md:** an "Orchestrated mode" section, a rule → enforcement table, the
  "corrections become checks" procedure, and the different-vendor review rule.
- **CI (GitHub Actions):** `openspec validate --all`, the template's own tests,
  lint (ruff, shellcheck) and types (mypy) for `kits/` and `scripts/`.
- **A "Corrections" log** in each change's `notes.md`, with a class tag, used
  by the retro.

## Capabilities

### New Capabilities

- `template-adoption`: how `adopt.sh` adds this setup to a project, with and
  without `--with-graph`, and the never-overwrite and language-agnostic
  guarantees.
- `ml-check-kit`: the opt-in deterministic checks for ML projects and the proof
  that each one catches the mistake it targets.
- `experiment-verification`: the `verify-experiment` skill, its CLI and the
  evidence record a run must produce.
- `agent-governance`: the rule → enforcement table, the corrections-become-checks
  procedure, and the different-vendor review rule, with CI keeping the table
  honest.

### Modified Capabilities

None. There are no specs in `openspec/specs/` yet.

## Out of scope

- The graph itself, runners, gates, `reflect`, `runs.db`, the registry: these are
  in `experiment-graph`.
- Routing, metrics dashboards, skill evals: these are in `graph-self-tuning`.
- Any change to `ianlai2/agentgraph` (one writer per repo: the agentgraph session).
- Merging. This stops at a draft PR.

## Impact

- New: `kits/ml/`, `.github/workflows/ci.yml`, `tests/` (template self-tests),
  `skills/verify-experiment/`, `experiments/README.md` template, `pyproject.toml`
  for the template's own tooling.
- Changed: `scripts/adopt.sh` (new flag), `AGENTS.md`, `README.md`,
  `openspec/config.yaml` (ML rules added only by `--with-graph`).
- New dev dependencies, used only in CI and in `--with-graph` projects: pytest,
  ruff, mypy, pandera, jaxtyping, beartype, pydantic, numpy. No API SDKs.
