"""Every check, parser and validator fails on empty input and on unparseable input.

A check that passes when it was handed nothing, or something it couldn't read,
gives false confidence. Each public check in ``ml_checks`` (its ``CHECKS``), and
each parser or validator in ``verify``, ``governance`` and ``corrections``, needs
an "empty" and an "unparseable" case below, or a reason in NOT_APPLICABLE.
"Fails" means it raises one of FAILURES, or returns a non-empty list of problems.

No ``from __future__ import annotations``: jaxtyping needs real annotation objects.
"""

import importlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pandera.pandas as pa
import pytest
from sklearn.preprocessing import StandardScaler

import corrections
import governance
from ml_checks import verify
from ml_checks.config import RunConfig, load_config
from ml_checks.errors import CheckFailed
from ml_checks.leakage import (
    assert_fit_excludes,
    assert_no_group_overlap,
    assert_no_row_overlap,
    assert_temporal_order,
    fit_guard,
)
from ml_checks.regression import assert_deterministic, assert_golden_metric
from ml_checks.schema import assert_schema
from ml_checks.shapes import Float, shapecheck

FAILURES = (CheckFailed, ValueError, TypeError, verify.VerifyError)
KINDS = ("empty", "unparseable")
CHECK_MODULES = [
    "ml_checks.leakage",
    "ml_checks.schema",
    "ml_checks.shapes",
    "ml_checks.config",
    "ml_checks.regression",
]
PARSERS = [
    "verify.load_settings",
    "verify.validate_evidence",
    "verify.check_evidence",
    "governance.check_table",
    "corrections.collect",
]

NOT_APPLICABLE: dict[tuple[str, str], str] = {
    ("shapecheck", "empty"): "a zero-length axis is a valid shape; the dims must still agree",
    ("corrections.collect", "empty"): "a change with no corrections yet is normal, not an error",
}

FRAME = pd.DataFrame({"g": [1, 2, 3], "x": [0.1, 0.2, 0.3]})


class Cfg(RunConfig):
    lr: float


@shapecheck
def _rows(x: Float[np.ndarray, "n features"]) -> Float[np.ndarray, " n"]:
    out: np.ndarray = x.sum(1)
    return out


def _toml(tmp: Path, text: str) -> Path:
    path = tmp / "cfg.toml"
    path.write_text(text, encoding="utf-8")
    return path


def _verify_repo(tmp: Path, toml: str) -> Path:
    (tmp / "experiments").mkdir(parents=True, exist_ok=True)
    (tmp / "experiments" / "verify.toml").write_text(toml, encoding="utf-8")
    return tmp


def _evidence_file(tmp: Path, text: str) -> Any:
    path = tmp / "evidence.json"
    path.write_text(text, encoding="utf-8")
    return verify.check_evidence(tmp, path)


def _agents(tmp: Path, text: str) -> list[str]:
    (tmp / "AGENTS.md").write_text(text, encoding="utf-8")
    return governance.check_table(tmp)


def _notes(tmp: Path, text: str) -> list[str]:
    path = tmp / "openspec" / "changes" / "c" / "notes.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return corrections.collect(tmp).malformed


