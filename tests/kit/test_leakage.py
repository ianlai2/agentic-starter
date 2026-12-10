"""ml_checks.leakage: each check fails on a seeded realistic mistake and passes on clean data."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

from ml_checks.errors import CheckFailed
from ml_checks.leakage import (
    assert_fit_excludes,
    assert_no_group_overlap,
    assert_no_row_overlap,
    assert_temporal_order,
    fit_guard,
)


@pytest.fixture
def frame() -> pd.DataFrame:
    rng = np.random.default_rng(0)
    return pd.DataFrame(
        {
            "patient": np.repeat(np.arange(20), 5),
            "t": np.arange(100),
            "x1": rng.normal(size=100),
            "x2": rng.normal(size=100),
        }
    )


# --- row overlap -------------------------------------------------------------


@pytest.mark.proves("assert_no_row_overlap")
def test_duplicate_rows_across_split(frame: pd.DataFrame) -> None:
    train, test = frame.iloc[:80], frame.iloc[75:]
    with pytest.raises(CheckFailed, match="5 test rows also appear in train"):
        assert_no_row_overlap(train, test)


@pytest.mark.proves("assert_no_row_overlap")
def test_key_overlap(frame: pd.DataFrame) -> None:
    train, test = frame.iloc[:50], frame.iloc[50:].assign(t=lambda d: d["t"] - 50)
    with pytest.raises(CheckFailed, match="key columns"):
        assert_no_row_overlap(train, test, key=["t"])


def test_clean_rows_pass(frame: pd.DataFrame) -> None:
    assert_no_row_overlap(frame.iloc[:80], frame.iloc[80:])


# --- group overlap -----------------------------------------------------------


@pytest.mark.proves("assert_no_group_overlap")
@pytest.mark.scenario("Patient appears in train and test")
def test_patient_in_train_and_test(frame: pd.DataFrame) -> None:
    train, test = frame.iloc[:52], frame.iloc[52:]  # patient 10 straddles the split
    with pytest.raises(CheckFailed, match=r"\[10\]"):
        assert_no_group_overlap(train["patient"], test["patient"])


def test_grouped_split_passes(frame: pd.DataFrame) -> None:
    train, test = frame.iloc[:50], frame.iloc[50:]
    assert_no_group_overlap(train["patient"], test["patient"])


# --- temporal order ----------------------------------------------------------


@pytest.mark.proves("assert_temporal_order")
def test_future_rows_in_train(frame: pd.DataFrame) -> None:
    train, test = train_test_split(frame, test_size=0.2, random_state=0)  # shuffled split
    with pytest.raises(CheckFailed, match="train rows are at or after the earliest test time"):
        assert_temporal_order(train["t"], test["t"])


@pytest.mark.proves("assert_temporal_order")
def test_gap_is_enforced(frame: pd.DataFrame) -> None:
    with pytest.raises(CheckFailed, match="gap"):
        assert_temporal_order(frame["t"].iloc[:80], frame["t"].iloc[80:], gap=5)


def test_time_ordered_split_passes(frame: pd.DataFrame) -> None:
    assert_temporal_order(frame["t"].iloc[:80], frame["t"].iloc[85:], gap=5)


# --- preprocessing fitted on test rows (D8) ----------------------------------


@pytest.mark.proves("fit_guard")
@pytest.mark.scenario("Scaler fitted before the split")
def test_scaler_fitted_before_split(frame: pd.DataFrame) -> None:
    X = frame[["x1", "x2"]]
    _, X_test = train_test_split(X, test_size=0.2, random_state=0)
    scaler = fit_guard(StandardScaler(), test_ids=X_test.index)
    with pytest.raises(CheckFailed, match="fitted on 20 test rows"):
        scaler.fit(X, ids=X.index)  # the classic mistake: fit on everything, then split


@pytest.mark.proves("fit_guard")
def test_fit_transform_is_guarded_too(frame: pd.DataFrame) -> None:
    X = frame[["x1", "x2"]]
    scaler = fit_guard(StandardScaler(), test_ids=X.index[-10:])
    with pytest.raises(CheckFailed):
        scaler.fit_transform(X, ids=X.index)


def test_scaler_fitted_on_train_only_passes(frame: pd.DataFrame) -> None:
    X = frame[["x1", "x2"]]
    X_train, X_test = train_test_split(X, test_size=0.2, random_state=0)
    scaler = fit_guard(StandardScaler(), test_ids=X_test.index)
    scaler.fit(X_train, ids=X_train.index)
    out = scaler.transform(X_test)  # transform on test rows is fine
    assert out.shape == (20, 2)
    assert scaler.mean_.shape == (2,)  # attributes pass through to the estimator


@pytest.mark.proves("fit_guard")
@pytest.mark.scenario("Ids that do not cover the rows fitted")
@pytest.mark.parametrize("ids", [[], [0, 1]], ids=["empty", "short"])
def test_ids_that_dont_cover_the_rows_are_refused(frame: pd.DataFrame, ids: list[int]) -> None:
    """Codex round 3, row 9 on PR 1: `fit(full_dataset, ids=[])` marked the guard fitted
    with no rows seen, and assert_fit_excludes passed. One id per row, or a refusal."""
    scaler = fit_guard(StandardScaler(), test_ids=frame.index[-10:])
    with pytest.raises(ValueError, match="one id per row"):
        scaler.fit(frame[["x1", "x2"]], ids=ids)
    with pytest.raises(CheckFailed, match="never fitted"):
        assert_fit_excludes(scaler, frame.index[-10:])


def test_guard_refuses_to_guess_without_ids(frame: pd.DataFrame) -> None:
    scaler = fit_guard(StandardScaler(), test_ids=[1, 2, 3])
    with pytest.raises(ValueError, match="pass ids="):
        scaler.fit(frame[["x1", "x2"]].to_numpy())


def test_explicit_ids_for_arrays(frame: pd.DataFrame) -> None:
    X = frame[["x1", "x2"]].to_numpy()
    scaler = fit_guard(StandardScaler(), test_ids=[95, 96])
    with pytest.raises(CheckFailed):
        scaler.fit(X, ids=np.arange(100))
    scaler.fit(X[:90], ids=np.arange(90))


@pytest.mark.proves("assert_fit_excludes")
def test_after_the_fact_check(frame: pd.DataFrame) -> None:
    X = frame[["x1", "x2"]]
    scaler = fit_guard(StandardScaler(), test_ids=X.index[:3], raise_on_fit=False)
    scaler.fit(X, ids=X.index)
    with pytest.raises(CheckFailed, match="fitted on 3 test rows"):
        assert_fit_excludes(scaler, test_ids=X.index[:3])


# --- steering review at 3f759b1 ------------------------------------------------


@pytest.mark.proves("fit_guard")
def test_guard_needs_a_test_set() -> None:
    with pytest.raises(CheckFailed, match="test set is empty"):
        fit_guard(StandardScaler(), test_ids=[])


@pytest.mark.proves("assert_fit_excludes")
def test_after_the_fact_check_needs_a_test_set(frame: pd.DataFrame) -> None:
    X = frame[["x1", "x2"]]
    scaler = fit_guard(StandardScaler(), test_ids=X.index[:3], raise_on_fit=False)
    scaler.fit(X, ids=X.index)
    with pytest.raises(CheckFailed, match="test set is empty"):
        assert_fit_excludes(scaler, test_ids=[])


@pytest.mark.proves("fit_guard")
def test_reset_index_cannot_hide_test_rows(frame: pd.DataFrame) -> None:
    X = frame[["x1", "x2"]]
    X_train, X_test = train_test_split(X, test_size=0.2, random_state=0)
    leaky = pd.concat([X_train, X_test]).reset_index(drop=True)  # labels are 0..n-1 now
    scaler = fit_guard(StandardScaler(), test_ids=X_test.index)
    with pytest.raises((CheckFailed, ValueError), match="ids="):
        scaler.fit(leaky.iloc[len(X_train) // 2 :].reset_index(drop=True))


@pytest.mark.scenario("Empty train set")
@pytest.mark.proves("assert_no_group_overlap")
@pytest.mark.proves("assert_temporal_order")
@pytest.mark.proves("assert_no_row_overlap")
def test_empty_train_set_fails() -> None:
    """Review risk 14: an empty train set (a filter that dropped everything) can't pass."""
    with pytest.raises(CheckFailed, match="train set is empty"):
        assert_no_group_overlap([], ["a", "b"])
    with pytest.raises(CheckFailed, match="train set is empty"):
        assert_temporal_order([], [5, 6])
    with pytest.raises(CheckFailed, match="train set is empty"):
        assert_no_row_overlap(pd.DataFrame({"x": []}), pd.DataFrame({"x": [1, 2]}))


