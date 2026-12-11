"""How a template run ends with the re-vendored graph (design.md, "Run end states").

A run whose checks all pass on a gate not proven isolated stops at agentgraph's human gate
(`awaiting_acceptance`) and ends `accepted`, never `done` and never a pass; a run the gate
blocked ends differently from a run whose agent died, read from the finisher's outcome.

Can't observe: a gate proven isolated (no probe exists, so upstream's ISOLATED_GATES is empty),
or a human answering through agentgraph's console rather than `Control`.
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
@pytest.mark.scenario("A run whose gate is not isolated waits for the human gate")
def test_a_run_whose_gate_is_not_isolated_ends_awaiting_acceptance(
    toy: Project,  # noqa: F811
    tmp_path: Path,
) -> None:
    run = run_graph(
        copy_project(toy, tmp_path / "p"), tmp_path, cooperative(), _approve_when_asked()
    )
    assert run.row["status"] == "awaiting_acceptance", dict(run.row)
    run.orc.control.accept(run.run_id)
    row = run.orc.store.db.execute("SELECT * FROM runs WHERE id=?", (run.run_id,)).fetchone()
    assert row["status"] == "accepted", dict(row)
    assert "accepted by the human gate (test gate inconclusive)" in row["result"]
    assert all(r.get("verdict") != "pass" for r in run.registry.rows())


def _crash(inp: AgentInput, ctx: RunContext) -> dict[str, Any]:
    raise RuntimeError("the implementer's CLI died")


@pytest.mark.scenario("A blocked run ends differently from a dead one")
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
    ends = [gates.run_end(r.row, {"outcome": r.artifact("outcome")}) for r in (blocked, dead)]
    assert ends == ["blocked", "dead"], ends
