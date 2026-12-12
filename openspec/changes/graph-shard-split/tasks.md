## 1. The split

- [x] 1.1 Tests first (red in `notes.md`): `graph-1` and `graph-2` each run part of `test_experiment_graph.py` and together all of it; the deal is balanced to within one test's time at the measured seconds; the union rule on each system holds with the new names; reading the seconds from a log of `--durations` lines. A mutant.
- [x] 1.2 `tests/shards.py` (`GRAPH_SHARDS`, the deal, `--graph LOG`), `tests/graph_seconds.json`, CI's matrix, `scripts/prepush.py`'s groups; `tests/mutant_seconds.json` refreshed.

## 2. Records and the limit

- [ ] 2.1 The agent-governance spec, the AGENTS ci-limit row, `notes.md`; the run before a push; CI on attempt 1 with the Windows times.
- [ ] 2.2 `MEASURED` and the test job's limit re-based on that run by the rule, in a commit naming it; one report with head, run and the times.
