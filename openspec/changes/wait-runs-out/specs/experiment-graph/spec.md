## ADDED Requirements

### Requirement: The live-run driver decides from one snapshot of the run
The bounded live run's driver SHALL decide whether the run is dead, stalled or waiting on the human from one snapshot of the run (`live_run.read_run`), and SHALL read the question to the human from that same snapshot (`live_run.ask_of`), never from a second read. A snapshot SHALL read the mailbox in one transaction, so a commit agentgraph makes (a stall, its dead letter and an open question together) is in all of it or none of it.

#### Scenario: The driver never asks the human about a run dead in its snapshot
- **GIVEN** a run that is running in the driver's snapshot, and that stalls with a dead letter and an open question in one commit just after it
- **WHEN** the driver reads the question to the human
- **THEN** it reads it from the snapshot that saw the run running, puts no question to the human, and the case ends as a stall at its next snapshot, never NOT APPROVED

#### Scenario: A snapshot of the run is the run as of one commit
- **GIVEN** a mailbox in WAL mode, as agentgraph's store opens it, and a commit of a stall and a question that lands between the queries of one snapshot
- **WHEN** the snapshot is read
- **THEN** it holds the run as it was before that commit or after it, never the status of one and the question of the other
