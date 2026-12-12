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
- The first run after the split, run 48988809079 (PR 5 at 1e4a109, attempt 1): every test job green on both systems; on Windows graph-1 11.2 min, graph-2 12.1, live 13.5, rest 16.9, mutants-1 17.9, mutants-2 19.1, mutants-3 17.8; on Linux the slowest mutants-3, 10.9. The graph shard, 21.6 before, is no longer the slowest: Windows mutants-2 sets the limit, twice 19.1 rounded up, 39 minutes (from 44). The run's `lint` job failed on the seed check alone (see seed-record's notes), which no test job depends on.
- The limit lowered before `MEASURED` (2026-12-12): `test_ci_keeps_its_cost_controls` failed with `job test on windows-latest: timeout 39 min is under 2x its measured 21.8 min`; with `MEASURED` re-based on run 48988809079 (`ubuntu-latest` 10.9, `windows-latest` 19.1) the limit tests pass, `18 passed`.
- The next run, 48993811380 (PR 5 at 52f441a, attempt 1), failed on Windows in `rest` and `mutants-2` on one test (seed-record's notes); its Windows `mutants-3` passed in 21.4 min, longer than the 19.1 the limit had been set on, so by the same rule (a run that takes longer updates `MEASURED`) `windows-latest` is 21.4 and the limit 43 minutes, twice that, rounded up. With the limit at 42 the rule failed first: `job test on windows-latest: timeout 42 min is under 2x its measured 21.4 min`. The same shard took 17.8 min in run 48988809079: the Windows mutant shards vary by some 4 minutes from run to run.

## Spec gaps not closed

## Decisions made while user away

- Only the graph shard is split, as asked; the limit is re-based on the first run after the split, so if a mutants or `rest` shard is then the slowest it sets the limit, and the report names it.
- The graph tests are dealt on the 30 durations CI already prints, with the shortest of them for a test it doesn't time; CI's pytest arguments are unchanged.
