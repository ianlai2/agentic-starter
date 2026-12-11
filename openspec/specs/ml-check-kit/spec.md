# ml-check-kit Specification

## Purpose

Opt-in deterministic checks for ML projects that catch common experiment mistakes in code and CI before a human or model has to notice them.

## Requirements

### Requirement: Every check is proven against a seeded mistake
Each check in `ml_checks` SHALL have a self-test in the template that seeds the realistic mistake the check targets and asserts the check fails, plus a self-test asserting it passes on correct code.

#### Scenario: A check that cannot fail is rejected
- **GIVEN** a check in `ml_checks`
- **WHEN** the template test suite runs
- **THEN** it includes at least one test that expects that check to fail on a seeded mistake
- **AND** a meta-test fails if any public check has no such test

#### Scenario: A check named but not called where it should fail
- **GIVEN** a test marked as proving a check, which inside `pytest.raises` only assigns, passes or reads the check instead of calling it
- **WHEN** the meta-test scans it
- **THEN** it reports the marker as hollow, and the check doesn't count as proven

### Requirement: Checks fail closed
A check SHALL raise `CheckFailed` on input it cannot judge: a NaN or infinite metric, an empty train or test set, a missing group id or time, a guard that was never fitted, or a determinism check with fewer than two runs. A meta-test SHALL fail if a public check has neither a fail-closed case nor a stated reason why it has none. Every public check, and every parser or validator in `verify`, `governance` and `corrections`, SHALL fail on empty input and on unparseable input, and a meta-test SHALL require a case of each kind (or a stated reason) for each of them.

#### Scenario: Diverged run
- **GIVEN** a run whose accuracy is NaN
- **WHEN** `assert_golden_metric` compares it with the golden value
- **THEN** it fails and says the metric can't be compared

#### Scenario: Empty or unparseable input
- **GIVEN** any public check, or the evidence, settings, enforcement-table or corrections parser
- **WHEN** it is given empty input, or input it can't parse
- **THEN** it raises or reports a problem; it never passes silently

#### Scenario: Empty train set
- **GIVEN** a train split that a filter emptied
- **WHEN** `assert_no_group_overlap`, `assert_temporal_order` or `assert_no_row_overlap` runs
- **THEN** it fails and says the train set is empty

#### Scenario: Guard never used
- **GIVEN** a `fit_guard` wrapper whose estimator was fitted directly, bypassing the wrapper
- **WHEN** `assert_fit_excludes` runs
- **THEN** it fails and says nothing was checked

### Requirement: Leakage checks
The kit SHALL detect train/test leakage by row overlap (exact or by key columns), by group overlap for grouped splits, by time ordering for temporal splits, and by preprocessing fitted on data that includes the test split. Preprocessing leakage SHALL be detected with a fit guard that records the row ids passed to `.fit`/`.fit_transform`, and the kit SHALL document what the guard cannot detect.

#### Scenario: Scaler fitted before the split
- **GIVEN** a scaler wrapped in the fit guard with the declared test ids, fitted on the full dataset before the split
- **WHEN** the fit guard checks the fit
- **THEN** it fails and lists the test row ids that were passed to `.fit`

#### Scenario: Ids that do not cover the rows fitted
- **GIVEN** a fit guard, and a `fit` on the full dataset with `ids=` empty or shorter than the data
- **WHEN** the guard records the fit
- **THEN** it refuses, asking for one id per row, and the guard still counts as never fitted

#### Scenario: A fit that raises keeps what the estimator may have learned
- **GIVEN** a guarded estimator fitted once, then refitted with a fit that raises partway
- **WHEN** `assert_fit_excludes` runs, whichever of the two fits saw test rows
- **THEN** it fails, because after a failed fit the estimator may hold either fit's rows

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

#### Scenario: An empty config for a class with every field defaulted
- **GIVEN** a config class whose fields all have defaults, and an empty TOML or JSON file (or an empty dict)
- **WHEN** it is loaded through the kit's config base class
- **THEN** loading fails and says the config is empty

### Requirement: Regression, determinism and smoke checks
The kit SHALL provide a golden-metric test helper (fails when a metric drifts beyond a stated tolerance from a recorded value), a determinism helper (fails when two runs with the same seed give different outputs), and a smoke-run target that runs the project's training entry point on a tiny budget.

#### Scenario: Unseeded randomness
- **GIVEN** a training step that draws from an unseeded random generator
- **WHEN** the determinism helper runs it twice with the same seed
- **THEN** it fails and reports the first differing output

#### Scenario: Non-bit-exact but within tolerance
- **GIVEN** two runs whose outputs differ by 1e-7 and `atol=1e-6`
- **WHEN** the determinism helper compares them
- **THEN** it passes, and with the default exact comparison it fails

#### Scenario: Metric regression
- **GIVEN** a golden value of 0.910 with tolerance 0.005
- **WHEN** the measured metric is 0.880
- **THEN** the golden-metric helper fails and prints both values and the tolerance

### Requirement: Checks load only what they need
Each `ml_checks` module SHALL import only its own heavy dependency, so the leakage checks work with numpy and pandas alone.

#### Scenario: Leakage checks without the optional libraries
- **GIVEN** an environment where pandera, jaxtyping, beartype and pydantic cannot be imported
- **WHEN** `ml_checks.leakage` is imported and its checks run
- **THEN** they work without error
