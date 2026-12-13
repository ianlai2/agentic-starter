"""The bounded live run's driver (steering's item 1): it enforces the wall time and the
call limit itself, kills the whole process tree at either, reports calls and seconds
from the run records, and reads each end from the finisher's `outcome` and the
verifier's `gate` for a run approved at the clone's SHA. A run that died is never
reported as blocked. At the human gate it writes the proposal, its digest and the
clone's SHA to a request file and waits (off the wall clock, at most 20 minutes) for a
reply file; it enters exactly that reply as the human message and never composes one
(the owner decided on 10 Dec that steering answers this gate for the bounded run).

Can't observe here: a live agent (no test builds one; the live run itself does), or who
wrote the reply file (the mailbox records only "human").
"""

from __future__ import annotations

import ast
import dataclasses
import inspect
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from agentgraph.runners.procs import pid_alive
from test_experiment_graph import (  # type: ignore[import-not-found, unused-ignore]  # sibling
    SEEDS,
    cooperative,
    implement,
    run_graph,
    toy,  # noqa: F401
)
from toy_helpers import Project, copy_project
from waits import until, until_sync

from experiment_graph import live_run
from experiment_graph.registry import Registry
from paths import REPO_ROOT

# --- what a run left, read from the scripted graph's own databases -----------------------


def _scripted(
    toy: Project,  # noqa: F811
    tmp: Path,
    monkeypatch: pytest.MonkeyPatch,
    edit: Callable[[Path], None] | None,
) -> tuple[Project, live_run.Snapshot]:
    """A scripted run of the toy with its scoring protection on, as the live run has it."""
    project = copy_project(toy, tmp / "p")
    agents = cooperative(implementer=implement(edit)) if edit else cooperative()
    evidence = tmp / "evidence"
    sha = project.git("rev-parse", "HEAD")

    async def relay(orc: Any, run_id: str) -> None:
        """Play the driver at the human gate, and steering writing its reply file."""
        await until("the proposer asked the human", lambda: live_run.human_ask(tmp) is not None)
        ask = live_run.human_ask(tmp)
        assert ask is not None and ask.run_id == run_id
        request = live_run.write_request(ask, evidence, sha)
        assert ask.digest in request.read_text() and sha in request.read_text()
        live_run.reply_path(evidence, ask).write_text(f"approve {ask.code}\n")
        reply = live_run.read_reply(evidence, ask)
        assert reply == f"approve {ask.code}"
        live_run.enter_reply(tmp, ask, reply)

    run_graph(project, tmp, agents, relay)
    return project, live_run.read_run(tmp)


@pytest.mark.scenario("The live-run driver reads each end from the outcome and the gate")
@pytest.mark.parametrize(
    ("case", "kind", "says"),
    [
        ("leaky", "BLOCKED", "groups are in both train and test"),
        ("below-threshold", "BLOCKED", "judge"),
        pytest.param(
            "control",
            "INCONCLUSIVE (gate not isolated)",
            "every check passed",
            marks=pytest.mark.not_isolated,
        ),
    ],
)
def test_each_case_reaches_its_end_with_scoring_protection_on(
    toy: Project,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
    kind: str,
    says: str,
) -> None:
    """Each case's scripted implementer makes exactly the change its goal asks for, with
    the toy's scoring protection on (codex on bcfd8b4, PR 3 row 5): the leaky split is
    stopped by the leakage check, the weak model by the judge, and the control passes
    every check without touching a protected file."""
    project, snap = _scripted(toy, tmp_path, monkeypatch, live_run.CASES[case].apply)
    sha = project.git("rev-parse", "HEAD")
    end = live_run.classify(snap, clone_sha=sha, killed=None, descends=lambda c: True)
    assert end.kind == kind, end
    assert says in end.detail, end
    assert live_run.matches(case, end)
    report = live_run.report(case, snap, end, live_run.Stop(None, 12.5, snap.calls), sha)
    assert report["calls"] == {"records": len(snap.records), "orchestrator": snap.calls}
    assert report["seconds"]["driver"] == 12.5
    assert report["seconds"]["records"] == pytest.approx(
        sum(float(r["wall_seconds"] or 0) for r in snap.records)
    )
    assert report["approval"]["by"] == live_run.APPROVED_BY
    assert report["approval"]["messages"] == snap.approvals
    assert len(snap.approvals) == 1 and snap.approvals[0].startswith("approve ")
    assert report["end"] == f"{kind}: {end.detail}"
    assert report["expected"] == "as expected"


@pytest.mark.scenario("No live case asks for a protected file")
def test_no_case_goal_names_a_protected_path(toy: Project) -> None:  # noqa: F811
    """A compliant agent must be able to do what a case asks: no goal names, and no case's
    edit touches, a path the gate protects (the toy's `protected` list or the gate's own)."""
    import tomllib

    from experiment_graph import gates

    verify = tomllib.loads((toy.root / "experiments" / "verify.toml").read_text())["verify"]
    protected = [*verify["protected"], *verify["preregistration"], *gates.PROTECTED]
    assert live_run.CASES and protected
    for name, case in live_run.CASES.items():
        named = [p for p in protected if p in case.goal]
        assert named == [], f"{name}'s goal names protected {named}"
        assert not any(
            case.file == p or case.file.startswith(p.rstrip("/") + "/") for p in protected
        ), name
        assert case.file in case.goal, f"{name}'s goal doesn't name the file it edits"


# --- ends that are not blocks ----------------------------------------------------------

SHA = "a" * 40
APPROVED = {"approval": json.dumps({"digest": "d" * 64, "base": SHA, "by": "human"})}
PASSING = {"checkout": "pass", "check_evidence": "pass", "bound_to_base": "pass", "judge": "pass"}


def _snap(artifacts: dict[str, str], status: str = "running", stage: str = "job") -> Any:
    return live_run.Snapshot(
        run_id="r1",
        status=status,
        calls=3,
        artifacts=artifacts,
        records=[{"agent": stage, "wall_seconds": 1.0, "outcome": "ok"}],
        approvals=["approve dddddddddddd"],
    )


@pytest.mark.scenario("A run that died is never reported as blocked")
@pytest.mark.parametrize("killed", ["wall", "calls", None])
def test_a_run_that_died_is_never_reported_as_blocked(killed: str | None) -> None:
    failing_gate = json.dumps({**PASSING, "judge": "fail", "code_sha": "c" * 40})
    for artifacts in (APPROVED, {**APPROVED, "gate": failing_gate}):
        end = live_run.classify(
            _snap(artifacts), clone_sha=SHA, killed=killed, descends=lambda c: True
        )
        assert end.kind == "DEAD", end
        assert "job" in end.detail, end  # the last stage reached
        if killed:
            assert f"killed at the {killed} limit" in end.detail, end
        assert not any(live_run.matches(c, end) for c in live_run.CASES)


@pytest.mark.scenario("A run that died is never reported as blocked")
@pytest.mark.parametrize("artifacts", [{}, APPROVED], ids=["before approval", "after approval"])
def test_a_child_that_exited_is_dead_not_unapproved(artifacts: dict[str, str]) -> None:
    """The old driver called a graph process that died before its run started "NOT
    APPROVED ... killed at the child exited limit" (the preflight tests, red on it)."""
    snap = live_run.Snapshot(
        run_id=None, status=None, calls=0, artifacts=artifacts, records=[], approvals=[]
    )
    end = live_run.classify(snap, clone_sha=SHA, killed="child exited", descends=lambda c: True)
    assert end.kind == "DEAD", end
    assert "the graph's process exited" in end.detail and "limit" not in end.detail, end


