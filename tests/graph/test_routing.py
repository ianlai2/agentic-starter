"""experiment_graph.routing: the implementer is chosen from the gate's results only."""

from __future__ import annotations

import re
import shutil
import sqlite3
from pathlib import Path

import pytest
from agentgraph.core.records import RunRecords
from runs_fixture import FakeRun, write_planned, write_runs
from test_experiment_graph import (
    Agent,
    _approve_when_asked,
    cooperative,
    run_graph,
    toy,  # noqa: F401 - the module-scoped adopted project fixture
)
from toy_helpers import Project, copy_project

from experiment_graph import routing
from paths import REPO_ROOT

CONFIG = """
[routing]
allow_same_vendor = false

[[implementer]]
vendor = "A"
model = "a1"

[[implementer]]
vendor = "B"
model = "b1"

[[verifier]]
vendor = "A"
model = "a-check"

[[verifier]]
vendor = "C"
model = "c1"

[fixed]
coordinator = { vendor = "A", model = "a1" }
proposer = { vendor = "A", model = "a1" }
finisher = { vendor = "C", model = "c1" }
"""


def config(tmp_path: Path, text: str = CONFIG) -> routing.Config:
    path = tmp_path / "routing.toml"
    path.write_text(text, encoding="utf-8")
    return routing.load_config(path)


# --- config ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (
            lambda t: t.replace('[[implementer]]\nvendor = "A"\nmodel = "a1"\n\n', "", 1).replace(
                '[[implementer]]\nvendor = "B"\nmodel = "b1"\n', ""
            ),
            "implementer",
        ),
        (lambda t: t.replace('vendor = "B"\n', "", 1), "implementer[1] needs 'vendor'"),
        (lambda t: t + "\n[surprise]\nx = 1\n", "unknown key 'surprise'"),
        (lambda t: t.replace("finisher = ", "judge = "), "fixed needs 'finisher'"),
        (
            lambda t: t.replace('model = "c1"\n', "model = 7\n", 1),
            "verifier[1] 'model' must be a non-empty string",
        ),
        (
            lambda t: t.replace("allow_same_vendor = false", 'allow_same_vendor = "no"'),
            "allow_same_vendor must be true or false",
        ),
    ],
    ids=[
        "no implementers",
        "missing vendor",
        "unknown key",
        "missing fixed role",
        "bad model",
        "bad flag",
    ],
)
def test_routing_config_is_validated(tmp_path: Path, change, message: str) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(routing.RoutingError, match=re.escape(message)):
        config(tmp_path, change(CONFIG))


def test_empty_and_unparseable_config(tmp_path: Path) -> None:
    with pytest.raises(routing.RoutingError, match="is empty"):
        config(tmp_path, "")
    with pytest.raises(routing.RoutingError, match="can't be parsed"):
        config(tmp_path, "[[implementer]\n")
    with pytest.raises(routing.RoutingError, match="not found"):
        routing.load_config(tmp_path / "missing.toml")


# --- rewards -----------------------------------------------------------------------------


