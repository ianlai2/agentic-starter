"""Codex round 2 on PR 4 (rows 1-8): rewards and ablation read only what the gates signed,
in the order it happened, and only for runs that ended.

What these tests cannot observe (checklist item 33): an agent process running as the same
OS user can still write the registry file and read the key if it can reach them; that
needs gate isolation (agentgraph), so a result that rests on it is inconclusive. A ledger
cut at its tail loses the cut runs' outcomes (they stop counting); nothing here can tell
that rows were removed, only that what remains is consistent.
"""

from __future__ import annotations

import re
import sqlite3
import tomllib
from pathlib import Path

import pytest
from runs_fixture import FakeRun, key_file, record_plan, write_planned
from test_experiment_graph import _approve_when_asked, cooperative, run_graph, toy  # noqa: F401
from toy_helpers import Project, copy_project

from experiment_graph import gates, routing
from experiment_graph.registry import LedgerError, Registry, Signed, read_ledger


def _ev(event: str, **detail: object) -> Signed:
    return Signed("r", event, dict(detail), 0.0)


def _ended(*events: Signed) -> list[Signed]:
    return [*events, _ev("end", rows=len(events))]


APPROVED = _ev("approved", arm="")
HANDOFF = _ev("handoff", result="accepted", sha="c" * 40)


@pytest.mark.scenario("A later failure outranks an earlier gate pass")
def test_a_later_failure_outranks_an_earlier_gate_pass() -> None:
    """Row 3: gate pass, then a reworked handoff whose job failed, is a failure."""
    events = _ended(
        APPROVED,
        HANDOFF,
        _ev("job", result="pass"),
        _ev("gate", result="pass"),
        HANDOFF,
        _ev("job", result="fail", reason="FAIL: verify train failed"),
    )
    assert routing.outcome(events) == "fail"


@pytest.mark.scenario("A run that has not ended does not count")
def test_a_run_that_has_not_ended_does_not_count() -> None:
    """Rows 2 and 4: without the run's signed end marker nothing counts, so an approved
    run still computing loses nothing, and a cut tail can't turn into a pass."""
    assert routing.outcome([APPROVED]) is None
    assert routing.outcome(_ended(APPROVED)) == "fail", "ended with no handoff"
    passed = [APPROVED, HANDOFF, _ev("job", result="pass"), _ev("gate", result="pass")]
    assert routing.outcome(passed) is None
    assert routing.outcome(_ended(*passed)) == "pass"
    wrong_count = [*passed, _ev("end", rows=2)]
    assert routing.outcome(wrong_count) is None, "an end marker that counts other rows"


def test_cutting_the_ledger_tail_never_makes_a_pass(tmp_path: Path) -> None:
    """Row 2: a gate pass, a reworked handoff whose job fails, the end. Cutting the final
    rows keeps the chain valid; the run must then count neither way, never as a pass."""
    db = tmp_path / "runs.db"
    record_plan(db, "cut1", ("A", "a1"))
    reg = Registry(db, key_file=key_file(tmp_path))
    reg.sign("cut1", "approved", arm="", digest="d" * 64)
    for sha in ("c" * 40, "d" * 40):
        reg.sign("cut1", "handoff", result="accepted", sha=sha)
        reg.sign("cut1", "job", result="pass" if sha[0] == "c" else "fail")
        if sha[0] == "c":
            reg.sign("cut1", "gate", result="pass", code_sha=sha, mean_improvement=0.3)
    reg.sign("cut1", "end")
    assert routing.rewards(db, key_file(tmp_path)) == {("A", "a1"): (0, 1)}
    with sqlite3.connect(db) as con:  # cut the failing job and the end marker
        top = con.execute("SELECT MAX(id) FROM ledger").fetchone()[0]
        con.execute("DELETE FROM ledger WHERE id >= ?", (top - 1,))
    con.close()
    assert routing.rewards(db, key_file(tmp_path)) == {}, "cut: no pass, nothing counted"


