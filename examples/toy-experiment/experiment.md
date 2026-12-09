# Pre-registration: visit-level outcome model

Committed on its own, before `train.py`, in the project that runs it:
`verify check-evidence` and `judge.py` refuse evidence whose code was committed
together with this file or `threshold.toml`, or that changed either one after
the runs.

**History, stated plainly.** The bar below was not chosen blind. An exploratory
run on seeds 0, 1 and 2 gave a mean paired improvement of +0.354 (the noise-only
model gave about −0.03), and 0.15 was set after seeing that. Those seeds can't
confirm anything, so the confirmatory run used fresh seeds 3, 4 and 5 that had
never been run when this file was first committed. Seeds 6 and 7 were added later
(so a significance test could reach p ≤ 0.05), after their differences had been
computed while checking that five seeds were enough; they are not fresh. Until
10 December the decision rule below had a 3-seed floor; the judge now needs 5. The committed batch-2 result (seeds 3, 4 and 5) was produced under the
old rule, so it is exploratory under this one, and so is any result that uses seeds 6
and 7. A confirmatory result needs a seed list that has never been run.

- **Question:** does a logistic regression on one visit's measurements (`x1`–`x3`)
  predict the patient's outcome `y` better than always guessing the majority class?
- **Unit and split:** patients. Visits of one patient look alike, so the split is
  by patient (`GroupShuffleSplit`, 25% of patients held out), and `train.py`
  checks no patient is on both sides before training.
- **Metric:** `accuracy` on the held-out visits.
- **Baseline:** majority class from the training split, on the same seeds.
- **Seeds:** 3, 4, 5, 6, 7. The candidate and baseline share each seed's split.
- **Decision rule:** higher accuracy is better. Pass if the mean over seeds of
  (candidate − baseline) accuracy is at least 0.15 (`threshold.toml`) over at least 5
  distinct seeds, its 95% bootstrap interval excludes 0, and an exact one-sided paired sign-flip test gives
  p ≤ 0.05 (`ml_checks.stats.verdict`). Five seeds are run because the smallest p with
  n non-zero differences is 2⁻ⁿ; fewer can't reach 0.05, and the judge then says
  "insufficient seeds", inconclusive, never a pass.
- **Stop rule:** one attempt per configuration. A failed result is reported, not retried
  with new seeds.

The decision rule, as the experiment graph's gate reads it (it must agree with
`threshold.toml` and with the text the human approves):

```toml
metric = "accuracy"
min_improvement = 0.15
higher_is_better = true
alpha = 0.05
```
