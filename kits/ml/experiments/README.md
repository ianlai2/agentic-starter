# experiments/

Where experiment runs, configs and evidence live. Agents: read this before
running or reporting anything.

| Path | What it is | Committed? |
|---|---|---|
| `experiments/verify.toml` | Commands and settings for `python -m ml_checks.verify` | yes |
| `experiments/runs/<code_sha>/evidence.json` | The record of a verified run at commit `code_sha` | yes, on its own commit |
| `experiments/runs/<code_sha>/drive.json`, `seed-*.json` | Raw per-seed outputs from `drive` | optional |
| `openspec/changes/<id>/experiment.md` | The pre-registration: hypothesis, metric, baseline, threshold, seeds, compute budget | yes, before any tasks |

## Rules

- Pre-register before you build: `experiment.md` comes first, and the OpenSpec
  `ml-experiment` schema won't produce tasks without it.
- At least 5 seeds, none listed twice, and the baseline on the same seeds.
- A result exists only if it has an `evidence.json`. Verify with the
  `verify-experiment` skill.
- Evidence is tied to `code_sha`. Any code change afterwards means repeating
  the runs.
- Never edit evidence by hand.