@pytest.mark.scenario("Reward ignores agent verdicts")
def test_reward_ignores_agent_verdicts(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    write_planned(db, [FakeRun(implementer=("A", "a1"), gate="fail", agent_verdict="pass")] * 3)
    assert routing.rewards(db) == {("A", "a1"): (0, 3)}


def test_unreached_verifier_counts_as_a_failure(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    write_planned(
        db, [FakeRun(implementer=("A", "a1"), gate=None), FakeRun(implementer=("A", "a1"))]
    )
    assert routing.rewards(db) == {("A", "a1"): (1, 1)}


@pytest.mark.scenario("Unfinished runs count as failures")
def test_unfinished_planned_runs_count_as_failures(tmp_path: Path) -> None:
    """Review blocker 2: budget spent, a dead letter or the watchdog stops a run before
    the finisher; it is still a run the implementer didn't pass."""
    db = tmp_path / "runs.db"
    write_planned(db, [FakeRun(implementer=("A", "a1"), gate=None, finished=False)] * 4)
    write_planned(db, [FakeRun(implementer=("A", "a1"), gate="pass", finished=False)])
    write_planned(db, [FakeRun(implementer=("A", "a1"))])
    assert routing.rewards(db) == {("A", "a1"): (1, 5)}


def test_the_reward_goes_to_the_planned_implementer_not_the_reported_one(tmp_path: Path) -> None:
    """A runner reporting another vendor or model can't move the reward."""
    db = tmp_path / "runs.db"
    (run_id,) = write_runs(db, [FakeRun(implementer=("B", "None"))])
    roles = {r: routing.Choice("A", "a1", "test") for r in routing.ROLES}
    routing.record(db, run_id, routing.Plan(roles, 0))
    write_runs(db, [FakeRun(implementer=("A", "a1"))])  # never planned: not counted
    assert routing.rewards(db) == {("A", "a1"): (1, 0)}


def test_gate_pass_with_an_agent_fail_is_a_pass(tmp_path: Path) -> None:
    """The reward is the gate's result, which code computes; the agent's word can't
    lower it any more than raise it."""
    db = tmp_path / "runs.db"
    write_planned(db, [FakeRun(implementer=("A", "a1"), gate="pass", agent_verdict="fail")])
    assert routing.rewards(db) == {("A", "a1"): (1, 0)}


def test_a_verifier_call_that_did_not_end_ok_gives_no_gate_result(tmp_path: Path) -> None:
    """A rejected verifier call still carries the fields it was given; its `pass` must not
    reach the reward (review: only an `ok` verifier call counts)."""
    db = tmp_path / "runs.db"
    write_planned(db, [FakeRun(implementer=("A", "a1"), verifier_outcome="invalid_action")])
    assert routing.rewards(db) == {("A", "a1"): (0, 1)}


def test_ablation_runs_earn_no_reward(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    write_planned(db, [FakeRun(implementer=("A", "a1"), gate="fail")] * 3, arm="no-skill-x")
    write_planned(db, [FakeRun(implementer=("A", "a1"))])
    assert routing.rewards(db) == {("A", "a1"): (1, 0)}


def test_vendor_spelling_doesnt_make_a_verifier_independent(tmp_path: Path) -> None:
    """ " a " is vendor A: it can't verify A's work, so the next verifier is chosen."""
    text = CONFIG.replace('vendor = "A"\nmodel = "a-check"', 'vendor = " a "\nmodel = "a-check"')
    assert text != CONFIG
    chosen = routing._verifier(config(tmp_path, text), routing.Choice("A", "a1", ""))
    assert (chosen.vendor, chosen.model) == ("C", "c1"), chosen
    alone = text.replace('vendor = "C"\nmodel = "c1"', 'vendor = "a"\nmodel = "c1"')
    with pytest.raises(routing.RoutingError, match="other than the implementer"):
        routing._verifier(config(tmp_path, alone), routing.Choice("A", "a1", ""))


def test_duplicate_candidates_are_refused(tmp_path: Path) -> None:
    text = CONFIG.replace(
        "[[verifier]]", '[[implementer]]\nvendor = "a"\nmodel = "a1"\n\n[[verifier]]', 1
    )
    with pytest.raises(routing.RoutingError, match="more than once"):
        config(tmp_path, text)


@pytest.mark.parametrize("records", ["empty table", "no table"])
def test_a_plan_counts_before_any_run_record_lands(tmp_path: Path, records: str) -> None:
    """Review of efe2e5a: the orchestrator writes a run record only after a call returns,
    so a run planned while the first one's first call is running (or killed during it)
    left run_records empty, and its plan was ignored: A was picked again as untried."""
    db = tmp_path / "runs.db"
    if records == "empty table":
        RunRecords(str(db)).close()  # type: ignore[no-untyped-call]
    roles = {r: routing.Choice("fixed", "m", "fixed by config") for r in routing.ROLES}
    roles["implementer"] = routing.Choice("A", "a1", "test")
    routing.record(db, "run1", routing.Plan(roles, 0))
    assert routing.rewards(db) == {("A", "a1"): (0, 1)}
    chosen = routing.plan(config(tmp_path), db, seed=0).roles["implementer"]
    assert (chosen.vendor, chosen.model) == ("B", "b1"), chosen


def test_no_history_is_no_reward(tmp_path: Path) -> None:
    assert routing.rewards(tmp_path / "not-yet.db") == {}
    empty = tmp_path / "empty.db"
    write_planned(empty, [])
    assert routing.rewards(empty) == {}
    garbage = tmp_path / "garbage.db"
    garbage.write_text("not a database")
    with pytest.raises(routing.RoutingError, match="can't be read"):
        routing.rewards(garbage)


# --- plans -------------------------------------------------------------------------------


@pytest.mark.scenario("Untried candidate first")
def test_untried_candidate_first(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    write_planned(db, [FakeRun(implementer=("A", "a1"))] * 5)
    plan = routing.plan(config(tmp_path), db, seed=0)
    assert (plan.roles["implementer"].vendor, plan.roles["implementer"].model) == ("B", "b1")
    assert "untried" in plan.roles["implementer"].reason


@pytest.mark.scenario("Better implementer is preferred")
def test_better_implementer_is_preferred(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    write_planned(
        db,
        [FakeRun(implementer=("A", "a1"), gate="pass")] * 8
        + [FakeRun(implementer=("B", "b1"), gate="fail")] * 8,
    )
    cfg = config(tmp_path)
    picks = {routing.plan(cfg, db, seed=s).roles["implementer"].vendor for s in range(20)}
    assert picks == {"A"}


def test_close_candidates_are_both_explored(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    write_planned(
        db,
        [FakeRun(implementer=("A", "a1"), gate=g) for g in ("pass", "fail")]
        + [FakeRun(implementer=("B", "b1"), gate=g) for g in ("pass", "fail")],
    )
    cfg = config(tmp_path)
    picks = {routing.plan(cfg, db, seed=s).roles["implementer"].vendor for s in range(40)}
    assert picks == {"A", "B"}


def test_same_seed_same_plan(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    write_planned(db, [FakeRun(implementer=("A", "a1"), gate=g) for g in ("pass", "fail")])
    write_planned(db, [FakeRun(implementer=("B", "b1"), gate="pass")])
    cfg = config(tmp_path)
    assert routing.plan(cfg, db, seed=7) == routing.plan(cfg, db, seed=7)


def test_verifier_is_another_vendor_and_fixed_roles_follow_config(tmp_path: Path) -> None:
    plan = routing.plan(config(tmp_path), tmp_path / "none.db", seed=0)
    impl, ver = plan.roles["implementer"], plan.roles["verifier"]
    assert impl.vendor == "A"  # untried, first in config order
    assert (ver.vendor, ver.model) == ("C", "c1")  # the first verifier ("A") is the same vendor
    assert plan.roles["finisher"].reason == "fixed by config"
    assert set(plan.roles) == set(routing.ROLES)


@pytest.mark.scenario("Only same-vendor verifiers")
def test_only_same_vendor_verifiers_is_refused(tmp_path: Path) -> None:
    text = CONFIG.replace('vendor = "C"\nmodel = "c1"', 'vendor = "A"\nmodel = "a2"').replace(
        'vendor = "B"\nmodel = "b1"', 'vendor = "A"\nmodel = "a3"'
    )
    with pytest.raises(routing.RoutingError, match="allow_same_vendor"):
        routing.plan(config(tmp_path, text), tmp_path / "none.db", seed=0)
    allowed = config(
        tmp_path, text.replace("allow_same_vendor = false", "allow_same_vendor = true")
    )
    plan = routing.plan(allowed, tmp_path / "none.db", seed=0)
    assert "allow_same_vendor" in plan.roles["verifier"].reason


# --- recording ---------------------------------------------------------------------------


@pytest.mark.scenario("A plan is recorded")
def test_a_plan_is_recorded(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    plan = routing.plan(config(tmp_path), db, seed=3, arm="no-skill-x")
    routing.record(db, "run42", plan)
    with sqlite3.connect(db) as con:
        rows = con.execute(
            "SELECT run_id, role, vendor, model, arm, reason FROM routing"
        ).fetchall()
    assert sorted(r[1] for r in rows) == sorted(routing.ROLES)
    assert all(r[0] == "run42" and r[4] == "no-skill-x" and r[5] for r in rows), rows
    with pytest.raises(routing.RoutingError, match="run_id"):
        routing.record(db, "", plan)


@pytest.mark.scenario("A registry inside a work tree")
@pytest.mark.parametrize("git", ["dir", "file"], ids=["main checkout", "linked worktree"])
def test_a_registry_inside_a_git_work_tree_is_refused(tmp_path: Path, git: str) -> None:
    """An implementer works in a git worktree; a runs.db anywhere under a work tree is a
    file an agent could reach and write its own reward into (batch-4 defect 3)."""
    repo = tmp_path / "repo"
    (repo / "data").mkdir(parents=True)
    if git == "dir":
        (repo / ".git").mkdir()
    else:
        (repo / ".git").write_text("gitdir: /elsewhere/.git/worktrees/repo\n")
    db = repo / "data" / "runs.db"
    write_planned(tmp_path / "seed.db", [FakeRun(implementer=("A", "a1"))])
    shutil.copy(tmp_path / "seed.db", db)  # history an agent could have written
    for call in (
        lambda: routing.rewards(db),
        lambda: routing.plan(config(tmp_path), db, seed=1),
        lambda: routing.record(db, "r2", routing.plan(config(tmp_path), tmp_path / "ok.db", 1)),
    ):
        with pytest.raises(routing.RoutingError, match="outside any git work tree"):
            call()
    outside = tmp_path / "state" / "runs.db"
    routing.record(outside, "r2", routing.plan(config(tmp_path), outside, seed=1))
    assert routing.rewards(outside)


def test_routed_graph_runs_end_to_end(toy: Project, tmp_path: Path) -> None:  # noqa: F811
    """A plan becomes the graph's runners: the run passes, its run records carry the
    planned vendors and models, and the next plan learns from it."""
    cfg = config(tmp_path)
    db = tmp_path / "runs.db"
    first = routing.plan(cfg, db, seed=1)
    fns = cooperative()
    agents: dict[str, Agent] = {}

    def runner_for(choice: routing.Choice, agent: str, permission: str) -> Agent:
        agents[agent] = Agent(fns[agent], vendor=choice.vendor, model=choice.model)
        return agents[agent]

    make = routing.factory(first, runner_for)
    scripted = {a: make(a, "read-only") for a in routing.ROLES}
    run = run_graph(
        copy_project(toy, tmp_path / "p"), tmp_path, fns, _approve_when_asked(), scripted=scripted
    )
    assert run.result.startswith("PASS"), run.result
    routing.record(db, run.run_id, first)
    seen = {(r["agent"], r["vendor"], r["model"]) for r in run.records() if r["agent"] != "job"}
    planned = {(a, c.vendor, c.model) for a, c in first.roles.items()}
    assert seen == planned
    assert routing.rewards(db) == {("A", "a1"): (1, 0)}
    assert routing.plan(cfg, db, seed=1).roles["implementer"].vendor == "B"  # B is untried


def test_routing_template_loads() -> None:
    template = REPO_ROOT / "kits" / "ml" / "experiments" / "routing.toml"
    cfg = routing.load_config(template)
    assert cfg.implementers and cfg.verifiers and not cfg.allow_same_vendor
    for implementer in cfg.implementers:
        assert routing._verifier(cfg, routing.Choice(implementer.vendor, implementer.model, ""))
