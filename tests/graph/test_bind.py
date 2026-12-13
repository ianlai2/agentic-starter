"""bind's fail-closed paths and its check of the committed pre-registration."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from agentgraph.core import HUMAN, InvalidAction, RunContext

from experiment_graph import bind, gates
from ml_checks import verify as ml_verify
from paths import REPO_ROOT

THRESHOLD = 'metric = "accuracy"\nmin_improvement = 0.01\nhigher_is_better = true\n'


def test_committed_threshold_must_agree_with_the_approved_text(tmp_path: Path) -> None:
    (tmp_path / "threshold.toml").write_text(THRESHOLD)
    assert (
        bind._committed_preregistration(tmp_path, ["threshold.toml"], "accuracy", 0.01, True) == []
    )
    found = bind._committed_preregistration(tmp_path, ["threshold.toml"], "accuracy", 0.05, True)
    assert len(found) == 1 and "min_improvement 0.01" in found[0], found
    found = bind._committed_preregistration(tmp_path, ["threshold.toml"], "auc", 0.01, True)
    assert len(found) == 1 and "metric 'accuracy'" in found[0], found
    found = bind._committed_preregistration(tmp_path, ["threshold.toml"], "accuracy", 0.01, False)
    assert len(found) == 1 and "higher_is_better True" in found[0], found


def test_unreadable_committed_threshold_is_a_problem(tmp_path: Path) -> None:
    (tmp_path / "threshold.toml").write_text("min_improvement = = 1\n")
    found = bind._committed_preregistration(tmp_path, ["threshold.toml"], "accuracy", 0.01, True)
    assert found and "can't be read" in found[0]
    found = bind._committed_preregistration(tmp_path, ["missing.toml"], "accuracy", 0.01, True)
    assert found and "can't be read" in found[0]


@pytest.mark.parametrize("evidence", [None, [], "x", 3])
def test_evidence_that_is_not_an_object_is_a_problem(tmp_path: Path, evidence: object) -> None:
    assert bind.problems(tmp_path, evidence, "accuracy", [3], tmp_path) == [
        "the evidence is not a JSON object"
    ]


@pytest.mark.parametrize("baseline", [[1, 2], "x", 3, True, {"per_seed": [0.5]}])
def test_a_baseline_that_is_not_an_object_is_a_problem(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, baseline: object
) -> None:
    """Codex round 2: `{"baseline": [1, 2]}` raised AttributeError inside bind instead of
    being reported; malformed evidence is a problem bind names, never a crash."""
    (tmp_path / "threshold.toml").write_text(THRESHOLD)
    settings = SimpleNamespace(
        data=[], baselines={"default": "python baseline.py"}, preregistration=["threshold.toml"]
    )
    monkeypatch.setattr(ml_verify, "load_settings", lambda base: settings)
    monkeypatch.setattr(ml_verify, "_hash_paths", lambda base, paths: "h")
    evidence = {"data_hash": "h", "baseline": baseline}
    found = bind.problems(
        tmp_path, evidence, "accuracy", [3], tmp_path, 0.01, True, 0.05, "default"
    )
    assert found == ["the evidence has no per-seed baseline"], found


@pytest.mark.scenario("Evidence against another baseline is refused")
@pytest.mark.parametrize(
    ("named", "approved", "said"),
    [
        ("other", "default", "the evidence ran baseline 'other', but the approved"),
        (None, "majority", "the evidence ran baseline 'default', but the approved"),
        ("default", "prior", "the approved baseline 'prior' isn't registered"),
        ("default", None, "no approved baseline name"),
    ],
    ids=["another-name", "unnamed-reads-default", "unregistered", "none-approved"],
)
def test_evidence_against_another_baseline_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    named: str | None,
    approved: str | None,
    said: str,
) -> None:
    """Steering's item 5d: the evidence must name the baseline the approved
    pre-registration names (unnamed, from before names, it ran `default`); bind refuses
    it before running anything, and refuses an approved name the base doesn't register."""
    (tmp_path / "threshold.toml").write_text(THRESHOLD)
    settings = SimpleNamespace(
        data=[],
        baselines={"default": "python b.py", "majority": "python m.py"},
        preregistration=["threshold.toml"],
        run_timeout=60,
    )
    monkeypatch.setattr(ml_verify, "load_settings", lambda base: settings)
    monkeypatch.setattr(ml_verify, "_hash_paths", lambda base, paths: "h")
    # a re-run at the base that agrees with the evidence: only the name can refuse it
    monkeypatch.setattr(ml_verify, "_seed_metrics", lambda *a: {"accuracy": 0.5})
    block: dict[str, object] = {"per_seed": {"3": {"accuracy": 0.5}}}
    if named is not None:
        block["name"] = named
    evidence = {"data_hash": "h", "baseline": block}
    found = bind.problems(tmp_path, evidence, "accuracy", [3], tmp_path, 0.01, True, 0.05, approved)
    assert len(found) == 1 and said in found[0], found


