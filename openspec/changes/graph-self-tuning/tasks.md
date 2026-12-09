## 1. Fixtures

- [x] 1.1 `tests/graph/runs_fixture.py` writes a `runs.db` with agentgraph's own `RunRecords` (and the registry) from a compact description of finished runs: implementer vendor and model, gate result, verifier agent verdict, whether the verifier was reached. No hand-written SQL for `run_records`, so a schema change upstream breaks these tests at re-vendor. Test: `test_fixture_matches_a_real_graph_run` compares the fixture's rows for a passing run with the rows of a scripted `run_graph` run (same agents, outcomes and gate fields).

## 2. Metrics

- [x] 2.1 `experiment_graph/metrics.py`: `summary(runs_db)` per `(agent, vendor, model)`, with calls, outcomes, refusal rate, tokens, wall time, and the implementer's gate pass rate over finished runs. Tests first: `test_metrics_from_run_records` (scenario "Metrics from run records") and `test_metrics_on_an_empty_database` (scenario "Metrics on an empty database"; also a missing file and a database without `run_records`).
- [x] 2.2 `python -m experiment_graph.metrics --runs <db> [--json]`. Test: `test_metrics_cli_json` (the JSON parses and matches `summary`; exit 1 with the error on an empty database).

## 3. Routing

- [x] 3.1 `experiment_graph/routing.py`: `load_config(path)` for `experiments/routing.toml` (implementer candidates, verifier candidates, fixed roles). Tests first: `test_routing_config_is_validated` (a bad config raises an error naming the key: no candidates, missing vendor, unknown role), plus empty and unparseable files, added to `tests/test_empty_and_unparseable.py`.
- [x] 3.2 `rewards(runs_db)` per implementer candidate, from the verifier row's `gate_result` of finished runs (0 when the verifier was never reached). Tests first: `test_reward_ignores_agent_verdicts` (scenario "Reward ignores agent verdicts") and `test_unreached_verifier_counts_as_a_failure`.
- [x] 3.3 `plan(config, runs_db, seed, arm="")`: untried first, then Thompson sampling, and the verifier by rule. Tests first: `test_untried_candidate_first`, `test_better_implementer_is_preferred` (20 seeds), `test_same_seed_same_plan`, and `test_only_same_vendor_verifiers_is_refused` (scenario "Only same-vendor verifiers"; also `allow_same_vendor=True` passes).
- [x] 3.4 `record(runs_db, run_id, plan)` writes the `routing` table, and `factory(plan, runner_for)` gives `build()` its `make`. Tests first: `test_a_plan_is_recorded` (scenario "A plan is recorded"), and `test_routed_graph_runs_end_to_end` (a scripted run built from a plan passes; its run records carry the planned vendors).
- [x] 3.5 `kits/ml/experiments/routing.toml` template, installed by `--with-graph`. Test: the adoption tests already check every file adopt writes; `test_routing_template_loads` loads the installed copy.

## 4. Ablation

- [x] 4.1 `experiment_graph/ablate.py`: `compare(runs_db)` per arm, from the routing rows, finished runs and the registry. Tests first: `test_too_few_runs` (scenario "Too few runs"; nothing written) and `test_runs_without_routing_rows_are_counted_as_left_out`.
- [x] 4.2 The proposal writer and `python -m experiment_graph.ablate --runs <db> --repo <repo>`, reusing `reflect`'s folder rule. Test first: `test_enough_runs` (scenario "Enough runs": one new folder, `openspec validate --all` passes, nothing else changed).

## 5. Docs and verification

- [x] 5.1 `AGENTS.md` "Orchestrated mode" and the README: metrics, routing and ablation commands. The scripted-only warning stays. Test: `tests/test_tooling.py` still passes, and governance's table check passes.
- [x] 5.2 Full suite, lint, mypy, governance, `openspec validate --all`; CI green on both OSes; review against the spec deltas, recorded in the PR. (Review: steering's FAIL on the first implementation, fixed; a fresh same-vendor reviewer's FAIL at `efe2e5a`, one blocker, fixed at wrap-up. A cross-vendor review is still pending before merge.)

## 6. Open from steering's batch-4 review (not started; each needs a test seen failing first)

- [x] 6.1 Defect 3, location: routing refuses a registry inside any git work tree (`test_a_registry_inside_a_git_work_tree_is_refused`).
- [ ] 6.1b Defect 3, integrity: routing reads only rows the gate wrote, with an integrity check an agent can't forge.
- [ ] 6.2 Risk 6: give routing the bounds and proposal step the design implies (a change of implementer is proposed, not applied), or say in the design that it has none.
- [ ] 6.3 Risk 7: attribute an unfinished run to the stage it stopped at.
- [ ] 6.4 Risk 8: record the routing table's seed and SHA with each plan, and have `record()` refuse a run that doesn't exist.
- [ ] 6.5 Risk 9: `ablate` reports "helps" only past a noise bar (for example the paired verdict from `ml_checks.stats`).
- [ ] 6.6 Wire `routing.plan()` into a run path. Today only tests call it, so routing changes no real run.
