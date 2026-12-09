# graph-self-tuning notes

## Corrections

## Proofs that checks fail

- `test_unreached_verifier_is_a_failed_gate`, with a finished run counted as passed unless its gate said `fail`: `FAILED tests/graph/test_metrics.py::test_unreached_verifier_is_a_failed_gate` (a leaky run that never reached the verifier would count as a pass).
- `test_metrics_from_run_records` first asserted 2 verifier calls; the unfinished run reaches the verifier too, so 3 is right. That was a test mistake, not a code mistake.

## Decisions made while user away

- Steering relayed the user's approval of all proposals until 13:00 UTC ("i approve everything until then"), so this change goes from proposal straight to implementation, without stopping for review. Its precondition, steering's end-to-end bar for `experiment-graph`, is recorded in that change's `notes.md`.
- Metrics in upstream's `graph status --json` stay an upstream request: `graph/` is vendored and has one writer.
- Only the implementer is routed by outcome (design T2): routing a verifier by agreement with the gate would learn to pick lenient verifiers.
- The ablation arm is recorded with the routing plan, not on the registry, which holds only passing runs (design T6).
