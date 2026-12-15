"""Every check, parser and validator fails on empty input and on unparseable input.

A check that passes when it was handed nothing, or something it couldn't read,
gives false confidence. Each public check in ``ml_checks`` (its ``CHECKS``), and
every public function of ``verify``, ``governance``, ``corrections`` and
``notes_evidence`` (found by
inspecting the modules, so a new one can't be missed), needs an "empty" and an
"unparseable" case below, or a reason in NOT_APPLICABLE.

Each case names how it must fail: the exception type and a message fragment, so a
crash from a typo (an unrelated TypeError) doesn't count; or REPORTS, a non-empty
list of problems.

No ``from __future__ import annotations``: jaxtyping needs real annotation objects.
"""

import importlib
import inspect
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import notes_evidence
import numpy as np
import pandas as pd
import pandera.pandas as pa
import pytest
import seeds_used
import vendor_graph
from sklearn.preprocessing import StandardScaler

import corrections
import governance
import public_text
from experiment_graph import ablate, metrics, registry, routing
from ml_checks import verify
from ml_checks.config import RunConfig, load_config
from ml_checks.errors import CheckFailed
from ml_checks.leakage import (
    assert_fit_excludes,
    assert_no_group_overlap,
    assert_no_row_overlap,
    assert_temporal_order,
    fit_guard,
)
from ml_checks.regression import assert_deterministic, assert_golden_metric
from ml_checks.schema import assert_schema
from ml_checks.shapes import Float, shapecheck
from ml_checks.stats import (
    assert_significant_improvement,
    paired_bootstrap_ci,
    paired_differences,
    paired_permutation_test,
    verdict,
)

KINDS = ("empty", "unparseable")
CHECK_MODULES = [
    "ml_checks.leakage",
    "ml_checks.schema",
    "ml_checks.shapes",
    "ml_checks.config",
    "ml_checks.regression",
    "ml_checks.stats",
]
PARSER_MODULES = {
    "verify": verify,
    "governance": governance,
    "corrections": corrections,
    "public_text": public_text,
    "notes_evidence": notes_evidence,
    "vendor_graph": vendor_graph,
    "metrics": metrics,
    "routing": routing,
    "ablate": ablate,
    "registry": registry,
    "seeds_used": seeds_used,
}


def parsers() -> list[str]:
    """Every public function defined in the parser modules, as 'module.function'."""
    return [
        f"{prefix}.{name}"
        for prefix, module in PARSER_MODULES.items()
        for name, fn in inspect.getmembers(module, inspect.isfunction)
        if not name.startswith("_") and fn.__module__ == module.__name__
    ]