@pytest.mark.scenario("A ledger cut before the end marker is refused")
def test_a_ledger_cut_before_the_end_is_refused_after_a_restart(tmp_path: Path) -> None:
    """Codex, PR 4 row 3: the end marker counted the rows that survived, so deleting the
    failing tail before the end was signed left a valid chain ending in a pass. The
    writer counts what it signed for each run, in the same transaction, and refuses the
    end when the ledger holds fewer, also in a restarted process."""
    db = tmp_path / "runs.db"
    record_plan(db, "cut2", ("A", "a1"))
    reg = Registry(db, key_file=key_file(tmp_path))
    reg.sign("cut2", "approved", arm="", digest="d" * 64)
    reg.sign("cut2", "handoff", result="accepted", sha="c" * 40)
    reg.sign("cut2", "job", result="pass")
    reg.sign("cut2", "gate", result="pass", code_sha="c" * 40, mean_improvement=0.3)
    reg.sign("cut2", "handoff", result="accepted", sha="d" * 40)
    assert reg.sign("cut2", "job", result="fail", reason="the rework broke it") is True
    with sqlite3.connect(db) as con:  # cut the failing job: the chain stays valid
        con.execute("DELETE FROM ledger WHERE id = (SELECT MAX(id) FROM ledger)")
    con.close()
    del reg  # the orchestrator restarts
    again = Registry(db, key_file=key_file(tmp_path))
    assert again.sign("cut2", "end") is False, "the end was signed over a cut ledger"
    assert routing.rewards(db, key_file(tmp_path)) == {}, "the cut pass counted"
    record_plan(db, "whole", ("A", "a1"))
    again.sign("whole", "approved", arm="", digest="e" * 64)
    assert again.sign("whole", "end") is True  # a run whose rows are all there ends


@pytest.mark.scenario("Deleting the seeds table makes no seed fresh")
def test_deleting_the_seeds_table_makes_no_seed_fresh(tmp_path: Path) -> None:
    """Codex, PR 5 row 2: the table of used seeds was unsigned, so deleting its rows made
    used seeds fresh again. With a key, the job's record of its seeds is also a signed
    ledger row, like a stage row, and the registry reads the used seeds from both."""
    db = tmp_path / "runs.db"
    reg = Registry(db, key_file=key_file(tmp_path))
    reg.use_seeds("first", [3, 4, 5])
    with sqlite3.connect(db) as con:
        con.execute("DELETE FROM seeds")
    con.close()
    again = Registry(db, key_file=key_file(tmp_path))
    assert again.used_seeds(besides="later") == {3: ["first"], 4: ["first"], 5: ["first"]}
    assert again.used_seeds(besides="first") == {}  # a run's own seeds never make it stale
    with sqlite3.connect(db) as con:  # a forged seeds row fails the chain: nothing is fresh
        con.execute(
            "INSERT INTO ledger(run_id, event, detail, ts, mac) VALUES('x','seeds','{}',1,'f')"
        )
    con.close()
    with pytest.raises(LedgerError):
        again.used_seeds(besides="later")


@pytest.mark.scenario("Credit follows the signed plan")
def test_credit_follows_the_signed_plan_not_the_routing_table(tmp_path: Path) -> None:
    """Row 1: the implementer, arm and seed come from the plan row the ledger signed; an
    edit to the unsigned routing table moves no credit."""
    db = tmp_path / "runs.db"
    write_planned(db, [FakeRun(implementer=("A", "a1"), gate="pass")])
    with sqlite3.connect(db) as con:
        con.execute("UPDATE routing SET vendor = 'B', model = 'b1' WHERE role = 'implementer'")
    con.close()
    assert routing.rewards(db, key_file(tmp_path)) == {("A", "a1"): (1, 0)}


@pytest.mark.scenario("Deleting routing rows hides no signed failure")
def test_deleting_routing_rows_hides_no_signed_failure(tmp_path: Path) -> None:
    """PR 4 row 1: rewards iterate the plans the ledger signed, so deleting the unsigned
    routing rows of the failed runs leaves their signed failures counted."""
    db = tmp_path / "runs.db"
    ids = write_planned(
        db, [FakeRun(implementer=("A", "a1"), gate=g) for g in ["pass"] * 4 + ["fail"] * 4]
    )
    with sqlite3.connect(db) as con:
        con.executemany("DELETE FROM routing WHERE run_id = ?", [(i,) for i in ids[4:]])
    con.close()
    assert routing.rewards(db, key_file(tmp_path)) == {("A", "a1"): (4, 4)}


