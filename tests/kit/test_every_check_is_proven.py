"""Meta-test: every public check in ml_checks has a test that expects it to fail."""

from __future__ import annotations

import ast
import importlib
import inspect
import types
from pathlib import Path

import pytest

KIT_TESTS = Path(__file__).parent
CHECK_MODULES = [
    "ml_checks.leakage",
    "ml_checks.schema",
    "ml_checks.shapes",
    "ml_checks.config",
    "ml_checks.regression",
    "ml_checks.stats",
]


def _proves_target(decorator: ast.expr) -> str | None:
    if (
        isinstance(decorator, ast.Call)
        and isinstance(decorator.func, ast.Attribute)
        and decorator.func.attr == "proves"
        and decorator.args
        and isinstance(decorator.args[0], ast.Constant)
    ):
        return str(decorator.args[0].value)
    return None


def _names_used(node: ast.AST) -> set[str]:
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)} | {
        n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute)
    }


def _called(node: ast.AST) -> set[str]:
    """Names in the callee of each call in ``node``: ``m.check(x)`` gives ``m`` and
    ``check``, ``g.fit(X)`` gives ``g`` and ``fit``. A name only passed, assigned or
    read isn't called (codex round 3, row 11 on PR 1)."""
    return {name for n in ast.walk(node) if isinstance(n, ast.Call) for name in _names_used(n.func)}


def _bound_from(test: ast.FunctionDef, check: str) -> set[str]:
    """Names assigned from a call to ``check``, e.g. ``guard = fit_guard(...)``."""
    return {
        t.id
        for n in ast.walk(test)
        if isinstance(n, ast.Assign)
        and isinstance(n.value, ast.Call)
        and check in _names_used(n.value.func)
        for t in n.targets
        if isinstance(t, ast.Name)
    }


def _scan(source: str) -> tuple[set[str], list[str]]:
    """Checks proven in ``source``, and markers whose test is hollow.

    A marked test must use the check, by naming it or by calling a module-level
    helper that does (e.g. a function decorated with ``@shapecheck``), and must
    call it, or an object it returned, inside a ``with pytest.raises(...)`` block: a name
    there counts only as the callee of a call. Can't observe: whether the call is the
    one that raises (another call in the same block may raise first).
    """
    tree = ast.parse(source)
    helpers = {
        node.name: _names_used(node)
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and not node.name.startswith("test_")
    }
    proven: set[str] = set()
    hollow: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        used = _names_used(node)
        for helper in used & set(helpers):
            used |= helpers[helper]
        expected: set[str] = set()  # names used inside `with pytest.raises(...)` blocks
        for block in ast.walk(node):
            if isinstance(block, ast.With) and any(
                isinstance(item.context_expr, ast.Call)
                and isinstance(item.context_expr.func, ast.Attribute)
                and item.context_expr.func.attr == "raises"
                for item in block.items
            ):
                for stmt in block.body:
                    expected |= _called(stmt)
        for helper in expected & set(helpers):
            expected |= helpers[helper]
        for decorator in node.decorator_list:
            target = _proves_target(decorator)
            if target is None:
                continue
            if target not in used:
                hollow.append(f"{node.name} is marked proves({target!r}) but never uses {target}")
            elif target not in expected and not (_bound_from(node, target) & expected):
                hollow.append(
                    f"{node.name} is marked proves({target!r}) but never expects it to fail "
                    "(call it inside `with pytest.raises(CheckFailed):`)"
                )
            else:
                proven.add(target)
    return proven, hollow


def _proven_names() -> set[str]:
    names: set[str] = set()
    for path in KIT_TESTS.glob("test_*.py"):
        names |= _scan(path.read_text(encoding="utf-8"))[0]
    return names


def _unlisted(module: object) -> list[str]:
    """Public functions defined in ``module`` but missing from its CHECKS."""
    name = getattr(module, "__name__", "")
    listed = set(getattr(module, "CHECKS", ()))
    return sorted(
        attr
        for attr, obj in vars(module).items()
        if inspect.isfunction(obj)
        and obj.__module__ == name
        and not attr.startswith("_")
        and attr not in listed
    )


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


