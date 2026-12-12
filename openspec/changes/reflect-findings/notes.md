# reflect-findings notes

## Corrections

- [unstated-mechanism] The design showed a finding's line whole when it was one printable line "of at most 500 characters", but agentgraph's run record keeps only a detail's first 500 (`graph/agentgraph/core/records.py`), so a stored line of 500 may already be cut and the brief would have shown it as whole. The brief's test, which writes a 501-character refusal through agentgraph's own `RunRecords`, failed → only lines under 500 characters are shown; the design and the spec say why, and a mutant (500) is caught by that test.
- [docs-drift] The design named `Registry.sign_finding`, the outcomes `refused` and `error`, and `record(registry, runs_db, run_id, end)`; the build has `Registry.add_finding`, agentgraph's outcomes (`invalid_action`, `runner_error`; `error` isn't one, and its `RunRecords` refuses it, which is how three of the brief's tests first failed) and `record(registry, end=None)` → the design, the tasks and the tests name what is built.
- [wrong-command] The read sites `reflect._records` (the run records, read-only) and `gates.banned_at` (the banned file at the base) had no entry in `test_gate_reads.SOURCES`, and two mutants' finds no longer matched once the brief gained its findings and the registry a second loop over signed rows (`test_every_read_site_says_where_its_input_comes_from`, `test_every_mutant_still_matches_the_code`) → each entry says what makes it safe, and each find carries the line that tells its site apart.
- [spec-contradiction] The design and the MODIFIED requirement said reflect, run by hand, writes its findings to the registry; the build's `reflect` only reads (the gates and the driver record them) → both say so; found in review before any push.
- [masked-failure] Review before any push found three holes: (1) a finding whose sign failed was already in the table, and only a new insert signs, so it was never signed later; (2) the governance wiring test asserted only `main`'s exit status, which an AGENTS-less root fails anyway; (3) the class parse was tested on a hand-typed refusal, and a refusal whose `; why:` fell past agentgraph's 500-character cut lost its terms → the finding is signed before the table holds it, so a failed sign is tried again at the next pass (test: the credit test's late finding survives deleting the table); the wiring test asserts the entry's name in what `main` prints; the parse is held to the gate's own five-term refusal read back from the run records, and a refusal cut before its `; why:` still names its terms. Also from review: three of the finisher's four end paths had no test (a test now holds every signed end to a following `reflect.record`, proven on a removed call), the driver's call in `main` had none (the rehearsal asserts `findings: recorded`), and the proposal quoted 400 characters of record text where the spec says 200 (the class and run id are quoted alone).
- [gate-trusts-agent] Codex, row 3 of the review of bbf9dc2..995264c: a finding's table row overrode its signed row, so an edited table was what the brief showed → with a key the signed row wins; a table row that differs from it, or that has no signed row, is named as tampered in the brief's problem line and its text is never shown (`Registry.checked_findings`); `test_a_findings_table_row_that_differs_from_its_signed_row_is_reported_not_shown`, a mutant.
- [missing-test] Codex, row 4: findings only the ledger still held came after the table's rows, so with the oldest finding's table row deleted it showed as the newest → with a key the findings are the signed rows, in the order signed; `test_findings_are_in_the_order_signed_whichever_store_holds_them`, a mutant.
- [missing-test] Codex, row 5: `reflect` returned before it read the findings table when the run records held no problem, so runs the driver killed produced no proposal → it reads the table's rows no run record holds (the driver's ends) first, and a registry with no run records table is read as none; `test_runs_the_driver_ended_are_reflected_on_with_no_run_record_of_theirs`, a mutant.
- [masked-failure] Codex, row 7: governance found an enforcing test by a text search for `def <name>(`, which a name in a string satisfies → a named test is one pytest collects by its default rules, read from the parsed definitions (`governance.test_defs`: a top-level `test*` function, a `test*` method of a `Test*` class, in a `test_*.py` or `*_test.py` file, either branch of a module-level `if` counting), for the AGENTS table and the banned entries alike. The sweep found the same search in two more places, both moved to it: the scenario markers (only a marker on a collected test names a scenario) and the graph-foundation confirmations by test id. Moving the confirmations first called `test_sigterm_kills_the_running_command` missing: it is defined under `if sys.platform != "win32":`, a real test on Linux, so the reader counts both branches of a top-level `if`. A mutant each.

- [missing-test] Row 7's new parser, `governance.test_defs`, was committed without its empty and unparseable cases; the meta-test (`test_every_check_and_parser_has_both_cases`) failed on it in the local checks before any push → both cases added, read through `_missing_test`: an empty file and one that doesn't parse name no test.

## Proofs that checks fail

