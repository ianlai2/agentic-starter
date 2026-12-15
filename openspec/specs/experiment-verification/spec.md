# experiment-verification Specification

## Purpose

A repeatable way for any agent to launch, check and record an ML experiment run so that its result can be verified independently at a specific git SHA.

## Requirements

### Requirement: Verify-experiment steps
`python -m ml_checks.verify` SHALL provide the steps `doctor`, `launch`, `drive`, `evidence` and `cleanup`, configured by `experiments/verify.toml`, and the `verify-experiment` skill SHALL instruct agents to run them in that order. `doctor` and `drive` SHALL refuse fewer than 5 distinct seeds and any seed listed more than once, and evidence validation SHALL refuse the same.

#### Scenario: Doctor names the fix
- **GIVEN** a working tree with uncommitted changes
- **WHEN** `doctor` runs
- **THEN** it exits non-zero and tells the user to commit or stash before verifying

#### Scenario: Drive needs at least five seeds
- **GIVEN** `verify.toml` lists four seeds
- **WHEN** `drive` runs
- **THEN** it exits non-zero and says at least 5 seeds are required

#### Scenario: A repeated seed is refused
- **GIVEN** `verify.toml` lists seeds 0, 1, 2, 3, 4 and 4
- **WHEN** `doctor` or `drive` runs
- **THEN** it exits non-zero and says seed 4 is listed more than once

### Requirement: Evidence record
`evidence` SHALL write `experiments/runs/<code_sha>/evidence.json` containing `schema_version`, `code_sha` (the commit the runs were made from), per-seed metrics with their mean and standard deviation, paired per-seed baseline metrics when a `baseline` command is configured, the resolved config, a data hash, the seeds, the exact commands and package versions. The data hash SHALL be taken by `drive`, before the runs. `evidence` SHALL refuse to write if any field is missing, if `data` lists nothing, if any metric is not a finite number, if an eval metric is identical across all seeds, or if the data's hash changed since `drive`. `drive` and `evidence` SHALL refuse to write when `experiments/runs` or a folder above it in the repository is a link.

#### Scenario: Complete evidence
- **GIVEN** a clean tree at commit `abc123` and a successful `drive` over 5 seeds
- **WHEN** `evidence` runs
- **THEN** `experiments/runs/abc123/evidence.json` exists, validates against the evidence schema and has `code_sha` equal to `abc123`

#### Scenario: Baseline recorded on the same seeds
- **GIVEN** `verify.toml` defines a `baseline` command and seeds 0 to 4
- **WHEN** `drive` and then `evidence` run
- **THEN** the evidence holds baseline metrics for seeds 0 to 4, paired with the candidate's

#### Scenario: The runs folder links outside the repository
- **GIVEN** a committed `experiments/runs` (or `experiments`) that is a link to a folder outside the repository
- **WHEN** `drive` or `evidence` runs
- **THEN** it refuses, naming the link, and writes nothing outside the repository

### Requirement: Evidence stays valid only while the code is unchanged
Evidence SHALL be accepted at a later `HEAD` only if `git diff --no-renames --name-only <code_sha>..HEAD` lists nothing except verify's own output files (`experiments/runs/<code_sha>/{drive,evidence,seed-N,baseline-seed-N}.json`) and the working tree has no other uncommitted changes. Any other file under `experiments/runs/` counts as code. `code_sha` SHALL be a full commit id, and the evidence file SHALL sit in `experiments/runs/<code_sha>/`. `verify check-evidence` SHALL apply these rules, and SHALL re-hash the data and refuse on a mismatch unless `--skip-data-hash` is passed (for CI without the dataset), in which case it says the hash was not checked. While the check runs from a tree the implementer can write, finding nothing wrong SHALL end with the verdict `inconclusive (gate not isolated)`, never a pass. It SHALL also refuse evidence whose per-seed metrics differ from the committed `seed-N.json` files, whose summary differs from the per-seed values, or whose run folder differs from the committed copy. Config values under keys that look secret (token, secret, password, api key, credential, private key) SHALL be written to evidence as `<redacted>`.

#### Scenario: Evidence committed on top of the code
- **GIVEN** runs made at `abc123` and a later commit that adds only `experiments/runs/abc123/evidence.json`
- **WHEN** `verify check-evidence` runs at the new `HEAD`
- **THEN** it accepts the evidence

#### Scenario: Checks that pass in a tree the implementer can write are inconclusive
- **GIVEN** committed evidence that every check accepts, checked from the tree the implementer wrote (nothing is isolated yet)
- **WHEN** `verify check-evidence` runs
- **THEN** it exits 0 and prints the verdict `inconclusive (gate not isolated)`, never a pass, and the verify-experiment skill reports the result the same way, for a human to decide

#### Scenario: Metrics edited by hand
- **GIVEN** committed evidence, and a later commit that raises one seed's metric in both `evidence.json` and `seed-0.json`
- **WHEN** `verify check-evidence` runs
- **THEN** it refuses, because the summary no longer matches the per-seed values

#### Scenario: Secret in the run config
- **GIVEN** a run config with `api_token = "sk-live-123"`
- **WHEN** `verify evidence` writes the evidence
- **THEN** the token's value is `<redacted>` and appears nowhere in `evidence.json`

