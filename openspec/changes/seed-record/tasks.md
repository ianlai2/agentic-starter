## 1. The record at the end of a run

- [x] 1.1 Tests first (red in `notes.md`): the rehearsal's confirmatory and control cases leave `seeds-used.json` with the run id, base, seeds, label, settings and line; a refused run leaves an empty list; the report and the printed end carry the one line. A mutant.
- [x] 1.2 `live_run`: write `seeds-used.json` and the report's `seeds_used` line.

## 2. The CI check

- [x] 2.1 Tests first: a commit adding a `seeds-used.json` whose seeds `used_seeds` leaves out fails, naming the seeds and the line; the same commit with them passes; a later fix doesn't excuse the adding commit under `--base`; unreadable file, missing settings and no list fail closed. A mutant.
- [x] 2.2 `scripts/seeds_used.py` and its step in CI's `lint` job (whole history); `test_ci_runs_the_seed_record_check`.
- [x] 2.3 The gate reads only the approved base: a `seeds-used.json` in the base's tree leaves its seeds fresh to the gate.

## 3. Records

- [x] 3.1 The experiment-graph spec, an AGENTS row, `notes.md`; the run before a push; one report with head and run.
- [x] 3.2 CI's merge checkout of a pull request (its lint job at 1e4a109): a merge leaves a report it brought from a parent that held the check to that parent's history; a test of CI's shape, red first, and a mutant.
- [x] 3.3 Codex's rows 2 and 8 of the review of 995264c..77fb5b5: the exemption follows the report's present content, not the path's first addition; the exempted runs' seeds read from their committed evidence; red first, a mutant each.