CLI = "the command-line entry point; every step it runs has its own cases here"
_REPO = Path(__file__).resolve().parents[1]
NOTHING_IS_FINE = "nothing to report is the right answer when there is nothing yet"
NOT_APPLICABLE: dict[tuple[str, str], str] = {
    ("shapecheck", "empty"): "a zero-length axis is a valid shape; the dims must still agree",
    ("corrections.collect", "empty"): NOTHING_IS_FINE + " (a change with no corrections)",
    ("corrections.check", "empty"): NOTHING_IS_FINE + " (a change with no corrections)",
    ("governance.check_repeated", "empty"): NOTHING_IS_FINE + " (no corrections, no repeats)",
    ("governance.check_scenarios", "empty"): NOTHING_IS_FINE + " (no finished change yet)",
    ("corrections.count", "empty"): "counts corrections collect already parsed; parses nothing",
    ("corrections.count", "unparseable"): "counts corrections collect already parsed",
    ("governance.ready_claim", "empty"): (
        "finds a 'Ready to merge: yes' line; an empty body makes no claim, which is the safe"
        " answer (not ready), and check_pr_body reports the empty body"
    ),
    ("governance.ready_claim", "unparseable"): (
        "a body it can't read as a claim makes none (not ready); check_pr_body reports it"
    ),
    ("verify.main", "empty"): CLI,
    ("verify.main", "unparseable"): CLI,
    ("governance.main", "empty"): CLI,
    ("governance.main", "unparseable"): CLI,
    ("corrections.main", "empty"): CLI,
    ("corrections.main", "unparseable"): CLI,
    ("public_text.main", "empty"): CLI,
    ("public_text.main", "unparseable"): CLI,
    ("public_text.problems", "empty"): "empty text carries nothing private; check_diff and the"
    " CLI refuse an empty diff or body",
    ("public_text.added_lines", "empty"): "an empty diff adds no lines; check_diff refuses it",
    ("public_text.added_lines", "unparseable"): "splits a diff check_diff then checks",
    ("public_text.problems", "unparseable"): "any text is text: it reports what it finds",
    ("seeds_used.main", "empty"): CLI,
    ("seeds_used.main", "unparseable"): CLI,
    ("seeds_used.unrecorded_report", "empty"): (
        "a file that isn't a driver's report is not evidence to hold; check_record reads records"
    ),
    ("seeds_used.unrecorded_report", "unparseable"): (
        "a file that isn't a driver's report is not evidence to hold; check_record reads records"
    ),
    ("vendor_graph.main", "empty"): CLI,
    ("vendor_graph.main", "unparseable"): CLI,
    ("notes_evidence.main", "empty"): CLI,
    ("notes_evidence.main", "unparseable"): CLI,
    ("notes_evidence.check_notes", "empty"): (
        "an empty notes file makes no claim; check_repo fails a repo whose notes compare"
        " nothing (its own cases below)"
    ),
    ("ablate.main", "empty"): CLI,
    ("ablate.main", "unparseable"): CLI,
    ("metrics.main", "empty"): CLI,
    ("metrics.main", "unparseable"): CLI,
    ("metrics.finished_runs", "empty"): "reads a connection metrics.connect already checked",
    ("metrics.finished_runs", "unparseable"): "reads a connection metrics.connect already checked",
    ("routing.rewards", "empty"): NOTHING_IS_FINE + " (no history before the first run)",
    ("routing.signed_plan", "empty"): (
        "reads rows read_ledger already verified and parsed; no plan row is None, which"
        " rewards and ablate treat as a run that doesn't count"
    ),
    ("routing.signed_plan", "unparseable"): "reads rows read_ledger already parsed",
    ("metrics.planned_runs", "empty"): "reads a connection metrics.connect already checked;"
    " an empty routing table is tested in test_ablate (no plans in it yet)",
    ("metrics.planned_runs", "unparseable"): "reads a connection metrics.connect already"
    " checked; a run planned twice is refused (test_a_run_planned_twice_is_refused)",
    ("routing.same_vendor", "empty"): "compares two vendor strings load_config validated",
    ("routing.same_vendor", "unparseable"): "compares two strings; parses nothing",
    ("routing.plan", "empty"): "takes a Config load_config validated; reads nothing else",
    ("routing.plan", "unparseable"): "takes a Config load_config validated; reads nothing else",
    ("routing.outcome", "empty"): NOTHING_IS_FINE + " (a run with no signed rows doesn't count)",
    ("routing.outcome", "unparseable"): "takes rows read_ledger already verified",
    ("routing.signed_arm", "empty"): NOTHING_IS_FINE + " (no approval signed: no arm)",
    ("routing.signed_arm", "unparseable"): "takes rows read_ledger already verified",
    ("routing.signed_runs", "empty"): NOTHING_IS_FINE + " (no ledger before the first run)",
    ("registry.checked_findings", "empty"): NOTHING_IS_FINE + " (no findings before the first run)",
    ("registry.read_key", "unparseable"): "a key is raw bytes, nothing to parse: any 32 or more"
    " are a key, and fewer are refused (the empty case)",
    ("routing.main", "empty"): CLI,
    ("routing.main", "unparseable"): CLI,
    ("registry.work_tree_of", "empty"): "takes a path, not content: an empty path is the"
    " current directory, judged like any other",
    ("registry.work_tree_of", "unparseable"): "checks where a path is; reads no file",
    ("routing.outside_work_trees", "empty"): "takes a path, not content: an empty path is the"
    " current directory, judged like any other (refused inside a work tree)",
    ("routing.outside_work_trees", "unparseable"): "checks where a path is; reads no file",
    ("routing.factory", "empty"): "wraps a Plan in a function; parses nothing",
    ("routing.factory", "unparseable"): "wraps a Plan in a function; parses nothing",
}


def _ci(tmp: Path, text: str) -> list[str]:
    (tmp / ".github" / "workflows").mkdir(parents=True)
    (tmp / ".github" / "workflows" / "ci.yml").write_text(text, encoding="utf-8")
    return governance.ci_jobs(tmp)


def _key(tmp: Path) -> Path:
    """A valid ledger key, so a case reaches the input it is about."""
    path = tmp / "ledger.key"
    path.write_bytes(b"k" * 32)
    return path


