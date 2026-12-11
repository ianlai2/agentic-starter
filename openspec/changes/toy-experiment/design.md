## Context

The kit's unit tests seed each mistake in isolation. Nothing has yet driven a whole experiment through an adopted project. That is where integration bugs live, such as `__pycache__/` making the tree dirty, which turned up just while planning this change. The example has to be small enough to run in seconds in CI, and real enough that the checks have something to catch.

## Decisions

### T1. Commit sources only; adopt into a scratch repo at test time

The example directory holds only hand-written files. The test copies it into a fresh git repo, runs `adopt.sh --with-graph`, and commits there.

Rejected alternatives:
- **Commit an adopted tree under `examples/`.** `verify` treats `--root` as the git toplevel, so its paths wouldn't match `experiments/runs/`. Any later commit to this repo would void the evidence. And a second copy of `ml_checks` would drift from `kits/ml` and confuse mypy.
- **Teach `verify` to run in a subdirectory.** It's useful for monorepos, but it's a separate change with its own risks, and the trust ladder wants the simple case proven first.

### T2. The judge is example code, not kit code

`verify` records; it never judges (graph-foundation D3). The verdict belongs to the verifier node in `experiment-graph`. Until then, the example ships the smallest honest judge:
- It computes the mean over seeds of (candidate − baseline) for the pre-registered metric, from `evidence.json`.
- It compares that mean with `min_improvement` from a committed `threshold.toml`, using `assert_golden_metric(higher_is_better=True, tolerance=0)`.
- It fails closed when the baseline or the metric is missing.

Rejected: a paired bootstrap or permutation test. That belongs to reserve item 9 (`stats-verdict`), and a toy with 3 seeds can't support it honestly.

### T3. Seeded mistakes are switches on the same script

`train.py --split rows` splits rows instead of patients. `train.py --features noise` trains on noise features only. The test edits the eval command in `verify.toml` and commits it, exactly as a person would. So:
- the leak is caught by the check the script runs (`assert_no_group_overlap`), and `drive` stops before any evidence exists;
- the weak model is caught by the judge after a complete, valid lifecycle.

### T4. Prove the adopted copy runs

The test drops `PYTHONPATH` from the environment of every subprocess and asserts that `ml_checks.__file__` resolves inside the scratch repo. Otherwise a green run could be exercising `kits/ml`, which would prove nothing about adoption.

## Riskiest assumption

That the whole lifecycle stays under about 30 seconds in CI, so it can run on every push. The test that checks it is `tests/test_toy_experiment.py` itself, run in the Linux CI job. If it gets slow, shrink the data; don't skip the test.

## Risks

- scikit-learn results can differ across versions. The tests never assert metric values; they assert the verdict, and the margins are designed to be wide: the candidate clearly beats the baseline, and the weak model clearly doesn't.
