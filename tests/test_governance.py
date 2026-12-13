"""scripts/governance.py: the rule → enforcement table and the twice rule."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

import governance as g
from paths import REPO_ROOT

HEADER = (
    "# AGENTS.md\n\n## Rule → enforcement\n\n"
    "| Rule | Class | Layer | Enforced by | Proven by |\n|---|---|---|---|---|\n"
)


def _repo(tmp_path: Path, rows: str, notes: str = "") -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "AGENTS.md").write_text(HEADER + rows + "\n## Next section\n", encoding="utf-8")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "check.sh").write_text("true\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_x.py").write_text("def test_real() -> None:\n    pass\n")
    if notes:
        path = tmp_path / "openspec" / "changes" / "c" / "notes.md"
        path.parent.mkdir(parents=True)
        path.write_text(notes, encoding="utf-8")
    return tmp_path


GOOD_ROW = "| Rule A | leakage | test | `scripts/check.sh` | `tests/test_x.py::test_real` |\n"


def test_repo_table_is_valid() -> None:
    assert g.check_table(REPO_ROOT) == []


@pytest.mark.scenario("Dangling enforcement reference")
def test_table_paths_exist(tmp_path: Path) -> None:
    assert g.check_table(_repo(tmp_path, GOOD_ROW)) == []
    bad = "| Rule B | — | test | `scripts/gone.sh` | `tests/test_x.py::test_real` |\n"
    problems = g.check_table(_repo(tmp_path / "b", bad))
    assert len(problems) == 1
    assert "Rule B" in problems[0] and "scripts/gone.sh" in problems[0]


@pytest.mark.scenario("Dangling enforcement reference")
def test_table_tests_exist(tmp_path: Path) -> None:
    bad = "| Rule C | — | test | `scripts/check.sh` | `tests/test_x.py::test_missing` |\n"
    problems = g.check_table(_repo(tmp_path, bad))
    assert len(problems) == 1
    assert "Rule C" in problems[0] and "test_missing" in problems[0]


GHOSTS = (
    "import sys\n\n"
    'GHOST = """\ndef test_in_a_string():\n    pass\n"""\n\n\n'
    "def helper() -> None:\n    def test_nested() -> None:\n        pass\n\n\n"
    "class Helpers:\n    def test_in_a_class_pytest_skips(self) -> None:\n        pass\n\n\n"
    "class TestCase:\n    def test_method(self) -> None:\n        pass\n\n\n"
    "def test_real() -> None:\n    pass\n\n\n"
    'if sys.platform != "no-such-system":\n\n'
    "    def test_on_every_system() -> None:\n        pass\n\n\n"
    "if False:\n\n    def test_under_if_false() -> None:\n        pass\n\n\n"
    "def test_deleted_at_import() -> None:\n    pass\n\n\ndel test_deleted_at_import\n"
)


@pytest.mark.parametrize(
    ("test_id", "found"),
    [
        ("tests/test_x.py::test_real", True),
        ("tests/test_x.py::TestCase::test_method", True),
        ("tests/test_x.py::test_on_every_system", True),
        ("tests/test_x.py::test_under_if_false", False),
        ("tests/test_x.py::test_deleted_at_import", False),
        ("tests/test_off.py::test_switched_off", False),
        ("tests/test_x.py::test_in_a_string", False),
        ("tests/test_x.py::test_nested", False),
        ("tests/test_x.py::test_in_a_class_pytest_skips", False),
        ("tests/test_x.py::Helpers::test_in_a_class_pytest_skips", False),
        ("tests/helpers.py::test_in_a_file_pytest_skips", False),
    ],
    ids=["a-test", "a-method", "under-an-if", "under-if-false", "deleted-at-import",
         "dunder-test-false", "in-a-string", "nested", "a-class-method-by-its-name",
         "a-class-pytest-skips", "a-file-pytest-skips"],
)  # fmt: skip
@pytest.mark.scenario("A test named only in a string is no test")
@pytest.mark.scenario("A test pytest never reaches is no test")
def test_a_named_test_counts_only_when_pytest_would_collect_it(
    tmp_path: Path, test_id: str, found: bool
) -> None:
    """Codex, row 7 of the review of bbf9dc2..995264c: an enforcing test was found by a
    text search for `def <name>(`, so a file holding the name only in a string satisfied
    it. A named test must be one pytest collects: a top-level `test*` function, or a
    `test*` method of a `Test*` class, in a `test_*.py` or `*_test.py` file, read from
    the parsed definitions. The AGENTS table and the banned entries share this check.
    Codex, row 1 of the review of 995264c..77fb5b5: a parsed file can't say what pytest
    runs (a test under `if False:`, deleted at import, or in a module whose `__test__` is
    false was counted), so the set of tests is pytest's own collection."""
    root = _repo(tmp_path, GOOD_ROW)
    (root / "tests" / "test_x.py").write_text(GHOSTS, encoding="utf-8")
    (root / "tests" / "test_off.py").write_text(
        "__test__ = False\n\n\ndef test_switched_off() -> None:\n    pass\n", encoding="utf-8"
    )
    (root / "tests" / "helpers.py").write_text(
        "def test_in_a_file_pytest_skips() -> None:\n    pass\n", encoding="utf-8"
    )
    assert (g._missing_test(root, test_id) is None) is found, g._missing_test(root, test_id)


