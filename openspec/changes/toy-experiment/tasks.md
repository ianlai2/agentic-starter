## 1. Example sources

- [x] 1.1 `examples/toy-experiment/make_data.py` and the committed `data/patients.csv` (grouped rows, a patient-level signal, noise features). Test first: `tests/test_toy_experiment.py::test_data_is_reproducible` regenerates the CSV and compares it byte for byte.
- [x] 1.2 `train.py` (smoke, eval, baseline; `--split rows`, `--features noise` switches), `configs/run.toml`, `experiments/verify.toml`. Tests first: `test_clean_experiment_passes_end_to_end` (realistic use) and `test_leaky_split_stops_drive` (the mistake it catches).
- [x] 1.3 `experiment.md` (pre-registration), `threshold.toml` and `judge.py`. Tests first: `test_weak_model_fails_the_judge` (the mistake it catches) and `test_judge_fails_closed` (no baseline, a missing seed pair, unparseable evidence, an empty or missing threshold: each must fail).
- [x] 1.4 README with the exact commands. Test: `test_readme_commands_match_the_lifecycle` checks the README's verify steps, judge command and switches match the lifecycle test and `train.py`.

## 2. Lifecycle test

- [x] 2.1 `tests/test_toy_experiment.py` adopts once per module and copies the adopted repo for each variant. No `PYTHONPATH` in any subprocess; `test_adopted_kit_is_the_one_that_runs` asserts the import path is in the scratch repo.
- [x] 2.2 `test_threshold_moved_after_runs_is_refused`: a commit that lowers `min_improvement` after the evidence makes check-evidence fail and list `threshold.toml`.
- [x] 2.3 Runtime: the module stays under about 60 seconds on the Linux CI leg; it runs on Windows too, where a skip would fail CI.

## 3. By hand

- [x] 3.1 Follow `skills/verify-experiment/SKILL.md` step by step on a fresh scratch copy, as an agent would, and record the commands and output in `notes.md`. Anything confusing or wrong in the skill or README is fixed with a test and logged as a correction.

## 3b. Batch-2 review

- [x] 3.2 Pre-registration order (item 10): honest `experiment.md`, fresh seeds 3–5, `preregistration` in `verify.toml`, confirmatory run with evidence committed (item 13). Tests: `test_threshold_committed_with_the_code_is_refused`, `test_clean_experiment_passes_end_to_end` (pre-registration committed first).
- [x] 3.3 Judge: 5 distinct seeds, none repeated (item 9; floor raised from 3 by the user's seed amendment) and `check-evidence` inside the judge (item 11). Tests: `test_judge_fails_closed[four-seeds]`, `[repeated-seed]`, `test_judge_runs_check_evidence`, `test_judge_refuses_unparseable_evidence`.
- [x] 3.4 Threshold test compares floats (item 12): `test_threshold_is_preregistered_in_experiment_md`.
- [x] 3.5 Steering's brief, item 2 (codex round 2, PR 2): the judge refuses a boolean metric, a metric block that isn't an object and a seed list that isn't integers; the judge's header and `experiment.md` state the 5-seed rule. Tests: `test_judge_fails_closed[boolean-metric]` and the five cases after it, `test_the_judge_and_the_preregistration_state_its_seed_rule`.
- [x] 3.6 Notes match the evidence (the owner's request of 10 Dec): `scripts/notes_evidence.py`, and the batch-2 result labelled exploratory. Tests: `tests/test_notes_evidence.py`, `test_the_committed_three_seed_result_is_not_a_pass`.
- [x] 3.7 The seeds that have run are marked (`used_seeds` in `experiments/verify.toml`, steering's condition for freshness, 11 Dec): 0 to 7, so the toy has no fresh seed and every toy run is exploratory until it gets some. Test: `test_the_project_marks_every_seed_it_has_run_as_used`.

## 4. Verification

- [ ] 4.1 Full suite, lint, mypy, governance and `openspec validate --all` pass; CI green on both OSes; review against the spec deltas recorded in the PR.
