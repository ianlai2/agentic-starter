"""ml_checks.stats: paired significance over seeds, on synthetic data with a known answer."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest

from ml_checks.errors import CheckFailed
from ml_checks.stats import (
    assert_significant_improvement,
    paired_bootstrap_ci,
    paired_differences,
    paired_permutation_test,
    verdict,
)


def _evidence(candidate: dict[str, float], baseline: dict[str, float]) -> dict[str, Any]:
    return {
        "seeds": [int(s) for s in candidate],
        "metrics": {"per_seed": {s: {"accuracy": v} for s, v in candidate.items()}},
        "baseline": {"per_seed": {s: {"accuracy": v} for s, v in baseline.items()}},
    }


# --- reading evidence --------------------------------------------------------------------


def test_paired_differences_from_evidence() -> None:
    ev = _evidence({"0": 0.8, "1": 0.7, "2": 0.9}, {"0": 0.5, "1": 0.6, "2": 0.5})
    assert paired_differences(ev, "accuracy") == pytest.approx([0.3, 0.1, 0.4])


@pytest.mark.proves("paired_differences")
@pytest.mark.scenario("Evidence with a missing baseline seed")
def test_evidence_with_a_missing_baseline_seed() -> None:
    ev = _evidence({"0": 0.8, "1": 0.7, "2": 0.9}, {"0": 0.5, "2": 0.5})
    with pytest.raises(CheckFailed, match="seed 1"):
        paired_differences(ev, "accuracy")


@pytest.mark.proves("paired_differences")
@pytest.mark.parametrize(
    ("evidence", "message"),
    [
        ({}, "no seeds"),
        (_evidence({"0": 0.8}, {}), "no baseline"),
        (_evidence({"0": float("nan"), "1": 0.5}, {"0": 0.5, "1": 0.5}), "not a finite number"),
        (_evidence({"0": float("inf"), "1": 0.5}, {"0": 0.5, "1": 0.5}), "not a finite number"),
        (_evidence({"0": True, "1": 0.5}, {"0": 0.5, "1": 0.5}), "not a finite number"),
        (_evidence({"0": "0.8", "1": 0.5}, {"0": 0.5, "1": 0.5}), "not a finite number"),  # type: ignore[dict-item]
        (_evidence({"0": 0.8, "1": 0.5}, {"0": 0.5, "1": 0.5}) | {"seeds": [0, 1, 7]}, "seed 7"),
        (
            _evidence({"0": 0.9, "1": 0.9, "2": 0.9}, {"0": 0.5, "1": 0.5, "2": 0.5})
            | {"seeds": [0, 1, 2, 0, 1, 2]},
            "listed more than once",
        ),
        (
            _evidence({"0": 0.9, "1": 0.9, "2": 0.9}, {"0": 0.5, "2": 0.5}) | {"seeds": [0, 2]},
            "not in the evidence's seeds",
        ),
        # Codex, PR 5 row 4: finite metrics whose difference is not finite.
        (_evidence({"0": 1e308, "1": 0.5}, {"0": -1e308, "1": 0.5}), "difference overflows"),
    ],
    ids=[
        "empty",
        "no baseline",
        "nan",
        "inf",
        "bool",
        "string",
        "seed without metrics",
        "repeated seeds",
        "unlisted seed",
        "difference overflows",
    ],
)
@pytest.mark.scenario("Finite metrics whose difference overflows")
def test_differences_fail_closed(evidence: dict[str, Any], message: str) -> None:
    with pytest.raises(CheckFailed, match=message):
        paired_differences(evidence, "accuracy")


@pytest.mark.proves("assert_significant_improvement")
@pytest.mark.parametrize(
    "diffs", [{1: -0.5, 2: -0.4, 3: -0.3, 4: -0.2, 5: -0.1}, "12345"], ids=["dict", "str"]
)
def test_differences_must_be_a_sequence_of_numbers(diffs: Any) -> None:
    """A dict would be judged on its keys (seed ids), not its negative differences."""
    with pytest.raises(CheckFailed, match="a sequence of numbers"):
        assert_significant_improvement(diffs, higher_is_better=True, min_improvement=0.05)


# --- the permutation test ----------------------------------------------------------------


def test_exact_p_values() -> None:
    # All 3 positive: only the identity sign pattern (of 8) is as extreme: p = 1/8.
    assert paired_permutation_test([0.1, 0.2, 0.3]) == pytest.approx(1 / 8)
    # [0.3, -0.1]: sums of the 4 sign patterns are 0.2, 0.4, -0.4, -0.2; >= 0.2: 2 of 4.
    assert paired_permutation_test([0.3, -0.1]) == pytest.approx(2 / 4)
    # All zero differences: every pattern ties, p = 1.
    assert paired_permutation_test([0.0, 0.0, 0.0]) == 1.0
    # 5 positive: 1/32, the smallest p 5 seeds can give.
    assert paired_permutation_test([0.1] * 5) == pytest.approx(1 / 32)


@pytest.mark.scenario("No effect")
def test_no_effect_false_positive_rate() -> None:
    rng = np.random.default_rng(1)
    hits = sum(
        paired_permutation_test(rng.normal(0.0, 0.05, size=8).tolist()) <= 0.05 for _ in range(400)
    )
    assert hits / 400 <= 0.08, hits


def test_monte_carlo_matches_exact() -> None:
    diffs = list(np.random.default_rng(2).normal(0.02, 0.05, size=16))
    exact = paired_permutation_test(diffs)
    sampled = paired_permutation_test(diffs, exact_up_to=0, resamples=20_000, seed=3)
    assert abs(sampled - exact) < 0.01, (exact, sampled)
    assert sampled > 0  # (k + 1) / (m + 1) is never 0


def test_same_seed_same_answer() -> None:
    diffs = list(np.random.default_rng(4).normal(0.02, 0.05, size=30))
    assert paired_permutation_test(diffs, seed=5) == paired_permutation_test(diffs, seed=5)
    assert paired_bootstrap_ci(diffs, seed=5) == paired_bootstrap_ci(diffs, seed=5)


# --- the bootstrap interval --------------------------------------------------------------


@pytest.mark.scenario("Interval coverage")
def test_interval_coverage() -> None:
    rng = np.random.default_rng(6)
    covered = 0
    for i in range(300):
        low, high = paired_bootstrap_ci(
            rng.normal(0.1, 0.05, size=20).tolist(), resamples=2000, seed=i
        )
        covered += low <= 0.1 <= high
    assert 0.88 <= covered / 300 <= 0.98, covered


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"confidence": 1.0}, "confidence"),
        ({"confidence": 0.0}, "confidence"),
        ({"confidence": math.nan}, "confidence"),
        ({"resamples": 0}, "resamples"),
    ],
)
def test_bootstrap_rejects_bad_settings(kwargs: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        paired_bootstrap_ci([0.1, 0.2, 0.3], **kwargs)


# --- the verdict -------------------------------------------------------------------------


@pytest.mark.scenario("Real effect")
def test_real_effect() -> None:
    diffs = list(np.random.default_rng(7).normal(0.1, 0.02, size=10))
    v = assert_significant_improvement(diffs, higher_is_better=True, min_improvement=0.05)
    assert v.passed and v.reasons == ()
    assert v.ci_low <= 0.1 <= v.ci_high
    assert v.p_value == pytest.approx(1 / 1024)
    assert v.n == 10


@pytest.mark.proves("assert_significant_improvement")
@pytest.mark.scenario("A lower-is-better metric that got worse")
def test_a_loss_that_got_worse_fails() -> None:
    """Steering batch 4: 10 seeds, candidate loss 0.9 against baseline 0.5, bar 0.15
    passed with p = 0.00098, because the verdict assumed higher is better."""
    rng = np.random.default_rng(3)
    cand, base = 0.9 + rng.normal(0, 0.01, 10), 0.5 + rng.normal(0, 0.01, 10)
    diffs = list(cand - base)
    v = verdict(diffs, min_improvement=0.15, higher_is_better=False)
    assert not v.passed and v.mean < 0, v
    with pytest.raises(CheckFailed):
        assert_significant_improvement(diffs, min_improvement=0.15, higher_is_better=False)
    better = verdict([-d for d in diffs], min_improvement=0.15, higher_is_better=False)
    assert better.passed and better.mean == pytest.approx(0.4, abs=0.02), better


def test_direction_is_applied_once_from_evidence_to_verdict() -> None:
    losses = {str(s): 0.3 for s in range(6)}
    ev = _evidence(losses, {str(s): 0.6 for s in range(6)})  # the candidate's loss is lower
    v = verdict(paired_differences(ev, "accuracy"), min_improvement=0.15, higher_is_better=False)
    assert v.passed and v.mean == pytest.approx(0.3), v


@pytest.mark.proves("verdict")
@pytest.mark.parametrize("direction", [None, "yes", 1])
def test_a_metric_without_a_declared_direction_is_refused(direction: Any) -> None:
    with pytest.raises(CheckFailed, match="higher_is_better"):
        verdict([0.3, 0.2, 0.4, 0.3, 0.35], min_improvement=0.1, higher_is_better=direction)
    with pytest.raises(CheckFailed, match="higher_is_better"):
        assert_significant_improvement(
            [0.3, 0.2, 0.4, 0.3, 0.35], min_improvement=0.1, higher_is_better=direction
        )


@pytest.mark.scenario("Zero differences in the small-sample sentence")
def test_the_small_sample_sentence_counts_non_zero_differences_not_seeds() -> None:
    """Steering's item (4) after the fourth live attempt: "Run at least 5 seeds with
    non-zero differences" read as five seeds, though six seeds with two zero differences
    still can't reach p <= 0.05. The sentence names the count the test needs, how many
    non-zero differences there are now, and that a zero difference adds none."""
    v = verdict([0.3, 0.0, 0.25, 0.0, 0.2, 0.35], higher_is_better=True, min_improvement=0.1)
    said = next(r for r in v.reasons if "too small to test" in r)
    assert "at least 5 non-zero differences are needed" in said, said
    assert "4 were seen in 6 seeds" in said, said
    assert "a seed whose difference is zero" in said, said
    assert "Run at least 5 seeds" not in said, said


@pytest.mark.scenario("The small-sample remedy is a new pre-registration")
def test_the_small_sample_remedy_is_a_new_preregistration_never_added_seeds() -> None:
    """Asking for seeds until enough differences are non-zero is optional stopping: seeds
    added once the differences are known, which a pre-registration is there to rule out.
    The sentence names the pre-registered seed list as too small, gives a new
    pre-registration with a longer seed list, fixed before any run, as the remedy, and
    says a run never takes seeds added after its differences are known."""
    v = verdict([0.3, 0.0, 0.25, 0.0, 0.2, 0.35], higher_is_better=True, min_improvement=0.1)
    said = next(r for r in v.reasons if "too small to test" in r)
    assert "the pre-registered seed list was too small for the test" in said, said
    assert "a new pre-registration with a longer seed list, fixed before any run" in said, said
    assert "seeds are never added to a run after its differences are seen" in said, said
    assert "run seeds until" not in said.lower(), said


@pytest.mark.scenario("The small-sample remedy says which seeds can confirm")
def test_the_small_sample_remedy_says_only_fresh_seeds_can_confirm() -> None:
    """A longer seed list that reuses seeds already run can only give an exploratory
    result: the gate's label is confirmatory only when every seed is fresh (not in
    `used_seeds`). The sentence says so, so the new pre-registration isn't written on
    the same seeds in the hope of a confirmed pass."""
    v = verdict([0.3, 0.0, 0.25, 0.0, 0.2, 0.35], higher_is_better=True, min_improvement=0.1)
    said = next(r for r in v.reasons if "too small to test" in r)
    assert "To report a confirmatory result, its seeds must be fresh (not in `used_seeds`)" in said
    assert "a result on reused seeds is exploratory" in said, said


def test_verdict_at_three_seeds_says_n_is_too_small_to_test() -> None:
    """With 3 seeds the smallest one-sided p is 1/8, so "not significant" would read as a
    finding. The verdict reports the effect size and interval, and says n is too small."""
    v = verdict([0.3, 0.2, 0.25], higher_is_better=True, min_improvement=0.15)
    assert not v.passed
    assert v.n == 3 and v.mean == pytest.approx(0.25) and v.ci_low > 0
    assert any("too small to test" in r and "at least 5" in r for r in v.reasons), v.reasons
    assert not any(r.startswith("not significant") for r in v.reasons), v.reasons


@pytest.mark.scenario("Insufficient seeds are inconclusive")
def test_insufficient_seeds_are_inconclusive_never_a_pass() -> None:
    """Steering's batch 5, item 5: too few seeds is "insufficient seeds", a third outcome
    that is never a pass; a substantive failure on few seeds is still a fail."""
    v = verdict([0.3, 0.2, 0.25], higher_is_better=True, min_improvement=0.15)
    assert v.status == "inconclusive" and not v.passed, v
    assert v.reasons[0].startswith("insufficient seeds"), v.reasons
    worse = verdict([0.01, 0.02, 0.03], higher_is_better=True, min_improvement=0.15)
    assert worse.status == "fail", worse
    good = verdict([0.3, 0.2, 0.25, 0.28, 0.31], higher_is_better=True, min_improvement=0.15)
    assert good.status == "pass" and good.passed, good


def test_zero_differences_do_not_count_as_seeds() -> None:
    """A zero difference flips to itself, so 6 seeds with 2 ties test like 4: the smallest
    p is 1/16 > 0.05, and that is insufficient seeds, not a significance finding."""
    v = verdict([0.3, 0.3, 0.3, 0.3, 0.0, 0.0], higher_is_better=True, min_improvement=0.1)
    assert v.status == "inconclusive", v
    assert "4 non-zero" in v.reasons[0], v.reasons
    tiny = verdict([0.3, 0.3, 0.3, 0.3, 1e-15, -1e-15], higher_is_better=True, min_improvement=0.1)
    assert tiny.status == "inconclusive" and "4 non-zero" in tiny.reasons[0], tiny
    with pytest.raises(CheckFailed, match="4 non-zero"):
        assert_significant_improvement(
            [0.3, 0.3, 0.3, 0.3, 0.0, 0.0], higher_is_better=True, min_improvement=0.1
        )


def test_the_verdict_keeps_the_oriented_per_seed_improvements() -> None:
    v = verdict([0.5, 0.4, 0.45, 0.42, 0.48], higher_is_better=False, min_improvement=0.0)
    assert v.per_seed == pytest.approx((-0.5, -0.4, -0.45, -0.42, -0.48)) and v.status == "fail"


@pytest.mark.proves("assert_significant_improvement")
@pytest.mark.scenario("Too few seeds")
def test_too_few_seeds() -> None:
    with pytest.raises(
        CheckFailed,
        match=r"3 seeds \(3 non-zero differences\) can.t reach p <= 0\.05.*at least 5 non-zero",
    ):
        assert_significant_improvement(
            [0.3, 0.35, 0.4], higher_is_better=True, min_improvement=0.05
        )


@pytest.mark.proves("assert_significant_improvement")
@pytest.mark.scenario("Improvement below the bar")
def test_improvement_below_the_bar() -> None:
    diffs = list(np.random.default_rng(8).normal(0.02, 0.002, size=10))
    v = verdict(diffs, higher_is_better=True, min_improvement=0.05)
    assert v.p_value <= 0.05 and v.ci_low > 0  # significant...
    assert not v.passed and len(v.reasons) == 1 and "min_improvement 0.05" in v.reasons[0]
    with pytest.raises(CheckFailed, match=r"min_improvement 0\.05"):
        assert_significant_improvement(diffs, higher_is_better=True, min_improvement=0.05)


@pytest.mark.proves("assert_significant_improvement")
def test_noise_is_not_significant() -> None:
    diffs = [0.08, -0.06, 0.09, -0.05, 0.07, -0.04, 0.1, -0.08]  # mean 0.01375, half negative
    with pytest.raises(CheckFailed, match="not significant") as err:
        assert_significant_improvement(diffs, higher_is_better=True, min_improvement=0.0)
    assert "interval" in str(err.value)


@pytest.mark.proves("assert_significant_improvement")
@pytest.mark.parametrize(
    ("diffs", "kwargs", "message"),
    [
        ([], {}, "no paired differences"),
        ([0.1], {}, "at least 2"),
        ([0.1, math.nan, 0.2, 0.1, 0.3], {}, "not finite"),
        ([0.1, 0.2, 0.2, 0.1, 0.3], {"alpha": 0.0}, "alpha"),
        ([0.1, 0.2, 0.2, 0.1, 0.3], {"min_improvement": math.nan}, "min_improvement"),
    ],
    ids=["empty", "one", "nan", "alpha", "nan bar"],
)
def test_verdict_fails_closed(diffs: list[float], kwargs: dict[str, Any], message: str) -> None:
    with pytest.raises((CheckFailed, ValueError), match=message):
        assert_significant_improvement(
            diffs, **{"min_improvement": 0.0, "higher_is_better": True, **kwargs}
        )


@pytest.mark.proves("paired_permutation_test")
def test_permutation_test_refuses_what_it_cannot_judge() -> None:
    with pytest.raises(CheckFailed, match="no paired differences"):
        paired_permutation_test([])
    with pytest.raises(CheckFailed, match="not finite"):
        paired_permutation_test([0.1, math.inf, 0.2])


@pytest.mark.proves("paired_bootstrap_ci")
def test_bootstrap_refuses_what_it_cannot_judge() -> None:
    with pytest.raises(CheckFailed, match="at least 2"):
        paired_bootstrap_ci([0.1])
    with pytest.raises(CheckFailed, match="not finite"):
        paired_bootstrap_ci([0.1, math.nan])


@pytest.mark.proves("verdict")
def test_verdict_refuses_what_it_cannot_judge() -> None:
    with pytest.raises(CheckFailed, match="no paired differences"):
        verdict([], higher_is_better=True, min_improvement=0.0)
    with pytest.raises(ValueError, match="alpha"):
        verdict([0.1, 0.2, 0.3, 0.1, 0.2], higher_is_better=True, min_improvement=0.0, alpha=1.5)


@pytest.mark.scenario("An alpha the test cannot resolve")
@pytest.mark.parametrize(("n", "alpha"), [(17, 1e-6), (20, 1e-6), (5, 1e-320), (20, 1e-5)])
def test_an_alpha_the_test_cannot_resolve_is_inconclusive(n: int, alpha: float) -> None:
    """Codex rows 1-2 on PR 5: beyond 16 seeds the test is Monte Carlo, whose smallest p
    is 1/20001; a tiny alpha must be judged, not overflow."""
    diffs = [0.1 + 0.01 * i for i in range(n)]
    v = verdict(diffs, min_improvement=0.0, higher_is_better=True, alpha=alpha)
    assert v.status == "inconclusive", v.reasons
    assert "cannot resolve" in v.reasons[0], v.reasons
    with pytest.raises(CheckFailed, match="cannot resolve"):
        assert_significant_improvement(
            diffs, min_improvement=0.0, higher_is_better=True, alpha=alpha
        )


def test_an_alpha_the_monte_carlo_test_reaches_still_passes() -> None:
    """Control: 20 strong seeds at alpha 0.001 (above 1/20001) are judged as before."""
    diffs = [0.1 + 0.01 * i for i in range(20)]
    v = verdict(diffs, min_improvement=0.0, higher_is_better=True, alpha=1e-3)
    assert v.status == "pass", v.reasons


@pytest.mark.parametrize("resamples", [0, -1, True, 2.5])
def test_the_permutation_test_refuses_bad_resamples_on_every_path(resamples: Any) -> None:
    """Codex row 4 on PR 5: resamples=0 was accepted on the exact path."""
    with pytest.raises(ValueError, match="resamples"):
        paired_permutation_test([0.1, 0.2, 0.3], resamples=resamples)
    with pytest.raises(ValueError, match="resamples"):
        paired_permutation_test([0.1] * 20, resamples=resamples)


def test_many_seeds_with_few_non_zero_differences_need_more_seeds_not_another_alpha() -> None:
    """20 seeds of which 17 differences are zero: the problem is the 3 non-zero ones."""
    diffs = [0.0] * 17 + [0.2, 0.3, 0.4]
    v = verdict(diffs, min_improvement=0.0, higher_is_better=True, alpha=0.05)
    assert v.status != "pass" and v.reasons[0].startswith("insufficient seeds"), v.reasons


@pytest.mark.scenario("A difference counts once its flip can move p")
def test_a_difference_whose_flip_moves_the_sum_past_the_tie_counts() -> None:
    """Codex row 1 on PR 5: a flip moves the sum by twice the difference, so five
    differences of 7e-13 (each flip moves it 1.4e-12, past the 1e-12 tie) give p = 1/32,
    and the seeds count; they are not "insufficient seeds"."""
    d = [7e-13] * 5
    assert paired_permutation_test(d) == pytest.approx(1 / 32)
    v = verdict(d, higher_is_better=True, min_improvement=0.0)
    assert not v.insufficient and v.status == "pass", v
    # Ten of 3e-13: no single flip passes the tie, but two flips do, so p = 11/1024. The
    # floor is the test's own p for these sizes, not a count of differences.
    ten = [3e-13] * 10
    assert paired_permutation_test(ten) == pytest.approx(11 / 1024)
    v = verdict(ten, higher_is_better=True, min_improvement=0.0)
    assert not v.insufficient and v.status == "pass", v


@pytest.mark.scenario("Differences too large to sum are refused")
@pytest.mark.parametrize("check", ["interval", "test", "verdict"])
def test_finite_differences_whose_sum_overflows_are_refused(check: str) -> None:
    """Codex row 2 on PR 5: [1e308] * 5 is finite, but its sum is not; the interval came
    back non-finite and the sign-flip sums could be inf - inf. Refused, never computed."""
    d = [1e308] * 5
    with pytest.raises(CheckFailed, match="too large"):
        if check == "interval":
            paired_bootstrap_ci(d)
        elif check == "test":
            paired_permutation_test([1e308, -1e308, 1e308, 1e308, 1e308])
        else:
            verdict(d, higher_is_better=True, min_improvement=0.0)
