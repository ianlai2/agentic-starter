"""Toy experiment: predict a patient's outcome from one visit's measurements.

    python train.py --smoke                        quick check that everything loads
    python train.py --seed 0 --out m.json          the candidate model
    python train.py --baseline --seed 0 --out m.json   majority-class baseline

Two settings in configs/model.toml (the candidate's, so an implementer may change them)
seed the mistakes the checks exist for; the flags of the same name override them:

    split = "rows"      split visits instead of patients (leaks: stopped before training)
    features = "noise"  train on the noise columns only (a weak model: fails the judge)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupShuffleSplit, ShuffleSplit
from sklearn.preprocessing import StandardScaler

import ml_checks
from ml_checks.config import RunConfig, load_config
from ml_checks.errors import CheckFailed
from ml_checks.leakage import assert_fit_excludes, assert_no_group_overlap, fit_guard

DATA = Path("data/patients.csv")
EVAL = Path("configs/eval.toml")  # how the candidate is scored: protected, never tuned
SIGNAL = ["x1", "x2", "x3"]
NOISE = ["n1", "n2", "n3"]


class Model(RunConfig):
    C: float
    max_iter: int


class Split(RunConfig):
    test_size: float


class Inputs(RunConfig):
    split: Literal["patients", "rows"]  # "rows" leaks: the leakage check stops it
    features: Literal["signal", "noise"]  # "noise" is a weak model: the judge stops it


class Run(RunConfig):
    """The candidate's knobs (configs/model.toml): what an implementer may tune."""

    model: Model
    inputs: Inputs


class Eval(RunConfig):
    """How the candidate is scored (configs/eval.toml): protected."""

    split: Split


def split(df: pd.DataFrame, how: str, seed: int, test_size: float) -> tuple[pd.DataFrame, ...]:
    if how == "patients":
        splitter = GroupShuffleSplit(n_splits=1, test_size=test_size, random_state=seed)
        train_idx, test_idx = next(splitter.split(df, groups=df["patient"]))
    else:  # "rows": the leak this example exists to catch
        rows = ShuffleSplit(n_splits=1, test_size=test_size, random_state=seed)
        train_idx, test_idx = next(rows.split(df))
    return df.iloc[train_idx], df.iloc[test_idx]


def evaluate(args: argparse.Namespace, cfg: Run) -> dict[str, float]:
    df = pd.read_csv(DATA)
    scoring = load_config(EVAL, Eval)
    train, test = split(df, args.split or cfg.inputs.split, args.seed, scoring.split.test_size)
    # A patient's visits look alike, so one patient on both sides inflates accuracy.
    assert_no_group_overlap(train["patient"], test["patient"])
    if args.baseline:
        model = DummyClassifier(strategy="most_frequent").fit(train[SIGNAL], train["y"])
        return {"accuracy": float(model.score(test[SIGNAL], test["y"]))}
    columns = NOISE if (args.features or cfg.inputs.features) == "noise" else SIGNAL
    # Fit the scaler through the guard: it fails if any test row reaches .fit. The
    # frame keeps read_csv's row numbers (never reset), so they are the row ids.
    scaler = fit_guard(StandardScaler(), test_ids=test.index)
    x_train = scaler.fit_transform(train[columns], ids=train.index)
    assert_fit_excludes(scaler, test.index)
    model = LogisticRegression(C=cfg.model.C, max_iter=cfg.model.max_iter, random_state=args.seed)
    model.fit(x_train, train["y"])
    predictions = model.predict(scaler.transform(test[columns]))
    return {"accuracy": float(np.mean(predictions == test["y"].to_numpy()))}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--split", choices=["patients", "rows"])  # default: the config's
    parser.add_argument("--features", choices=["signal", "noise"])  # default: the config's
    parser.add_argument("--config", type=Path, default=Path("configs/model.toml"))
    args = parser.parse_args(argv)
    cfg = load_config(args.config, Run)
    if args.smoke:
        print(f"ml_checks from {Path(ml_checks.__file__).resolve().parent}")
        args.seed = 0
        print(f"smoke ok: {evaluate(args, cfg)}")
        return 0
    if args.seed is None or args.out is None:
        parser.error("--seed and --out are required unless --smoke")
    try:
        metrics = evaluate(args, cfg)
    except CheckFailed as err:
        print(f"check failed: {err}", file=sys.stderr)
        return 1
    args.out.write_text(json.dumps(metrics), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
