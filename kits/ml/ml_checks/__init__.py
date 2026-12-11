"""ml_checks: deterministic checks for ML experiments.

Import the module you need (``ml_checks.leakage``, ``ml_checks.schema``,
``ml_checks.shapes``, ``ml_checks.config``, ``ml_checks.regression``,
``ml_checks.verify``). Each loads only its own dependencies, so the leakage
checks work with numpy and pandas alone.

A passing check means the specific mistake it looks for wasn't found. It is not
proof that the experiment is correct: read each module's "Can't detect" notes.
"""

from ml_checks.errors import CheckFailed

__all__ = ["CheckFailed"]
