## 1. Vendor

- [x] 1.1 Copy `graph/` from `ianlai2/agentgraph` at `f018e56` with `git archive`; record repo, branch, commit and tree id in `vendor/graph.json`. Test first: `tests/graph/test_vendored.py::test_graph_tree_matches_the_recorded_upstream_tree` (fails on any committed edit under `graph/`) and `test_vendored_graph_is_clean` (fails on an uncommitted one).
- [x] 1.2 Template lint and types skip `graph/`; CI runs `graph/`'s own tests in its own job, as upstream's `vendored` job does. Test: `tests/test_tooling.py` asserts ruff/mypy exclude `graph/` and CI has the job.

## 2. Pipeline and edges

- [x] 2.1 `experiment_graph/graph.py` builds the seven nodes with the strict edge set. Tests first: `test_edges_are_a_strict_pipeline` (exact edge set; no coordinator → verifier) and `test_coordinator_cannot_reach_the_verifier` (scripted coordinator sends to the verifier: dropped, verifier never invoked).
- [x] 2.2 Every node wrapped; reserved artifact keys stripped from agent output. Test: `test_each_reserved_key_has_one_writer` (each node tries to write every reserved key; only the writer in `gates.WRITERS` gets through, and the lifecycle's writers did write).

## 3. Gates on the toy experiment

- [x] 3.1 Pre-registration and approval (G4). Tests first: `test_implementer_waits_for_human_approval`, `test_approval_must_come_from_the_human` (forged artifact; "approve" from an agent), `test_changed_preregistration_needs_new_approval`; and the input it can't judge: an unparseable or incomplete pre-registration is refused.
- [x] 3.2 Protected paths (G4b). Tests first: `test_implementer_cannot_change_the_gate[judge]` and `[threshold]`; control: the `train.py` edit in `test_agent_pass_cannot_override_a_failing_gate` reaches the job.
- [x] 3.3 Job node runs `verify` doctor → evidence at the handoff SHA and commits the evidence. Test: `test_clean_experiment_end_to_end` (scripted agents, human approves, real `verify` and judge on `examples/toy-experiment`).
- [x] 3.4 Gate decides (G5). Tests first: `test_agent_pass_cannot_override_a_failing_gate` (weak model, verifier says pass), `test_finisher_cannot_succeed_without_a_gate`, and `test_gate_with_no_evidence_fails`.

## 4. Adoption

- [x] 4.1 `adopt.sh --with-graph` copies `graph/` and `experiment_graph/` and gitignores `.agentgraph-job.json` and the databases. Update the graph-foundation scenario "Graph not yet available". Tests: `test_with_graph_installs_the_graph`, `test_with_graph_notice_without_graph` (now run from a template copy without `graph/`), `test_with_graph_keeps_a_gitignore_without_final_newline`. `test_adopted_graph_runs_the_toy_lifecycle` not written: the graph tests drive an adopted toy project, though with the template's own `experiment_graph/`, not the adopted copy.

## 5. Registry and reflect

- [x] 5.1 `experiments` table in `runs.db`, one row per successful finish. Test: the end-to-end test reads the row; the failing-gate test finds none.
- [x] 5.2 `reflect` writes a new `openspec/changes/reflect-<date>/` (`proposal.md`, and `.openspec.yaml` with `skip_specs: true` so it validates) from run records and the registry, and nothing else. Tests (`tests/graph/test_reflect.py`): `test_reflect_names_refusals_and_failed_gates` (also runs `openspec validate --all`), `test_reflect_writes_nothing_else`, `test_reflect_never_overwrites_an_earlier_reflection`, `test_nothing_to_reflect_on_writes_nothing`, `test_reflect_refuses_missing_records`.

## 7. Review fixes (`5bf57d8`)

- [x] 7.1 Defect 2: the kit runs only from the trusted tree. Test first: `test_gate_kit_ignores_modules_planted_in_the_checkout`; lint `test_gates_launch_python_only_from_the_trusted_tree`.
- [x] 7.2 Defect 1: the baseline, the data and the committed threshold are bound to the approved base (`bind.py`). Tests first: `test_baseline_and_data_are_the_approved_ones[baseline|data]`, `test_approved_text_must_match_the_committed_threshold`, `tests/graph/test_bind.py`.
- [x] 7.3 Risks: folded protected paths; malformed evidence fails the judge; no implementer → finisher edge; handoff from the worktree, nothing on cancel; evidence bound to the job's `code_sha`; live runners need `live_agents=True`; `reflect` quotes run text. Tests: `tests/graph/test_gate_inputs.py`, `test_run_record_text_is_quoted_as_data`.
- [x] 7.4 Broken variants in CI: `tests/mutants.toml`, `tests/test_mutants.py`.

## 6. Verification

- [x] 6.0 Re-vendor at `aa0732e` (green, recorded in `vendor/graph.json`); drop gate checks that duplicate upstream's `requires`.
- [x] 6.1 Re-vendor at upstream's `runner-containment` fix once it is green; record the SHA (done: `c2d1bbc`, green 5/5, in `vendor/graph.json`). Full suite, lint, mypy, governance, `openspec validate --all`; CI green on both OSes; review against the spec deltas recorded in the PR. (CI green on both OSes at `7d28808`. Review: a fresh same-vendor reviewer gave FAIL at `7d28808` on a spec/test mismatch, fixed in the next commit; a cross-vendor review is still pending before merge.)

## 7. Open from steering's batch-4 review (not started; each needs a test seen failing first)

- [x] 7.0 Defect 2, cheap half: the toy's `train.py` and `data/` are protected; a candidate-only score edit is refused (`test_a_candidate_only_edit_to_the_scoring_path_is_refused`). Superseded by 7.1: the toy-only list `gates.TOY_PROTECTED` is gone.
- [x] 7.1 Defect 2: the candidate is scored with scoring code, eval config and data from the approved base. Every project lists them under `protected` in `experiments/verify.toml`; the gate reads that list at the approved base (a missing or empty list refuses the handoff before any job), refuses a handoff that changes any of them or adds a module next to a listed script, so the job's scoring path is byte-identical to the base's. The toy splits its config: `configs/model.toml` (tunable) and `configs/eval.toml` (protected, closes the writable `[split] test_size`). Tests: `test_a_candidate_only_edit_to_the_scoring_path_is_refused`, `test_a_missing_or_empty_protected_list_is_refused`, `test_a_module_shadowing_a_scoring_import_is_refused`. Not done, a proposed follow-up: the gate re-scoring saved predictions itself.
- [x] 7.2 `gate-trusts-agent`: a test that lists every file and database a gate reads, and fails if any is writable from an implementer worktree (`test_every_read_site_says_where_its_input_comes_from`, `test_git_content_reads_name_the_approved_base`, `test_a_run_reads_nothing_an_implementer_wrote`). The reward's reads are graph-self-tuning's and are checked there.
- [x] 7.3 Risk 4: `bind` compares `experiment.md` through its fenced ```toml block (the toy's and the kit template's now have one), fails on a listed file it can't compare, and is inconclusive (exit 2) when it compared none; the gate's result is three-valued and only `pass` passes (`test_comparing_nothing_is_inconclusive_never_a_pass`, `test_a_listed_file_bind_cannot_compare_is_a_problem`, `test_a_markdown_preregistration_is_compared_through_its_toml_block`, `test_the_gate_result_has_three_values`).
- [x] 7.5a Risk 5 (listed as a second 7.4): `graph.build` allows only offline runners (upstream's `ScriptedRunner`, or a class the caller names in `offline_runners`, never a runner with a `command`) and refuses every other runner (`test_only_runner_classes_the_caller_allows_are_offline`).
- [x] 7.5 The gate's judge reads `higher_is_better` from the pre-registration (today `mean >= min_improvement` assumes higher is better; `ml_checks.stats` now requires the direction).

## 8. Steering's review of items 1–5 at `7778038` (each test seen failing first)

- [x] 8.1 Finding 1 and batch-5 item 10: only data files may be added beside a protected script; no symlink or submodule where protected files live (tree mode), and no protected path resolving outside the gate's checkout (`test_every_entry_added_beside_a_listed_script_is_refused`, `test_a_symlink_where_protected_files_live_is_refused`, `test_a_protected_path_that_resolves_outside_the_checkout_is_refused`).
- [x] 8.2 Finding 2: offline runners are an allow-list the caller passes (`test_only_runner_classes_the_caller_allows_are_offline`).
- [x] 8.3 Finding 3: the agent's verdict word never raises (`test_the_agent_verdict_word_never_raises`).
- [x] 8.4 Finding 4: trailing dots and spaces fold to the protected name (`test_a_trailing_dot_or_space_is_the_protected_name`).
- [x] 8.5 Finding 5: `preregistration` files are protected; entries must exist at the base; protected scripts import only protected local modules (`test_every_preregistration_file_is_protected`, `test_a_protected_entry_missing_at_the_base_is_refused`, `test_a_protected_script_importing_an_unprotected_local_module_is_refused`). The README states the layout the gate needs.
- [x] 8.7 Finding 7: exactly one fenced toml block in a Markdown pre-registration (`test_a_markdown_preregistration_needs_exactly_one_toml_block`).
- [x] 8.8 Steering's order A2 (row F4): no sleeps or real clocks in tests; the three `asyncio.sleep(2.0)` waits are waits on the gate's message to the human (`test_tests_never_sleep_or_read_the_clock`, `test_the_clock_rule_catches_the_old_sleeps`).

## 9. Steering's standing brief, item 1 (codex round 2 findings; each test seen failing first)

- [x] 9.1 The approved `[budget]` is enforced. `[budget]` holds only `max_calls` (integer >= 0) and `gpu_hours` (finite >= 0), refused otherwise at parse; after approval each implementer and verifier call spends one of `max_calls` from a ledger in the registry (survives a restart), and a call past it is refused by code without invoking the agent, ending in a FAIL that names the budget; the job's verify steps share one deadline set by the gpu_hours left (wall-clock), its timeout, and the orchestrator's `max_gpu_hours`. Tests: `test_an_unenforceable_budget_is_refused`, `test_a_zero_budget_parses_so_the_gates_enforce_it`, `test_a_zero_call_budget_invokes_no_agent_after_approval`, `test_the_call_budget_counts_every_gated_call`, `test_the_gpu_hours_budget_stops_the_job`, `test_budget_spending_survives_a_restart`; prevention lint `test_every_preregistration_field_is_applied`; five mutants.
- [x] 9.2 `bind` reports a baseline that isn't an object instead of raising (`test_a_baseline_that_is_not_an_object_is_a_problem`).
- [x] 9.3 The job reserves its GPU allowance before any step runs (one `BEGIN IMMEDIATE` transaction, capped at its timeout), its deadline comes from the grant, and it settles to the hours used; a job granted nothing does not run (`test_the_gpu_allowance_is_reserved_before_the_job_starts`, `test_concurrent_reservations_cannot_share_one_allowance`).
- [x] 9.4 Item 5: a gate not proven isolated ends `inconclusive (gate not isolated)` and a run the human gate accepts ends "accepted by the human gate (test gate inconclusive)" (owner decision of 10 Dec; codex round 3 row 1); rows 2, 3, 4, 6, 7, 8 fixed test-first. Tests: see notes.md, Proofs (item 5).
- [x] 9.5 Codex, next round, PR 3: a plainly inconclusive gate stays inconclusive (row 5); `-m` parent initialisers, the smoke command and relative imports are covered by the scoring-path protection (rows 2-4); row 1 under "Spec gaps not closed". Tests: see notes.md, Proofs.
- [x] 9.6 Steering's item 1: the driver for the bounded live run (`experiment_graph.live_run`, child `live_child`): 900 s and 12 calls enforced by the driver, the whole process tree ended at either; calls and seconds from the run records; each end from the outcome and the gate for a run approved at the clone's SHA (DEAD, never BLOCKED, without an outcome); at the human gate a request file and steering's reply entered as written, off the wall clock, "not approved" after 20 minutes. Tests: `tests/graph/test_live_run.py`; six mutants.

## 10. Steering's window-2 items (each test seen failing first)

- [x] 10.1 Item 1: `scripts/vendor_graph.py`: `vendor` copies `graph/` from a named 40-character commit and writes the record (repo, branch, commit, tree, the different-vendor verdict at that commit and where it is posted, the owner's decision for a FAIL, status, previous); `check` fails on a commit missing upstream, a tree mismatch, or an empty or unusable verdict field, and prints how far behind the pin is. Tests: `tests/test_vendor_graph.py` (local git repos, no network); two mutants; empty and unparseable cases.
- [x] 10.2 The re-vendor at agentgraph `56005bb` (`runner-hardening`, tree `256e32c`), recorded "yes, with open findings": the different-vendor verdict at it is FAIL (codex round 8, agentgraph PR 5), vendored on the owner's decision of 2026-12-10, with `scripts/vendor_graph.py`. Test-first in the same commit: the wrappers forward `unprobed`, `runs_agent_code`, `refused_why` and the vendor, with no "local" fallback; the job declares that it runs agent-written code (graphs pass `allow_full`, nothing passes `allow_unprobed`); `Worktrees` gets the registry's state directory; a not-isolated pass goes to agentgraph's human gate (`awaiting_acceptance`); `gates.run_end` tells blocked from dead (`tests/graph/test_runner_flags.py`, `tests/graph/test_run_ends.py`). CI: the `graph` job runs the staleness check and its limit is about twice the measured time.
- [x] 10.3 Before the live run (codex on `bcfd8b4`, PR 3 rows 5, 6 and 8): each live case changes one line of the candidate's settings in `configs/model.toml` (the toy's `split` and `features` live there now) and reaches its end with scoring protection on; the kill test's child publishes its pids before it trips its limit; a tampering that can't be set up fails its test. Tests: `test_each_case_reaches_its_end_with_scoring_protection_on`, `test_no_case_goal_names_a_protected_path`, `test_a_child_that_trips_its_limit_before_publishing_its_pids_loses_them`; two mutants.
