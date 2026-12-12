## ADDED Requirements

### Requirement: The graph tests are split between two shards by measured time
The tests of `tests/graph/test_experiment_graph.py` SHALL be dealt between the shards `graph-1` and `graph-2` by the Windows seconds a CI run measured (`tests/graph_seconds.json`), longest first, to the shard with the least so far; a test the measurement doesn't time SHALL count at the shortest time it gives. Every test SHALL stay in exactly one shard, and the union of what the shards run SHALL be the whole suite on each system.

#### Scenario: The graph tests are dealt between two shards
- **GIVEN** the measured seconds of the graph tests
- **WHEN** the shards are listed
- **THEN** `graph-1` and `graph-2` together run every test of `test_experiment_graph.py` once, neither is empty, and their loads at the measured seconds differ by at most the longest test's time