def _file(tmp: Path, name: str, text: str) -> Path:
    path = tmp / name
    path.write_text(text, encoding="utf-8")
    return path


REPORTS = "reports"  # the call returns a non-empty list of problems


@dataclass(frozen=True)
class Case:
    """How a call must fail: raise `expect` with `match` in the message, or REPORTS."""

    run: Callable[[Path], Any]
    expect: type[BaseException] | str | bool
    match: str = ""


def _seed_repo(t: Path, record: str | None) -> tuple[Path, str, str]:
    """A git repository holding a `seeds-used.json` with `record` as its text, committed (None:
    a repository with no commit at all): the repository, the commit and the record's path."""
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", str(t)]
    subprocess.run([*git, "init", "-q"], check=True)
    if record is None:
        return t, "HEAD", seeds_used.NAME
    (t / seeds_used.NAME).write_text(record, encoding="utf-8")
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "record"], check=True)
    return t, "HEAD", seeds_used.NAME


def raises(expect: type[BaseException], match: str, run: Callable[[Path], Any]) -> Case:
    assert match, "name a message fragment, so an unrelated crash can't pass"
    return Case(run, expect, match)


def reports(run: Callable[[Path], Any]) -> Case:
    return Case(run, REPORTS)


def _named_test(tmp: Path, text: str) -> list[str]:
    """A test file holding `text`, asked for its test `test_x` (`governance.collected` read
    through the one check that uses it): an empty or unparseable file names no test."""
    (tmp / "tests").mkdir(exist_ok=True)
    (tmp / "tests" / "test_e.py").write_text(text, encoding="utf-8")
    found = governance._missing_test(tmp, "tests/test_e.py::test_x")
    return [found] if found else []


def _notes_evidence_file(tmp: Path, text: str) -> object:
    """Evidence is read as committed, so the file is committed first."""
    (tmp / "evidence.json").write_text(text, encoding="utf-8")
    from test_notes_evidence import commit

    commit(tmp, "evidence.json")
    return notes_evidence.load_evidence(tmp, "evidence.json")


def _repo_notes(tmp: Path, text: str) -> list[str]:
    notes = tmp / "openspec" / "changes" / "c" / "notes.md"
    notes.parent.mkdir(parents=True)
    notes.write_text(text, encoding="utf-8")
    return notes_evidence.check_repo(tmp)[0]


def _vendor_record(tmp: Path, text: str) -> Path:
    (tmp / "vendor").mkdir(parents=True, exist_ok=True)
    (tmp / "vendor" / "graph.json").write_text(text, encoding="utf-8")
    return tmp


FRAME = pd.DataFrame({"g": [1, 2, 3], "x": [0.1, 0.2, 0.3]})


class Cfg(RunConfig):
    lr: float


@shapecheck
def _rows(x: Float[np.ndarray, "n features"]) -> Float[np.ndarray, " n"]:
    out: np.ndarray = x.sum(1)
    return out


def _toml(tmp: Path, text: str) -> Path:
    path = tmp / "cfg.toml"
    path.write_text(text, encoding="utf-8")
    return path


def _verify_repo(tmp: Path, toml: str, commit: bool = False) -> Path:
    (tmp / "experiments").mkdir(parents=True, exist_ok=True)
    (tmp / "experiments" / "verify.toml").write_text(toml, encoding="utf-8")
    if commit:  # so doctor sees only the settings, not an uncommitted file
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        subprocess.run(["git", "init", "-q", str(tmp)], check=True)
        subprocess.run([*git, "-C", str(tmp), "add", "-A"], check=True)
        subprocess.run([*git, "-C", str(tmp), "commit", "-qm", "s"], check=True)
    return tmp


BAD_TOML = "[verify\nsmoke="


def _evidence_file(tmp: Path, text: str) -> Any:
    path = tmp / "evidence.json"
    path.write_text(text, encoding="utf-8")
    return verify.check_evidence(tmp, path)


def _write_agents(tmp: Path, text: str) -> Path:
    (tmp / "AGENTS.md").write_text(text, encoding="utf-8")
    return tmp


def _banned(tmp: Path, text: str) -> Path:
    (tmp / "experiments").mkdir()
    (tmp / "experiments" / "banned.toml").write_text(text, encoding="utf-8")
    return tmp


def _agents(tmp: Path, text: str) -> list[str]:
    return governance.check_table(_write_agents(tmp, text))