def test_a_test_one_system_never_collects_is_excused_only_there(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A test defined for some systems only (`ONE_SYSTEM` names the system that never
    collects it, as Windows never collects the SIGTERM test) is excused on that system
    alone; everywhere else pytest must collect it, which CI's Linux lint job checks."""
    root = _repo(tmp_path, GOOD_ROW)
    (root / "tests" / "test_x.py").write_text(
        'import sys\n\nif sys.platform == "no-such-system":\n\n'
        "    def test_elsewhere() -> None:\n        pass\n",
        encoding="utf-8",
    )
    test_id = "tests/test_x.py::test_elsewhere"
    assert g._missing_test(root, test_id) is not None
    monkeypatch.setattr(g, "ONE_SYSTEM", {test_id: sys.platform})
    assert g._missing_test(root, test_id) is None
    monkeypatch.setattr(g, "ONE_SYSTEM", {test_id: "no-such-system"})
    assert g._missing_test(root, test_id) is not None


def test_each_test_excused_on_one_system_is_collected_on_this_one() -> None:
    """Every `ONE_SYSTEM` entry names a real test: on a system other than the one that never
    collects it, pytest collects it."""
    assert g.ONE_SYSTEM, "no test is excused on one system: the list is out of date"
    for test_id, system in g.ONE_SYSTEM.items():
        if sys.platform != system:
            assert g._missing_test(REPO_ROOT, test_id) is None, test_id
            assert g.collected(REPO_ROOT).tests[test_id] == (), (
                f"{test_id} marks a scenario, which on {system} would name no test"
            )


def test_a_scenario_marker_in_a_string_names_no_test(tmp_path: Path) -> None:
    """Row 7's sweep: a scenario names its test only by a marker on a test pytest
    collects, never by the marker's text in a string, on a helper, or on a test under
    `if False:` (row 1 of 995264c..77fb5b5)."""
    body = (
        f'TEXT = """\n{MARKED}"""\n\n\n'
        '@pytest.mark.scenario("Evidence at a later commit")\ndef helper() -> None:\n    pass\n\n\n'
        "if False:\n\n"
        '    @pytest.mark.scenario("Evidence at a later commit")\n'
        "    def test_never_collected() -> None:\n        pass\n"
    )
    problems = g.check_scenarios(_spec_repo(tmp_path, body))
    assert len(problems) == 1 and "Evidence at a later commit" in problems[0], problems


def test_table_must_exist(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_text("# AGENTS.md\n", encoding="utf-8")
    assert "no rule → enforcement table" in g.check_table(tmp_path)[0]


@pytest.mark.scenario("First occurrence is allowed")
@pytest.mark.scenario("Second occurrence without a check")
def test_repeated_class_needs_row(tmp_path: Path) -> None:
    twice = "## Corrections\n- [shape] one → fixed\n- [shape] two → fixed\n"
    problems = g.check_repeated(_repo(tmp_path, GOOD_ROW, twice))
    assert len(problems) == 1
    assert "shape" in problems[0] and "add a check" in problems[0]

    once = "## Corrections\n- [shape] one → fixed\n"
    assert g.check_repeated(_repo(tmp_path / "once", GOOD_ROW, once)) == []

    covered = "## Corrections\n- [leakage] one → fixed\n- [leakage] two → fixed\n"
    assert g.check_repeated(_repo(tmp_path / "covered", GOOD_ROW, covered)) == []


def test_repo_has_no_uncovered_repeated_class() -> None:
    assert g.check_repeated(REPO_ROOT) == []


@pytest.mark.scenario("PR template asks for the verdict")
def test_pr_template_has_review_fields() -> None:
    text = (REPO_ROOT / ".github" / "pull_request_template.md").read_text(encoding="utf-8")
    for field in ["Implementing vendor:", "Reviewing vendor:", "Verdict (PASS/FAIL):", "Head SHA:"]:
        assert field in text, f"PR template is missing '{field}'"


# --- every spec scenario names its test ---------------------------------------------

SPEC = (
    "## ADDED Requirements\n\n### Requirement: R\nText SHALL hold.\n\n"
    "#### Scenario: Evidence at a later commit\n- **GIVEN** a\n- **WHEN** b\n- **THEN** c\n"
)


def _spec_repo(tmp_path: Path, test_body: str, tasks: str = "- [x] 1.1 done\n") -> Path:
    change = tmp_path / "openspec" / "changes" / "c"
    (change / "specs" / "cap").mkdir(parents=True)
    (change / "specs" / "cap" / "spec.md").write_text(SPEC, encoding="utf-8")
    (change / "tasks.md").write_text(tasks, encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_y.py").write_text(
        f"import pytest\n\n\n{test_body}", encoding="utf-8"
    )
    return tmp_path


MARKED = '@pytest.mark.scenario("Evidence at a later commit")\ndef test_y() -> None:\n    pass\n'


@pytest.mark.scenario("Scenario with no test")
def test_scenario_without_a_test_is_reported(tmp_path: Path) -> None:
    root = _spec_repo(tmp_path, "def test_y() -> None:\n    pass\n")
    problems = g.check_scenarios(root)
    assert len(problems) == 1
    assert "Evidence at a later commit" in problems[0]
    assert '@pytest.mark.scenario("Evidence at a later commit")' in problems[0]


def test_marked_scenario_passes(tmp_path: Path) -> None:
    assert g.check_scenarios(_spec_repo(tmp_path, MARKED)) == []


@pytest.mark.parametrize(
    "marker",
    [
        '@pytest.mark.scenario("Evidence at a later commit\'s end")',
        "@pytest.mark.scenario('Evidence at a later \"commit\" end')",
    ],
    ids=["apostrophe", "double-quote"],
)
def test_a_scenario_name_may_hold_the_other_quote(tmp_path: Path, marker: str) -> None:
    """A scenario name with an apostrophe was read as no marker at all, three times in
    this change: the marker's pattern stopped at either quote. Each name now ends only
    at the quote that opened it."""
    name = marker.split("(", 1)[1][1:-2]
    spec = SPEC.replace("Evidence at a later commit", name)
    root = _spec_repo(tmp_path, f"{marker}\ndef test_y() -> None:\n    pass\n")
    (root / "openspec/changes/c/specs/cap/spec.md").write_text(spec, encoding="utf-8")
    assert g.check_scenarios(root) == []


def test_marker_for_a_scenario_that_no_longer_exists(tmp_path: Path) -> None:
    root = _spec_repo(tmp_path, MARKED.replace("later commit", "renamed thing"))
    problems = g.check_scenarios(root)
    assert any("renamed thing" in p and "no scenario" in p for p in problems)


def test_unfinished_change_is_not_checked_yet(tmp_path: Path) -> None:
    root = _spec_repo(tmp_path, "def test_y() -> None:\n    pass\n", tasks="- [ ] 1.1 todo\n")
    assert g.check_scenarios(root) == []
    assert len(g.check_scenarios(root, include_unfinished=True)) == 1


def test_ci_workflow_comment_counts(tmp_path: Path) -> None:
    root = _spec_repo(tmp_path, "def test_y() -> None:\n    pass\n")
    (root / ".github" / "workflows").mkdir(parents=True)
    (root / ".github" / "workflows" / "ci.yml").write_text(
        "jobs: {}  # scenario: Evidence at a later commit\n", encoding="utf-8"
    )
    assert g.check_scenarios(root) == []


def test_repo_scenarios_all_name_a_test() -> None:
    assert g.check_scenarios(REPO_ROOT) == []


# --- steering code review at 3f759b1 (defect 6) -------------------------------------


def test_indented_row_is_an_error_not_the_end_of_the_table(tmp_path: Path) -> None:
    rows = GOOD_ROW + "  | Rule B | — | test | `scripts/gone.sh` | `tests/test_x.py::test_real` |\n"
    problems = g.check_table(_repo(tmp_path, rows))
    assert any("Rule B" in p for p in problems), problems


def test_row_with_wrong_cell_count_is_an_error(tmp_path: Path) -> None:
    rows = GOOD_ROW + "| Rule C | — | test | `scripts/gone.sh` |\n"
    problems = g.check_table(_repo(tmp_path, rows))
    assert any("Rule C" in p and "5 cells" in p for p in problems), problems


def test_text_between_rows_does_not_hide_later_rows(tmp_path: Path) -> None:
    rows = (
        GOOD_ROW
        + "\nsome note\n\n"
        + "| Rule D | — | test | `scripts/gone.sh` | `tests/test_x.py::test_real` |\n"
    )
    problems = g.check_table(_repo(tmp_path, rows))
    assert any("Rule D" in p for p in problems), problems


# --- steering batch-2 review (governance.py:54, :58) ---------------------------------


def test_row_without_leading_pipe_is_an_error(tmp_path: Path) -> None:
    rows = GOOD_ROW + "Rule F | — | test | `scripts/gone.sh` | `tests/test_x.py::test_real` |\n"
    problems = g.check_table(_repo(tmp_path, rows))
    assert any("Rule F" in p and "|" in p for p in problems), problems


def test_row_of_empty_cells_is_an_error_not_a_separator(tmp_path: Path) -> None:
    rows = GOOD_ROW + "|  |  |  |  |  |\n"
    problems = g.check_table(_repo(tmp_path, rows))
    assert any("empty" in p for p in problems), problems


def test_proven_by_must_name_a_test(tmp_path: Path) -> None:
    rows = "| Rule E | — | test | `scripts/check.sh` | `tests/test_x.py` |\n"
    problems = g.check_table(_repo(tmp_path, rows))
    assert any("Rule E" in p and "::" in p for p in problems), problems


def test_scenarios_at_any_heading_level_count(tmp_path: Path) -> None:
    root = _spec_repo(tmp_path, "def test_y() -> None:\n    pass\n")
    spec = root / "openspec" / "changes" / "c" / "specs" / "cap" / "spec.md"
    spec.write_text(spec.read_text().replace("#### Scenario:", "### Scenario:"))
    assert len(g.check_scenarios(root)) == 1


# --- the PR body answers the checklist, and has a retro and per-phase metrics -------


def _answered(answer: str = "pass", evidence: str = "tests/test_x.py::test_y") -> str:
    items = "".join(
        f"- {item} | Answer: {answer} | Evidence: {evidence}\n" for item in g.PR_CHECKLIST
    )
    metrics = "".join(f"- {m}: 0\n" for m in g.PR_METRICS)
    return (
        f"## Summary\n\nx\n\n{NOT_READY}\n\n{REVIEW}\n## Retro\n\nWhat went well, what"
        f" didn't.\n\n## Per-phase metrics\n\n{metrics}\n## Checklist\n\n{items}"
    )


NOT_READY = "**Ready to merge: no (test gate not isolated)**"
REVIEW = (
    "## Review\n\n- Implementing vendor: Anthropic (Claude Code)\n"
    "- Reviewing vendor: OpenAI (codex)\n- Verdict (PASS/FAIL): FAIL\n"
    "- Head SHA: `" + "c" * 40 + "`\n"
)


def test_a_fully_answered_pr_body_passes() -> None:
    assert g.check_pr_body(_answered()) == []
    assert g.check_pr_body(_answered("n/a", "no GPU backend in this change")) == []


ITEM_16 = (
    "Every check fails on empty input and on input it can't parse. A meta-test covers every"
    " public check and parser, and its list is derived from the code, not written by hand."
    " A prevention test has a control that fails when the test observed nothing."
)
ITEM_19 = (
    "Pre-registration is committed strictly before the runs it governs, the check compares the"
    " committed files (and fails if it compared none), and the threshold states the metric's"
    " direction. The seed list is part of the pre-registration. A seed added after a result on"
    " any listed seed has been seen is not pre-registered, and a result that uses it is reported"
    " as exploratory, not as meeting the threshold."
)
ITEMS_31_TO_34 = (
    "A check counts as green only when its job ran every required step at the head SHA and"
    " ended in success. A skipped, cancelled, timed-out or superseded job is 'not run'. A later"
    " run never replaces a failed check of the same name unless it ran the same jobs.",
    "Any rule that decides which jobs to skip compares the head with the PR's base, never with"
    " the previous push; when the comparison cannot be made, every job runs.",
    "Every prevention test states, in the test and in the PR, what it cannot observe (for"
    " example other processes, another operating system, code outside the tests).",
    "A test gate gives pass or fail only when it is isolated (it cannot write the trusted tree,"
    " registry, evidence or scoring code; no user credentials in its environment or home; no"
    " network), and a probe with canaries proves it. Otherwise it reports 'inconclusive (gate"
    " not isolated)' and the human gate decides. In agentgraph's own dogfood in the cloud"
    " container behind `--allow-full`, a test gate that is not isolated is accepted for dogfood"
    " only and reports 'inconclusive (gate not isolated), accepted for dogfood', never 'pass'.",
)
ITEM_35 = (
    "A mutant counts as caught only when the unchanged target test passes in the same copy of"
    " the repository and the mutant makes that test fail by an assertion (or"
    " `pytest.raises`/`pytest.fail`, or an exception the mutant names as expected), never by a"
    " name, import or syntax error, a set-up error or a wait that runs out; the harness that"
    " decides this is itself under test."
)


def test_the_checklist_has_the_35_items_word_for_word() -> None:
    """The owner's list as approved on 2026-12-10 (items 31 to 34 and the sentences added to
    items 16 and 19), item 30 as decided on 2026-12-11, and item 35 and item 34's last
    sentence as decided on 2026-12-12; both repos pin this text."""
    assert len(g.PR_CHECKLIST) == 35
    assert len(set(g.PR_CHECKLIST)) == 35
    assert g.PR_CHECKLIST[0] == "Each test is shown failing on a broken variant."
    assert g.PR_CHECKLIST[15] == ITEM_16
    assert g.PR_CHECKLIST[18] == ITEM_19
    assert g.PR_CHECKLIST[26] == (
        "Results state where they were verified (CI run, local, which OS). A red check with"
        ' zero steps is "not run", not a failure.'
    )
    assert g.PR_CHECKLIST[29] == (  # item 30 as the owner decided it on 2026-12-11
        "A PR is called ready only when a full CI run, Windows job included, is green on"
        " attempt 1 at its head SHA and is linked in the PR body; a green that needed a re-run"
        " never counts: a red that turned green on a re-run is a flake, recorded under the"
        " failure protocol with its fix pushed, and the new head must be green on attempt 1."
    )
    assert g.PR_CHECKLIST[30:34] == ITEMS_31_TO_34
    assert g.PR_CHECKLIST[34] == ITEM_35


def test_the_template_as_written_fails() -> None:
    """The template itself, not filled in, must fail: every item is unanswered."""
    text = (REPO_ROOT / ".github" / "pull_request_template.md").read_text(encoding="utf-8")
    problems = g.check_pr_body(text)
    assert sum("not answered" in p for p in problems) == 35, problems
    assert any("Retro" in p for p in problems)
    assert sum(p.startswith("per-phase metric") for p in problems) == len(g.PR_METRICS)


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (_answered().replace("| Answer: pass", "| Answer: maybe", 1), "not answered"),
        (_answered().replace("| Evidence: tests/test_x.py::test_y", "| Evidence:", 1),
         "no evidence"),
        (_answered().replace(f"- {g.PR_CHECKLIST[3]}", "- something else", 1), "missing"),
        (_answered().replace("What went well, what didn't.", "<!-- write it -->"), "Retro"),
        (_answered().replace("## Retro", "## Notes"), "Retro"),
        (_answered().replace(f"- {g.PR_METRICS[1]}: 0", f"- {g.PR_METRICS[1]}:"), "metric"),
        ("", "missing"),
    ],
)  # fmt: skip
def test_each_gap_in_the_pr_body_is_reported(body: str, expected: str) -> None:
    assert any(expected in p for p in g.check_pr_body(body)), g.check_pr_body(body)


