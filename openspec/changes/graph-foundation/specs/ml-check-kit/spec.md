# Spec Delta

## Purpose
Opt-in deterministic checks for ML projects that catch common experiment mistakes in code and CI before a human or model has to notice them.

## ADDED Requirements

### Requirement: Every check is proven against a seeded mistake
Each check in `ml_checks` SHALL have a self-test in the template that seeds the realistic mistake the check targets and asserts the check fails, plus a self-test asserting it passes on correct code.

#### Scenario: A check that cannot fail is rejected
- **GIVEN** a check in `ml_checks`
- **WHEN** the template test suite runs
- **THEN** it includes at least one test that expects that check to fail on a seeded mistake
- **AND** a meta-test fails if any public check has no such test

### Requirement: Leakage checks
The kit SHALL detect train/test leakage by row overlap (exact or by key columns), by group overlap for grouped splits, by time ordering for temporal splits, and by preprocessing fitted on data that includes the test split.

#### Scenario: Scaler fitted before the split
- **GIVEN** a pipeline that fits a scaler on the full dataset and then splits
- **WHEN** the preprocessing-leakage check runs
- **THEN** it fails and names the test rows the fitted statistics depended on

#### Scenario: Patient appears in train and test
- **GIVEN** a grouped split where one group id is in both train and test
- **WHEN** the group-overlap check runs
- **THEN** it fails and lists the overlapping group ids

### Requirement: Data, shape and config contracts
The kit SHALL provide helpers for pandera data schemas, jaxtyping+beartype tensor shape checking, and pydantic run configs that reject unknown keys.

#### Scenario: Wrong tensor shape
- **GIVEN** a function annotated to take `Float[ndarray, "batch features"]`
- **WHEN** it is called with a 1-D array under the kit's runtime checking
- **THEN** it raises a type-check error naming the parameter

#### Scenario: Typo in a config key
- **GIVEN** a run config with `learnig_rate` instead of `learning_rate`
- **WHEN** it is loaded through the kit's config base class
- **THEN** loading fails and names the unknown key

### Requirement: Regression, determinism and smoke checks
The kit SHALL provide a golden-metric test helper (fails when a metric drifts beyond a stated tolerance from a recorded value), a determinism helper (fails when two runs with the same seed give different outputs), and a smoke-run target that runs the project's training entry point on a tiny budget.

#### Scenario: Unseeded randomness
- **GIVEN** a training step that draws from an unseeded random generator
- **WHEN** the determinism helper runs it twice with the same seed
- **THEN** it fails and reports the first differing output

#### Scenario: Metric regression
- **GIVEN** a golden value of 0.910 with tolerance 0.005
- **WHEN** the measured metric is 0.880
- **THEN** the golden-metric helper fails and prints both values and the tolerance
