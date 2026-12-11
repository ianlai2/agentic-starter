"""ml_checks.regression: golden-metric and determinism checks."""

from __future__ import annotations

import copy

import numpy as np
import pytest

from ml_checks.errors import CheckFailed
from ml_checks.regression import assert_deterministic, assert_golden_metric


@pytest.mark.proves("assert_golden_metric")
@pytest.mark.scenario("Metric regression")
def test_metric_regression_reports_values() -> None:
    with pytest.raises(CheckFailed, match=r"0\.88.*0\.91.*0\.005"):
        assert_golden_metric(0.880, golden=0.910, tolerance=0.005, name="accuracy")


@pytest.mark.proves("assert_golden_metric")
def test_lower_is_better_direction() -> None:
    with pytest.raises(CheckFailed, match="loss"):
        assert_golden_metric(0.30, golden=0.25, tolerance=0.01, name="loss", higher_is_better=False)


def test_within_tolerance_and_improvements_pass() -> None:
    assert_golden_metric(0.907, golden=0.910, tolerance=0.005)
    assert_golden_metric(0.950, golden=0.910, tolerance=0.005)  # better is fine
    assert_golden_metric(0.20, golden=0.25, tolerance=0.01, higher_is_better=False)


@pytest.mark.proves("assert_golden_metric")
def test_two_sided_catches_suspicious_jumps() -> None:
    with pytest.raises(CheckFailed, match="two-sided"):
        assert_golden_metric(0.990, golden=0.910, tolerance=0.005, two_sided=True)


def _unseeded(seed: int) -> np.ndarray:
    return np.random.default_rng().normal(size=4)  # bug: ignores seed


def _seeded(seed: int) -> dict[str, object]:
    rng = np.random.default_rng(seed)
    return {"weights": rng.normal(size=4), "loss": float(rng.random())}


@pytest.mark.proves("assert_deterministic")
@pytest.mark.scenario("Unseeded randomness")
def test_unseeded_randomness_is_caught() -> None:
    with pytest.raises(CheckFailed, match=r"differ at \$"):
        assert_deterministic(_unseeded, seed=0)


@pytest.mark.proves("assert_deterministic")
def test_reports_first_differing_path() -> None:
    calls = iter([{"a": [1.0, 2.0]}, {"a": [1.0, 2.5]}])
    with pytest.raises(CheckFailed, match=r"\$\.a\[1\]"):
        assert_deterministic(lambda seed: next(calls), seed=0)


def test_seeded_function_passes() -> None:
    assert_deterministic(_seeded, seed=7, runs=3)


@pytest.mark.scenario("Non-bit-exact but within tolerance")
def test_tolerance_allows_tiny_float_noise() -> None:
    calls = iter([np.array([1.0]), np.array([1.0 + 1e-7])])
    assert_deterministic(lambda seed: next(calls), seed=0, atol=1e-6)


@pytest.mark.proves("assert_deterministic")
def test_exact_by_default() -> None:
    calls = iter([np.array([1.0]), np.array([1.0 + 1e-7])])
    with pytest.raises(CheckFailed):
        assert_deterministic(lambda seed: next(calls), seed=0)


_BUFFER = np.zeros(3)


def _shared_buffer(seed: int) -> np.ndarray:
    _BUFFER[:] = np.random.default_rng().normal(size=3)  # unseeded, written in place
    return _BUFFER


@pytest.mark.proves("assert_deterministic")
@pytest.mark.parametrize(
    "output",
    [None, {}, [], (), set(), "", b"", np.array([]), np.zeros((3, 0))],
    ids=["none", "dict", "list", "tuple", "set", "str", "bytes", "array", "array-3x0"],
)
def test_an_empty_output_compares_nothing(output: object) -> None:
    """Codex round 2: `{}`, `[]` or an empty array passed vacuously, since two empty
    outputs never differ. Limit: a non-empty container of empty ones still passes."""
    with pytest.raises(CheckFailed, match="nothing to compare"):
        assert_deterministic(lambda _seed: copy.deepcopy(output), seed=0)


@pytest.mark.proves("assert_deterministic")
def test_shared_output_buffer_is_not_compared_with_itself() -> None:
    with pytest.raises(CheckFailed, match="differ"):
        assert_deterministic(_shared_buffer, seed=0)


@pytest.mark.proves("assert_deterministic")
@pytest.mark.parametrize(
    "outputs",
    [
        [np.float32(0.5), np.float32(0.5000001)],
        [np.array([1, 2]), np.array([1.0000001, 2.0])],
        [{"loss": np.float32(1.0)}, {"loss": np.float32(1.0000001)}],
    ],
    ids=["float32-scalar", "int-first-array", "float32-in-dict"],
)
def test_tolerance_applies_to_float32_and_int_first_arrays(outputs: list) -> None:  # type: ignore[type-arg]
    """Review risk 15: the tolerance must not be dropped for these types (GPU noise)."""
    calls = iter(outputs)
    assert_deterministic(lambda _seed: next(calls), seed=0, atol=1e-5)
    calls = iter(outputs)
    with pytest.raises(CheckFailed, match="differ"):
        assert_deterministic(lambda _seed: next(calls), seed=0)