@pytest.mark.scenario("The binding compares no seed")
def test_an_empty_seed_list_is_a_problem(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Codex, PR 3 row 5: `problems()` with no seeds compared no baseline and found
    nothing, so a binding that checked nothing read as bound."""
    (tmp_path / "threshold.toml").write_text(THRESHOLD)
    settings = SimpleNamespace(
        data=[], baselines={"default": "python baseline.py"}, preregistration=["threshold.toml"]
    )
    monkeypatch.setattr(ml_verify, "load_settings", lambda base: settings)
    monkeypatch.setattr(ml_verify, "_hash_paths", lambda base, paths: "h")
    evidence = {"data_hash": "h", "baseline": {"per_seed": {"3": {"accuracy": 0.5}}}}
    found = bind.problems(tmp_path, evidence, "accuracy", [], tmp_path, 0.01, True)
    assert found == ["no seeds to compare the baseline on: the approved seeds are empty"], found


def test_a_base_without_settings_is_a_problem(tmp_path: Path) -> None:
    found = bind.problems(tmp_path, {}, "accuracy", [3], tmp_path)
    assert len(found) == 1 and "approved base's settings" in found[0], found


@pytest.mark.parametrize("text", ["", "{not json", "[1, 2]"])
def test_cli_fails_on_empty_or_unparseable_evidence(
    tmp_path: Path, text: str, capsys: pytest.CaptureFixture[str]
) -> None:
    evidence = tmp_path / "evidence.json"
    evidence.write_text(text)
    argv = ["--base", str(tmp_path), "--evidence", str(evidence), "--metric", "accuracy"]
    assert bind.main([*argv, "--seeds", "3", "--baseline", "default"]) == 1
    assert "✗" in capsys.readouterr().out


def test_a_toml_preregistration_must_state_what_it_fixes(tmp_path: Path) -> None:
    (tmp_path / "threshold.toml").write_text('metric = "accuracy"\n')
    found = bind._committed_preregistration(tmp_path, ["threshold.toml"], "accuracy", 0.01, True)
    assert len(found) == 1 and "doesn't state ['min_improvement', 'higher_is_better']" in found[0]


def _run_bind(tmp_path: Path, env: dict[str, str]) -> subprocess.CompletedProcess[bytes]:
    evidence = tmp_path / "evidence.json"
    evidence.write_text("[]")
    argv, _ = gates.trusted_python(
        sys.executable, REPO_ROOT, "experiment_graph.bind",
        "--base", str(tmp_path), "--evidence", str(evidence), "--metric", "m", "--seeds", "3",
        "--baseline", "default",
    )  # fmt: skip
    kit = str(REPO_ROOT / "kits" / "ml")  # an adopted project has ml_checks at its root
    env = {**env, "PYTHONPATH": os.pathsep.join([env["PYTHONPATH"], kit])}
    return subprocess.run(argv, cwd=REPO_ROOT, env=env, capture_output=True, timeout=120)


def test_bind_reports_without_raising_on_a_console_that_cannot_show_check_marks(
    tmp_path: Path,
) -> None:
    """Windows CI: with a cp1252 stdout, printing ✗ raised UnicodeEncodeError, so the
    binding read as a crash instead of naming the problem."""
    _, env = gates.trusted_python(sys.executable, REPO_ROOT, "experiment_graph.bind")
    res = _run_bind(tmp_path, {**env, "PYTHONIOENCODING": "cp1252"})
    out = res.stdout.decode("cp1252") + res.stderr.decode("cp1252", errors="replace")
    assert res.returncode == 1 and "Traceback" not in out, out
    assert "the evidence is not a JSON object" in out, out


def test_children_of_the_graph_write_utf8(tmp_path: Path) -> None:
    _, env = gates.trusted_python(sys.executable, REPO_ROOT, "experiment_graph.bind")
    assert env.get("PYTHONIOENCODING") == "utf-8", env
    res = _run_bind(tmp_path, env)
    assert "✗ the evidence is not a JSON object" in res.stdout.decode("utf-8"), res


MARKDOWN = (
    "# Pre-registration\n\nProse the human reads.\n\n```toml\n" + THRESHOLD + "```\n\nMore prose.\n"
)


def test_a_markdown_preregistration_is_compared_through_its_toml_block(tmp_path: Path) -> None:
    (tmp_path / "experiment.md").write_text(MARKDOWN, encoding="utf-8")
    check = bind._committed_preregistration
    assert check(tmp_path, ["experiment.md"], "accuracy", 0.01, True) == []
    found = check(tmp_path, ["experiment.md"], "accuracy", 0.05, True)
    assert len(found) == 1 and "experiment.md" in found[0] and "0.01" in found[0], found


def test_a_markdown_preregistration_needs_exactly_one_toml_block(tmp_path: Path) -> None:
    """Steering's review of items 1-5, finding 7: only the first block was compared, so a
    second block could say anything. Two blocks are a problem, naming the count."""
    second = "```toml\n" + THRESHOLD.replace("0.01", "0.5") + "```\n"
    (tmp_path / "experiment.md").write_text(MARKDOWN + second, encoding="utf-8")
    found = bind._committed_preregistration(tmp_path, ["experiment.md"], "accuracy", 0.01, True)
    assert len(found) == 1 and "2 fenced ```toml blocks" in found[0], found


@pytest.mark.parametrize(
    ("name", "text"),
    [("experiment.md", "# Pre-registration\n\nNo machine-readable block.\n"), ("notes.txt", "x")],
    ids=["markdown-without-a-block", "unknown-format"],
)
def test_a_listed_file_bind_cannot_compare_is_a_problem(
    tmp_path: Path, name: str, text: str
) -> None:
    """Skipping a file it can't read was how bind compared nothing for a template adopter."""
    (tmp_path / name).write_text(text, encoding="utf-8")
    found = bind._committed_preregistration(tmp_path, [name], "accuracy", 0.01, True)
    assert len(found) == 1 and "can't compare" in found[0], found
    assert not found[0].startswith(bind.INCONCLUSIVE), found


@pytest.mark.scenario("The binding compares no pre-registration file")
def test_comparing_nothing_is_inconclusive_never_a_pass(tmp_path: Path) -> None:
    found = bind._committed_preregistration(tmp_path, [], "accuracy", 0.01, True)
    assert len(found) == 1 and found[0].startswith(bind.INCONCLUSIVE), found
    assert bind.exit_code(found) == 2
    assert bind.exit_code(["the data was changed"]) == 1
    assert bind.exit_code([*found, "the data was changed"]) == 1
    assert bind.exit_code([]) == 0


@pytest.mark.parametrize(
    ("states", "result"),
    [
        (["pass", "pass", "pass"], "pass"),
        (["pass", "inconclusive", "pass"], "inconclusive"),
        (["fail", "inconclusive", "pass"], "fail"),
        (["pass", "fail", "pass"], "fail"),
    ],
)
def test_the_gate_result_has_three_values(states: list[str], result: str) -> None:
    assert gates.overall(states) == result
    assert gates.state(2) == "inconclusive" and gates.state(0) == "pass"
    assert gates.state(1) == "fail" and gates.state(0, timed_out=True) == "fail"


def test_the_gate_and_bind_read_the_same_block() -> None:
    # The proposer gate reads the registered terms before approval, bind after the job:
    # both must find the same fenced block in a markdown pre-registration.
    assert gates.TOML_BLOCK.pattern == bind.TOML_BLOCK.pattern
    assert gates.TOML_BLOCK.flags == bind.TOML_BLOCK.flags


def _committed(tmp_path: Path, files: dict[str, str]) -> tuple[Path, str]:
    repo = tmp_path / "repo"
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text, encoding="utf-8")
    for args in (
        ["init", "-q", "-b", "main"],
        ["add", "-A"],
        ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "base"],
    ):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)
    head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    )
    return repo, head.stdout.strip()