#### Scenario: Code changed after the runs
- **GIVEN** runs made at `abc123` and a later commit that changes `src/train.py`
- **WHEN** `verify check-evidence` runs at the new `HEAD`
- **THEN** it refuses, lists `src/train.py`, and says the runs must be repeated

### Requirement: Smoke run is bounded
`launch` SHALL stop the smoke command after `launch_timeout` seconds from `verify.toml` (default 120) and report a timeout failure.

#### Scenario: Smoke run hangs
- **GIVEN** a smoke command that never exits and `launch_timeout = 2`
- **WHEN** `launch` runs
- **THEN** it exits non-zero within a few seconds of the timeout and says the smoke run timed out

### Requirement: Pre-registration before tasks
In a project using the `ml-experiment` schema, a change SHALL have an `experiment.md` stating hypothesis, primary metric, baseline, success threshold, seeds and compute budget before OpenSpec reports its tasks artifact as ready.

#### Scenario: Tasks blocked without pre-registration
- **GIVEN** a change with proposal, specs and design but no `experiment.md`
- **WHEN** `openspec status --change <id>` runs
- **THEN** the tasks artifact is shown as blocked by `preregistration`

### Requirement: Pre-registration committed before the runs
`verify.toml` SHALL name at least one pre-registration file in `preregistration`; an empty list SHALL be refused. `check-evidence` SHALL refuse evidence unless every listed file is in the `code_sha` commit, the last commit that changed them is a strict ancestor of `code_sha`, and they are unchanged since. At `code_sha` the files SHALL not be blank, and together SHALL name at least one metric the evidence reports. `doctor` SHALL report a listed file that isn't committed.

#### Scenario: Threshold committed with the results
- **GIVEN** a pre-registration committed in the same commit as the code that produced the results
- **WHEN** `check-evidence` runs on that evidence
- **THEN** it refuses, naming the pre-registration file and saying it came in the same commit

#### Scenario: A pre-registration that fixes nothing
- **GIVEN** a pre-registration committed before the code, but empty, blank, or naming none of the metrics the evidence reports
- **WHEN** `check-evidence` runs on that evidence
- **THEN** it refuses, saying the file is empty or names none of the metrics

#### Scenario: A pre-registration in UTF-8 is read the same in any locale
- **GIVEN** a pre-registration with a non-ASCII character, committed before the code
- **WHEN** `check-evidence` runs in a locale whose codepage is not UTF-8
- **THEN** it reads the file as UTF-8 and reaches its verdict, as it does in a UTF-8 locale

#### Scenario: A run folder swapped for a link during the runs
- **GIVEN** an eval command that replaces `experiments/runs/<sha>` with a link to a folder outside the repository while drive runs
- **WHEN** drive goes on to read that seed's metrics, run the next seed or write `drive.json`, or evidence reads the latest drive
- **THEN** it refuses, naming the link: verify reads and writes nothing through a link below the runs folder (what the eval itself writes is outside its control)

#### Scenario: A data folder with no files is refused
- **GIVEN** `data` naming a folder that holds no files
- **WHEN** `drive` or `evidence` hashes the data
- **THEN** it refuses, because the hash of no files proves nothing about the data the runs saw

#### Scenario: Code moved into the runs folder
- **GIVEN** runs made at `abc123` and a later commit that renames `src/train.py` into `experiments/runs/`
- **WHEN** `verify check-evidence` runs at the new `HEAD`
- **THEN** it refuses and lists `src/train.py`

#### Scenario: Uncommitted code change
- **GIVEN** committed evidence for `abc123` and an uncommitted edit to `src/train.py`
- **WHEN** `verify check-evidence` runs
- **THEN** it refuses and lists `src/train.py`

#### Scenario: Data changed after the runs
- **GIVEN** a gitignored dataset, runs and evidence recorded, and then an edit to the dataset
- **WHEN** `verify check-evidence` runs
- **THEN** it refuses and says the data changed since the evidence was recorded

### Requirement: The evidence statistics and the significance test are proved
Verifying an experiment SHALL include the proof check (`python scripts/check_proofs.py`, docs/proof-verification-spec.md), and only its verdict proved SHALL count as done. The evidence summary's mean and standard deviation over 5 or more distinct seeds SHALL be the defined sample mean and sample standard deviation (P-exp-1, proved in Lean), and the exact sign-flip test SHALL reject with probability at most alpha when every sign pattern of the differences is equally likely (P-exp-2, proved in Lean, the exact path only). Tests SHALL check that `verify._summary` and `stats.paired_permutation_test` compute what the proved models define.

#### Scenario: The evidence summary is the defined statistics
- **GIVEN** per-seed metrics over 5 to 20 distinct seeds, in any order
- **WHEN** `verify._summary` summarises them
- **THEN** its mean and std equal the defined sample mean and sample standard deviation (divisor n - 1) within 1e-9 relative

#### Scenario: The exact sign-flip p-value is the proved one
- **GIVEN** 2 to 12 paired differences, ties included
- **WHEN** `stats.paired_permutation_test` runs on its exact path
- **THEN** its p-value is the share of sign patterns whose sum is at least the observed one (less the tie tolerance), as `pval` in the Lean model defines it, and the verdict calls the result not significant exactly when p > alpha
