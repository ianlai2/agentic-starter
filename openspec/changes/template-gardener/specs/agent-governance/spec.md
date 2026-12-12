## ADDED Requirements

### Requirement: The template keeps a log of the code patterns it bans
The template SHALL keep `banned-patterns.toml`, whose entries each name a banned code pattern, the test that enforces it, and where it was first seen, and governance SHALL fail when the file is missing, has no entry, or an entry names a test that doesn't exist. AGENTS.md SHALL say what a gardening pass checks and that it only proposes.

#### Scenario: The template's banned-pattern log names only tests that exist
- **GIVEN** the template's `banned-patterns.toml`, missing, empty, or with an entry naming a test that is gone
- **WHEN** governance runs
- **THEN** it fails naming the file or the entry, and passes on the template as committed