SETTINGS = (
    "[verify]\npreregistration = {files}\nseeds = [3, 4, 5, 6, 7]\n"
    'baseline = "python b.py --seed {{seed}}"\n'
)


def test_the_registered_terms_are_read_as_committed(tmp_path: Path) -> None:
    md = f"# Plan\n\n```toml\n{THRESHOLD}```\n"
    repo, head = _committed(
        tmp_path,
        {
            "experiments/verify.toml": SETTINGS.format(files='["threshold.toml", "experiment.md"]'),
            "threshold.toml": THRESHOLD,
            "experiment.md": md,
        },
    )
    (repo / "threshold.toml").write_text(THRESHOLD.replace("0.01", "0.5"))  # not committed
    terms = {"metric": "accuracy", "min_improvement": 0.01, "higher_is_better": True}
    terms["alpha"] = gates.DEFAULT_ALPHA  # unstated: the default, as bind reads it
    assert gates.registered_terms(repo, head) == gates.Registered(
        files=(("threshold.toml", terms), ("experiment.md", terms)),
        seeds=(3, 4, 5, 6, 7),
        used_seeds=None,
        baselines={"default": "python b.py --seed {seed}"},
    )


def _prereg(extra: str = "") -> str:
    statements = 'hypothesis = "C=0.5 lifts accuracy"\nbaseline = "default"\n'
    return (
        statements + THRESHOLD + "seeds = [3, 4, 5, 6, 7]\n" + extra + "[budget]\nmax_calls = 9\n"
    )


