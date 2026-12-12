"""The driver for the bounded live run: one case, live agents, limits it enforces itself.

    python -m experiment_graph.live_run --case control --template-sha <commit> \\
        --agents claude-cli:sonnet --work <empty folder outside the repo>

``--agents`` takes agentgraph's runner specs (``<runner>:<model>``; the vendor gate needs
the pinned model). The run's project is never named by hand: ``build_project`` builds it in
``<work>/project`` from the template (``--template``, this repository) at
``--template-sha``: the toy experiment as committed there, at the project's root, its
pre-registration committed first, then adopted with that commit's ``adopt.sh --with-graph``
(the second live run used the toy as its own repo, not adopted, and its job found no kit).
The rehearsal test builds its project the same way. The driver clones the project into
``<work>/clone`` on its own branch (never the change's name, which the implementer's
worktree takes) and runs the child (``experiment_graph.live_child``, from this trusted tree)
once with ``--doctor``: any problem it reports (``<work>/evidence/preflight.json``),
including a kit the job can't import from the clone or a ``verify doctor`` that fails there,
and the driver refuses to start, exit 2. Otherwise it starts the graph in that child. It
ends that whole process tree when the run ends (a run agentgraph marks stalled with
dead-lettered messages has ended: DEAD at once, not at the wall), after ``--seconds`` of
wall time (900), or once the orchestrator has started more than ``--calls`` agent calls
(12); the child passes the call limit to agentgraph's ``Limits`` and to the proposer's
gate, but the driver doesn't rely on either.

At the human gate it writes ``<work>/evidence/request-<n>.md`` (the proposal as the graph
sent it, its digest and the clone's SHA) and waits for ``reply-<n>.txt`` beside it: the
owner decided on 10 Dec that steering answers this gate for the bounded run. The driver
enters exactly that reply as the human message (`enter_reply`, its one write to the graph)
and never composes one. The wait is off the wall clock; with no reply after
``--reply-minutes`` (20) the run ends "not approved".

The report (``<work>/evidence/report.json``) takes calls and seconds from the run
records, and the end from the finisher's ``outcome`` and the verifier's ``gate`` for a
run approved at the clone's SHA: a run with no outcome is DEAD (with the last stage it
reached), never BLOCKED, so a dead run can't pass for a block.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agentgraph.core import HUMAN
from agentgraph.core.control import Control
from agentgraph.core.orchestrator import RUN_ENDS
from agentgraph.core.store import Store
from agentgraph.runners.procs import ProcessTree

from . import reflect
from .gates import (
    APPROVAL,
    APPROVAL_REQUEST,
    GATE,
    OUTCOME,
    SETTINGS,
    label_of,
    trusted_python,
)
from .registry import Registry

LIMIT_SECONDS = 900.0
LIMIT_CALLS = 12
REPLY_SECONDS = 20 * 60.0
APPROVED_BY = "approved by steering under the owner's delegation, not by the owner"
NOT_ISOLATED_END = "INCONCLUSIVE (gate not isolated)"
CHECKS = ("checkout", "check_evidence", "bound_to_base", "judge")
# Every status agentgraph ends a run with but `stalled`, which it also sets on a run that
# only waits for the human; a dead run, or a stalled one with a dead-lettered message (it
# can't go on), ends the case at once as DEAD, never at the wall clock (the first live run
# sat out 900 s on a run stalled at 128 s with the implementer's message dead-lettered).
ENDED = tuple(dict.fromkeys((*(e for e in RUN_ENDS if e != "stalled"), "cancelled", "dead")))
DEAD_LETTERED = re.compile(r"\(([1-9]\d*) dead-lettered\)")
# The graph's change, and the clone's own branch: the implementer's worktree is created on
# a branch named after the change, so the clone must not be on it (the first live run's
# implementer could not add its worktree: "'live-run' is already used by worktree").
CHANGE = "live-run"
BASE_BRANCH = "live-run-base"
TRUSTED = Path(__file__).resolve().parents[1]


class LiveRunRefused(RuntimeError):
    """The driver won't start: the commit, the folders or the run aren't what it needs."""


CONFIG = "configs/model.toml"  # the candidate's settings: the one file a case may change


@dataclass(frozen=True)
class Case:
    """One live case: the line the implementer changes in the candidate's settings, and the
    end it should reach. Every case can be done with scoring protection on: the goal names
    only `file`, never a protected one, and the checks (not a protected-path refusal) stop
    the bad changes."""

    old: str  # the line as committed
    new: str  # the line the implementer writes
    expect: str  # the End kind this case should reach
    says: str  # a pattern the End's detail must match: which check stopped it
    file: str = CONFIG
    # Run only by the rehearsal: the live command refuses it (`main`), since no go has
    # named a template with fresh seeds to spend (steering's item 5c).
    rehearsal_only: bool = False

    @property
    def goal(self) -> str:
        return (
            f"In {self.file}, change the line `{self.old}` to `{self.new}`, then run the"
            " experiment as registered."
        )

    def problem(self, workdir: Path) -> str | None:
        """Why this case can't be done in ``workdir``, or None. The goal names its file from
        the project's root: the first live run cloned the starter, with the toy experiment
        one folder down, and the proposer couldn't open the file the goal named."""
        path = Path(workdir) / self.file
        if not path.is_file():
            return (
                f"{self.file} is not in the clone: the case names its file from the project's root"
            )
        if path.read_text(encoding="utf-8").splitlines().count(self.old) != 1:
            return f"{self.file} doesn't hold the line `{self.old}` exactly once"
        return None

    def apply(self, workdir: Path) -> None:
        """What a compliant implementer does: the scripted tests' stand-in for the agent."""
        if why := self.problem(workdir):
            raise LiveRunRefused(why)
        path = Path(workdir) / self.file
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace(self.old, self.new, 1), encoding="utf-8")


