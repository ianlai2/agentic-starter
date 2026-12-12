## ADDED Requirements

### Requirement: The mutant harness leaves no process running
Each pytest run the mutant harness starts SHALL be an owned process tree (a new process group on POSIX, a job object with kill-on-close on Windows), and when the run ends the harness SHALL end everything left of it: the group or the job, and on Linux every process whose environment holds the run's own marker (`MUTANT_RUN=<token>`), which finds one that started a session of its own; it SHALL wait until each is gone. It SHALL signal no process by its number alone: it takes a handle that names the process for as long as it lives (a pidfd on Linux, a process handle on Windows), checks the marker again once it holds it, and signals only through the handle, so a pid reused after the scan is never signalled. It SHALL record what it found alive once the run ended (by the marker on Linux, in the job on Windows), and its test asserts that record, never only a wait that runs out. Stated limits: on POSIX a process that starts its own session and drops the marker from its environment, on macOS any process that starts its own session, and on Windows a process that breaks away from the job are not ended.

#### Scenario: A test's children don't outlive the harness's run
- **GIVEN** a target test that starts two children that outlive it, one in its process group and one in a session of its own, with their output sent elsewhere
- **WHEN** the harness runs that test and its run ends
- **THEN** the harness's record names both children, and neither is running

#### Scenario: The reaper never signals a pid that no longer carries the run's marker
- **GIVEN** a pid the scan found that now names a process without the run's marker
- **WHEN** the harness ends what the run left
- **THEN** that process is not signalled and keeps running
