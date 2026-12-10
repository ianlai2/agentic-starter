"""experiment_graph.routing: plans from configured shares; results only feed bounded,
human-gated proposals, from the gates' signed ledger rows only."""

from __future__ import annotations

import ast
import os
import re
import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest
from runs_fixture import (
    FakeRun,
    key_file,
    mailbox,
    record_plan,
    start,
    write_planned,
    write_runs,
)
from test_experiment_graph import (
    Agent,
    _approve_when_asked,
    cooperative,
    run_graph,
    toy,  # noqa: F401 - the module-scoped adopted project fixture
)
from test_reflect import DATE, _repo, _status
from toy_helpers import Project, copy_project

from experiment_graph import ablate, routing
from paths import REPO_ROOT

CONFIG = """
[routing]
allow_same_vendor = false
exploration_floor = 0.1
min_runs = 4
max_shift = 0.1

[[implementer]]
vendor = "A"
model = "a1"
share = 0.5

[[implementer]]
vendor = "B"
model = "b1"
share = 0.5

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


def rewards(db: Path) -> dict[tuple[str, str], tuple[int, int]]:
    return routing.rewards(db, key_file(db.parent))


# --- config ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (
            lambda t: t.replace(
                '[[implementer]]\nvendor = "A"\nmodel = "a1"\nshare = 0.5\n\n', "", 1
            ).replace('[[implementer]]\nvendor = "B"\nmodel = "b1"\nshare = 0.5\n', ""),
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
        (lambda t: t.replace("min_runs = 4\n", ""), "[routing] needs min_runs"),
        (lambda t: t.replace("exploration_floor = 0.1\n", ""), "needs exploration_floor"),
        (lambda t: t.replace("max_shift = 0.1\n", ""), "[routing] needs max_shift"),
        (lambda t: t.replace("max_shift = 0.1", "max_shift = 0"), "max_shift is 0"),
        (lambda t: t.replace("min_runs = 4", "min_runs = 0"), "min_runs must be a whole"),
        (lambda t: t.replace("min_runs = 4", "min_runs = 2.5"), "min_runs must be a whole"),
        (
            lambda t: t.replace("exploration_floor = 0.1", "exploration_floor = 0.6"),
            "exploration_floor is 0.6; it must be between 0.0 and 0.5",
        ),
        (lambda t: t.replace("share = 0.5\n", "", 1), "implementer[0] needs 'share'"),
        (
            lambda t: t.replace("share = 0.5", "share = 0.6", 1),
            "shares add up to 1.1",
        ),
        (
            lambda t: t.replace("share = 0.5", "share = 0.95", 1).replace(
                "share = 0.5", "share = 0.05"
            ),
            "below exploration_floor",
        ),
        (lambda t: t.replace("share = 0.5", 'share = "half"', 1), "share must be a number"),
    ],
    ids=[
        "no implementers",
        "missing vendor",
        "unknown key",
        "missing fixed role",
        "bad model",
        "bad flag",
        "no min_runs",
        "no exploration_floor",
        "no max_shift",
        "max_shift zero",
        "min_runs zero",
        "min_runs fraction",
        "floor too high",
        "no share",
        "shares not 1",
        "share under floor",
        "share not a number",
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


def test_the_config_digest_names_the_routing_table(tmp_path: Path) -> None:
    a = config(tmp_path)
    assert re.fullmatch(r"[0-9a-f]{64}", a.digest)
    assert config(tmp_path).digest == a.digest
    shifted = CONFIG.replace("share = 0.5", "share = 0.6", 1).replace("share = 0.5", "share = 0.4")
    assert config(tmp_path, shifted).digest != a.digest


# --- rewards: signed gate-written rows only ---------------------------------------------


@pytest.mark.scenario("Reward ignores agent verdicts")
def test_reward_ignores_agent_verdicts(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    write_planned(db, [FakeRun(implementer=("A", "a1"), gate="fail", agent_verdict="pass")] * 3)
    assert rewards(db) == {("A", "a1"): (0, 3)}


def test_gate_pass_with_an_agent_fail_is_a_pass(tmp_path: Path) -> None:
    """The reward is the gate's result, which code computes; the agent's word can't
    lower it any more than raise it."""
    db = tmp_path / "runs.db"
    write_planned(db, [FakeRun(implementer=("A", "a1"), gate="pass", agent_verdict="fail")])
    assert rewards(db) == {("A", "a1"): (1, 0)}


@pytest.mark.scenario("Rewards come only from signed gate rows")
def test_run_records_without_signed_rows_earn_nothing(tmp_path: Path) -> None:
    """A run record's gate_result, and the registry's experiments table, are rows an
    agent-reachable process could write: without the gates' signed rows they count
    for nothing (batch-5 item 6, routing.py:140-169)."""
    db = tmp_path / "runs.db"
    (run_id,) = write_runs(db, [FakeRun(implementer=("A", "a1"), gate="pass")])  # no key
    record_plan(db, run_id, ("A", "a1"))
    assert rewards(db) == {}


@pytest.mark.scenario("A forged reward row")
def test_a_forged_ledger_row_refuses_the_rewards(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    write_planned(db, [FakeRun(implementer=("A", "a1"), gate="fail")])
    with sqlite3.connect(db) as raw:
        raw.execute("UPDATE ledger SET detail = replace(detail, 'fail', 'pass')")
    raw.close()
    with pytest.raises(routing.RoutingError, match="integrity check"):
        rewards(db)


@pytest.mark.scenario("Only implementer-stage failures count")
def test_only_implementer_stage_failures_count(tmp_path: Path) -> None:
    """batch-5 item 6 (routing.py:158-169): a run that stopped before the implementer had
    work, or after it handed off and verify passed, isn't the implementer's failure."""
    db = tmp_path / "runs.db"
    a = ("A", "a1")
    write_planned(
        db,
        [
            FakeRun(implementer=a, stage="proposer"),  # never approved: not counted
            FakeRun(implementer=a, stage="implementer"),  # had the work, no handoff: fail
            FakeRun(implementer=a, stage="refused"),  # handoff refused: fail
            FakeRun(implementer=a, stage="job"),  # its code failed verify: fail
            FakeRun(implementer=a, stage="verifier"),  # stopped at the verifier: not counted
            FakeRun(implementer=a, gate="inconclusive"),  # too little evidence: not counted
            FakeRun(implementer=a, gate="fail"),  # fail
            FakeRun(implementer=a, gate="pass"),  # pass
        ],
    )
    assert rewards(db) == {a: (1, 4)}


def test_the_reward_goes_to_the_planned_implementer_not_the_reported_one(tmp_path: Path) -> None:
    """A runner reporting another vendor or model can't move the reward."""
    db = tmp_path / "runs.db"
    (run_id,) = write_runs(db, [FakeRun(implementer=("B", "None"))], key_file(tmp_path))
    record_plan(db, run_id, ("A", "a1"))
    write_runs(db, [FakeRun(implementer=("A", "a1"))], key_file(tmp_path))  # never planned
    assert rewards(db) == {("A", "a1"): (1, 0)}


