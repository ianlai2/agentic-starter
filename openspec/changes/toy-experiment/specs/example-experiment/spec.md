# example-experiment

## ADDED Requirements

### Requirement: A worked example runs the whole lifecycle in an adopted project
The template SHALL ship `examples/toy-experiment/`: hand-written sources for a small grouped-data scikit-learn experiment, with its data, `experiments/verify.toml`, a pre-registration with a machine-readable threshold, a judge script and a README. Adopted into an empty git repository with `adopt.sh --with-graph`, it SHALL pass every `verify` step and the judge.

#### Scenario: Clean experiment passes end to end
- **GIVEN** the example copied into an empty git repository, committed, and adopted with `adopt.sh --with-graph`
- **WHEN** doctor, launch, drive, evidence, a commit of `experiments/runs/`, check-evidence and the judge run in that order
- **THEN** every step exits 0, and the judge reports the mean paired improvement and the threshold it met

#### Scenario: The adopted kit is the one that runs
- **GIVEN** the adopted example, run with no `PYTHONPATH` set
- **WHEN** the smoke run reports where it imported `ml_checks` from
- **THEN** that path is inside the adopted repository, not the template's `kits/ml`

### Requirement: The example catches a leaky split before any evidence exists
The train script SHALL split by patient and check, before training, that no patient is in both train and test, and SHALL fit its scaler through `fit_guard`. Switched to a row-level split (`--split rows`), the check SHALL stop the run, so `drive` fails and no evidence can be written.

#### Scenario: Leaky split
- **GIVEN** the adopted example with its eval command changed to `--split rows` and committed
- **WHEN** `verify drive` runs
- **THEN** it exits non-zero, the output names the patients found in both splits, and `verify evidence` refuses because there are no complete drive results

### Requirement: The judge applies the pre-registered threshold and fails closed
The judge SHALL read `evidence.json`, compute the mean over seeds of (candidate − baseline) for the metric named in `threshold.toml`, and fail unless that mean is at least `min_improvement`. It SHALL fail when the baseline, the metric or a seed's pair is missing, when the evidence is unparseable, and when `threshold.toml` is missing or incomplete. It makes no significance claim.

#### Scenario: Weak model
- **GIVEN** the adopted example with its eval command changed to `--features noise` (noise features only) and committed
- **WHEN** drive, evidence, commit, check-evidence and the judge run
- **THEN** every `verify` step exits 0, and the judge exits non-zero and reports an improvement below the threshold

#### Scenario: Baseline missing
- **GIVEN** evidence with no baseline
- **WHEN** the judge runs
- **THEN** it exits non-zero and says there is no baseline to compare with

#### Scenario: Threshold moved after the runs
- **GIVEN** committed evidence, and a later commit that lowers `min_improvement` in `threshold.toml`
- **WHEN** `verify check-evidence` runs
- **THEN** it refuses and lists `threshold.toml`, because the threshold is part of what the runs were made against
