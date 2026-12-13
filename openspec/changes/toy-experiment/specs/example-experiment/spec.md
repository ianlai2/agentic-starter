# example-experiment

## ADDED Requirements

### Requirement: A worked example runs the whole lifecycle in an adopted project
The template SHALL ship `examples/toy-experiment/`: hand-written sources for a small grouped-data scikit-learn experiment, with its data, `experiments/verify.toml`, a pre-registration with a machine-readable threshold, a judge script and a README. Adopted into an empty git repository with `adopt.sh --with-graph`, it SHALL pass every `verify` step and the judge.

#### Scenario: Clean experiment passes end to end
- **GIVEN** the example's pre-registration (`experiment.md`, `threshold.toml`) committed on its own in an empty git repository, then the rest of the example committed, then adopted with `adopt.sh --with-graph`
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
The judge SHALL first run `check-evidence` on the evidence and fail if it refuses, then judge the paired differences over at least 5 distinct seeds for the metric named in `threshold.toml` with `ml_checks.stats.verdict` (candidate − baseline when `higher_is_better` is true, baseline − candidate when it is false), and pass only if the mean improvement is at least `min_improvement`, its interval excludes 0, and p ≤ `alpha` (default 0.05). Too few seeds to reach `alpha` SHALL be inconclusive (exit 3), never a pass. It SHALL fail with fewer than 5 distinct seeds, with a seed listed more than once, when the baseline, the metric or a seed's pair is missing, when a metric is not a number (a boolean included), when the seed list or a metric block has the wrong type, when the evidence is unparseable, and when `threshold.toml` is missing, incomplete or doesn't declare `higher_is_better`. The example's `verify.toml` SHALL list everything that scores the candidate under `protected`, and the candidate's tunable settings SHALL live in a file outside that list.

#### Scenario: Weak model
- **GIVEN** the adopted example with its eval command changed to `--features noise` (noise features only) and committed
- **WHEN** drive, evidence, commit, check-evidence and the judge run
- **THEN** every `verify` step exits 0, and the judge exits non-zero and reports an improvement below the threshold

#### Scenario: A loss that got worse
- **GIVEN** a threshold for a `loss` with `higher_is_better = false`, and evidence where the candidate's loss is higher than the baseline's on every seed
- **WHEN** the judge decides
- **THEN** it fails below the bar, and the same threshold passes evidence where the candidate's loss is lower

#### Scenario: Too few seeds to test
- **GIVEN** evidence with 5 seeds and a large improvement, and a threshold with alpha 0.01
- **WHEN** the judge decides
- **THEN** it is inconclusive, saying "insufficient seeds", and never passes

#### Scenario: Baseline missing
- **GIVEN** evidence with no baseline
- **WHEN** the judge runs
- **THEN** it exits non-zero and says there is no baseline to compare with

#### Scenario: Threshold moved after the runs
- **GIVEN** committed evidence, and a later commit that lowers `min_improvement` in `threshold.toml`
- **WHEN** `verify check-evidence` runs
- **THEN** it refuses and lists `threshold.toml`, because the threshold is part of what the runs were made against

#### Scenario: Too few distinct seeds
- **GIVEN** evidence whose seeds are `[0, 1, 2, 3]`
- **WHEN** the judge decides
- **THEN** it fails and says at least 5 distinct seeds are needed

#### Scenario: The judge refuses a repeated seed
- **GIVEN** evidence whose seeds are `[0, 1, 2, 3, 4, 4]`
- **WHEN** the judge decides
- **THEN** it fails and says seed 4 is listed more than once

#### Scenario: A metric that is not a number
- **GIVEN** evidence whose candidate accuracy is `true` on every seed
- **WHEN** the judge decides
- **THEN** it fails and says the metric is not a number, rather than counting `true` as 1

#### Scenario: Hand-edited evidence
- **GIVEN** committed evidence whose metrics were then edited by hand
- **WHEN** the judge runs
- **THEN** it exits non-zero, saying `check-evidence` refused the evidence

### Requirement: The example's pre-registration comes before its code
The example SHALL list `experiment.md` and `threshold.toml` in `preregistration`, and `experiment.md` SHALL say how the threshold was chosen. Evidence from code committed together with the pre-registration SHALL be refused by `check-evidence` and by the judge.

#### Scenario: Threshold committed with the code
- **GIVEN** the adopted example, with a commit that changes `threshold.toml` and `train.py` together
- **WHEN** the lifecycle runs on that commit and the judge runs on its evidence
- **THEN** every step before check-evidence exits 0, and check-evidence and the judge refuse, saying the pre-registration came in the same commit

### Requirement: The change's notes report results only as the committed evidence supports them
Every run section of the change's `notes.md` SHALL name its committed evidence, or say none was kept and call the run exploratory. Seed counts and metric numbers in a section with evidence SHALL match that evidence, and a section without evidence SHALL keep numbers to quoted output. A result produced under an older decision rule, or on seeds added after results were seen, SHALL be reported as exploratory, not as meeting the threshold.

#### Scenario: The config makes no seed claim the pre-registration contradicts
- **GIVEN** `experiment.md`, which says seeds 6 and 7 were computed before it was committed, and `experiments/verify.toml`
- **WHEN** the config's comment on its seed list is read
- **THEN** it calls no seed fresh that `experiment.md` says is not, and says a run on those seeds is exploratory

#### Scenario: The project marks every seed it has run as used
- **GIVEN** `experiments/verify.toml` and the seeds `experiment.md` says have run (0 to 7)
- **WHEN** its `used_seeds` list is read
- **THEN** it lists every one of them and every seed in `seeds`, so the toy has no fresh seed and every toy run is exploratory until the project lists new seeds

#### Scenario: Notes that claim more seeds than the evidence
- **GIVEN** the repo's notes and their committed evidence
- **WHEN** `scripts/notes_evidence.py` compares them
- **THEN** it reports no problem and compares at least one claim; a note saying 5 seeds beside evidence with 3 is reported

#### Scenario: Notes that compare nothing
- **GIVEN** notes whose only run section names evidence but states no claim the check parses, or a repo whose notes compare no claim at all
- **WHEN** `scripts/notes_evidence.py` checks them
- **THEN** it reports the section, or the repo, as having compared no claim

#### Scenario: Evidence that is not committed
- **GIVEN** a run section naming an evidence file that is untracked, or tracked and edited since the last commit
- **WHEN** the check loads it
- **THEN** it refuses the file as not committed, so only evidence at HEAD backs a claim

#### Scenario: Evidence with a repeated seed or a malformed seed entry
- **GIVEN** evidence whose seeds repeat, or whose per-seed entry is not an object of metric values
- **WHEN** the check loads it
- **THEN** it reports the evidence as not valid instead of counting the seed again or crashing