@pytest.mark.scenario("A stage that failed to sign keeps the run from ending")
def test_a_failed_stage_sign_keeps_an_old_pass_from_counting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PR 4 row 3: after a gate pass, a rework's failing job can't be written to the
    ledger; the finisher's end marker must not then close the run on the old pass."""
    db = tmp_path / "runs.db"
    (run_id,) = write_planned(db, [FakeRun(implementer=("A", "a1"), gate="pass", ended=False)])
    reg = Registry(db, key_file=key_file(tmp_path))
    real = sqlite3.connect

    def locked(*args: object, **kwargs: object) -> sqlite3.Connection:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(sqlite3, "connect", locked)
    assert reg.sign(run_id, "job", result="fail", reason="rework broke it") is False
    monkeypatch.setattr(sqlite3, "connect", real)
    assert reg.sign(run_id, "end") is False  # refused: a stage of this run went unsigned
    assert routing.rewards(db, key_file(tmp_path)) == {}  # counts neither way


@pytest.mark.scenario("A stage that failed to sign keeps the run from ending after a restart")
@pytest.mark.parametrize("failure", ["unsignable detail", "database locked"])
def test_a_failed_stage_sign_still_refuses_the_end_marker_after_a_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    """Steering's item 1 of the remaining list: the refusal of the end marker lived only in
    the registry's memory, so a restarted orchestrator (a new Registry on the same file)
    could close the run on its old pass. The failed stage is persisted before the failed
    sign returns: in the registry when it can be written, else in a file beside it (a
    locked database refuses that row too), and the end marker reads both."""
    db = tmp_path / "runs.db"
    (run_id,) = write_planned(db, [FakeRun(implementer=("A", "a1"), gate="pass", ended=False)])
    reg = Registry(db, key_file=key_file(tmp_path))
    if failure == "unsignable detail":
        assert reg.sign(run_id, "job", result="fail", hours=float("nan")) is False
    else:
        real = sqlite3.connect

        def locked(*args: object, **kwargs: object) -> sqlite3.Connection:
            raise sqlite3.OperationalError("database is locked")

        monkeypatch.setattr(sqlite3, "connect", locked)
        assert reg.sign(run_id, "job", result="fail", reason="rework broke it") is False
        monkeypatch.setattr(sqlite3, "connect", real)
    del reg  # the orchestrator restarts: nothing of the old registry's memory is left
    again = Registry(db, key_file=key_file(tmp_path))
    assert again.sign(run_id, "end") is False, "a restart forgot the unsigned stage"
    assert routing.rewards(db, key_file(tmp_path)) == {}  # counts neither way
    other = write_planned(db, [FakeRun(implementer=("A", "a1"), gate="pass", ended=False)])[0]
    assert again.sign(other, "end") is True  # only the run with the unsigned stage


@pytest.mark.scenario("A failed sign that can't be recorded anywhere fails closed")
def test_a_failed_sign_that_cant_be_recorded_anywhere_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Codex's second round on PR 5, row 4: when neither the database nor the file beside
    it could record a failed sign, the failure was kept in this process's memory only and
    the run carried on. Now the error surfaces (`UnrecordedSign`, naming the run), and
    nothing more is signed for that run in this process, its end marker included; other
    runs sign as before. A restarted process can't know of it: the spec says so."""
    from experiment_graph.registry import Registry, UnrecordedSign

    db = tmp_path / "runs.db"
    run_id, other = write_planned(
        db, [FakeRun(implementer=("A", "a1"), gate="pass", ended=False)] * 2
    )
    reg = Registry(db, key_file=key_file(tmp_path))
    (tmp_path / "runs.db.unsigned").mkdir()  # the file beside it can't be written either
    real = sqlite3.connect

    def locked(*args: object, **kwargs: object) -> sqlite3.Connection:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(sqlite3, "connect", locked)
    with pytest.raises(UnrecordedSign, match=run_id):
        reg.sign(run_id, "job", result="fail", reason="rework broke it")
    monkeypatch.setattr(sqlite3, "connect", real)
    (tmp_path / "runs.db.unsigned").rmdir()  # both are writable again; the run stays stopped

    def rows(run: str) -> int:
        with real(db) as con:
            return int(
                con.execute("SELECT COUNT(*) FROM ledger WHERE run_id = ?", (run,)).fetchone()[0]
            )

    before = rows(run_id)
    for event, detail in (("job", {"result": "pass"}), ("end", {})):
        with pytest.raises(UnrecordedSign, match=run_id):
            reg.sign(run_id, event, **detail)
    assert rows(run_id) == before, "a run whose failure went unrecorded was signed again"
    assert routing.rewards(db, key_file(tmp_path)) == {}  # it never ends, so counts neither way
    assert reg.sign(other, "end") is True  # only that run


