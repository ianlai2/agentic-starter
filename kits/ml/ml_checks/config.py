"""Run configs with pydantic: unknown keys and wrong types fail at load time.

Subclass ``RunConfig`` and load with ``load_config(path, YourConfig)`` from TOML
or JSON. Configs are frozen, so a run can't change its own settings midway.

Nested sections must subclass ``RunConfig`` too: a section that is a plain
pydantic ``BaseModel`` accepts unknown keys, so a typo inside it passes.

Frozen is shallow: a ``list`` or ``dict`` field can still be changed in place
(``cfg.layers.append(4)``). Declare such fields as ``tuple`` or a nested
``RunConfig`` when a run must not change them.

An empty file (or ``{}``) is refused even when every field has a default.

Can't detect: a key that's spelled right but set to the wrong value.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ConfigDict, ValidationError

from ml_checks.errors import CheckFailed

CHECKS = ("load_config",)

C = TypeVar("C", bound="RunConfig")


class RunConfig(BaseModel):
    """Base for run configs: unknown keys are errors, and instances are immutable."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    def resolved(self) -> dict[str, Any]:
        """Every setting, defaults included, as plain JSON-able data (for evidence)."""
        return self.model_dump(mode="json")


def load_config(source: Path | str | dict[str, Any], cls: type[C]) -> C:
    """Load and validate a TOML/JSON file (or a dict) into ``cls``."""
    if isinstance(source, dict):
        data = source
        where = "config"
    else:
        path = Path(source)
        where = str(path)
        text = path.read_text(encoding="utf-8")
        try:
            data = tomllib.loads(text) if path.suffix == ".toml" else json.loads(text)
        except ValueError as err:  # TOMLDecodeError and JSONDecodeError
            raise CheckFailed(f"{where} can't be parsed: {err}") from None
    if isinstance(data, dict) and not data:
        raise CheckFailed(
            f"{where} is empty: write the run's settings, even ones equal to the defaults,"
            " so a config that was never filled in can't run unnoticed"
        )
    try:
        return cls.model_validate(data)
    except ValidationError as err:
        problems = [f"  {'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in err.errors()]
        raise CheckFailed(
            f"{where} is not a valid {cls.__name__}:\n" + "\n".join(problems)
        ) from None
