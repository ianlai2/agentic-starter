# toy-experiment notes

## Approvals

- Started on steering's instruction ("Start backlog item 2, `toy-experiment`, now"), stacked on `embed-graph`.

## Corrections

<!-- One line per correction: - [class] what happened → what fixed it. Classes: scripts/correction-classes.txt -->
- [prereg-order] `experiment.md` said the threshold was committed before any run, but 0.15 was chosen after seeing +0.354 on seeds 0–2, and the threshold, the pre-registration and the results landed in one commit; nothing caught it (steering batch-2 review, item 10) → `experiment.md` states the history; the confirmatory run uses fresh seeds 3–5 with the pre-registration committed first; `verify.toml` lists both files in `preregistration`, so `check-evidence` and the judge refuse code committed with them (the kit side is in graph-foundation 9.7)
- [masked-failure] The judge accepted seeds `[0]` ("over 1 seeds") and `[0, 0, 0]`, and read `evidence.json` directly without `check-evidence`, so hand-edited evidence passed (batch-2 items 9, 11) → at least 3 distinct seeds; the judge runs `check-evidence` and refuses on failure
- [missing-test] `test_threshold_is_preregistered_in_experiment_md` checked `"0.1" in "…0.15…"`, which can't fail for a wrong threshold (batch-2 item 12) → parses the stated threshold and compares floats, and checks the seeds too
- [missing-test] The by-hand run's numbers had no committed evidence behind them (batch-2 item 13) → the confirmatory run's evidence and the scratch project's commit log are in `evidence/`
- [masked-failure] Steering's batch 4/5: the judge had no metric direction, so a loss 0.4 higher than the baseline passed as a 0.4 gain → `threshold.toml` must declare `higher_is_better`, the judge refuses one that doesn't, and flips the sign once for a lower-is-better metric; `test_a_loss_that_got_worse_fails_the_judge`, `test_judge_fails_closed[no-direction|direction-not-a-bool]`.
- [config] Steering's batch 5, item 2: the toy's candidate knob and its evaluation (`test_size`) shared `configs/run.toml`, so nothing could protect the evaluation without freezing the candidate → split into `configs/model.toml` (tunable) and `configs/eval.toml` (protected), with `protected` in `verify.toml` listing `train.py`, `configs/eval.toml`, `data/` and `make_data.py`; `test_the_scoring_path_is_declared_protected`. The experiment graph enforces the list.
- [masked-failure] The judge counted a repeated seed once and needed only 3 distinct seeds, below what a paired sign-flip test needs to reach alpha 0.05 (PR 5's finding 6 and the user's seed amendment) → it refuses a seed listed more than once, naming it, and needs 5 distinct seeds. `tests/test_toy_experiment.py::test_judge_fails_closed[four-seeds]`, `[repeated-seed]`.
- [masked-failure] The notes said the run "used 5 fresh seeds, so the stricter judge gives the same verdict", beside committed evidence with seeds 3, 4 and 5, which today's judge refuses (codex round 2 on PR 2, item 2 of steering's brief) → `scripts/notes_evidence.py` recomputes every seed count and metric number in a run section from the evidence it names, and the batch-2 result is labelled exploratory; `tests/test_notes_evidence.py`, `tests/test_toy_experiment.py::test_the_committed_three_seed_result_is_not_a_pass`.
- [prereg-order] `experiment.md` kept "at least 3 distinct seeds" after the judge moved to 5, and seeds 6 and 7 were added after results on the listed seeds had been seen → the decision rule and the judge's header state 5, `experiment.md` says why results on the old rule or on seeds 6 and 7 are exploratory; `test_the_judge_and_the_preregistration_state_its_seed_rule`.
- [masked-failure] The judge counted a boolean metric as a number (`true` read as 1, a +0.5 gain), reported a `metrics` list as "no baseline", accepted a string of digits as five seeds, and crashed on a per-seed value that wasn't an object (codex round 2, found again by the item 1 sweep) → each is refused with its own message; `test_judge_fails_closed[boolean-metric]`, `[metrics-not-an-object]`, `[seed-block-not-an-object]`, `[seeds-a-string]`, `[boolean-seed]`.
- [prereg-order] Codex, next round, row 8 on PR 2: `experiments/verify.toml` called seeds 3 to 7 "fresh" while `experiment.md` says 6 and 7 were computed before it was committed (and 3 to 5 have run since) → the config's comment says none is fresh and a run on them is exploratory (`tests/test_toy_experiment.py::test_the_config_makes_no_seed_claim_the_preregistration_contradicts`).
- [masked-failure] Codex, next round, rows 2 and 3 on PR 2: the notes check failed a repo that compared nothing only when an `evidence/` folder sat beside the notes, and totalled comparisons across sections, so an evidence-backed section that compared nothing passed beside a good one → each evidence-backed section must compare a claim, and so must the repo (`tests/test_notes_evidence.py::test_notes_that_compare_nothing_fail_without_an_evidence_folder`, `tests/test_notes_evidence.py::test_a_run_section_with_evidence_that_compares_nothing_is_reported`).
- [masked-failure] Row 4 on PR 2: "committed evidence" was any file on disk, untracked or edited → evidence is read as committed at HEAD, and git must see no change in the work tree (`tests/test_notes_evidence.py::test_evidence_not_committed_or_changed_since_is_refused`).
- [masked-failure] Rows 5 and 6 on PR 2: seeds `[3, 3, 3, 3, 3]` let a note claim five seeds, and a per-seed value that is not an object raised `AttributeError` → repeated seeds and non-object entries are invalid evidence (`tests/test_notes_evidence.py::test_evidence_with_a_repeated_seed_is_refused`, `tests/test_notes_evidence.py::test_a_per_seed_value_that_is_not_an_object_is_refused`).

