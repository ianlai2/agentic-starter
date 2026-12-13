"""Loaded at start-up by each Python process a mutant's target starts: the mutant harness
puts this folder first on `PYTHONPATH` and names a file in `MUTANT_CHILD`. A process that
ends by an uncaught exception appends one JSON line there (its pid, the exception, whether
it is an assertion, and where it was raised), so the harness can see why a child exited, not
only that it did (codex's second round on PR 5, row 1). Then the `sitecustomize` this one
shadows, if any, runs as it would have."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TESTS = HERE.parent


def _record(kind: type[BaseException], value: BaseException, tb: object) -> None:
    last = tb
    while getattr(last, "tb_next", None) is not None:
        last = last.tb_next  # type: ignore[attr-defined]
    raised = Path(last.tb_frame.f_code.co_filename).resolve() if last is not None else Path()  # type: ignore[attr-defined]
    row = {
        "pid": os.getpid(),
        "exception": kind.__name__,
        "assertion": issubclass(kind, AssertionError),
        "in_tests": raised.is_relative_to(TESTS),
        "file": str(raised),
    }
    try:
        with open(os.environ["MUTANT_CHILD"], "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    except OSError:
        pass


def _install() -> None:
    previous = sys.excepthook

    def hook(kind: type[BaseException], value: BaseException, tb: object) -> None:
        _record(kind, value, tb)
        previous(kind, value, tb)  # type: ignore[arg-type]

    sys.excepthook = hook


def _chain() -> None:
    """Run the next `sitecustomize` on the path, the one this file shadows, never another copy
    of this hook: the harness runs its own tests in a copy, so a child there has two
    `mutant_child` folders on its path, and each copy ran the other, back and forth."""
    for entry in sys.path:
        if not entry or Path(entry).resolve().name == HERE.name:
            continue
        found = Path(entry) / "sitecustomize.py"
        if found.is_file():
            spec = importlib.util.spec_from_file_location("_shadowed_sitecustomize", found)
            if spec is not None and spec.loader is not None:
                spec.loader.exec_module(importlib.util.module_from_spec(spec))
            return


if os.environ.get("MUTANT_CHILD"):
    _install()
_chain()