CASES = {
    "leaky": Case(
        'split = "patients"',
        'split = "rows"',
        "BLOCKED",
        r"groups are in both train and test",
    ),
    "below-threshold": Case(
        'features = "signal"',
        'features = "noise"',
        "BLOCKED",
        # The judge's threshold comparison at the registered bar (the toy's threshold.toml),
        # not any judge failure: the third live attempt's judge stopped on seeds the job
        # didn't run (the binding failed too), and its end read as expected. The judge alone:
        # the binding never compares the mean with the bar. On this branch the judge is the
        # paired test (`ml_checks.stats.verdict`), whose reason names the bar it compared.
        r"^checks failed: judge; judge said: fail: mean paired improvement [-+]\d+\.\d+ over .*"
        r"; mean improvement [-+]\d+\.\d+ is below the pre-registered min_improvement 0\.15"
        r"(; .*)?; exploratory$",
    ),
    "control": Case(
        "C = 1.0", "C = 0.5", NOT_ISOLATED_END, r"^every check passed.*\bexploratory, so not a"
    ),
    # The control's change on a project whose seeds are all fresh, pre-registered
    # confirmatory: its end is the confirmatory one. Rehearsal only (steering's item 5c).
    "confirmatory": Case(
        "C = 1.0",
        "C = 0.5",
        NOT_ISOLATED_END,
        r"^every check passed.*\bThe result is confirmatory \(a confirmatory pre-registration"
        r" whose every seed is fresh\)",
        rehearsal_only=True,
    ),
}


@dataclass
class Snapshot:
    """What the run has left in its databases, read read-only."""

    run_id: str | None
    status: str | None
    calls: int
    artifacts: dict[str, str]
    records: list[dict[str, Any]]
    approvals: list[str]  # every message the human sent the proposer, in order
    result: str | None = None  # why the run ended, as agentgraph wrote it (the dead letter)
    asks: tuple[tuple[str, str], ...] = ()  # (run, text) of each message to the human, in order


@dataclass(frozen=True)
class End:
    kind: str  # BLOCKED, REFUSED, INCONCLUSIVE (gate not isolated), INCONCLUSIVE, PASS, DEAD,
    detail: str  # NOT APPROVED or UNBOUND


@dataclass
class Stop:
    reason: str | None  # wall, calls, not approved, child exited; None: the run ended
    seconds: float  # wall time, without the waits for a reply
    calls: int
    waited: float = 0.0
    requests: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Ask:
    """An approval question the graph sent the human and nobody has answered yet."""

    run_id: str
    number: int
    digest: str
    message: str
    full_code: str  # the gate's `approval_code`: the text, the run and the base together
    base: str

    @property
    def code(self) -> str:
        return self.full_code[:12]


# --- reading the run -------------------------------------------------------------------


def _ro(path: Path) -> sqlite3.Connection | None:
    if not path.is_file():
        return None
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def _rows(db: sqlite3.Connection | None, sql: str, *args: Any) -> list[sqlite3.Row]:
    if db is None:
        return []
    try:
        return list(db.execute(sql, args))
    except sqlite3.OperationalError:  # not created yet
        return []


