## ADDED Requirements

### Requirement: The template keeps a log of the code patterns it bans
The template SHALL keep `banned-patterns.toml`, whose entries each name a banned code pattern, the test that enforces it, and where it was first seen, governance SHALL fail when the file has no entry or an entry names a test that doesn't exist, and the template's tests SHALL fail when the file is missing. AGENTS.md SHALL say what a gardening pass checks and that it only proposes.

#### Scenario: The template's banned-pattern log names only tests that exist
- **GIVEN** the template's `banned-patterns.toml`, missing, empty, or with an entry naming a test that is gone
- **WHEN** governance and the template's tests run
- **THEN** a missing file fails the template's test, an empty one or a gone test fails governance naming the file or the entry, and both pass on the template as committed
