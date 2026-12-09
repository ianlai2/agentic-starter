# toy-experiment notes

## Approvals

- Started on steering's instruction ("Start backlog item 2, `toy-experiment`, now"), stacked on `embed-graph`.

## Corrections

<!-- One line per correction: - [class] what happened → what fixed it. Classes: scripts/correction-classes.txt -->

## Proofs that checks fail

- Lifecycle tests (1.1–2.2): written before the example existed; the first run gave `2 failed, 13 errors` (no `examples/toy-experiment/`). With the example, `15 passed in 29.76s`.
- The seeded mistakes are the proofs: `test_leaky_split_stops_drive` sees `drive` stop with `55 groups are in both train and test: ['p000', …]` and no evidence written; `test_weak_model_fails_the_judge` sees every `verify` step pass and the judge fail with the improvement below `min_improvement`; `test_threshold_moved_after_runs_is_refused` sees `check-evidence` list `threshold.toml`.
- Judge fails closed (1.3): `test_judge_fails_closed` feeds no baseline, a missing seed pair, a missing metric, unparseable and empty evidence, an empty threshold and a NaN threshold; each fails. A control case passes, so the cases fail for their own reason.
- README (1.4): with `launch` misspelt as `lunch` in the README, `test_readme_commands_match_the_lifecycle` failed (`1 failed`). Restored, it passes.

## By-hand run (3.1)

Followed the README and `skills/verify-experiment/SKILL.md` as a user would, in a scratch folder with no `PYTHONPATH`, the template's venv on `PATH`, and an isolated `HOME`:

```
$ git init -q -b main my-toy && cp -r examples/toy-experiment/. my-toy/ && cd my-toy
$ git add -A && git commit -qm "toy experiment sources"
$ bash …/agentic-starter/scripts/adopt.sh --with-graph .        # exits 0
$ git add -A && git commit -qm "adopt agentic-starter"
$ python -m ml_checks.verify doctor
✓ ready to verify
$ python -m ml_checks.verify launch
ml_checks from …/byhand/my-toy/ml_checks
smoke ok: {'accuracy': 0.625}
✓ smoke run passed
$ python -m ml_checks.verify drive
✓ runs recorded in experiments/runs/363001dff45a…/drive.json
$ python -m ml_checks.verify evidence
✓ evidence written to experiments/runs/363001dff45a…/evidence.json
$ python -m ml_checks.verify cleanup
✓ removed nothing
$ git add experiments/runs/363001dff45a… && git commit -qm "toy: evidence at 363001dff45a…"
$ python -m ml_checks.verify check-evidence experiments/runs/363001dff45a…/evidence.json
✓ evidence from 363001dff45a is valid at HEAD
$ python judge.py experiments/runs/363001dff45a…/evidence.json
PASS: mean paired improvement in accuracy over 3 seeds: +0.3542 (per seed +0.3250, +0.4500, +0.2875); min_improvement 0.15
```

Evidence summary: candidate accuracy 0.771 ± 0.126, baseline 0.417 ± 0.126 (n = 3); config `C = 1.0, max_iter = 200, test_size = 0.25`; numpy 2.5.5, pandas 3.1.2, scikit-learn 1.9.1, Python 3.12.3. Nothing in the skill or README was wrong or confusing on this path.

## Decisions made while user away

- Mistake switches are flags (`--split rows`, `--features noise`) rather than the `leak=rows`/`weak=1` in the first design draft, to match the kit's `verify.toml` template, which uses flags.
- `min_improvement = 0.15`. On the committed data the candidate's mean paired improvement is +0.354 and the noise-only model's is about −0.03, so both verdicts have a wide margin against version noise.
- The lifecycle test adopts once per module and copies the adopted repo per variant, to keep the module near 30 seconds. It runs on Windows too: CI fails on skipped tests.
- The judge prints ASCII `PASS:`/`FAIL:`, so it can't hit the cp1252 problem `verify` had on Windows.

## Handoffs

## 2026-12-09 — Claude Code (agentic-starter cloud session)
- Done: spec, tasks 1.1–3.1; example, judge, lifecycle tests, by-hand run.
- Next: 4.1: CI green on both OSes, review against the spec deltas, draft PR with base `embed-graph`.
- Watch out: `examples/` is type-checked by mypy (strict) via `files = ["."]`; keep the example typed.
