## ADDED Requirements

### Requirement: A run's used seeds are recorded beside its evidence and committed with it
The bounded live run's driver SHALL write `seeds-used.json` into its evidence folder at the end of every run: the run id, the approved base, the seeds the registry recorded for the run, the verifier's gate label (missing: exploratory), the settings file whose `used_seeds` must name them (the settings of the project the driver builds the run from), and the `used_seeds` line that adds them; what it can't read, whatever the settings' shape, is its `problem`, never an exception. Its report and end text SHALL say in one line that the seeds count as used elsewhere only once that line is committed. A CI check SHALL fail a commit that adds a `seeds-used.json` while the settings file it names, at that commit, leaves any of its seeds out of `used_seeds`, SHALL fail a record that names any other settings file, SHALL fail a commit (a merge against each parent) that adds or changes a driver's report with no record beside it, and such a report in the head's tree, unless the commit that last brought the report's present content onto the first-parent line came before the earliest commit that added the check (never the earliest commit that added the path, so a report deleted and added again, or written over, after the check is held to it), a merge leaving a report it brought, unchanged, from a parent that already held the check to that parent's history (CI checks a pull request out as its head merged into its base), and SHALL fail closed on a file, settings or list it can't read. The gate SHALL read `used_seeds` only at the approved base, never from an evidence folder.

#### Scenario: The end of a run records its seeds
- **GIVEN** a rehearsed run whose job recorded seeds 8 to 12
- **WHEN** the driver ends the run
- **THEN** `seeds-used.json` names the run, the base, seeds 8 to 12, the label and the line to commit, and the report says the seeds count as used elsewhere only once that line is committed

#### Scenario: A commit adding a run's evidence without its seeds in used_seeds fails
- **GIVEN** a commit that adds an evidence folder whose `seeds-used.json` names seed 8, and a settings file whose `used_seeds` leaves 8 out
- **WHEN** the CI check reads the commits of the pull request
- **THEN** it fails, naming the file, the commit, seed 8 and the line to commit; with seed 8 in `used_seeds` at that commit it passes

#### Scenario: The gate ignores an evidence folder's seeds
- **GIVEN** a base whose tree holds a `seeds-used.json` naming seed 8, and a `used_seeds` that leaves 8 out
- **WHEN** the gate reads the used and fresh seeds
- **THEN** seed 8 is fresh

#### Scenario: A record naming another project's settings fails
- **GIVEN** a record naming `decoy/experiments/verify.toml`, a file whose `used_seeds` names the run's seeds
- **WHEN** the CI check reads it
- **THEN** it fails, naming the decoy and the settings file the record must name

#### Scenario: A run's report added by a merge is inspected
- **GIVEN** a branch forked before the check that adds a driver's report with no record, merged after the check
- **WHEN** the CI check reads the commits of the pull request
- **THEN** it fails, naming the report and the merge

#### Scenario: A pull request's merge checkout holds no report the check exempts
- **GIVEN** a base with neither the check nor the reports, and a head that adds an old report and then the check, merged into the base as CI checks a pull request out
- **WHEN** the CI check reads the merge's range and its tree
- **THEN** it passes; a report the head adds after the check, merged the same way, fails in the range and at the head

#### Scenario: A report deleted and added again, or rewritten, after the check is held to it
- **GIVEN** a driver's report committed before the check, then the check, then the report deleted and committed again, or written over with another run's report, with no record beside it
- **WHEN** the CI check reads the range and the head's tree
- **THEN** it fails at the commit that brought the report back or rewrote it, and at the head

#### Scenario: The record never raises on settings of any shape
- **GIVEN** settings at the base whose `verify` is `1`
- **WHEN** the driver writes the record
- **THEN** the record's `problem` says `verify` is not a table, and the report is written