@pytest.mark.proves("fit_guard")
def test_shuffled_renumbered_rows_need_ids(frame: pd.DataFrame) -> None:
    """Delta review: a reset index, then a shuffle, is still a fresh 0..n-1 numbering."""
    full = frame[["x1", "x2"]].sample(frac=1, random_state=0).reset_index(drop=True)
    test_ids = full.index[80:]
    scaler = fit_guard(StandardScaler(), test_ids=test_ids)
    with pytest.raises((CheckFailed, ValueError), match="ids="):
        scaler.fit(full.iloc[:80].sample(frac=1, random_state=1))


@pytest.mark.proves("fit_guard")
def test_renumbered_then_sliced_rows_need_ids(frame: pd.DataFrame) -> None:
    """Batch-2 review: reset_index(drop=True).iloc[5:90] fits test rows under new labels.

    reset_index always yields integer labels, so an integer index needs ids=."""
    X = frame[["x1", "x2"]]
    X_train, X_test = X.iloc[:90], X.iloc[90:]  # test labels 90..99
    shuffled = X.sample(frac=1, random_state=0).reset_index(drop=True)
    leaky = shuffled.iloc[5:90]  # labels 5..89, never a test label, yet ~9 rows are test rows
    assert set(leaky.index).isdisjoint(X_test.index)
    scaler = fit_guard(StandardScaler(), test_ids=X_test.index)
    with pytest.raises(ValueError, match="ids="):
        scaler.fit(leaky)
    with pytest.raises(ValueError, match="ids="):
        scaler.fit(leaky.sample(frac=1, random_state=2))
    scaler.fit(X_train, ids=X_train.index)  # explicit: these labels are the original ids


