"""bind's fail-closed paths and its check of the committed pre-registration."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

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
        data=[], baseline="python baseline.py", preregistration=["threshold.toml"]
    )
    monkeypatch.setattr(ml_verify, "load_settings", lambda base: settings)
    monkeypatch.setattr(ml_verify, "_hash_paths", lambda base, paths: "h")
    evidence = {"data_hash": "h", "baseline": baseline}
    found = bind.problems(tmp_path, evidence, "accuracy", [3], tmp_path, 0.01, True)
    assert found == ["the evidence has no per-seed baseline"], found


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
    assert bind.main([*argv, "--seeds", "3"]) == 1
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
    )  # fmt: skip
    kit = str(REPO_ROOT / "kits" / "ml")  # an adopted project has ml_checks at its root
    env = {**env, "PYTHONPATH": os.pathsep.join([env["PYTHONPATH"], kit])}
    return subprocess.run(argv, cwd=REPO_ROOT, env=env, capture_output=True, timeout=120)


def test_bind_reports_on_a_console_that_cannot_show_check_marks(tmp_path: Path) -> None:
    """Windows CI: with a cp1252 stdout, printing ✗ raised UnicodeEncodeError, so the
    binding read as a crash instead of naming the problem."""
    _, env = gates.trusted_python(sys.executable, REPO_ROOT, "experiment_graph.bind")
    res = _run_bind(tmp_path, {**env, "PYTHONIOENCODING": "cp1252"})
    out = res.stdout.decode("cp1252") + res.stderr.decode("cp1252", errors="replace")
    assert res.returncode == 1 and "Traceback" not in out, out
    assert "the evidence is not a JSON object" in out, out


def test_children_of_the_graph_write_utf8(tmp_path: Path) -> None:
    _, env = gates.trusted_python(sys.executable, REPO_ROOT, "experiment_graph.bind")
    assert env["PYTHONIOENCODING"] == "utf-8"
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


SETTINGS = "[verify]\npreregistration = {files}\nseeds = [3, 4, 5, 6, 7]\n"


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
    assert gates.registered_terms(repo, head) == (
        [("threshold.toml", terms), ("experiment.md", terms)],
        [3, 4, 5, 6, 7],
    )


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
    ],
)
def test_registered_terms_the_gate_cant_read_are_refused(
    tmp_path: Path, files: dict[str, str], said: str
) -> None:
    repo, head = _committed(tmp_path, files)
    with pytest.raises(ValueError, match=re.escape(said)):
        gates.registered_terms(repo, head)
