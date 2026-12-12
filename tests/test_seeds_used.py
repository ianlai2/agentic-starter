"""scripts/seeds_used.py: a commit that adds a run's evidence folder (its `seeds-used.json`)
must name that run's seeds in `used_seeds` of the settings file it names, at that commit.

Can't observe: a run whose evidence folder is never committed, or a run not started by the
driver (it writes no `seeds-used.json`); the seeds then count as used in its registry only.
"""

from __future__ import annotations

import json
import subprocess
import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest
import seeds_used as su

SETTINGS = "examples/toy-experiment/experiments/verify.toml"
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid"]


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        [*GIT, "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def _commit(repo: Path, files: dict[str, str], message: str) -> str:
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _settings(used: list[int] | None) -> str:
    line = "" if used is None else f"used_seeds = {used}\n"
    return f"[verify]\nseeds = [8, 9]\n{line}"


def _record(seeds: list[int], settings: str = SETTINGS) -> str:
    return json.dumps(
        {
            "run_id": "run-1",
            "base": "a" * 40,
            "seeds": seeds,
            "label": "confirmatory",
            "settings": settings,
            "used_seeds_line": "used_seeds = [0, 8, 9]",
        }
    )


EVIDENCE = "openspec/changes/x/live-run/control/seeds-used.json"


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, str]:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    base = _commit(root, {SETTINGS: _settings([0])}, "base")
    return root, base


@pytest.mark.scenario("A commit adding a run's evidence without its seeds in used_seeds fails")
def test_a_commit_adding_evidence_without_its_seeds_in_used_seeds_fails(
    repo: tuple[Path, str],
) -> None:
    """Steering's item 5b: the seeds a run used count as used in other registries only once
    a human commits them to `used_seeds`; the check makes the commit that adds the run's
    evidence folder carry that line too."""
    root, base = repo
    adding = _commit(root, {EVIDENCE: _record([8, 9])}, "the run's evidence alone")
    found = su.problems(root, base=base)
    assert any(
        EVIDENCE in p and adding[:12] in p and "[8, 9]" in p and "used_seeds = [0, 8, 9]" in p
        for p in found
    ), found
    # Fixing it in a later commit fixes the head, not the commit that added the folder.
    _commit(root, {SETTINGS: _settings([0, 8, 9])}, "the seeds, a commit later")
    assert su.problems(root) == []
    late = su.problems(root, base=base)
    assert any(adding[:12] in p for p in late) and len(late) == 1, late


def test_the_same_commit_with_its_seeds_passes(repo: tuple[Path, str]) -> None:
    root, base = repo
    _commit(root, {EVIDENCE: _record([8, 9]), SETTINGS: _settings([0, 8, 9])}, "together")
    assert su.problems(root, base=base) == []
    _commit(root, {SETTINGS: _settings([0, 8])}, "a seed taken out later")
    assert any("[9]" in p and "HEAD" in p for p in su.problems(root, base=base))


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        ({EVIDENCE: "{not json"}, "can't be read"),
        ({EVIDENCE: json.dumps({"seeds": [8]})}, "names no settings file"),
        ({EVIDENCE: json.dumps({"settings": SETTINGS, "seeds": ["8"]})}, "list of integers"),
        ({EVIDENCE: _record([8], settings="nowhere/verify.toml")}, "nowhere/verify.toml"),
        ({EVIDENCE: _record([8]), SETTINGS: _settings(None)}, "no `used_seeds` list"),
        ({EVIDENCE: _record([8]), SETTINGS: "[verify\n"}, "can't be read"),
        (
            {
                EVIDENCE: _record([8], settings="threshold.toml"),
                "threshold.toml": "[verify]\nused_seeds = [8]\n",
            },
            "must name examples/toy-experiment/experiments/verify.toml",
        ),
        (
            {EVIDENCE: json.dumps({"settings": SETTINGS, "seeds": [], "problem": "locked"})},
            "couldn't read the seeds its run used (locked)",
        ),
    ],
    ids=[
        "not-json",
        "no-settings",
        "seeds-not-ints",
        "settings-missing",
        "no-list",
        "bad-toml",
        "settings-not-verify-toml",
        "record-with-a-problem",
    ],
)
def test_a_record_or_settings_it_cant_read_fails_closed(
    repo: tuple[Path, str], files: dict[str, str], expected: str
) -> None:
    root, base = repo
    _commit(root, files, "unreadable")
    found = su.problems(root, base=base)
    assert any(expected in p for p in found), found


