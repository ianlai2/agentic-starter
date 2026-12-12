## Corrections

## Proofs that checks fail

- Before `tests/shards.py` had the graph deal, the two new tests failed (`pytest tests/test_tooling.py -k "graph_tests_are_dealt or graph_seconds_come"`):

  ```
  E       ImportError: cannot import name 'graph_seconds_from_log' from 'shards' (tests/shards.py). Did you mean: 'seconds_from_log'?
  FAILED tests/test_tooling.py::test_the_graph_tests_are_dealt_between_two_shards
  FAILED tests/test_tooling.py::test_the_graph_seconds_come_from_a_runs_log - I...
  2 failed, 60 deselected in 0.17s
  ```

- Two mutants in `tests/mutants.toml`, both caught: "every graph test goes to the first graph shard" (`graph-2` is empty, the balance test fails) and "the graph seconds take another file's tests from the log" (the log test fails). `2 passed, 218 deselected in 28.27s`.
- At the measured seconds, `graph-1` and `graph-2` run 52 tests each, 15 of the 30 timed in each: 435.8 s and 435.0 s of timed calls. The refreshed `tests/mutant_seconds.json` (run 48923344883, Windows; 171 target tests timed, 25 more than before) deals the mutants to 18.4 estimated minutes each.

## Spec gaps not closed

## Decisions made while user away

- Only the graph shard is split, as asked; the limit is re-based on the first run after the split, so if a mutants or `rest` shard is then the slowest it sets the limit, and the report names it.
- The graph tests are dealt on the 30 durations CI already prints, with the shortest of them for a test it doesn't time; CI's pytest arguments are unchanged.