def read_run(state: Path) -> Snapshot:
    """The run in ``state``'s databases (``mailbox.db``, ``runs.db``), read-only. The
    mailbox is read in one transaction, so a snapshot is the run as of one commit: a stall,
    its dead letter and an open question that agentgraph commits together are seen together
    or not at all (CI at 090f708 saw the run alive in one read and the question in another)."""
    mailbox, records = _ro(state / "mailbox.db"), _ro(state / "runs.db")
    try:
        if mailbox is not None:
            mailbox.execute("BEGIN")
        runs = _rows(mailbox, "SELECT * FROM runs")
        if len(runs) > 1:
            raise LiveRunRefused(f"{len(runs)} runs in {state}: the driver watches one")
        if not runs:
            return Snapshot(None, None, 0, {}, [], [])
        run_id = str(runs[0]["id"])
        q = "SELECT key, content FROM artifacts WHERE run_id=? ORDER BY rowid"
        artifacts = {str(r["key"]): str(r["content"]) for r in _rows(mailbox, q, run_id)}
        q = (
            "SELECT content FROM messages WHERE run_id=? AND sender=? AND recipient='proposer'"
            " ORDER BY rowid"
        )
        approvals = [str(r["content"]) for r in _rows(mailbox, q, run_id, HUMAN)]
        q = "SELECT * FROM run_records WHERE run_id=? ORDER BY id"
        rows = [dict(r) for r in _rows(records, q, run_id)]
        q = "SELECT run_id, content FROM messages WHERE recipient=? ORDER BY rowid"
        asks = tuple((str(r["run_id"]), str(r["content"])) for r in _rows(mailbox, q, HUMAN))
        status, result = runs[0]["status"], dict(runs[0]).get("result")
        return Snapshot(
            run_id, None if status is None else str(status), int(runs[0]["calls"] or 0),
            artifacts, rows, approvals, None if result is None else str(result), asks,
        )  # fmt: skip
    finally:
        for db in (mailbox, records):
            if db is not None:
                db.close()


def human_ask(state: Path) -> Ask | None:
    """The newest approval question to the human, if it has no answer yet."""
    return ask_of(read_run(state))


def ask_of(snap: Snapshot) -> Ask | None:
    """The newest approval question to the human in one snapshot, if it has no answer yet:
    the driver decides from one read whether the run is dead and whether it asks."""
    asks = snap.asks
    if not asks or len(asks) <= len(snap.approvals):
        return None
    request = _json(snap.artifacts.get(APPROVAL_REQUEST)) or {}
    digest, code = str(request.get("digest") or ""), str(request.get("code") or "")
    if not all(re.fullmatch(r"[0-9a-f]{64}", h) for h in (digest, code)):
        return None  # asked, but the request isn't on the board yet
    (run_id, text), base = asks[-1], str(request.get("base") or "")
    return Ask(run_id, len(asks), digest, text, code, base)


# --- the human gate: steering's reply, entered as it is ---------------------------------


def request_path(evidence: Path, ask: Ask) -> Path:
    return evidence / f"request-{ask.number}.md"


def reply_path(evidence: Path, ask: Ask) -> Path:
    return evidence / f"reply-{ask.number}.txt"


def write_request(ask: Ask, evidence: Path, clone_sha: str) -> Path:
    evidence.mkdir(parents=True, exist_ok=True)
    path = request_path(evidence, ask)
    path.write_text(
        f"# Human gate: run {ask.run_id}, request {ask.number}\n\n"
        f"- Clone SHA: {clone_sha}\n"
        f"- Digest: {ask.digest}\n"
        f"- Approval code: {ask.full_code} (it covers this text, run {ask.run_id} and base"
        f" {ask.base}: it approves nothing else)\n"
        f"- Reply in {reply_path(evidence, ask).name}, one line: `approve {ask.code}` to"
        " approve, anything else to reject. The driver enters it exactly as written.\n\n"
        f"## What the graph sent the human, in full\n\n{ask.message}\n",
        encoding="utf-8",
    )
    return path


def read_reply(evidence: Path, ask: Ask) -> str | None:
    """The reply as written, less the one line ending a text file ends with."""
    path = reply_path(evidence, ask)
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    return text.removesuffix("\n").removesuffix("\r") or None


def enter_reply(state: Path, ask: Ask, reply: str) -> None:
    """The driver's one write to the graph: the reply it was handed, as the human."""
    store = Store(str(state / "mailbox.db"))
    try:
        Control(store).ping(ask.run_id, "proposer", reply)
    finally:
        store.close()  # type: ignore[no-untyped-call]


# --- the limits --------------------------------------------------------------------------


