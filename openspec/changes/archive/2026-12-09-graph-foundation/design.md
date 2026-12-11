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
| `doctor` | Checks the environment: git tree clean, seeds configured (at least 3), data hash recordable, required packages present | Anything is missing, and it names the fix |
| `launch` | Runs the smoke command from `verify.toml`, with `launch_timeout` seconds (default 120) | Non-zero exit or timeout |
| `drive` | Runs the eval command once per seed, and the optional `baseline` command on the same seeds | Any seed fails |
| `evidence` | Writes `experiments/runs/<code_sha>/evidence.json` | Any field is missing, or the code changed since `code_sha` (see below) |
| `cleanup` | Removes temporary outputs listed in `verify.toml` | — |

**What `evidence.json` holds:**
- `schema_version` (starting at 1)
- `code_sha`: the commit the runs were made from (a clean tree is required, so it is exact)
- metrics per seed, with their mean and standard deviation
- paired per-seed baseline metrics, when `baseline` is configured
- the resolved config, the data hash, the seeds, the exact commands and package versions

**Evidence and `HEAD`.** Committing `evidence.json` moves `HEAD`, so evidence
can't be required to sit at `HEAD`. Instead, evidence is valid at a later
`HEAD` only if `git diff --no-renames --name-only <code_sha>..HEAD` lists
nothing outside `experiments/runs/` and the working tree has no uncommitted
changes outside it. `--no-renames` matters: without it, a file renamed into
`experiments/runs/` shows only its new name. `drive` hashes the data before the
runs; `evidence` and `check-evidence` re-hash and refuse on a mismatch, so a
gitignored dataset can't drift silently. `--skip-data-hash` is the explicit
opt-out for CI without the data. The same rules are exposed as
`verify check-evidence`, for the verifier node in `experiment-graph` to use.

The thresholds and significance tests against the baseline belong to that
verifier node. Here, `evidence` only records what it needs.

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

Correction classes come from a fixed list in `scripts/correction-classes.txt`,
one class per line, each with a short description. An entry with an unknown
class fails the test with "reuse an existing class or add this one to
scripts/correction-classes.txt". Without a fixed list, synonyms would slip past
the twice rule.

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

### D8. How the preprocessing-leakage check works, and what it can't see

A scaler fitted before the split can't be detected from the model's outputs.
The kit detects it by watching the fit instead:

- `fit_guard(estimator, test_ids)` wraps any object with a `.fit` (sklearn
  transformers, pipelines, or anything with that method). It records the row
  ids of each `X` passed to `fit`, `fit_transform`, `fit_predict`,
  `fit_resample` and `partial_fit`, read from an explicit `ids=` argument or
  from a pandas index whose labels aren't integers. Integer labels are what
  every `reset_index(drop=True)` produces, so they could be renumbered
  positions; with those, `ids=` is required. A full fit replaces what was recorded; `partial_fit` adds to
  it. It fails if those ids intersect the declared test ids, and the failure
  lists the overlapping ids.
- `assert_fit_excludes(estimator, test_ids)` checks a guard after the fact,
  for use in tests. It fails if the guard was never fitted, because then
  nothing was checked.
- Every check fails closed: input it can't judge (NaN, an empty test set, a
  missing id or time) raises instead of passing.

**What it can't catch**, stated in the kit's README and docstrings so a pass
isn't read as proof of no leakage:
- statistics computed by hand outside a `.fit` call (for example `X.mean()`
  on the full data)
- arrays that carry no row ids, unless the caller passes `ids=`
- leakage through feature engineering that uses labels or future data. The
  temporal and group checks cover some of this, not all.
- leakage that happens before the data reaches the guarded estimator (for
  example in an upstream pipeline that isn't wrapped)

### D9. Windows and symlinks

The template must work on Windows with Git Bash. A Windows checkout without symlink
support turns the `.claude/skills/*` symlinks into short text files, and
Claude Code can't load those skills.

- `adopt.sh` checks whether the target supports symlinks: it creates one in a
  temp dir and reads it back. If it doesn't, it copies the skill folders into
  `.claude/skills/` instead of linking them. This holds with and without
  `--with-graph`, and for the `.claude` links OpenSpec makes, which it replaces
  with copies after `openspec init`.
- CI runs `tests/test_adopt.py` on `ubuntu-latest` and `windows-latest` (in
  Git Bash).
- A test asserts that the installed `.claude/skills/*/SKILL.md` files are
  readable regular files, or symlinks that resolve, with valid frontmatter.
- The template repo itself keeps its symlinks. The README tells Windows users
  to clone with `core.symlinks=true`, or to run `adopt.sh` on their checkout,
  which repairs the links.

### D10. Lazy imports in the kit

Each check module imports its heavy dependency (pandera, jaxtyping, beartype,
pydantic) inside the module, not in `ml_checks/__init__.py`. That way
`from ml_checks.leakage import ...` works with only numpy and pandas installed.
A test imports each module in a subprocess with the other dependencies hidden.

### D11. Projects get a project version of AGENTS.md, and adopt.sh is the only entry point

The template's `AGENTS.md` now carries the template's own enforcement rows,
which point at `scripts/adopt.sh` and `tests/...`. A project doesn't have those
files. So `adopt.sh` writes a project version: it drops paragraphs between
`<!-- template-only:start -->` and `<!-- template-only:end -->`, and keeps only
the header and separator of the rule → enforcement table. Markers go around
whole paragraphs only, because a comment line inside a Markdown table ends the
table. `scripts/correction-classes.txt` is plain text, so plain adoption copies it.

GitHub's "Use this template" route would also hand a new project this repo's
`pyproject.toml`, `tests/`, CI and `kits/`, with no test covering it. The
README now sends new projects through `adopt.sh` on an empty repo, so the
language-agnostic guarantee test covers every route. This supersedes the
earlier advice to tick "Template repository" in the repo settings.

## Risks / Trade-offs

- **The template now has Python dev tooling.** It's needed for its CI and the
  opt-in kit, and it's never copied without `--with-graph`. The guarantee test
  (template-adoption) makes a leak a CI failure.
- **pandera/jaxtyping/beartype versions move fast.** Pin them in
  `pyproject.toml`; the kit's self-tests catch breaking upgrades.
- **The schema fork drifts from upstream `spec-driven`.** `openspec update`
  doesn't touch project schemas. A template test diffs the fork against
  upstream, ignoring the added artifact, and fails on unexpected drift.
- **The determinism helper is exact by default.** GPU runs are often not
  bit-exact, so `assert_deterministic` takes `atol`/`rtol`, and the evidence
  records the tolerance used.
- **Riskiest assumption:** each check fires on the realistic mistake it targets
  (for example, leakage through a scaler fit before the split). The `Proven by`
  tests exist to check exactly that. If a check can't be made to fail on a
  realistic seeded mistake, it's dropped, not shipped.
