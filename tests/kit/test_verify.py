"""ml_checks.verify: doctor, launch, drive, evidence, check-evidence, cleanup."""

from __future__ import annotations

import json
import os
import select
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from ml_checks import verify as verify_mod
from paths import REPO_ROOT

KIT = REPO_ROOT / "kits" / "ml"

TRAIN = textwrap.dedent(
    """
    import json, sys, time
    args = dict(a.split("=", 1) for a in sys.argv[1:])
    if args.get("mode") == "hang":
        time.sleep(60)
    if args.get("mode") == "smoke":
        print("smoke ok"); sys.exit(0)
    seed = 0 if args.get("fixed") else int(args["seed"])
    bonus = float(args.get("bonus", "0.05"))
    json.dump({"accuracy": 0.80 + bonus + seed * 0.001}, open(args["out"], "w"))
    """
)


PREREG = "# Pre-registration\nmetric: accuracy\nthreshold: +0.03 over baseline\n"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=True
    ).stdout.strip()


SEEDS = [0, 1, 2, 3, 4]


def _toml(
    seeds: list[int],
    baseline: bool = True,
    timeout: int = 30,
    smoke: str = "smoke",
    prereg: str = '["experiment.md"]',
) -> str:
    py = Path(sys.executable).as_posix()
    lines = [
        "[verify]",
        f"preregistration = {prereg}",
        f'smoke = "{py} train.py mode={smoke}"',
        f'eval = "{py} train.py seed={{seed}} out={{out}}"',
        f"seeds = {seeds}",
        f"launch_timeout = {timeout}",
        'data = ["data/train.csv"]',
        'config = "configs/run.toml"',
        'cleanup = ["outputs/tmp"]',
        'required_packages = ["numpy"]',
    ]
    if baseline:
        lines.append(f'baseline = "{py} train.py seed={{seed}} out={{out}} bonus=0.0"')
    return "\n".join(lines) + "\n"


@pytest.fixture
def project(scratch_repo: Path) -> Path:
    # The pre-registration is committed on its own, before the code that runs it.
    (scratch_repo / "experiment.md").write_text(PREREG)
    _git(scratch_repo, "add", "experiment.md")
    _git(scratch_repo, "commit", "-qm", "pre-register")
    (scratch_repo / "train.py").write_text(TRAIN)
    (scratch_repo / "data").mkdir()
    (scratch_repo / "data" / "train.csv").write_text("x,y\n1,0\n2,1\n")
    (scratch_repo / "configs").mkdir()
    (scratch_repo / "configs" / "run.toml").write_text("learning_rate = 0.1\n")
    (scratch_repo / "experiments").mkdir()
    (scratch_repo / "experiments" / "verify.toml").write_text(_toml(SEEDS))
    _git(scratch_repo, "add", "-A")
    _git(scratch_repo, "commit", "-qm", "toy project")
    return scratch_repo