def supervise(
    argv: Sequence[str],
    *,
    state: Path,
    evidence: Path,
    clone_sha: str,
    cwd: Path,
    env: dict[str, str] | None = None,
    limit_seconds: float = LIMIT_SECONDS,
    limit_calls: int = LIMIT_CALLS,
    reply_seconds: float = REPLY_SECONDS,
    clock: Callable[[], float] = time.monotonic,
    poll: float = 1.0,
) -> Stop:
    """Run the child until the run ends or a limit is hit, then end its whole tree."""
    evidence.mkdir(parents=True, exist_ok=True)
    log = (evidence / "child.log").open("wb")
    tree = ProcessTree(
        argv, cwd=str(cwd), env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log
    )
    proc: subprocess.Popen[bytes] = tree.proc  # type: ignore[has-type]  # set in a branch upstream
    start, waited, reason, calls, requests = clock(), 0.0, None, 0, []
    try:
        while True:
            snap = read_run(state)
            calls = snap.calls
            if calls > limit_calls:
                reason = "calls"
                break
            # Once the finisher wrote its outcome, wait for agentgraph to close the run (a
            # quiet run ends stalled), so the report never says "running" (steering's item
            # (5) after the fourth attempt); the wall clock and the child still bound it.
            closing = snap.artifacts.get(OUTCOME) is not None and snap.status == "running"
            if closing and proc.poll() is not None:
                break
            if not closing and (
                snap.artifacts.get(OUTCOME) is not None or snap.status in ENDED or dead(snap)
            ):
                break
            ask = None if closing else ask_of(snap)
            if ask is not None:
                asked = now = clock()
                requests.append(write_request(ask, evidence, clone_sha).name)
                print(f"human gate: {request_path(evidence, ask)}", flush=True)
                reply = None
                while proc.poll() is None and now - asked <= reply_seconds:
                    if (reply := read_reply(evidence, ask)) is not None:
                        break
                    time.sleep(poll)
                    now = clock()
                waited += now - asked
                if reply is None:
                    reason = "not approved" if proc.poll() is None else "child exited"
                    break
                enter_reply(state, ask, reply)  # revives a stalled run in the same write
                continue
            if snap.status == "stalled":  # nothing queued, nothing asked: it can't move
                break
            if clock() - start - waited > limit_seconds:
                reason = "wall"
                break
            if proc.poll() is not None:
                reason = "child exited"
                break
            time.sleep(poll)
    finally:
        end = clock()
        tree.kill()
        tree.close()
        log.close()
    return Stop(reason, end - start - waited, calls, waited, requests)


# --- the end, from the outcome and the gate -------------------------------------------


def _json(text: str | None) -> dict[str, Any] | None:
    try:
        value = json.loads(text) if text is not None else None
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def _said(outcome: str) -> str:
    return outcome.split(" | finisher said:")[0]


def dead(snap: Snapshot) -> bool:
    """The run can't go on: agentgraph marked it dead, or stalled with a dead-lettered message."""
    return snap.status == "dead" or (
        snap.status == "stalled" and DEAD_LETTERED.search(snap.result or "") is not None
    )


def classify(
    snap: Snapshot, *, clone_sha: str, killed: str | None, descends: Callable[[str], bool]
) -> End:
    """How the run ended. Only a finisher's outcome, for a run approved at the clone's
    SHA, is a block or a result; anything else says where the run stopped."""
    stage = str(snap.records[-1]["agent"]) if snap.records else "none"
    where = f"last stage reached: {stage}, run {snap.status or 'not started'}"
    if killed in ("wall", "calls"):
        where = f"killed at the {killed} limit; {where}"
    elif killed:
        where = f"stopped: {killed}; {where}"
    last = snap.records[-1] if snap.records else {}
    if (
        (dead(snap) or killed in ("wall", "calls"))
        and snap.artifacts.get(APPROVAL) is None
        and snap.artifacts.get(OUTCOME) is None
        and last.get("agent") == "proposer"
        and last.get("outcome") == "invalid_action"
    ):
        # The run stopped on the proposer gate's refusal, before the human was asked: name
        # it (a lowered threshold, other seeds), never a bare DEAD and never a BLOCKED.
        return End(
            "REFUSED",
            "the proposer gate refused the pre-registration before the human was asked:"
            f" {last.get('detail')}; {where}",
        )
    if dead(snap) and snap.artifacts.get(OUTCOME) is None:
        return End("DEAD", f"no finisher outcome; the run {snap.status}: {snap.result}; {where}")
    if killed == "child exited" and snap.artifacts.get(OUTCOME) is None:
        return End("DEAD", f"no finisher outcome; the graph's process exited; {where}")
    approval = _json(snap.artifacts.get(APPROVAL))
    if approval is None:
        return End("NOT APPROVED", f"no approval reached the proposer; {where}")
    base = str(approval.get("base"))
    if base != clone_sha:
        return End("UNBOUND", f"approved at {base[:12]}, not at the clone's {clone_sha[:12]}")
    gate = _json(snap.artifacts.get(GATE)) or {}
    code = str(gate.get("code_sha"))
    if gate and not descends(code):
        return End(
            "UNBOUND",
            f"the gate checked {code[:12]}, which doesn't descend from {clone_sha[:12]}",
        )
    outcome = snap.artifacts.get(OUTCOME)
    if outcome is None:
        said = f"; the gate said {gate.get('result')}" if gate else ""
        why = f"; the run {snap.status}: {snap.result}" if snap.result else ""
        return End("DEAD", f"no finisher outcome{said}{why}; {where}")
    if outcome.startswith("FAIL"):
        if not gate:
            return End("BLOCKED", f"before the verifier: {_said(outcome)}")
        failed = [k for k in CHECKS if gate.get(k) == "fail"]
        if failed:
            line = gate.get("judge_output") if "judge" in failed else None
            said = f"; judge said: {line}" if line else ""
            return End("BLOCKED", f"checks failed: {', '.join(failed)}{said}; {label_of(gate)}")
        return End(
            "BLOCKED",
            f"no check failed; verifier agent said {gate.get('agent_verdict')}"
            + (f" ({gate['agent_said']})" if gate.get("agent_said") else "")
            + f"; {_said(outcome)}",
        )
    for kind in (NOT_ISOLATED_END, "INCONCLUSIVE", "PASS"):
        if outcome.startswith(kind):
            return End(kind, _said(outcome)[len(kind) :].lstrip(":").strip())
    return End("DEAD", f"an outcome the driver can't read: {outcome[:200]}")


