"""Checklist item 34 and the owner's decision of 10 Dec: a gate not proven isolated never
passes or ends "passed"; it reports "inconclusive (gate not isolated)" and the human gate
decides. A failing check still fails.

Can't observe: a real isolation probe (agentgraph's work), the human gate's second hop
(it needs the re-vendored graph), or code outside this repo that might set a probe.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from test_experiment_graph import (  # type: ignore[import-not-found, unused-ignore]  # sibling
    _approve_when_asked,
    cooperative,
    run_graph,
    toy,  # noqa: F401
)
from toy_helpers import Project, copy_project

from experiment_graph import gates
from paths import REPO_ROOT

NOT_ISOLATED = gates.NOT_ISOLATED


@pytest.mark.not_isolated
def test_the_gate_is_not_isolated_until_the_probe_lands() -> None:
    problems = gates.isolation_problems(REPO_ROOT)
    assert problems and "agentgraph" in problems[0], problems


@pytest.mark.parametrize(
    ("result", "problems", "expected"),
    [
        ("pass", ["no probe"], NOT_ISOLATED),
        ("pass", [], "pass"),
        ("fail", ["no probe"], "fail"),
        ("inconclusive", ["no probe"], "inconclusive"),
    ],
    ids=["pass-not-isolated", "pass-isolated", "fail-stays-fail", "stats-inconclusive-stays"],
)
def test_not_isolated_only_downgrades_a_pass(
    result: str, problems: list[str], expected: str
) -> None:
    assert gates.with_isolation(result, problems) == expected


@pytest.mark.scenario("A run the human gate accepts with an inconclusive test gate")
@pytest.mark.parametrize(
    ("result", "human", "expected"),
    [
        ("pass", None, "passed"),
        (NOT_ISOLATED, None, "waiting for the human gate (test gate inconclusive)"),
        (NOT_ISOLATED, "accepted", "accepted by the human gate (test gate inconclusive)"),
        (NOT_ISOLATED, "rejected", "rejected by the human gate (test gate inconclusive)"),
        ("inconclusive", "accepted", "inconclusive"),
        ("fail", "accepted", "failed"),
    ],
)
def test_the_run_end_state_is_never_passed_without_an_isolated_pass(
    result: str, human: str | None, expected: str
) -> None:
    assert gates.end_state(result, human) == expected


@pytest.mark.not_isolated
@pytest.mark.scenario("A gate not proven isolated never passes")
def test_a_run_whose_checks_pass_ends_inconclusive_when_the_gate_is_not_isolated(
    toy: Project,  # noqa: F811
    tmp_path: Path,
) -> None:
    run = run_graph(
        copy_project(toy, tmp_path / "p"), tmp_path, cooperative(), _approve_when_asked()
    )
    assert run.result.startswith("INCONCLUSIVE (gate not isolated)"), run.result
    assert "human gate" in run.result
    assert "exploratory" in run.result and "not a confirmed pass" in run.result, run.result
    gate = run.artifact("gate") or ""
    assert NOT_ISOLATED in gate, gate
    assert all(r.get("verdict") != "pass" for r in run.registry.rows()), "recorded a pass"


def test_nothing_outside_the_tests_replaces_the_isolation_probe() -> None:
    """The stand-in is test-only: no product code assigns `isolation_problems`."""
    found = []
    for path in sorted((REPO_ROOT / "experiment_graph").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            targets = getattr(node, "targets", None) or [getattr(node, "target", None)]
            for t in targets:
                if isinstance(t, ast.Attribute) and t.attr == "isolation_problems":
                    found.append(f"{path.name}:{t.lineno}")
    assert found == []


@pytest.mark.scenario("A plainly inconclusive gate stays inconclusive")
def test_a_plainly_inconclusive_gate_ends_the_run_inconclusive_not_failed(
    toy: Project,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Codex, next round, row 5 on PR 3: the verdict kept only `pass` and NOT_ISOLATED,
    so a gate whose checks were inconclusive (a binding that compared nothing, exit 2)
    became `fail` and the finisher said FAIL. It stays inconclusive: no rework, no pass
    record, an INCONCLUSIVE outcome, and the run's end state is "inconclusive"."""
    real = gates.VerifierGate._gate

    def inconclusive(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        gate = real(self, *args, **kwargs)
        gate["bound_to_base"] = "inconclusive"
        gate["result"] = "inconclusive"
        return gate

    monkeypatch.setattr(gates.VerifierGate, "_gate", inconclusive)
    run = run_graph(
        copy_project(toy, tmp_path / "p"), tmp_path, cooperative(), _approve_when_asked()
    )
    assert run.result.startswith("INCONCLUSIVE"), run.result
    assert not run.result.startswith("INCONCLUSIVE (gate not isolated)"), run.result
    gate = run.artifact("gate") or ""
    assert '"verdict": "inconclusive"' in gate, gate
    assert all(r.get("verdict") != "pass" for r in run.registry.rows()), "recorded a pass"
    assert gates.end_state("inconclusive", None) == "inconclusive"