def verify(
    repo: Path, *args: str, timeout: float | None = None
) -> subprocess.CompletedProcess[str]:
    """Run `ml_checks.verify`; with `timeout`, a run slower than that raises TimeoutExpired."""
    return subprocess.run(
        [sys.executable, "-m", "ml_checks.verify", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPATH": str(KIT)},
        check=False,
        timeout=timeout,
    )


def _evidence(repo: Path) -> dict:  # type: ignore[type-arg]
    sha = _git(repo, "rev-parse", "HEAD")
    path = repo / "experiments" / "runs" / sha / "evidence.json"
    return json.loads(path.read_text())  # type: ignore[no-any-return]


# --- doctor ------------------------------------------------------------------


def test_doctor_passes_on_a_clean_project(project: Path) -> None:
    result = verify(project, "doctor")
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.scenario("Doctor names the fix")
def test_doctor_names_the_fix_for_a_dirty_tree(project: Path) -> None:
    (project / "train.py").write_text(TRAIN + "\n# edit\n")
    result = verify(project, "doctor")
    assert result.returncode == 1
    assert "commit or stash" in result.stdout + result.stderr


def test_doctor_requires_five_seeds(project: Path) -> None:
    (project / "experiments" / "verify.toml").write_text(_toml([0, 1, 2, 3]))
    _git(project, "commit", "-qam", "four seeds")
    result = verify(project, "doctor")
    assert result.returncode == 1
    assert "at least 5 seeds" in result.stdout + result.stderr


def test_doctor_reports_missing_data(project: Path) -> None:
    _git(project, "rm", "-q", "data/train.csv")
    _git(project, "commit", "-qm", "drop data")
    result = verify(project, "doctor")
    assert result.returncode == 1
    assert "data/train.csv" in result.stdout + result.stderr


# --- launch ------------------------------------------------------------------


def test_launch_runs_the_smoke_command(project: Path) -> None:
    result = verify(project, "launch")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "smoke ok" in result.stdout


@pytest.mark.scenario("Smoke run hangs")
def test_launch_times_out(project: Path) -> None:
    (project / "experiments" / "verify.toml").write_text(_toml(SEEDS, timeout=1, smoke="hang"))
    _git(project, "commit", "-qam", "hang")
    result = verify(project, "launch")
    assert result.returncode == 1
    assert "timed out" in result.stdout + result.stderr


# --- drive + evidence ----------------------------------------------------------


@pytest.mark.scenario("Drive needs at least five seeds")
def test_drive_rejects_four_seeds(project: Path) -> None:
    (project / "experiments" / "verify.toml").write_text(_toml([0, 1, 2, 3]))
    _git(project, "commit", "-qam", "four seeds")
    result = verify(project, "drive")
    assert result.returncode == 1
    assert "at least 5 seeds" in result.stdout + result.stderr


@pytest.mark.scenario("Complete evidence")
def test_full_run_writes_complete_evidence(project: Path) -> None:
    for step in ["doctor", "launch", "drive", "evidence"]:
        result = verify(project, step)
        assert result.returncode == 0, f"{step}: {result.stdout}{result.stderr}"
    ev = _evidence(project)
    sha = _git(project, "rev-parse", "HEAD")
    assert ev["schema_version"] == 1
    assert ev["code_sha"] == sha
    assert ev["seeds"] == SEEDS
    assert set(ev["metrics"]["per_seed"]) == {str(s) for s in SEEDS}
    summary = ev["metrics"]["summary"]["accuracy"]
    assert summary["mean"] == pytest.approx(0.85 + sum(SEEDS) / len(SEEDS) * 0.001)
    assert summary["std"] > 0
    assert ev["config"] == {"learning_rate": 0.1}
    assert len(ev["data_hash"]) == 64
    assert "train.py" in ev["commands"]["eval"]
    assert "numpy" in ev["versions"]["packages"]
    assert ev["versions"]["python"]


@pytest.mark.scenario("Baseline recorded on the same seeds")
def test_baseline_is_paired_by_seed(project: Path) -> None:
    for step in ["drive", "evidence"]:
        assert verify(project, step).returncode == 0
    base = _evidence(project)["baseline"]["per_seed"]
    assert set(base) == {str(s) for s in SEEDS}
    assert base["1"]["accuracy"] == pytest.approx(0.801)


def test_evidence_refuses_without_drive(project: Path) -> None:
    result = verify(project, "evidence")
    assert result.returncode == 1
    assert "run drive first" in result.stdout + result.stderr


def test_evidence_refuses_stale_drive_results(project: Path) -> None:
    assert verify(project, "drive").returncode == 0
    (project / "train.py").write_text(TRAIN + "\n# changed model\n")
    _git(project, "commit", "-qam", "change model")
    result = verify(project, "evidence")
    assert result.returncode == 1
    out = result.stdout + result.stderr
    assert "train.py" in out and "repeat" in out


# --- check-evidence ------------------------------------------------------------


def _commit_evidence(project: Path) -> str:
    for step in ["drive", "evidence"]:
        assert verify(project, step).returncode == 0
    code_sha = _git(project, "rev-parse", "HEAD")
    _git(project, "add", "experiments/runs")
    _git(project, "commit", "-qm", "evidence")
    return code_sha


@pytest.mark.scenario("Evidence committed on top of the code")
def test_committed_evidence_is_accepted(project: Path) -> None:
    code_sha = _commit_evidence(project)
    assert _git(project, "rev-parse", "HEAD") != code_sha
    result = verify(project, "check-evidence", f"experiments/runs/{code_sha}/evidence.json")
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.scenario("Checks that pass in a tree the implementer can write are inconclusive")
def test_check_evidence_never_reports_a_pass_while_not_isolated(project: Path) -> None:
    """The owner decided on 10 December that the test gate is inconclusive unless it is
    isolated (codex round 3, rows 2 and 3 on PR 1): check-evidence runs from the tree
    the implementer wrote, so every check passing ends `inconclusive (gate not
    isolated)`, for a human to decide. The skill reports it the same way."""
    code_sha = _commit_evidence(project)
    result = verify(project, "check-evidence", f"experiments/runs/{code_sha}/evidence.json")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "inconclusive (gate not isolated)" in result.stdout, result.stdout
    assert "pass" not in result.stdout.lower(), result.stdout
    skill = (REPO_ROOT / "skills" / "verify-experiment" / "SKILL.md").read_text(encoding="utf-8")
    assert "inconclusive (gate not isolated)" in skill


@pytest.mark.scenario("A pre-registration in UTF-8 is read the same in any locale")
def test_a_utf8_preregistration_is_read_in_a_non_utf8_locale(project: Path) -> None:
    """CI on Windows (toy run 48534255030): the pre-registration check read
    `git show` output in the locale's codepage, so a dash in experiment.md crashed
    check-evidence there. An ASCII locale reproduces it on Linux: git's output is
    UTF-8 and is decoded as UTF-8, whatever the locale."""
    (project / "experiment.md").write_text(
        PREREG + "\nThe baseline \u2014 unchanged.\n", encoding="utf-8"
    )
    _git(project, "commit", "-qam", "pre-registration with a dash")
    (project / "train.py").write_text(TRAIN + "\n# the code comes after\n")
    _git(project, "commit", "-qam", "code")
    code_sha = _commit_evidence(project)
    ascii_locale = {"LC_ALL": "C", "LANG": "C", "PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0"}
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "ml_checks.verify",
            "check-evidence",
            f"experiments/runs/{code_sha}/evidence.json",
        ],
        cwd=project,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={**os.environ, "PYTHONPATH": str(KIT), **ascii_locale},
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "inconclusive (gate not isolated)" in result.stdout, result.stdout + result.stderr


@pytest.mark.scenario("A pre-registration that fixes nothing")
@pytest.mark.parametrize(
    ("text", "names"),
    [("", "is empty"), ("  \n", "is empty"), ("# Plan\nTBD\n", "names none of the metrics")],
    ids=["empty", "blank", "no-metric"],
)
def test_a_preregistration_that_fixes_nothing_is_refused(
    project: Path, text: str, names: str
) -> None:
    """Codex round 3, row 8 on PR 1: an empty experiment.md committed before the code
    satisfied the order check. The pre-registration at the runs' commit must say
    something, and name a metric the evidence reports. Can't observe: whether what it
    says fixes a threshold (the kit doesn't parse its format; the gate does)."""
    (project / "experiment.md").write_text(text)
    _git(project, "commit", "-qam", "pre-registration replaced")
    (project / "train.py").write_text(TRAIN + "\n# the code comes after\n")
    _git(project, "commit", "-qam", "code")
    code_sha = _commit_evidence(project)
    result = verify(project, "check-evidence", f"experiments/runs/{code_sha}/evidence.json")
    assert result.returncode == 1, result.stdout
    assert names in result.stderr, result.stderr


@pytest.mark.scenario("Code changed after the runs")
def test_code_change_after_runs_is_refused(project: Path) -> None:
    code_sha = _commit_evidence(project)
    (project / "train.py").write_text(TRAIN + "\n# tweak\n")
    _git(project, "commit", "-qam", "tweak")
    result = verify(project, "check-evidence", f"experiments/runs/{code_sha}/evidence.json")
    assert result.returncode == 1
    assert "train.py" in result.stdout + result.stderr


def test_tampered_evidence_is_refused(project: Path) -> None:
    code_sha = _commit_evidence(project)
    path = project / "experiments" / "runs" / code_sha / "evidence.json"
    data = json.loads(path.read_text())
    del data["data_hash"]
    path.write_text(json.dumps(data))
    result = verify(project, "check-evidence", path.relative_to(project).as_posix())
    assert result.returncode == 1
    assert "data_hash" in result.stdout + result.stderr


# --- cleanup -------------------------------------------------------------------