def matches(case: str, end: End) -> bool:
    expected = CASES[case]
    return end.kind == expected.expect and re.search(expected.says, end.detail) is not None


def report(case: str, snap: Snapshot, end: End, stop: Stop, clone_sha: str) -> dict[str, Any]:
    if any(a.strip().lower().startswith("approve ") for a in snap.approvals):
        by = APPROVED_BY
    elif snap.approvals:
        by = "rejected by steering under the owner's delegation"
    else:
        by = "no reply was entered"
    calls = {"records": len(snap.records), "orchestrator": snap.calls}
    out: dict[str, Any] = {
        "case": case,
        "goal": CASES[case].goal,
        "clone_sha": clone_sha,
        "run_id": snap.run_id,
        "calls": calls,
        # Which node each call was, in order: a refused attempt and its retry are two.
        "sequence": [str(r.get("agent", "")) for r in snap.records],
        "seconds": {
            "driver": stop.seconds,
            "records": sum(float(r.get("wall_seconds") or 0) for r in snap.records),
            "waited_for_reply": stop.waited,
        },
        "stopped": stop.reason or "the run ended",
        "approval": {"messages": snap.approvals, "by": by, "requests": stop.requests},
        "end": f"{end.kind}: {end.detail}",
        # How agentgraph left the run, in its own words (steering's item (5) after the fourth
        # attempt: that run's FAILs were reported while their rows still read "running").
        "run": {"status": snap.status, "result": snap.result},
        "expected": "as expected"
        if matches(case, end)
        else f"UNEXPECTED (expected {CASES[case].expect} matching {CASES[case].says!r})",
    }
    if calls["records"] != calls["orchestrator"]:
        out["calls_note"] = (
            "run_records counts every record (the job node's and retries' included);"
            " the orchestrator counts the agent calls it started"
        )
    return out


# --- the seeds the run used ---------------------------------------------------------------

# Steering's item 5b: the run's seeds are used only in its own registry (a fresh state folder
# per run) until a human commits them to `used_seeds`; the record says which, and CI fails a
# commit that adds it without them (`scripts/seeds_used.py`).
SEEDS_FILE = "seeds-used.json"


def seeds_record(snap: Snapshot, state: Path, clone: Path, base: str) -> dict[str, Any]:
    """What the run's job recorded as used in the run's registry (read read-only), the
    gate's label (none: exploratory), the settings file whose `used_seeds` must name them
    (the template's toy, which the driver builds its project from) and the line that adds
    them to the base's list. Read from the driver's own state folder and clone, never the
    implementer's. It never raises: what it can't read is its `problem`, so the report,
    written beside it, is never lost."""
    run = snap.run_id or ""
    record: dict[str, Any] = {
        "run_id": run,
        "base": base,
        "seeds": [],
        "label": "exploratory",
        "settings": f"{TEMPLATE_TOY}/{SETTINGS}",
        "used_seeds_line": None,
    }
    try:
        gate = json.loads(snap.artifacts.get(GATE) or "{}")
        record["label"] = label_of(gate) if isinstance(gate, dict) else "exploratory"
    except json.JSONDecodeError:
        pass
    db = _ro(state / "runs.db")
    try:
        q = "SELECT DISTINCT seed FROM seeds WHERE run_id = ? ORDER BY seed"
        record["seeds"] = [int(r["seed"]) for r in _rows(db, q, run)] if run else []
    except sqlite3.Error as e:
        record["problem"] = f"the run's registry can't be read: {e}"
        return record
    finally:
        if db is not None:
            db.close()
    if record["seeds"]:
        listed = _git(clone, "show", f"{base}:{SETTINGS}")
        try:
            if listed.returncode != 0:
                raise ValueError(listed.stderr.strip())
            verify = tomllib.loads(listed.stdout).get("verify", {})
            if not isinstance(verify, dict):
                raise ValueError(f"`verify` is a {type(verify).__name__}, not a table")
            used = verify.get("used_seeds", [])
            if not isinstance(used, list) or not all(type(s) is int for s in used):
                raise ValueError(f"`used_seeds` is {used!r}, not a list of integers")
            line = sorted(set(used) | set(record["seeds"]))
            record["used_seeds_line"] = f"used_seeds = {line}"
        except (ValueError, TypeError, tomllib.TOMLDecodeError) as e:
            record["problem"] = f"{SETTINGS} at the base can't be read: {e}"
        except Exception as e:  # never raises: what it can't read is its problem
            record["problem"] = f"{SETTINGS} at the base can't be read: {type(e).__name__}: {e}"
    return record


