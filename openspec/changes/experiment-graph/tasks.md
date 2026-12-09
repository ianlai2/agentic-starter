## 1. Vendor

- [ ] 1.1 Copy `graph/` from `ianlai2/agentgraph` at `f018e56` with `git archive`; record repo, branch, commit and tree id in `vendor/graph.json`. Test first: `tests/graph/test_vendored.py::test_graph_tree_matches_the_recorded_upstream_tree` (fails on any committed edit under `graph/`) and `test_vendored_graph_is_clean` (fails on an uncommitted one).
- [ ] 1.2 Template lint and types skip `graph/`; CI runs `graph/`'s own tests in its own job, as upstream's `vendored` job does. Test: `tests/test_tooling.py` asserts ruff/mypy exclude `graph/` and CI has the job.

## 2. Pipeline and edges

- [ ] 2.1 `experiment_graph/graph.py` builds the seven nodes with the strict edge set. Tests first: `test_edges_are_a_strict_pipeline` (exact edge set; no coordinator → verifier) and `test_coordinator_cannot_reach_the_verifier` (scripted coordinator sends to the verifier: dropped, verifier never invoked).
- [ ] 2.2 Every node wrapped; reserved artifact keys stripped from agent output. Test: `test_agents_cannot_forge_reserved_artifacts` (each node tries to write `approval`, `handoff`, `evidence`, `gate`).

## 3. Gates on the toy experiment

- [ ] 3.1 Pre-registration and approval (G4). Tests first: `test_implementer_waits_for_human_approval`, `test_approval_must_come_from_the_human` (forged artifact; "approve" from an agent), `test_changed_preregistration_needs_new_approval`; and the input it can't judge: an unparseable or incomplete pre-registration is refused.
- [ ] 3.2 Protected paths (G4b). Tests first: `test_implementer_cannot_rewrite_the_judge`, `test_implementer_cannot_move_the_threshold`; control: an edit to `train.py` passes.
- [ ] 3.3 Job node runs `verify` doctor → evidence at the handoff SHA and commits the evidence. Test: `test_clean_experiment_end_to_end` (scripted agents, human approves, real `verify` and judge on `examples/toy-experiment`).
- [ ] 3.4 Gate decides (G5). Tests first: `test_agent_pass_cannot_override_a_failing_gate` (weak model, verifier says pass), `test_finisher_cannot_succeed_without_a_passing_gate`, and a gate with no evidence fails.

## 4. Adoption

- [ ] 4.1 `adopt.sh --with-graph` copies `graph/` and `experiment_graph/` and gitignores `.agentgraph-job.json` and the databases. Update the graph-foundation scenario "Graph not yet available". Tests: the adopt tests, plus `test_adopted_graph_runs_the_toy_lifecycle` if time allows.

## 5. Registry and reflect

- [ ] 5.1 `experiments` table in `runs.db`, one row per successful finish. Test: the end-to-end test reads the row; the failing-gate test finds none.
- [ ] 5.2 `reflect` writes `openspec/changes/reflect-<date>/proposal.md` from run records and the registry, and nothing else. Tests: `test_reflect_names_refusals_and_failed_gates`, `test_reflect_writes_nothing_else`, and empty records produce a "nothing to reflect on" result rather than a file.

## 6. Verification

- [ ] 6.1 Re-vendor at upstream's verifier-handoff fix once it is green; record the SHA. Full suite, lint, mypy, governance, `openspec validate --all`; CI green on both OSes; review against the spec deltas recorded in the PR.