HEAD = "c" * 40
RUN_URL = "https://github.com/o/r/actions/runs/123"


def _ready(line: str, review: str = REVIEW) -> str:
    return _answered().replace(NOT_READY, line).replace(REVIEW, review)


PASSED = REVIEW.replace(": FAIL", ": PASS")


def _all_jobs(**conclusions: str) -> dict[str, object]:
    return _jobs(**{**{name: "success" for name in g.ci_jobs(REPO_ROOT)}, **conclusions})


def _run_json(**over: object) -> dict[str, object]:
    run = {"id": 123, "path": ".github/workflows/ci.yml", "head_sha": HEAD,
           "status": "completed", "conclusion": "success", "run_attempt": 1}  # fmt: skip
    return {**run, **over}


def _jobs(**conclusions: str) -> dict[str, object]:
    names = {"changes": "success", "test (ubuntu-latest)": "success",
             "test (windows-latest)": "success", **conclusions}  # fmt: skip
    return {"jobs": [{"name": n, "status": "completed", "conclusion": c, "steps": _steps(c)}
                     for n, c in names.items()]}  # fmt: skip


def _steps(conclusion: str, **over: str) -> list[dict[str, object]]:
    """A job's steps as the jobs API lists them, each ending as the job did."""
    names = ["Set up job", "Run tests", "Complete job"]
    return [{"name": n, "status": "completed", "conclusion": over.get(n, conclusion)}
            for n in names]  # fmt: skip