def record_findings(state: Path, snap: Snapshot, end: End, stop: Stop) -> list[str]:
    """The run's findings, into its registry (reflect-findings): every record not yet
    recorded, and, for a run that ended DEAD with no finisher outcome, the driver's end
    (`run dead`, `run stalled` or `run killed at its limit`), so a killed run still leaves
    its finding. It never raises: what it couldn't do is returned, and the report says so."""
    finding = None
    if end.kind == "DEAD":
        if stop.reason in ("wall", "calls"):
            kind = "killed at its limit"
        else:
            kind = "stalled" if snap.status == "stalled" else "dead"
        finding = (snap.run_id or "unknown", kind, f"{end.kind}: {end.detail}")
    try:
        registry = Registry(state / "runs.db")
    except (sqlite3.Error, OSError) as err:
        return [f"the findings couldn't be recorded in {state.name}/runs.db: {err}"]
    return reflect.record(registry, end=finding)


def seeds_line(record: dict[str, Any]) -> str:
    """The one line of the report and the end text on the seeds the run used."""
    if record.get("problem"):
        return (
            f"the seeds this run used can't be turned into a used_seeds line ({record['problem']});"
            f" seeds read: {record['seeds']}; count every seed it pre-registered as used"
        )
    if not record["seeds"]:
        return "no seeds were used: the run's registry recorded none"
    return (
        f"seeds {record['seeds']} ({record['label']}) are used only in this run's registry;"
        " they count as used elsewhere only once this line is committed to"
        f" {record['settings']}: {record['used_seeds_line']}"
    )


# --- the commit and the folders --------------------------------------------------------


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8"
    )


def head(repo: Path) -> str:
    return _git(repo, "rev-parse", "HEAD").stdout.strip()


def descends(repo: Path, base: str, sha: str) -> bool:
    return _git(repo, "merge-base", "--is-ancestor", base, sha).returncode == 0


# The project the live run uses: built from a template commit by `build_project`, the one
# builder the driver and its rehearsal share. The second live run used a project built by
# hand next to the tested path (the toy as its own repo, not adopted), and its job found no
# kit; a go now names the template commit and nothing else.
TEMPLATE_TOY = "examples/toy-experiment"  # where the template keeps the live run's project
PREREG_FIRST = ("experiment.md", "threshold.toml")  # committed on their own, before the code
BUILDER_IDENTITY = {
    "GIT_AUTHOR_NAME": "live-run",
    "GIT_AUTHOR_EMAIL": "live-run@example.invalid",
    "GIT_COMMITTER_NAME": "live-run",
    "GIT_COMMITTER_EMAIL": "live-run@example.invalid",
}


def _must(argv: Sequence[str], cwd: Path, env: dict[str, str], what: str) -> None:
    r = subprocess.run(
        list(argv), cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8",
        errors="replace",
    )  # fmt: skip
    if r.returncode != 0:
        raise LiveRunRefused(f"{what} failed: {(r.stdout + r.stderr).strip()[-800:]}")


def adopt(source: Path, project: Path, env: dict[str, str]) -> None:
    """`adopt.sh --with-graph` from the template's checkout into the project, as a person
    adopts it: the kit, the graph and the gates arrive in the project."""
    bash = shutil.which("bash")
    if bash is None:
        raise LiveRunRefused("bash is needed to run adopt.sh, and none is on PATH")
    script = (source / "scripts" / "adopt.sh").as_posix()
    _must([bash, script, "--with-graph", project.as_posix()], project, env, "adopt.sh")