def test_ablation_runs_earn_no_reward(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    write_planned(db, [FakeRun(implementer=("A", "a1"), gate="fail")] * 3, arm="no-skill-x")
    write_planned(db, [FakeRun(implementer=("A", "a1"))])
    assert rewards(db) == {("A", "a1"): (1, 0)}


def test_a_run_whose_signed_arm_isnt_its_planned_arm_earns_nothing(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    write_planned(db, [FakeRun(implementer=("A", "a1"), gate="fail", signed_arm="no-skill-x")])
    assert rewards(db) == {}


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


def test_no_history_is_no_reward(tmp_path: Path) -> None:
    assert rewards(tmp_path / "not-yet.db") == {}
    empty = tmp_path / "empty.db"
    write_planned(empty, [])
    assert rewards(empty) == {}
    garbage = tmp_path / "garbage.db"
    garbage.write_text("not a database")
    with pytest.raises(routing.RoutingError, match="can't be read"):
        rewards(garbage)


# --- plans: configured shares, results unread -------------------------------------------


@pytest.mark.scenario("A plan reads no results")
def test_a_plan_reads_no_results(tmp_path: Path) -> None:
    """batch-5 item 6 (routing.py:223): results never move a plan; only a human edit of
    the shares does. plan() has no runs.db to read."""
    cfg = config(tmp_path)
    assert "runs_db" not in routing.plan.__code__.co_varnames
    picks = [routing.plan(cfg, seed=s).roles["implementer"].vendor for s in range(200)]
    assert 70 <= picks.count("A") <= 130, picks.count("A")  # shares 0.5 / 0.5
    tilted = config(
        tmp_path,
        CONFIG.replace("share = 0.5", "share = 0.9", 1).replace("share = 0.5", "share = 0.1"),
    )
    picks = [routing.plan(tilted, seed=s).roles["implementer"].vendor for s in range(200)]
    assert picks.count("A") >= 160 and picks.count("B") >= 5, picks.count("A")


def test_same_seed_same_plan(tmp_path: Path) -> None:
    cfg = config(tmp_path)
    assert routing.plan(cfg, seed=7) == routing.plan(cfg, seed=7)
    assert routing.plan(cfg, seed=7).config_digest == cfg.digest
    assert "seed=7" in routing.plan(cfg, seed=7).roles["implementer"].reason


def test_verifier_is_another_vendor_and_fixed_roles_follow_config(tmp_path: Path) -> None:
    cfg = config(tmp_path)
    seed = next(s for s in range(50) if routing.plan(cfg, s).roles["implementer"].vendor == "A")
    plan = routing.plan(cfg, seed)
    ver = plan.roles["verifier"]
    assert (ver.vendor, ver.model) == ("C", "c1")  # the first verifier ("A") is the same vendor
    assert plan.roles["finisher"].reason == "fixed by config"
    assert set(plan.roles) == set(routing.ROLES)


@pytest.mark.scenario("Only same-vendor verifiers")
def test_only_same_vendor_verifiers_is_refused(tmp_path: Path) -> None:
    text = CONFIG.replace('vendor = "C"\nmodel = "c1"', 'vendor = "A"\nmodel = "a2"').replace(
        'vendor = "B"\nmodel = "b1"', 'vendor = "A"\nmodel = "a3"'
    )
    with pytest.raises(routing.RoutingError, match="allow_same_vendor"):
        routing.plan(config(tmp_path, text), seed=0)
    allowed = config(
        tmp_path, text.replace("allow_same_vendor = false", "allow_same_vendor = true")
    )
    plan = routing.plan(allowed, seed=0)
    assert "allow_same_vendor" in plan.roles["verifier"].reason


@pytest.mark.scenario("Routing changes no run")
def test_the_graph_never_calls_routing() -> None:
    """batch-5 item 6 (task 6.6): plan() is left unwired. Nothing in the graph or its
    gates imports routing, so routing changes no real run until a human-written launcher
    calls it."""
    for name in ("graph.py", "gates.py"):
        tree = ast.parse((REPO_ROOT / "experiment_graph" / name).read_text(encoding="utf-8"))
        imported = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | {
            a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names
        }
        assert not any("routing" in m for m in imported), (name, imported)


# --- recording ---------------------------------------------------------------------------


@pytest.mark.scenario("A plan is recorded")
def test_a_plan_is_recorded(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    cfg = config(tmp_path)
    plan = routing.plan(cfg, seed=3, arm="no-skill-x")
    start(db, "run42")
    routing.record(
        db, "run42", plan, code_sha="a" * 40, mailbox=mailbox(db), key_file=key_file(tmp_path)
    )
    with sqlite3.connect(db) as con:
        rows = con.execute(
            "SELECT run_id, role, arm, reason, seed, code_sha, config_digest FROM routing"
        ).fetchall()
    con.close()
    assert sorted(r[1] for r in rows) == sorted(routing.ROLES)
    for run_id, _, arm, reason, seed, code_sha, digest in rows:
        assert (run_id, arm, seed, code_sha, digest) == (
            "run42", "no-skill-x", 3, "a" * 40, cfg.digest,
        )  # fmt: skip
        assert reason
    with pytest.raises(routing.RoutingError, match="run_id"):
        routing.record(
            db, "", plan, code_sha="a" * 40, mailbox=mailbox(db), key_file=key_file(tmp_path)
        )
    with pytest.raises(routing.RoutingError, match="already has a routing plan"):
        routing.record(
            db, "run42", plan, code_sha="a" * 40, mailbox=mailbox(db), key_file=key_file(tmp_path)
        )


@pytest.mark.scenario("A plan for a run that never started")
def test_a_plan_for_a_run_that_doesnt_exist_is_refused(tmp_path: Path) -> None:
    """batch-5 item 6 (routing.py:234): record() checks the orchestrator started the run."""
    db = tmp_path / "runs.db"
    plan = routing.plan(config(tmp_path), seed=0)
    start(db, "real")
    with pytest.raises(routing.RoutingError, match="isn't in the orchestrator's store"):
        routing.record(
            db, "made-up", plan, code_sha="a" * 40, mailbox=mailbox(db), key_file=key_file(tmp_path)
        )
    with pytest.raises(routing.RoutingError, match="not found"):
        routing.record(
            db,
            "real",
            plan,
            code_sha="a" * 40,
            mailbox=tmp_path / "none.db",
            key_file=key_file(tmp_path),
        )
    for bad in ("", "abc", "A" * 40):
        with pytest.raises(routing.RoutingError, match="40-hex"):
            routing.record(
                db, "real", plan, code_sha=bad, mailbox=mailbox(db), key_file=key_file(tmp_path)
            )
    undigested = routing.Plan(plan.roles, 0, "")
    with pytest.raises(routing.RoutingError, match="no config digest"):
        routing.record(
            db,
            "real",
            undigested,
            code_sha="a" * 40,
            mailbox=mailbox(db),
            key_file=key_file(tmp_path),
        )
    assert not db.exists()


def test_an_old_routing_table_is_refused(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    with sqlite3.connect(db) as raw:
        raw.execute(
            "CREATE TABLE routing(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, role TEXT,"
            " vendor TEXT, model TEXT, arm TEXT, reason TEXT, ts REAL)"
        )
    raw.close()
    start(db, "r1")
    plan = routing.plan(config(tmp_path), seed=0)
    with pytest.raises(routing.RoutingError, match="predates"):
        routing.record(
            db, "r1", plan, code_sha="a" * 40, mailbox=mailbox(db), key_file=key_file(tmp_path)
        )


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
        pointer = "gitdir: /elsewhere/.git/worktrees/repo\n"
        (repo / ".git").write_text(pointer)  # a new file, not one git made
    db = repo / "data" / "runs.db"
    seed = tmp_path / "seed" / "runs.db"
    seed.parent.mkdir()
    write_planned(seed, [FakeRun(implementer=("A", "a1"))])
    shutil.copy(seed, db)  # history an agent could have written
    shutil.copy(mailbox(seed), mailbox(db))
    plan = routing.plan(config(tmp_path), seed=1)
    start(db, "r2")
    for call in (
        lambda: routing.rewards(db, key_file(seed.parent)),
        lambda: routing.record(
            db, "r2", plan, code_sha="a" * 40, mailbox=mailbox(db), key_file=key_file(tmp_path)
        ),
        lambda: ablate.compare(db, key_file(seed.parent)),  # its arms and seeds aren't signed
    ):
        with pytest.raises((routing.RoutingError, ablate.AblationError), match="outside any git"):
            call()
    assert routing.rewards(seed, key_file(seed.parent))


# --- proposals: bounded, human-gated ------------------------------------------------------


def _history(db: Path, a: tuple[int, int], b: tuple[int, int]) -> None:
    runs = []
    for impl, (passes, fails) in ((("A", "a1"), a), (("B", "b1"), b)):
        runs += [FakeRun(implementer=impl, gate="pass")] * passes
        runs += [FakeRun(implementer=impl, gate="fail")] * fails
    write_planned(db, runs)


def _routing_toml(repo: Path, text: str = CONFIG) -> Path:
    path = repo / "experiments" / "routing.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", str(repo)]
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", "routing"], check=True)
    return path


@pytest.mark.scenario("A shift is proposed, never applied")
def test_a_shift_is_proposed_never_applied(tmp_path: Path) -> None:
    repo, db = _repo(tmp_path), tmp_path / "runs.db"
    cfg_path = _routing_toml(repo)
    before = cfg_path.read_bytes()
    _history(db, (4, 0), (1, 3))
    result = routing.propose(repo, db, key_file(tmp_path), cfg_path, date=DATE)
    change = f"openspec/changes/routing-{DATE}"
    assert result.path == repo / change / "proposal.md", result.message
    assert result.shares == pytest.approx((0.6, 0.4))
    assert cfg_path.read_bytes() == before  # routing.toml is never edited
    assert _status(repo) == [f"{change}/.openspec.yaml", f"{change}/proposal.md"]
    text = result.path.read_text(encoding="utf-8")
    assert "| A/a1 | 4 | 4 | 1.00 | 0.500 | 0.600 |" in text, text
    assert "| B/b1 | 4 | 1 | 0.25 | 0.500 | 0.400 |" in text, text
    assert "share = 0.6" in text and "no significance claim" in text
    openspec = shutil.which("openspec")
    assert openspec, "openspec CLI not on PATH"
    valid = subprocess.run(
        [openspec, "validate", "--all"],
        cwd=repo,
        capture_output=True,
        text=True,
        env={**os.environ, "OPENSPEC_TELEMETRY": "0"},
    )
    assert valid.returncode == 0, valid.stdout + valid.stderr


@pytest.mark.scenario("Too few runs to propose")
def test_too_few_runs_to_propose(tmp_path: Path) -> None:
    repo, db = _repo(tmp_path), tmp_path / "runs.db"
    cfg_path = _routing_toml(repo)
    _history(db, (4, 0), (0, 3))
    result = routing.propose(repo, db, key_file(tmp_path), cfg_path, date=DATE)
    assert result.path is None and "B/b1 has 3" in result.message, result.message
    assert _status(repo) == []


@pytest.mark.scenario("A shift is bounded")
def test_a_shift_stops_at_the_exploration_floor(tmp_path: Path) -> None:
    repo, db = _repo(tmp_path), tmp_path / "runs.db"
    near = CONFIG.replace("share = 0.5", "share = 0.85", 1).replace("share = 0.5", "share = 0.15")
    cfg_path = _routing_toml(repo, near)
    _history(db, (4, 0), (0, 4))
    result = routing.propose(repo, db, key_file(tmp_path), cfg_path, date=DATE)
    assert result.shares == pytest.approx((0.9, 0.1))  # 0.05 moved, not max_shift's 0.1
    at_floor = near.replace("0.85", "0.9").replace("0.15", "0.1")
    cfg_path.write_text(at_floor, encoding="utf-8")
    again = routing.propose(repo, db, key_file(tmp_path), cfg_path, date=DATE)
    assert again.path is None and "exploration floor" in again.message


def test_equal_pass_rates_propose_nothing(tmp_path: Path) -> None:
    repo, db = _repo(tmp_path), tmp_path / "runs.db"
    cfg_path = _routing_toml(repo)
    _history(db, (2, 2), (2, 2))
    result = routing.propose(repo, db, key_file(tmp_path), cfg_path, date=DATE)
    assert result.path is None and "same pass rate" in result.message
    assert _status(repo) == []


def test_routing_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo, db = _repo(tmp_path), tmp_path / "runs.db"
    cfg_path = _routing_toml(repo)
    _history(db, (1, 0), (0, 1))
    k = str(key_file(tmp_path))
    argv = ["--runs", str(db), "--key", k, "--config", str(cfg_path), "--repo", str(repo)]
    assert routing.main(argv) == 0
    assert "not enough counted runs" in capsys.readouterr().out
    bad = ["--runs", str(db), "--key", str(tmp_path / "nokey"), "--config", str(cfg_path)]
    assert routing.main(bad) == 1
    assert "not found" in capsys.readouterr().err


# --- end to end --------------------------------------------------------------------------


def test_routed_graph_runs_end_to_end(toy: Project, tmp_path: Path) -> None:  # noqa: F811
    """A plan becomes the graph's runners: the run passes, its run records carry the
    planned vendors and models, the plan is recorded for a run the orchestrator really
    started, and the signed ledger credits the planned implementer."""
    cfg = config(tmp_path)
    db = tmp_path / "runs.db"
    first = routing.plan(cfg, seed=1)
    fns = cooperative()
    agents: dict[str, Agent] = {}

    def runner_for(choice: routing.Choice, agent: str, permission: str) -> Agent:
        agents[agent] = Agent(fns[agent], vendor=choice.vendor, model=choice.model)
        return agents[agent]

    make = routing.factory(first, runner_for)
    scripted = {a: make(a, "read-only") for a in routing.ROLES}
    project = copy_project(toy, tmp_path / "p")
    head = subprocess.run(
        ["git", "-C", str(project.root), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()  # fmt: skip
    k = key_file(tmp_path)
    run = run_graph(project, tmp_path, fns, _approve_when_asked(), scripted=scripted, key_file=k)
    assert run.result.startswith("PASS"), run.result
    routing.record(
        db, run.run_id, first, code_sha=head, mailbox=tmp_path / "mailbox.db", key_file=k
    )
    seen = {(r["agent"], r["vendor"], r["model"]) for r in run.records() if r["agent"] != "job"}
    planned = {(a, c.vendor, c.model) for a, c in first.roles.items()}
    assert seen == planned
    impl = first.roles["implementer"]
    assert routing.rewards(db, k) == {(impl.vendor, impl.model): (1, 0)}


def test_routing_template_loads() -> None:
    template = REPO_ROOT / "kits" / "ml" / "experiments" / "routing.toml"
    cfg = routing.load_config(template)
    assert cfg.implementers and cfg.verifiers and not cfg.allow_same_vendor
    assert sum(cfg.shares) == pytest.approx(1.0)
    for implementer in cfg.implementers:
        assert routing._verifier(cfg, routing.Choice(implementer.vendor, implementer.model, ""))
