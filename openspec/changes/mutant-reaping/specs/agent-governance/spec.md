## ADDED Requirements

### Requirement: The mutant harness leaves no process running
Each pytest run the mutant harness starts SHALL be an owned process tree (a new process group on POSIX, a job object with kill-on-close on Windows), and when the run ends the harness SHALL end everything left of it: the group or the job, and on Linux every process whose environment holds the run's own marker (`MUTANT_RUN=<token>`), which finds one that started a session of its own; it SHALL wait until each is gone. Stated limits: on POSIX a process that starts its own session and drops the marker from its environment, on macOS any process that starts its own session, and on Windows a process that breaks away from the job are not ended.

#### Scenario: A test's children don't outlive the harness's run
- **GIVEN** a target test that starts two children that outlive it, one in its process group and one in a session of its own, with their output sent elsewhere
- **WHEN** the harness runs that test and its run ends
- **THEN** neither child is running
