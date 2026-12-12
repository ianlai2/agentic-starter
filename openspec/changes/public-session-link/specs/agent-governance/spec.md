## ADDED Requirements

### Requirement: Public text names no session page and no machine's system version
The public-text check (`scripts/public_text.py`), run on every PR body and on a PR's added lines, SHALL fail on a coding agent's session-page address or session id, and on a line that names an operating system with a version beside the word "machine", naming the line and what it found.

#### Scenario: Public text with a session page or a machine's system version
- **GIVEN** a body or added lines with a session-page address, a bare session id, or a line that names a machine and its operating system's version number
- **WHEN** the public-text check runs
- **THEN** it fails naming the line and what it found; "Linux and Windows in CI", a "state machine", and a system version with no "machine" on its line pass