@pytest.mark.scenario("A job is green only when every step ran green")
@pytest.mark.parametrize(
    "steps, expected",
    [
        (_steps("success", **{"Run tests": "skipped"}), "step Run tests was skipped: not run"),
        ([], "lists no steps"),
    ],
    ids=["skipped-step", "no-steps"],
)
def test_a_job_is_green_only_when_every_step_ran_green(steps: object, expected: str) -> None:
    """Codex round 3, row 5 on PR 1: a job's success stood in for its steps, so a job
    whose pytest step was skipped counted as run."""
    jobs = _all_jobs()
    listed = jobs["jobs"]
    assert isinstance(listed, list)
    listed[0] = {**listed[0], "steps": steps}
    body = _ready(f"Ready to merge: yes, at {HEAD}, {RUN_URL}", PASSED)
    problems = g.check_pr_body(body, HEAD, _run_json(), jobs, isolated=True)
    assert any(expected in p for p in problems), problems


def test_ready_to_merge_no_needs_no_run() -> None:
    assert g.check_pr_body(_ready("Ready to merge: no (test gate not isolated)")) == []
    assert g.ready_claim(_ready("Ready to merge: no")) is None


@pytest.mark.scenario("Ready to merge while the test gate is not isolated")
@pytest.mark.parametrize(
    ("line", "expected"),
    [
        (f"Ready to merge: yes, at {HEAD}, {RUN_URL}", "the test gate is not isolated"),
        ("Ready to merge: no, codex round 2 failed", "Ready to merge: no (test gate not isolated)"),
        ("", "Ready to merge: no (test gate not isolated)"),
    ],
    ids=["yes", "no-without-the-reason", "no-status-line"],
)
def test_only_not_ready_is_allowed_while_the_test_gate_is_not_isolated(
    line: str, expected: str
) -> None:
    """Owner's decision of 10 Dec: until gate isolation lands, every PR ends "Ready to
    merge: no (test gate not isolated)"; a green run doesn't change that."""
    body = _ready(line, PASSED)
    problems = g.check_pr_body(body, head=HEAD, run=_run_json(), jobs=_all_jobs())
    assert any(expected in p for p in problems), problems
    assert not g.TEST_GATE_ISOLATED