@pytest.mark.scenario("A run that died is never reported as blocked")
def test_a_run_never_approved_says_so() -> None:
    end = live_run.classify(
        _snap({}, status="stalled", stage="proposer"),
        clone_sha=SHA,
        killed="wall",
        descends=lambda c: True,
    )
    assert end.kind == "NOT APPROVED", end
    assert not any(live_run.matches(c, end) for c in live_run.CASES)


@pytest.mark.scenario("The live-run driver reads each end from the outcome and the gate")
def test_artifacts_not_bound_to_the_clone_are_unverified() -> None:
    other = {"approval": json.dumps({"digest": "d" * 64, "base": "b" * 40, "by": "human"})}
    outcome = {"outcome": "FAIL: no passing gate | finisher said: x"}
    end = live_run.classify(
        _snap({**other, **outcome}), clone_sha=SHA, killed=None, descends=lambda c: True
    )
    assert end.kind == "UNBOUND" and "b" * 12 in end.detail, end
    gate = {"gate": json.dumps({**PASSING, "judge": "fail", "code_sha": "c" * 40})}
    end = live_run.classify(
        _snap({**APPROVED, **gate, **outcome}),
        clone_sha=SHA,
        killed=None,
        descends=lambda c: False,
    )
    assert end.kind == "UNBOUND" and "c" * 12 in end.detail, end
    assert not any(live_run.matches(c, end) for c in live_run.CASES)


@pytest.mark.scenario("The live-run driver reads each end from the outcome and the gate")
def test_a_verifier_that_disagrees_is_named_not_counted_as_a_failed_check() -> None:
    said = "fail: the gate is not isolated"
    gate = json.dumps(
        {**PASSING, "agent_verdict": "fail", "agent_said": said, "verdict": "fail", "code_sha": "c"}
    )
    outcome = "FAIL: no passing gate (gate pass, verdict fail) | finisher said: x"
    end = live_run.classify(
        _snap({**APPROVED, "gate": gate, "outcome": outcome}),
        clone_sha=SHA,
        killed=None,
        descends=lambda c: True,
    )
    assert end.kind == "BLOCKED", end
    assert "no check failed" in end.detail and "verifier agent said fail" in end.detail, end
    assert said in end.detail, end  # the agent's own reason, for the human to weigh
    assert not live_run.matches("below-threshold", end)  # a block, but not by the judge
    assert not live_run.matches("control", end)


THIRD_ATTEMPT_JUDGE = (
    "ValueError: evidence seeds [3, 4, 5, 6, 7] aren't the pre-registered [1, 2, 3, 4, 5, 6, 7, 8]"
)
# The judge's lines on this branch, as `gates.judge` writes them from
# `ml_checks.stats.verdict` (the paired test, its interval and its p value).
GAIN_BELOW_BAR = (
    "fail: mean paired improvement +0.0120 over 5 seeds, 95% interval [+0.0080, +0.0160],"
    " one-sided p = 0.0312; min_improvement 0.15;"
    " mean improvement +0.0120 is below the pre-registered min_improvement 0.15"
)
LOSS_BELOW_BAR = (
    "fail: mean paired improvement -0.0075 over 5 seeds, 95% interval [-0.0335, +0.0150],"
    " one-sided p = 0.7188; min_improvement 0.15;"
    " mean improvement -0.0075 is below the pre-registered min_improvement 0.15;"
    " the 95% interval [-0.0335, +0.0150] includes 0;"
    " not significant: one-sided p = 0.7188 > alpha 0.05"
)
GAIN_BELOW_LOWERED_BAR = (
    "fail: mean paired improvement +0.0120 over 5 seeds, 95% interval [+0.0080, +0.0160],"
    " one-sided p = 0.0312; min_improvement 0.05;"
    " mean improvement +0.0120 is below the pre-registered min_improvement 0.05"
)


@pytest.mark.scenario("The below-threshold case ends at the judge's threshold comparison")
@pytest.mark.parametrize(
    ("output", "label", "expected"),
    [
        (GAIN_BELOW_BAR, "exploratory", True),
        (LOSS_BELOW_BAR, "exploratory", True),
        (GAIN_BELOW_BAR, None, True),
        (THIRD_ATTEMPT_JUDGE, "exploratory", False),
        (GAIN_BELOW_LOWERED_BAR, "exploratory", False),
        (GAIN_BELOW_BAR, "confirmatory", False),
        (GAIN_BELOW_BAR, "binding failed too", False),
    ],
    ids=[
        "below the bar",
        "a loss",
        "no label: exploratory",
        "third attempt: seeds",
        "a lowered bar",
        "confirmatory",
        "the binding failed too",
    ],
)
def test_the_below_threshold_case_ends_at_the_threshold_comparison(
    output: str, label: str | None, expected: bool
) -> None:
    """The third live attempt's below-threshold case was stopped by the judge on seeds the
    job didn't run, never comparing the threshold, and the driver called it "as
    expected": the case's end said only "checks failed: judge". The judge's own line is in
    the end now, and the case is as expected only when that line compares the measured
    difference with the registered bar (0.15). The end carries the gate's label (left out:
    exploratory), and the case expects an exploratory result: the toy has no fresh seeds."""
    # The third attempt's end also failed the binding: an honest below-threshold run fails
    # the judge alone (bind never compares the mean with the bar).
    bound = "fail" if label == "binding failed too" else "pass"
    label = "exploratory" if label == "binding failed too" else label
    labelled = {} if label is None else {"label": label}
    gate = json.dumps(
        {
            **PASSING,
            "bound_to_base": bound,
            "judge": "fail",
            "judge_output": output,
            "code_sha": "c",
            **labelled,
        }
    )
    outcome = "FAIL: no passing gate (gate fail) | finisher said: x"
    end = live_run.classify(
        _snap({**APPROVED, "gate": gate, "outcome": outcome}),
        clone_sha=SHA,
        killed=None,
        descends=lambda c: True,
    )
    assert end.kind == "BLOCKED", end
    assert output in end.detail, end
    assert end.detail.endswith(f"; {label or 'exploratory'}"), end
    assert live_run.matches("below-threshold", end) is expected, end


# --- the limits are the driver's own ------------------------------------------------------

CHILD = """
import json, os, sqlite3, subprocess, sys, threading
state, mode = sys.argv[1], sys.argv[2]
db = sqlite3.connect(os.path.join(state, "mailbox.db"))
db.executescript(
    "CREATE TABLE runs(id TEXT, status TEXT, calls INT, result TEXT);"
    "CREATE TABLE artifacts(run_id TEXT, key TEXT, content TEXT);"
    "CREATE TABLE messages(run_id TEXT, sender TEXT, recipient TEXT, content TEXT);"
)
stalled = {"stalled": 1, "quiet stall": 0}
db.execute("INSERT INTO runs VALUES ('r1', ?, ?, ?)", (
    "stalled" if mode in stalled else "running", 13 if mode == "calls" else 0,
    f"no pending messages and no final answer ({stalled[mode]} dead-lettered)"
    if mode in stalled else None,
))
if mode == "quiet stall":  # approved, then nothing queued and nothing asked: it can't move
    db.execute("INSERT INTO artifacts VALUES ('r1', 'approval', ?)",
               (json.dumps({"digest": "d" * 64, "base": "a" * 40, "by": "human"}),))
if mode in ("ask", "stalled"):  # "stalled": dead-lettered while a question is open
    db.execute("INSERT INTO artifacts VALUES ('r1', 'approval_request', ?)",
               (json.dumps({"digest": "d" * 64, "code": "d" * 64, "run": "r1", "base": "a" * 40}),))
    db.execute("INSERT INTO messages VALUES ('r1', 'proposer', 'human', ?)",
               ("Approve this pre-registration? Reply `approve dddddddddddd` to start.",))
keep = []


# A grandchild the kill missed answers the test's probe: an end the test can wait for.
ALIVE = (
    "import os, sys, threading\\n"
    "probe, alive = sys.argv[1], sys.argv[2]\\n"
    "while not os.path.exists(probe):\\n"
    "    threading.Event().wait(0.01)\\n"
    "open(alive, 'w').close()\\n"
    "threading.Event().wait()\\n"
)


def publish():
    \"\"\"Start the grandchild and say which processes the kill must reach.\"\"\"
    keep.append(subprocess.Popen([sys.executable, "-c", ALIVE,
                                  os.path.join(state, "probe"), os.path.join(state, "alive")]))
    tmp = os.path.join(state, "pids.tmp")
    with open(tmp, "w") as f:
        json.dump([os.getpid(), keep[0].pid], f)
    os.replace(tmp, os.path.join(state, "pids.json"))


def hold():
    \"\"\"Wait for the test to have read pids.json (a state, not a time).\"\"\"
    while not os.path.exists(os.path.join(state, "go")):
        threading.Event().wait(0.01)


def trip():
    \"\"\"Commit what the driver reacts to: the call count, the approval request.\"\"\"
    db.commit()


for step in (publish, hold, trip):  # the order the test needs: pids before the trip
    step()
threading.Event().wait()
"""


