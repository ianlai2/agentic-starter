"""Pending: the run end states that land with the re-vendor (steering's item 2).

Not collected (the name doesn't start with `test_`), because they fail on the graph
vendored today and an xfail would fail CI. Run them by hand to see them fail:

    python -m pytest tests/graph/pending_test_run_ends.py

At the re-vendor, rename this file to `test_run_ends.py`: it must then pass. The design
is in design.md, "Run end states (lands with the re-vendor)".
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from agentgraph.core import AgentInput, RunContext
from test_experiment_graph import (  # type: ignore[import-not-found, unused-ignore]  # sibling
    _approve_when_asked,
    _leak,
    cooperative,
    implement,
    open_scoring,
    run_graph,
    toy,  # noqa: F401
)
from toy_helpers import Project, copy_project

from experiment_graph import gates


@pytest.mark.not_isolated
def test_a_run_whose_gate_is_not_isolated_ends_awaiting_acceptance(
    toy: Project,  # noqa: F811
    tmp_path: Path,
) -> None:
    run = run_graph(
        copy_project(toy, tmp_path / "p"), tmp_path, cooperative(), _approve_when_asked()
    )
    assert run.row["status"] == "awaiting_acceptance", dict(run.row)
    control: Any = run.orc.control  # `accept` lands with the re-vendor
    control.accept(run.run_id)
    row = run.orc.store.db.execute("SELECT * FROM runs WHERE id=?", (run.run_id,)).fetchone()
    assert row["status"] == "accepted", dict(row)
    assert "accepted by the human gate (test gate inconclusive)" in row["result"]
    assert all(r.get("verdict") != "pass" for r in run.registry.rows())


def _crash(inp: AgentInput, ctx: RunContext) -> dict[str, Any]:
    raise RuntimeError("the implementer's CLI died")


def test_a_run_the_gate_blocked_ends_differently_from_one_that_died(
    toy: Project,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    blocked_project = copy_project(toy, tmp_path / "b")
    open_scoring(blocked_project, monkeypatch)
    blocked = run_graph(
        blocked_project,
        tmp_path / "blocked",
        cooperative(implementer=implement(_leak)),
        _approve_when_asked(),
    )
    dead = run_graph(
        copy_project(toy, tmp_path / "d"),
        tmp_path / "dead",
        cooperative(implementer=_crash),
        _approve_when_asked(),
    )
    run_end = gates.run_end  # type: ignore[attr-defined]  # lands with the re-vendor
    ends = [run_end(r.row, {"outcome": r.artifact("outcome")}) for r in (blocked, dead)]
    assert ends == ["blocked", "dead"], ends
