"""Paired significance over seeds: is the candidate better than its baseline, beyond noise?

Needs numpy only. Every helper works on the paired differences candidate - baseline,
one per seed, as ``verify`` evidence records them (``paired_differences``).

- ``paired_permutation_test``: one-sided sign-flip test. Under "no effect" each
  difference is as likely negative as positive, so flipping signs gives the null
  distribution of their sum. Exact (all 2ⁿ patterns) up to ``exact_up_to`` seeds,
  seeded Monte Carlo with a (k + 1) / (m + 1) p-value beyond.
- ``paired_bootstrap_ci``: seeded percentile bootstrap interval for the mean.
- ``verdict`` / ``assert_significant_improvement``: pass only if the mean meets the
  pre-registered ``min_improvement``, the interval excludes 0, and p <= alpha. A verdict's
  ``status`` is ``pass``, ``fail`` or ``inconclusive``: too few seeds to reach alpha
  ("insufficient seeds") is inconclusive, never a pass, unless something else already
  fails it.

Can't detect: a baseline that is itself wrong or weak; effects that only show on
data the seeds don't vary; several experiments tested at once (no correction for
multiple comparisons). With n non-zero differences the exact test's smallest p is 2⁻ⁿ
(a zero difference flips to itself), so too few of them is "insufficient seeds".
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from ml_checks.errors import CheckFailed

CHECKS = (
    "assert_significant_improvement",
    "verdict",
    "paired_differences",
    "paired_permutation_test",
    "paired_bootstrap_ci",
)

EXACT_UP_TO = 16  # 2**16 = 65,536 sign patterns
PERMUTATION_RESAMPLES = 20_000  # beyond EXACT_UP_TO; its smallest p is 1 / 20,001


@dataclass(frozen=True)
class Verdict:
    n: int
    mean: float
    ci_low: float
    ci_high: float
    p_value: float
    min_improvement: float
    alpha: float
    confidence: float
    reasons: tuple[str, ...]  # empty when it passed
    higher_is_better: bool = True  # the metric's direction; mean and interval are improvements
    per_seed: tuple[float, ...] = ()  # the improvements, oriented by the direction
    insufficient: bool = False  # too few non-zero differences to reach alpha

    @property
    def passed(self) -> bool:
        return not self.reasons

    @property
    def status(self) -> str:
        """pass, fail or inconclusive. Insufficient seeds alone is inconclusive; any other
        reason (below the bar, an interval that includes 0, p > alpha) is a fail."""
        if not self.reasons:
            return "pass"
        return "inconclusive" if self.insufficient and len(self.reasons) == 1 else "fail"

    def summary(self) -> str:
        return (
            f"mean paired improvement {self.mean:+.4f} over {self.n} seeds, "
            f"{self.confidence:.0%} interval [{self.ci_low:+.4f}, {self.ci_high:+.4f}], "
            f"one-sided p = {self.p_value:.4f}"
        )


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, np.number)):
        return None
    out = float(value)
    return out if math.isfinite(out) else None


def paired_differences(evidence: Mapping[str, Any], metric: str) -> list[float]:
    """Candidate - baseline for `metric`, per seed, from `verify` evidence; fails closed."""
    seeds = [str(s) for s in evidence.get("seeds") or []]
    if not seeds:
        raise CheckFailed("paired_differences: the evidence lists no seeds")
    candidate = (evidence.get("metrics") or {}).get("per_seed") or {}
    baseline = (evidence.get("baseline") or {}).get("per_seed") or {}
    if not baseline:
        raise CheckFailed("paired_differences: the evidence has no baseline to compare with")
    repeated = sorted({s for s in seeds if seeds.count(s) > 1})
    if repeated:
        raise CheckFailed(
            f"paired_differences: seed(s) {repeated} listed more than once: each seed is one"
            " pair, so a repeat would count it twice and make p too small"
        )
    unlisted = sorted((set(candidate) | set(baseline)) - set(seeds))
    if unlisted:
        raise CheckFailed(
            f"paired_differences: seed(s) {unlisted} have results but are not in the evidence's"
            " seeds: run check-evidence first"
        )
    diffs = []
    for seed in seeds:
        for side, runs in (("candidate", candidate), ("baseline", baseline)):
            if metric not in (runs.get(seed) or {}):
                raise CheckFailed(f"paired_differences: seed {seed}: the {side} has no {metric!r}")
        a, b = candidate[seed][metric], baseline[seed][metric]
        fa, fb = _number(a), _number(b)
        if fa is None or fb is None:
            raise CheckFailed(
                f"paired_differences: seed {seed}: {metric} is not a finite number ({a!r} vs {b!r})"
            )
        diff = fa - fb
        if not math.isfinite(diff):  # finite metrics, e.g. 1e308 and -1e308 (codex, PR 5 row 4)
            raise CheckFailed(
                f"paired_differences: seed {seed}: the {metric} difference overflows"
                f" ({a!r} - {b!r} is not a finite number): rescale the metric before judging it"
            )
        diffs.append(diff)
    return diffs


def _validated(diffs: Sequence[float]) -> np.ndarray:
    if isinstance(diffs, (Mapping, str, bytes)):
        raise CheckFailed(
            f"paired differences must be a sequence of numbers, not a {type(diffs).__name__}"
        )
    values = list(diffs)
    if not values:
        raise CheckFailed("no paired differences: nothing to judge")
    if any(_number(d) is None for d in values):
        raise CheckFailed(f"a paired difference is not finite or not a number: {values}")
    if len(values) < 2:
        raise CheckFailed("need paired differences from at least 2 seeds")
    d = np.asarray(values, dtype=float)
    # A bound on every sum either test forms (a sign-flip sum spans twice the sum of the
    # magnitudes, at most n times the largest), in Python floats so nothing overflows.
    largest = float(np.abs(d).max())
    if not math.isfinite(2.0 * len(d) * len(d) * largest):
        raise CheckFailed(
            f"paired differences too large to sum as floats (largest {largest:g}): rescale"
            " the metric before judging it"
        )
    return d


def paired_permutation_test(
    diffs: Sequence[float],
    *,
    exact_up_to: int = EXACT_UP_TO,
    resamples: int = PERMUTATION_RESAMPLES,
    seed: int = 0,
) -> float:
    """One-sided p-value that the mean difference is > 0, by sign flipping."""
    if isinstance(resamples, bool) or not isinstance(resamples, int) or resamples < 1:
        raise ValueError(f"resamples must be an integer of at least 1, not {resamples!r}")
    d = _validated(diffs)
    n = len(d)
    observed = d.sum()
    tie = 1e-12 * max(1.0, float(np.abs(d).sum()))  # float sums of equal patterns differ slightly
    if n <= exact_up_to:
        patterns = np.arange(2**n)[:, None] >> np.arange(n) & 1
        sums = (1 - 2 * patterns) @ d
        return float(np.mean(sums >= observed - tie))
    rng = np.random.default_rng(seed)
    signs = rng.choice(np.array([-1.0, 1.0]), size=(resamples, n))
    k = int(np.count_nonzero(signs @ d >= observed - tie))
    return (k + 1) / (resamples + 1)


def paired_bootstrap_ci(
    diffs: Sequence[float], *, confidence: float = 0.95, resamples: int = 10_000, seed: int = 0
) -> tuple[float, float]:
    """Percentile bootstrap interval for the mean paired difference."""
    if _number(confidence) is None or not 0 < confidence < 1:
        raise ValueError(f"confidence must be in (0, 1), not {confidence!r}")
    if isinstance(resamples, bool) or not isinstance(resamples, int) or resamples < 1:
        raise ValueError(f"resamples must be an integer of at least 1, not {resamples!r}")
    d = _validated(diffs)
    rng = np.random.default_rng(seed)
    means = d[rng.integers(0, len(d), size=(resamples, len(d)))].mean(axis=1)
    low, high = np.quantile(means, [(1 - confidence) / 2, (1 + confidence) / 2])
    return float(low), float(high)


def _check_settings(min_improvement: float, alpha: float) -> None:
    if _number(alpha) is None or not 0 < alpha < 1:
        raise ValueError(f"alpha must be in (0, 1), not {alpha!r}")
    if _number(min_improvement) is None:
        raise ValueError(f"min_improvement must be a finite number, not {min_improvement!r}")


def _oriented(diffs: Sequence[float], higher_is_better: Any) -> np.ndarray:
    """The paired differences as improvements: negated when lower is better.

    The one place the metric's direction is applied; refuses an undeclared direction.
    """
    if not isinstance(higher_is_better, bool):
        raise CheckFailed(
            f"declare the metric's direction: higher_is_better=True (accuracy, AUC) or False"
            f" (loss, error), not {higher_is_better!r}. Without it a worse loss reads as a gain"
        )
    d = _validated(diffs)
    return d if higher_is_better else -d


def _informative(d: np.ndarray) -> int:
    """Differences that can make p smaller: those whose flip, which moves the sum by twice
    the difference, gets past the permutation test's tie floor."""
    floor = 1e-12 * max(1.0, float(np.abs(d).sum()))
    return int(np.count_nonzero(2 * np.abs(d) > floor))  # a flip moves the sum by 2|d|


