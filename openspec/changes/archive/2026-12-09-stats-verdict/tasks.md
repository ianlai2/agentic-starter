## 1. Statistics

- [x] 1.1 `paired_differences(evidence, metric)` and input validation. Tests first: `test_evidence_with_a_missing_baseline_seed` (scenario "Evidence with a missing baseline seed") and `test_differences_fail_closed` (empty, NaN, inf, bool, string, no baseline).
- [x] 1.2 `paired_permutation_test`: exact up to 16 differences, seeded Monte Carlo beyond. Tests first: `test_exact_p_values` (hand-computed small cases), `test_no_effect_false_positive_rate` (scenario "No effect"), `test_monte_carlo_matches_exact` (n = 16 forced to Monte Carlo is close to exact), and `test_same_seed_same_answer`.
- [x] 1.3 `paired_bootstrap_ci`. Tests first: `test_interval_coverage` (scenario "Interval coverage") and `test_bootstrap_rejects_bad_settings` (confidence outside (0, 1), resamples < 1).
- [x] 1.4 `verdict` and `assert_significant_improvement`. Tests first: `test_real_effect` (scenario "Real effect"), `test_too_few_seeds` (scenario "Too few seeds"), and `test_improvement_below_the_bar` (scenario "Improvement below the bar").

## 2. Kit integration

- [x] 2.1 Add `stats` to `CHECKS`, with fail-closed and empty-and-unparseable cases in the meta-tests. Test: `tests/kit/test_fail_closed.py::test_every_check_has_a_fail_closed_case` and `tests/test_empty_and_unparseable.py::test_every_check_and_parser_has_both_cases` pass with the module added.
- [x] 2.2 The `verify-experiment` skill and the kit README say when to use the stats check, and how many seeds it needs. Test: `tests/test_tooling.py` (still passes; the docs have no code).

## 3. Verification

- [x] 3.1 Full suite, lint, mypy, governance, `openspec validate --all`; CI green on both OSes; review against the spec deltas, recorded in the PR. (Review: a fresh same-vendor reviewer gave FAIL at `8bf432e` with one blocker, fixed, then PASS at `f2fabf8`. A cross-vendor review is still pending before merge.)

## 4. Steering's batch 5 (items 1 and 5)

- [x] 4.1 `verdict` is three-valued (`status`: pass, fail, inconclusive), counts only informative (non-zero) differences toward the seeds alpha needs, and keeps the oriented per-seed improvements. Tests: `test_insufficient_seeds_are_inconclusive_never_a_pass`, `test_zero_differences_do_not_count_as_seeds`, `test_the_verdict_keeps_the_oriented_per_seed_improvements`.
- [x] 4.2 The gate's judge and the toy judge call `stats.verdict` with the pre-registered bar, direction and `alpha` (default 0.05); the direction is applied once, in `stats`; `bind` compares alpha. Tests: `test_too_few_seeds_make_the_gate_inconclusive_never_a_pass`, `test_alpha_comes_from_the_preregistration`, `test_the_gate_refuses_a_loss_that_got_worse`, `test_the_committed_alpha_must_agree_with_the_approved_one`, `tests/test_toy_experiment.py::test_too_few_seeds_are_inconclusive_never_a_pass`, `test_a_loss_that_got_worse_fails_the_judge`.
- [x] 4.3 Steering's item 4, the codex rows on PR 5: the verdict, the check and the gate know the Monte Carlo floor and refuse an alpha the test cannot resolve; no overflow for a tiny alpha; `resamples` checked on every path; every `ml_checks` module with a public function registers `CHECKS` or says why not.
- [x] 4.4 Codex rows 1-3 on PR 5, round 3: the p floor is the test's own p for the differences' sizes (`test_a_difference_whose_flip_moves_the_sum_past_the_tie_counts`); differences whose sums overflow are refused (`test_finite_differences_whose_sum_overflows_are_refused`); meta-test discovery walks nested packages (`test_discovery_finds_a_module_in_a_nested_package`). Row 4 is under "Spec gaps not closed" in notes.md.
- [x] 4.5 Steering's item (4) after the fourth live attempt: the small-sample line names the non-zero differences the test needs, how many there are now, and that a zero difference adds none. Tests: `test_the_small_sample_sentence_counts_non_zero_differences_not_seeds`, `test_too_few_seeds`; mutant "the small-sample sentence asks for seeds, not non-zero differences".
- [x] 4.6 Steering on item (4)'s wording: the small-sample line says the pre-registered seed list was too small, N non-zero differences needed and M seen, the remedy a new pre-registration with a longer seed list fixed before any run, and seeds never added to a run after its differences are seen; the gate's judge refuses evidence with seeds beyond the approved ones. Tests: `test_the_small_sample_remedy_is_a_new_preregistration_never_added_seeds`, `test_the_small_sample_sentence_counts_non_zero_differences_not_seeds`, `tests/graph/test_gate_inputs.py::test_a_job_with_more_seeds_than_approved_is_refused`; mutants "the small-sample sentence tells the run to add seeds until enough differ" and "the judge takes evidence with seeds beyond the approved ones".