def test_meta_test_reports_a_hollow_marker() -> None:
    source = (
        "@pytest.mark.proves('assert_x')\n"
        "def test_a():\n    with pytest.raises(E):\n        assert_y()\n\n"
        "@pytest.mark.proves('assert_y')\n"
        "def test_b():\n    with pytest.raises(E):\n        m.assert_y()\n\n"
        "@shapecheck\n"
        "def helper():\n    pass\n\n"
        "@pytest.mark.proves('shapecheck')\n"
        "def test_c():\n    with pytest.raises(E):\n        helper()\n\n"
        "@pytest.mark.proves('assert_z')\n"
        "def test_d():\n    assert_z(good_input)\n\n"
        "@pytest.mark.proves('assert_w')\n"
        "def test_e():\n    assert_w(1)\n    with pytest.raises(KeyError):\n        d['k']\n\n"
        "@pytest.mark.proves('guard')\n"
        "def test_f():\n    g = guard(est)\n    with pytest.raises(E):\n        g.fit(X)\n"
    )
    proven, hollow = _scan(source)
    assert proven == {"assert_y", "shapecheck", "guard"}
    assert hollow == [
        "test_a is marked proves('assert_x') but never uses assert_x",
        "test_d is marked proves('assert_z') but never expects it to fail "
        "(call it inside `with pytest.raises(CheckFailed):`)",
        "test_e is marked proves('assert_w') but never expects it to fail "
        "(call it inside `with pytest.raises(CheckFailed):`)",
    ]


@pytest.mark.scenario("A check named but not called where it should fail")
@pytest.mark.parametrize(
    "body",
    ["check = assert_v", "print(assert_v)", "assert_v.__doc__"],
    ids=["assigned", "passed-as-argument", "attribute"],
)
def test_a_check_named_but_not_called_in_raises_is_hollow(body: str) -> None:
    """Codex round 3, row 11 on PR 1: the scan matched names, so a test that only named
    the check inside `pytest.raises` counted as its proof. It must be called there."""
    source = (
        "@pytest.mark.proves('assert_v')\n"
        f"def test_g():\n    assert_v(ok)\n    with pytest.raises(E):\n        {body}\n"
    )
    proven, hollow = _scan(source)
    assert proven == set()
    assert hollow == ["test_g is marked proves('assert_v') but never expects it to fail "
                      "(call it inside `with pytest.raises(CheckFailed):`)"]  # fmt: skip


def test_no_hollow_markers() -> None:
    hollow = [
        f"{path.name}: {h}"
        for path in sorted(KIT_TESTS.glob("test_*.py"))
        for h in _scan(path.read_text(encoding="utf-8"))[1]
    ]
    assert hollow == [], f"tests marked proves(...) that never use the check: {hollow}"


def test_meta_test_reports_a_check_missing_from_checks() -> None:
    fake = types.ModuleType("ml_checks.fake")
    exec(
        "CHECKS = ('assert_listed',)\n"
        "def assert_listed(): pass\n"
        "def assert_forgotten(): pass\n"
        "def _private(): pass\n",
        fake.__dict__,
    )
    assert _unlisted(fake) == ["assert_forgotten"]


def test_every_public_function_is_listed_in_checks() -> None:
    unlisted = {
        name: found for name in CHECK_MODULES if (found := _unlisted(importlib.import_module(name)))
    }
    assert unlisted == {}, (
        f"public functions missing from CHECKS: {unlisted}. Add them to the module's CHECKS "
        "(then prove them), or make them private with a leading underscore."
    )


META_TESTS = [
    KIT_TESTS / "test_fail_closed.py",
    KIT_TESTS / "test_every_check_is_proven.py",
    KIT_TESTS.parent / "test_empty_and_unparseable.py",
]


def _listed_modules(path: Path) -> list[str]:
    """The CHECK_MODULES literal in a meta-test file, read without importing it."""
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if (
            isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "CHECK_MODULES" for t in node.targets)
            and isinstance(node.value, ast.List)
        ):
            return [str(ast.literal_eval(e)) for e in node.value.elts]
    raise AssertionError(f"{path.name} has no CHECK_MODULES list")


def _module_names(paths: list[str], prefix: str) -> list[str]:
    """Every module under `paths`, named with `prefix`: nested packages, and namespace
    packages (a folder with no `__init__.py`, which Python imports all the same, and
    `pkgutil.iter_modules` doesn't list; codex, PR 5 row 3), but no `__pycache__` and no
    name Python can't import."""
    names = []
    for root in map(Path, paths):
        for entry in sorted(root.iterdir()):
            if entry.is_dir() and entry.name.isidentifier() and entry.name != "__pycache__":
                names.append(prefix + entry.name)
                names += _module_names([str(entry)], f"{prefix}{entry.name}.")
            elif entry.suffix == ".py" and entry.stem.isidentifier() and entry.stem != "__init__":
                names.append(prefix + entry.stem)
    return names