def test_cleanup_removes_listed_outputs_only_inside_repo(project: Path) -> None:
    (project / "outputs" / "tmp").mkdir(parents=True)
    (project / "outputs" / "tmp" / "x.bin").write_text("x")
    assert verify(project, "cleanup").returncode == 0
    assert not (project / "outputs" / "tmp").exists()

    toml = (project / "experiments" / "verify.toml").read_text()
    escape = toml.replace('cleanup = ["outputs/tmp"]', 'cleanup = ["../outside"]')
    (project / "experiments" / "verify.toml").write_text(escape)
    result = verify(project, "cleanup")
    assert result.returncode == 1
    assert "outside the repository" in result.stdout + result.stderr


# --- evidence validity (review at d3ee6dd) ---------------------------------------


def _check(repo: Path, code_sha: str) -> subprocess.CompletedProcess[str]:
    return verify(repo, "check-evidence", f"experiments/runs/{code_sha}/evidence.json")


@pytest.mark.scenario("Code moved into the runs folder")
def test_rename_into_runs_is_refused(project: Path) -> None:
    code_sha = _commit_evidence(project)
    _git(project, "mv", "train.py", "experiments/runs/train_moved.py")
    _git(project, "commit", "-qm", "hide the training code under runs/")
    result = _check(project, code_sha)
    assert result.returncode == 1
    assert "train.py" in result.stdout + result.stderr


@pytest.mark.scenario("Uncommitted code change")
def test_uncommitted_code_change_is_refused(project: Path) -> None:
    code_sha = _commit_evidence(project)
    (project / "train.py").write_text(TRAIN + "\n# not committed\n")
    result = _check(project, code_sha)
    assert result.returncode == 1
    assert "train.py" in result.stdout + result.stderr


def test_code_sha_must_be_a_full_commit_id(project: Path) -> None:
    code_sha = _commit_evidence(project)
    path = project / "experiments" / "runs" / code_sha / "evidence.json"
    data = json.loads(path.read_text())
    data["code_sha"] = "HEAD"
    path.write_text(json.dumps(data))
    result = _check(project, code_sha)
    assert result.returncode == 1
    assert "code_sha" in result.stdout + result.stderr


def test_evidence_must_live_under_its_code_sha(project: Path) -> None:
    code_sha = _commit_evidence(project)
    other = project / "experiments" / "runs" / ("0" * 40)
    other.mkdir()
    (other / "evidence.json").write_text(
        (project / "experiments" / "runs" / code_sha / "evidence.json").read_text()
    )
    result = _check(project, "0" * 40)
    assert result.returncode == 1
    assert "directory" in result.stdout + result.stderr


def test_non_finite_metric_is_refused(project: Path) -> None:
    toml = (project / "experiments" / "verify.toml").read_text()
    nan_eval = toml.replace('out={out}"\nseeds', 'out={out} bonus=nan"\nseeds')
    assert nan_eval != toml
    (project / "experiments" / "verify.toml").write_text(nan_eval)
    _git(project, "commit", "-qam", "eval diverges")
    assert verify(project, "drive").returncode == 0
    result = verify(project, "evidence")
    assert result.returncode == 1
    assert "not a finite number" in result.stdout + result.stderr


def test_doctor_flags_empty_data(project: Path) -> None:
    toml = (project / "experiments" / "verify.toml").read_text()
    (project / "experiments" / "verify.toml").write_text(
        toml.replace('data = ["data/train.csv"]', "data = []")
    )
    _git(project, "commit", "-qam", "no data listed")
    result = verify(project, "doctor")
    assert result.returncode == 1
    assert "data" in result.stdout + result.stderr


def test_missing_data_path_is_reported_not_a_traceback(project: Path) -> None:
    toml = (project / "experiments" / "verify.toml").read_text()
    (project / "experiments" / "verify.toml").write_text(
        toml.replace('data = ["data/train.csv"]', 'data = ["data/missing.csv"]')
    )
    _git(project, "commit", "-qam", "data path typo")
    result = verify(project, "drive")
    assert result.returncode == 1
    assert "data/missing.csv" in result.stdout + result.stderr
    assert "Traceback" not in result.stderr


# --- cleanup safety (review at d3ee6dd) -------------------------------------------


def _set_cleanup(repo: Path, paths: str) -> None:
    toml = (repo / "experiments" / "verify.toml").read_text()
    (repo / "experiments" / "verify.toml").write_text(
        toml.replace('cleanup = ["outputs/tmp"]', f"cleanup = {paths}")
    )


@pytest.mark.parametrize("target", [".git", "data", "train.py", "experiments"])
def test_cleanup_refuses_git_and_tracked_paths(project: Path, target: str) -> None:
    _set_cleanup(project, f'["{target}"]')
    result = verify(project, "cleanup")
    assert result.returncode == 1
    assert (project / target).exists()
    assert "refusing" in result.stdout + result.stderr


def test_cleanup_refuses_symlink_escape(project: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    try:
        (project / "outputs").mkdir()
        (project / "outputs" / "link").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks not available")
    _set_cleanup(project, '["outputs/link"]')
    result = verify(project, "cleanup")
    assert result.returncode == 1
    assert (outside / "keep.txt").exists()
    assert "outside the repository" in result.stdout + result.stderr


@pytest.mark.scenario("The runs folder links outside the repository")
@pytest.mark.parametrize("link", ["experiments/runs", "experiments"])
def test_runs_written_through_a_link_are_refused(project: Path, tmp_path: Path, link: str) -> None:
    """Codex round 3, row 4 on PR 1: drive and evidence wrote through a linked
    `experiments/runs` (or a linked parent) into a folder outside the repository.
    Symlinks are available on both CI systems (the skip rule fails a run that skips)."""
    outside = tmp_path / "outside"
    outside.mkdir()
    target = project / link
    if target.exists():  # keep what the folder held (verify.toml) behind the link
        shutil.copytree(target, outside, dirs_exist_ok=True)
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.symlink_to(outside, target_is_directory=True)
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "the runs folder is a link")  # a clean tree
    for step in ("drive", "evidence"):
        result = verify(project, step)
        assert result.returncode == 1, (step, result.stdout + result.stderr)
        assert "links outside the repository" in result.stderr, result.stderr
    assert not list(outside.rglob("*.json")), "a run file was written outside the repository"