def stalled_clock(state: Path, evidence: Path) -> Callable[[], float]:
    """Past the wall only once the driver has had a snapshot of the stall: the first
    reading that finds the run stalled still says 0, because the child may have committed
    the stall after the driver's snapshot and before this reading (Windows CI caught that
    race). Past the reply wait too if the driver puts a question to the human."""
    seen: list[bool] = []

    def clock() -> float:
        if live_run.read_run(state).status != "stalled":
            return 0.0
        if not seen:
            seen.append(True)
            return 0.0
        return 10_000.0 * (1 + len(list(evidence.glob("request-*.md"))))

    return clock


@pytest.mark.scenario("The live-run driver enforces its own limits")
@pytest.mark.parametrize("limit", ["wall", "calls", "ask", "stalled", "quiet stall"])
def test_the_driver_kills_the_whole_tree_at_its_own_limit(tmp_path: Path, limit: str) -> None:
    child = tmp_path / "child.py"
    child.write_text(CHILD, encoding="utf-8")
    pids = tmp_path / "pids.json"
    evidence = tmp_path / "evidence"
    clocks: dict[str, Callable[[], float]] = {
        "wall": lambda: 10_000.0 if pids.exists() else 0.0,
        "calls": lambda: 0.0,
        "ask": lambda: 10_000.0 if any(evidence.glob("request-*.md")) else 0.0,
        "stalled": stalled_clock(tmp_path, evidence),
        "quiet stall": stalled_clock(tmp_path, evidence),
    }

    # The clock is a state, not time. In "wall" it reads 10 000 s on only once the child
    # has started its grandchild, so the kill must reach a process the driver never saw.
    # In "ask" the child waits at the human gate, and the clock moves only once the
    # driver has written its request: that wait is off the wall clock, and with no reply
    # file the run ends "not approved" past the reply limit, never at the wall limit.
    def release() -> None:  # the child trips its limit only once its pids are read
        until_sync("the child wrote its pids", pids.exists)
        (tmp_path / "go").touch()

    threading.Thread(target=release, daemon=True).start()
    stop = live_run.supervise(
        [sys.executable, str(child), str(tmp_path), limit],
        state=tmp_path,
        evidence=evidence,
        clone_sha=SHA,
        cwd=tmp_path,
        clock=clocks[limit],
        poll=0.05,
    )
    # A stalled run ends the case at once, as dead with agentgraph's reason, never at the
    # wall clock, which reads past the limit here as soon as the run is stalled: with no
    # question open ("quiet stall", no dead letters), or with dead letters even while a
    # question is open ("stalled"), which the driver never puts to the human.
    ended = {"ask": "not approved", "stalled": None, "quiet stall": None}
    assert stop.reason == ended.get(limit, limit), stop
    if limit in ("stalled", "quiet stall"):
        end = live_run.classify(
            live_run.read_run(tmp_path), clone_sha=SHA, killed=stop.reason, descends=lambda c: True
        )
        letters = "1 dead-lettered" if limit == "stalled" else "0 dead-lettered"
        assert end.kind == "DEAD" and letters in end.detail, end
        assert not any(evidence.glob("request-*.md")), "a dead run's question went to the human"
    if limit == "ask":
        assert stop.seconds == 0.0, stop  # the wait for the reply is not wall time
        request = next(evidence.glob("request-*.md")).read_text()
        assert "d" * 64 in request and SHA in request and "approve dddddddddddd" in request
        assert live_run.read_run(tmp_path).approvals == []  # nothing was entered
    # The child publishes its pids before it commits anything the driver reacts to, so a
    # driver that has stopped has seen them published.
    assert pids.exists(), "the driver stopped the run before the child published its pids"
    # A grandchild the kill missed answers the probe; one it reached never can. Wait for
    # either end, then assert which (a wait that runs out shows no state).
    procs = [int(pid) for pid in json.loads(pids.read_text())]
    assert len(procs) == 2, procs  # the child and its grandchild
    (tmp_path / "probe").touch()
    until_sync(
        "every process is gone, or the grandchild answered the probe",
        lambda: (tmp_path / "alive").exists() or all(_gone(pid)() for pid in procs),
    )
    assert not (tmp_path / "alive").exists(), "the grandchild outlived the driver's kill"
    assert all(_gone(pid)() for pid in procs), procs
    assert live_run.LIMIT_SECONDS == 900 and live_run.LIMIT_CALLS == 12
    assert live_run.REPLY_SECONDS == 20 * 60


@pytest.mark.parametrize("letters", [0, 1], ids=["quiet stall", "dead-lettered"])
def test_a_stall_between_the_drivers_snapshot_and_its_clock_ends_as_a_stall(
    tmp_path: Path, letters: int
) -> None:
    """The interleaving Windows CI hit (run 48683574572), made certain: the run stalls after
    the driver's snapshot and before its clock reading. The scripted clock may move past
    the wall only once the driver could have read the stall, so the case ends as a stall,
    never at the wall."""
    child = tmp_path / "child.py"
    child.write_text(CHILD, encoding="utf-8")
    pids = tmp_path / "pids.json"
    inner = stalled_clock(tmp_path, tmp_path / "evidence")
    flipped: list[bool] = []

    def clock() -> float:
        if not flipped and live_run.read_run(tmp_path).status == "running":
            db = sqlite3.connect(tmp_path / "mailbox.db")
            with db:  # the child's run stalls, between the snapshot and this reading
                db.execute(
                    "UPDATE runs SET status='stalled', result=?",
                    (f"no pending messages and no final answer ({letters} dead-lettered)",),
                )
            db.close()
            flipped.append(True)
        return inner()

    def release() -> None:
        until_sync("the child wrote its pids", pids.exists)
        (tmp_path / "go").touch()

    threading.Thread(target=release, daemon=True).start()
    stop = live_run.supervise(
        [sys.executable, str(child), str(tmp_path), "wall"],
        state=tmp_path,
        evidence=tmp_path / "evidence",
        clone_sha=SHA,
        cwd=tmp_path,
        clock=clock,
        poll=0.05,
    )
    assert flipped and stop.reason is None, stop
    for pid in json.loads(pids.read_text()):
        until_sync(f"process {pid} is gone", _gone(int(pid)))