def _modules_with_checks() -> list[str]:
    import ml_checks

    names = _module_names(list(ml_checks.__path__), "ml_checks.")
    return sorted(n for n in names if hasattr(importlib.import_module(n), "CHECKS"))


def test_meta_tests_cover_every_check_module() -> None:
    """A new module with CHECKS can't be left out of one of the meta-tests."""
    found = _modules_with_checks()
    assert "ml_checks.stats" in found and "ml_checks.verify" not in found
    for path in META_TESTS:
        assert sorted(_listed_modules(path)) == found, (
            f"{path.name}: CHECK_MODULES must list every ml_checks module with CHECKS"
        )


# Modules with public functions that are not checks, and why. Every other ml_checks module
# with a public function or class must register CHECKS, so the meta-tests above see it.
NOT_CHECK_MODULES = {
    "ml_checks.errors": "only the CheckFailed exception the checks raise",
    "ml_checks.verify": "the verify CLI and its evidence helpers, tested in test_verify.py",
    "ml_checks.examples.test_example_checks": "example tests a project copies, not checks",
}


def _unregistered(modules: dict[str, types.ModuleType]) -> list[str]:
    """Modules that define a public function or class but no CHECKS and no exemption."""
    return sorted(
        name
        for name, module in modules.items()
        if not hasattr(module, "CHECKS")
        and name not in NOT_CHECK_MODULES
        and any(
            not attr.startswith("_")
            and callable(value)
            and getattr(value, "__module__", None) == name
            for attr, value in vars(module).items()
        )
    )


def test_a_module_with_a_public_check_and_no_registration_is_found() -> None:
    """Codex row 3 on PR 5: discovery listed only modules that already had CHECKS."""
    fake = types.ModuleType("ml_checks.fake")
    exec("def assert_new(): pass\n", fake.__dict__)
    fake.assert_new.__module__ = "ml_checks.fake"
    assert _unregistered({"ml_checks.fake": fake}) == ["ml_checks.fake"]


@pytest.mark.scenario("A check in a nested package is found")
def test_discovery_finds_a_module_in_a_nested_package(tmp_path: Path) -> None:
    """Codex row 3 on PR 5: discovery listed only the top level, so a public check in
    `ml_checks/extra/checks.py` escaped registration and the empty-input cases."""
    pkg = tmp_path / "pkg"
    (pkg / "extra").mkdir(parents=True)
    for f in ("__init__.py", "top.py", "extra/__init__.py", "extra/checks.py"):
        (pkg / f).write_text("", encoding="utf-8")
    assert sorted(_module_names([str(pkg)], "pkg.")) == [
        "pkg.extra", "pkg.extra.checks", "pkg.top"
    ]  # fmt: skip


@pytest.mark.scenario("A check in a namespace package is found")
def test_discovery_finds_a_module_in_a_namespace_package(tmp_path: Path) -> None:
    """Codex, PR 5 row 3 (2026-12-11): a folder with no `__init__.py` is a namespace
    package Python imports all the same, and `pkgutil.iter_modules` didn't list it, so a
    public check in `ml_checks/extra/checks.py` there escaped registration."""
    pkg = tmp_path / "pkg"
    (pkg / "extra" / "deeper").mkdir(parents=True)
    (pkg / "__pycache__").mkdir()
    for f in ("__init__.py", "top.py", "extra/checks.py", "extra/deeper/more.py"):
        (pkg / f).write_text("", encoding="utf-8")
    (pkg / "__pycache__" / "top.cpython-312.py").write_text("", encoding="utf-8")
    assert sorted(_module_names([str(pkg)], "pkg.")) == [
        "pkg.extra", "pkg.extra.checks", "pkg.extra.deeper", "pkg.extra.deeper.more", "pkg.top"
    ]  # fmt: skip


def test_every_module_with_public_functions_registers_checks_or_says_why() -> None:
    import ml_checks

    names = _module_names(list(ml_checks.__path__), "ml_checks.")
    modules = {n: importlib.import_module(n) for n in names}
    assert set(NOT_CHECK_MODULES) <= set(modules), "an exemption names a module that is gone"
    assert _unregistered(modules) == [], (
        "these modules have public functions but no CHECKS: register them (then prove"
        " them) or add them to NOT_CHECK_MODULES with the reason"
    )
