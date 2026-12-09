"""Example checks to copy into your project's tests and adapt.

Replace ``load_data`` and ``train_and_score`` with your own code. Each test
here is a guard against one common experiment mistake.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from ml_checks.leakage import assert_no_group_overlap, assert_no_row_overlap, fit_guard
from ml_checks.regression import assert_deterministic, assert_golden_metric

SEED = 0
GOLDEN_ACCURACY = 0.95  # record once from a verified run; update only with a reason
TOLERANCE = 0.03


def load_data() -> pd.DataFrame:
    """Toy stand-in for your dataset: 2 informative features, grouped by user."""
    rng = np.random.default_rng(SEED)
    n = 400
    x = rng.normal(size=(n, 2))
    return pd.DataFrame(
        {
            "user": np.repeat(np.arange(80), 5),
            "x1": x[:, 0],
            "x2": x[:, 1],
            "y": (x[:, 0] + 0.5 * x[:, 1] > 0).astype(int),
        }
    )


def split(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Grouped split: every user's rows go entirely to train or to test."""
    users = df["user"].unique()
    test_users = np.random.default_rng(SEED).choice(users, size=len(users) // 5, replace=False)
    test = df["user"].isin(test_users)
    return df[~test], df[test]


class Standardizer:
    """Minimal scaler so this example needs no sklearn."""

    def fit(self, X: pd.DataFrame, y: object = None) -> Standardizer:
        self.mean_, self.std_ = X.mean(), X.std()
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        return (X - self.mean_) / self.std_


def train_and_score(seed: int) -> float:
    df = load_data()
    train, test = split(df)
    scaler = fit_guard(Standardizer(), test_ids=test.index)
    scaler.fit(train[["x1", "x2"]], ids=train.index)  # fitting on df would fail the guard
    Xtr, Xte = scaler.transform(train[["x1", "x2"]]), scaler.transform(test[["x1", "x2"]])
    rng = np.random.default_rng(seed)
    w = rng.normal(size=2) * 0.01
    for _ in range(200):  # logistic regression by gradient descent
        p = 1 / (1 + np.exp(-(Xtr.to_numpy() @ w)))
        w -= 0.5 * Xtr.to_numpy().T @ (p - train["y"].to_numpy()) / len(train)
    return float(((Xte.to_numpy() @ w > 0).astype(int) == test["y"].to_numpy()).mean())


def test_split_has_no_leakage() -> None:
    train, test = split(load_data())
    assert_no_group_overlap(train["user"], test["user"])
    assert_no_row_overlap(train, test)


def test_accuracy_has_not_regressed() -> None:
    assert_golden_metric(train_and_score(SEED), GOLDEN_ACCURACY, TOLERANCE, name="accuracy")


def test_training_is_deterministic() -> None:
    assert_deterministic(train_and_score, seed=SEED)


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_every_seed_trains(seed: int) -> None:
    assert 0.5 < train_and_score(seed) <= 1.0