def _write_notes(tmp: Path, text: str) -> Path:
    path = tmp / "openspec" / "changes" / "c" / "notes.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return tmp


def _notes(tmp: Path, text: str) -> list[str]:
    return corrections.collect(_write_notes(tmp, text)).malformed


def _classes(tmp: Path, text: str) -> dict[str, str]:
    path = tmp / "classes.txt"
    path.write_text(text, encoding="utf-8")
    return corrections.load_classes(path)


def _finished_spec(tmp: Path, text: str) -> Path:
    change = tmp / "openspec" / "changes" / "c"
    (change / "specs" / "x").mkdir(parents=True, exist_ok=True)
    (change / "specs" / "x" / "spec.md").write_text(text, encoding="utf-8")
    (change / "tasks.md").write_text("- [x] 1.1 done\n", encoding="utf-8")
    return tmp


BROKEN_TABLE = "## Rule → enforcement\n\n| Rule | Class |\n|---|---|\n| broken row |\n"
REPEATED = "## Corrections\n- [leakage] one → fixed\n- [leakage] two → fixed\n"


def _step(name: str, toml: str) -> Callable[[Path], Any]:
    def run(t: Path) -> Any:
        return getattr(verify, name)(_verify_repo(t, toml))

    return run


def _settings(baselines: dict[str, str]) -> verify.Settings:
    """Settings as load_settings returns them, registering `baselines`."""
    return verify.Settings(
        smoke="s",
        eval="e",
        seeds=[1],
        baselines=baselines,
        launch_timeout=1.0,
        run_timeout=1.0,
        data=[],
        config=None,
        cleanup=[],
        required_packages=[],
        preregistration=[],
    )


def _settings_cases(step: str) -> dict[str, Case]:
    """Steps that start by reading verify.toml."""
    return {
        "empty": raises(verify.VerifyError, "needs 'smoke'", _step(step, "")),
        "unparseable": raises(verify.VerifyError, "not valid TOML", _step(step, BAD_TOML)),
    }


