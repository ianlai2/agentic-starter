"""Meta-test: every public check in ml_checks has a test that expects it to fail."""

from __future__ import annotations

import ast
import importlib
from pathlib import Path

import pytest

KIT_TESTS = Path(__file__).parent
CHECK_MODULES = [
    "ml_checks.leakage",
    "ml_checks.schema",
    "ml_checks.shapes",
    "ml_checks.config",
    "ml_checks.regression",
]


def _proven_names() -> set[str]:
    names: set[str] = set()
    for path in KIT_TESTS.glob("test_*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "proves"
                and node.args
                and isinstance(node.args[0], ast.Constant)
            ):
                names.add(str(node.args[0].value))
    return names


def _unproven(modules: dict[str, tuple[str, ...]], proven: set[str]) -> list[str]:
    return [
        f"{mod}.{name}" for mod, checks in modules.items() for name in checks if name not in proven
    ]


def test_meta_test_reports_an_unproven_check() -> None:
    assert _unproven({"fake": ("assert_new_thing",)}, {"other"}) == ["fake.assert_new_thing"]


@pytest.mark.scenario("A check that cannot fail is rejected")
def test_every_public_check_has_a_failing_test() -> None:
    modules = {}
    for module_name in CHECK_MODULES:
        checks = getattr(importlib.import_module(module_name), "CHECKS", None)
        assert checks, f"{module_name} must list its public checks in CHECKS"
        modules[module_name] = tuple(checks)
    missing = _unproven(modules, _proven_names())
    assert missing == [], (
        f"checks with no test expecting them to fail: {missing}. Add a test that seeds the "
        "mistake, expects the failure, and is marked @pytest.mark.proves('<check>')."
    )
