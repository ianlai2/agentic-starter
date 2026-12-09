# graph-self-tuning notes

## Corrections

## Proofs that checks fail

## Decisions made while user away

- Steering relayed the user's approval of all proposals until 13:00 UTC ("i approve everything until then"), so this change goes from proposal straight to implementation, without stopping for review. Its precondition, steering's end-to-end bar for `experiment-graph`, is recorded in that change's `notes.md`.
- Metrics in upstream's `graph status --json` stay an upstream request: `graph/` is vendored and has one writer.
- Only the implementer is routed by outcome (design T2): routing a verifier by agreement with the gate would learn to pick lenient verifiers.
- The ablation arm is recorded with the routing plan, not on the registry, which holds only passing runs (design T6).