@pytest.mark.scenario("A PR body without a review record")
@pytest.mark.parametrize(
    ("review", "expected"),
    [
        ("", "## Review"),
        (REVIEW.replace("OpenAI (codex)", ""), "Reviewing vendor"),
        (REVIEW.replace("Anthropic (Claude Code)", ""), "Implementing vendor"),
        (REVIEW.replace(": FAIL", ":"), "Verdict"),
        (REVIEW.replace("`" + "c" * 40 + "`", ""), "Head SHA"),
    ],
    ids=["no-section", "no-vendor", "no-implementer", "no-verdict", "no-sha"],
)
def test_the_review_section_names_vendor_verdict_and_head(review: str, expected: str) -> None:
    """Codex round 3, row 7 on PR 1: the body check never read the Review section."""
    problems = g.check_pr_body(_ready(NOT_READY, review))
    assert any(expected in p for p in problems), problems


@pytest.mark.parametrize(
    ("review", "expected"),
    [
        (REVIEW, "verdict is not PASS"),
        (PASSED.replace("OpenAI (codex)", "same vendor (override), cross-vendor review pending"),
         "different vendor"),
        (PASSED.replace("c" * 40, "d" * 40), "reviewed head is not the head"),
    ],
    ids=["fail-verdict", "same-vendor", "stale-review"],
)  # fmt: skip
def test_ready_to_merge_yes_needs_a_different_vendor_pass_at_the_head(
    review: str, expected: str
) -> None:
    body = _ready(f"Ready to merge: yes, at {HEAD}, {RUN_URL}", review)
    assert g.check_pr_body(body, HEAD, _run_json(), _all_jobs(), isolated=True) != []
    problems = g.check_pr_body(body, HEAD, _run_json(), _all_jobs(), isolated=True)
    assert any(expected in p for p in problems), problems
    good = _ready(f"Ready to merge: yes, at {HEAD}, {RUN_URL}", PASSED)
    assert g.check_pr_body(good, HEAD, _run_json(), _all_jobs(), isolated=True) == []


@pytest.mark.scenario("A skipped or missing CI job is not run")
@pytest.mark.parametrize(
    ("jobs", "expected"),
    [
        (_jobs(lint="skipped"), "job lint was skipped: not run"),
        ("drop-openspec", "job openspec did not run"),
    ],
    ids=["skipped-lint", "missing-openspec"],
)
def test_a_skipped_or_missing_job_is_not_run(jobs: object, expected: str) -> None:
    """Checklist item 31 and codex round 3, row 6 on PR 1: a skipped job counted as green,
    and only the two test jobs were required."""
    if jobs == "drop-openspec":
        listed = _all_jobs()["jobs"]
        assert isinstance(listed, list)
        jobs = {"jobs": [j for j in listed if j["name"] != "openspec"]}
    else:
        jobs = _all_jobs(**{"lint": "skipped"})
    body = _ready(f"Ready to merge: yes, at {HEAD}, {RUN_URL}", PASSED)
    problems = g.check_pr_body(body, HEAD, _run_json(), jobs, isolated=True)
    assert any(expected in p for p in problems), problems