SWAP = textwrap.dedent(
    """
    import json, pathlib, shutil, sys
    args = dict(a.split("=", 1) for a in sys.argv[1:])
    out = pathlib.Path(args["out"])
    if not out.parent.is_symlink():  # the run folder becomes a link to a folder outside
        shutil.rmtree(out.parent)
        out.parent.symlink_to(args["outside"], target_is_directory=True)
    json.dump({"accuracy": 0.9}, open(out, "w"))
    """
)


@pytest.mark.scenario("A run folder swapped for a link during the runs")
def test_a_run_folder_swapped_for_a_link_mid_run_is_refused(project: Path, tmp_path: Path) -> None:
    """Codex round 3, row 2 on PR 1: `_runs_root` checked only `experiments` and `runs`, so
    an eval that swaps `runs/<sha>` for a link to a folder outside the repository had the
    later seed files and drive.json written there. The eval's own write through the link
    can't be stopped (it runs with this process's rights, the owner's decision on gates
    not isolated); verify writes nothing more and stops."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (project / "swap.py").write_text(SWAP)
    toml = (project / "experiments" / "verify.toml").read_text()
    py = Path(sys.executable).as_posix()
    eval_line = next(line for line in toml.splitlines() if line.startswith("eval = "))
    swapped = f'eval = "{py} swap.py seed={{seed}} out={{out}} outside={outside.as_posix()}"'
    (project / "experiments" / "verify.toml").write_text(toml.replace(eval_line, swapped))
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "an eval that swaps its run folder for a link")
    result = verify(project, "drive")
    assert result.returncode == 1, result.stdout + result.stderr
    assert "links outside the repository" in result.stderr, result.stderr
    assert sorted(p.name for p in outside.iterdir()) == ["seed-0.json"]  # the eval's own


def test_seed_metrics_written_outside_the_repository_are_read(
    project: Path, tmp_path: Path
) -> None:
    """The link check covers the repository's runs folder only: a caller that writes a
    seed's metrics to its own folder (the experiment graph's gate, to a temp dir) is
    not refused for it."""
    from ml_checks import verify as v

    py = Path(sys.executable).as_posix()
    out = tmp_path / "elsewhere" / "seed-1.json"
    got = v._seed_metrics(project, f"{py} train.py seed={{seed}} out={{out}}", 1, out, 30, "eval")
    assert got == {"accuracy": pytest.approx(0.851)}


# --- second review (2c1b993) -------------------------------------------------------


def _ignore_data(repo: Path) -> None:
    (repo / ".gitignore").write_text("data/\n")
    _git(repo, "rm", "-rq", "--cached", "data")
    _git(repo, "add", ".gitignore")
    _git(repo, "commit", "-qm", "data is not tracked")


def test_data_changed_between_drive_and_evidence_is_refused(project: Path) -> None:
    _ignore_data(project)
    assert verify(project, "drive").returncode == 0
    (project / "data" / "train.csv").write_text("x,y\n9,9\n")
    result = verify(project, "evidence")
    assert result.returncode == 1
    assert "data changed" in result.stdout + result.stderr


@pytest.mark.scenario("Data changed after the runs")
def test_data_changed_after_evidence_is_refused(project: Path) -> None:
    _ignore_data(project)
    code_sha = _commit_evidence(project)
    (project / "data" / "train.csv").write_text("x,y\n9,9\n")
    result = verify(project, "check-evidence", f"experiments/runs/{code_sha}/evidence.json")
    assert result.returncode == 1
    assert "data changed" in result.stdout + result.stderr


def test_data_hash_check_can_be_skipped_explicitly(project: Path) -> None:
    _ignore_data(project)
    code_sha = _commit_evidence(project)
    (project / "data" / "train.csv").unlink()
    path = f"experiments/runs/{code_sha}/evidence.json"
    assert verify(project, "check-evidence", path).returncode == 1
    result = verify(project, "check-evidence", path, "--skip-data-hash")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "data hash not checked" in result.stdout + result.stderr


def test_runs_refuse_empty_data(project: Path) -> None:
    toml = (project / "experiments" / "verify.toml").read_text()
    (project / "experiments" / "verify.toml").write_text(
        toml.replace('data = ["data/train.csv"]', "data = []")
    )
    _git(project, "commit", "-qam", "no data listed")
    result = verify(project, "drive")
    assert result.returncode == 1
    assert "'data' is empty" in result.stdout + result.stderr
    assert not list((project / "experiments" / "runs").glob("*/evidence.json"))


@pytest.mark.scenario("A data folder with no files is refused")
def test_a_data_folder_with_no_files_is_refused(project: Path) -> None:
    """Codex row 8 on PR 1: an empty folder hashed to the digest of nothing, so drive and
    evidence succeeded while hashing no data."""
    (project / "data" / "empty").mkdir()
    toml = (project / "experiments" / "verify.toml").read_text()
    (project / "experiments" / "verify.toml").write_text(
        toml.replace('data = ["data/train.csv"]', 'data = ["data/empty"]')
    )
    _git(project, "commit", "-qam", "data is an empty folder")
    result = verify(project, "drive")
    assert result.returncode == 1
    assert "data/empty has no files" in result.stdout + result.stderr
    assert not list((project / "experiments" / "runs").glob("*/drive.json"))


def test_change_under_experiments_outside_runs_is_refused(project: Path) -> None:
    code_sha = _commit_evidence(project)
    toml = (project / "experiments" / "verify.toml").read_text()
    (project / "experiments" / "verify.toml").write_text(
        toml.replace(f"seeds = {SEEDS}", f"seeds = {[s + 1 for s in SEEDS]}")
    )
    _git(project, "commit", "-qam", "different seeds")
    result = verify(project, "check-evidence", f"experiments/runs/{code_sha}/evidence.json")
    assert result.returncode == 1
    assert "experiments/verify.toml" in result.stdout + result.stderr


@pytest.mark.scenario("A repeated seed is refused")
@pytest.mark.parametrize("step", ["doctor", "drive"])
def test_a_repeated_seed_is_refused(project: Path, step: str) -> None:
    # Six entries, five distinct: enough seeds, but seed 4 would be paired twice.
    (project / "experiments" / "verify.toml").write_text(_toml([0, 1, 2, 3, 4, 4]))
    _git(project, "commit", "-qam", "repeated seed")
    result = verify(project, step)
    assert result.returncode == 1
    assert "seed 4 is listed more than once" in result.stdout + result.stderr


def test_evidence_with_a_repeated_seed_is_refused() -> None:
    data = _valid_evidence()
    data["seeds"] = [*SEEDS, SEEDS[-1]]
    problems = verify_mod.validate_evidence(data)
    assert any("listed more than once" in p for p in problems), problems


# --- steering code review at 3f759b1 -------------------------------------------------


def test_code_under_runs_changed_after_evidence_is_refused(project: Path) -> None:
    helper = project / "experiments" / "runs" / "tools" / "metric.py"
    helper.parent.mkdir(parents=True)
    helper.write_text("SCALE = 1.0\n")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "an eval helper kept under runs/")
    code_sha = _commit_evidence(project)
    helper.write_text("SCALE = 2.0\n")
    path = f"experiments/runs/{code_sha}/evidence.json"
    dirty = verify(project, "check-evidence", path)
    assert dirty.returncode == 1
    assert "experiments/runs/tools/metric.py" in dirty.stdout + dirty.stderr
    _git(project, "commit", "-qam", "change the helper")
    committed = verify(project, "check-evidence", path)
    assert committed.returncode == 1
    assert "experiments/runs/tools/metric.py" in committed.stdout + committed.stderr


def test_eval_command_must_use_the_seed(project: Path) -> None:
    toml = (project / "experiments" / "verify.toml").read_text()
    no_seed = toml.replace('seed={seed} out={out}"\nseeds', 'seed=1 out={out}"\nseeds')
    assert no_seed != toml
    (project / "experiments" / "verify.toml").write_text(no_seed)
    _git(project, "commit", "-qam", "seed hard-coded")
    for step in ["doctor", "drive"]:
        result = verify(project, step)
        assert result.returncode == 1, step
        assert "{seed}" in result.stdout + result.stderr


def test_identical_metrics_across_seeds_are_refused(project: Path) -> None:
    toml = (project / "experiments" / "verify.toml").read_text()
    fixed = toml.replace('seed={seed} out={out}"\nseeds', 'seed={seed} out={out} fixed=1"\nseeds')
    assert fixed != toml
    (project / "experiments" / "verify.toml").write_text(fixed)
    _git(project, "commit", "-qam", "eval ignores the seed")
    assert verify(project, "drive").returncode == 0
    result = verify(project, "evidence")
    assert result.returncode == 1
    assert "identical across all seeds" in result.stdout + result.stderr


# --- review risks 8, 10-13 -------------------------------------------------------


def test_hand_edited_committed_metrics_are_refused(project: Path) -> None:
    """Risk 8: edit a metric in committed evidence; the seed files disagree."""
    code_sha = _commit_evidence(project)
    path = project / "experiments" / "runs" / code_sha / "evidence.json"
    data = json.loads(path.read_text())
    data["metrics"]["per_seed"]["0"]["accuracy"] = 0.99
    path.write_text(json.dumps(data))
    result = _check(project, code_sha)
    assert result.returncode == 1
    assert "evidence.json" in result.stdout + result.stderr


@pytest.mark.scenario("Metrics edited by hand")
def test_metrics_edited_consistently_with_seed_file_are_refused(project: Path) -> None:
    """Risk 8: edit both the seed file and evidence and commit; the summary must match."""
    code_sha = _commit_evidence(project)
    run = project / "experiments" / "runs" / code_sha
    data = json.loads((run / "evidence.json").read_text())
    data["metrics"]["per_seed"]["0"]["accuracy"] = 0.99
    (run / "evidence.json").write_text(json.dumps(data))
    (run / "seed-0.json").write_text(json.dumps({"accuracy": 0.99}))
    _git(project, "commit", "-qam", "edit metrics")
    result = _check(project, code_sha)
    assert result.returncode == 1
    assert "summary" in result.stdout + result.stderr


def test_seed_file_disagreeing_with_evidence_is_refused(project: Path) -> None:
    code_sha = _commit_evidence(project)
    run = project / "experiments" / "runs" / code_sha
    (run / "seed-1.json").write_text(json.dumps({"accuracy": 0.5}))
    _git(project, "commit", "-qam", "edit seed")
    result = _check(project, code_sha)
    assert result.returncode == 1
    assert "seed-1.json" in result.stdout + result.stderr


def test_timeout_kills_grandchildren_holding_the_output(project: Path) -> None:
    """Risk 10: a grandchild keeps stdout open; the timeout still reports promptly."""
    (project / "spawn.py").write_text(
        "import subprocess, sys, time\n"
        "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(40)'])\n"
        "time.sleep(40)\n"
    )
    py = Path(sys.executable).as_posix()
    toml = _toml(SEEDS, timeout=1).replace(f"{py} train.py mode=smoke", f"{py} spawn.py")
    (project / "experiments" / "verify.toml").write_text(toml)
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "spawner")
    result = verify(project, "launch", timeout=20)  # TimeoutExpired if it isn't prompt
    assert result.returncode == 1
    assert "timed out" in result.stdout + result.stderr


@pytest.mark.scenario("Secret in the run config")
def test_secret_looking_config_values_are_redacted(project: Path) -> None:
    """Risk 11: a token in the run config must not land in committed evidence."""
    (project / "configs" / "run.toml").write_text(
        'learning_rate = 0.1\napi_token = "sk-live-123"\n[db]\npassword = "hunter2"\n'
    )
    _git(project, "commit", "-qam", "config with secrets")
    for step in ["drive", "evidence"]:
        result = verify(project, step)
        assert result.returncode == 0, result.stdout + result.stderr
    text = json.dumps(_evidence(project))
    assert "sk-live-123" not in text and "hunter2" not in text
    config = _evidence(project)["config"]
    assert config["learning_rate"] == 0.1
    assert config["api_token"] == config["db"]["password"] == "<redacted>"


def _valid_evidence() -> dict[str, object]:
    per_seed = {str(s): {"accuracy": 0.8 + s / 100} for s in SEEDS}
    return {
        "schema_version": 1,
        "code_sha": "a" * 40,
        "seeds": list(SEEDS),
        "metrics": {
            "per_seed": per_seed,
            "summary": verify_mod._summary(per_seed),
        },
        "config": {"x": 1},
        "data_hash": "b" * 64,
        "commands": {"eval": "e"},
        "versions": {"python": "3.12", "packages": {"numpy": "2.0"}},
    }


@pytest.mark.parametrize(
    ("block", "value", "expected"),
    [
        ("metrics", [1], "metrics must be an object"),
        ("metrics", "x", "metrics must be an object"),
        ("metrics", {"per_seed": [1]}, "metrics per_seed must be an object keyed by seed"),
        ("metrics", {"per_seed": {str(s): "x" for s in SEEDS}}, "have no metrics"),
        ("baseline", [1], "baseline must be an object"),
        ("baseline", {"per_seed": [1]}, "baseline per_seed must be an object keyed by seed"),
        ("baseline", {"per_seed": {str(s): 3 for s in SEEDS}}, "have no metrics"),
    ],
)
def test_malformed_metric_blocks_are_reported_not_a_crash(
    block: str, value: object, expected: str
) -> None:
    """Found sweeping for codex round 2's non-object baseline in bind: validate_evidence
    raised AttributeError on these. Malformed evidence is a problem it names."""
    data = {**_valid_evidence(), block: value}
    problems = verify_mod.validate_evidence(data)
    assert any(expected in p for p in problems), problems


def test_the_valid_evidence_fixture_is_valid() -> None:
    assert verify_mod.validate_evidence(_valid_evidence()) == []


@pytest.mark.parametrize(
    ("edit", "expect"),
    [
        (lambda d: d["versions"]["packages"].update(numpy=None), "numpy"),
        (lambda d: d.update(seeds=["0", 1, 2]), "seeds"),
        (lambda d: d["metrics"]["per_seed"]["1"].update(loss=0.3), "loss"),
    ],
    ids=["null-version", "string-seed", "metric-in-one-seed"],
)
def test_validation_rejects_partial_evidence(edit, expect: str) -> None:  # type: ignore[no-untyped-def]
    """Risk 12."""
    sys.path.insert(0, str(KIT))
    from ml_checks.verify import validate_evidence

    data = _valid_evidence()
    edit(data)
    problems = validate_evidence(data)
    assert any(expect in p for p in problems), problems


def test_paths_with_spaces_reach_the_command_intact(scratch_repo: Path, tmp_path: Path) -> None:
    """Risk 13: {out} under a repo path with spaces must reach the command as one argument."""
    spaced = tmp_path / "my project"
    subprocess.run(["git", "init", "-q", "-b", "main", str(spaced)], check=True)
    (spaced / "train.py").write_text(TRAIN)
    (spaced / "data").mkdir()
    (spaced / "data" / "train.csv").write_text("x\n1\n")
    (spaced / "configs").mkdir()
    (spaced / "configs" / "run.toml").write_text("lr = 1\n")
    (spaced / "experiments").mkdir()
    (spaced / "experiments" / "verify.toml").write_text(_toml(SEEDS))
    _git(spaced, "add", "-A")
    _git(spaced, "commit", "-qm", "spaced")
    result = verify(spaced, "--root", str(spaced), "drive")
    assert result.returncode == 0, result.stdout + result.stderr


def test_cli_output_survives_a_non_utf8_console(project: Path) -> None:
    """Windows pipes default to cp1252, which has no ✓ or ✗: the CLI must not crash on them."""
    for step in ["doctor", "launch"]:
        result = subprocess.run(
            [sys.executable, "-m", "ml_checks.verify", step],
            cwd=project,
            capture_output=True,
            env={**os.environ, "PYTHONPATH": str(KIT), "PYTHONIOENCODING": "cp1252"},
            check=False,
        )
        assert b"UnicodeEncodeError" not in result.stderr, result.stderr.decode(errors="replace")
        assert result.returncode == 0, result.stdout + result.stderr


def test_redaction_keeps_hyperparameters_that_mention_tokens() -> None:
    """Redact credentials only: `max_tokens` or `pad_token_id` are settings, not secrets."""
    sys.path.insert(0, str(KIT))
    from ml_checks.verify import REDACTED, _redact

    config = {
        "max_tokens": 512,
        "tokenizer": "bpe",
        "pad_token_id": 0,
        "bos_token": "<s>",
        "num_tokens_per_batch": 4096,
        "api_token": "a",
        "hf_token": "b",
        "auth": {"password": "c", "client_secret": "d", "api_key": "e", "AccessKey": "f"},
        "credentials": "g",
    }
    out = _redact(config)
    for kept in ["max_tokens", "tokenizer", "pad_token_id", "bos_token", "num_tokens_per_batch"]:
        assert out[kept] == config[kept], kept
    assert out["api_token"] == out["hf_token"] == out["credentials"] == REDACTED
    assert set(out["auth"].values()) == {REDACTED}


def test_interrupt_kills_the_running_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ctrl-C during a run must not leave the eval running and writing seed files."""
    from waits import until_sync

    sys.path.insert(0, str(KIT))
    from ml_checks import verify as v

    pid_file = tmp_path / "pid"
    script = tmp_path / "child.py"
    script.write_text(
        "import os, pathlib, sys, time\n"
        f"pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()))\n"
        "time.sleep(60)\n"
    )
    started: list[subprocess.Popen[str]] = []
    real_communicate = subprocess.Popen.communicate

    def interrupted(self: subprocess.Popen[str], *a: object, **kw: object) -> object:
        if not started:
            started.append(self)
            until_sync("the command wrote its pid", pid_file.exists)
            raise KeyboardInterrupt
        return real_communicate(self, *a, **kw)  # type: ignore[arg-type,misc]

    monkeypatch.setattr(subprocess.Popen, "communicate", interrupted)
    with pytest.raises(KeyboardInterrupt):
        v._run(tmp_path, f"{Path(sys.executable).as_posix()} {script.as_posix()}", 30, "eval")
    assert started and pid_file.exists()
    proc = started[0]
    # Bounded wait for the exit (a state); TimeoutExpired: it kept running after Ctrl-C.
    assert proc.wait(timeout=10) is not None


