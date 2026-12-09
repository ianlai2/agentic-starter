# experiment-graph

## ADDED Requirements

### Requirement: graph/ is vendored verbatim
The template SHALL contain `graph/` exactly as the upstream tree at the commit recorded in `vendor/graph.json`, and a test SHALL fail if the committed tree differs or `graph/` has uncommitted changes.

#### Scenario: Edited vendored file
- **GIVEN** a committed edit to a file under `graph/`
- **WHEN** the vendoring test runs
- **THEN** it fails and names the recorded upstream commit to re-vendor from

### Requirement: The lifecycle is a strict pipeline
The experiment graph SHALL connect coordinator → proposer → (human, implementer) → job → verifier → (finisher, implementer), and only the finisher can finish. The coordinator SHALL have no edge to the verifier.

#### Scenario: Coordinator messages the verifier
- **GIVEN** a coordinator that sends the verifier a message
- **WHEN** the run proceeds
- **THEN** the action is refused as an edge violation and nothing reaches the verifier

### Requirement: No implementation before an approved pre-registration
The proposer SHALL publish a `preregistration` that parses and names the metric, `min_improvement`, seeds and compute budget. The implementer SHALL run only when an `approval` written by code holds the hash of that exact pre-registration, and it SHALL NOT change the threshold.

#### Scenario: Implementer before approval
- **GIVEN** a pre-registration that no human has approved
- **WHEN** the implementer is messaged
- **THEN** the implementer's agent is not invoked and the message is refused

#### Scenario: Pre-registration changed after approval
- **GIVEN** an approval, then a new pre-registration with a lower `min_improvement`
- **WHEN** the implementer is messaged
- **THEN** it is refused, because the approval names a different pre-registration

### Requirement: The gate decides the verdict
The job node SHALL run `verify` doctor, launch, drive and evidence at the handoff SHA and commit the evidence. The verifier's gate SHALL run `check-evidence` and the judge at that commit. A failing gate SHALL record `fail` whatever the agent says, and the finisher SHALL NOT finish with success unless the gate passed.

#### Scenario: Clean experiment end to end
- **GIVEN** the toy experiment and scripted agents that follow their instructions
- **WHEN** a run starts at the coordinator and a human approves the pre-registration
- **THEN** the run is done, the gate passed, and the registry has one row with the mean improvement and threshold

#### Scenario: Agent claims pass on a failing gate
- **GIVEN** the toy experiment with the weak model, and a verifier agent that reports "pass"
- **WHEN** the verifier's gate runs
- **THEN** the recorded verdict is `fail`, and the finisher can't finish with success

### Requirement: reflect only proposes
`reflect` SHALL write a proposed OpenSpec change summarising failures and corrections from the run records and registry, and SHALL NOT edit any other file.

#### Scenario: Reflect after failed runs
- **GIVEN** run records with a refused verifier message and a failing gate
- **WHEN** `reflect` runs
- **THEN** it writes `openspec/changes/reflect-<date>/proposal.md` naming both, and no other file changes