REPORT = "openspec/changes/x/live-run/control/report.json"


def test_a_driver_report_committed_without_its_seed_record_fails(repo: tuple[Path, str]) -> None:
    """The obvious way around the check is to commit the run's evidence without its
    `seeds-used.json`: a commit that adds a driver's `report.json` (one naming its case
    and its clone) with no record beside it fails. Another file named report.json passes."""
    root, base = repo
    report = json.dumps({"case": "control", "clone_sha": "a" * 40, "run_id": "run-1"})
    adding = _commit(root, {REPORT: report, "docs/report.json": "{}"}, "evidence, no record")
    found = su.problems(root, base=base)
    assert len(found) == 2 and all(REPORT in p and "seeds-used.json" in p for p in found), found
    assert adding[:12] in found[0] and "HEAD" in found[1], found  # the range, then the head
    fixed = _commit(
        root,
        {REPORT.replace("control", "leaky"): report,
         EVIDENCE.replace("control", "leaky"): _record([])},
        "evidence with its record",
    )  # fmt: skip
    assert not any(fixed[:12] in p for p in su.problems(root, base=base))


def test_a_report_committed_before_the_check_existed_is_not_held_to_it(
    repo: tuple[Path, str],
) -> None:
    """CI at 1937f092: the PR's range held live runs' reports committed on 10 and 11 Dec, before
    `scripts/seeds_used.py` was in the history, and the check failed each one. A report is
    held to the rule from the earliest commit that added the check: one added before it is
    not, one added after is, and deleting and re-adding the check moves nothing."""
    root, base = repo
    report = json.dumps({"case": "control", "clone_sha": "a" * 40, "run_id": "run-1"})
    early = _commit(root, {REPORT: report}, "a live run's evidence, before the rule")
    rule = _commit(root, {"scripts/seeds_used.py": "# the check\n"}, "the check")
    assert not any(early[:12] in p for p in su.problems(root, base=base))
    _git(root, "rm", "-q", "scripts/seeds_used.py")
    _git(root, "commit", "-qm", "drop the check")
    late = _commit(
        root, {REPORT.replace("control", "leaky"): report}, "evidence after the rule, no record"
    )
    _commit(root, {"scripts/seeds_used.py": "# again\n"}, "the check again")
    found = su.problems(root, base=base)
    assert any(late[:12] in p for p in found), found
    assert not any(early[:12] in p or rule[:12] in p for p in found), found


@pytest.mark.scenario(
    "A report deleted and added again, or rewritten, after the check is held to it"
)
@pytest.mark.parametrize("again", ["deleted-and-added-again", "rewritten"])
def test_a_report_brought_back_or_rewritten_after_the_check_is_held_to_it(
    repo: tuple[Path, str], again: str
) -> None:
    """Codex, row 2 of the review of 995264c..77fb5b5: the exemption followed the earliest
    commit that added the path, so a report added before the check, deleted, and added again
    after it (or written over with a new run's report) escaped. The exemption belongs to the
    content in the tree: the commit that last brought it there must come before the check."""
    root, base = repo
    report = json.dumps({"case": "control", "clone_sha": "a" * 40, "run_id": "run-1"})
    _commit(root, {REPORT: report}, "a live run's evidence, before the rule")
    _commit(root, {"scripts/seeds_used.py": "# the check\n"}, "the check")
    if again == "deleted-and-added-again":
        _git(root, "rm", "-q", REPORT)
        _git(root, "commit", "-qm", "drop the report")
        late = _commit(root, {REPORT: report}, "the same report again, no record")
    else:
        rewritten = json.dumps({"case": "control", "clone_sha": "b" * 40, "run_id": "run-2"})
        late = _commit(root, {REPORT: rewritten}, "a new run's report over the old one")
    found = su.problems(root, base=base)
    assert any(late[:12] in p for p in found), found
    assert any(f"{REPORT} at HEAD" in p for p in found), found


