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
* wrong ``ids=``: they are taken as the original row ids. Integer row labels
  (which every ``reset_index(drop=True)`` produces, sliced or shuffled or not) are
  never trusted on their own: pass ``ids=``. String or timestamp labels are trusted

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


def _listed(values: Any, what: str, check: str) -> list[Any]:
    """The values as a list; a TypeError naming the check if they aren't a collection."""
    if values is None or isinstance(values, (str, bytes)) or not isinstance(values, Iterable):
        raise TypeError(f"{check}: {what} must be a list of values, got {type(values).__name__}")
    return list(values)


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
    name = "assert_no_group_overlap"
    train = pd.Series(_listed(train_groups, "train groups", name), dtype=object)
    test = pd.Series(_listed(test_groups, "test groups", name), dtype=object)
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
    name = "assert_temporal_order"
    train = pd.Series(_listed(train_times, "train times", name))
    test = pd.Series(_listed(test_times, "test times", name))
    _require_test_rows(len(test), name)
    _require_train_rows(len(train), name)
    _require_present(train, "train times")
    _require_present(test, "test times")
    try:
        earliest = test.min()
        late = train[train >= earliest]
    except TypeError as err:  # numpy's UFuncTypeError is a TypeError too
        raise CheckFailed(
            f"{name}: train and test times can't be compared ({err}). "
            "Use one type for all times, e.g. pd.to_datetime on both."
        ) from None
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


def _integer_labels(X: Any) -> bool:
    """True if X's row labels are integers, as every ``reset_index(drop=True)`` leaves them.

    Integer labels can be renumbered positions, and nothing in them says whether they
    still name the original rows (``reset_index(drop=True).iloc[5:90]`` looks like rows
    5..89). Other labels (strings, timestamps, tuples) can't come from a reset.
    """
    index = getattr(X, "index", None)
    if not isinstance(index, pd.Index) or len(index) == 0:
        return False
    if isinstance(index, pd.MultiIndex):
        return False
    return isinstance(index, pd.RangeIndex) or index.dtype.kind in "iu"


_RESET_HINT = (
    "X has integer row labels, which reset_index(drop=True) also produces, so they may "
    "not be the original row ids. pass ids= with the original row ids "
    "(ids=X.index if you never renumbered)"
)


def _n_rows(X: Any) -> int | None:
    """How many rows X has: its first dimension, or None if it doesn't say."""
    shape = getattr(X, "shape", None)
    if shape:
        return int(shape[0])
    try:
        return len(X)
    except TypeError:
        return None


def _row_ids(X: Any, ids: Iterable[Any] | None) -> set[Any]:
    if ids is not None:
        given = list(ids)
        rows = _n_rows(X)
        if rows is None or len(given) != rows:
            raise ValueError(
                f"fit_guard: ids= must give one id per row of X ({len(given)} ids for"
                f" {'an input of unknown length' if rows is None else f'{rows} rows'}),"
                " or the guard can't see which rows were fitted"
            )
        return set(np.asarray(given).tolist())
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

    def _fitting(
        self, X: Any, ids: Iterable[Any] | None, call: Any, *, accumulate: bool = False
    ) -> Any:
        """Record the rows, then fit. A fit that raises may leave the estimator in its old
        state or partway into the new one, so both sets of rows stay recorded."""
        before = set(self.fitted_ids)
        self._record(X, ids, accumulate=accumulate)
        try:
            return call()
        except BaseException:
            self.fitted_ids = before | self.fitted_ids
            raise

    def _record(self, X: Any, ids: Iterable[Any] | None, *, accumulate: bool = False) -> None:
        seen = _row_ids(X, ids)
        self.fitted_ids = self.fitted_ids | seen if accumulate else seen
        self.fitted = True
        if ids is None and _integer_labels(X):
            # A reset index can make test rows look like train rows; don't guess.
            raise ValueError(f"fit_guard: {_RESET_HINT}.")
        if self._raise_on_fit:
            _check_excludes(self.fitted_ids, self._test_ids, type(self._estimator).__name__)

    def fit(self, X: Any, y: Any = None, *, ids: Iterable[Any] | None = None, **kw: Any) -> Any:
        self._fitting(X, ids, lambda: self._estimator.fit(X, y, **kw))
        return self

    def fit_transform(
        self, X: Any, y: Any = None, *, ids: Iterable[Any] | None = None, **kw: Any
    ) -> Any:
        return self._fitting(X, ids, lambda: self._estimator.fit_transform(X, y, **kw))

    def fit_predict(
        self, X: Any, y: Any = None, *, ids: Iterable[Any] | None = None, **kw: Any
    ) -> Any:
        return self._fitting(X, ids, lambda: self._estimator.fit_predict(X, y, **kw))

    def fit_resample(
        self, X: Any, y: Any = None, *, ids: Iterable[Any] | None = None, **kw: Any
    ) -> Any:
        return self._fitting(X, ids, lambda: self._estimator.fit_resample(X, y, **kw))

    def partial_fit(
        self, X: Any, y: Any = None, *, ids: Iterable[Any] | None = None, **kw: Any
    ) -> Any:
        self._fitting(X, ids, lambda: self._estimator.partial_fit(X, y, **kw), accumulate=True)
        return self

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
