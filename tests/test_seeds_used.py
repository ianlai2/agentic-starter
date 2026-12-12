"""scripts/seeds_used.py: a commit that adds a run's evidence folder (its `seeds-used.json`)
must name that run's seeds in `used_seeds` of the settings file it names, at that commit.

Can't observe: a run whose evidence folder is never committed, or a run not started by the
driver (it writes no `seeds-used.json`); the seeds then count as used in its registry only.
"""

from __future__ import annotations

import json
import subprocess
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
            "must name the project's experiments/verify.toml",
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
    assert len(found) == 1 and REPORT in found[0] and adding[:12] in found[0], found
    assert "seeds-used.json" in found[0], found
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
EXEMPT: dict[str, list[int] | None] = {
    LIVE + "2026-12-11-fourth-attempt/below-threshold": [3, 4, 5, 6, 7],
    LIVE + "2026-12-11-fourth-attempt/control": [3, 4, 5, 6, 7],
    LIVE + "2026-12-11-third-attempt/below-threshold": [3, 4, 5, 6, 7],
    LIVE + "2026-12-11-third-attempt/control": [3, 4, 5, 6, 7],
    LIVE + "2026-12-11-third-attempt/leaky": None,  # verify launch failed
    LIVE + "2026-12-11/control-attempt1": None,  # verify doctor failed
    LIVE + "control-attempt1": None,  # never started
    LIVE + "control-attempt2": None,  # stalled at the implementer
}


def test_the_reports_the_check_exempts_ran_only_seeds_used_seeds_names() -> None:
    """The check doesn't hold a report committed before it existed to the rule; that is
    safe only while every seed those runs ran is in the toy's `used_seeds`, the settings
    their projects were built from. The reports without a record are exactly the eight
    known ones (a new one fails here as well as in CI's lint job), and their seeds are
    named."""
    import tomllib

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
    settings = tomllib.loads((REPO_ROOT / SETTINGS).read_text(encoding="utf-8"))["verify"]
    ran = {seed for seeds in EXEMPT.values() for seed in seeds or []}
    assert ran, "no exempted run ran a seed: the list is out of date"
    assert ran <= set(settings["used_seeds"]), sorted(ran - set(settings["used_seeds"]))