def _gate_on(tmp_path: Path, used: str | None) -> gates.ProposerGate:
    settings = SETTINGS.format(files='["threshold.toml"]')
    if used is not None:
        settings += f"used_seeds = {used}\n"
    files = {"experiments/verify.toml": settings, "threshold.toml": THRESHOLD}
    repo, _ = _committed(tmp_path, files)
    return gates.ProposerGate(None, [], repo)


@pytest.mark.scenario("A pre-registration that doesn't say confirmatory is exploratory")
def test_a_preregistration_that_doesnt_say_confirmatory_is_exploratory(tmp_path: Path) -> None:
    """Steering's condition 1: nothing becomes confirmatory by omission."""
    assert gates.parse_preregistration(_prereg()).confirmatory is False
    shown = _gate_on(tmp_path, "[]")._registered(gates.parse_preregistration(_prereg()))
    assert "an exploratory pre-registration (confirmatory = false)" in shown, shown
    for value in ('"yes"', "1", "[]"):
        with pytest.raises(ValueError, match="confirmatory = true or false"):
            gates.parse_preregistration(_prereg(f"confirmatory = {value}\n"))


@pytest.mark.scenario("A confirmatory pre-registration on used seeds")
@pytest.mark.parametrize(
    ("used", "refused"),
    [("[0, 1, 2, 3, 4, 5, 6, 7]", "[3, 4, 5, 6, 7]"), ("[5]", "[5]"), (None, "[3, 4, 5, 6, 7]")],
    ids=["all-used", "one-used", "no-list"],
)
def test_a_confirmatory_preregistration_on_used_seeds_is_refused(
    tmp_path: Path, used: str | None, refused: str
) -> None:
    """A seed `used_seeds` marks has run, so a result on it confirms nothing; with no
    `used_seeds` list the gate can't tell, and counts every seed as used."""
    gate = _gate_on(tmp_path, used)
    confirmatory = gates.parse_preregistration(_prereg("confirmatory = true\n"))
    with pytest.raises(InvalidAction, match=re.escape(f"seeds {refused} are marked used")):
        gate._registered(confirmatory)
    shown = gate._registered(gates.parse_preregistration(_prereg()))  # exploratory: allowed
    assert "an exploratory pre-registration" in shown, shown