CASES: dict[str, dict[str, Callable[[Path], Any]]] = {
    "assert_no_row_overlap": {
        "empty": lambda t: assert_no_row_overlap(FRAME, FRAME.iloc[:0]),
        "unparseable": lambda t: assert_no_row_overlap(FRAME, FRAME, key=["no_such_column"]),
    },
    "assert_no_group_overlap": {
        "empty": lambda t: assert_no_group_overlap([], []),
        "unparseable": lambda t: assert_no_group_overlap([1, 2], None),  # type: ignore[arg-type]
    },
    "assert_temporal_order": {
        "empty": lambda t: assert_temporal_order([], []),
        "unparseable": lambda t: assert_temporal_order(["a", 1], [2]),
    },
    "fit_guard": {
        "empty": lambda t: fit_guard(StandardScaler(), test_ids=[]),
        "unparseable": lambda t: fit_guard(StandardScaler(), test_ids=[1]).fit(np.ones((3, 1))),
    },
    "assert_fit_excludes": {
        "empty": lambda t: assert_fit_excludes(fit_guard(StandardScaler(), [1]), []),
        "unparseable": lambda t: assert_fit_excludes(StandardScaler(), [1]),
    },
    "assert_golden_metric": {
        "empty": lambda t: assert_golden_metric(None, 0.9, 0.01),  # type: ignore[arg-type]
        "unparseable": lambda t: assert_golden_metric("0.9", 0.9, 0.01),  # type: ignore[arg-type]
    },
    "assert_deterministic": {
        "empty": lambda t: assert_deterministic(lambda seed: None, seed=0),
        "unparseable": lambda t: assert_deterministic("not callable", seed=0),  # type: ignore[arg-type]
    },
    "assert_schema": {
        "empty": lambda t: assert_schema(
            pd.DataFrame({"x": pd.Series([], dtype=float)}),
            pa.DataFrameSchema({"x": pa.Column(float)}),
        ),
        "unparseable": lambda t: assert_schema("x,y\n1,2", pa.DataFrameSchema({})),  # type: ignore[arg-type]
    },
    "shapecheck": {
        "unparseable": lambda t: _rows("1,2;3,4"),  # type: ignore[arg-type]
    },
    "load_config": {
        "empty": lambda t: load_config({}, Cfg),
        "unparseable": lambda t: load_config(_toml(t, "lr = = 1\n"), Cfg),
    },
    "verify.load_settings": {
        "empty": lambda t: verify.load_settings(_verify_repo(t, "")),
        "unparseable": lambda t: verify.load_settings(_verify_repo(t, "[verify\nsmoke=")),
    },
    "verify.validate_evidence": {
        "empty": lambda t: verify.validate_evidence({}),
        "unparseable": lambda t: verify.validate_evidence("not an object"),  # type: ignore[arg-type]
    },
    "verify.check_evidence": {
        "empty": lambda t: _evidence_file(t, ""),
        "unparseable": lambda t: _evidence_file(t, "{not json"),
    },
    "governance.check_table": {
        "empty": lambda t: _agents(t, ""),
        "unparseable": lambda t: _agents(
            t, "## Rule → enforcement\n\n| Rule | Class |\n|---|---|\n| broken row |\n"
        ),
    },
    "corrections.collect": {
        "unparseable": lambda t: _notes(t, "## Corrections\n- this line has no class\n"),
    },
}

PARAMS = [(name, kind) for name, kinds in CASES.items() for kind in kinds]


@pytest.mark.scenario("Empty or unparseable input")
@pytest.mark.parametrize(("name", "kind"), PARAMS, ids=[f"{n}:{k}" for n, k in PARAMS])
def test_fails_on_empty_and_unparseable_input(name: str, kind: str, tmp_path: Path) -> None:
    # verify's CLI promises a named VerifyError, never a raw crash (JSONDecodeError is a
    # ValueError, so accepting ValueError there would hide a missing handler).
    allowed = (verify.VerifyError,) if name.startswith("verify.") else FAILURES
    try:
        result = CASES[name][kind](tmp_path)
    except allowed:
        return
    assert isinstance(result, list) and result, (
        f"{name} accepted {kind} input and reported nothing: {result!r}"
    )


def _uncovered(subjects: list[str]) -> list[str]:
    return [
        f"{name}:{kind}"
        for name in subjects
        for kind in KINDS
        if kind not in CASES.get(name, {}) and (name, kind) not in NOT_APPLICABLE
    ]


def test_meta_reports_a_subject_without_cases() -> None:
    assert _uncovered(["assert_new_thing"]) == [
        "assert_new_thing:empty",
        "assert_new_thing:unparseable",
    ]


def test_every_check_and_parser_has_both_cases() -> None:
    subjects = [n for m in CHECK_MODULES for n in importlib.import_module(m).CHECKS] + PARSERS
    missing = _uncovered(subjects)
    assert missing == [], (
        f"no empty/unparseable case for: {missing}. Add one to CASES in "
        "tests/test_empty_and_unparseable.py, or a reason to NOT_APPLICABLE."
    )
