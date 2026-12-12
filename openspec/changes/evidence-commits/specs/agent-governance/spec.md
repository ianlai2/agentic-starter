## ADDED Requirements

### Requirement: A commit cited as evidence is one the head holds, or says it is not
The PR body check SHALL fail on any commit id the body names (a full id anywhere, a short id in backticks) that is neither a commit reachable from the PR's head nor another object of the repository, unless its line says "not reachable from the head" or "not a commit of this repository", and SHALL fail when the head it is given names no commit of the checkout, whatever the body cites. The live-run evidence index SHALL list every commit the evidence's reports name, with its tree, and a test SHALL fail when one is missing.

#### Scenario: A cited commit the head can't reach fails the body check unless the body says so
- **GIVEN** a PR body that names a commit on no branch, a commit the checkout lacks, and a commit the head holds
- **WHEN** the body check runs with the head
- **THEN** it names the first two, and passes them once their lines say they are not reachable from the head

#### Scenario: A commit the live-run evidence names is in the evidence index
- **GIVEN** a live-run report naming a template or clone commit
- **WHEN** the index's table doesn't list it
- **THEN** the test names the report and the commit