@pytest.mark.scenario("Code hands the proposer the registered terms")
def test_the_brief_says_when_the_registered_terms_cant_be_read(tmp_path: Path) -> None:
    """The brief reads with the gate's reader; terms it can't read are said, not guessed."""
    settings = SETTINGS.format(files='["threshold.toml"]')
    repo, head = _committed(tmp_path, {"experiments/verify.toml": settings})
    brief = gates.proposer_brief(repo, head, 12)
    assert f"Code could not read the registered terms at the base {head[:12]}" in brief, brief
    assert "```toml" not in brief, brief


@pytest.mark.scenario("A pre-registration published inside its fence")
def test_a_preregistration_published_inside_its_fence_is_refused_with_the_fix(
    tmp_path: Path,
) -> None:
    """The brief offers its block inside a ```toml fence; a model that copies the fence
    too publishes text that isn't TOML. The brief says to leave the fence out, and the
    parse error names that fix (a parse error is refused alone, before the terms)."""
    settings = SETTINGS.format(files='["threshold.toml"]')
    repo, head = _committed(
        tmp_path, {"experiments/verify.toml": settings, "threshold.toml": THRESHOLD}
    )
    brief = gates.proposer_brief(repo, head, 12)
    assert "without the ``` lines" in brief, brief
    block = re.search(r"```toml\n(.*?)```", brief, re.S)
    assert block, brief
    gates.parse_preregistration(block.group(1))  # the lines alone parse
    copied = f"```toml\n{block.group(1)}```"
    for fenced in (copied, f"Here it is:\n\n{copied}\n"):
        with pytest.raises(ValueError, match="without the ``` lines"):
            gates.parse_preregistration(fenced)
    with pytest.raises(ValueError, match="not valid TOML") as plain:
        gates.parse_preregistration("metric = ")
    assert "```" not in str(plain.value)  # the hint only where a fence is


@pytest.mark.scenario("Seeds other than the project's list")
@pytest.mark.parametrize(
    ("seeds", "refused"),
    [("[1, 2, 3, 4, 5, 6, 7, 8]", True), ("[3, 4, 5, 6, 8]", True), ("[7, 6, 5, 4, 3]", False)],
    ids=["more", "one-other", "same-set-reordered"],
)
def test_seeds_other_than_the_projects_list_are_refused(
    tmp_path: Path, seeds: str, refused: bool
) -> None:
    """The job runs the seeds experiments/verify.toml lists; the judge compares them as a
    set with the approved ones, so only the order may differ."""
    gate = _gate_on(tmp_path, "[]")
    prereg = gates.parse_preregistration(
        _prereg().replace("seeds = [3, 4, 5, 6, 7]", f"seeds = {seeds}")
    )
    if not refused:
        assert "- seeds: proposed [7, 6, 5, 4, 3]" in gate._registered(prereg)
        return
    with pytest.raises(InvalidAction) as err:
        gate._registered(prereg)
    assert "lists seeds [3, 4, 5, 6, 7], the seeds the job runs" in str(err.value), err.value
    assert "write seeds = [3, 4, 5, 6, 7]" in str(err.value), err.value


@pytest.mark.scenario("A confirmatory pre-registration on fresh seeds")
def test_a_confirmatory_preregistration_on_fresh_seeds_is_shown_as_confirmatory(
    tmp_path: Path,
) -> None:
    shown = _gate_on(tmp_path, "[0, 1, 2]")._registered(
        gates.parse_preregistration(_prereg("confirmatory = true\n"))
    )
    assert "used seeds (experiments/verify.toml used_seeds): [0, 1, 2]" in shown, shown
    assert "fresh among the proposed: [3, 4, 5, 6, 7]" in shown, shown
    assert "a confirmatory pre-registration (confirmatory = true)" in shown, shown


