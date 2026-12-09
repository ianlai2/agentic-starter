"""Runtime tensor shape and dtype checks with jaxtyping + beartype.

Use ``@shapecheck`` on functions annotated with jaxtyping types, e.g.
``Float[np.ndarray, "batch features"]``. Dimension names must agree across all
arguments and the return value of one call. Works with numpy, and with torch or
jax arrays when those are installed.

Gotcha: in a module with ``from __future__ import annotations``, decorate only
module-level functions. String annotations on functions defined inside other
functions can't be resolved, and then nothing is checked.

Can't detect: shapes inside containers that aren't annotated, or functions you
didn't decorate.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

from beartype import beartype
from jaxtyping import Bool, Float, Int, Num, Shaped, jaxtyped

CHECKS = ("shapecheck",)
__all__ = ["Bool", "Float", "Int", "Num", "Shaped", "shapecheck"]

F = TypeVar("F", bound=Callable[..., Any])


def shapecheck(fn: F) -> F:
    """Check argument and return shapes/dtypes on every call."""
    return jaxtyped(typechecker=beartype)(fn)
