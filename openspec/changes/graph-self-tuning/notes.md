# graph-self-tuning notes

## Corrections

## Proofs that checks fail

- `test_unreached_verifier_is_a_failed_gate`, with a finished run counted as passed unless its gate said `fail`: `FAILED tests/graph/test_metrics.py::test_unreached_verifier_is_a_failed_gate` (a leaky run that never reached the verifier would count as a pass).
- `test_metrics_from_run_records` first asserted 2 verifier calls; the unfinished run reaches the verifier too, so 3 is right. That was a test mistake, not a code mistake.

- `test_reward_ignores_agent_verdicts`, with every `ok` verifier call counted as a pass: `{('A', 'a1'): (3, 0)} == {('A', 'a1'): (0, 3)}`. This is the riskiest assumption in the design: a reward that a cooperative verifier could earn.
- `test_only_same_vendor_verifiers_is_refused` and `test_verifier_is_another_vendor_and_fixed_roles_follow_config`, with the vendor comparison in `_verifier` removed: both fail.

- `test_too_few_runs`, with `MIN_RUNS = 1`: the 3-run arm gets a proposal (`assert PosixPath('…/ablate-2026-12-09/proposal.md') is None`).

## Decisions made while user away

- Steering relayed the user's approval of all proposals until 13:00 UTC ("i approve everything until then"), so this change goes from proposal straight to implementation, without stopping for review. Its precondition, steering's end-to-end bar for `experiment-graph`, is recorded in that change's `notes.md`.
- Metrics in upstream's `graph status --json` stay an upstream request: `graph/` is vendored and has one writer.
- Only the implementer is routed by outcome (design T2): routing a verifier by agreement with the gate would learn to pick lenient verifiers.
- The ablation arm is recorded with the routing plan, not on the registry, which holds only passing runs (design T6).
- `routing.rewards` treats a missing `runs.db`, or one with no run records, as no history, so the first run explores. That is the normal state before any run. An unreadable file is still an error. `metrics` stays strict, because a report on nothing is a silent pass.
- `metrics` and `routing` joined the empty-and-unparseable meta-test's parser modules, so every public function in them needs both cases or a stated reason. `metrics.connect`, `summary`, `routing.load_config`, `rewards` and `record` have cases.
- `experiments/routing.toml` is installed by `--with-graph` only when the template has `graph/`, next to `experiment_graph/`. Its vendors are placeholders with `model = "default"` (the CLI's default), so it names no model.
- `reflect`'s folder rule became the public `reflect.new_change(repo, prefix, date, proposal)`, so `ablate` writes its proposal the same way (a new folder, never reused; `skip_specs: true`). The `reflect` tests are unchanged and pass.
- `ablate` with no ablation arm at all reports that and writes nothing, the same as too few runs.

