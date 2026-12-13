## Why

The toy judge and the experiment graph's gate pass a result when the mean paired improvement over the baseline meets a pre-registered threshold. That catches a weak model. It doesn't say whether the improvement is more than seed-to-seed noise, and with 3 seeds it can't. The verifier needs a way to make that call honestly, and to refuse when there are too few seeds for the test to ever succeed.

## What Changes

- **`ml_checks/stats.py`** (numpy only), in the opt-in ML kit:
  - `paired_differences(evidence, metric)` reads per-seed candidate and baseline values from `verify` evidence. It fails closed on missing seeds, a missing baseline, and non-finite or non-numeric values.
  - `paired_bootstrap_ci(diffs, confidence, resamples, seed)`: a percentile bootstrap interval for the mean difference.
  - `paired_permutation_test(diffs, seed)`: a one-sided sign-flip test of "candidate is better". It is exact up to 16 seeds and Monte Carlo beyond.
  - `verdict(diffs, min_improvement, higher_is_better, alpha, ...)`: refuses a metric with no declared direction, and passes only if the mean meets the threshold, the interval's lower bound is above 0, and p ≤ alpha. It reports each part.
  - `assert_significant_improvement(...)` raises `CheckFailed` with the reasons. It refuses up front when n seeds can't reach `alpha` (the smallest possible p of the exact test is 2⁻ⁿ), and says how many seeds are needed.
- **Tests on synthetic data where the truth is known:**
  - a real effect is detected, and its interval covers the true mean;
  - with no effect the false-positive rate stays near `alpha` over many datasets;
  - interval coverage is near the nominal level;
  - too few seeds are refused;
  - the same seed gives the same answer.
- The check joins the kit's fail-closed and empty-and-unparseable meta-tests.

## Out of scope

- Wiring the verdict into the toy judge or the experiment graph's gate. That needs an `alpha` field in the pre-registration, which is the user's call; it is recorded in `notes.md`.
- Multiple-comparison correction across many experiments.
- Non-paired designs and Bayesian methods.

## Impact

- New: `kits/ml/ml_checks/stats.py` and `tests/kit/test_stats.py`.
- Changed: the meta-tests, which cover the new check; `kits/ml/README` and the `verify-experiment` skill, which say when to use it; `AGENTS.md`, if a row is needed.
