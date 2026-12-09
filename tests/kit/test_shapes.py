"""ml_checks.shapes: runtime tensor shape checks.

No ``from __future__ import annotations`` here on purpose: jaxtyping reads the
real annotation objects, and string annotations on locally defined functions
can't be resolved (see the note in ml_checks/shapes.py).
"""

import numpy as np
import pytest
from jaxtyping import TypeCheckError

from ml_checks.shapes import Float, shapecheck


@shapecheck
def standardize(x: Float[np.ndarray, "batch features"]) -> Float[np.ndarray, "batch features"]:
    return (x - x.mean(0)) / (x.std(0) + 1e-12)


@shapecheck
def predict(
    x: Float[np.ndarray, "batch features"], w: Float[np.ndarray, " features"]
) -> Float[np.ndarray, " batch"]:
    out: np.ndarray = x @ w
    return out


@pytest.mark.proves("shapecheck")
@pytest.mark.scenario("Wrong tensor shape")
def test_wrong_rank_names_the_parameter() -> None:
    with pytest.raises(TypeCheckError, match="parameter 'x'"):
        standardize(np.ones(5))


@pytest.mark.proves("shapecheck")
def test_mismatched_dimension_across_arguments() -> None:
    with pytest.raises(TypeCheckError, match="parameter 'w'"):
        predict(np.ones((4, 3)), np.ones(5))


@pytest.mark.proves("shapecheck")
def test_wrong_dtype() -> None:
    with pytest.raises(TypeCheckError, match="parameter 'x'"):
        standardize(np.ones((4, 3), dtype=np.int64))


def test_correct_shapes_pass() -> None:
    assert predict(np.ones((4, 3)), np.ones(3)).shape == (4,)
    assert standardize(np.arange(12.0).reshape(4, 3)).shape == (4, 3)