@pytest.mark.parametrize(
    ("files", "said"),
    [
        ({"experiments/verify.toml": SETTINGS.format(files="[]")}, "lists no `preregistration`"),
        ({"experiments/verify.toml": "[verify\n"}, "can't read experiments/verify.toml"),
        ({"experiments/verify.toml": SETTINGS.format(files='["t.toml"]')}, "t.toml can't be read"),
        (
            {"experiments/verify.toml": SETTINGS.format(files='["e.md"]'), "e.md": "# none\n"},
            "exactly one fenced",
        ),
        (
            {"experiments/verify.toml": SETTINGS.format(files='["t.txt"]'), "t.txt": THRESHOLD},
            "isn't a .toml file",
        ),
        (
            {"experiments/verify.toml": SETTINGS.format(files='["t.toml"]'), "t.toml": "x = ["},
            "t.toml at the base can't be read",
        ),
        (
            {
                "experiments/verify.toml": SETTINGS.format(files='["t.toml"]'),
                "t.toml": 'metric = "accuracy"\n',
            },
            "doesn't state ['min_improvement', 'higher_is_better']",
        ),
        (
            {
                "experiments/verify.toml": SETTINGS.format(files='["t.toml"]')
                + 'used_seeds = ["3"]\n',
                "t.toml": THRESHOLD,
            },
            "`used_seeds` must be a list of integers",
        ),
        (
            {
                "experiments/verify.toml": SETTINGS.format(files='["t.toml"]').replace(
                    "seeds = [3, 4, 5, 6, 7]", 'seeds = "3-7"'
                ),
                "t.toml": THRESHOLD,
            },
            "`seeds` must be a list of integers",
        ),
    ],
)
def test_registered_terms_the_gate_cant_read_are_refused(
    tmp_path: Path, files: dict[str, str], said: str
) -> None:
    repo, head = _committed(tmp_path, files)
    with pytest.raises(ValueError, match=re.escape(said)):
        gates.registered_terms(repo, head)


def _proposer_step(
    gate: gates.ProposerGate,
    run_id: str,
    board: dict[str, str],
    said: list[str],
    wrote: str = "",
    sender: str = HUMAN,
) -> dict[str, Any]:
    """One proposer turn through the gate's `after`: the human's lines in the inbox, and
    a pre-registration written by the agent, if any."""
    action: dict[str, Any] = {"notes": "", "send": [], "artifacts": [], "final": ""}
    if wrote:
        action["artifacts"].append({"key": gates.PREREG, "content": wrote})
    inp = SimpleNamespace(
        artifacts=board, inbox=[{"from": sender, "content": line} for line in said]
    )
    out, _ = gate.after(inp, RunContext(run_id, "proposer"), action, {})  # type: ignore[no-untyped-call]
    return {a["key"]: a["content"] for a in out["artifacts"]}


def asked_text(gate: gates.ProposerGate, run_id: str, text: str) -> str:
    """The question the gate sends the human for `text` in `run_id`."""
    action: dict[str, Any] = {"notes": "", "send": [], "artifacts": [], "final": ""}
    action["artifacts"].append({"key": gates.PREREG, "content": text})
    inp = SimpleNamespace(artifacts={}, inbox=[])
    out, _ = gate.after(inp, RunContext(run_id, "proposer"), action, {})  # type: ignore[no-untyped-call]
    return str(next(s["content"] for s in out["send"] if s["to"] == HUMAN))


def gate_head(gate: gates.ProposerGate) -> str:
    out = subprocess.run(
        ["git", "-C", str(gate.repo), "rev-parse", "HEAD"], check=True, capture_output=True,
        text=True,
    )  # fmt: skip
    return out.stdout.strip()