CASES: dict[str, dict[str, Case]] = {
    "assert_no_row_overlap": {
        "empty": raises(
            CheckFailed, "test set is empty", lambda t: assert_no_row_overlap(FRAME, FRAME.iloc[:0])
        ),
        "unparseable": raises(
            CheckFailed,
            "not in both frames",
            lambda t: assert_no_row_overlap(FRAME, FRAME, key=["no_such_column"]),
        ),
    },
    "assert_no_group_overlap": {
        "empty": raises(
            CheckFailed, "test set is empty", lambda t: assert_no_group_overlap([], [])
        ),
        "unparseable": raises(
            TypeError,
            "assert_no_group_overlap: test groups must be a list",
            lambda t: assert_no_group_overlap([1, 2], None),  # type: ignore[arg-type]
        ),
    },
    "assert_temporal_order": {
        "empty": raises(CheckFailed, "test set is empty", lambda t: assert_temporal_order([], [])),
        "unparseable": raises(
            CheckFailed, "can't be compared", lambda t: assert_temporal_order(["a", 1], [2])
        ),
    },
    "fit_guard": {
        "empty": raises(
            CheckFailed, "test set is empty", lambda t: fit_guard(StandardScaler(), test_ids=[])
        ),
        "unparseable": raises(
            ValueError,
            "can't see row ids",
            lambda t: fit_guard(StandardScaler(), test_ids=[1]).fit(np.ones((3, 1))),
        ),
    },
    "assert_fit_excludes": {
        "empty": raises(
            CheckFailed,
            "test set is empty",
            lambda t: assert_fit_excludes(fit_guard(StandardScaler(), [1]), []),
        ),
        "unparseable": raises(
            TypeError,
            "needs the wrapper fit_guard returned",
            lambda t: assert_fit_excludes(StandardScaler(), [1]),
        ),
    },
    "assert_golden_metric": {
        "empty": raises(
            TypeError,
            "assert_golden_metric: metric value must be a number",
            lambda t: assert_golden_metric(None, 0.9, 0.01),  # type: ignore[arg-type]
        ),
        "unparseable": raises(
            TypeError,
            "assert_golden_metric: metric value must be a number",
            lambda t: assert_golden_metric("0.9", 0.9, 0.01),  # type: ignore[arg-type]
        ),
    },
    "assert_deterministic": {
        "empty": raises(
            CheckFailed,
            "nothing to compare",
            lambda t: assert_deterministic(lambda s: None, seed=0),
        ),
        "unparseable": raises(
            TypeError,
            "assert_deterministic: fn must be callable",
            lambda t: assert_deterministic("not callable", seed=0),  # type: ignore[arg-type]
        ),
    },
    "assert_schema": {
        "empty": raises(
            CheckFailed,
            "no rows",
            lambda t: assert_schema(
                pd.DataFrame({"x": pd.Series([], dtype=float)}),
                pa.DataFrameSchema({"x": pa.Column(float)}),
            ),
        ),
        "unparseable": raises(
            TypeError,
            "needs a pandas DataFrame",
            lambda t: assert_schema("x,y\n1,2", pa.DataFrameSchema({})),  # type: ignore[arg-type]
        ),
    },
    "shapecheck": {
        "unparseable": raises(TypeError, "_rows", lambda t: _rows("1,2;3,4")),  # type: ignore[arg-type]
    },
    "load_config": {
        "empty": raises(CheckFailed, "config is empty", lambda t: load_config({}, Cfg)),
        "unparseable": raises(
            CheckFailed, "can't be parsed", lambda t: load_config(_toml(t, "lr = = 1\n"), Cfg)
        ),
    },
    "verify.load_settings": {
        "empty": raises(
            verify.VerifyError, "needs 'smoke'", lambda t: verify.load_settings(_verify_repo(t, ""))
        ),
        "unparseable": raises(
            verify.VerifyError,
            "not valid TOML",
            lambda t: verify.load_settings(_verify_repo(t, BAD_TOML)),
        ),
    },
    "verify.read_baselines": {
        "empty": raises(
            verify.VerifyError,
            "names no baseline",
            lambda t: verify.read_baselines({"baselines": {}}),
        ),
        "unparseable": raises(
            verify.VerifyError,
            "needs command =",
            lambda t: verify.read_baselines({"baselines": {"default": "python b.py {seed}"}}),
        ),
    },
    "verify.choose_baseline": {
        "empty": raises(
            verify.VerifyError,
            "registers baselines []",
            lambda t: verify.choose_baseline(_settings({}), ""),
        ),
        "unparseable": raises(
            verify.VerifyError,
            "pass --baseline NAME",
            lambda t: verify.choose_baseline(_settings({"a": "a {seed}", "b": "b {seed}"}), None),
        ),
    },
    "verify.validate_evidence": {
        "empty": reports(lambda t: verify.validate_evidence({})),
        "unparseable": reports(
            lambda t: verify.validate_evidence("not an object")  # type: ignore[arg-type]
        ),
    },
    "verify.check_evidence": {
        "empty": raises(verify.VerifyError, "not valid JSON", lambda t: _evidence_file(t, "")),
        "unparseable": raises(
            verify.VerifyError, "not valid JSON", lambda t: _evidence_file(t, "{not json")
        ),
    },
    "verify.doctor": {
        "empty": reports(lambda t: verify.doctor(_verify_repo(t, "", commit=True))),
        "unparseable": reports(lambda t: verify.doctor(_verify_repo(t, BAD_TOML, commit=True))),
    },
    **{
        f"verify.{step}": _settings_cases(step)
        for step in ("launch", "drive", "evidence", "cleanup")
    },
    "governance.check_pr_body": {
        "empty": reports(lambda t: governance.check_pr_body("")),
        "unparseable": reports(lambda t: governance.check_pr_body("\x00 | Answer: | ##\n")),
    },
    "governance.check_ready_run": {
        "empty": reports(
            lambda t: governance.check_ready_run({"sha": "", "run": None}, None, {}, {})
        ),
        "unparseable": reports(
            lambda t: governance.check_ready_run(
                {"sha": "c" * 40, "run": 1}, "c" * 40, "\x00 not json", ["x"]
            )
        ),
    },
    "governance.check_proof_sections": {
        "empty": reports(lambda t: governance.check_proof_sections("", None, None)),
        "unparseable": reports(
            lambda t: governance.check_proof_sections("## Proof verdict\n\x00 |", None, None)
        ),
    },
    "governance.vendor_of": {
        "empty": raises(ValueError, "names no vendor", lambda t: governance.vendor_of("")),
        "unparseable": raises(ValueError, "names no vendor", lambda t: governance.vendor_of("—")),
    },
    "governance.collected": {
        "empty": reports(lambda t: _named_test(t, "")),
        "unparseable": reports(lambda t: _named_test(t, "def test_x(:\n")),
    },
    "governance.ci_jobs": {
        "empty": raises(ValueError, "no jobs", lambda t: _ci(t, "")),
        "unparseable": raises(ValueError, "no jobs", lambda t: _ci(t, "jobs: [\x00 not yaml\n")),
    },
    "public_text.check_diff": {
        "empty": reports(lambda t: public_text.check_diff("")),
        "unparseable": reports(lambda t: public_text.check_diff("no header here\n+plain line\n")),
    },
    "governance.cited_commit_problems": {
        # A body that cites nothing is judged against a head too: one that names no commit
        # of the checkout is reported, never read as nothing to check.
        "empty": reports(lambda t: governance.cited_commit_problems("", _REPO, "")),
        "unparseable": reports(
            lambda t: governance.cited_commit_problems("no ids here", _REPO, "not a commit")
        ),
    },
    "governance.check_banned": {
        "empty": reports(lambda t: governance.check_banned(_banned(t, ""))),
        "unparseable": reports(lambda t: governance.check_banned(_banned(t, "[[banned"))),
    },
    "governance.check_table": {
        "empty": reports(lambda t: _agents(t, "")),
        "unparseable": reports(lambda t: _agents(t, BROKEN_TABLE)),
    },
    "governance.parse_table": {
        "empty": raises(
            ValueError, "no rule → enforcement table", lambda t: governance.parse_table("")
        ),
        "unparseable": raises(
            ValueError, "broken row", lambda t: governance.parse_table(BROKEN_TABLE)
        ),
    },
    "governance.parse_table_with_problems": {
        "empty": Case(lambda t: governance.parse_table_with_problems("")[0] is None, True),
        "unparseable": reports(lambda t: governance.parse_table_with_problems(BROKEN_TABLE)[1]),
    },
    "governance.check_repeated": {
        # A broken row can't cover a class: the repeat is still reported.
        "unparseable": reports(
            lambda t: governance.check_repeated(
                _write_notes(
                    _write_agents(t, BROKEN_TABLE.replace("broken row", "x | leakage")), REPEATED
                )
            )
        ),
    },
    "governance.check_scenarios": {
        "unparseable": reports(
            lambda t: governance.check_scenarios(_finished_spec(t, "#### Scenario:\n- nothing\n"))
        ),
    },
    "corrections.collect": {
        "unparseable": reports(lambda t: _notes(t, "## Corrections\n- this line has no class\n")),
    },
    "corrections.check": {
        "unparseable": reports(
            lambda t: corrections.check(_write_notes(t, "## Corrections\n- no class here\n"))
        ),
    },
    "notes_evidence.load_evidence": {
        "empty": Case(lambda t: "not valid" in str(_notes_evidence_file(t, "")), True),
        "unparseable": Case(lambda t: "not valid" in str(_notes_evidence_file(t, "{x")), True),
    },
    "notes_evidence.check_notes": {
        "unparseable": reports(lambda t: notes_evidence.check_notes("## A run\n\x00 |\n", t)[0]),
    },
    "seeds_used.check_record": {
        "empty": reports(lambda t: seeds_used.check_record(*_seed_repo(t, ""))),
        "unparseable": reports(lambda t: seeds_used.check_record(*_seed_repo(t, "{x"))),
    },
    "seeds_used.problems": {
        "empty": reports(lambda t: seeds_used.problems(_seed_repo(t, None)[0])),
        "unparseable": reports(lambda t: seeds_used.problems(_seed_repo(t, "{x")[0])),
    },
    "vendor_graph.record_problems": {
        "empty": reports(lambda t: vendor_graph.record_problems({})),
        "unparseable": reports(lambda t: vendor_graph.record_problems("not a record")),
    },
    "vendor_graph.read_record": {
        "empty": raises(
            vendor_graph.VendorError,
            "is empty",
            lambda t: vendor_graph.read_record(_vendor_record(t, "")),
        ),
        "unparseable": raises(
            vendor_graph.VendorError,
            "not valid JSON",
            lambda t: vendor_graph.read_record(_vendor_record(t, "{")),
        ),
    },
    "vendor_graph.check": {
        "empty": reports(lambda t: vendor_graph.check(_vendor_record(t, ""), t)[0]),
        "unparseable": reports(lambda t: vendor_graph.check(_vendor_record(t, "[1"), t)[0]),
    },
    "vendor_graph.vendor": {
        "empty": raises(
            vendor_graph.VendorError,
            "full 40-character commit",
            lambda t: vendor_graph.vendor(t, t, "", {}, "", ""),
        ),
        "unparseable": raises(
            vendor_graph.VendorError,
            "not valid JSON",
            lambda t: vendor_graph.vendor(_vendor_record(t, "{"), t, "a" * 40, {}, "", ""),
        ),
    },
    "notes_evidence.check_repo": {
        "empty": reports(lambda t: notes_evidence.check_repo(t)[0]),
        "unparseable": reports(lambda t: _repo_notes(t, "## A run\n\x00 |\n")),
    },
    "assert_significant_improvement": {
        "empty": raises(
            CheckFailed,
            "no paired differences",
            lambda t: assert_significant_improvement([], higher_is_better=True, min_improvement=0),
        ),
        "unparseable": raises(
            CheckFailed,
            "not a number",
            lambda t: assert_significant_improvement(
                ["0.1", 0.2],  # type: ignore[list-item]
                higher_is_better=True,
                min_improvement=0,
            ),
        ),
    },
    "verdict": {
        "empty": raises(
            CheckFailed,
            "no paired differences",
            lambda t: verdict([], higher_is_better=True, min_improvement=0),
        ),
        "unparseable": raises(
            CheckFailed,
            "not a number",
            lambda t: verdict([None, 0.2], higher_is_better=True, min_improvement=0),  # type: ignore[list-item]
        ),
    },
    "paired_differences": {
        "empty": raises(
            CheckFailed, "lists no seeds", lambda t: paired_differences({}, "accuracy")
        ),
        "unparseable": raises(
            CheckFailed,
            "not a finite number",
            lambda t: paired_differences(
                {
                    "seeds": [0],
                    "metrics": {"per_seed": {"0": {"accuracy": "high"}}},
                    "baseline": {"per_seed": {"0": {"accuracy": 0.5}}},
                },
                "accuracy",
            ),
        ),
    },
    "paired_permutation_test": {
        "empty": raises(
            CheckFailed, "no paired differences", lambda t: paired_permutation_test([])
        ),
        "unparseable": raises(
            CheckFailed,
            "not a number",
            lambda t: paired_permutation_test(["x", 0.1]),  # type: ignore[list-item]
        ),
    },
    "paired_bootstrap_ci": {
        "empty": raises(CheckFailed, "no paired differences", lambda t: paired_bootstrap_ci([])),
        "unparseable": raises(
            CheckFailed,
            "not a number",
            lambda t: paired_bootstrap_ci([0.1, {}]),  # type: ignore[list-item]
        ),
    },
    "metrics.connect": {
        "empty": raises(
            metrics.MetricsError,
            "no run_records table",
            lambda t: metrics.connect(_file(t, "runs.db", "")),
        ),
        "unparseable": raises(
            metrics.MetricsError,
            "can't be read",
            lambda t: metrics.connect(_file(t, "runs.db", "not a database")),
        ),
    },
    "metrics.summary": {
        "empty": raises(
            metrics.MetricsError,
            "no run_records table",
            lambda t: metrics.summary(_file(t, "runs.db", "")),
        ),
        "unparseable": raises(
            metrics.MetricsError,
            "can't be read",
            lambda t: metrics.summary(_file(t, "runs.db", "not a database")),
        ),
    },
    "ablate.compare": {
        "empty": raises(
            ablate.AblationError,
            "no routing table",
            lambda t: ablate.compare(_file(t, "runs.db", ""), _key(t)),
        ),
        "unparseable": raises(
            ablate.AblationError,
            "can't be read",
            lambda t: ablate.compare(_file(t, "runs.db", "not a database"), _key(t)),
        ),
    },
    "ablate.ablate": {
        "empty": raises(
            ablate.AblationError,
            "no routing table",
            lambda t: ablate.ablate(t, _file(t, "runs.db", ""), _key(t)),
        ),
        "unparseable": raises(
            ablate.AblationError,
            "can't be read",
            lambda t: ablate.ablate(t, _file(t, "runs.db", "not a database"), _key(t)),
        ),
    },
    "registry.read_ledger": {
        "empty": raises(
            registry.LedgerError,
            "has 0 bytes",
            lambda t: registry.read_ledger(t / "runs.db", _file(t, "k.key", "")),
        ),
        "unparseable": raises(
            registry.LedgerError,
            "can't be read",
            lambda t: registry.read_ledger(_file(t, "runs.db", "not a database"), _key(t)),
        ),
    },
    "registry.read_key": {
        "empty": raises(
            registry.LedgerError,
            "has 0 bytes",
            lambda t: registry.read_key(_file(t, "k.key", "")),
        ),
    },
    "registry.checked_findings": {
        "unparseable": raises(
            registry.LedgerError,
            "can't be read",
            lambda t: registry.checked_findings(_file(t, "runs.db", "not a database"), None),
        ),
    },
    "routing.signed_runs": {
        "unparseable": raises(
            routing.RoutingError,
            "can't be read",
            lambda t: routing.signed_runs(_file(t, "runs.db", "not a database"), _key(t)),
        ),
    },
    "routing.propose": {
        "empty": raises(
            routing.RoutingError,
            "is empty",
            lambda t: routing.propose(t, t / "runs.db", _key(t), _file(t, "routing.toml", "")),
        ),
        "unparseable": raises(
            routing.RoutingError,
            "can't be parsed",
            lambda t: routing.propose(
                t, t / "runs.db", _key(t), _file(t, "routing.toml", BAD_TOML)
            ),
        ),
    },
    "routing.load_config": {
        "empty": raises(
            routing.RoutingError,
            "is empty",
            lambda t: routing.load_config(_file(t, "routing.toml", "")),
        ),
        "unparseable": raises(
            routing.RoutingError,
            "can't be parsed",
            lambda t: routing.load_config(_file(t, "routing.toml", BAD_TOML)),
        ),
    },
    "routing.rewards": {
        "unparseable": raises(
            routing.RoutingError,
            "can't be read",
            lambda t: routing.rewards(_file(t, "runs.db", "not a database"), _key(t)),
        ),
    },
    "routing.record": {
        "empty": raises(
            routing.RoutingError,
            "needs the run_id",
            lambda t: routing.record(
                t / "runs.db",
                "",
                routing.Plan({}),
                code_sha="a" * 40,
                mailbox=t / "m.db",
                key_file=t / "key",
            ),
        ),
        "unparseable": raises(
            routing.RoutingError,
            "isn't an orchestrator store",
            lambda t: routing.record(
                t / "runs.db",
                "r1",
                routing.Plan({}, 0, "", "f" * 64),
                code_sha="a" * 40,
                mailbox=_file(t, "mailbox.db", "not a database"),
                key_file=t / "key",
            ),
        ),
    },
    "corrections.load_classes": {
        "empty": raises(ValueError, "lists no correction classes", lambda t: _classes(t, "")),
        "unparseable": raises(
            ValueError, "expected 'class — what", lambda t: _classes(t, "no dash\n")
        ),
    },
}