@pytest.mark.scenario("A record naming another project's settings fails")
def test_a_record_is_bound_to_the_settings_of_the_project_that_ran(
    repo: tuple[Path, str],
) -> None:
    """Codex, row 1 of the review of bbf9dc2..995264c: a record could name any path ending
    in `/experiments/verify.toml`, so a decoy settings file holding the run's seeds passed
    while the project's own list stayed as it was. The record must name the settings of the
    project the driver builds its run from, `examples/toy-experiment` (the driver's
    `TEMPLATE_TOY`), and no other."""
    root, base = repo
    decoy = "decoy/experiments/verify.toml"
    _commit(
        root, {EVIDENCE: _record([8], settings=decoy), decoy: _settings([0, 8])}, "a decoy"
    )  # fmt: skip
    found = su.problems(root, base=base)
    assert any(decoy in p and su.OWN in p for p in found), found


def test_the_check_and_the_driver_name_the_same_project() -> None:
    from experiment_graph import live_run
    from experiment_graph.gates import SETTINGS

    assert f"{live_run.TEMPLATE_TOY}/{SETTINGS}" == su.OWN


@pytest.mark.scenario("A run's report added by a merge is inspected")
def test_a_report_added_in_a_merge_is_inspected(repo: tuple[Path, str]) -> None:
    """Codex, row 2: a driver's report added by a merge was not inspected (`diff-tree`
    shows a merge nothing). A branch forked before the check adds a run's report with no
    record; merged after the check, the merge adds it to the line that has the check, and
    the merge is held to the rule against each parent."""
    root, base = repo
    report = json.dumps({"case": "control", "clone_sha": "a" * 40, "run_id": "run-1"})
    _git(root, "checkout", "-q", "-b", "side")
    _commit(root, {REPORT: report}, "a run's report on a branch from before the check")
    _git(root, "checkout", "-q", "-")
    _commit(root, {"scripts/seeds_used.py": "# the check\n"}, "the check")
    _git(root, "merge", "-q", "--no-ff", "-m", "merge the branch", "side")
    merge = _git(root, "rev-parse", "HEAD")
    found = su.problems(root, base=base)
    assert any(REPORT in p and merge[:12] in p for p in found), found


@pytest.mark.scenario("A pull request's merge checkout holds no report the check exempts")
def test_a_pull_requests_merge_checkout_holds_no_report_the_check_exempts(
    repo: tuple[Path, str],
) -> None:
    """CI checks a pull request out as GitHub's merge of its head into its base: one merge
    brings the head's whole history, an old report and the check after it, onto a base
    that has neither (CI's lint job at 1e4a109, run 48988809079, failed the eight exempted
    reports so). A report that came with the check from a parent is judged in that parent's
    history, where it came before the check; one the head adds after the check is still
    held, in the range and at HEAD. The branch is not named `head`: Windows reads it as
    `HEAD`."""
    root, base = repo
    report = json.dumps({"case": "control", "clone_sha": "a" * 40, "run_id": "run-1"})
    _git(root, "checkout", "-q", "-b", "pr")
    _commit(root, {REPORT.replace("control", "early"): report}, "a report from before the rule")
    _commit(root, {"scripts/seeds_used.py": "# the check\n"}, "the check")
    _git(root, "checkout", "-q", "-")
    _git(root, "merge", "-q", "--no-ff", "-m", "GitHub's merge of the head into the base", "pr")
    assert su.problems(root, base=base) == []
    assert su.problems(root) == []
    _git(root, "checkout", "-q", "pr")
    late = _commit(root, {REPORT: report}, "a run's report after the check, no record")
    _git(root, "checkout", "-q", "-")
    _git(root, "merge", "-q", "--no-ff", "-m", "the merge again, at the new head", "pr")
    found = su.problems(root, base=base)
    assert any(REPORT in p and late[:12] in p for p in found), found
    assert any(REPORT in p and "at HEAD" in p for p in found), found
    assert not any("early" in p for p in found), found


