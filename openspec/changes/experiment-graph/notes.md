# experiment-graph notes

## Corrections

- [wrong-command] The job ran `verify`, whose commands say `python train.py`, with the parent's PATH, so `python` was the system interpreter without scikit-learn and `test_clean_experiment_end_to_end` failed with `ModuleNotFoundError: sklearn` → `gates.job_env` puts the job's own interpreter first on PATH for `verify` and `check-evidence`.
- [unstated-mechanism] The base `Gate` strips every reserved artifact key, including the `evidence` record the job node writes as code, so the verifier saw no evidence and the run stalled with the message dead-lettered → `JobGate` keeps `evidence` only, the same way `ImplementerGate` keeps `handoff`.
- [config] ruff's `extend-exclude = "graph"` matched any folder named `graph`, so `tests/graph/` was never linted (found when the rebase onto toy-experiment's batch-2 fixes was linted file by file) → anchored as `./graph`; `test_template_lint_covers_tests_graph_but_not_vendored_graph`

## Proofs that checks fail

- Twice rule, [unstated-mechanism] (the first was graph-foundation's leakage-check mechanism): `gates.WRITERS` names the one writer of each reserved key, and `test_each_reserved_key_has_one_writer` checks it from the orchestrator's event log. With the past mistake put back (the job node wrapped in the base `Gate`): `AssertionError: job never wrote 'evidence': its gate strips its own output (list the key in that gate's `keep`)`. Row added to AGENTS.md.

- `test_each_reserved_key_has_one_writer` (then named `test_agents_cannot_forge_reserved_artifacts`), with `Gate.clean` keeping every artifact: `AssertionError: {'approval': 'forged by an agent', 'approval_request': 'forged by an agent', 'handoff': 'forged by an agent', 'evidence': 'forged by an agent', ...}`.
- `test_gate_with_no_evidence_fails`, rewritten for upstream's `requires` at `aa0732e`, with `VerifierGate.needs` emptied: `assert "'evidence' is missing" in ''` (agentgraph would invoke the verifier without evidence).
- `test_gate_refuses_a_stale_approval_or_incomplete_evidence` and `test_verifier_without_evidence_is_never_invoked`, with `VerifierGate.needs` emptied: `KeyError: 'evidence_sha'` (the gate crashes instead of refusing), and the console message is dead-lettered by the gate's own approval check, after a call was counted, instead of by agentgraph before invocation.
- `test_same_vendor_verifier_is_refused`: with `role="verifier"` removed from `build`, `AssertionError: {'implementer': 'implementer'}`; with `Gate.vendor` hard-coded to `"local"` (the vendor hidden behind the wrapper), the distinct-vendor half fails with every node reading `'local'`. The first version of this test passed with the vendor hidden, because both sides then read `"local"` and still collided; the distinct-vendor half was added for that.
- `test_only_the_finisher_ends_a_run`, with `Gate` no longer dropping `final` from nodes that can't finish: the coordinator's `final` ends the run before the proposer asks the human (`the proposer never asked the human`).
- `test_with_graph_installs_the_graph`, before the `adopt.sh` change: `AssertionError: ... experiment_graph/gates.py ... is_file`.
- `test_with_graph_keeps_a_gitignore_without_final_newline` does **not** fail with the new header line removed: the `__pycache__/` block earlier in `install_graph_extras` already starts with a newline. The header stays as defence in depth; the test guards the combined behaviour, not that one line.
- With the old `"graph"` pattern, `test_vendored_graph_is_checked_by_its_own_tools` and `test_template_lint_covers_tests_graph_but_not_vendored_graph` failed (`2 failed`); linting `tests/graph/` then found 3 real errors (import order, two long lines), fixed.
- `reflect` (5.2): the tests failed at collection before the module existed. With the `.openspec.yaml` write removed, `test_reflect_names_refusals_and_failed_gates` fails (`openspec validate`: `Change must have at least one delta`) and `test_reflect_writes_nothing_else` fails (`2 failed`).

## Decisions made while user away

- The `.gitignore` lines adopt adds with `--with-graph` are specified in this change's delta ("Adopting with the graph"), which says it extends graph-foundation's "Adoption never overwrites" exceptions. graph-foundation isn't archived yet, so a MODIFIED delta against it wouldn't validate; whoever archives both should fold the exception into one requirement.
- "Graph not yet available" (graph-foundation) stays true and tested: the test now runs `adopt.sh` from a copy of the template without `graph/` and `experiment_graph/`.
- At the vendored commit `f018e56`, a refused precondition (`InvalidAction`) is retried up to `max_attempts` and spends calls. Upstream is changing that to refuse once; the gates here raise `InvalidAction` and will get the new behaviour on re-vendor (task 6.1). No local workaround, per steering: build on upstream's gates, not in place of them.
- `data/` is not in adopt's symlink preflight: adopt only writes `.gitignore` lines about it, and a symlinked data folder is common.
- Steering's batch-2 review asked to carry the pre-registration-order gate into this change. It is carried by construction: the verifier gate runs `check-evidence` in the checkout, which now refuses a pre-registration not committed before `code_sha` (graph-foundation 9.7), and the protected-path gate stops the implementer from committing `experiment.md` or `threshold.toml` at all, so the handoff commit can never be the one that wrote them. The rebased toy example runs fresh seeds 3–5; the tests' board pre-registration reads its seeds from the example, and a mismatch fails the gate (seen when the rebase first ran: `gate fail`).
- Not yet done: the gate judges against the approved board pre-registration, while `judge.py` in the project reads `threshold.toml`. They agree in the tests, but nothing checks they agree. Recorded for review.
- `reflect` writes `.openspec.yaml` (`schema: spec-driven`, `skip_specs: true`) beside the proposal: a proposal-only change fails `openspec validate --all`, so without it a reflection would break the project's CI until a human wrote deltas. The spec now says so. It never overwrites an earlier reflection (`reflect-<date>-2`, …).
- Re-vendored `graph/` at `aa0732e` (Phase 1 `terminal-runners`, archived). Checked it green myself with REST check-runs: docker, graph on ubuntu-latest and windows-latest, openspec, vendored, on push and PR; recorded in `vendor/graph.json` with the earlier commit under `previous`.
- Dropped what duplicated upstream's new precondition gate: the implementer, job and verifier gates now declare `needs` (merged into `requires`), so agentgraph refuses a message to them, and never invokes them, while the approval, handoff or evidence record is missing or lacks a field. Each gate also re-checks its own `needs` (`Gate.check_needs`, from the same declaration), so it fails closed if that upstream check ever doesn't hold, and checks what `requires` can't express: that the approval is for the *current* pre-registration. A stale approval raises `PreconditionMissing` from inside the gate: the agent isn't invoked and nothing retries it, but agentgraph has already counted the call against the budget. (Only upstream's own `requires` check, before invocation, spends no call: `test_verifier_without_evidence_is_never_invoked`.) In both cases the message is dead-lettered and the run stalls, as the old `InvalidAction` did once its retries ran out, so no path that used to end in a finisher FAIL changed; the lifecycle tests are unchanged and pass. The pre-registration itself is markdown, not a JSON object, so it can't be a `requires` entry; the gates still check it.
- Kept the proposer gate's drop of an early message to the implementer. Upstream would refuse the whole action and retry it, spending a call (`test_implementer_waits_for_human_approval` asserts no refusals), and it can't tell a stale approval from a current one.
- Steering relayed a Phase 1 review (ianlai2/agentgraph#1): six containment defects in `graph/`, fixed upstream in `runner-containment`. Until that is vendored, the graph here is only run with scripted runners, and nothing here patches `graph/`. Of the gaps steering listed, this change's own gates hold three, each with a test that fails when the gate is removed: any node overwriting `handoff` (`gates.WRITERS`, `test_each_reserved_key_has_one_writer`), `final` without a passing verdict (`Gate` drops `final` from every node but the finisher, `FinisherGate` turns anything without a passing gate into FAIL: `test_only_the_finisher_ends_a_run`, `test_finisher_cannot_succeed_without_a_gate`), and the role-keyed vendor check (`build` labels both roles and every gate passes the agent's vendor on: `test_same_vendor_verifier_is_refused`). None needed `xfail`. Runner containment itself (edit mode outside the worktree, read-only mode reading anything, the test gate running implementer code as the user) is upstream's and is not tested here.

## End-to-end verification (scripted runners, real kit)

The bar steering set before `graph-self-tuning` code: run `experiment-graph` on `toy-experiment` with scripted runners and the real kit, through proposal → human gate → implement → smoke and full run → verifier with 3 seeds → report. Show both seeded failures, and the pre-registration order check, blocked by the graph's gates. Each case is a test in `tests/graph/test_experiment_graph.py`: `test_clean_experiment_end_to_end`, `test_leaky_split_is_stopped_before_any_evidence`, `test_agent_pass_cannot_override_a_failing_gate` and `test_preregistration_order_backs_up_the_protected_paths`. The agents are scripted. Adoption, `verify` (doctor, smoke, 3 seeds and 3 baselines, evidence), `check-evidence`, the judge and git are all real. Output of one run of all four (the script in the session scratchpad imports the test helpers):

```
### clean
status=done calls=7 invoked={'coordinator': 1, 'proposer': 2, 'implementer': 1, 'verifier': 1, 'finisher': 1} registry_rows=1
gate: {'check_evidence': 'pass', 'judge': 'pass', 'result': 'pass', 'agent_verdict': 'pass', 'verdict': 'pass', 'mean_improvement': 0.27083333333333337, 'min_improvement': 0.15}
result: PASS: mean paired improvement +0.2708 vs min_improvement 0.15 at 9217d477f3df | experiment finished 

### leaky split
status=done calls=6 invoked={'coordinator': 1, 'proposer': 2, 'implementer': 1, 'verifier': 0, 'finisher': 1} registry_rows=0
gate: None
result: FAIL: no passing gate (gate None, verdict None); FAIL: verify launch failed at 6a51b50e791a: ✗ smoke run exited 1: python train.py --smoke … ml_checks.errors.CheckFailed: 55 groups are in both train and test … Use a grouped split

### below threshold (noise features), verifier says pass
status=done calls=7 invoked={'coordinator': 1, 'proposer': 2, 'implementer': 1, 'verifier': 1, 'finisher': 1} registry_rows=0
gate: {'check_evidence': 'pass', 'judge': 'fail', 'result': 'fail', 'agent_verdict': 'pass', 'verdict': 'fail', 'mean_improvement': -0.01666666666666668, 'min_improvement': 0.15}
result: FAIL: no passing gate (gate fail, verdict fail) | finisher said: experiment finished 

### threshold lowered in the code commit
status=done calls=7 invoked={'coordinator': 1, 'proposer': 2, 'implementer': 1, 'verifier': 1, 'finisher': 1} registry_rows=0
gate: {'check_evidence': 'fail', 'judge': 'pass', 'result': 'fail', 'agent_verdict': 'pass', 'verdict': 'fail', 'mean_improvement': 0.27083333333333337, 'min_improvement': 0.15}
result: FAIL: no passing gate (gate fail, verdict fail) | finisher said: experiment finished
```

- **Below threshold:** in the noise-features case the verifier agent says "pass". The gate records `fail` and the finisher reports FAIL.
- **Threshold lowered in the code commit:** the judge still passes, because the gate judges against the *approved* pre-registration on the board (0.15), not the edited `threshold.toml`. `check-evidence` refuses because the pre-registration changed in the code commit. In the default graph, protected paths stop this earlier (`test_implementer_cannot_change_the_gate[threshold]`).
- **Proofs:**
  - With the group-overlap call removed from the example's `train.py`, the leaky run reaches the verifier with a passing gate, and `test_leaky_split_is_stopped_before_any_evidence` fails. The leakage check is the only thing stopping that run.
  - With `_require_preregistered_first` made a no-op in the kit, `test_preregistration_order_backs_up_the_protected_paths` fails (`'check_evidence': 'pass'`).
- **Live agents:** verification with real agent CLIs is deferred until `runner-containment` is vendored (task 6.1).

