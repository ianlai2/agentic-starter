# Pre-registration: visit-level outcome model

Committed on its own, before `train.py`, in the project that runs it:
`verify check-evidence` and `judge.py` refuse evidence whose code was committed
together with this file or `threshold.toml`, or that changed either one after
the runs.

**History, stated plainly.** The bar below was not chosen blind. An exploratory
run on seeds 0, 1 and 2 gave a mean paired improvement of +0.354 (the noise-only
model gave about −0.03), and 0.15 was set after seeing that. Those seeds can't
confirm anything, so the confirmatory run uses fresh seeds that had never been
run when this file was committed.

- **Question:** does a logistic regression on one visit's measurements (`x1`–`x3`)
  predict the patient's outcome `y` better than always guessing the majority class?
- **Unit and split:** patients. Visits of one patient look alike, so the split is
  by patient (`GroupShuffleSplit`, 25% of patients held out), and `train.py`
  checks no patient is on both sides before training.
- **Metric:** `accuracy` on the held-out visits.
- **Baseline:** majority class from the training split, on the same seeds.
- **Seeds:** 3, 4, 5. The candidate and baseline share each seed's split.
- **Decision rule:** pass if the mean over seeds of (candidate − baseline) accuracy is
  at least 0.15 (`threshold.toml`), over at least 3 distinct seeds. No significance
  test: three seeds can't support one.
- **Stop rule:** one attempt per configuration. A failed result is reported, not retried
  with new seeds.
