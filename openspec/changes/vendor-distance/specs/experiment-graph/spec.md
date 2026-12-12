## ADDED Requirements

### Requirement: The staleness check measures the pin against the branch it was vendored from
Without `--ref`, `scripts/vendor_graph.py check` SHALL count how far behind the pin is against the branch `vendor/graph.json` names (`origin/<branch>`, else `<branch>`, in the upstream checkout), never the checkout's default branch, and SHALL print that count; a record that names no branch, or a branch the checkout lacks, SHALL be a problem that fails the check.

#### Scenario: A pin behind its own branch is reported with the real distance
- **GIVEN** an upstream clone whose default branch is `main`, and a record pinned on another branch that has 50 commits after the pin
- **WHEN** the check runs without `--ref`
- **THEN** it reports the pin 50 commits behind that branch

#### Scenario: A recorded branch the checkout lacks fails the check
- **GIVEN** a record whose branch is not in the upstream checkout
- **WHEN** the check runs without `--ref`
- **THEN** it fails, saying it can't tell how far behind the pin is
