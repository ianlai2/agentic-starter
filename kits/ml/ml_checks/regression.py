"""Metric-regression and determinism checks. Needs numpy only.

Can't detect: nondeterminism that only shows up across machines, library
versions or GPU kernels when you compare runs on one machine; a golden value
that was itself wrong.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Callable, Mapping, Sequence, Sized
from typing import Any

import numpy as np

from ml_checks.errors import CheckFailed

CHECKS = ("assert_golden_metric", "assert_deterministic")


def assert_golden_metric(
    value: float,
    golden: float,
    tolerance: float,
    *,
    name: str = "metric",
    higher_is_better: bool = True,
    two_sided: bool = False,
) -> None:
    """Fail if ``value`` is worse than ``golden`` by more than ``tolerance``.

    With ``two_sided=True``, also fail on a jump in the good direction: a sudden
    large improvement is often leakage or a broken eval. A NaN or infinite
    ``value`` or ``golden`` fails: a diverged run is never within tolerance.
    """
    for label, number in (("value", value), ("golden", golden), ("tolerance", tolerance)):
        if isinstance(number, bool) or not isinstance(number, (int, float, np.number)):
            raise TypeError(
                f"assert_golden_metric: {name} {label} must be a number, "
                f"got {type(number).__name__} {number!r}"
            )
        if not math.isfinite(number):
            raise CheckFailed(
                f"{name} {label} is {number!r}, so it can't be compared. A NaN or infinite "
                "metric usually means the run diverged or the eval saw no data."
            )
    delta = value - golden if higher_is_better else golden - value
    if delta < -tolerance:
        raise CheckFailed(
            f"{name} regressed: got {value:.6g}, golden {golden:.6g}, tolerance {tolerance:.6g} "
            f"({'higher' if higher_is_better else 'lower'} is better). If the change is intended, "
            "update the golden value in the same commit and say why."
        )
    if two_sided and delta > tolerance:
        raise CheckFailed(
            f"{name} moved more than the tolerance in the good direction (two-sided check): "
            f"got {value:.6g}, golden {golden:.6g}, tolerance {tolerance:.6g}. Check for leakage "
            "or an eval change before updating the golden value."
        )


def _is_inexact(value: Any) -> bool:
    """Python floats and NumPy float/complex scalars (np.float32 is not a ``float``)."""
    return isinstance(value, float | complex | np.inexact)


def _first_difference(a: Any, b: Any, path: str, atol: float, rtol: float) -> str | None:
    if isinstance(a, Mapping) and isinstance(b, Mapping):
        if set(a) != set(b):
            return f"{path} (keys {sorted(map(str, a))} vs {sorted(map(str, b))})"
        for key in a:
            found = _first_difference(a[key], b[key], f"{path}.{key}", atol, rtol)
            if found:
                return found
        return None
    if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
        x, y = np.asarray(a), np.asarray(b)
        if x.shape != y.shape:
            return f"{path} (shape {x.shape} vs {y.shape})"
        same = (
            np.isclose(x, y, atol=atol, rtol=rtol, equal_nan=True)
            if x.dtype.kind in "fc" or y.dtype.kind in "fc"
            else x == y
        )
        if not np.all(same):
            idx = tuple(int(k) for k in np.argwhere(~np.asarray(same))[0])
            return f"{path}{list(idx)} ({x[idx]!r} vs {y[idx]!r})"
        return None
    if isinstance(a, Sequence) and isinstance(b, Sequence) and not isinstance(a, str | bytes):
        if len(a) != len(b):
            return f"{path} (length {len(a)} vs {len(b)})"
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            found = _first_difference(x, y, f"{path}[{i}]", atol, rtol)
            if found:
                return found
        return None
    if _is_inexact(a) or _is_inexact(b):
        if not np.isclose(a, b, atol=atol, rtol=rtol, equal_nan=True):
            return f"{path} ({a!r} vs {b!r})"
        return None
    return None if a == b else f"{path} ({a!r} vs {b!r})"


def _is_empty(value: Any) -> bool:
    """None, or a container or array with nothing in it: two of them never differ."""
    if value is None:
        return True
    if isinstance(value, np.ndarray):
        return value.size == 0
    return isinstance(value, Sized) and len(value) == 0


def _describe(value: Any) -> str:
    if value is None:
        return "None"
    shape = getattr(value, "shape", None)
    return f"an empty {type(value).__name__}" + (f" of shape {shape}" if shape else "")


def assert_deterministic(
    fn: Callable[[int], Any],
    seed: int,
    *,
    runs: int = 2,
    atol: float = 0.0,
    rtol: float = 0.0,
) -> None:
    """Call ``fn(seed)`` ``runs`` times; fail at the first output that differs.

    Exact by default. Pass ``atol``/``rtol`` for GPU work that isn't bit-exact,
    and record the tolerance you used. ``runs`` must be at least 2.
    """
    if not callable(fn):
        raise TypeError(f"assert_deterministic: fn must be callable, got {type(fn).__name__}")
    if runs < 2:
        raise CheckFailed(f"runs={runs} compares nothing; pass runs=2 or more.")
    # Deep-copy each output: a function that returns a shared buffer it writes in
    # place would otherwise be compared with itself and always pass.
    first = copy.deepcopy(fn(seed))
    if _is_empty(first):
        raise CheckFailed(
            f"assert_deterministic: fn returned {_describe(first)}, so there is nothing to"
            " compare. Return the outputs (metrics, predictions, weights) you want to be"
            " reproducible"
        )
    for run in range(1, runs):
        found = _first_difference(first, copy.deepcopy(fn(seed)), "$", atol, rtol)
        if found:
            raise CheckFailed(
                f"run 1 and run {run + 1} with seed {seed} differ at {found} "
                f"(atol={atol}, rtol={rtol}). Seed every source of randomness from `seed`."
            )