def _seeds_for(alpha: float) -> int:
    """The fewest non-zero differences whose exact test can reach alpha (2**-n <= alpha).
    Written as -log2(alpha): 1 / alpha overflows for a tiny alpha."""
    return math.ceil(-math.log2(alpha))


def _smallest_p(d: np.ndarray, seed: int) -> float:
    """The smallest p `paired_permutation_test` can give differences of these sizes: its
    p for them all in the candidate's favour. Every sign pattern of the same sizes has the
    same flip sums and a smaller observed sum, so none gets a smaller p; this takes the
    test's own path (exact, or Monte Carlo with `seed`) and its own tie floor."""
    return paired_permutation_test(np.abs(d).tolist(), seed=seed)


def _insufficient(d: np.ndarray, alpha: float, seed: int = 0) -> str | None:
    """The reason the differences can't reach alpha at all, or None. Measured with the
    test itself (`_smallest_p`), so a difference too small for its flip to get past the
    tie floor, a zero included, can't make p smaller."""
    nonzero = _informative(d)
    floor = _smallest_p(d, seed)
    if floor <= alpha:
        return None
    monte_carlo_floor = 1 / (PERMUTATION_RESAMPLES + 1)
    if alpha < 2.0**-EXACT_UP_TO or (len(d) > EXACT_UP_TO and alpha < monte_carlo_floor):
        return (
            f"the test cannot resolve alpha {alpha:g}: with {len(d)} seeds the smallest p it can"
            f" give is {floor:.3g} (exact up to {EXACT_UP_TO} seeds, 2**-n; beyond that Monte"
            f" Carlo with {PERMUTATION_RESAMPLES} resamples, 1/{PERMUTATION_RESAMPLES + 1}), so"
            " p says nothing here. Pre-register an alpha the test can reach; until then report"
            " the mean and interval"
        )
    return (
        f"insufficient seeds: {len(d)} seeds ({nonzero} non-zero differences) can't reach"
        f" p <= {alpha:g}, too small to test: the smallest p a sign-flip test can give is"
        f" {floor:.4f} > alpha {alpha:g}, so p says nothing here: the pre-registered seed list"
        f" was too small for the test, at least {_seeds_for(alpha)} non-zero differences are"
        f" needed and {nonzero} were seen in {len(d)} seeds (a seed whose difference is zero,"
        " or too small to move the test's sum, adds none). The remedy is a new"
        " pre-registration with a longer seed list, fixed before any run; seeds are never"
        " added to a run after its differences are seen. To report a confirmatory result, its"
        " seeds must be fresh (not in `used_seeds`): a result on reused seeds is exploratory."
        " Until then report the mean and interval"
    )


