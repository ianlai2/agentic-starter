"""Train/test leakage checks. Needs numpy and pandas only.

Can't detect (a pass is not proof of no leakage):
* statistics computed by hand outside a ``.fit`` call, e.g. ``X.mean()`` on all data
* arrays with no row ids, unless you pass ``ids=`` to the guarded ``fit``
* feature engineering that uses labels or future data; the temporal and group
  checks cover part of this, not all
* leakage upstream of the estimator you wrapped (e.g. an unwrapped pipeline step)
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import numpy as np
import pandas as pd

from ml_checks.errors import CheckFailed

CHECKS = (
    "assert_no_row_overlap",
    "assert_no_group_overlap",
    "assert_temporal_order",
    "fit_guard",
    "assert_fit_excludes",
)
_SHOW = 10


def _preview(values: Iterable[Any]) -> str:
    items = sorted(values, key=repr)
    shown = ", ".join(repr(v) for v in items[:_SHOW])
    more = f" … and {len(items) - _SHOW} more" if len(items) > _SHOW else ""
    return f"[{shown}{more}]"


def assert_no_row_overlap(
    train: pd.DataFrame, test: pd.DataFrame, key: list[str] | None = None
) -> None:
    """Fail if a test row also appears in train: identical rows, or equal ``key`` columns."""
    cols = key or list(test.columns)
    merged = test[cols].merge(train[cols].drop_duplicates(), on=cols, how="inner")
    if len(merged):
        where = f"on key columns {cols}" if key else "as identical rows"
        keys = [tuple(r) if len(cols) > 1 else r[0] for r in merged.to_numpy().tolist()]
        raise CheckFailed(
            f"{len(merged)} test rows also appear in train {where}: {_preview(keys)}. "
            "Deduplicate before splitting, or split by the key."
        )


def assert_no_group_overlap(train_groups: Iterable[Any], test_groups: Iterable[Any]) -> None:
    """Fail if any group id (patient, user, session…) is in both train and test."""
    overlap = set(pd.Series(list(train_groups)).unique().tolist()) & set(
        pd.Series(list(test_groups)).unique().tolist()
    )
    if overlap:
        raise CheckFailed(
            f"{len(overlap)} groups are in both train and test: {_preview(overlap)}. "
            "Use a grouped split (e.g. sklearn GroupKFold / GroupShuffleSplit)."
        )


def assert_temporal_order(
    train_times: Iterable[Any], test_times: Iterable[Any], gap: Any = None
) -> None:
    """Fail if any train row is at or after the earliest test time (minus ``gap``)."""
    train = pd.Series(list(train_times))
    test = pd.Series(list(test_times))
    earliest = test.min()
    late = train[train >= earliest]
    if len(late):
        raise CheckFailed(
            f"{len(late)} train rows are at or after the earliest test time {earliest!r} "
            f"(latest train time {train.max()!r}). Split by time instead of shuffling."
        )
    if gap is not None and train.max() > earliest - gap:
        raise CheckFailed(
            f"train ends at {train.max()!r}, within the required gap {gap!r} of the earliest "
            f"test time {earliest!r}. Drop the train rows inside the gap."
        )


def _row_ids(X: Any, ids: Iterable[Any] | None) -> set[Any]:
    if ids is not None:
        return set(np.asarray(list(ids)).tolist())
    index = getattr(X, "index", None)
    if index is None:
        raise ValueError(
            "fit_guard can't see row ids for this input (no pandas index). "
            "pass ids= with the row ids of X, or fit on a DataFrame."
        )
    return set(index.tolist())


class GuardedEstimator:
    """Wraps an estimator; records the row ids of its latest fit. Other attributes pass through."""

    def __init__(self, estimator: Any, test_ids: Iterable[Any], raise_on_fit: bool = True):
        self._estimator = estimator
        self._test_ids = set(np.asarray(list(test_ids)).tolist())
        self._raise_on_fit = raise_on_fit
        self.fitted_ids: set[Any] = set()

    def _record(self, X: Any, ids: Iterable[Any] | None) -> None:
        # A refit replaces the estimator's state, so only the latest fit counts.
        self.fitted_ids = _row_ids(X, ids)
        if self._raise_on_fit:
            _check_excludes(self.fitted_ids, self._test_ids, type(self._estimator).__name__)

    def fit(self, X: Any, y: Any = None, *, ids: Iterable[Any] | None = None, **kw: Any) -> Any:
        self._record(X, ids)
        self._estimator.fit(X, y, **kw)
        return self

    def fit_transform(
        self, X: Any, y: Any = None, *, ids: Iterable[Any] | None = None, **kw: Any
    ) -> Any:
        self._record(X, ids)
        return self._estimator.fit_transform(X, y, **kw)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._estimator, name)


def _check_excludes(fitted: set[Any], test_ids: set[Any], what: str) -> None:
    overlap = fitted & test_ids
    if overlap:
        raise CheckFailed(
            f"{what} was fitted on {len(overlap)} test rows: {_preview(overlap)}. "
            "Split first, then fit preprocessing on the train rows only."
        )


def fit_guard(
    estimator: Any, test_ids: Iterable[Any], *, raise_on_fit: bool = True
) -> GuardedEstimator:
    """Wrap anything with ``.fit``/``.fit_transform`` and fail if it is fitted on test rows."""
    return GuardedEstimator(estimator, test_ids, raise_on_fit)


def assert_fit_excludes(guarded: GuardedEstimator, test_ids: Iterable[Any]) -> None:
    """After the fact: fail if the guarded estimator's latest fit used any of ``test_ids``."""
    _check_excludes(
        guarded.fitted_ids,
        set(np.asarray(list(test_ids)).tolist()),
        type(guarded._estimator).__name__,
    )