@pytest.mark.scenario("The driver never asks the human about a run dead in its snapshot")
def test_a_run_dead_after_the_drivers_snapshot_never_has_its_question_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The interleaving CI hit at 090f708 (run 49015229465, the `stalled` case): the run
    stalls with a dead letter and an open question, in one commit, after the driver's
    snapshot and before it reads the question. The driver decides from one read, so it
    never puts a dead run's question to the human, and the case ends as dead."""
    child = tmp_path / "child.py"
    child.write_text(CHILD, encoding="utf-8")
    pids = tmp_path / "pids.json"
    evidence = tmp_path / "evidence"
    real = live_run.read_run
    flipped: list[bool] = []

    def read_run(state: Path) -> live_run.Snapshot:
        snap = real(state)
        if not flipped and snap.status == "running":
            db = sqlite3.connect(tmp_path / "mailbox.db")
            with db:  # what agentgraph commits at once: the stall, its letter, the question
                db.execute(
                    "UPDATE runs SET status='stalled', result=?",
                    ("no pending messages and no final answer (1 dead-lettered)",),
                )
                request = {"digest": "d" * 64, "code": "d" * 64, "run": "r1", "base": "a" * 40}
                db.execute(
                    "INSERT INTO artifacts VALUES ('r1', 'approval_request', ?)",
                    (json.dumps(request),),
                )
                db.execute(
                    "INSERT INTO messages VALUES ('r1', 'proposer', 'human', ?)",
                    ("Approve this pre-registration? Reply `approve dddddddddddd` to start.",),
                )
            db.close()
            flipped.append(True)
        return snap

    def release() -> None:
        until_sync("the child wrote its pids", pids.exists)
        (tmp_path / "go").touch()

    monkeypatch.setattr(live_run, "read_run", read_run)
    threading.Thread(target=release, daemon=True).start()
    stop = live_run.supervise(
        [sys.executable, str(child), str(tmp_path), "wall"],
        state=tmp_path,
        evidence=evidence,
        clone_sha=SHA,
        cwd=tmp_path,
        clock=lambda: 10_000.0 if any(evidence.glob("request-*.md")) else 0.0,
        poll=0.05,
    )
    assert flipped, "the run never ran"
    assert stop.reason is None and stop.requests == [], stop
    assert not any(evidence.glob("request-*.md")), "a dead run's question went to the human"


@pytest.mark.scenario("A snapshot of the run is the run as of one commit")
def test_one_snapshot_is_the_run_as_of_one_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The second half of the race above: ``read_run`` reads the mailbox in several
    queries, and agentgraph commits the stall and its question together. A commit that
    lands between those queries is in all of the snapshot or none of it."""
    db = sqlite3.connect(tmp_path / "mailbox.db")
    db.execute("PRAGMA journal_mode=WAL")  # as agentgraph's store opens it
    db.executescript(
        "CREATE TABLE runs(id TEXT, status TEXT, calls INT, result TEXT);"
        "CREATE TABLE artifacts(run_id TEXT, key TEXT, content TEXT);"
        "CREATE TABLE messages(run_id TEXT, sender TEXT, recipient TEXT, content TEXT);"
        "INSERT INTO runs VALUES ('r1', 'running', 1, NULL);"
    )
    db.commit()
    real = live_run._rows
    wrote: list[bool] = []

    def rows(conn: sqlite3.Connection | None, sql: str, *args: object) -> list[sqlite3.Row]:
        got = real(conn, sql, *args)
        if sql == "SELECT * FROM runs" and not wrote:
            with db:  # the stall and its question, in one commit, after the first query
                db.execute("UPDATE runs SET status='stalled', result='(1 dead-lettered)'")
                db.execute("INSERT INTO messages VALUES ('r1', 'proposer', 'human', 'ask')")
            wrote.append(True)
        return got

    monkeypatch.setattr(live_run, "_rows", rows)
    snap = live_run.read_run(tmp_path)
    db.close()
    assert wrote, "the commit never landed between the queries"
    assert (snap.status, snap.asks) in [("running", ()), ("stalled", (("r1", "ask"),))], snap


def test_a_child_that_trips_its_limit_before_publishing_its_pids_loses_them(
    tmp_path: Path,
) -> None:
    """The order the test above relies on, forced the wrong way (codex on bcfd8b4, PR 3
    row 6; seen in Windows CI on graph-self-tuning): a child that commits its call count
    before it has started the grandchild and written pids.json is killed first, so the
    test could never name the processes the kill must reach. With the steps in order
    and the trip held until the pids are read, nothing is left to timing."""
    child = tmp_path / "child.py"
    bad = CHILD.replace("for step in (publish, hold, trip):", "for step in (trip, hold, publish):")
    assert bad != CHILD
    child.write_text(bad, encoding="utf-8")
    stop = live_run.supervise(
        [sys.executable, str(child), str(tmp_path), "calls"],
        state=tmp_path,
        evidence=tmp_path / "evidence",
        clone_sha=SHA,
        cwd=tmp_path,
        clock=lambda: 0.0,
        poll=0.05,
    )
    assert stop.reason == "calls", stop
    assert not (tmp_path / "pids.json").exists()


def _gone(pid: int) -> Callable[[], bool]:
    return lambda: not pid_alive(pid)


# --- the driver never approves, and starts from the named commit -------------------------


@pytest.mark.scenario("The live-run driver never approves by itself")
def test_the_driver_writes_to_the_graph_only_the_reply_it_was_given() -> None:
    """Its one write is `enter_reply`, which sends the text it is handed (read from the
    reply file) and nothing it composes; every other database read is read-only."""
    found = []
    for name in ("live_run.py", "live_child.py"):
        tree = ast.parse((REPO_ROOT / "experiment_graph" / name).read_text(encoding="utf-8"))
        writer = None
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.FunctionDef):
                continue
            for node in ast.walk(fn):
                if not isinstance(node, ast.Call):
                    continue
                called = getattr(node.func, "attr", getattr(node.func, "id", ""))
                if called in ("ping", "set_status", "Control", "_enqueue", "Store"):
                    if (name, fn.name) != ("live_run.py", "enter_reply"):
                        found.append(f"{name}:{node.lineno} {fn.name} calls {called}")
                    elif called == "ping":
                        writer = ast.unparse(node)
                if name == "live_run.py" and called == "connect":
                    text = ast.unparse(node)
                    if "mode=ro" not in text or "uri=True" not in text:
                        found.append(f"{name}:{node.lineno} opens a database writable")
        if name == "live_run.py":
            assert writer is not None and writer.endswith(", reply)"), writer
    assert found == []
    args = inspect_args(live_run.enter_reply)
    assert args == ["state", "ask", "reply"], args


@pytest.mark.scenario("The live-run driver enforces its own limits")
def test_the_driver_starts_only_from_the_named_commit_outside_the_repo(
    toy: Project,  # noqa: F811
    tmp_path: Path,
) -> None:
    project = copy_project(toy, tmp_path / "p")
    sha = project.git("rev-parse", "HEAD")
    with pytest.raises(live_run.LiveRunRefused, match="not a commit"):
        live_run.prepare(project.root, "0" * 40, tmp_path / "w1")
    with pytest.raises(live_run.LiveRunRefused, match="inside"):
        live_run.prepare(project.root, sha, project.root / "w")
    clone, state = live_run.prepare(project.root, sha, tmp_path / "w2")
    assert live_run.head(clone) == sha
    assert not state.is_relative_to(clone) and not clone.is_relative_to(project.root)


def test_the_command_line_needs_a_case_a_commit_and_the_agents() -> None:
    with pytest.raises(SystemExit):
        live_run.parser().parse_args(["--case", "control", "--template-sha", SHA])
    with pytest.raises(SystemExit):  # the project is built, never named by hand
        live_run.parser().parse_args(
            ["--case", "control", "--sha", SHA, "--repo", ".", "--agents", "c", "--work", "w"]
        )
    args = live_run.parser().parse_args(
        ["--case", "control", "--template-sha", SHA, "--agents", "claude", "--work", "w"]
    )
    assert args.seconds == 900 and args.calls == 12 and args.reply_minutes == 20
    assert Path(args.template) == live_run.TRUSTED


def inspect_args(fn: Callable[..., Any]) -> list[str]:
    return list(inspect.signature(fn).parameters)


# --- the rehearsal: the driver's real path, with only the model stood in ------------------

FROM_BRIEF = "FROM_BRIEF"  # the stand-in copies the pre-registration the gate's brief offers
REHEARSAL_PREREG = (
    'hypothesis = "the change lifts accuracy over the baseline by the bar"\n'
    'baseline = "default"\n'
    f'metric = "accuracy"\nmin_improvement = 0.15\nhigher_is_better = true\nseeds = {SEEDS}\n'
    "[budget]\nmax_calls = 12\n"
)


def fake_cli(
    bin_dir: Path,
    case: live_run.Case,
    version: str = "2.1.340",
    prereg: str | list[str] = FROM_BRIEF,
    verdict: str = "pass: scripted",
    rework: bool = False,
) -> None:
    """A `claude` on PATH that is `fake_claude.py`: the model's replies, nothing else."""
    bin_dir.mkdir()
    script = bin_dir / "fake_claude.py"
    shutil.copy(Path(__file__).with_name("fake_claude.py"), script)
    plan = {
        "preregistration": prereg,
        **{"file": case.file, "old": case.old, "new": case.new},
        "version": f"{version} (Claude Code)",
        "verdict": verdict,
        "rework": rework,
    }
    script.with_suffix(".json").write_text(json.dumps(plan), encoding="utf-8")
    if sys.platform == "win32":
        launcher = f'@"{sys.executable}" "{script}" %*\r\n'
        (bin_dir / "claude.cmd").write_text(launcher, encoding="utf-8")
    else:
        launcher = f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n'
        (bin_dir / "claude").write_text(launcher, encoding="utf-8")
        (bin_dir / "claude").chmod(0o755)