def test_the_head_scan_fails_a_driver_report_with_no_record(repo: tuple[Path, str]) -> None:
    """Codex, row 2: the scan of HEAD checked records only, so with no base (a push that
    opens a branch) a run's report with no record passed. It fails now, unless the report
    came onto HEAD's first-parent line before the check did."""
    root, _ = repo
    report = json.dumps({"case": "control", "clone_sha": "a" * 40, "run_id": "run-1"})
    early = REPORT.replace("control", "early")
    _commit(root, {early: report}, "a report from before the rule")
    _commit(root, {"scripts/seeds_used.py": "# the check\n"}, "the check")
    assert su.problems(root) == []
    _commit(root, {REPORT: report}, "a run's report, no record")
    found = su.problems(root)
    assert len(found) == 1 and REPORT in found[0] and "HEAD" in found[0], found


def test_a_range_it_cant_list_fails_closed(repo: tuple[Path, str]) -> None:
    root, _ = repo
    found = su.problems(root, base="b" * 40)
    assert any("can't list the commits" in p for p in found), found


def test_the_command_exits_non_zero_naming_each_problem(
    repo: tuple[Path, str], capsys: pytest.CaptureFixture[str]
) -> None:
    root, base = repo
    assert su.main(["--repo", str(root), "--base", base]) == 0
    _commit(root, {EVIDENCE: _record([8])}, "evidence")
    assert su.main(["--repo", str(root), "--base", base]) == 1
    assert "[8]" in capsys.readouterr().out
    assert su.main(["--repo", str(root), "--base", "0" * 40]) == 1  # no base: the head alone


def test_ci_runs_the_seed_record_check() -> None:
    """The check runs in CI's lint job on the whole history, from the pull request's base
    (or the push's previous commit)."""
    import yaml

    from paths import REPO_ROOT

    jobs = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text())["jobs"]
    steps = jobs["lint"]["steps"]
    checkout = [s for s in steps if str(s.get("uses", "")).startswith("actions/checkout@")]
    assert checkout and checkout[0].get("with", {}).get("fetch-depth") == 0, checkout
    runs = [s for s in steps if "scripts/seeds_used.py" in str(s.get("run", ""))]
    assert len(runs) == 1 and "--base" in runs[0]["run"] and "if" not in runs[0], runs
    assert "pull_request.base.sha" in str(runs[0].get("env", {})), runs


# The driver's reports committed before the check existed, which it doesn't hold to the rule
# (no `seeds-used.json` beside them), and the seeds each run's job ran: None where the job
# never ran a seed. Read from each run's own files (the job runs the project's `seeds`: the
# state's `seeds = [3, 4, 5, 6, 7]`, the judge's "over 5 seeds"); the third attempt's
# below-threshold pre-registered seeds 1 to 8, but its `evidence.json` holds 3 to 7 only and
# its gate said the baseline is None for seeds 1, 2 and 8: they never ran.
LIVE = "openspec/changes/archive/2026-12-09-experiment-graph/live-run/"
# The eight live runs whose reports were committed before the check existed. What each ran
# is read from its committed evidence (`seeds_ran`), never written here (codex, row 8 of
# the review of 995264c..77fb5b5).
EXEMPT = {
    LIVE + "2026-12-11-fourth-attempt/below-threshold",
    LIVE + "2026-12-11-fourth-attempt/control",
    LIVE + "2026-12-11-third-attempt/below-threshold",
    LIVE + "2026-12-11-third-attempt/control",
    LIVE + "2026-12-11-third-attempt/leaky",
    LIVE + "2026-12-11/control-attempt1",
    LIVE + "control-attempt1",
    LIVE + "control-attempt2",
}


