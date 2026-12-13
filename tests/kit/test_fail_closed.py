"""Checks fail closed: input a check can't judge is an error, never a silent pass.

Every public check needs a case in FAIL_CLOSED, or an entry in NOT_APPLICABLE
saying why it has no input it can't judge. The meta-test enforces this.
"""

from __future__ import annotations

import importlib
import math
from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd
import pytest
from sklearn.preprocessing import StandardScaler

from ml_checks.errors import CheckFailed
from ml_checks.leakage import (
    assert_fit_excludes,
    assert_no_group_overlap,
    assert_no_row_overlap,
    assert_temporal_order,
    fit_guard,
)
from ml_checks.regression import assert_deterministic, assert_golden_metric
from ml_checks.stats import (
    assert_significant_improvement,
    paired_bootstrap_ci,
    paired_differences,
    paired_permutation_test,
    verdict,
)

CHECK_MODULES = [
    "ml_checks.leakage",
    "ml_checks.schema",
    "ml_checks.shapes",
    "ml_checks.config",
    "ml_checks.regression",
    "ml_checks.stats",
]

NOT_APPLICABLE = {
    "assert_schema": "pandera validates every row it is given, including an empty frame",
    "shapecheck": "a decorator; every call is checked, there is no input it skips",
    "load_config": "pydantic rejects missing and unknown keys; there is no input it skips",
}

_PAIRED_NAN = {
    "seeds": [0, 1],
    "metrics": {"per_seed": {"0": {"accuracy": math.nan}, "1": {"accuracy": 0.7}}},
    "baseline": {"per_seed": {"0": {"accuracy": 0.5}, "1": {"accuracy": 0.5}}},
}
TRAIN = pd.DataFrame({"g": [1, 2, 3], "t": [1, 2, 3], "x": [0.1, 0.2, 0.3]})
EMPTY = TRAIN.iloc[:0]


def _never_fitted() -> None:
    assert_fit_excludes(fit_guard(StandardScaler(), [10]), [10])


def _fit_predict_on_test_rows() -> None:
    class Clusterer:
        def fit_predict(self, X: Any, y: Any = None) -> Any:
            return np.zeros(len(X))

    fit_guard(Clusterer(), [2]).fit_predict(TRAIN, ids=TRAIN.index)


def _partial_fit_accumulates() -> None:
    class Online:
        def partial_fit(self, X: Any, y: Any = None) -> Any:
            return self

    guarded = fit_guard(Online(), [2], raise_on_fit=False)
    guarded.partial_fit(TRAIN.iloc[2:], ids=TRAIN.index[2:])
    # The later batch is clean; the test row is still learned.
    guarded.partial_fit(TRAIN.iloc[1:2], ids=TRAIN.index[1:2])
    assert_fit_excludes(guarded, [2])


def _fit_resample_on_test_rows() -> None:
    class Sampler:
        def fit_resample(self, X: Any, y: Any = None) -> Any:
            return X, y

    fit_guard(Sampler(), [0]).fit_resample(TRAIN, ids=TRAIN.index)


FAIL_CLOSED: dict[str, list[tuple[str, Callable[[], Any]]]] = {
    "assert_golden_metric": [
        ("NaN metric", lambda: assert_golden_metric(math.nan, 0.9, 0.01)),
        (
            "NaN metric, two-sided",
            lambda: assert_golden_metric(math.nan, 0.9, 0.01, two_sided=True),
        ),
        (
            "infinite loss",
            lambda: assert_golden_metric(math.inf, 0.3, 0.01, higher_is_better=False),
        ),
        ("NaN golden", lambda: assert_golden_metric(0.9, math.nan, 0.01)),
        ("NaN tolerance", lambda: assert_golden_metric(0.5, 0.9, math.nan)),
    ],
    "assert_deterministic": [
        ("one run compares nothing", lambda: assert_deterministic(lambda s: s, 0, runs=1)),
    ],
    "assert_no_row_overlap": [
        ("empty test set", lambda: assert_no_row_overlap(TRAIN, EMPTY)),
    ],
    "assert_no_group_overlap": [
        ("empty test set", lambda: assert_no_group_overlap([1, 2], [])),
        ("missing group id", lambda: assert_no_group_overlap([1, None], [3])),
        ("NaN group id", lambda: assert_no_group_overlap([1, 2], [math.nan])),
    ],
    "assert_temporal_order": [
        ("empty test set", lambda: assert_temporal_order([1, 2], [])),
        ("missing train time", lambda: assert_temporal_order([1, None], [5])),
        ("missing test time", lambda: assert_temporal_order([1, 2], [math.nan, 5])),
    ],
    "fit_guard": [
        ("fit_predict on test rows", _fit_predict_on_test_rows),
        ("partial_fit batches accumulate", _partial_fit_accumulates),
        ("fit_resample on test rows", _fit_resample_on_test_rows),
    ],
    "assert_fit_excludes": [
        ("never fitted", _never_fitted),
    ],
    "assert_significant_improvement": [
        (
            "NaN difference",
            lambda: assert_significant_improvement(
                [0.1, math.nan] * 3, higher_is_better=True, min_improvement=0
            ),
        ),
        (
            "too few seeds to reach alpha",
            lambda: assert_significant_improvement(
                [0.5] * 3, higher_is_better=True, min_improvement=0
            ),
        ),
    ],
    "verdict": [("no differences", lambda: verdict([], higher_is_better=True, min_improvement=0))],
    "paired_differences": [
        ("NaN metric", lambda: paired_differences(_PAIRED_NAN, "accuracy")),
        ("no baseline", lambda: paired_differences({"seeds": [0], "metrics": {}}, "accuracy")),
    ],
    "paired_permutation_test": [
        ("infinite difference", lambda: paired_permutation_test([0.1, math.inf]))
    ],
    "paired_bootstrap_ci": [("one seed", lambda: paired_bootstrap_ci([0.1]))],
}

CASES = [(check, label, call) for check, cases in FAIL_CLOSED.items() for label, call in cases]


@pytest.mark.parametrize(("check", "label", "call"), CASES, ids=[f"{c}:{x}" for c, x, _ in CASES])
@pytest.mark.scenario("Diverged run")
@pytest.mark.scenario("Guard never used")
def test_fail_closed(check: str, label: str, call: Callable[[], Any]) -> None:
    with pytest.raises(CheckFailed):
        call()


def _uncovered(checks: list[str]) -> list[str]:
    return [c for c in checks if c not in FAIL_CLOSED and c not in NOT_APPLICABLE]


def test_meta_reports_a_check_with_no_fail_closed_case() -> None:
    assert _uncovered(["assert_new_thing", "fit_guard"]) == ["assert_new_thing"]


def test_every_check_has_a_fail_closed_case() -> None:
    checks = [name for module in CHECK_MODULES for name in importlib.import_module(module).CHECKS]
    missing = _uncovered(checks)
    assert missing == [], (
        f"checks with no fail-closed case: {missing}. Add the input each can't judge "
        "(NaN, empty, never fitted…) to FAIL_CLOSED in tests/kit/test_fail_closed.py, "
        "or a reason to NOT_APPLICABLE."
    )
    stale = sorted(set(FAIL_CLOSED) - set(checks))
    assert stale == [], f"FAIL_CLOSED names checks that don't exist: {stale}"
