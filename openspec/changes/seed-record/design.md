## Context

The job records the approved seeds as used in the registry (`seeds` table, and with a key a signed `seeds` row) before it runs them. The proposer gate, the human's question and the verifier's gate count those, beside `used_seeds` read with `git show` at the approved base. The driver (`live_run.main`) builds the project from the template's `examples/toy-experiment`, clones it, runs one case with a fresh state folder, and writes `report.json` and its other evidence into `<work>/evidence/`.

## Decisions

1. **What `seeds-used.json` holds.** `{"run_id", "base", "seeds", "label", "settings", "used_seeds_line"}`:
   - `seeds`: the seeds the registry in the run's state folder recorded for this run (read from the `seeds` table, sorted); the registry is the job's own record, so a run refused before the job used none.
   - `label`: the verifier's gate artifact's `label`; no gate artifact, or none in it, reads `exploratory` (the existing rule: missing is exploratory).
   - `base`: the commit the clone was made at, which the human's approval code binds.
   - `settings`: the path, from the template repository's root, of the `verify.toml` whose `used_seeds` must name the seeds: `examples/toy-experiment/experiments/verify.toml`, because the driver builds its project from that folder. The CI check reads this path; a project with its own driver writes its own path.
   - `used_seeds_line`: `used_seeds = [...]`, the base's list (read with `git show` at the base) with the run's seeds added, sorted; with no list at the base, the run's seeds alone.
2. **Where it is written.** By the driver, beside `report.json`; the record is read first, read-only, and never raises (what it can't read is its `problem`, which the CI check refuses), from the state folder and the clone, both the driver's own; nothing the gated agent writes is read (the registry is written by the job's code, the gate artifact by the gate).
3. **The line in the end text and report.** `report.json` gets `seeds_used`: `seeds [..] (<label>) are used only in this run's registry; they count as used elsewhere only once this line is committed to <settings>: used_seeds = [...]`, or `no seeds were used` when the list is empty; the driver prints it with the other end lines.
4. **The CI check.** `python scripts/seeds_used.py [--base REV]`: with `--base`, every commit in `REV..HEAD` that adds a file named `seeds-used.json` is checked at that commit (its `settings` and `used_seeds` read with `git show <commit>:<path>`); without it, and always, every `seeds-used.json` in HEAD's tree is checked at HEAD. The record must name the project's `experiments/verify.toml`. A problem names the evidence file, the commit, the seeds missing from `used_seeds` and the line to commit. It runs in the `lint` job, whose checkout fetches the whole history; the base is the pull request's base, or the push's previous commit.
5. **The gate reads only the approved base.** No gate reads `seeds-used.json`; a test puts one in the base's tree naming a seed and the gate still counts that seed fresh.

## Ends the record can't see

- A run not started by the driver writes no `seeds-used.json`: its seeds are in its registry only.
- An evidence folder never committed: the check sees only committed folders. One committed without its record is refused: a commit in the range that adds a driver's `report.json` with no `seeds-used.json` beside it fails, from the earliest commit that added the check on: a report committed before the check was in the history isn't held to it (the eight live-run reports committed on 10 and 11 Dec; the four whose job ran used seeds 3 to 7, which the toy's `used_seeds` names, and the other four ran no seed), and deleting and re-adding the check moves nothing.
- A `used_seeds` entry removed in a later commit: the check reads each adding commit and the head, so the head's tree catches a removal while the folder is there.

## Risks

- The check trusts the `settings` path the file names; a wrong path fails as missing, never passes.
