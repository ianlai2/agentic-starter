---
name: verify-experiment
description: Verify an ML experiment run so anyone can reproduce and audit it. Use before claiming an experiment result, before review, and whenever a change's tasks.md reaches its verification task. Runs doctor, launch, drive (3+ seeds, plus baseline), evidence and cleanup via python -m ml_checks.verify, and checks committed evidence is still valid.
---

# Verify an experiment

Verification proves a result is **reproducible and recorded at an exact
commit**. It doesn't prove the result is good: the verifier judges that
against the pre-registered threshold in the change's `experiment.md`.

Everything is configured in `experiments/verify.toml`. See
`experiments/README.md` for where runs, configs and evidence live.

## Steps

Run them in this order from the repository root. Stop at the first failure,
fix what it names, and start again from `doctor`.

1. **Doctor:** `python -m ml_checks.verify doctor`
   Checks a clean tree, at least 5 seeds (none repeated), data and config present, packages
   installed. Each problem comes with its fix.
2. **Launch:** `python -m ml_checks.verify launch`
   Runs the smoke command (a tiny-budget training run) with a timeout. If it
   fails, nothing else is worth running.
3. **Drive:** `python -m ml_checks.verify drive`
   Runs the eval command once per seed, and the baseline command on the same
   seeds if one is configured. Results go to
   `experiments/runs/<code_sha>/`.
4. **Evidence:** `python -m ml_checks.verify evidence`
   Writes `experiments/runs/<code_sha>/evidence.json`: metrics per seed with
   mean and spread, paired baseline metrics, resolved config, data hash, seeds,
   commands and package versions. Refuses if the code changed since `drive`.
5. **Cleanup:** `python -m ml_checks.verify cleanup`
   Removes the temporary outputs listed in `verify.toml`.

Then commit the evidence, on its own, so the diff since `code_sha` touches
only `experiments/runs/`:

```bash
git add experiments/runs/<code_sha> && git commit -m "<change-id>: evidence at <code_sha>"
```

## Checking evidence later

`python -m ml_checks.verify check-evidence experiments/runs/<code_sha>/evidence.json`

Refused if the files in `preregistration` (the change's `experiment.md`, and a
threshold file if there is one) weren't committed in an earlier commit than
`code_sha`: commit the pre-registration on its own, then the code, then run.

Valid only while nothing outside `experiments/runs/` has changed since
`code_sha`, committed or not, and the data still has the hash recorded at
drive time. If it reports changed files or data, repeat drive and evidence at
the current commit. Don't edit an evidence file by hand.

Where the data isn't available (CI with a gitignored dataset), add
`--skip-data-hash`, and say in your report that the data hash wasn't checked.

## Judging the result

The evidence says what ran; whether it beat the baseline is a separate judgement.
For a paired comparison (the same seeds for candidate and baseline), use
`ml_checks.stats`:

```python
from ml_checks.stats import assert_significant_improvement, paired_differences

diffs = paired_differences(evidence, "accuracy")  # candidate - baseline, per seed
assert_significant_improvement(
    diffs,
    higher_is_better=True,  # accuracy; False for a loss or an error rate
    min_improvement=0.01,
)  # raises with every reason
```

The direction must be given: with none, the check refuses, because a loss that got
worse would otherwise read as a gain.

It passes only when the mean improvement reaches the pre-registered
`min_improvement`, the bootstrap interval excludes 0, and an exact paired
sign-flip test is significant. With n seeds the smallest possible p-value is
2⁻ⁿ, so at `alpha = 0.05` you need **at least 5 seeds** (`verify`'s minimum of 3
can never be significant); it refuses fewer and names how many you need.
Pre-register `alpha` and the seed count with the threshold, before running.

## Reporting

Report the verdict as **inconclusive (gate not isolated)**, which is what
`check-evidence` prints when it finds nothing wrong. These steps run from a tree
the implementer can write (the checker, the compute it starts and the evidence),
so they can refuse a result but can't accept one: a human decides. Never call
the result passed or verified.

When you report a result, give the evidence path, the mean ± std per metric,
the baseline comparison per seed, and `code_sha`. Say plainly what wasn't
verified. Never report a metric that has no evidence file behind it.
