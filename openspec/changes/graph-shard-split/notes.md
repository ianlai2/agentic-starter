## Corrections

- [ci-limit] Run 48999180151 (PR 5 at 77fb5b5, green on attempt 1) took 24.1 min on Windows in `mutants-3`, past the 21.4 the limit of 43 had been set on, a run after it was set; the rule "update a value when a run takes longer" let one run set the limit → the test job's measured time is the largest of the last three green runs, kept by run id (`TEST_RUNS`, `largest`), and the mutants are dealt between four shards; `test_the_test_jobs_time_is_the_largest_of_the_last_three_green_runs`, a mutant (the latest run's time taken instead of the largest).
- [docs-drift] The report on run 48999180151 said the 475 to 655 s of `mutants-3`'s first mutant on Windows was "one mutant's set-up... runner speed, not new tests". It was the shard's whole baseline (one unchanged run of every target test of the shard's mutants, charged to the mutant that runs first), and the shard's mutants differed between runs 48988809079 and 48999180151 (73 each, many of them other mutants, since each new mutant reshuffles the deal), so the two times are not of the same work → said so in the next report.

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
- The limit before the fourth shard (2026-12-12): `test_ci_keeps_its_cost_controls` failed with `ci.yml breaks its rules: ['job test on windows-latest: timeout 43 min is under 2x its measured 24.1 min']`; with the limit at 49 it passes. The mutant "the test job's measured time is the latest green run's" caught (`2 passed` with `still_matches`).
- The baseline's work (steering's item b, report only): 232 mutants rerun 194 distinct target tests; 39 of those targets are parametrized and match 152 more collected tests than one each, all of which the baseline runs. A target naming one parameter would run less, but the harness compares the baseline's and the mutant's run of the same target, so narrowing a target narrows what its mutant is proven against; nothing was changed.

## Spec gaps not closed

## Decisions made while user away

- The three runs kept are the last three in which every test-job leg was green on attempt 1 (48918771110, 48988809079, 48999180151); run 48993811380 is not one (two Windows legs failed), so its 21.4 no longer counts. All three are three-shard runs: they stay until three green four-shard runs replace them, so the limit is 49 minutes (twice 24.1, rounded up) for this push, not lowered on a guess at what four shards take. No push is made only to collect runs.
- The fourth shard runs as a fourth group in the run before a push (four workers, one per core of the machine it was tried on).

- Only the graph shard is split, as asked; the limit is re-based on the first run after the split, so if a mutants or `rest` shard is then the slowest it sets the limit, and the report names it.
- The graph tests are dealt on the 30 durations CI already prints, with the shortest of them for a test it doesn't time; CI's pytest arguments are unchanged.