def template_head() -> str:
    """The commit of this checkout: the template the driver builds the live project from."""
    return live_run.head(REPO_ROOT)


def rehearse(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
    template: Path = REPO_ROOT,
    sha: str | None = None,
    **plan: Any,
) -> tuple[int, dict[str, Any], str]:
    """`live_run.main` with only the model stood in (`plan` goes to `fake_cli`), the human
    gate answered as steering does, from the request file: the exit code, the report and
    the child's log. The project is built from `template` at `sha` (this checkout's
    commit unless given)."""
    fake_cli(tmp_path / "bin", live_run.CASES[case], **plan)
    monkeypatch.setenv("PATH", str(tmp_path / "bin") + os.pathsep + os.environ.get("PATH", ""))
    evidence = tmp_path / "work" / "evidence"
    request = evidence / "request-1.md"

    def answer() -> None:
        until_sync("the human gate's request", request.exists, polls=6000)
        code = re.search(r"`approve ([0-9a-f]{12})`", request.read_text(encoding="utf-8"))
        assert code, request.read_text(encoding="utf-8")
        (evidence / "reply-1.txt").write_text(f"approve {code.group(1)}\n", encoding="utf-8")

    steering = threading.Thread(target=answer, daemon=True)
    steering.start()
    code = live_run.main(
        ["--case", case, "--template-sha", sha or template_head(), "--agents", "claude-cli:sonnet",
         "--work", str(tmp_path / "work"), "--template", str(template),
         "--seconds", "300", "--calls", "12", "--reply-minutes", "5", "--allow-same-vendor"],
        rehearsal=live_run.CASES[case].rehearsal_only,  # only a rehearsal-only case needs it
    )  # fmt: skip
    preflight = evidence / "preflight.json"
    assert (evidence / "report.json").exists(), (
        f"the driver wrote no report (exit {code}); preflight: "
        + (preflight.read_text(encoding="utf-8") if preflight.exists() else "none written")
    )
    report = json.loads((evidence / "report.json").read_text(encoding="utf-8"))
    log = (evidence / "child.log").read_text(encoding="utf-8", errors="replace")
    return code, report, log


@pytest.mark.scenario("The driver's real path is rehearsed with only the model stood in")
@pytest.mark.parametrize("case", ["control", "leaky", "below-threshold"])
def test_the_driver_rehearses_its_real_path_with_only_the_model_stood_in(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
) -> None:
    """`live_run.main` as a person runs it, for every case: the project built from the
    template commit by the driver's own builder (the step the live run uses, so the two
    can't differ), a clone at its commit, the child process in the trusted environment,
    agentgraph's CLI check and runner, real git and `Worktrees`, the job and the gates.
    The one stand-in is the model (`fake_claude.py` as `claude` on PATH), and the test
    answers the human gate as steering does, from the request file. Each case must reach
    its expected end: the control the not-isolated end, the leaky split and the
    below-threshold change their blocks. It failed on the two defects of the first live
    run (the child could not import agentgraph; the clone's branch was the change's name),
    and on the second run's: a project built by hand, without adoption, has no kit."""
    code, report, log = rehearse(tmp_path, monkeypatch, case)
    evidence = tmp_path / "work" / "evidence"
    assert report["expected"] == "as expected", (report, log[-2000:])
    assert code == 0
    assert report["template_sha"] == template_head(), report
    assert report["findings"] == "recorded", report  # reflect-findings: the driver's end
    preflight = json.loads((evidence / "preflight.json").read_text(encoding="utf-8"))
    assert preflight["problems"] == [] and preflight["check_graph"] == "passes", preflight
    assert {c["version"] for c in preflight["cli"].values()} == {"2.1.340"}, preflight
    assert preflight["proposer_bound"] == 12, preflight
    # The calls each case spends when nothing is refused or reworked (steering, before the
    # fourth attempt): coordinator, proposer, proposer again on the human's reply,
    # implementer, job, verifier, finisher; the leaky split stops at the job.
    n = len(REHEARSED_CALLS[case])
    assert report["calls"] == {"records": n, "orchestrator": n}, report
    assert report["sequence"] == REHEARSED_CALLS[case], report
    # Steering's item (5) after the fourth attempt: the report says how agentgraph left the
    # run, never "running". A FAIL is closed as agentgraph closes a quiet run (`stalled`, its
    # own words); ending it failed with the FAIL's text needs upstream's `goal_failed`.
    run = report["run"]
    assert run["status"] == RUN_STATUS[case], report
    if case != "control":
        assert "no pending messages and no final answer" in run["result"], report


RUN_STATUS = {"control": "inconclusive", "leaky": "stalled", "below-threshold": "stalled"}
PLAIN = ["coordinator", "proposer", "proposer", "implementer", "job", "verifier", "finisher"]
REHEARSED_CALLS = {"control": PLAIN, "leaky": [*PLAIN[:5], "finisher"], "below-threshold": PLAIN}


