## ADDED Requirements

### Requirement: A run's used seeds are recorded beside its evidence and committed with it
The bounded live run's driver SHALL write `seeds-used.json` into its evidence folder at the end of every run: the run id, the approved base, the seeds the registry recorded for the run, the verifier's gate label (missing: exploratory), the settings file whose `used_seeds` must name them, and the `used_seeds` line that adds them. Its report and end text SHALL say in one line that the seeds count as used elsewhere only once that line is committed. A CI check SHALL fail a commit that adds a `seeds-used.json` while the settings file it names, at that commit, leaves any of its seeds out of `used_seeds`, and SHALL fail closed on a file, settings or list it can't read. The gate SHALL read `used_seeds` only at the approved base, never from an evidence folder.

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