def test_the_required_jobs_are_the_ci_workflow_s_jobs() -> None:
    import yaml

    flow = yaml.safe_load((REPO_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    import itertools

    expected = set()
    for key, job in flow["jobs"].items():
        matrix = job.get("strategy", {}).get("matrix", {})
        # GitHub names a matrix job by its values, in the order the matrix lists its keys
        combos = itertools.product(*matrix.values()) if matrix else [()]
        expected |= {f"{key} ({', '.join(c)})" if c else key for c in combos}
    assert set(g.ci_jobs(REPO_ROOT)) == expected
    assert "test (windows-latest, mutants-4)" in expected  # the shards, on both systems


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("Ready to merge: yes", "names no full head SHA"),
        (f"**Ready to merge: yes** at {HEAD}", "links no CI run"),
        (f"Ready to merge: yes, at {'d' * 40}, {RUN_URL}", f"but the head is {HEAD}"),
    ],
    ids=["bare-yes", "no-run", "stale-sha"],
)
def test_ready_to_merge_yes_names_the_head_and_a_run(line: str, expected: str) -> None:
    """Codex round 2: "Ready to merge" beside an old or cancelled run passed, since the
    check never saw CI state. Checklist item 30 is now enforced by the PR-body workflow."""
    problems = g.check_pr_body(
        _ready(line, PASSED), head=HEAD, run=_run_json(), jobs=_all_jobs(), isolated=True
    )
    assert any(expected in p for p in problems), problems


@pytest.mark.parametrize(
    ("run", "jobs", "expected"),
    [
        (_run_json(head_sha="d" * 40), _jobs(), "ran at dddddddddddd"),
        (_run_json(conclusion="cancelled"), _jobs(), "not a completed success"),
        (_run_json(status="in_progress", conclusion=None), _jobs(), "not a completed success"),
        (_run_json(path=".github/workflows/pr-body.yml"), _jobs(), "is not the CI workflow"),
        (_run_json(), _jobs(**{"test (windows-latest)": "skipped"}),
         "no green test job on windows-latest"),
        (_run_json(), {"jobs": []}, "no green test job on ubuntu-latest"),
        (_run_json(), _jobs(lint="failure"), "job lint ended failure"),
        (None, None, "can't check the run"),
    ],
    ids=["other-sha", "cancelled", "running", "other-workflow", "windows-skipped", "no-jobs",
         "a-job-failed", "run-not-fetched"],
)  # fmt: skip
def test_ready_to_merge_yes_needs_a_green_run_on_both_oses_at_the_head(
    run: dict[str, object] | None, jobs: dict[str, object] | None, expected: str
) -> None:
    body = _ready(f"Ready to merge: yes, at {HEAD}, {RUN_URL}", PASSED)
    assert g.check_pr_body(body, HEAD, _run_json(), _all_jobs(), isolated=True) == []
    problems = g.check_pr_body(body, head=HEAD, run=run, jobs=jobs, isolated=True)
    assert any(expected in p for p in problems), problems


@pytest.mark.scenario("A green that needed a re-run never supports Ready to merge")
@pytest.mark.parametrize(
    ("run", "expected"),
    [
        (_run_json(run_attempt=2), "attempt 2, not attempt 1"),
        ({k: v for k, v in _run_json().items() if k != "run_attempt"},
         "attempt None, not attempt 1"),
        (_run_json(run_attempt=True), "attempt True, not attempt 1"),
    ],
    ids=["green-on-a-re-run", "attempt-unknown", "attempt-not-a-number"],
)  # fmt: skip
def test_a_green_that_needed_a_re_run_never_counts(run: dict[str, object], expected: str) -> None:
    """Item 30 as decided on 2026-12-11: a red that turned green on a re-run is a flake.
    The run cited for "yes" must be green on attempt 1 at the head."""
    body = _ready(f"Ready to merge: yes, at {HEAD}, {RUN_URL}", PASSED)
    assert g.check_pr_body(body, HEAD, _run_json(), _all_jobs(), isolated=True) == []
    problems = g.check_pr_body(body, head=HEAD, run=run, jobs=_all_jobs(), isolated=True)
    assert any(expected in p and "flake" in p for p in problems), problems


def test_the_pr_body_workflow_fetches_the_linked_run() -> None:
    """Without the run and its jobs the claim can't be checked, so the workflow fetches
    them with the read-only token and passes them, with the head SHA, to the check."""
    import yaml

    flow = yaml.safe_load(
        (REPO_ROOT / ".github" / "workflows" / "pr-body.yml").read_text(encoding="utf-8")
    )
    assert flow["permissions"] == {"contents": "read", "actions": "read"}
    steps = [s for job in flow["jobs"].values() for s in job["steps"]]
    run = next(s for s in steps if "--pr-body" in str(s.get("run", "")))
    assert run["env"]["HEAD"] == "${{ github.event.pull_request.head.sha }}"
    for part in ("--ready-run-id", "actions/runs/$run\"", "/jobs", "--head \"$HEAD\"",
                 "--run ", "--jobs "):  # fmt: skip
        assert part in run["run"], part


def test_the_cli_checks_a_pr_body_file(tmp_path: Path) -> None:
    body = tmp_path / "body.md"
    body.write_text(_answered(), encoding="utf-8")
    assert g.main(["governance.py", "--pr-body", str(body)]) == 0
    body.write_text("", encoding="utf-8")
    assert g.main(["governance.py", "--pr-body", str(body)]) == 1


def test_ci_checks_the_pr_body_on_every_edit() -> None:
    """The check runs in a workflow of its own, on edits too, and fails the PR."""
    import yaml

    flow = yaml.safe_load(
        (REPO_ROOT / ".github" / "workflows" / "pr-body.yml").read_text(encoding="utf-8")
    )
    on = flow.get("on", flow.get(True))  # YAML 1.1 reads a bare `on` key as true
    assert {"opened", "edited", "synchronize"} <= set(on["pull_request"]["types"])
    steps = [s for job in flow["jobs"].values() for s in job["steps"]]
    run = next(s for s in steps if "--pr-body" in str(s.get("run", "")))
    assert run["env"]["BODY"] == "${{ github.event.pull_request.body }}"  # never inlined
    assert "${{" not in run["run"], "the body reaches the shell only through the env"


