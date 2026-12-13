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

### Requirement: Each CI shard runs its share and nothing narrows it
The test job SHALL choose each shard by `TEST_SHARD` alone; the CI check SHALL refuse a pytest step any of whose arguments is not one the allow-list (`PYTEST_ALLOWED`) names, in its allowed form: a path, a node id, a filter in any spelling (`-kgraph`, `-qx`, `--last-failed`), `-o` or `--override-ini`, `-p` and an option the list doesn't know are all refused, and the message names the allowed forms; a step or job that sets `PYTEST_ADDOPTS` or `PYTEST_PLUGINS` is refused too, since pytest reads arguments from them. A run of the mutant shards SHALL report each mutant's time and name the slowest in its output, so the time the longest jobs spend is seen where CI keeps it.

#### Scenario: A pytest step passes only the arguments the allow-list names
- **GIVEN** a pytest step that adds `-o addopts=--collect-only`, `--override-ini=addopts=-x`, `-kgraph`, an unknown long option or `-p myplugin`, and the workflow's own pytest steps (`-rs --durations=30`)
- **WHEN** the CI check reads the workflow
- **THEN** each of the first is refused, naming the argument and the allowed forms, and the workflow's own steps pass

#### Scenario: The mutant run reports each mutant's time and names the slowest
- **GIVEN** a test run that ran mutants (`tests/test_mutants.py::test_mutant_is_caught`) and other tests
- **WHEN** the run ends
- **THEN** its output names the slowest mutant first, with the number of mutants and their total time, then each mutant's time, slowest first, from pytest's own durations, set-up, call and tear-down together, with its call alone beside it; a run with no mutant prints none of it

### Requirement: A mutant counts as caught only when it proves something
A mutant in `tests/mutants.toml` SHALL count as caught only when its target test passes unchanged in the harness's copy, the mutated file still loads, and the target then fails by an assertion (or `pytest.fail`, or an exception its `expect` names), in a pytest session that ended normally (exit status 0 or 1, with the session-end status the probe recorded equal to the process's): a crash, a kill or a session that never finished counts for nothing, the unchanged run's included. Stated limit, by the owner's decision: the probe sees how the parent test failed, not why a child process it started exited, so a target that asserts on a child's exit code counts the child's failure whatever its cause.

#### Scenario: A session that did not end normally counts for nothing
- **GIVEN** a mutant whose target's run ends by the process exiting before pytest's session ends, with exit status 0 or 1
- **WHEN** the harness judges it
- **THEN** it is not counted as caught, and the reason says the run didn't end normally

### Requirement: A push is of a commit whose whole shards passed
The run before a push SHALL be `scripts/prepush.py run`, which runs every shard (`tests/shards.py`) from a depth-1 clone of the commit to be pushed (as CI checks out) and records the result against that commit id; it is green only when every shard exits 0 and their passed counts add up to the suite collected in that clone. The pre-push hook that `scripts/prepush.py install` writes, opt-in and installed by nothing else, SHALL refuse a push of a commit with no green record, naming the command that makes one. A hook can be skipped (`--no-verify`, a clone without it) and its record is a local file: CI on both systems remains the check that counts.

#### Scenario: A commit that fails only in its whole shard is refused at push
- **GIVEN** a commit with a test that passes alone and fails in its whole shard, and the hook installed
- **WHEN** the run before a push records it and the commit is pushed
- **THEN** the record is not green and names the shard, and the push is refused with the command that makes a record; once a fixed commit's record is green, its push goes through