@pytest.mark.scenario("An approval code from another run or another base")
def test_the_approval_code_binds_the_run_and_the_base(tmp_path: Path) -> None:
    """Steering's item (1) after the fourth live attempt: two runs on different bases were
    asked to approve the same code, because it hashed the pre-registration text alone. The
    code a human types names this run and this base too: the same text approved in another
    run, or after the base moved, is not approved."""
    gate = _gate_on(tmp_path, "[]")
    text = _prereg()
    asked = _proposer_step(gate, "run-a", {}, [], wrote=text)
    request = json.loads(asked[gates.APPROVAL_REQUEST])
    found = re.search(r"`approve ([0-9a-f]{12})`", asked_text(gate, "run-a", text))
    assert found, "the question names no code"
    code = found.group(1)
    board = {gates.PREREG: text}
    assert gates.APPROVAL in _proposer_step(gate, "run-a", board, [f"approve {code}"])
    # The same text and code, typed in another run, approves nothing.
    assert gates.APPROVAL not in _proposer_step(gate, "run-b", board, [f"approve {code}"])
    assert request["run"] == "run-a" and request["code"].startswith(code), request
    assert request["base"] == gate_head(gate), request
    approval = _proposer_step(gate, "run-a", board, [f"approve {code}"])[gates.APPROVAL]
    assert gates.approved({**board, gates.APPROVAL: approval}, "run-a") is not None
    # The same approval, carried into another run's board, approves nothing there.
    assert gates.approved({**board, gates.APPROVAL: approval}, "run-b") is None
    # The same run after the base moved: the code shown was made at the old base.
    (gate.repo / "other.txt").write_text("moved\n", encoding="utf-8")
    for args in (
        ["add", "-A"],
        ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "move"],
    ):
        subprocess.run(["git", "-C", str(gate.repo), *args], check=True, capture_output=True)
    assert gates.APPROVAL not in _proposer_step(gate, "run-a", board, [f"approve {code}"])


@pytest.mark.scenario("Approval from someone other than the human")
def test_the_right_code_from_another_agent_approves_nothing(tmp_path: Path) -> None:
    """The run-level test's forged approval arrives before any pre-registration exists, so it
    can't see the sender filter (advisor review): here the right code, for this run and base,
    reaches the gate from the coordinator once the pre-registration is on the board."""
    gate = _gate_on(tmp_path, "[]")
    text = _prereg()
    found = re.search(r"`approve ([0-9a-f]{12})`", asked_text(gate, "run-a", text))
    assert found, "the question names no code"
    board = {gates.PREREG: text}
    said = [f"approve {found.group(1)}"]
    assert gates.APPROVAL not in _proposer_step(gate, "run-a", board, said, sender="coordinator")
    assert gates.APPROVAL in _proposer_step(gate, "run-a", board, said)


def test_the_committed_alpha_must_agree_with_the_approved_one(tmp_path: Path) -> None:
    """Alpha is pre-registered like the bar: the gate and the project's judge must test at
    the same level. A file that states none means the default, 0.05."""
    (tmp_path / "threshold.toml").write_text(THRESHOLD)
    check = bind._committed_preregistration
    assert check(tmp_path, ["threshold.toml"], "accuracy", 0.01, True, 0.05) == []
    found = check(tmp_path, ["threshold.toml"], "accuracy", 0.01, True, 0.2)
    assert len(found) == 1 and "alpha 0.05" in found[0] and "0.2" in found[0], found
    (tmp_path / "threshold.toml").write_text(THRESHOLD + "alpha = 0.2\n")
    assert check(tmp_path, ["threshold.toml"], "accuracy", 0.01, True, 0.2) == []


def test_bind_and_the_gate_default_to_the_same_alpha() -> None:
    assert bind.DEFAULT_ALPHA == gates.DEFAULT_ALPHA == 0.05


@pytest.mark.scenario("The gate ignores an evidence folder's seeds")
def test_the_gate_reads_used_seeds_only_at_the_base_never_an_evidence_folder(
    tmp_path: Path,
) -> None:
    """Steering's item 5b: a run's `seeds-used.json` counts only once a human commits its
    seeds to `used_seeds`; the gate reads `used_seeds` at the approved base and the
    registry, never an evidence folder, so a seed named only there stays fresh."""
    repo = tmp_path / "repo"
    files = {
        "experiments/verify.toml": (
            '[verify]\npreregistration = ["threshold.toml"]\nseeds = [8, 9]\nused_seeds = [0]\n'
        ),
        "threshold.toml": 'metric = "accuracy"\nmin_improvement = 0.1\nhigher_is_better = true\n',
        "openspec/live-run/control/seeds-used.json": json.dumps(
            {"seeds": [8], "settings": "experiments/verify.toml"}
        ),
    }
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", str(repo)]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "base"], check=True)
    base = subprocess.run(
        [*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    reg = gates.registered_terms(repo, base)
    assert reg.used([8, 9]) == {0}, reg
