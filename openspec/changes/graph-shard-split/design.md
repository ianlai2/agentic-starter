## Context

`tests/shards.py` names each test's shard: `FILES` sends `tests/graph/test_experiment_graph.py` to `graph` and `tests/graph/test_live_run.py` to `live`; the mutants are dealt between `mutants-1..3` by `tests/mutant_seconds.json`; everything else is `rest`. CI's matrix crosses the systems with the shard names, and `TEST_SHARD` selects. `tests/test_tooling.py::test_the_shards_split_the_suite_and_a_missing_test_is_seen` collects each shard and the whole suite and checks the union.

## Decisions

1. **Two graph shards, dealt by measured time.** `GRAPH_SHARDS = ("graph-1", "graph-2")`. The node ids of `test_experiment_graph.py` are dealt longest first to the shard with the least load (ties: the first), as `deal` does for mutant groups. Within a shard the tests keep their collected order, so fixtures and ordering are as before.
2. **What is measured.** CI prints the 30 slowest durations per shard (`--durations=30`, unchanged). `tests/graph_seconds.json` holds the call seconds per node id from the Windows graph shard of run 48923344883, the last run before the split; `python tests/shards.py --graph LOG` rewrites it from a log. A test not in the file counts at the file's shortest time: the log lists the slowest 30, so a test missing from it took at most that.
3. **The prepush groups.** `scripts/prepush.py` runs every shard in three parallel groups; `graph-2` joins a group, and its test that the groups cover the shards exactly still holds.
4. **The limit after the split.** `MEASURED` is the highest seen per system. A split makes earlier highs stale, so, as when the mutants were split, the values are re-based on the first run after the split, on attempt 1, and the limit is twice its slowest shard, rounded up. That is a second commit, after this change's run.
