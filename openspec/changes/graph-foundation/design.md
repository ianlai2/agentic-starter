# Design

## Context

- agentic-starter today is language-agnostic: Markdown, two bash scripts and
  generated OpenSpec skills. It has no CI and no tests of its own.
- The steering plan (approved by the user) asks for deterministic checks first,
  then prose (principle 2), and for every correction to become a check at the
  highest layer that works (principle 3).
- Phase 1 (`ianlai2/agentgraph`, branch `terminal-runners`) isn't on GitHub yet,
  so nothing here may depend on graph code.
- OpenSpec 2.3 supports project-local schemas (`openspec schema fork`), which
  can add a required artifact. I checked this on a scratch project.

## Goals / Non-Goals

**Goals:**

- Every ML guard rail the graph's verifier will rely on exists as code, with a
  test showing it catches a real mistake, before the graph lands.
- A plain `adopt.sh` stays exactly as language-agnostic as today, and CI proves it.
- Governance rules are enforced by CI where possible, not only described.

**Non-Goals:**

- Graph code, runners, gates, `reflect`, routing (later changes).
- Supporting ML stacks beyond Python. The kit targets numpy/pandas/PyTorch-style
  projects; jaxtyping works without JAX.
- A full experiment tracker. Evidence is a JSON file per run, which MLflow or
  W&B can ingest later.

## Decisions

### D1. Pre-registration is a required OpenSpec artifact, not a prose rule

`--with-graph` installs an `ml-experiment` schema, forked from `spec-driven`,
with an extra `preregistration` artifact (`experiment.md`: hypothesis, primary
metric, baseline, success threshold, seeds, compute budget). `tasks` requires
it, so the OpenSpec CLI won't produce a task list without a pre-registration.
`openspec/config.yaml` rules only add wording guidance on top.

- *Rejected: rules in `config.yaml` only.* Rules are injected into the prompt,
  which a model can ignore. A required artifact is checked by the CLI.
- *Rejected: editing the template's own `config.yaml`.* That would push ML
  wording into non-ML projects and break the language-agnostic guarantee.

### D2. Kit layout in a target project

`--with-graph` copies:

- `ml_checks/`: an importable Python package (checks and helpers) plus
  `ml_checks/examples/` (example tests a project copies and adapts)
- `experiments/README.md`: the map, plus `experiments/verify.toml` (the
  project's launch, smoke and eval commands)
- `.agents/skills/verify-experiment/`, plus a `.claude/skills/` symlink, the
  same layout OpenSpec uses
- `openspec/schemas/ml-experiment/`

The kit's own self-tests, which prove each check fails on a seeded mistake,
stay in this template's `tests/` and run in its CI.

- *Rejected: publishing the kit as a pip package.* It adds a release process
  before anyone has used it. A copied folder is easy to read and edit, which
  matches principle 4 (the codebase is the memory).

### D3. The verify-experiment CLI

`python -m ml_checks.verify <step>`, with steps matching the skill:

| Step | What it does | Fails when |
|---|---|---|
| `doctor` | Checks the environment: git tree clean, seeds configured, data hash recordable, required packages and devices present | Anything is missing, and it names the fix |
| `launch` | Runs the smoke target from `verify.toml` | Non-zero exit or timeout |
| `drive` | Runs the eval command for N≥3 seeds | Any seed fails |
| `evidence` | Writes `experiments/runs/<sha>/evidence.json` (metrics per seed, mean and spread, config, data hash, seeds, git SHA, command, versions) | Any field is missing, or the SHA doesn't match `HEAD` |
| `cleanup` | Removes temporary outputs listed in `verify.toml` | — |

The thresholds and significance comparison against the baseline belong to the
verifier node in `experiment-graph`. Here, `evidence` records what that node needs.

### D4. The rule → enforcement table is checked by CI

AGENTS.md gets a table with columns `Rule | Class | Layer | Enforced by |
Proven by`. A template test parses it and fails if an `Enforced by` path doesn't
exist, or if a `Proven by` test id isn't found.

### D5. "Corrections become checks" is itself checked

Each change's `notes.md` has a `## Corrections` list, one entry per line:
`- [class] what happened → what fixed it`. `scripts/corrections.py` counts
classes across active and archived changes. A template test fails when a class
appears twice or more with no row for it in the enforcement table. That turns
the procedure into a CI failure that names the fix ("add a check for class X and
a table row").

### D6. Template tooling

The template's own dev tooling lives in `pyproject.toml`: pytest, ruff, mypy,
plus the kit's dependencies, all as dev dependencies. Shell scripts are linted
with shellcheck and tested through pytest with `subprocess` on scratch repos.
CI is one GitHub Actions workflow with these jobs: `openspec validate --all`,
pytest, ruff, mypy, shellcheck.

- *Rejected: bats for the shell tests.* It would be a second test runner;
  pytest covers it.

### D7. Different-vendor review

In this change the rule is documentation plus a PR-template checkbox
("reviewed by a different vendor: <vendor>, PASS/FAIL at <sha>"). It becomes a
code gate in `experiment-graph` (`_validate`, with an `--allow-same-vendor`
override).

## Risks / Trade-offs

- **The template now has Python dev tooling.** It's needed for its CI and the
  opt-in kit, and it's never copied without `--with-graph`. The guarantee test
  (template-adoption) makes a leak a CI failure.
- **pandera/jaxtyping/beartype versions move fast.** Pin them in
  `pyproject.toml`; the kit's self-tests catch breaking upgrades.
- **The schema fork drifts from upstream `spec-driven`.** `openspec update`
  doesn't touch project schemas. A template test diffs the fork against
  upstream, ignoring the added artifact, and fails on unexpected drift.
- **Riskiest assumption:** each check fires on the realistic mistake it targets
  (for example, leakage through a scaler fit before the split). The `Proven by`
  tests exist to check exactly that. If a check can't be made to fail on a
  realistic seeded mistake, it's dropped, not shipped.
