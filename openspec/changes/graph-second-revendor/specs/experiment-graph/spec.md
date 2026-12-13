# experiment-graph

## ADDED Requirements

### Requirement: The vendored graph is agentgraph's head named at the owner's word
`graph/` SHALL be vendored by `scripts/vendor_graph.py` at agentgraph's `runner-hardening` head named by steering at the time of the owner's word, with its different-vendor verdict and the owner's decision recorded in `vendor/graph.json`. Before any template change, the whole suite SHALL be run with `graph/` at that head, and every failure SHALL be matched to a change in this proposal.

#### Scenario: The rehearsal passes at the new pin
- **GIVEN** `graph/` at the named head and the template changes of this proposal
- **WHEN** the rehearsal runs the control, leaky, below-threshold, lowered-threshold, verifier-fails-on-isolation, refused-once and reworked cases with only the model stood in
- **THEN** each ends as expected within its calls: the control `inconclusive` at the human gate, leaky and below-threshold `goal_failed` with the FAIL's text

### Requirement: The verifier's verdict is for the handoff
The verifier's gate SHALL declare `handoff`, SHALL refuse evidence whose `code_sha` is not the handoff's `sha` (compared as full commit ids), naming both ids, SHALL refuse a handoff whose `sha` is not a full 40-character lowercase commit id, and SHALL record the handoff's full id as the verdict's `sha`.

#### Scenario: Evidence for another commit than the handoff
- **GIVEN** a handoff and evidence whose `code_sha` is another commit
- **WHEN** the verifier's gate runs
- **THEN** it refuses before any check, and the message names both ids

#### Scenario: A handoff named by a 12-character prefix
- **GIVEN** a handoff whose `sha` is the first 12 characters of a commit id
- **WHEN** the verifier's gate runs
- **THEN** it refuses, as `parse_commit` reads no commit id in it

### Requirement: A failed run ends failed, with the FAIL's text
On a FAIL, the finisher's gate SHALL end the run with agentgraph's `fail`, whose text is the `outcome` artifact's, so the run ends `goal_failed`; no agent's own `fail` SHALL reach agentgraph. The live-run driver SHALL read `goal_failed` as the gate's block, and `dead_lettered` and `timed_out` as ends; a run the proposer gate refused SHALL end REFUSED with the whole refusal, however agentgraph ends it.

#### Scenario: A FAIL run is closed with its text
- **GIVEN** a run whose verifier's gate fails
- **WHEN** the finisher's gate acts
- **THEN** the run's status is `goal_failed` and its result is the FAIL's text, and the driver reports the gate's block, never DEAD

#### Scenario: An agent writes its own fail
- **GIVEN** an agent whose reply sets `fail`
- **WHEN** its gate cleans the action
- **THEN** the action reaching agentgraph has no `fail`

#### Scenario: A refused run that ends dead-lettered
- **GIVEN** a proposer whose pre-registration the gate refuses until the run's calls are spent, and agentgraph ending the run `dead_lettered`
- **WHEN** the driver reads the end
- **THEN** it reports REFUSED with the whole refusal, never NOT APPROVED
