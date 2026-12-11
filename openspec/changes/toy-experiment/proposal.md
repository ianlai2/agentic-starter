## Why

`graph-foundation` built the ML check kit and `verify-experiment`, but nothing yet runs them end to end the way a project would. The trust ladder says to climb rung 1 first: one agent, by hand, until the verification skill passes end to end. This change is that rung: a small, real experiment that goes through the whole lifecycle in an adopted project. It also proves the two mistakes the kit exists for are caught in practice, not only in unit tests: a leaky split, and a result below the pre-registered threshold.

## What Changes

- **`examples/toy-experiment/`**: hand-written sources for a tiny scikit-learn experiment.
  - Grouped tabular data: patients with several rows each, committed as a small CSV with the script that made it.
  - A train script that splits by patient, guards the scaler with `fit_guard`, checks group overlap, and writes metrics.
  - A baseline on the same seeds.
  - A pre-registration (`experiment.md`) and a machine-readable threshold, both committed before any run.
  - `experiments/verify.toml`.
  - A README with the exact commands.
- **A judge script** in the example: it reads `evidence.json` and fails unless the mean paired improvement over the baseline meets the threshold. It fails closed when the baseline is missing. No statistics; those are reserve item 9.
- **An end-to-end test**:
  - It copies the example into a scratch git repo, runs `adopt.sh --with-graph`, then doctor → launch → drive (3 seeds plus baseline) → evidence → commit → check-evidence → judge.
  - It uses the adopted `ml_checks`, not the template's.
  - Variants prove that a leaky split stops `drive` with no evidence written, and that a weak model completes the lifecycle but fails the judge.
- **A by-hand run**, recorded in `notes.md` and the PR, following the `verify-experiment` skill step by step.

## Out of scope

- `graph/` and any orchestration (`experiment-graph`).
- Significance tests, confidence intervals and multiple-comparison handling (reserve item 9, `stats-verdict`).
- Real datasets, GPUs, torch.
- Committing the example's evidence to this repo: its `code_sha` would name a commit in the scratch repo, not here.

## Impact

- New: `examples/toy-experiment/`, `tests/test_toy_experiment.py`.
- CI: the test runs in the existing test job on Linux and Windows (scikit-learn is already a pinned dev dependency, and a skipped test fails CI).
- No change to `adopt.sh` or the kit, unless the end-to-end run finds a bug; any bug found is fixed with a test and logged as a correction.