# --- delta review at 2046de4 -----------------------------------------------------


def _edit_committed_evidence(project: Path, edit) -> str:  # type: ignore[no-untyped-def]
    sys.path.insert(0, str(KIT))
    from ml_checks.verify import _summary

    code_sha = _commit_evidence(project)
    run = project / "experiments" / "runs" / code_sha
    data = json.loads((run / "evidence.json").read_text())
    edit(data, run)
    data["metrics"]["summary"] = _summary(data["metrics"]["per_seed"])
    (run / "evidence.json").write_text(json.dumps(data))
    _git(project, "commit", "-qam", "edit evidence")
    return code_sha


def test_extra_seed_without_a_seed_file_is_refused(project: Path) -> None:
    def add_seed(data, run):  # type: ignore[no-untyped-def]
        data["metrics"]["per_seed"]["99"] = {"accuracy": 0.99}

    code_sha = _edit_committed_evidence(project, add_seed)
    result = _check(project, code_sha)
    assert result.returncode == 1
    assert "99" in result.stdout + result.stderr


def test_evidence_with_no_metrics_is_refused(project: Path) -> None:
    def empty(data, run):  # type: ignore[no-untyped-def]
        for seed in data["seeds"]:
            data["metrics"]["per_seed"][str(seed)] = {}
            (run / f"seed-{seed}.json").write_text("{}")

    code_sha = _edit_committed_evidence(project, empty)
    result = _check(project, code_sha)
    assert result.returncode == 1
    assert "no metrics" in result.stdout + result.stderr


