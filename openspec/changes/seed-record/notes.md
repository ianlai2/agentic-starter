# seed-record notes

## Corrections

## Proofs that checks fail

- Before the build, against stubs (`problems` returning nothing, `seeds_record` an empty dict): 12 of the 13 new tests failed by assertion, among them `test_a_commit_adding_evidence_without_its_seeds_in_used_seeds_fails` (no problem reported for the commit adding seeds [8, 9]), `test_ci_runs_the_seed_record_check` (the lint job's checkout had no `fetch-depth: 0`), and `test_the_end_of_a_run_records_the_seeds_its_job_used` (`assert {} == {'run_id': 'r1', ...}`). The one that passed is the gate's, which states what the gate already does: an evidence folder's seeds stay fresh to it.
- Mutants, each caught by an assertion: the check reads only the last commit of the range, so a later fix excuses the commit that added the evidence; the check passes a record it can't read; the end of a run records every run's seeds as its own.

## Spec gaps not closed

- A run not started by the driver (a launcher calling `graph.build` itself) writes no `seeds-used.json`: its seeds are used in its registry only. An evidence folder never committed is not seen either.
- The check trusts the settings path the record names; a wrong path fails as missing, never passes.
- The record reads the registry's `seeds` table without the ledger key (the driver doesn't hold it): a row deleted from the table before the end would be missing from the record, while the signed row, with a key, still counts it as used for the gate.

## Decisions made while user away

- The settings path the record names is the template's toy (`examples/toy-experiment/experiments/verify.toml`), because the driver builds its project from that folder; the check reads the path the record names, so a project with its own driver writes its own.
- The check runs in the lint job, whose checkout now fetches the whole history; the base is the pull request's base, or the push's previous commit (none, when a push opens a branch: then the head alone).
- The change is left in progress, not archived, until steering's word on the report.

## 2026-12-12 — Claude Code (agentic-starter cloud session), steering's item 5b
- Done: tasks 1.1 to 2.3, test-first with three mutants.
- Next: 3.1 (the run before a push, the report), then 5d.
- Watch out: a live run's evidence folder committed to this repository now needs its seeds in the toy's `used_seeds` in the same commit.