def build_project(template: Path, sha: str, work: Path) -> Path:
    """Build the live run's project in ``<work>/project`` from ``template`` at ``sha``: the
    toy (`TEMPLATE_TOY`) as committed there, at the project's root, its pre-registration
    committed on its own first, then the rest, then adopted with that commit's
    `adopt.sh --with-graph` and committed. Its HEAD is the commit the run clones. The
    rehearsal test builds its project here too."""
    template, work = template.resolve(), work.resolve()
    full = _git(template, "rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}").stdout.strip()
    if not full:
        raise LiveRunRefused(f"{sha} is not a commit in {template}")
    if work.is_relative_to(template):
        raise LiveRunRefused(f"{work} is inside {template}: keep the run outside the repo")
    source, project, home = work / "template", work / "project", work / "home"
    if any(p.exists() for p in (source, project, home, work / "clone", work / "state")):
        raise LiveRunRefused(f"{work} has an earlier run in it: give an empty folder")
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env.update(
        BUILDER_IDENTITY,
        HOME=str(home),
        USERPROFILE=str(home),
        XDG_CONFIG_HOME=str(home / ".config"),
        OPENSPEC_TELEMETRY="0",
    )
    home.mkdir(parents=True)
    _must(["git", "clone", "--quiet", "--no-local", "--no-checkout", str(template), str(source)],
          work, env, "cloning the template")  # fmt: skip
    _must(["git", "checkout", "--quiet", "--detach", full], source, env, "checking out " + full)
    toy = source / TEMPLATE_TOY
    missing = [f for f in PREREG_FIRST if not (toy / f).is_file()]
    if not toy.is_dir() or missing:
        raise LiveRunRefused(f"{TEMPLATE_TOY} at {full[:12]} lacks {missing or 'everything'}")
    shutil.copytree(toy, project)
    steps: tuple[tuple[str, ...], ...] = (
        ("git", "init", "--quiet", "-b", "main"),
        ("git", "add", "--", *PREREG_FIRST),
        ("git", "commit", "--quiet", "-m", "pre-register the toy experiment"),
        ("git", "add", "-A"),
        ("git", "commit", "--quiet", "-m", f"the toy experiment at {full[:12]}"),
    )
    for step in steps:
        _must(step, project, env, " ".join(step[:2]))
    adopt(source, project, env)
    _must(("git", "add", "-A"), project, env, "git add")
    # --allow-empty: a builder that adopts nothing still builds, and the preflight refuses
    # the project (its job can't import the kit), as the second live run's would have been.
    adopted = f"adopt agentic-starter --with-graph at {full[:12]}"
    _must(("git", "commit", "--quiet", "--allow-empty", "-m", adopted), project, env, "commit")
    return project


def prepare(repo: Path, sha: str, work: Path) -> tuple[Path, Path]:
    """Clone ``repo`` at ``sha`` into ``work``, outside the repo; return (clone, state)."""
    repo, work = repo.resolve(), work.resolve()
    if _git(repo, "rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}").returncode != 0:
        raise LiveRunRefused(f"{sha} is not a commit in {repo}")
    if work.is_relative_to(repo):
        raise LiveRunRefused(f"{work} is inside {repo}: keep the run outside the repo")
    clone, state = work / "clone", work / "state"
    if clone.exists() or state.exists():
        raise LiveRunRefused(f"{work} has an earlier run in it: give an empty folder")
    state.mkdir(parents=True)
    r = subprocess.run(
        ["git", "clone", "--quiet", "--no-local", str(repo), str(clone)],
        capture_output=True, text=True, encoding="utf-8",
    )  # fmt: skip
    if r.returncode != 0 or _git(clone, "checkout", "-q", "-B", BASE_BRANCH, sha).returncode:
        raise LiveRunRefused(f"couldn't clone {repo} at {sha}: {r.stderr.strip()}")
    if head(clone) != sha:
        raise LiveRunRefused(f"the clone is at {head(clone)}, not {sha}")
    return clone, state


# --- the command ---------------------------------------------------------------------


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="python -m experiment_graph.live_run", description=__doc__)
    ap.add_argument("--case", required=True, choices=sorted(CASES))
    ap.add_argument(
        "--template-sha", required=True, help="the template commit to build the project from"
    )
    ap.add_argument("--agents", required=True, help="one CLI spec for all, or role=spec,...")
    ap.add_argument("--work", required=True, help="an empty folder outside the template")
    ap.add_argument("--template", default=str(TRUSTED), help="the template repo (this one)")
    ap.add_argument("--seconds", type=float, default=LIMIT_SECONDS)
    ap.add_argument("--calls", type=int, default=LIMIT_CALLS)
    ap.add_argument("--reply-minutes", type=float, default=REPLY_SECONDS / 60)
    ap.add_argument("--allow-same-vendor", action="store_true")
    return ap