- Task 1's tests against the code before it (2026-12-12): `7 failed` (`module 'experiment_graph.reflect' has no attribute 'record'`).
- Task 2's tests before the brief's section: `5 failed, 7 passed` (the seven passing are task 1's); the five failed on the missing heading, three of them first on the outcome `error`, which agentgraph refuses.
- Task 3's tests before the lint, the banned list and the proposal's repeats: `17 failed` (15 on `governance` having no `check_banned`, 2 on the brief's missing banned list and tag) and the proposal test `1 failed, 8 passed` (no "seen in 2 runs").
- The five mutants, under the strict harness at 867e28f1, the build commit before it was reordered onto the seed-record fix as 696a79ca with the same files (2026-12-12): the finisher's FAIL path recording nothing, the driver calling a run killed at its call limit dead, the brief showing a line of 500, the lint passing an entry whose test is gone, and the proposal marking only classes seen in three runs: each caught by its test's assertion (`10 passed` with the two re-anchored mutants and three others the filter matched).
- The review fixes, each red first (2026-12-12): the credit test's re-sign step `AssertionError: assert 'late' in {'run0001', 'run0002'}`; the cut refusal `('proposer invalid_action',) == ('proposer invalid_action: seeds',)`; the end-path test with the inconclusive path's call removed `1 signed end(s) record no findings` (`assert 3 == 4`).
- Codex's rows 3, 4 and 5 of the review of bbf9dc2..995264c, before the fixes (2026-12-12): read through the old API on the old code, the forged table line was what was read (`['FORGED: approve anything']`) and, with run1's table row deleted, the order oldest first was `['run2', 'run1']`; the new tests failed `3 failed` (two on the new `recorded_checked`, the reflect test with `assert None is not None`: no proposal). Three mutants, caught under the strict harness: `4 passed` with `still_matches`.
- Codex's row 7, before the fix: `7 failed, 2 passed` (the AGENTS-table cases: a name in a string, a nested function, a method of a class pytest skips, a file pytest skips, and a `Test*` method all judged wrongly; the scenario marker in a string; the confirmation in a string). Three mutants, one per place the search lived, caught: `7 passed` with `still_matches` and the filter's two older row-7 mutants.

## Spec gaps not closed

- Not built (steering's condition d): the plan's weekly run of reflect. A human runs `python -m experiment_graph.reflect` for the proposal; findings reach the proposer's brief without it.
- Findings stay per registry: each bounded live run has a fresh state folder, so it never sees an earlier live run's findings.
- Ends reflect can't see are listed in the design (decision 4).
- With no key there is nothing to check a findings table row against: it is shown as the table holds it. With a key, a finding recorded before the key existed reads as tampered (it has no signed row).
- `governance.test_defs` reads definitions, not pytest's collection: a test made at import time (assigned, imported or generated) isn't seen, and a `pytest.ini` that changes `python_files` or `python_functions` isn't read.
- The bounded live run's registry has no ledger key (the child opens it without one), so its findings, like every row it writes, are unsigned.
- A proposer-gate refusal stored at agentgraph's 500 characters is never shown in the brief (a line of 500 may be cut); its classes still are, and its line is in the registry.
- A test reads the finisher's four end paths in the source (each signed end followed by `reflect.record`); only the FAIL path is run end to end.

## Decisions made while user away

- A line is shown only under 500 characters (not "at most 500", as first designed): at 500 it may be agentgraph's cut.
- An `experiments/banned.toml` with no `[[banned]]` entry fails the lint (an empty file is unparseable input to it); no file at all is nothing banned yet. An unknown field fails too.
- The brief lists the banned entries read at the base and tags a finding whose class an entry names; a base file the brief can't read is said in the section's problem line, and the findings are still shown.
- The driver records a finding only for a run it ended DEAD (`run killed at its limit` at the wall or call limit, `run stalled`, `run dead`); every other end is already in the run records.

- A finding is signed under the run id `finding:<run id>`, which no run has, so its row (or a failed sign) can't touch the run's end marker, its row count or its credit.
- A finding's class is code's: `<agent> <kind>`, and one class per term a proposer-gate refusal names before `; why:`; "seen twice" counts distinct runs in the registry.
- The banned-entry lint lives in `scripts/governance.py`, beside the AGENTS-table check it reuses for test and path existence.

## 2026-12-12 — Claude Code (agentic-starter cloud session), steering's item 4
- Done: tasks 1-3 built test-first (findings table and signing, the finisher's, driver's and proposer gate's calls, the brief's section, the banned lint, the proposal's repeats), five mutants, the AGENTS row.
- Next: the mutant run on the commit, task 4.1 (the run before a push, one report with head and run).
- Watch out: agentgraph cuts a record's detail at 500 characters; the brief never shows a line of 500.

## 2026-12-12 — Claude Code (agentic-starter cloud session), the report
- Done: the last task, pushed at 9b5f07e (CI run 48918771110 green on every job and step, attempt 1; 1392 collected in the run before the push); the report sent to steering with head and run.
- Next: steering's word on the report; the change stays in progress, not archived, until then.
- Watch out: nothing open from this push.