def seeds_ran(read: Callable[[str], str | None], folder: str) -> set[int]:
    """The seeds a live run's job ran, read from what the driver committed for it: the job's
    own `evidence.json` where it was kept; otherwise, once an implementer handed off (the
    job may have started), the approved pre-registration's seeds, held to the count the
    gate judged where it judged; a run with no handoff, or no state at all, ran none."""
    evidence = read(f"{folder}/evidence.json")
    if evidence is not None:
        return {int(seed) for seed in json.loads(evidence)["seeds"]}
    state = read(f"{folder}/state.json")
    if state is None:
        return set()  # the driver kept no state: the graph never started
    artifacts = {a["key"]: a["content"] for a in json.loads(state)["mailbox.db:artifacts"]}
    if "handoff" not in artifacts:
        return set()
    seeds = {int(seed) for seed in tomllib.loads(artifacts["preregistration"])["seeds"]}
    gate = json.loads(artifacts.get("gate", "{}"))
    if "per_seed" in gate:
        assert len(gate["per_seed"]) == len(seeds), f"{folder}: the gate judged other seeds"
    return seeds


def _committed(path: str) -> str | None:
    from paths import REPO_ROOT

    shown = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "show", f"HEAD:{path}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return shown.stdout if shown.returncode == 0 else None


def test_an_exempted_run_whose_evidence_ran_a_seed_used_seeds_lacks_is_found() -> None:
    """The derivation reads the job's evidence: a run whose evidence ran seed 99 is found to
    have run it, and a run that handed off with no evidence kept ran its approved seeds."""
    files = {
        "a/evidence.json": json.dumps({"seeds": [3, 99]}),
        "b/state.json": json.dumps(
            {"mailbox.db:artifacts": [
                {"key": "preregistration", "content": "seeds = [3, 4]\n"},
                {"key": "handoff", "content": "{}"},
            ]}
        ),
        "c/state.json": json.dumps(
            {"mailbox.db:artifacts": [{"key": "preregistration", "content": "seeds = [5]\n"}]}
        ),
    }  # fmt: skip
    assert seeds_ran(files.get, "a") == {3, 99}
    assert seeds_ran(files.get, "b") == {3, 4}
    assert seeds_ran(files.get, "c") == set()


def test_the_reports_the_check_exempts_ran_only_seeds_used_seeds_names() -> None:
    """The check doesn't hold a report committed before it existed to the rule; that is
    safe only while every seed those runs ran is in the toy's `used_seeds`, the settings
    their projects were built from. The reports without a record are exactly the eight
    known ones (a new one fails here as well as in CI's lint job), and the seeds they ran
    are read from their committed evidence (`seeds_ran`)."""
    from paths import REPO_ROOT

    tracked = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "ls-files", "-z", f"*{su.REPORT}"],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout.split("\0")
    assert tracked != [""], "git lists no report: the check would compare nothing"
    found = set()
    for path in (REPO_ROOT / name for name in tracked if name):
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        driver = isinstance(report, dict) and {"case", "clone_sha"} <= report.keys()
        if driver and not (path.parent / su.NAME).exists():
            found.add(path.parent.relative_to(REPO_ROOT).as_posix())
    assert found == set(EXEMPT)
    # The settings as checked out, which is what the template ships: the evidence is read
    # as committed, but a mutant of the settings is made in the working tree (CI's run
    # before a push at 5f2e940 found that mutant uncaught when this read HEAD too).
    settings = tomllib.loads((REPO_ROOT / SETTINGS).read_text(encoding="utf-8"))["verify"]
    ran = {seed for folder in EXEMPT for seed in seeds_ran(_committed, folder)}
    assert ran, "no exempted run ran a seed: the evidence is out of date"
    assert ran <= set(settings["used_seeds"]), sorted(ran - set(settings["used_seeds"]))