PARAMS = [(name, kind) for name, kinds in CASES.items() for kind in kinds]


@pytest.mark.scenario("Empty or unparseable input")
@pytest.mark.parametrize(("name", "kind"), PARAMS, ids=[f"{n}:{k}" for n, k in PARAMS])
def test_fails_on_empty_and_unparseable_input(name: str, kind: str, tmp_path: Path) -> None:
    case = CASES[name][kind]
    if isinstance(case.expect, type):
        with pytest.raises(case.expect, match=re.escape(case.match)):
            case.run(tmp_path)
        return
    result = case.run(tmp_path)
    if case.expect is True:
        assert result is True, f"{name} accepted {kind} input"
        return
    assert isinstance(result, list) and result, (
        f"{name} accepted {kind} input and reported nothing: {result!r}"
    )


def _uncovered(subjects: list[str]) -> list[str]:
    return [
        f"{name}:{kind}"
        for name in subjects
        for kind in KINDS
        if kind not in CASES.get(name, {}) and (name, kind) not in NOT_APPLICABLE
    ]


def test_parsers_are_found_by_inspection() -> None:
    found = parsers()
    assert "verify.check_evidence" in found and "corrections.load_classes" in found
    assert not any(n.split(".")[1].startswith("_") for n in found)


def test_meta_reports_a_subject_without_cases() -> None:
    assert _uncovered(["assert_new_thing"]) == [
        "assert_new_thing:empty",
        "assert_new_thing:unparseable",
    ]


def test_every_check_and_parser_has_both_cases() -> None:
    subjects = [n for m in CHECK_MODULES for n in importlib.import_module(m).CHECKS] + parsers()
    missing = _uncovered(subjects)
    assert missing == [], (
        f"no empty/unparseable case for: {missing}. Add one to CASES in "
        "tests/test_empty_and_unparseable.py, or a reason to NOT_APPLICABLE."
    )
