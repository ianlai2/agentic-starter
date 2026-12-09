# Spec Delta

## Purpose
A repeatable way for any agent to launch, check and record an ML experiment run so that its result can be verified independently at a specific git SHA.

## ADDED Requirements

### Requirement: Verify-experiment steps
`python -m ml_checks.verify` SHALL provide the steps `doctor`, `launch`, `drive`, `evidence` and `cleanup`, configured by `experiments/verify.toml`, and the `verify-experiment` skill SHALL instruct agents to run them in that order.

#### Scenario: Doctor names the fix
- **GIVEN** a working tree with uncommitted changes
- **WHEN** `doctor` runs
- **THEN** it exits non-zero and tells the user to commit or stash before verifying

#### Scenario: Drive needs at least three seeds
- **GIVEN** `verify.toml` lists two seeds
- **WHEN** `drive` runs
- **THEN** it exits non-zero and says at least 3 seeds are required

### Requirement: Evidence record
`evidence` SHALL write `experiments/runs/<git-sha>/evidence.json` containing per-seed metrics, their mean and standard deviation, the resolved config, a data hash, the seeds, the git SHA, the exact commands and package versions, and SHALL refuse to write if the SHA is not the current `HEAD` or any field is missing.

#### Scenario: Complete evidence
- **GIVEN** a clean tree at commit `abc123` and a successful `drive` over 3 seeds
- **WHEN** `evidence` runs
- **THEN** `experiments/runs/abc123/evidence.json` exists, validates against the evidence schema and has `git_sha` equal to `abc123`

#### Scenario: Stale evidence
- **GIVEN** `drive` results recorded at an older commit
- **WHEN** `evidence` runs at a newer `HEAD`
- **THEN** it refuses and says the runs must be repeated at the current SHA

### Requirement: Pre-registration before tasks
In a project using the `ml-experiment` schema, a change SHALL have an `experiment.md` stating hypothesis, primary metric, baseline, success threshold, seeds and compute budget before OpenSpec reports its tasks artifact as ready.

#### Scenario: Tasks blocked without pre-registration
- **GIVEN** a change with proposal, specs and design but no `experiment.md`
- **WHEN** `openspec status --change <id>` runs
- **THEN** the tasks artifact is shown as blocked by `preregistration`
