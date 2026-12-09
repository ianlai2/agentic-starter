# experiment-graph notes

## Corrections

- [wrong-command] The job ran `verify`, whose commands say `python train.py`, with the parent's PATH, so `python` was the system interpreter without scikit-learn and `test_clean_experiment_end_to_end` failed with `ModuleNotFoundError: sklearn` → `gates.job_env` puts the job's own interpreter first on PATH for `verify` and `check-evidence`.
- [unstated-mechanism] The base `Gate` strips every reserved artifact key, including the `evidence` record the job node writes as code, so the verifier saw no evidence and the run stalled with the message dead-lettered → `JobGate` keeps `evidence` only, the same way `ImplementerGate` keeps `handoff`.

## Proofs that checks fail

- Twice rule, [unstated-mechanism] (the first was graph-foundation's leakage-check mechanism): `gates.WRITERS` names the one writer of each reserved key, and `test_each_reserved_key_has_one_writer` checks it from the orchestrator's event log. With the past mistake put back (the job node wrapped in the base `Gate`): `AssertionError: job never wrote 'evidence': its gate strips its own output (list the key in that gate's `keep`)`. Row added to AGENTS.md.

- `test_each_reserved_key_has_one_writer` (then named `test_agents_cannot_forge_reserved_artifacts`), with `Gate.clean` keeping every artifact: `AssertionError: {'approval': 'forged by an agent', 'approval_request': 'forged by an agent', 'handoff': 'forged by an agent', 'evidence': 'forged by an agent', ...}`.
- `test_gate_with_no_evidence_fails`, with the verifier's precondition removed: `TypeError: 'NoneType' object is not subscriptable` (it reads evidence that isn't there instead of refusing).
- `test_with_graph_installs_the_graph`, before the `adopt.sh` change: `AssertionError: ... experiment_graph/gates.py ... is_file`.
- `test_with_graph_keeps_a_gitignore_without_final_newline` does **not** fail with the new header line removed: the `__pycache__/` block earlier in `install_graph_extras` already starts with a newline. The header stays as defence in depth; the test guards the combined behaviour, not that one line.

## Decisions made while user away

- The `.gitignore` lines adopt adds with `--with-graph` are specified in this change's delta ("Adopting with the graph"), which says it extends graph-foundation's "Adoption never overwrites" exceptions. graph-foundation isn't archived yet, so a MODIFIED delta against it wouldn't validate; whoever archives both should fold the exception into one requirement.
- "Graph not yet available" (graph-foundation) stays true and tested: the test now runs `adopt.sh` from a copy of the template without `graph/` and `experiment_graph/`.
- At the vendored commit `f018e56`, a refused precondition (`InvalidAction`) is retried up to `max_attempts` and spends calls. Upstream is changing that to refuse once; the gates here raise `InvalidAction` and will get the new behaviour on re-vendor (task 6.1). No local workaround, per steering: build on upstream's gates, not in place of them.
- `data/` is not in adopt's symlink preflight: adopt only writes `.gitignore` lines about it, and a symlinked data folder is common.
