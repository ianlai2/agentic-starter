"""examples/toy-experiment: the whole verify lifecycle in an adopted project.

The example is copied into a scratch git repo and adopted with
`adopt.sh --with-graph`, as a user would. Every subprocess runs without
PYTHONPATH, so what runs is the adopted `ml_checks`, not `kits/ml`.
"""

from __future__ import annotations

import importlib.util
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
PREREG_FILES = ("experiment.md", "threshold.toml")


def _load_judge() -> object:
    spec = importlib.util.spec_from_file_location("toy_judge", EXAMPLE / "judge.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


JUDGE = _load_judge()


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
    root.mkdir()
    project = Project(root, env)
    project.git("init", "-q", "-b", "main")
    # The pre-registration is committed on its own, before the code that runs it.
    for name in PREREG_FILES:
        shutil.copy2(EXAMPLE / name, root / name)
    project.commit_all("pre-register the toy experiment")
    shutil.copytree(EXAMPLE, root, dirs_exist_ok=True)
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
        "seeds": [0, 1, 2, 3, 4],
        "metrics": {"per_seed": {str(s): {"accuracy": 0.85 + s / 100} for s in range(5)}},
        "baseline": {"per_seed": {str(s): {"accuracy": 0.5} for s in range(5)}},
    }
    data.update(changes)
    return data


