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
- [x] 6.1b Defect 3, integrity: routing reads only rows the gates signed (HMAC ledger, key outside every work tree), and refuses a ledger with a bad row (`test_run_records_without_signed_rows_earn_nothing`, `test_a_forged_ledger_row_refuses_the_rewards`, `tests/graph/test_ledger.py`).
- [x] 6.2 Risk 6: `plan` draws from configured shares and reads no results; `propose` writes a bounded, human-gated OpenSpec change and never edits the config (`test_a_plan_reads_no_results`, `test_a_shift_is_proposed_never_applied`, `test_a_shift_stops_at_the_exploration_floor`, `test_too_few_runs_to_propose`).
- [x] 6.3 Risk 7: a run is attributed to the stage it stopped at; only implementer-stage outcomes count (`test_only_implementer_stage_failures_count`).
- [x] 6.4 Risk 8: each plan records its seed, code SHA and config digest, and `record()` refuses a run the orchestrator's store doesn't have (`test_a_plan_is_recorded`, `test_a_plan_for_a_run_that_doesnt_exist_is_refused`).
- [x] 6.5 Risk 9: `ablate` pairs by seed and implementer, averages over every gated pair, verifies the signed arm, and never says "helps" (no significance test here) (`test_pairs_share_a_seed_and_an_implementer`, `test_the_paired_difference_is_over_every_gated_pair`, `test_a_run_whose_signed_arm_isnt_its_plan_is_left_out`).
- [x] 6.6 (reworded by steering's batch 5) Leave `routing.plan()` unwired and say so: nothing in the graph imports routing (`test_the_graph_never_calls_routing`); PR #4 says at the top that routing changes no real run.
- [x] 6.7 Steering's order A1, the reward half of the gate-input inventory: every registry, ledger, key and config read in `metrics`, `registry` and `routing` says where its input comes from (`tests/graph/test_gate_reads.py::test_every_read_site_says_where_its_input_comes_from`); `ablate` refuses a registry inside a work tree, as routing does (`test_a_registry_inside_a_git_work_tree_is_refused`); `experiments/routing.toml` is protected from handoffs where it exists (`test_the_routing_config_is_protected_where_it_exists`).
- [x] 6.8 Steering's item 3, the codex rows on PR 4: rewards and ablation read only signed, ordered, ended runs; credit, arm and seed come from the signed plan, one per run; the ledger refuses non-finite or non-object details; proposed shares load; the ablation proposal says an arm is a label (`tests/graph/test_reward_integrity.py`, nine tests).
- [x] 6.9 Item 5: a run at a gate not proven isolated signs its end and earns nothing (`test_a_run_whose_gate_is_not_isolated_earns_nothing_and_is_ended`).
- [x] 6.10 Codex rows 1 and 3 on PR 4: rewards and ablation take their runs from the signed plans, so deleting routing rows hides no signed failure (`test_deleting_routing_rows_hides_no_signed_failure`, `test_a_signed_run_missing_from_the_routing_table_is_reported`); a run with a stage that failed to sign is never ended (`test_a_failed_stage_sign_keeps_an_old_pass_from_counting`). Row 2 is under "Spec gaps not closed" in notes.md.
- [x] 6.11 Steering's remaining item 1: a stage that failed to sign keeps its run from ending after a restart: the failed stage is persisted before `sign` returns (the `unsigned` table, else `<runs.db>.unsigned`), and the end marker reads both. Test: `tests/graph/test_reward_integrity.py::test_a_failed_stage_sign_still_refuses_the_end_marker_after_a_restart`; mutants "a restarted registry forgets a stage that failed to sign", "the end marker reads only this process's memory of unsigned stages", "a locked registry loses the unsigned stage (no file beside it)".