@pytest.mark.scenario("A review by the implementer's own vendor is not cross-vendor")
@pytest.mark.parametrize(
    "reviewer", ["Anthropic", "anthropic (another session)", "Claude", "—", "?"]
)
def test_a_yes_needs_a_reviewer_from_another_vendor(reviewer: str) -> None:
    """Codex round 3, row 6 on PR 1: no implementing vendor was compared, so a reviewer of
    the same vendor passed unless its line said "same vendor". A line that names no vendor
    at all ("—") is no reviewer from another vendor either: it read as a vendor of its own,
    the empty one, unequal to the implementer's."""
    review = PASSED.replace("OpenAI (codex)", reviewer)
    body = _ready(f"Ready to merge: yes, at {HEAD}, {RUN_URL}", review)
    problems = g.check_pr_body(body, HEAD, _run_json(), _all_jobs(), isolated=True)
    assert any("different vendor" in p or "names no vendor" in p for p in problems), problems
    assert not [
        p
        for p in g.check_pr_body(
            _ready(f"Ready to merge: yes, at {HEAD}, {RUN_URL}", PASSED),
            HEAD, _run_json(), _all_jobs(), isolated=True,
        )
        if "vendor" in p
    ]  # fmt: skip


@pytest.mark.scenario("A verdict, vendor, head or status counts only when exact")
@pytest.mark.parametrize(
    ("review", "status", "expected"),
    [
        (PASSED.replace(": PASS", ": PASSING REVIEW, NOT APPROVED"), "yes", "verdict must be"),
        (PASSED.replace(": PASS", ": pass?"), "yes", "verdict must be"),
        (REVIEW.replace(": FAIL", ": PASSING REVIEW, NOT APPROVED"), "no", "verdict must be"),
        (PASSED.replace("OpenAI (codex)", "Pending"), "yes", "names no known vendor"),
        (PASSED.replace("OpenAI (codex)", "OpenAI (codex), reviewing Claude's work"), "yes",
         "names more than one vendor"),
        (PASSED.replace("`" + "c" * 40 + "`", "not `" + "c" * 40 + "`"), "yes",
         "reviewed head is not the head"),
        (REVIEW, "Ready to merge: no (test gate not isolated), but ready in spirit",
         "needs the status line"),
    ],
    ids=["passing-review", "pass-question", "passing-not-ready", "unknown-vendor",
         "two-vendors", "head-in-a-sentence", "status-with-more"],
)  # fmt: skip
def test_a_verdict_vendor_head_or_status_counts_only_when_exact(
    review: str, status: str, expected: str
) -> None:
    """Codex's second round on PR 5, row 5: the verdict was read by its first letters, so
    "PASSING REVIEW, NOT APPROVED" was a pass. A verdict is one of PASS, FAIL or none,
    compared whole after trimming; a vendor line names exactly one known vendor; the head
    is the head's full SHA alone; the status line is the not-isolated one, whole."""
    if status == "yes":
        body = _ready(f"Ready to merge: yes, at {HEAD}, {RUN_URL}", review)
        problems = g.check_pr_body(body, HEAD, _run_json(), _all_jobs(), isolated=True)
    else:
        line = NOT_READY if status == "no" else status
        problems = g.check_pr_body(_ready(line, review))
    assert any(expected in p for p in problems), problems
    good = _ready(f"Ready to merge: yes, at {HEAD}, {RUN_URL}", PASSED)
    assert g.check_pr_body(good, HEAD, _run_json(), _all_jobs(), isolated=True) == []


def test_a_run_and_its_test_jobs_count_only_by_their_exact_names() -> None:
    """The same sweep: a run counts as CI's only at the workflow's own path, and a test
    job only by its whole name, `test (<system>)` or `test (<system>, <shard>)`."""
    claim = {"sha": HEAD, "run": 123}
    path = g.check_ready_run(claim, HEAD, _run_json(path="x/.github/workflows/ci.yml"),
                             _jobs(), required=[])  # fmt: skip
    assert any("is not the CI workflow" in p for p in path), path
    listed: list[dict[str, object]] = _jobs()["jobs"]  # type: ignore[assignment]
    renamed = {"jobs": [{**j, "name": "a" + str(j["name"])} for j in listed]}
    jobs = g.check_ready_run(claim, HEAD, _run_json(), renamed, required=[])
    assert any("no green test job on windows-latest" in p for p in jobs), jobs
    assert g.check_ready_run(claim, HEAD, _run_json(), _jobs(), required=[]) == []


JUDGES = "## Changes to what judges this PR"