def test_null_packages_are_refused() -> None:
    sys.path.insert(0, str(KIT))
    from ml_checks.verify import validate_evidence

    problems = validate_evidence({"versions": {"python": "3.12", "packages": None}})
    assert any("packages" in p for p in problems), problems


def test_redaction_catches_secret_spellings() -> None:
    sys.path.insert(0, str(KIT))
    from ml_checks.verify import REDACTED, _redact

    secret = {
        "apikey": "a",
        "APIKEY": "b",
        "privatekey": "c",
        "secretkey": "d",
        "openai_key": "e",
        "wandb": {"key": "f"},
        "passphrase": "g",
        "accessToken": "h",
    }
    kept = {"sort_key": "name", "primary_key": "id", "rng_key": 0, "max_tokens": 5}
    out = _redact({**secret, **kept})
    for name in secret:
        if name != "wandb":
            assert out[name] == REDACTED, name
    assert out["wandb"]["key"] == REDACTED
    for name, value in kept.items():
        assert out[name] == value, name


def test_main_turns_termination_into_cleanup() -> None:
    """Delta review: SIGTERM/SIGHUP must raise, so _run's cleanup kills the command tree."""
    import signal

    sys.path.insert(0, str(KIT))
    from ml_checks import verify as v

    saved = {s: signal.getsignal(s) for s in v.TERMINATION_SIGNALS}
    try:
        v._exit_on_termination()
        assert v.TERMINATION_SIGNALS
        for sig in v.TERMINATION_SIGNALS:
            handler = signal.getsignal(sig)
            assert callable(handler)
            with pytest.raises(SystemExit):
                handler(sig, None)
    finally:
        for sig, handler in saved.items():
            signal.signal(sig, handler)


