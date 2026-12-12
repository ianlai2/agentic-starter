## Corrections

## Proofs that checks fail

## Spec gaps not closed

## Decisions made while user away

- The harness uses agentgraph's vendored `ProcessTree` (already on the tests' path) rather than new process code; Linux adds a scan for the run's environment marker, for a child that starts a session of its own, as the live-run driver's does.
