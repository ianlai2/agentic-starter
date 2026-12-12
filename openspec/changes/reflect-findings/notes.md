# reflect-findings notes

## Corrections

## Proofs that checks fail

## Spec gaps not closed

- Not built (steering's condition d): the plan's weekly run of reflect. A human runs `python -m experiment_graph.reflect` for the proposal; findings reach the proposer's brief without it.
- Findings stay per registry: each bounded live run has a fresh state folder, so it never sees an earlier live run's findings.
- Ends reflect can't see are listed in the design (decision 4).

## Decisions made while user away

- A finding is signed under the run id `finding:<run id>`, which no run has, so its row (or a failed sign) can't touch the run's end marker, its row count or its credit.
- A finding's class is code's: `<agent> <kind>`, and one class per term a proposer-gate refusal names before `; why:`; "seen twice" counts distinct runs in the registry.
- The banned-entry lint lives in `scripts/governance.py`, beside the AGENTS-table check it reuses for test and path existence.