if sys.platform != "win32":  # Windows has no catchable SIGTERM: TerminateProcess can't be handled

    def test_sigterm_kills_the_running_command(project: Path) -> None:
        import signal

        from waits import until_sync

        pid_file = project / "child.pid"
        (project / "sleeper.py").write_text(
            "import os, pathlib, time\n"
            f"pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()))\n"
            "time.sleep(60)\n"
        )
        py = Path(sys.executable).as_posix()
        toml = _toml(SEEDS).replace(f"{py} train.py mode=smoke", f"{py} sleeper.py")
        (project / "experiments" / "verify.toml").write_text(toml)
        (project / ".gitignore").write_text("child.pid\n")
        _git(project, "add", "-A")
        _git(project, "commit", "-qm", "sleeper")
        proc = subprocess.Popen(
            [sys.executable, "-m", "ml_checks.verify", "launch"],
            cwd=project,
            env={**os.environ, "PYTHONPATH": str(KIT)},
        )
        until_sync("the smoke command wrote its pid", pid_file.exists)
        child = int(pid_file.read_text())
        # A handle on the smoke command while it is known to run (it holds until signalled):
        # it names that process for as long as it lives, so the check and the clean-up never
        # reach a process that reused its pid (codex, row 3's sweep, 995264c..77fb5b5).
        handle = os.pidfd_open(child)
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=20) is not None  # bounded wait for the exit

        def gone() -> bool:
            poller = select.poll()
            poller.register(handle, select.POLLIN)
            return bool(poller.poll(0))  # a pidfd reads ready once its process has exited

        try:
            until_sync("the smoke command stopped after verify got SIGTERM", gone, polls=200)
        finally:
            if not gone():
                signal.pidfd_send_signal(handle, signal.SIGKILL)
            os.close(handle)


# --- steering batch-2 review ---------------------------------------------------------


@pytest.mark.parametrize(
    "command",
    [
        "train.py seed=1 out={out}  # {seed}",
        "train.py seed=1 out={out} #{seed}",
    ],
)
def test_seed_in_a_comment_is_not_a_seed(project: Path, command: str) -> None:
    toml = (project / "experiments" / "verify.toml").read_text()
    py = Path(sys.executable).as_posix()
    commented = toml.replace(
        f'eval = "{py} train.py seed={{seed}} out={{out}}"', f'eval = "{py} {command}"'
    )
    assert commented != toml
    (project / "experiments" / "verify.toml").write_text(commented)
    result = verify(project, "doctor")
    assert result.returncode == 1
    assert "no {seed}" in result.stdout + result.stderr


def test_evidence_outside_the_repo_is_a_clear_error(project: Path, tmp_path: Path) -> None:
    code_sha = _commit_evidence(project)
    outside = tmp_path / "elsewhere" / code_sha / "evidence.json"
    outside.parent.mkdir(parents=True)
    outside.write_text((project / "experiments" / "runs" / code_sha / "evidence.json").read_text())
    result = verify(project, "check-evidence", str(outside))
    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert "outside the repository" in result.stdout + result.stderr


@pytest.mark.scenario("Threshold committed with the results")
def test_preregistration_in_the_same_commit_as_the_code_is_refused(scratch_repo: Path) -> None:
    """Batch-2 review: threshold, pre-registration and code landed in one commit."""
    (scratch_repo / "experiment.md").write_text(PREREG)
    (scratch_repo / "train.py").write_text(TRAIN)
    (scratch_repo / "data").mkdir()
    (scratch_repo / "data" / "train.csv").write_text("x,y\n1,0\n2,1\n")
    (scratch_repo / "configs").mkdir()
    (scratch_repo / "configs" / "run.toml").write_text("learning_rate = 0.1\n")
    (scratch_repo / "experiments").mkdir()
    (scratch_repo / "experiments" / "verify.toml").write_text(_toml(SEEDS))
    _git(scratch_repo, "add", "-A")
    _git(scratch_repo, "commit", "-qm", "code and pre-registration together")
    code_sha = _commit_evidence(scratch_repo)
    result = _check(scratch_repo, code_sha)
    assert result.returncode == 1
    out = result.stdout + result.stderr
    assert "experiment.md" in out and "same commit" in out


