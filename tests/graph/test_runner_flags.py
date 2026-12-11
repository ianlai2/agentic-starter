"""What the re-vendored agentgraph (`runner-hardening`) asks of every node's runner, and how the
experiment graph's wrappers answer: they forward what the wrapped runner declares (`unprobed`,
`runs_agent_code`, `refused_why`, the vendor), an undeclared answer stays the unsafe one, the
job node declares that it runs agent-written code, and nothing here opts in to `allow_full` or
`allow_unprobed` for every graph.

Can't observe: a real agent CLI's probe (agentgraph's `containment_probe.py`), or what an
operator passes on the command line of a launcher outside this repo.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
from agentgraph import Limits, Orchestrator
from agentgraph.core import RunContext
from agentgraph.runners.scripted import ScriptedRunner

from experiment_graph import gates
from experiment_graph.graph import EDGES, build
from experiment_graph.registry import Registry
from paths import REPO_ROOT


class Declares:
    """A stub runner that declares every flag agentgraph reads."""

    name = "stub"
    vendor = "acme"

    def __init__(self, unprobed: bool, runs_agent_code: bool, refused_why: str | None) -> None:
        self.unprobed = unprobed
        self.runs_agent_code = runs_agent_code
        self.refused_why = refused_why
        self.unprobed_why = "the stub's flags were never probed"


class Silent:
    """A stub runner that declares nothing at all."""

    name = "silent"


@pytest.mark.scenario("The wrappers forward what the runner declares")
@pytest.mark.parametrize(
    ("unprobed", "runs_agent_code", "refused_why"),
    [(False, False, None), (True, True, "codex on Windows is refused")],
)
def test_the_gate_forwards_what_its_runner_declares(
    unprobed: bool, runs_agent_code: bool, refused_why: str | None
) -> None:
    gate = gates.Gate(Declares(unprobed, runs_agent_code, refused_why), ["proposer"])
    assert gate.unprobed is unprobed
    assert gate.runs_agent_code is runs_agent_code
    assert gate.refused_why == refused_why
    assert gate.unprobed_why == "the stub's flags were never probed"
    assert gate.vendor == "acme"


@pytest.mark.scenario("The wrappers forward what the runner declares")
def test_an_undeclared_runner_gets_the_unsafe_answer_and_no_vendor() -> None:
    gate = gates.Gate(Silent(), ["proposer"])
    assert gate.unprobed is True
    assert gate.runs_agent_code is True
    assert gate.refused_why is None
    assert gate.vendor is None, "no fallback to 'local' for a wrapped runner without a vendor"


def _nodes(tmp_path: Path, make: Any) -> list[Any]:
    return build(
        make,
        repo=REPO_ROOT,
        change="c1",
        registry=Registry(tmp_path / "state" / "runs.db"),
        live_agents=True,
    )


def scripted(agent: str, permission: str) -> Any:
    runner = ScriptedRunner(lambda inp: {"notes": "", "send": [], "artifacts": [], "final": ""})
    runner.vendor = "anthropic" if agent == "implementer" else "openai"
    return runner


@pytest.mark.scenario("The job node declares that it runs agent-written code")
def test_the_job_node_declares_that_it_runs_agent_written_code(tmp_path: Path) -> None:
    nodes = {n.name: n for n in _nodes(tmp_path, scripted)}
    assert nodes["job"].runner.runs_agent_code is True
    assert nodes["job"].runner.unprobed is False, "the job starts no agent CLI"
    with pytest.raises(ValueError, match="runs code an agent wrote"):
        Orchestrator(list(nodes.values()), str(tmp_path / "m.db"), Limits())
    Orchestrator(list(nodes.values()), str(tmp_path / "m2.db"), Limits(allow_full=True))


@pytest.mark.scenario("The wrappers forward what the runner declares")
def test_an_unprobed_runner_is_refused_through_the_wrappers(tmp_path: Path) -> None:
    def make(agent: str, permission: str) -> Any:
        runner = scripted(agent, permission)
        if agent == "verifier":
            runner.unprobed = True
        return runner

    with pytest.raises(ValueError, match="verifier"):
        Orchestrator(_nodes(tmp_path, make), str(tmp_path / "m.db"), Limits(allow_full=True))


@pytest.mark.scenario("The wrappers forward what the runner declares")
def test_an_implementer_with_no_vendor_is_refused_through_the_wrappers(tmp_path: Path) -> None:
    def make(agent: str, permission: str) -> Any:
        runner = scripted(agent, permission)
        if agent == "implementer":
            runner.vendor = None
        return runner

    with pytest.raises(ValueError, match="no known vendor"):
        Orchestrator(_nodes(tmp_path, make), str(tmp_path / "m.db"), Limits(allow_full=True))


def _opt_ins(path: Path) -> list[tuple[str, int]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        (kw.arg, kw.lineno)
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        for kw in node.keywords
        if kw.arg in ("allow_full", "allow_unprobed")
    ]


@pytest.mark.scenario("The job node declares that it runs agent-written code")
def test_no_graph_opts_in_to_full_or_unprobed_for_everyone() -> None:
    """`build` and the gates never set the opt-ins; only the bounded live run's child does,
    for allow_full alone, because its job runs the implementer's commit."""
    found = {
        path.relative_to(REPO_ROOT).as_posix(): _opt_ins(path)
        for path in sorted((REPO_ROOT / "experiment_graph").glob("*.py"))
        if _opt_ins(path)
    }
    assert set(found) <= {"experiment_graph/live_child.py"}, found
    assert [arg for arg, _ in found.get("experiment_graph/live_child.py", [])] == ["allow_full"]


@pytest.mark.scenario("Worktrees keep their record outside the repo")
def test_worktrees_keep_their_record_in_the_state_directory(tmp_path: Path) -> None:
    state = tmp_path / "state"
    gate = gates.ImplementerGate(
        Declares(False, True, None),
        EDGES["implementer"],
        REPO_ROOT,
        registry=Registry(state / "runs.db"),
    )
    assert gate.worktrees().registry.is_relative_to(state)
    assert not gate.worktrees().registry.is_relative_to(REPO_ROOT)
    run = RunContext("r", "implementer", state_dir=str(tmp_path / "agentgraph-state"))
    assert gate.worktrees(run).registry.is_relative_to(tmp_path / "agentgraph-state"), (
        "the run's state directory, shared with agentgraph's own handoff"
    )