def test_non_integer_labels_are_trusted() -> None:
    """reset_index can't produce string labels, so a string index is taken as row ids."""
    X = pd.DataFrame({"x": range(10)}, index=[f"visit-{i}" for i in range(10)])
    scaler = fit_guard(StandardScaler(), test_ids=X.index[8:])
    scaler.fit(X.iloc[:8])
    with pytest.raises(CheckFailed):
        scaler.fit(X)


class _Breaks:
    """An estimator whose fit raises partway, after it may have changed its state."""

    def fit(self, X: object, y: object = None) -> None:
        raise RuntimeError("fit failed partway")


@pytest.mark.proves("assert_fit_excludes")
@pytest.mark.scenario("A fit that raises keeps what the estimator may have learned")
@pytest.mark.parametrize("leaky_first", [True, False])
def test_a_fit_that_raises_keeps_the_ids_it_may_hold(
    frame: pd.DataFrame, leaky_first: bool
) -> None:
    """Codex row 9 on PR 1: a fit that raised replaced the recorded ids anyway, so a leaky
    fit followed by a failed clean refit read as clean. Either order must still fail."""
    X = frame[["x1", "x2"]]
    test = X.index[:3]
    guard = fit_guard(_Breaks(), test_ids=test, raise_on_fit=False)
    inner = guard._estimator
    guard._estimator = StandardScaler()
    guard.fit(X if leaky_first else X.iloc[3:], ids=(X if leaky_first else X.iloc[3:]).index)
    guard._estimator = inner
    with pytest.raises(RuntimeError, match="partway"):
        guard.fit(X.iloc[3:] if leaky_first else X, ids=(X.iloc[3:] if leaky_first else X).index)
    with pytest.raises(CheckFailed, match="fitted on 3 test rows"):
        assert_fit_excludes(guard, test_ids=test)