def test_preregistration_changed_after_the_runs_is_refused(project: Path) -> None:
    code_sha = _commit_evidence(project)
    (project / "experiment.md").write_text(PREREG.replace("+0.03", "+0.01"))
    _git(project, "commit", "-qam", "lower the bar after seeing the results")
    result = _check(project, code_sha)
    assert result.returncode == 1
    assert "experiment.md" in result.stdout + result.stderr


def test_preregistration_must_be_committed_at_code_sha(project: Path) -> None:
    toml = (project / "experiments" / "verify.toml").read_text()
    (project / "experiments" / "verify.toml").write_text(
        toml.replace('["experiment.md"]', '["experiment.md", "threshold.toml"]')
    )
    _git(project, "commit", "-qam", "name a file that doesn't exist")
    result = verify(project, "doctor")
    assert result.returncode == 1
    assert "threshold.toml" in result.stdout + result.stderr


def test_preregistration_setting_is_required(project: Path) -> None:
    toml = (project / "experiments" / "verify.toml").read_text()
    (project / "experiments" / "verify.toml").write_text(
        "\n".join(line for line in toml.splitlines() if not line.startswith("preregistration"))
    )
    result = verify(project, "doctor")
    assert result.returncode == 1
    assert "preregistration" in result.stdout + result.stderr


def test_an_empty_preregistration_is_refused(project: Path) -> None:
    """`preregistration = []` would switch the order check off (steering's batch 5)."""
    toml = (project / "experiments" / "verify.toml").read_text()
    (project / "experiments" / "verify.toml").write_text(
        toml.replace('preregistration = ["experiment.md"]', "preregistration = []")
    )
    _git(project, "commit", "-qam", "switch the pre-registration off")
    result = verify(project, "doctor")
    assert result.returncode == 1
    assert "at least one file" in result.stdout + result.stderr


def test_the_order_check_refuses_an_empty_list(project: Path) -> None:
    code_sha = _git(project, "rev-parse", "HEAD")
    with pytest.raises(verify_mod.VerifyError, match="at least one file"):
        verify_mod._require_preregistered_first(project, code_sha, [])


def test_preregistered_project_passes(project: Path) -> None:
    code_sha = _commit_evidence(project)
    result = _check(project, code_sha)
    assert result.returncode == 0, result.stdout + result.stderr


# --- named baselines (steering's item 5d) -------------------------------------


def _named_baselines(project: Path) -> None:
    py = Path(sys.executable).as_posix()
    settings = _toml(SEEDS, baseline=False) + "".join(
        f'[verify.baselines.{name}]\ncommand = "{py} train.py seed={{seed}} out={{out}}'
        f' bonus={bonus}"\n'
        for name, bonus in (("majority", "0.0"), ("strong", "0.02"))
    )
    (project / "experiments" / "verify.toml").write_text(settings)
    _git(project, "commit", "-qam", "two baselines")


@pytest.mark.scenario("Evidence against another baseline is refused")
def test_the_evidence_names_the_baseline_it_ran(project: Path) -> None:
    """The run compares with the baseline the pre-registration names (`--baseline`), and
    the evidence records that name; with several registered, an unnamed drive is refused,
    and evidence for another name than the drive ran is refused."""
    _named_baselines(project)
    unnamed = verify(project, "drive")
    assert unnamed.returncode == 1 and "['majority', 'strong']" in unnamed.stderr, unnamed
    assert "pass --baseline NAME" in unnamed.stderr, unnamed.stderr
    unknown = verify(project, "drive", "--baseline", "prior")
    assert unknown.returncode == 1 and "registers baselines" in unknown.stderr, unknown
    assert verify(project, "drive", "--baseline", "strong").returncode == 0
    other = verify(project, "evidence", "--baseline", "majority")
    assert other.returncode == 1 and "ran baseline 'strong'" in other.stderr, other.stderr
    assert verify(project, "evidence", "--baseline", "strong").returncode == 0
    ev = _evidence(project)
    assert ev["baseline"]["name"] == "strong", ev["baseline"]
    assert ev["baseline"]["per_seed"]["1"]["accuracy"] == pytest.approx(0.821)
    assert "bonus=0.02" in ev["commands"]["baseline"], ev["commands"]


def test_the_old_single_baseline_is_recorded_as_default(project: Path) -> None:
    for step in ["drive", "evidence"]:
        assert verify(project, step).returncode == 0
    assert _evidence(project)["baseline"]["name"] == "default"


BASELINE_SETTINGS = {
    "old-form": ('baseline = "b --seed {seed}"\n', {"default": "b --seed {seed}"}),
    "named": (
        '[verify.baselines.majority]\ncommand = "m --seed {seed}"\n'
        '[verify.baselines.prior]\ncommand = "p {seed}"\n',
        {"majority": "m --seed {seed}", "prior": "p {seed}"},
    ),
    "none": ("", {}),
    "both-forms": ('baseline = "b {seed}"\n[verify.baselines.x]\ncommand = "x {seed}"\n', None),
    "empty-table": ("[verify.baselines]\n", None),
    "no-command": ("[verify.baselines.x]\nrun = 1\n", None),
    "no-seed": ('[verify.baselines.x]\ncommand = "x"\n', None),
    "seed-in-a-comment": ('[verify.baselines.x]\ncommand = "x # {seed}"\n', None),
}


@pytest.mark.scenario("A baseline the base doesn't register is refused")
@pytest.mark.parametrize("case", list(BASELINE_SETTINGS), ids=list(BASELINE_SETTINGS))
def test_the_kit_and_the_gate_read_baselines_the_same_way(case: str) -> None:
    """The kit's `read_baselines` and the gate's `registered_baselines` take the same
    settings to the same baselines, and refuse the same ones."""
    import tomllib

    from experiment_graph import gates

    text, expected = BASELINE_SETTINGS[case]
    table = tomllib.loads("[verify]\n" + text)["verify"]
    if expected is None:
        with pytest.raises(verify_mod.VerifyError):
            verify_mod.read_baselines(table)
        with pytest.raises(ValueError):
            gates.registered_baselines(table)
    else:
        assert verify_mod.read_baselines(table) == expected
        assert gates.registered_baselines(table) == expected