### Requirement: The PR body check holds the merge line
The PR-body workflow SHALL fail a body whose `## Review` section lacks the reviewing vendor, the verdict or the head SHA, and SHALL read each whole, never by a prefix or a substring: a verdict SHALL be PASS, FAIL or none alone, a vendor line SHALL name exactly one known vendor, the head SHALL be the full SHA alone, the status line SHALL be the not-isolated one whole, a run SHALL count as CI's only at the workflow's own path, and a test job only by its whole name. While the test gate is not isolated (checklist item 34) the only allowed status SHALL be "Ready to merge: no (test gate not isolated)", and "Ready to merge: yes" SHALL be refused whatever CI says. Once it is isolated, "yes" SHALL need a PASS from a different vendor at the head and a run of the CI workflow at the head, on attempt 1, in which every job ran and succeeded; a skipped job SHALL count as not run, and a run green only on a re-run SHALL never count. The workflow SHALL also fail when the PR's added lines (vendored code aside) or its body carry a local home-directory path, an email address outside the reserved example and no-reply domains, or a phrase saying whose machine something ran on (the list is in `scripts/public_text.py`).

#### Scenario: A verdict, vendor, head or status counts only when exact
- **GIVEN** a Review section whose verdict reads "PASSING REVIEW, NOT APPROVED" or "PASS?", a vendor line naming no known vendor or two, a head SHA inside a sentence, or a status line with words after it
- **WHEN** the PR-body check reads it
- **THEN** each is refused with the form it must take, and the same section written exactly passes

#### Scenario: Ready to merge while the test gate is not isolated
- **GIVEN** a body saying "Ready to merge: yes" beside a green run and a PASS, or "Ready to merge: no" without the reason, or no status line
- **WHEN** the PR-body check runs while the test gate is not isolated
- **THEN** it fails, naming the one allowed line

#### Scenario: A PR body without a review record
- **GIVEN** a body with no `## Review` section, or one missing the vendor, the verdict or the head SHA
- **WHEN** the PR-body check runs
- **THEN** it fails naming the missing field; and a "yes" fails on a FAIL verdict, a same-vendor review or a review of another head

#### Scenario: A skipped or missing CI job is not run
- **GIVEN** a "yes" whose linked run skipped `lint`, or lacks the `openspec` job
- **WHEN** the PR-body check runs with the test gate isolated
- **THEN** it fails, saying the job was not run

#### Scenario: A green that needed a re-run never supports Ready to merge
- **GIVEN** a "yes" whose linked run at the head is green on attempt 2, or whose attempt is unknown
- **WHEN** the PR-body check runs with the test gate isolated
- **THEN** it fails, saying the run is not attempt 1 and that a red turned green on a re-run is a flake to record and fix

#### Scenario: Public text with a local path, an email or a whose-machine phrase
- **GIVEN** added lines or a body with a user's home directory (under home, Users or root's home), an email address, or a phrase saying whose machine something ran on
- **WHEN** the public-text check runs
- **THEN** it fails naming the line and what it found; reserved example addresses, decorators and vendored code pass

#### Scenario: A review by the implementer's own vendor is not cross-vendor
- **GIVEN** a "Ready to merge: yes" whose Review section names the same vendor as implementing and reviewing, under any of its names (Anthropic or Claude, OpenAI or codex)
- **WHEN** the PR body check runs with the gate isolated
- **THEN** it fails, naming both vendors; a Review section with no implementing vendor fails too

#### Scenario: A job is green only when every step ran green
- **GIVEN** a "Ready to merge: yes" whose run lists every CI job as a success, but one job's test step was skipped or the job lists no steps
- **WHEN** the PR body check runs with the gate isolated
- **THEN** it fails, naming the skipped step or the job with no steps: a job's success doesn't stand in for its steps

#### Scenario: A change to what judges the PR is named in its body
- **GIVEN** a PR whose diff changes a script or workflow that judges it (the PR-body check runs the PR's own copy)
- **WHEN** the PR body check runs with the PR's changed files
- **THEN** it fails unless the body names each such path under `## Changes to what judges this PR`; a mention elsewhere doesn't count, and other changed files need nothing

#### Scenario: Text that is not a diff is refused
- **GIVEN** input to the diff check that has no `diff --git` header, or a git diff that only deletes a file or changes a binary one
- **WHEN** the check runs
- **THEN** the input with no header is refused as not a diff, since nothing in it was checked, and the deletion-only and binary diffs pass
