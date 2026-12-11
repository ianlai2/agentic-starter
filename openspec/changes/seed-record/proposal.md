## Why

A run's seeds are recorded as used in that run's registry only. The bounded live run gives each case a fresh state folder, so a second live run, or any run on another registry, sees those seeds as fresh, and could label a result confirmatory on seeds already spent. What carries across registries is `used_seeds` in the project's committed `experiments/verify.toml`, read at the approved base, and only a human's commit writes it. Today nothing connects a run's committed evidence to that list.

## What Changes

- **The end of a run writes `seeds-used.json`** into the driver's evidence folder, beside `report.json`: the run id, the approved base commit, the seeds the job recorded as used in the registry, the label the verifier's gate gave (missing: exploratory), the settings file whose `used_seeds` must name them, and the line that would make them used everywhere (`used_seeds = [...]`, the base's list with these seeds added). A run that used no seeds writes an empty list.
- **One line in the end text and the report** says that these seeds count as used in other registries only once that line is committed.
- **A CI check** (`scripts/seeds_used.py`) fails a commit that adds a run's evidence folder (a `seeds-used.json`) when the settings file it names, at that same commit, has a `used_seeds` list that leaves any of its seeds out. It checks every commit of a pull request that adds one, and the tree at the head. It fails closed on a `seeds-used.json` it can't read, a settings file that is missing, or one with no `used_seeds` list.
- **The gate is unchanged**: it reads `used_seeds` at the approved base and the registry, never an evidence folder.

## Out of scope

- Code committing to the trusted tree: a run never writes `used_seeds`; a human commits the line.
- Runs not started by the driver (a launcher calling `graph.build` directly): they record seeds in their registry and write no `seeds-used.json`; the design lists this as an end the record can't see.
- Any live run; any change to `graph/` or the pin.

## Impact

- `experiment_graph/live_run.py` (the end of a run), `scripts/seeds_used.py` (new), `.github/workflows/ci.yml` (one step), `tests/graph/test_live_run.py`, `tests/test_seeds_used.py` (new), `tests/mutants.toml`, AGENTS.md (one row), the experiment-graph spec.