## Proofs that checks fail

- Lifecycle tests (1.1–2.2): written before the example existed; the first run gave `2 failed, 13 errors` (no `examples/toy-experiment/`). With the example, `15 passed in 29.76s`.
- The seeded mistakes are the proofs: `test_leaky_split_stops_drive` sees `drive` stop with `55 groups are in both train and test: ['p000', …]` and no evidence written; `test_weak_model_fails_the_judge` sees every `verify` step pass and the judge fail with the improvement below `min_improvement`; `test_threshold_moved_after_runs_is_refused` sees `check-evidence` list `threshold.toml`.
- Judge fails closed (1.3): `test_judge_fails_closed` feeds no baseline, a missing seed pair, a missing metric, unparseable and empty evidence, an empty threshold and a NaN threshold; each fails. A control case passes, so the cases fail for their own reason.
- README (1.4): with `launch` misspelt as `lunch` in the README, `test_readme_commands_match_the_lifecycle` failed (`1 failed`). Restored, it passes.

- Batch-2 review: the old judge printed `PASS … over 1 seeds` for seeds `[0]` and `PASS … over 3 seeds` for `[0, 0, 0]`. With the old judge, `test_judge_runs_check_evidence` (edited metrics: `PASS … +0.4567`) and `test_threshold_committed_with_the_code_is_refused` (`PASS … min_improvement 0.14`) failed. With `experiment.md` stating 0.1 instead of 0.15, the new `test_threshold_is_preregistered_in_experiment_md` fails (`[0.1] == [0.15]`); the old substring test passed it. All pass after.
- Direction, before the fix: `test_a_loss_that_got_worse_fails_the_judge` failed with `Failed: DID NOT RAISE CheckFailed` (candidate loss 0.9 against baseline 0.5 passed), and the two `fails_closed` direction cases passed a threshold with no `higher_is_better`.
- **Seed floor:** the new judge cases with the old `judge.py`: `2 failed` (`test_judge_fails_closed[four-seeds]`, `[repeated-seed]`).
- **Notes against the evidence** (10 Dec), on the notes as they stood at `06cac9e`: `test_the_repo_notes_match_their_committed_evidence` failed with 4 problems: the three run sections named no evidence, and the change's `evidence/` folder was compared with no claim. With only the `Evidence:` lines added, the check compared the batch-2 judge line (it matched) and reported the by-hand section: not labelled exploratory; "Evidence summary: candidate accuracy 0.771 ± 0.126, baseline 0.417 ± 0.126 (n = 3)" and "The run used 5 fresh seeds, so the stricter judge gives the same verdict on it" state numbers no committed evidence backs. The current judge on the committed evidence: `CheckFailed: evidence has seeds [3, 4, 5]: at least 5 distinct seeds are needed to judge`.
- **Judge types** (10 Dec), the new cases with the old `judge.py`: `7 failed, 12 passed` (`boolean-metric` passed with +1.0000 per seed, `metrics-not-an-object` said "no baseline", `seed-block-not-an-object` raised `AttributeError`, `seeds-a-string` and `boolean-seed` were not refused for their own reason; the seed-rule test found 3 in the judge's header and in `experiment.md`; the notes had no exploratory heading).
- **Codex next round, PR 2** (10 Dec), the new tests against the code before each fix: the seed-claim test failed on `seeds = [3, 4, 5, 6, 7]  # fresh: 0-2 were …`; the notes check returned `[]` for a repo whose only notes compared nothing and for a second evidence-backed section that compared nothing (`AssertionError: []`), loaded an untracked file, seeds `[3, 3, 3, 3, 3]` and a per-seed `0.9` as `Evidence(...)` (`5 failed, 15 passed`). After: `85 passed` with the empty-and-unparseable meta tests.

## First confirmatory run (batch-2, item 13), now exploratory

Evidence: `openspec/changes/toy-experiment/evidence/09a1b7065a11f07e0ce693a0a89b714b1b762255/evidence.json`

This run was made under the decision rule of the time, a 3-seed floor. The judge now has a 5-seed floor and refuses this evidence (its message is under Proofs), so the result is exploratory: it does not meet the pre-registered rule. No confirmatory result exists under the 5-seed rule; a new run on seeds never run before is the owner's call.

The pre-registration was committed on its own, then the sources, then adoption; seeds 3, 4 and 5 had never been run. Same isolated setup as the exploratory run below. Commit log of that project (`evidence/gitlog.txt`):

```
c205417 evidence at 09a1b7065a11f07e0ce693a0a89b714b1b762255
09a1b70 adopt agentic-starter
376bfe3 toy experiment sources
2d1ad02 pre-register the toy experiment
```

```
$ python -m ml_checks.verify check-evidence experiments/runs/09a1b706…/evidence.json
✓ evidence from 09a1b7065a11 is valid at HEAD
$ python judge.py experiments/runs/09a1b706…/evidence.json
PASS: mean paired improvement in accuracy over 3 seeds: +0.2750 (per seed +0.3125, +0.2125, +0.3000); min_improvement 0.15
```

The evidence and seed files are committed in `evidence/09a1b7065a11f07e0ce693a0a89b714b1b762255/`.

## Exploratory run (3.1), which set the bar

Evidence: none kept

This run was made before the threshold existed; it is why the bar is 0.15. Its evidence was not kept, so its numbers are a record of what was seen, not evidence.

## By-hand run (3.1), exploratory

Evidence: none kept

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

This run's evidence was not committed, so the output above is a record of what was seen. Nothing in the skill or README was wrong or confusing on this path.
- Corrected on 10 Dec: an earlier line here claimed more seeds than either run had, and that the stricter judge gives the same verdict. Both runs above used the seed count of their time (three each), which today's judge refuses. `experiment.md` now states the 5-seed rule and this history.

## Spec gaps not closed

- Codex, next round, row 1 on PR 2: `judge.py` runs from, and imports from, the tree the implementer writes, so a replaced judge can print PASS. Not fixed here: no caller of the toy judge is trusted until the gate is isolated, and the owner decided on 10 December that a gate not proven isolated is inconclusive.
- Row 7 on PR 2: the notes check doesn't know the judge's current seed rule, so a three-seed result headed "Confirmatory" passes it. The toy's own test pins the real heading (`tests/test_toy_experiment.py::test_the_committed_three_seed_result_is_not_a_pass`); making the checker read the judge's rule is open.

## Decisions made while user away

- Mistake switches are flags (`--split rows`, `--features noise`) rather than the `leak=rows`/`weak=1` in the first design draft, to match the kit's `verify.toml` template, which uses flags.
- `min_improvement = 0.15` was chosen after the exploratory run (+0.354 candidate, about −0.03 noise-only). Batch-2 review: that is not a pre-registration, so `experiment.md` now says so, and the result meant to count was the confirmatory run on fresh seeds 3–5 (+0.275). Since the judge needs 5 seeds, that result is exploratory too (10 Dec).
- Of steering's two options for item 10 (label it exploratory, or redo it properly), I did both: the history is stated, and the redo is the confirmatory run.
- The lifecycle test adopts once per module and copies the adopted repo per variant, to keep the module near 30 seconds. It runs on Windows too: CI fails on skipped tests.
- The judge prints ASCII `PASS:`/`FAIL:`, so it can't hit the cp1252 problem `verify` had on Windows.
- **The toy runs 5 seeds (3–7), not 3** (batch 5). `ml_checks.stats` (#5) can't reach p ≤ 0.05 with fewer than 5 seeds. I computed the paired differences for seeds 3–12 before choosing (default config: all positive; `C = 0.5`: all positive; noise features: mostly negative), so seeds 6 and 7 are not fresh, and `experiment.md` says so. The confirmatory run above is the 3-seed one; the 5-seed run is the lifecycle test's. **Needs the user's call:** whether to redo a confirmatory run on new fresh seeds.
- **`configs/run.toml` split into `model.toml` and `eval.toml`** (batch 5): the candidate tunes the model, the gate protects the evaluation.
- 2026-12-11, steering's freshness conditions: `experiments/verify.toml` marks every seed that has run in `used_seeds` (0 to 7). The toy has no fresh seeds, so every toy run is exploratory until it gets some: a project lists new seeds in `seeds` (and moves them to `used_seeds` once run). The experiment graph reads the list; the kit ignores it, so the committed evidence and its checks are unchanged.

## Handoffs

## 2026-12-09 — Claude Code (agentic-starter cloud session)
- Done: spec, tasks 1.1–3.1; example, judge, lifecycle tests, by-hand run.
- Next: 4.1: CI green on both OSes, review against the spec deltas, draft PR with base `embed-graph`.
- Watch out: `examples/` is type-checked by mypy (strict) via `files = ["."]`; keep the example typed.

## 2026-12-10 — Claude Code (agentic-starter cloud session)
- Done: item 2 of steering's brief, test-first: the notes-to-evidence check (`scripts/notes_evidence.py`, run by `tests/test_notes_evidence.py` in CI's test job on both OSes), the batch-2 result labelled exploratory, `experiment.md` and the judge's header on the 5-seed rule, and the judge refuses booleans and malformed blocks. Tasks 3.5 and 3.6.
- Next: item 3 of the brief (reward integrity, with the GPU allowance reserved before the job starts), on experiment-graph.
- Watch out: the check reads only run sections (a heading with the word "run") and the claim forms listed in its docstring; numbers in Decisions, PR bodies or READMEs are not checked. A confirmatory toy result under the 5-seed rule doesn't exist; running one is the owner's call.