@pytest.mark.scenario("A change to what judges the PR is named in its body")
@pytest.mark.parametrize(
    "path",
    [
        "scripts/governance.py",
        "scripts/public_text.py",
        ".github/workflows/pr-body.yml",
        ".github/workflows/ci.yml",
        "tests/fail_on_skip.py",
    ],
)
def test_a_change_to_what_judges_the_pr_must_be_named(path: str) -> None:
    """F53: the PR-body workflow runs the PR's own copy of the scripts that judge it, so a
    PR can change its judge. Until the base's copy judges it, the body must name each such
    change under a fixed heading, so a reviewer sees it."""
    body = _answered()
    problems = g.check_pr_body(body, changed=[path, "README.md"])
    assert [p for p in problems if path in p and JUDGES in p], problems
    named = body + f"\n{JUDGES}\n\n- `{path}`: what changed and why.\n"
    assert g.check_pr_body(named, changed=[path, "README.md"]) == []
    assert g.check_pr_body(body, changed=["README.md", "scripts/check.sh"]) == []
    elsewhere = body.replace("## Retro", f"## Retro\n\nWe touched `{path}`.", 1)
    assert [p for p in g.check_pr_body(elsewhere, changed=[path]) if path in p], (
        "a mention outside the heading doesn't count"
    )
    longer = body + f"\n{JUDGES}\n\n- `{path}.old`: a file whose name starts with it.\n"
    assert [p for p in g.check_pr_body(longer, changed=[path]) if path in p], (
        "a longer name that contains it doesn't count: the path is named whole, in backticks"
    )


@pytest.mark.scenario("A change to what judges the PR is named in its body")
def test_ci_passes_the_prs_changed_files_to_the_body_check() -> None:
    import yaml

    flow = yaml.safe_load(
        (REPO_ROOT / ".github" / "workflows" / "pr-body.yml").read_text(encoding="utf-8")
    )
    steps = [s for job in flow["jobs"].values() for s in job["steps"]]
    run = next(s for s in steps if "--pr-body" in str(s.get("run", "")))
    assert 'git diff --name-only "$BASE...$HEAD"' in run["run"], run["run"]
    assert "--changed" in run["run"]
    assert run["env"]["BASE"] == "${{ github.event.pull_request.base.sha }}"
    assert JUDGES in (REPO_ROOT / ".github" / "pull_request_template.md").read_text(
        encoding="utf-8"
    )


def _banned_repo(tmp_path: Path, banned: str) -> Path:
    (tmp_path / "experiments").mkdir()
    (tmp_path / "experiments" / "banned.toml").write_text(banned, encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_x.py").write_text("def test_real():\n    assert 1\n")
    (tmp_path / "experiment_graph").mkdir()
    (tmp_path / "experiment_graph" / "gates.py").write_text(
        "class ProposerGate:\n    pass\n\n\ndef judge():\n    pass\n"
    )
    return tmp_path


def _entry(**over: str) -> str:
    fields = {
        "id": "no-hypothesis",
        "pattern": "a pre-registration with no hypothesis line",
        "enforced_by": "tests/test_x.py::test_real",
        "first_seen": "run1",
    } | over
    return "[[banned]]\n" + "".join(f'{k} = "{v}"\n' for k, v in fields.items() if v != "-")


def test_a_banned_entry_that_names_what_enforces_it_passes(tmp_path: Path) -> None:
    root = _banned_repo(tmp_path, _entry() + _entry(id="b", enforced_by="gate:ProposerGate"))
    assert g.check_banned(root) == []
    assert g.check_banned(tmp_path / "nowhere") == []  # no file: nothing banned yet


@pytest.mark.scenario("The template's banned-pattern log names only tests that exist")
def test_the_templates_banned_pattern_log_names_only_tests_that_exist(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An audit of the template, item 6: the template keeps a log of the code patterns it bans,
    each naming the test that bans it; governance checks the file when present (a project
    adopted from the template has none) and the template must have it."""
    root = _banned_repo(tmp_path, _entry())
    (root / g.BANNED_PATTERNS).write_text(_entry(enforced_by="tests/test_x.py::test_gone"))
    problems = g.check_banned(root, g.BANNED_PATTERNS)
    assert any(g.BANNED_PATTERNS in p and "test_gone" in p for p in problems), problems
    assert g.main(["governance", str(root)]) == 1
    assert "test_gone" in capsys.readouterr().err
    (root / g.BANNED_PATTERNS).write_text("# nothing yet\n")
    assert any("no [[banned]] entries" in p for p in g.check_banned(root, g.BANNED_PATTERNS))
    assert (REPO_ROOT / g.BANNED_PATTERNS).is_file(), "the template keeps its banned-pattern log"
    assert g.check_banned(REPO_ROOT, g.BANNED_PATTERNS) == []


@pytest.mark.scenario("A banned entry naming a test that doesn't exist fails the lint")
def test_a_banned_entry_naming_a_test_that_doesnt_exist_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _banned_repo(tmp_path, _entry(enforced_by="tests/test_x.py::test_gone"))
    problems = g.check_banned(root)
    assert any("no-hypothesis" in p and "test_gone" in p for p in problems), problems
    assert g.main(["governance", str(root)]) == 1
    said = capsys.readouterr().err  # governance's run names the entry, not only some failure
    assert "experiments/banned.toml no-hypothesis" in said and "test_gone" in said, said


@pytest.mark.parametrize(
    ("entry", "named"),
    [
        (_entry(enforced_by="gate:NoSuchGate"), "NoSuchGate"),
        (_entry(enforced_by="tests/test_gone.py::test_real"), "test_gone.py"),
        (_entry(enforced_by="a promise"), "a promise"),
        (_entry(pattern="-"), "pattern"),
        (_entry(first_seen="-"), "first_seen"),
        (_entry(id="-"), "id"),
        (_entry(pattern="two\\nlines"), "one line"),
        (_entry() + _entry(), "twice"),
        (_entry() + 'colour = "red"\n', "colour"),
        ("[[banned]]\nid = 1\n", "id"),
        ("[[banned", "can't parse"),
        ("", "no [[banned]] entries"),
        ('banned = "x"\n', "no [[banned]] entries"),
    ],
)
def test_each_gap_in_a_banned_entry_is_reported(tmp_path: Path, entry: str, named: str) -> None:
    problems = g.check_banned(_banned_repo(tmp_path, entry))
    assert any(named in p for p in problems), problems