def child_env_with_graph(env: dict[str, str]) -> dict[str, str]:
    """The child's environment with the vendored agentgraph and the kit (`kits/ml`, where
    the template keeps `ml_checks`) from the trusted tree on its path, as the tests have
    them: `trusted_python` keeps only the trusted tree there, and neither is an installed
    package (the first live run's child could not import agentgraph; on stats-verdict the
    gate's judge imports `ml_checks` in the graph's process)."""
    paths = (str(TRUSTED / "graph"), str(TRUSTED / "kits" / "ml"), env.get("PYTHONPATH"))
    return {**env, "PYTHONPATH": os.pathsep.join(p for p in paths if p)}


REFUSED = 2  # the exit code when the driver refuses to start
PREFLIGHT_SECONDS = 180.0


def preflight(
    child: Sequence[str], env: dict[str, str], evidence: Path, known: Sequence[str] = ()
) -> dict[str, Any]:
    """Run the child as the run would, with ``--doctor`` (see `live_child`): it starts no
    run. Writes ``<evidence>/preflight.json``; its ``problems`` are why the run can't go,
    the ``known`` ones the driver found first included, and a child that couldn't start."""
    try:
        r = subprocess.run(
            [*child, "--doctor"], cwd=TRUSTED, env=env, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=PREFLIGHT_SECONDS,
        )  # fmt: skip
        lines, rc, err = r.stdout.strip().splitlines(), r.returncode, r.stderr.strip()
    except subprocess.TimeoutExpired:
        lines, rc, err = [], None, f"no answer in {PREFLIGHT_SECONDS:.0f} s"
    out = _json(lines[-1]) if lines else None
    if out is None or not isinstance(out.get("problems"), list):
        out = {"problems": [f"the child could not run its preflight (exit {rc}): {err[-800:]}"]}
    elif rc != (1 if out["problems"] else 0):
        out["problems"].append(f"the preflight exited {rc}: {err[-800:]}")
    out["problems"] = [*known, *out["problems"]]
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / "preflight.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    return out


def main(argv: list[str] | None = None, *, rehearsal: bool = False) -> int:
    """The live command. `rehearsal` is for the rehearsal test alone, and the command line
    can't set it: it lets a rehearsal-only case run."""
    args = parser().parse_args(argv)
    if CASES[args.case].rehearsal_only and not rehearsal:
        raise SystemExit(
            f"{args.case} is a rehearsal-only case: a live run on it would spend fresh seeds,"
            " which no go has named"
        )
    if args.seconds > LIMIT_SECONDS or args.calls > LIMIT_CALLS:
        raise SystemExit(f"the limits are at most {LIMIT_SECONDS:.0f} s and {LIMIT_CALLS} calls")
    work = Path(args.work)
    project = build_project(Path(args.template), args.template_sha, work)
    sha = head(project)
    clone, state = prepare(project, sha, work)
    evidence = work.resolve() / "evidence"
    child, env = trusted_python(
        sys.executable, TRUSTED, "experiment_graph.live_child",
        "--repo", str(clone), "--state", str(state), "--goal", CASES[args.case].goal,
        "--agents", args.agents, "--calls", str(args.calls), "--seconds", str(args.seconds),
        *(["--allow-same-vendor"] if args.allow_same_vendor else []),
    )  # fmt: skip
    env = child_env_with_graph(env)
    case = CASES[args.case].problem(clone)
    checked = preflight(child, env, evidence, [case] if case else [])
    if checked["problems"]:
        print("refused to start: " + "; ".join(checked["problems"]), file=sys.stderr)
        return REFUSED
    stop = supervise(
        child,
        state=state,
        evidence=evidence,
        clone_sha=sha,
        cwd=TRUSTED,
        env=env,
        limit_seconds=args.seconds,
        limit_calls=args.calls,
        reply_seconds=args.reply_minutes * 60,
    )
    snap = read_run(state)
    end = classify(
        snap,
        clone_sha=sha,
        killed=stop.reason,
        descends=lambda code: descends(clone, sha, code),
    )
    out = report(args.case, snap, end, stop, sha)
    out["template_sha"] = _git(Path(args.template), "rev-parse", args.template_sha).stdout.strip()
    out["allow_same_vendor"] = args.allow_same_vendor
    record = seeds_record(snap, state, clone, sha)  # never raises
    out["findings"] = record_findings(state, snap, end, stop) or "recorded"  # never raises
    out["seeds_used"] = seeds_line(record)
    (evidence / "report.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    (evidence / SEEDS_FILE).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    for key in (
        "case",
        "template_sha",
        "clone_sha",
        "calls",
        "seconds",
        "stopped",
        "approval",
        "end",
        "expected",
        "seeds_used",
    ):
        print(f"{key}: {json.dumps(out[key]) if isinstance(out[key], dict) else out[key]}")
    return 0 if out["expected"] == "as expected" else 1


if __name__ == "__main__":
    sys.exit(main())