def test_a_run_without_a_signed_plan_earns_nothing(tmp_path: Path) -> None:
    db = tmp_path / "runs.db"
    write_planned(db, [FakeRun(implementer=("A", "a1"), gate="pass")])
    with sqlite3.connect(db) as con:
        con.execute("DELETE FROM ledger WHERE event = 'plan'")
    con.close()
    with pytest.raises(routing.RoutingError, match="integrity"):
        routing.rewards(db, key_file(tmp_path))  # the cut breaks the chain


@pytest.mark.scenario("One plan per run, even from two connections")
def test_a_second_plan_row_for_a_run_is_refused_by_the_database(tmp_path: Path) -> None:
    """Row 6: the one-plan rule is a uniqueness constraint, not a check before insert."""
    db = tmp_path / "runs.db"
    write_planned(db, [FakeRun(implementer=("A", "a1"), gate="pass")])
    with sqlite3.connect(db) as con, pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO routing(run_id, role, vendor, model, arm, reason, seed, code_sha,"
            " config_digest, ts) SELECT run_id, role, 'B', 'b1', arm, reason, seed, code_sha,"
            " config_digest, ts FROM routing WHERE role = 'implementer'"
        )
    con.close()


@pytest.mark.scenario("A signed number must be finite")
def test_a_non_finite_or_misshapen_signed_event_is_refused(tmp_path: Path) -> None:
    """Row 7: the gates never sign NaN, and a NaN or a non-object detail under a valid MAC
    is refused when read."""
    db = tmp_path / "runs.db"
    reg = Registry(db, key_file=key_file(tmp_path))
    assert reg.sign("r", "gate", mean_improvement=float("nan")) is False
    assert read_ledger(db, key_file(tmp_path)) == []
    assert reg.sign("r", "gate", mean_improvement=0.3) is True
    assert reg._key is not None
    # Codex, PR 4 row 6: 1e999 parses to infinity without being NaN, Infinity or -Infinity.
    for detail, why in (
        ('{"mean_improvement":NaN}', "not finite"),
        ('{"mean_improvement":1e999}', "not finite"),
        ('{"rows":[-1e999]}', "not finite"),
        ("[1, 2]", "not an object"),
    ):
        with sqlite3.connect(db) as con:
            last = con.execute("SELECT mac FROM ledger ORDER BY id DESC LIMIT 1").fetchone()[0]
            from experiment_graph.registry import _mac

            mac = _mac(reg._key, last, "r", "gate", detail, 1.0)
            con.execute(
                "INSERT INTO ledger(run_id, event, detail, ts, mac) VALUES('r','gate',?,1.0,?)",
                (detail, mac),
            )
        con.close()
        with pytest.raises(LedgerError, match=why):
            read_ledger(db, key_file(tmp_path))
        with sqlite3.connect(db) as con:
            con.execute("DELETE FROM ledger WHERE id = (SELECT MAX(id) FROM ledger)")
        con.close()


THIRDS = """
[routing]
allow_same_vendor = false
exploration_floor = 0.1
min_runs = 1
max_shift = 0.1

[[implementer]]
vendor = "A"
model = "a1"
share = 0.3333333333333333

[[implementer]]
vendor = "B"
model = "b1"
share = 0.3333333333333333

[[implementer]]
vendor = "D"
model = "d1"
share = 0.3333333333333334

[[verifier]]
vendor = "C"
model = "c1"

[fixed]
coordinator = { vendor = "A", model = "a1" }
proposer = { vendor = "A", model = "a1" }
finisher = { vendor = "C", model = "c1" }
"""