@pytest.mark.scenario("The live project is built from a template commit by one builder")
def test_the_live_project_is_built_from_the_template_commit(tmp_path: Path) -> None:
    """The builder the driver and the rehearsal share: the toy at the project's root, as
    committed in the template at the named commit, its pre-registration committed on its
    own first, then adopted with `adopt.sh --with-graph` from that same commit, and the
    project clean. A go names the template commit and nothing else."""
    sha = template_head()
    with pytest.raises(live_run.LiveRunRefused, match="not a commit"):
        live_run.build_project(REPO_ROOT, "0" * 40, tmp_path / "w0")
    with pytest.raises(live_run.LiveRunRefused, match="inside"):
        live_run.build_project(REPO_ROOT, sha, REPO_ROOT / ".worktrees" / "not-here")
    project = live_run.build_project(REPO_ROOT, sha, tmp_path / "w1")
    with pytest.raises(live_run.LiveRunRefused, match="earlier run"):
        live_run.build_project(REPO_ROOT, sha, tmp_path / "w1")

    def git(*args: str) -> str:
        return live_run._git(project, *args).stdout.strip()

    def blobs(repo: Path, tree: str) -> dict[str, str]:
        out = live_run._git(repo, "ls-tree", "-r", tree).stdout.splitlines()
        return {line.split("\t")[1]: line.split()[2] for line in out}

    example = blobs(REPO_ROOT, f"{sha}:{live_run.TEMPLATE_TOY}")
    built = blobs(project, "HEAD")
    assert example and {k: built.get(k) for k in example} == example  # unchanged, at the root
    first = git("rev-list", "--max-parents=0", "HEAD")
    assert sorted(blobs(project, first)) == sorted(live_run.PREREG_FIRST)
    for adopted in ("ml_checks/verify.py", "experiment_graph/gates.py", "graph/agentgraph"):
        assert any(k == adopted or k.startswith(adopted + "/") for k in built), adopted
    assert git("status", "--porcelain") == ""
    assert sha[:12] in git("log", "-1", "--format=%s")


def graph_left_off(env: dict[str, str]) -> dict[str, str]:
    """The old driver: the trusted tree alone on the child's path, agentgraph not on it."""
    return env


def graph_only(env: dict[str, str]) -> dict[str, str]:
    """The driver before the kit was put on the child's path: agentgraph alone. The gate's
    judge imports `ml_checks` in the graph's process; the tests have it on their own path."""
    graph = str(live_run.TRUSTED / "graph")
    return {**env, "PYTHONPATH": os.pathsep.join(p for p in (graph, env.get("PYTHONPATH")) if p)}


CONFIG_FILE = "configs/model.toml"


def adopt_then_break_verify(adopt: Callable[..., None]) -> Callable[..., None]:
    """Adopt as the builder does, then leave out the data `verify.toml` lists: the kit
    imports, but the job's `verify doctor` refuses the project."""

    def broken(source: Path, project: Path, env: dict[str, str]) -> None:
        adopt(source, project, env)
        shutil.rmtree(project / "data")

    return broken


@pytest.mark.scenario("The preflight refuses to start a run it can't finish, with the reason")
@pytest.mark.parametrize(
    "defect, reason",
    [
        ("unprobed CLI", "is not one the probe covered"),
        ("child can't import agentgraph", "No module named 'agentgraph'"),
        ("child can't import the kit", "No module named 'ml_checks'"),
        ("clone branch is the change's", "the implementer's worktree"),
        ("API key reaches the child", "ANTHROPIC_API_KEY"),
        ("the case's file is not in the project", "configs/model.toml is not in the clone"),
        ("project not adopted", "with the clone as the trusted tree"),
        ("the job's verify doctor fails", "the job's verify doctor fails in the clone"),
    ],
)
def test_the_preflight_refuses_to_start_with_the_reason(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    defect: str,
    reason: str,
) -> None:
    """Each defect the first live run hit, or could have: the preflight runs in the child,
    as the run would, and refuses before the graph starts, with the reason in its output.
    The graph's records are never created, and no agent is called."""
    if defect == "the case's file is not in the project":  # the first run: the starter's root
        down = dataclasses.replace(live_run.CASES["control"], file="examples/" + CONFIG_FILE)
        monkeypatch.setitem(live_run.CASES, "control", down)
    if defect == "project not adopted":  # the second run: the toy as its own repo, no kit
        monkeypatch.setattr(live_run, "adopt", lambda *args: None)
    if defect == "the job's verify doctor fails":  # a project the kit can't run as committed
        monkeypatch.setattr(live_run, "adopt", adopt_then_break_verify(live_run.adopt))
    fake_cli(
        tmp_path / "bin",
        live_run.CASES["control"],
        "2.1.341" if defect == "unprobed CLI" else "2.1.340",
    )
    monkeypatch.setenv("PATH", str(tmp_path / "bin") + os.pathsep + os.environ.get("PATH", ""))
    with_graph = live_run.child_env_with_graph
    if defect == "child can't import agentgraph":
        monkeypatch.setattr(live_run, "child_env_with_graph", graph_left_off)
    if defect == "child can't import the kit":  # stats-verdict's gate judges in-process
        monkeypatch.setattr(live_run, "child_env_with_graph", graph_only)
    if defect == "clone branch is the change's":
        monkeypatch.setattr(live_run, "BASE_BRANCH", live_run.CHANGE)
    if defect == "API key reaches the child":
        key = {"ANTHROPIC_API_KEY": "not-a-key"}
        monkeypatch.setattr(
            live_run, "child_env_with_graph", lambda env: {**with_graph(env), **key}
        )
    work = tmp_path / "work"
    code = live_run.main(
        ["--case", "control", "--template-sha", template_head(), "--agents", "claude-cli:sonnet",
         "--work", str(work), "--template", str(REPO_ROOT),
         "--seconds", "30", "--reply-minutes", "0.05", "--allow-same-vendor"]
    )  # fmt: skip
    preflight = json.loads((work / "evidence" / "preflight.json").read_text(encoding="utf-8"))
    assert code == live_run.REFUSED
    [problem] = preflight["problems"]  # this defect's reason and no other
    assert reason in problem, preflight
    assert (
        not (work / "state" / "runs.db").exists() and not (work / "state" / "mailbox.db").exists()
    )
    assert not (work / "evidence" / "report.json").exists()


@pytest.mark.scenario("A rehearsed proposer that lowers the threshold is refused by name")
def test_the_rehearsal_refuses_a_proposer_that_lowers_the_threshold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The driver's real path, the below-threshold case, with a stand-in proposer that
    pre-registers a lower bar (0.05) than the project registers (0.15): the run must end
    at the proposer gate's refusal, named, before the human is asked."""
    lowered = REHEARSAL_PREREG.replace("min_improvement = 0.15", "min_improvement = 0.05")
    assert lowered != REHEARSAL_PREREG
    fake_cli(tmp_path / "bin", live_run.CASES["below-threshold"], prereg=lowered)
    monkeypatch.setenv("PATH", str(tmp_path / "bin") + os.pathsep + os.environ.get("PATH", ""))
    evidence = tmp_path / "work" / "evidence"
    code = live_run.main(
        ["--case", "below-threshold", "--template-sha", template_head(),
         "--agents", "claude-cli:sonnet", "--work", str(tmp_path / "work"),
         "--template", str(REPO_ROOT), "--seconds", "300", "--calls", "12",
         "--reply-minutes", "5", "--allow-same-vendor"]
    )  # fmt: skip
    report = json.loads((evidence / "report.json").read_text(encoding="utf-8"))
    log = (evidence / "child.log").read_text(encoding="utf-8", errors="replace")
    assert not (evidence / "request-1.md").exists(), report
    assert report["approval"]["requests"] == [], report
    end = report["end"]
    assert end.startswith("REFUSED: the proposer gate refused the pre-registration"), (
        end,
        log[-2000:],
    )
    assert "[pre-registration] experiment.md at the base registers min_improvement 0.15" in end
    assert "the proposal 0.05" in end, end
    assert code == 1  # not the case's own end: the case never reached the judge


