# agent-governance Specification

## Purpose

How agent mistakes are recorded and turned into durable deterministic checks, and how reviews stay independent of the model that wrote the code.

## Requirements

### Requirement: Rule to enforcement table is accurate
AGENTS.md SHALL contain a rule → enforcement table with the columns Rule, Class, Layer, Enforced by and Proven by, and CI SHALL fail if any `Enforced by` path does not exist or any `Proven by` test cannot be found.

#### Scenario: Dangling enforcement reference
- **GIVEN** a table row whose `Enforced by` path was deleted
- **WHEN** CI runs
- **THEN** the governance test fails and names the row and the missing path

### Requirement: Repeated corrections become checks
Corrections SHALL be logged in each change's `notes.md` under `## Corrections` as `- [class] what happened → fix`, and CI SHALL fail when any class appears two or more times across active and archived changes without a row for that class in the enforcement table.

#### Scenario: Second occurrence without a check
- **GIVEN** two corrections tagged `[leakage]` in different changes and no `leakage` row in the table
- **WHEN** CI runs
- **THEN** the governance test fails with a message telling the agent to add a check for `leakage` and a table row

#### Scenario: First occurrence is allowed
- **GIVEN** one correction tagged `[shape]` and no `shape` row
- **WHEN** CI runs
- **THEN** the governance test passes

### Requirement: Every spec scenario names its test
Each scenario in `openspec/specs/` and in the spec deltas of a change whose tasks are all ticked SHALL be named by at least one test marker (`@pytest.mark.scenario("<name>")` under `tests/`, or `# scenario: <name>` in a CI workflow), and CI SHALL fail on a scenario with no marker or a marker that names no scenario.

#### Scenario: Scenario with no test
- **GIVEN** a finished change whose spec has the scenario "Evidence at a later commit" and no test marked with it
- **WHEN** CI runs
- **THEN** governance fails, names the scenario and shows the marker to add

### Requirement: Correction classes come from a fixed list
Every correction class SHALL appear in `scripts/correction-classes.txt`, and CI SHALL fail on an unknown class with a message telling the agent to reuse an existing class or add the new one to that file.

#### Scenario: Unknown class
- **GIVEN** a correction tagged `[leak]` when the list has `leakage` but not `leak`
- **WHEN** CI runs
- **THEN** the governance test fails and says to reuse an existing class or add `leak` to `scripts/correction-classes.txt`

### Requirement: Different-vendor review
AGENTS.md SHALL require that the final review of a change is done by a model from a different vendor than the one that implemented it, recorded in the PR as vendor, verdict (PASS or FAIL) and head SHA.

#### Scenario: PR template asks for the verdict
- **WHEN** a pull request is opened
- **THEN** the PR template contains a field for the reviewing vendor, the PASS/FAIL verdict and the head SHA
