"""Train/test leakage checks. Needs numpy and pandas only.

Can't detect (a pass is not proof of no leakage):
* statistics computed by hand outside a ``.fit`` call, e.g. ``X.mean()`` on all data
* arrays with no row ids, unless you pass ``ids=`` to the guarded ``fit``
* feature engineering that uses labels or future data; the temporal and group
  checks cover part of this, not all
* leakage upstream of the estimator you wrapped (e.g. an unwrapped pipeline step)
* fitting methods other than ``fit``, ``fit_transform``, ``fit_predict``,
  ``fit_resample`` and ``partial_fit``
* group ids that are equal in meaning but not in value, e.g. ``"1"`` and ``1``
* rows renumbered by ``reset_index`` and then sliced (``RangeIndex(5, 75)``):
  the labels no longer name the original rows. A fresh 0..n-1 numbering, shuffled
  or not, is refused; pass ``ids=`` with the original row ids whenever you reset

Fails closed: an empty test set, a missing group id or time, and an estimator
that was never fitted are errors, not passes.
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


def _require_test_rows(n: int, what: str) -> None:
    if n == 0:
        raise CheckFailed(
            f"{what}: the test set is empty, so there is nothing to check. "
            "Pass the real test split."
        )


def _require_train_rows(n: int, what: str) -> None:
    if n == 0:
        raise CheckFailed(
            f"{what}: the train set is empty, so the check would pass on nothing. "
            "Pass the real train split (did a filter drop every row?)."
        )


def _require_present(values: pd.Series, what: str) -> None:
    missing = int(values.isna().sum())
    if missing:
        raise CheckFailed(
            f"{what}: {missing} values are missing (None/NaN/NaT), and missing values never "
            "match each other, so overlap can't be ruled out. Fill or drop them first."
        )


def assert_no_row_overlap(
    train: pd.DataFrame, test: pd.DataFrame, key: list[str] | None = None
) -> None:
    """Fail if a test row also appears in train: identical rows, or equal ``key`` columns."""
    _require_test_rows(len(test), "assert_no_row_overlap")
    _require_train_rows(len(train), "assert_no_row_overlap")
    cols = key or list(test.columns)
    missing = [c for c in cols if c not in train.columns or c not in test.columns]
    if missing:
        raise CheckFailed(
            f"assert_no_row_overlap: key columns {missing} are not in both frames, so rows "
            "can't be compared. Check the column names"
        )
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
    train = pd.Series(list(train_groups), dtype=object)
    test = pd.Series(list(test_groups), dtype=object)
    _require_test_rows(len(test), "assert_no_group_overlap")
    _require_train_rows(len(train), "assert_no_group_overlap")
    _require_present(train, "train group ids")
    _require_present(test, "test group ids")
    overlap = set(train.unique().tolist()) & set(test.unique().tolist())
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
    _require_test_rows(len(test), "assert_temporal_order")
    _require_train_rows(len(train), "assert_temporal_order")
    _require_present(train, "train times")
    _require_present(test, "test times")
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


def _fresh_range(X: Any) -> bool:
    """True if X's index holds exactly 0..n-1, in any order, as after ``reset_index(drop=True)``
    (and then perhaps a shuffle)."""
    index = getattr(X, "index", None)
    if not isinstance(index, pd.Index) or len(index) == 0:
        return False
    if isinstance(index, pd.RangeIndex):
        return index.start == 0 and index.step == 1
    if index.dtype.kind not in "iu" or not index.is_unique:
        return False
    return bool(index.min() == 0 and index.max() == len(index) - 1)


_RESET_HINT = (
    "X has a fresh 0..n-1 index, so its labels may not be the original row ids "
    "(e.g. after reset_index(drop=True)). pass ids= with the original row ids"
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
    """Wraps an estimator and records the row ids it learns from. Other attributes pass through.

    ``fit``, ``fit_transform``, ``fit_predict`` and ``fit_resample`` replace the
    estimator's state, so only the latest of them counts. ``partial_fit`` adds
    to it, so its ids accumulate until the next full fit.
    """

    def __init__(self, estimator: Any, test_ids: Iterable[Any], raise_on_fit: bool = True):
        self._estimator = estimator
        self._test_ids = set(np.asarray(list(test_ids)).tolist())
        _require_test_rows(len(self._test_ids), "fit_guard")
        self._raise_on_fit = raise_on_fit
        self.fitted_ids: set[Any] = set()
        self.fitted = False

    def _record(self, X: Any, ids: Iterable[Any] | None, *, accumulate: bool = False) -> None:
        seen = _row_ids(X, ids)
        self.fitted_ids = self.fitted_ids | seen if accumulate else seen
        self.fitted = True
        fresh = ids is None and _fresh_range(X)
        if fresh and not seen & self._test_ids:
            # A reset index can make test rows look like train rows; don't pass on it.
            raise ValueError(f"fit_guard: {_RESET_HINT}.")
        if self._raise_on_fit:
            _check_excludes(
                self.fitted_ids,
                self._test_ids,
                type(self._estimator).__name__,
                hint=_RESET_HINT if fresh else "",
            )

    def fit(self, X: Any, y: Any = None, *, ids: Iterable[Any] | None = None, **kw: Any) -> Any:
        self._record(X, ids)
        self._estimator.fit(X, y, **kw)
        return self

    def fit_transform(
        self, X: Any, y: Any = None, *, ids: Iterable[Any] | None = None, **kw: Any
    ) -> Any:
        self._record(X, ids)
        return self._estimator.fit_transform(X, y, **kw)

    def fit_predict(
        self, X: Any, y: Any = None, *, ids: Iterable[Any] | None = None, **kw: Any
    ) -> Any:
        self._record(X, ids)
        return self._estimator.fit_predict(X, y, **kw)

    def fit_resample(
        self, X: Any, y: Any = None, *, ids: Iterable[Any] | None = None, **kw: Any
    ) -> Any:
        self._record(X, ids)
        return self._estimator.fit_resample(X, y, **kw)

    def partial_fit(
        self, X: Any, y: Any = None, *, ids: Iterable[Any] | None = None, **kw: Any
    ) -> Any:
        self._record(X, ids, accumulate=True)
        self._estimator.partial_fit(X, y, **kw)
        return self

    def __getattr__(self, name: str) -> Any:
        return getattr(self._estimator, name)


def _check_excludes(fitted: set[Any], test_ids: set[Any], what: str, hint: str = "") -> None:
    overlap = fitted & test_ids
    if overlap:
        extra = f" Note: {hint}." if hint else ""
        raise CheckFailed(
            f"{what} was fitted on {len(overlap)} test rows: {_preview(overlap)}. "
            f"Split first, then fit preprocessing on the train rows only.{extra}"
        )


def fit_guard(
    estimator: Any, test_ids: Iterable[Any], *, raise_on_fit: bool = True
) -> GuardedEstimator:
    """Wrap an estimator and fail if any of its fitting methods sees a test row."""
    return GuardedEstimator(estimator, test_ids, raise_on_fit)


def assert_fit_excludes(guarded: GuardedEstimator, test_ids: Iterable[Any]) -> None:
    """After the fact: fail if the guarded estimator learned from any of ``test_ids``.

    Fails if it was never fitted through the guard: then nothing was checked.
    """
    if not isinstance(guarded, GuardedEstimator):
        raise TypeError(
            f"assert_fit_excludes needs the wrapper fit_guard returned, got "
            f"{type(guarded).__name__}. Wrap the estimator with fit_guard and fit the wrapper"
        )
    expected = set(np.asarray(list(test_ids)).tolist())
    _require_test_rows(len(expected), "assert_fit_excludes")
    if not guarded.fitted:
        raise CheckFailed(
            f"{type(guarded._estimator).__name__} was never fitted through fit_guard, so "
            "nothing was checked. Call fit on the guarded wrapper, not the raw estimator."
        )
    _check_excludes(guarded.fitted_ids, expected, type(guarded._estimator).__name__)
