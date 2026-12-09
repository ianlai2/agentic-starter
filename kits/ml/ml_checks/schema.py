"""Data-frame contracts with pandera. Needs pandera and pandas.

Can't detect: problems the schema doesn't describe. A schema only checks what
it states (types, ranges, allowed values, columns); keep it strict.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from ml_checks.errors import CheckFailed

CHECKS = ("assert_schema",)


def assert_schema(df: pd.DataFrame, schema: Any) -> pd.DataFrame:
    """Validate every row against a pandera schema; report all failures at once."""
    import pandera.errors as pa_errors

    try:
        return schema.validate(df, lazy=True)  # type: ignore[no-any-return]
    except pa_errors.SchemaErrors as err:
        cases = err.failure_cases
        lines = [
            f"  column={row['column']!r} check={row['check']!r} failure={row['failure_case']!r} "
            f"index={row['index']!r}"
            for _, row in cases.head(20).iterrows()
        ]
        more = f"\n  … and {len(cases) - 20} more" if len(cases) > 20 else ""
        raise CheckFailed(f"{len(cases)} schema failures:\n" + "\n".join(lines) + more) from None
