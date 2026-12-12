# seed-record notes

## Corrections

- [masked-failure] A review before the push: the driver read the run's seeds (opening the registry read-write) before writing `report.json`, so a failure there (a locked registry, an unreadable settings file at the base) would have cost a live run its report → the record is read read-only and never raises: what it can't read is its `problem`, the report's line says so, and the CI check refuses a record carrying one; `test_a_seed_record_it_cant_read_never_costs_the_report`.
- [masked-failure] Same review: an evidence folder committed without its `seeds-used.json` passed the check, the plain way around it → a commit that adds a driver's `report.json` (one naming its case and clone) with no record beside it fails; `test_a_driver_report_committed_without_its_seed_record_fails`, a mutant.
- [masked-failure] Same review: the record named the settings file that judges it, any file → it must name the project's `experiments/verify.toml`; a case in `test_a_record_or_settings_it_cant_read_fails_closed`, a mutant. `seeds_used` joins the empty-and-unparseable meta-test's modules.
- [wrong-command] The build (51a23916) ran the seed-record tests but not `tests/graph/test_gate_reads.py`, whose lint names every read site: the record's `git show` of `verify.toml` at the run's base had no entry in `SOURCES` and failed it, seen in a later run of the gate files → the entry says where the input comes from (the run's base, read from the driver's clone). The lint caught it as written; the local run before a push runs every shard, so it could not have been pushed.
- [wrong-command] CI's `lint` job at 1937f092 (run 48913580586, attempt 1) failed the check on eight live-run reports committed on 10 and 11 Dec, before the check existed: they are inside PR 5's range, where these notes had said they were in no later range, and the local run before the push runs the test shards, not CI's lint step on the PR's range → a report is held to the rule only from the earliest commit reachable from HEAD that added `scripts/seeds_used.py` (`test_a_report_committed_before_the_check_existed_is_not_held_to_it`, red first; deleting and re-adding the check moves nothing); the check run on PR 5's range from its base now passes. The local checks before a push of this branch include `scripts/seeds_used.py --base <the PR's base>`; CI's lint job stays the check that counts (a test can't run it: the test jobs check out one commit).

- [docs-drift] The notes and the 5b report said the eight exempted reports were committed on 11 Dec; two were committed on 10 Dec (231626b4), and the exemption's safety, that their seeds are in `used_seeds`, was not stated → the commits and dates named, and which seeds the runs used and the line that names them, read from the runs' files (no seed was missing, so no commit adds one).

## Proofs that checks fail

- The review's three fixes, before them: `test_a_seed_record_it_cant_read_never_costs_the_report` failed with `RuntimeError: experiments/verify.toml at the base can't be read: fatal: not a git repository`; `test_a_driver_report_committed_without_its_seed_record_fails` with `assert (0 == 1)` (no problem reported); the `settings-not-verify-toml` and `record-with-a-problem` cases with `AssertionError: []`.

- Before the build, against stubs (`problems` returning nothing, `seeds_record` an empty dict): 12 of the 13 new tests failed by assertion, among them `test_a_commit_adding_evidence_without_its_seeds_in_used_seeds_fails` (no problem reported for the commit adding seeds [8, 9]), `test_ci_runs_the_seed_record_check` (the lint job's checkout had no `fetch-depth: 0`), and `test_the_end_of_a_run_records_the_seeds_its_job_used` (`assert {} == {'run_id': 'r1', ...}`). The one that passed is the gate's, which states what the gate already does: an evidence folder's seeds stay fresh to it.
- Mutants, each caught by an assertion: the check reads only the last commit of the range, so a later fix excuses the commit that added the evidence; the check passes a record it can't read; the end of a run records every run's seeds as its own.
- The rule's start, a fourth mutant (every report taken for one committed before the check existed), caught under the strict harness: `1 passed, 214 deselected` (2026-12-12).
- The exemption's safety, pinned (2026-12-12): `test_the_reports_the_check_exempts_ran_only_seeds_used_seeds_names` passes on the repository as it is (the eight reports listed, seeds 3 to 7 in the toy's `used_seeds`); with seed 3 taken out of `used_seeds` it fails, `AssertionError: [3]` (`assert {3, 4, 5, 6, 7} <= {0, 1, 2, 4, 5, 6, ...}`); the same as a mutant, caught under the strict harness: `1 passed, 215 deselected`. It was written after the data it reads, so it was not red before a change: it is red on the mistake.
- The rule's start, before the fix (2026-12-12): `test_a_report_committed_before_the_check_existed_is_not_held_to_it` failed with `assert not True` (the report committed before the check was reported); CI's own failure is in run 48913580586's lint job, eight reports named.