def _threshold(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "threshold.toml"
    path.write_text(text, encoding="utf-8")
    return path


GOOD_THRESHOLD = 'metric = "accuracy"\nmin_improvement = 0.15\nhigher_is_better = true\n'


@pytest.mark.parametrize(
    ("evidence", "threshold", "expect"),
    [
        pytest.param(
            _evidence(baseline=None),
            GOOD_THRESHOLD,
            "no baseline",
            marks=pytest.mark.scenario("Baseline missing"),
        ),
        (_evidence(baseline={"per_seed": {"0": {"accuracy": 0.5}}}), GOOD_THRESHOLD, "seed 1"),
        (
            _evidence(metrics={"per_seed": {str(s): {} for s in range(5)}}),
            GOOD_THRESHOLD,
            "accuracy",
        ),
        pytest.param(
            _evidence(seeds=[0, 1, 2, 3]),
            GOOD_THRESHOLD,
            "5 distinct seeds",
            marks=pytest.mark.scenario("Too few distinct seeds"),
        ),
        pytest.param(
            _evidence(seeds=[0, 1, 2, 3, 4, 4]),
            GOOD_THRESHOLD,
            "seed 4 is listed more than once",
            marks=pytest.mark.scenario("The judge refuses a repeated seed"),
        ),
        ("not an object", GOOD_THRESHOLD, "not an object"),
        (_evidence(), "", "metric"),
        (_evidence(), GOOD_THRESHOLD.replace("0.15", "nan"), "nan"),
        (_evidence(), 'metric = "accuracy"\nmin_improvement = 0.15\n', "higher_is_better"),
        (_evidence(), GOOD_THRESHOLD.replace("true", '"yes"'), "higher_is_better"),
        pytest.param(
            _evidence(metrics={"per_seed": {str(s): {"accuracy": True} for s in range(5)}}),
            GOOD_THRESHOLD,
            "not a number",
            marks=pytest.mark.scenario("A metric that is not a number"),
        ),
        (_evidence(metrics=[]), GOOD_THRESHOLD, "metrics"),
        (_evidence(baseline={"per_seed": []}), GOOD_THRESHOLD, "baseline"),
        (
            _evidence(metrics={"per_seed": {str(s): 0.9 for s in range(5)}}),
            GOOD_THRESHOLD,
            "seed 0",
        ),
        (_evidence(seeds="01234"), GOOD_THRESHOLD, "seeds"),
        (_evidence(seeds=[0, 1, 2, 3, True]), GOOD_THRESHOLD, "seeds"),
        (_evidence(), GOOD_THRESHOLD, "PASS"),
    ],
    ids=[
        "no-baseline",
        "missing-pair",
        "missing-metric",
        "four-seeds",
        "repeated-seed",
        "not-an-object",
        "empty-threshold",
        "nan-threshold",
        "no-direction",
        "direction-not-a-bool",
        "boolean-metric",
        "metrics-not-an-object",
        "baseline-per-seed-not-an-object",
        "seed-block-not-an-object",
        "seeds-a-string",
        "boolean-seed",
        "control-passes",
    ],
)
def test_judge_fails_closed(tmp_path: Path, evidence: object, threshold: str, expect: str) -> None:
    threshold_path = _threshold(tmp_path, threshold)
    if expect == "PASS":
        assert "min_improvement" in JUDGE.decide(evidence, threshold_path)  # type: ignore[attr-defined]
        return
    with pytest.raises(JUDGE.CheckFailed, match=expect):  # type: ignore[attr-defined]
        JUDGE.decide(evidence, threshold_path)  # type: ignore[attr-defined]


def _losses(candidate: float, baseline: float) -> dict:  # type: ignore[type-arg]
    return _evidence(
        metrics={"per_seed": {str(s): {"loss": candidate + s / 100} for s in range(5)}},
        baseline={"per_seed": {str(s): {"loss": baseline} for s in range(5)}},
    )


LOSS_THRESHOLD = 'metric = "loss"\nmin_improvement = 0.15\nhigher_is_better = false\n'


@pytest.mark.scenario("A loss that got worse")
def test_a_loss_that_got_worse_fails_the_judge(tmp_path: Path) -> None:
    """Batch 4/5: with no direction, a loss 0.4 higher than the baseline read as a gain."""
    with pytest.raises(JUDGE.CheckFailed, match="below the pre-registered bar"):  # type: ignore[attr-defined]
        JUDGE.decide(_losses(0.9, 0.5), _threshold(tmp_path, LOSS_THRESHOLD))  # type: ignore[attr-defined]
    summary = JUDGE.decide(_losses(0.3, 0.6), _threshold(tmp_path, LOSS_THRESHOLD))  # type: ignore[attr-defined]
    assert "+0.2800" in summary, summary  # baseline - candidate: the improvement, once


def test_the_scoring_path_is_declared_protected() -> None:
    """The candidate's knobs are in configs/model.toml; everything that scores it is in
    `protected`, which the experiment graph's gate requires (batch 5, item 2)."""
    settings = tomllib.loads((EXAMPLE / "experiments" / "verify.toml").read_text(encoding="utf-8"))
    protected = settings["verify"]["protected"]
    assert {"train.py", "configs/eval.toml", "data/"} <= set(protected), protected
    assert "configs/model.toml" not in protected
    model = tomllib.loads((EXAMPLE / "configs" / "model.toml").read_text(encoding="utf-8"))
    evals = tomllib.loads((EXAMPLE / "configs" / "eval.toml").read_text(encoding="utf-8"))
    assert set(model) == {"model"} and set(evals) == {"split"}, (model, evals)


@pytest.mark.parametrize("text", ["{not json", ""])
def test_judge_refuses_unparseable_evidence(clean_run: tuple, tmp_path: Path, text: str) -> None:  # type: ignore[type-arg]
    source, _, evidence = clean_run
    project = _copy(source, tmp_path)
    (project.root / evidence).write_text(text, encoding="utf-8")
    result = project.judge(evidence)
    assert result.returncode != 0
    assert "not valid JSON" in _out(result)


@pytest.mark.scenario("Hand-edited evidence")
def test_judge_runs_check_evidence(clean_run: tuple, tmp_path: Path) -> None:  # type: ignore[type-arg]
    """Batch-2 review: the judge read evidence.json directly, so edited evidence passed."""
    source, _, evidence = clean_run
    project = _copy(source, tmp_path)
    path = project.root / evidence
    data = json.loads(path.read_text(encoding="utf-8"))
    for seed in data["seeds"]:
        data["metrics"]["per_seed"][str(seed)]["accuracy"] = 0.99
    path.write_text(json.dumps(data), encoding="utf-8")
    result = project.judge(evidence)
    assert result.returncode != 0
    assert "check-evidence" in _out(result)


@pytest.mark.scenario("Threshold committed with the code")
def test_threshold_committed_with_the_code_is_refused(adopted: Project, tmp_path: Path) -> None:
    """Batch-2 review: threshold and code that produced the results in one commit."""
    project = _copy(adopted, tmp_path)
    threshold = project.root / "threshold.toml"
    threshold.write_text(threshold.read_text(encoding="utf-8").replace("0.15", "0.14"))
    train = project.root / "train.py"
    train.write_text(train.read_text(encoding="utf-8") + "\n# tweak\n", encoding="utf-8")
    project.commit_all("set the bar and tweak the model together")
    results, evidence = project.lifecycle()
    check = results[-1]
    assert [r.returncode for r in results[:-1]] == [0, 0, 0, 0], [_out(r) for r in results]
    assert check.returncode != 0
    assert "same commit" in _out(check) and "threshold.toml" in _out(check)
    verdict = project.judge(evidence)
    assert verdict.returncode != 0
    assert "same commit" in _out(verdict)


def test_threshold_is_preregistered_in_experiment_md() -> None:
    """The pre-registration and the machine-readable threshold must agree."""
    threshold = tomllib.loads((EXAMPLE / "threshold.toml").read_text(encoding="utf-8"))
    prereg = (EXAMPLE / "experiment.md").read_text(encoding="utf-8")
    assert f"`{threshold['metric']}`" in prereg
    import re

    stated = [float(x) for x in re.findall(r"accuracy is\s+at least (-?[0-9.]+)", prereg)]
    assert stated == [threshold["min_improvement"]], stated
    seeds = tomllib.loads((EXAMPLE / "experiments" / "verify.toml").read_text(encoding="utf-8"))[
        "verify"
    ]["seeds"]
    assert f"**Seeds:** {', '.join(map(str, seeds))}." in prereg


@pytest.mark.scenario("The config makes no seed claim the pre-registration contradicts")
def test_the_config_makes_no_seed_claim_the_preregistration_contradicts() -> None:
    """Codex, next round, row 8 on PR 2: verify.toml called seeds 3 to 7 fresh while
    experiment.md says 6 and 7 were computed before it was committed, and 3 to 5 have
    run since. Any seed experiment.md calls not fresh is not called fresh in the
    config's comments, and the config says a run on its seeds is exploratory."""
    import re

    prereg = (EXAMPLE / "experiment.md").read_text(encoding="utf-8")
    assert "they are not fresh" in prereg, "the control: experiment.md states the seeds' status"
    config = (EXAMPLE / "experiments" / "verify.toml").read_text(encoding="utf-8")
    seeds_line = next(line for line in config.splitlines() if line.startswith("seeds ="))
    comment = seeds_line.partition("#")[2]
    assert not re.search(r"(?<!not )\bfresh\b", comment), seeds_line
    assert "exploratory" in comment, seeds_line


@pytest.mark.scenario("The project marks every seed it has run as used")
def test_the_project_marks_every_seed_it_has_run_as_used() -> None:
    """The experiment graph's gate reads `used_seeds` to label a run exploratory or
    confirmatory (an unmarked seed would count as fresh). Every seed experiment.md says
    has run (0 to 7) is marked, so the toy has no fresh seed: every toy run is
    exploratory until the project lists new seeds and runs them."""
    config = tomllib.loads((EXAMPLE / "experiments" / "verify.toml").read_text(encoding="utf-8"))
    used = config["verify"]["used_seeds"]
    assert isinstance(used, list) and all(type(s) is int for s in used), used
    assert set(range(8)) <= set(used), used
    assert set(config["verify"]["seeds"]) <= set(used), "a toy seed is unmarked, so it reads fresh"


def _stated_seed_floors(text: str) -> list[int]:
    import re

    return [int(n) for n in re.findall(r"(?:at least|fewer than)\s+(\d+)\s+distinct\s+seeds", text)]


def test_the_judge_and_the_preregistration_state_its_seed_rule() -> None:
    """The judge needs MIN_SEEDS distinct seeds; its header and experiment.md say the same
    number everywhere (they said 3 after the judge moved to 5)."""
    for text in (JUDGE.__doc__ or "", (EXAMPLE / "experiment.md").read_text(encoding="utf-8")):
        floors = _stated_seed_floors(text)
        assert floors, "the control: the seed rule must be stated at all"
        assert set(floors) == {JUDGE.MIN_SEEDS}, floors  # type: ignore[attr-defined]


def test_the_committed_three_seed_result_is_not_a_pass() -> None:
    """The batch-2 run (seeds 3-5) predates the 5-seed rule: today's judge refuses it, so
    the notes report it as exploratory, never as meeting the threshold."""
    folder = REPO_ROOT / "openspec" / "changes" / "toy-experiment" / "evidence"
    (path,) = folder.glob("*/evidence.json")
    evidence = json.loads(path.read_text(encoding="utf-8"))
    with pytest.raises(JUDGE.CheckFailed, match="5 distinct seeds"):  # type: ignore[attr-defined]
        JUDGE.decide(evidence, EXAMPLE / "threshold.toml")  # type: ignore[attr-defined]
    notes = (folder.parent / "notes.md").read_text(encoding="utf-8")
    assert "## First confirmatory run (batch-2, item 13), now exploratory" in notes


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