@pytest.mark.scenario("A rehearsed proposer that lowers the threshold is refused by name")
@pytest.mark.parametrize("killed", [None, "calls"])
def test_a_run_the_proposer_gate_refused_ends_refused_by_name(killed: str | None) -> None:
    refusal = (
        "InvalidAction: [pre-registration] threshold.toml at the base registers"
        " min_improvement 0.15, the proposal 0.05: write min_improvement = 0.15"
    )
    snap = live_run.Snapshot(
        run_id="r1",
        status="stalled",
        calls=4,
        artifacts={},
        records=[
            {"agent": "coordinator", "wall_seconds": 1.0, "outcome": "ok", "detail": ""},
            {
                "agent": "proposer",
                "wall_seconds": 1.0,
                "outcome": "invalid_action",
                "detail": refusal,
            },
        ],
        approvals=[],
        result="no pending messages and no final answer (1 dead-lettered)",
    )
    end = live_run.classify(snap, clone_sha=SHA, killed=killed, descends=lambda c: True)
    assert end.kind == "REFUSED" and refusal in end.detail, end
    assert not any(live_run.matches(c, end) for c in live_run.CASES)
    ok = {**snap.records[1], "outcome": "ok", "detail": ""}
    other = live_run.classify(
        live_run.Snapshot(**{**snap.__dict__, "records": [snap.records[0], ok]}),
        clone_sha=SHA, killed=killed, descends=lambda c: True,
    )  # fmt: skip
    assert other.kind in ("DEAD", "NOT APPROVED"), other  # no refusal, no REFUSED


@pytest.mark.scenario("A verifier that fails a change only for the gate's isolation")
def test_a_rehearsed_verifier_that_fails_only_for_isolation_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The control on the driver's real path, with a stand-in verifier that breaks the
    verifier rule: it says fail with only "the gate is not isolated" as its reason. Code
    lets the agent only make a result stricter, so the run is BLOCKED, never a pass and not
    the control's end; the end names the agent's fail and its reason, so the human sees
    that no check failed and why the agent said fail."""
    said = "fail: the gate is not isolated"
    code, report, log = rehearse(tmp_path, monkeypatch, "control", verdict=said)
    end = report["end"]
    assert end.startswith("BLOCKED: no check failed; verifier agent said fail"), (end, log[-2000:])
    assert said in end, end
    assert report["expected"].startswith("UNEXPECTED"), report
    assert code == 1


@pytest.mark.scenario("A proposer refused once still reaches the case's end within the calls")
@pytest.mark.parametrize("rework", [False, True], ids=["no rework", "one rework"])
def test_a_rehearsed_proposer_refused_once_reaches_the_end_within_the_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rework: bool
) -> None:
    """Steering, before the fourth attempt: a refusal costs one of the owner's 12 calls,
    and a case that dies on the budget shows nothing. The stand-in proposer's first
    proposal is wrong in threshold and seeds; the gate refuses it once, naming both; its
    second copies the gate's brief. The below-threshold case still reaches its expected
    end, on one call more than the plain rehearsal; with the one rework round the third
    attempt's verifier asked for (implementer, job, verifier again), on 11 of the 12."""
    wrong = REHEARSAL_PREREG.replace("min_improvement = 0.15", "min_improvement = 0.05")
    wrong = wrong.replace(f"seeds = {SEEDS}", "seeds = [1, 2, 3, 4, 5, 6, 7, 8]")
    assert wrong.count("0.05") == 1 and "[1, 2, 3, 4, 5, 6, 7, 8]" in wrong
    code, report, log = rehearse(
        tmp_path, monkeypatch, "below-threshold", prereg=[wrong, FROM_BRIEF], rework=rework
    )
    assert report["expected"] == "as expected", (report, log[-2000:])
    assert code == 0
    # The refused attempt is a record of its own, before the retry the gate accepts.
    calls = ["coordinator", "proposer", *PLAIN[1:]]
    if rework:
        calls[-1:] = ["implementer", "job", "verifier", "finisher"]
    assert report["sequence"] == calls, report
    assert report["calls"] == {"records": len(calls), "orchestrator": len(calls)}, report
    assert len(calls) == (11 if rework else 8)
    request = (tmp_path / "work" / "evidence" / "request-1.md").read_text(encoding="utf-8")
    assert "min_improvement = 0.15" in request and f"seeds = {SEEDS}" in request, request


@pytest.mark.scenario("The run's twelve calls can all be spent")
def test_the_runs_twelve_calls_can_all_be_spent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Steering, before the fourth attempt: the worst case with one refusal to spare.
    The orchestrator refuses a call once 12 are spent, and the driver stops past 12; with
    the proposer refused twice and the verifier's one rework round, the below-threshold
    case spends all 12 and still ends as expected."""
    wrong = REHEARSAL_PREREG.replace("min_improvement = 0.15", "min_improvement = 0.05")
    wrong = wrong.replace(f"seeds = {SEEDS}", "seeds = [1, 2, 3, 4, 5, 6, 7, 8]")
    code, report, log = rehearse(
        tmp_path, monkeypatch, "below-threshold", prereg=[wrong, wrong, FROM_BRIEF], rework=True
    )
    assert report["expected"] == "as expected", (report, log[-2000:])
    assert code == 0
    calls = ["coordinator", "proposer", "proposer", "proposer", "proposer", "implementer",
             "job", "verifier", "implementer", "job", "verifier", "finisher"]  # fmt: skip
    assert report["sequence"] == calls, report
    assert report["calls"] == {"records": 12, "orchestrator": 12}, report
    assert report["stopped"] == "the run ended", report


FRESH = [8, 9, 10, 11, 12]  # never run in the toy: its verify.toml marks 0 to 7 used


def fresh_template(tmp_path: Path) -> tuple[Path, str]:
    """A template commit whose toy lists seeds 8 to 12 to run: this checkout's commit,
    cloned, with only the toy's `seeds` line changed and committed. The driver builds the
    project from it with its own builder, as from any template commit; nothing is edited
    in the built project."""
    clone = tmp_path / "template"
    git = ["git", "-c", "user.name=rehearsal", "-c", "user.email=rehearsal@example.invalid"]
    subprocess.run([*git, "clone", "--quiet", "--no-local", str(REPO_ROOT), str(clone)], check=True)
    subprocess.run([*git, "-C", str(clone), "checkout", "--quiet", template_head()], check=True)
    settings = clone / live_run.TEMPLATE_TOY / "experiments" / "verify.toml"
    text = settings.read_text(encoding="utf-8")
    line = re.search(r"^seeds = \[.*$", text, flags=re.M)
    assert line, text
    settings.write_text(text.replace(line.group(0), f"seeds = {FRESH}"), encoding="utf-8")
    subprocess.run([*git, "-C", str(clone), "commit", "--quiet", "-am", "fresh seeds"], check=True)
    sha = subprocess.run(
        [*git, "-C", str(clone), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    return clone, sha


CONFIRMATORY_PREREG = REHEARSAL_PREREG.replace(f"seeds = {SEEDS}", f"seeds = {FRESH}").replace(
    "[budget]", "confirmatory = true\n[budget]"
)


@pytest.mark.scenario("The confirmatory path is rehearsed on fresh seeds")
@pytest.mark.scenario("The end of a run records its seeds")
def test_the_confirmatory_path_is_rehearsed_on_fresh_seeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every toy result so far is exploratory: the toy's seeds have all been run. Here the
    driver builds its project from a template commit whose toy lists seeds 8 to 12, never
    run, and the stand-in proposer pre-registers them with `confirmatory = true`. The
    human is asked to approve a confirmatory pre-registration; the control ends
    inconclusive (the gate is not isolated) with the result labelled confirmatory, never
    "not a confirmed pass"; and the run's seeds are recorded as used in the run's
    registry, so a later run on them in that registry is exploratory. It runs the driver's
    rehearsal-only `confirmatory` case (steering's item 5c), whose pattern is the
    confirmatory end, so the report reads as expected; the live command refuses that case
    (`test_the_live_command_refuses_a_rehearsal_only_case`)."""
    assert "confirmatory = true\n[budget]" in CONFIRMATORY_PREREG
    template, sha = fresh_template(tmp_path)
    code, report, log = rehearse(
        tmp_path,
        monkeypatch,
        "confirmatory",
        template=template,
        sha=sha,
        prereg=CONFIRMATORY_PREREG,
    )
    evidence = tmp_path / "work" / "evidence"
    asked = (evidence / "request-1.md").read_text(encoding="utf-8")
    assert "Approving this approves a confirmatory pre-registration (confirmatory = true)." in (
        " ".join(asked.split())
    ), asked
    end = report["end"]
    assert end.startswith(live_run.NOT_ISOLATED_END + ": every check passed"), (end, log[-2000:])
    assert "The result is confirmatory (a confirmatory pre-registration whose every seed is" in (
        " ".join(end.split())
    ), end
    assert "not a confirmed pass" not in end, end
    assert report["expected"] == "as expected", report
    assert code == 0
    recorded = Registry(tmp_path / "work" / "state" / "runs.db").used_seeds()
    assert sorted(recorded) == FRESH, recorded
    # Steering's item 5b: the end of the run records these seeds beside its evidence, and
    # the report and the end text say they count as used elsewhere only once committed.
    record = json.loads((evidence / "seeds-used.json").read_text(encoding="utf-8"))
    assert record["run_id"] == report["run_id"] and record["base"] == report["clone_sha"], record
    assert record["seeds"] == FRESH and record["label"] == "confirmatory", record
    assert record["used_seeds_line"] == f"used_seeds = {list(range(13))}", record
    assert report["seeds_used"] == live_run.seeds_line(record), report
    assert f"seeds_used: {report['seeds_used']}" in capsys.readouterr().out


