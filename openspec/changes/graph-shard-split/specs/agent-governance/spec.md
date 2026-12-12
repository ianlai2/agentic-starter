## ADDED Requirements

### Requirement: The graph tests are split between two shards by measured time
The tests of `tests/graph/test_experiment_graph.py` SHALL be dealt between the shards `graph-1` and `graph-2` by the Windows seconds a CI run measured (`tests/graph_seconds.json`), longest first, to the shard with the least so far; a test the measurement doesn't time SHALL count at the shortest time it gives. Every test SHALL stay in exactly one shard, and the union of what the shards run SHALL be the whole suite on each system.

#### Scenario: The graph tests are dealt between two shards
- **GIVEN** the measured seconds of the graph tests
- **WHEN** the shards are listed
- **THEN** `graph-1` and `graph-2` together run every test of `test_experiment_graph.py` once, neither is empty, and their loads at the measured seconds differ by at most the longest test's time

### Requirement: The mutants run in four shards, and the test job's measured time is the largest of the last three green runs
The mutants SHALL be dealt between four shards, `mutants-1` to `mutants-4`, by the same rule (all the mutants of one target test together, at the Windows seconds measured, the longest group first to the shard with the least so far), and CI's matrix and the run before a push SHALL list all four. The test job's measured time SHALL be, per system, the largest of the last three green runs, each kept by its run id (`TEST_RUNS`), never the latest alone; a green run is one in which every leg of the test job ended in success on attempt 1. The job's limit SHALL be at least twice it.

#### Scenario: The test job's measured time is the largest of the last three green runs
- **GIVEN** three green runs whose slowest legs took, on one system, 12 minutes in an older run and 10 in the latest
- **WHEN** the measured time is derived
- **THEN** it is 12, and a limit under twice the largest fails the CI rules