## Spec gaps not closed

- A run not started by the driver (a launcher calling `graph.build` itself) writes no `seeds-used.json`: its seeds are used in its registry only. An evidence folder never committed is not seen either. A report renamed or edited so it no longer names its case and clone is not taken for a driver's report.
- The eight live-run reports committed before this check (commits 231626b4 on 10 Dec; e45b89d8, 4ea331f2, ae635b37 and 743a0d67 on 11 Dec) have no record, and the check holds a report to the rule only from the earliest commit that added it, so it doesn't check them. What makes that safe is read from their own files, not checked by code: the four whose job ran (the third attempt's control and below-threshold, the fourth attempt's control and below-threshold) ran seeds 3, 4, 5, 6 and 7 (the job runs the project's `seeds`: the state's `seeds = [3, 4, 5, 6, 7]` and the judge's "over 5 seeds" in three of them; in the third attempt's below-threshold, whose proposer pre-registered seeds 1 to 8, the `evidence.json` holds results for seeds 3 to 7 only, and its gate said "The baseline accuracy is None for seeds 1, 2 and 8": 1, 2 and 8 never ran), and the toy's `examples/toy-experiment/experiments/verify.toml`, from which the live project is built, names them at line 13, `used_seeds = [0, 1, 2, 3, 4, 5, 6, 7]`, at 995264c and at the fourth attempt's template commit bd3b93d (the third attempt's, fe22390, had no `used_seeds` line, which the gate reads as every seed used). The other four ran no seed: the third attempt's leaky (verify launch failed), 11 Dec's control-attempt1 (verify doctor failed), 10 Dec's control-attempt2 (stalled at the implementer; its proposed seeds 20 to 26 never ran) and control-attempt1 (never started). A report committed before the check with a seed missing from `used_seeds` would pass the check all the same.
- The check trusts the settings path the record names; a wrong path fails as missing, never passes.
- The record reads the registry's `seeds` table, read-only and without the ledger key (the driver doesn't hold it): a row deleted from the table before the end would be missing from the record, while the signed row, with a key, still counts it as used for the gate.

## Decisions made while user away

- The settings path the record names is the template's toy (`examples/toy-experiment/experiments/verify.toml`), because the driver builds its project from that folder; the check reads the path the record names, so a project with its own driver writes its own.
- The check runs in the lint job, whose checkout now fetches the whole history; the base is the pull request's base, or the push's previous commit (none, when a push opens a branch: then the head alone).
- The change is left in progress, not archived, until steering's word on the report.

## 2026-12-12 — Claude Code (agentic-starter cloud session), steering's item 5b
- Done: tasks 1.1 to 2.3, test-first with three mutants.
- Next: 3.1 (the run before a push, the report), then 5d.
- Watch out: a live run's evidence folder committed to this repository now needs its seeds in the toy's `used_seeds` in the same commit.

## 2026-12-12 — Claude Code (agentic-starter cloud session), the report
- Done: the last task, pushed at 9b5f07e (CI run 48918771110 green on every job and step, attempt 1; 1392 collected in the run before the push); the report sent to steering with head and run.
- Next: steering's word on the report; the change stays in progress, not archived, until then.
- Watch out: nothing open from this push.