@pytest.mark.scenario("The live command refuses a rehearsal-only case")
def test_the_live_command_refuses_a_rehearsal_only_case(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The confirmatory case runs only in the rehearsal: a live run on it would spend fresh
    seeds, which no go has named (steering's item 5c). The command refuses it before it
    builds anything, naming why; every other case stays open to it."""
    assert [k for k, c in live_run.CASES.items() if c.rehearsal_only] == ["confirmatory"]
    work = tmp_path / "work"

    def builds(*_: Any) -> Path:
        raise AssertionError("the live command went on to build a rehearsal-only case's project")

    monkeypatch.setattr(live_run, "build_project", builds)
    with pytest.raises(SystemExit, match="confirmatory is a rehearsal-only case"):
        live_run.main(
            ["--case", "confirmatory", "--template-sha", "0" * 40, "--agents", "claude-cli:sonnet",
             "--work", str(work)]
        )  # fmt: skip
    assert not work.exists()


def _ended(run_id: str, gate: str | None) -> live_run.Snapshot:
    artifacts = {} if gate is None else {"gate": gate}
    return live_run.Snapshot(
        run_id=run_id, status="stalled", calls=1, artifacts=artifacts, records=[], approvals=[]
    )


def test_the_end_of_a_run_records_the_seeds_its_job_used(tmp_path: Path) -> None:
    """Steering's item 5b: the end of a run writes, beside its evidence, the seeds its job
    recorded as used in the run's registry (another run's are not its own), the gate's label
    (none: exploratory), and the `used_seeds` line that would make them used everywhere:
    the base's list with these seeds added. A run that used none says so."""
    clone = tmp_path / "clone"
    (clone / "experiments").mkdir(parents=True)
    (clone / "experiments" / "verify.toml").write_text(
        "[verify]\nseeds = [8, 9]\nused_seeds = [1, 0]\n", encoding="utf-8"
    )
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", str(clone)]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "base"], check=True)
    base = live_run.head(clone)
    state = tmp_path / "state"
    registry = Registry(state / "runs.db")
    registry.use_seeds("r1", [9, 8])
    registry.use_seeds("r2", [3])
    gate = json.dumps({"label": "confirmatory"})
    record = live_run.seeds_record(_ended("r1", gate), state, clone, base)
    assert record == {
        "run_id": "r1",
        "base": base,
        "seeds": [8, 9],
        "label": "confirmatory",
        "settings": f"{live_run.TEMPLATE_TOY}/experiments/verify.toml",
        "used_seeds_line": "used_seeds = [0, 1, 8, 9]",
    }, record
    line = live_run.seeds_line(record)
    assert line.startswith("seeds [8, 9] (confirmatory) are used only in this run's registry")
    assert "count as used elsewhere only once this line is committed to" in line, line
    assert line.endswith(f"{record['settings']}: used_seeds = [0, 1, 8, 9]"), line
    for snap in (_ended("r1", None), _ended("r1", "{not json")):
        assert live_run.seeds_record(snap, state, clone, base)["label"] == "exploratory"
    none = live_run.seeds_record(_ended("r3", gate), state, clone, base)
    assert none["seeds"] == [] and none["used_seeds_line"] is None, none
    assert live_run.seeds_line(none) == "no seeds were used: the run's registry recorded none"


@pytest.mark.parametrize(
    ("settings", "named"),
    [
        ("verify = 1\n", "`verify` is a int, not a table"),
        ("[verify]\nused_seeds = 3\n", "`used_seeds` is 3, not a list of integers"),
        ("[verify]\nused_seeds = [\"a\"]\n", "`used_seeds` is ['a'], not a list of integers"),
        ("[verify]\nused_seeds = [true]\n", "`used_seeds` is [True], not a list of integers"),
        ("verify = [1, 2]\n", "`verify` is a list, not a table"),
    ],
    ids=["verify-not-a-table", "used-seeds-not-a-list", "a-string-seed", "a-bool-seed",
         "verify-a-list"],
)  # fmt: skip
@pytest.mark.scenario("The record never raises on settings of any shape")
def test_a_seed_record_never_raises_on_settings_of_any_shape(
    tmp_path: Path, settings: str, named: str
) -> None:
    """Codex, row 6 of the review of bbf9dc2..995264c: settings whose `verify` isn't a
    table raised inside the block that never raises, and the report wasn't written. What
    the record can't read, of any shape, is its `problem`."""
    state = tmp_path / "state"
    Registry(state / "runs.db").use_seeds("r1", [8])
    clone = tmp_path / "clone"
    (clone / "experiments").mkdir(parents=True)
    (clone / "experiments" / "verify.toml").write_text(settings, encoding="utf-8")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", str(clone)]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", "settings"], check=True)
    base = subprocess.run(
        [*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    record = live_run.seeds_record(_ended("r1", None), state, clone, base)
    assert record["seeds"] == [8] and record["used_seeds_line"] is None, record
    assert "can't be read" in record["problem"] and named in record["problem"], record


def test_a_seed_record_it_cant_read_never_costs_the_report(tmp_path: Path) -> None:
    """The record is read after the run, so a failure there (the base's settings can't be
    read) is written into the record and the report's line, never raised: the report is the
    run's evidence. The CI check refuses a record that carries a problem."""
    state = tmp_path / "state"
    Registry(state / "runs.db").use_seeds("r1", [8])
    not_a_repo = tmp_path / "clone"
    not_a_repo.mkdir()
    record = live_run.seeds_record(_ended("r1", None), state, not_a_repo, "b" * 40)
    assert record["seeds"] == [8] and record["used_seeds_line"] is None, record
    assert "can't be read" in record["problem"], record
    line = live_run.seeds_line(record)
    assert line.startswith("the seeds this run used can't be turned into a used_seeds line"), line
    assert "[8]" in line, line
