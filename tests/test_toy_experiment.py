"""examples/toy-experiment: the whole verify lifecycle in an adopted project.

The example is copied into a scratch git repo and adopted with
`adopt.sh --with-graph`, as a user would. Every subprocess runs without
PYTHONPATH, so what runs is the adopted `ml_checks`, not `kits/ml`.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Iterator
from pathlib import Path

import pytest

from adopt_helpers import run_adopt
from paths import REPO_ROOT

EXAMPLE = REPO_ROOT / "examples" / "toy-experiment"


def _env(home: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env.update(
        HOME=str(home),
        USERPROFILE=str(home),
        XDG_CONFIG_HOME=str(home / ".config"),
        OPENSPEC_TELEMETRY="0",
        GIT_AUTHOR_NAME="test",
        GIT_AUTHOR_EMAIL="test@example.invalid",
        GIT_COMMITTER_NAME="test",
        GIT_COMMITTER_EMAIL="test@example.invalid",
        # `python` in verify.toml must be this interpreter, which has the dependencies.
        PATH=os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", ""),
    )
    return env


class Project:
    """An adopted copy of the example, with helpers to run each step."""

    def __init__(self, root: Path, env: dict[str, str]) -> None:
        self.root = root
        self.env = env

    def run(self, *cmd: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            list(cmd), cwd=self.root, env=self.env, capture_output=True, text=True, check=False
        )

    def git(self, *args: str) -> str:
        result = self.run("git", *args)
        assert result.returncode == 0, result.stderr
        return result.stdout.strip()

    def verify(self, *args: str) -> subprocess.CompletedProcess[str]:
        return self.run(sys.executable, "-m", "ml_checks.verify", *args)

    def judge(self, evidence: str) -> subprocess.CompletedProcess[str]:
        return self.run(sys.executable, "judge.py", evidence)

    def commit_all(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def set_eval(self, extra: str) -> None:
        path = self.root / "experiments" / "verify.toml"
        text = path.read_text(encoding="utf-8")
        old = 'eval = "python train.py --seed {seed} --out {out}"'
        assert old in text, "the example's eval command changed; update this test"
        path.write_text(text.replace(old, old[:-1] + f' {extra}"'), encoding="utf-8")
        self.commit_all(f"eval with {extra}")

    def lifecycle(self) -> tuple[list[subprocess.CompletedProcess[str]], str]:
        """doctor → launch → drive → evidence → commit → check-evidence; stops at a failure."""
        results = []
        code_sha = self.git("rev-parse", "HEAD")
        for step in ["doctor", "launch", "drive", "evidence"]:
            results.append(self.verify(step))
            if results[-1].returncode != 0:
                return results, code_sha
        self.git("add", "experiments/runs")
        self.git("commit", "-qm", f"evidence at {code_sha}")
        evidence = f"experiments/runs/{code_sha}/evidence.json"
        results.append(self.verify("check-evidence", evidence))
        return results, evidence


def _out(result: subprocess.CompletedProcess[str]) -> str:
    return result.stdout + result.stderr


@pytest.fixture(scope="module")
def adopted(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Project]:
    base = tmp_path_factory.mktemp("toy")
    (base / "home").mkdir()
    env = _env(base / "home")
    root = base / "project"
    shutil.copytree(EXAMPLE, root)
    project = Project(root, env)
    project.git("init", "-q", "-b", "main")
    project.commit_all("toy experiment sources")
    result = run_adopt(root, "--with-graph", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    project.commit_all("adopt agentic-starter")
    yield project


def _copy(adopted: Project, tmp_path: Path, name: str = "copy") -> Project:
    dest = tmp_path / name
    shutil.copytree(adopted.root, dest, symlinks=True)
    return Project(dest, adopted.env)


@pytest.fixture(scope="module")
def clean_run(adopted: Project, tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple]:  # type: ignore[type-arg]
    project = _copy(adopted, tmp_path_factory.mktemp("clean"))
    results, evidence = project.lifecycle()
    yield project, results, evidence


def test_data_is_reproducible(tmp_path: Path) -> None:
    out = tmp_path / "patients.csv"
    result = subprocess.run(
        [sys.executable, str(EXAMPLE / "make_data.py"), str(out)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    committed = (EXAMPLE / "data" / "patients.csv").read_text(encoding="utf-8")
    assert out.read_text(encoding="utf-8").splitlines() == committed.splitlines()


@pytest.mark.scenario("Clean experiment passes end to end")
def test_clean_experiment_passes_end_to_end(clean_run: tuple) -> None:  # type: ignore[type-arg]
    project, results, evidence = clean_run
    for result in results:
        assert result.returncode == 0, _out(result)
    assert len(results) == 5, "a step was skipped"
    verdict = project.judge(evidence)
    assert verdict.returncode == 0, _out(verdict)
    assert "PASS" in verdict.stdout and "min_improvement" in verdict.stdout


@pytest.mark.scenario("The adopted kit is the one that runs")
def test_adopted_kit_is_the_one_that_runs(clean_run: tuple) -> None:  # type: ignore[type-arg]
    project, results, _ = clean_run
    launch = results[1]
    line = next(x for x in launch.stdout.splitlines() if x.startswith("ml_checks from "))
    where = Path(line.removeprefix("ml_checks from ")).resolve()
    assert where.is_relative_to(project.root.resolve()), where
    assert not where.is_relative_to((REPO_ROOT / "kits").resolve())


@pytest.mark.scenario("Leaky split")
def test_leaky_split_stops_drive(adopted: Project, tmp_path: Path) -> None:
    project = _copy(adopted, tmp_path)
    project.set_eval("--split rows")
    results, _ = project.lifecycle()
    drive = results[-1]
    assert [r.returncode for r in results[:-1]] == [0, 0], [_out(r) for r in results]
    assert drive.returncode != 0
    assert "in both train and test" in _out(drive)
    assert not list((project.root / "experiments" / "runs").glob("*/evidence.json"))
    refused = project.verify("evidence")
    assert refused.returncode != 0


@pytest.mark.scenario("Weak model")
def test_weak_model_fails_the_judge(adopted: Project, tmp_path: Path) -> None:
    project = _copy(adopted, tmp_path)
    project.set_eval("--features noise")
    results, evidence = project.lifecycle()
    for result in results:
        assert result.returncode == 0, _out(result)
    verdict = project.judge(evidence)
    assert verdict.returncode != 0
    assert "below" in _out(verdict) and "min_improvement" in _out(verdict)


@pytest.mark.scenario("Threshold moved after the runs")
def test_threshold_moved_after_runs_is_refused(clean_run: tuple, tmp_path: Path) -> None:  # type: ignore[type-arg]
    source, _, evidence = clean_run
    project = Project(tmp_path / "moved", source.env)
    shutil.copytree(source.root, project.root, symlinks=True)
    threshold = project.root / "threshold.toml"
    text = threshold.read_text(encoding="utf-8")
    assert "min_improvement = 0.15" in text
    threshold.write_text(text.replace("min_improvement = 0.15", "min_improvement = 0.0"))
    project.commit_all("lower the bar")
    result = project.verify("check-evidence", evidence)
    assert result.returncode != 0
    assert "threshold.toml" in _out(result)


def _evidence(**changes: object) -> dict:  # type: ignore[type-arg]
    data: dict = {  # type: ignore[type-arg]
        "seeds": [0, 1, 2],
        "metrics": {"per_seed": {str(s): {"accuracy": 0.85 + s / 100} for s in range(3)}},
        "baseline": {"per_seed": {str(s): {"accuracy": 0.5} for s in range(3)}},
    }
    data.update(changes)
    return data


@pytest.mark.parametrize(
    ("evidence", "threshold", "expect"),
    [
        pytest.param(
            _evidence(baseline=None),
            None,
            "no baseline",
            marks=pytest.mark.scenario("Baseline missing"),
        ),
        (_evidence(baseline={"per_seed": {"0": {"accuracy": 0.5}}}), None, "seed 1"),
        (_evidence(metrics={"per_seed": {"0": {}, "1": {}, "2": {}}}), None, "accuracy"),
        ("{not json", None, "not valid JSON"),
        ("", None, "not valid JSON"),
        (_evidence(), "", "metric"),
        (_evidence(), 'metric = "accuracy"\nmin_improvement = nan\n', "nan"),
        (_evidence(), None, "PASS"),
    ],
    ids=[
        "no-baseline",
        "missing-pair",
        "missing-metric",
        "unparseable",
        "empty",
        "empty-threshold",
        "nan-threshold",
        "control-passes",
    ],
)
def test_judge_fails_closed(
    adopted: Project, tmp_path: Path, evidence: object, threshold: str | None, expect: str
) -> None:
    project = adopted
    if threshold is not None:
        project = _copy(adopted, tmp_path)
        (project.root / "threshold.toml").write_text(threshold, encoding="utf-8")
    path = tmp_path / "evidence.json"
    path.write_text(evidence if isinstance(evidence, str) else json.dumps(evidence))
    result = project.judge(str(path))
    if expect == "PASS":
        assert result.returncode == 0, _out(result)
        return
    assert result.returncode != 0
    assert expect in _out(result), _out(result)


def test_threshold_is_preregistered_in_experiment_md() -> None:
    """The pre-registration and the machine-readable threshold must agree."""
    threshold = tomllib.loads((EXAMPLE / "threshold.toml").read_text(encoding="utf-8"))
    prereg = (EXAMPLE / "experiment.md").read_text(encoding="utf-8")
    assert f"`{threshold['metric']}`" in prereg
    assert str(threshold["min_improvement"]) in prereg


def test_readme_commands_match_the_lifecycle() -> None:
    """The README's commands are the ones the lifecycle test runs, in the same order."""
    import re

    readme = (EXAMPLE / "README.md").read_text(encoding="utf-8")
    steps = re.findall(r"^python -m ml_checks\.verify ([\w-]+)", readme, re.M)
    assert steps == ["doctor", "launch", "drive", "evidence", "check-evidence"]
    assert re.search(r"^python judge\.py experiments/runs/<code_sha>/evidence\.json$", readme, re.M)
    train = (EXAMPLE / "train.py").read_text(encoding="utf-8")
    for switch, choice in [("--split", "rows"), ("--features", "noise")]:
        assert f"`{switch} {choice}`" in readme
        assert f'"{switch}", choices=' in train and f'"{choice}"' in train
