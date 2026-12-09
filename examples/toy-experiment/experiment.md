# Pre-registration: visit-level outcome model

Written and committed before any run. Changing it after the runs is visible in
git, and `verify check-evidence` refuses evidence once `threshold.toml` changes.

- **Question:** does a logistic regression on one visit's measurements (`x1`–`x3`)
  predict the patient's outcome `y` better than always guessing the majority class?
- **Unit and split:** patients. Visits of one patient look alike, so the split is
  by patient (`GroupShuffleSplit`, 25% of patients held out), and `train.py`
  checks no patient is on both sides before training.
- **Metric:** `accuracy` on the held-out visits.
- **Baseline:** majority class from the training split, on the same seeds.
- **Seeds:** 0, 1, 2. The candidate and baseline share each seed's split.
- **Decision rule:** pass if the mean over seeds of (candidate − baseline) accuracy is
  at least 0.15 (`threshold.toml`). No significance test: three seeds can't support one.
- **Stop rule:** one attempt per configuration. A failed result is reported, not retried
  with new seeds.