@pytest.mark.scenario("Proposed shares still load")
def test_proposed_shares_load_back(tmp_path: Path) -> None:
    """Row 8: three thirds with a 0.1 shift, written to six digits, summed to 0.999999,
    which the loader refuses. The proposal's TOML must load as a config."""
    path = tmp_path / "routing.toml"
    path.write_text(THIRDS, encoding="utf-8")
    config = routing.load_config(path)
    new = (1 / 3 + 0.1, 1 / 3 - 0.1, 1 / 3)
    text = routing._proposal_text(config, [(3, 0), (0, 3), (1, 1)], new, "2026-12-10")
    block = text[text.index("[[implementer]]") :].split("```")[0]
    shares = [i["share"] for i in tomllib.loads(block)["implementer"]]
    assert abs(sum(shares) - 1) <= 1e-9, shares


@pytest.mark.scenario("An ablation proposal says the arm is a label")
def test_an_ablation_proposal_never_claims_a_component_was_switched_off() -> None:
    """Row 5: graph.build(arm=...) records the arm and switches nothing off, so the
    proposal must not say a component was switched off. The proposal is written and read
    whole (codex, PR 4 row 8: the first version searched the source for "switched off",
    found none, and passed on nothing)."""
    from experiment_graph import ablate

    stratum = ablate.Stratum("no-reflect", ("A", "a1"), 3, 3, 1, 2, -0.1, 3)
    text = ablate._proposal(ablate.Comparison((stratum,), {}, ()), "2026-12-11")
    flat = " ".join(text.split())
    assert "Each ablation arm is a label" in flat, text
    assert "switches nothing off yet" in flat, text
    said = re.findall(r"[^.]*\bswitch(?:ed|es)?\b[^.]*", flat)
    assert said, text  # it says what switching does, so the next line checks something
    assert all("nothing" in s for s in said), said


@pytest.mark.not_isolated
@pytest.mark.scenario("An inconclusive gate earns nothing and still ends the run")
def test_a_run_whose_gate_is_not_isolated_earns_nothing_and_is_ended(
    toy: Project,  # noqa: F811
    tmp_path: Path,
) -> None:
    """The owner decided on 10 Dec that a gate not proven isolated is inconclusive: such
    a run earns its implementer nothing, either way, and the finisher still signs its
    end, so the run is closed rather than left open for a later row to decide."""
    key = key_file(tmp_path)
    run = run_graph(
        copy_project(toy, tmp_path / "p"), tmp_path, cooperative(), _approve_when_asked(),
        key_file=key,
    )  # fmt: skip
    assert run.result.startswith("INCONCLUSIVE (gate not isolated)"), run.result
    events = [e for e in read_ledger(tmp_path / "runs.db", key) if e.run_id == run.run_id]
    gate = [e.detail.get("result") for e in events if e.event == "gate"]
    assert gate == [gates.NOT_ISOLATED], gate
    assert events[-1].event == "end", [e.event for e in events]
    assert routing.outcome(events) is None


@pytest.mark.scenario("An inconclusive gate earns nothing and still ends the run")
def test_a_plainly_inconclusive_run_earns_nothing_and_is_ended(
    toy: Project,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The plainly inconclusive path (codex, next round, row 5 on PR 3) closes the run
    the same way: its end is signed and it earns nothing."""
    real = gates.VerifierGate._gate

    def inconclusive(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        gate = real(self, *args, **kwargs)
        gate["bound_to_base"] = gate["result"] = "inconclusive"
        return gate

    monkeypatch.setattr(gates.VerifierGate, "_gate", inconclusive)
    key = key_file(tmp_path)
    run = run_graph(
        copy_project(toy, tmp_path / "p"), tmp_path, cooperative(), _approve_when_asked(),
        key_file=key,
    )  # fmt: skip
    assert run.result.startswith("INCONCLUSIVE:"), run.result
    events = [e for e in read_ledger(tmp_path / "runs.db", key) if e.run_id == run.run_id]
    assert events[-1].event == "end", [e.event for e in events]
    assert routing.outcome(events) is None
