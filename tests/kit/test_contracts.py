"""ml_checks.schema / config: data and run-config contracts (shapes: test_shapes.py)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from ml_checks.errors import CheckFailed

# --- data schema (pandera) ---------------------------------------------------


def _schema() -> Any:
    import pandera.pandas as pa

    return pa.DataFrameSchema(
        {
            "age": pa.Column(int, pa.Check.in_range(0, 120)),
            "label": pa.Column(int, pa.Check.isin([0, 1])),
        },
        strict=True,
    )


@pytest.mark.proves("assert_schema")
def test_schema_violation_names_column_and_rows() -> None:
    from ml_checks.schema import assert_schema

    df = pd.DataFrame({"age": [30, 150, 40], "label": [0, 1, 2]})
    with pytest.raises(CheckFailed) as err:
        assert_schema(df, _schema())
    message = str(err.value)
    assert "age" in message and "label" in message


@pytest.mark.proves("assert_schema")
def test_unexpected_column_is_rejected() -> None:
    from ml_checks.schema import assert_schema

    df = pd.DataFrame({"age": [30], "label": [1], "leaky_target_copy": [1]})
    with pytest.raises(CheckFailed, match="leaky_target_copy"):
        assert_schema(df, _schema())


@pytest.mark.proves("assert_schema")
def test_unexpected_column_is_rejected_even_if_the_schema_is_not_strict() -> None:
    import pandera.pandas as pa

    from ml_checks.schema import assert_schema

    loose = pa.DataFrameSchema({"age": pa.Column(int), "label": pa.Column(int)})
    df = pd.DataFrame({"age": [30], "label": [1], "leaky_target_copy": [1]})
    with pytest.raises(CheckFailed, match="leaky_target_copy"):
        assert_schema(df, loose)
    assert_schema(df, loose, strict=False)  # opt out explicitly
    assert loose.strict is False  # the caller's schema is not modified


def test_valid_frame_passes() -> None:
    from ml_checks.schema import assert_schema

    df = pd.DataFrame({"age": [30, 40], "label": [0, 1]})
    assert assert_schema(df, _schema()).equals(df)


# --- run configs (pydantic) --------------------------------------------------


@pytest.fixture
def config_cls():  # type: ignore[no-untyped-def]
    from ml_checks.config import RunConfig

    class TrainConfig(RunConfig):
        learning_rate: float
        epochs: int = 10
        seeds: tuple[int, ...] = (0, 1, 2)

    return TrainConfig


@pytest.mark.proves("load_config")
@pytest.mark.scenario("Typo in a config key")
def test_typo_in_config_key(config_cls, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from ml_checks.config import load_config

    path = tmp_path / "run.json"
    path.write_text(json.dumps({"learnig_rate": 0.1}))
    with pytest.raises(CheckFailed, match="learnig_rate"):
        load_config(path, config_cls)


@pytest.mark.proves("load_config")
def test_wrong_type_in_toml(config_cls, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from ml_checks.config import load_config

    path = tmp_path / "run.toml"
    path.write_text('learning_rate = "fast"\n')
    with pytest.raises(CheckFailed, match="learning_rate"):
        load_config(path, config_cls)


@pytest.mark.proves("load_config")
@pytest.mark.scenario("An empty config for a class with every field defaulted")
@pytest.mark.parametrize(("name", "text"), [("run.toml", ""), ("run.json", "{}")])
def test_an_empty_config_is_refused_even_when_every_field_has_a_default(
    tmp_path: Path, name: str, text: str
) -> None:
    """Codex round 3, row 10 on PR 1: a class whose fields all have defaults accepted an
    empty file, so a config that was never written ran on the defaults unnoticed."""
    from ml_checks.config import RunConfig, load_config

    class Defaults(RunConfig):
        epochs: int = 10

    path = tmp_path / name
    path.write_text(text)
    with pytest.raises(CheckFailed, match="is empty"):
        load_config(path, Defaults)
    with pytest.raises(CheckFailed, match="is empty"):
        load_config({}, Defaults)


def test_valid_config_loads_frozen(config_cls, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from ml_checks.config import load_config

    path = tmp_path / "run.toml"
    path.write_text("learning_rate = 0.01\nepochs = 3\n")
    cfg = load_config(path, config_cls)
    assert cfg.learning_rate == 0.01 and cfg.epochs == 3
    with pytest.raises(Exception, match="frozen"):
        cfg.epochs = 5
    assert config_cls.model_validate(cfg.resolved()) == cfg