def verdict(
    diffs: Sequence[float],
    *,
    min_improvement: float,
    higher_is_better: bool | None = None,
    alpha: float = 0.05,
    confidence: float = 0.95,
    resamples: int = 10_000,
    seed: int = 0,
) -> Verdict:
    """Judge the paired differences (candidate - baseline, as `paired_differences` gives
    them); `reasons` names every condition that failed. `higher_is_better` must be given."""
    _check_settings(min_improvement, alpha)
    d = _oriented(diffs, higher_is_better)
    mean = float(d.mean())
    low, high = paired_bootstrap_ci(
        d.tolist(), confidence=confidence, resamples=resamples, seed=seed
    )
    p = paired_permutation_test(d.tolist(), seed=seed)  # PERMUTATION_RESAMPLES
    reasons = []
    if mean < min_improvement:
        reasons.append(
            f"mean improvement {mean:+.4f} is below the pre-registered "
            f"min_improvement {min_improvement:g}"
        )
    if low <= 0:
        reasons.append(f"the {confidence:.0%} interval [{low:+.4f}, {high:+.4f}] includes 0")
    insufficient = _insufficient(d, alpha, seed)
    if insufficient:
        reasons.insert(0, insufficient)
    elif p > alpha:
        reasons.append(f"not significant: one-sided p = {p:.4f} > alpha {alpha:g}")
    return Verdict(
        len(d),
        mean,
        low,
        high,
        p,
        float(min_improvement),
        alpha,
        confidence,
        tuple(reasons),
        bool(higher_is_better),
        tuple(float(x) for x in d),
        insufficient is not None,
    )


def assert_significant_improvement(
    diffs: Sequence[float],
    *,
    min_improvement: float,
    higher_is_better: bool | None = None,
    alpha: float = 0.05,
    confidence: float = 0.95,
    resamples: int = 10_000,
    seed: int = 0,
) -> Verdict:
    """Raise CheckFailed unless the improvement is large enough and beyond seed noise.

    Refuses before testing when the number of seeds can't reach `alpha` at all.
    """
    d = _oriented(diffs, higher_is_better)
    _check_settings(min_improvement, alpha)
    insufficient = _insufficient(d, alpha, seed)
    if insufficient:
        raise CheckFailed(insufficient)
    v = verdict(
        list(diffs),
        min_improvement=min_improvement,
        higher_is_better=higher_is_better,
        alpha=alpha,
        confidence=confidence,
        resamples=resamples,
        seed=seed,
    )
    if not v.passed:
        raise CheckFailed(f"{v.summary()}: " + "; ".join(v.reasons))
    return v
