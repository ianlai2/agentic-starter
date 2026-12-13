## Why

The test job runs in shards on each system, and its limit is at least twice the slowest shard measured (`MEASURED`). With the seed record, the hypothesis and baseline, and the run findings, the slowest Windows job went from 16.3 minutes (run 48904420443, at 66b97ee) to 21.8 (run 48918771110, at 9b5f07e), and the limit went from 33 to 44 minutes by that rule. The rule held, but the time is growing. The `graph` shard, which runs `tests/graph/test_experiment_graph.py` whole, took 21.2 and 18.2 minutes on Windows in the last two runs; its 26 slowest tests take 27 to 58 seconds each.

## What Changes

- **The `graph` shard becomes `graph-1` and `graph-2`.** The tests of `tests/graph/test_experiment_graph.py` are dealt between them by the Windows seconds CI measured (`tests/graph_seconds.json`, from the `--durations=30` lines of a run's graph shard log), longest first, to the shard with the least so far, as the mutants are dealt. A test the log doesn't time (it wasn't among the 30 slowest) counts at the shortest time the log gives, which it took at most.
- **The same union rule**: every test is in exactly one shard, and the test that lists what each shard runs, on each system, still fails when their union isn't the whole suite. No test is dropped or skipped.
- **The mutants' measured times are refreshed** from a recent run's mutant shard logs (`python tests/shards.py LOG`): the mutants added since the file was written count at the median today.
- **The limit**: this change keeps 44 minutes. The first run after the split, on attempt 1, gives the new slowest Windows and Linux shards; `MEASURED` and the limit are then re-based on that run by the rule (twice the slowest, rounded up), in a commit of their own that names the run.

## Out of scope

- Any check dropped to gain time; any test made faster by testing less.
- Splitting another shard: if a mutants or `rest` shard is then the slowest, the report names it.

## Impact

- `tests/shards.py`, `tests/graph_seconds.json` (new), `tests/mutant_seconds.json`, `.github/workflows/ci.yml` (the matrix's shard list), `scripts/prepush.py` (its groups), `tests/test_tooling.py` (the shard tests, the matrix fixtures), the agent-governance spec, AGENTS.md (the ci-limit row).
