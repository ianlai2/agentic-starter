"""Shared helpers: an adopted copy of examples/toy-experiment, and steps run in it."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from adopt_helpers import run_adopt
from paths import REPO_ROOT

EXAMPLE = REPO_ROOT / "examples" / "toy-experiment"
PREREG_FILES = ("experiment.md", "threshold.toml")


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


def adopt_toy(base: Path) -> Project:
    """Commit the example's pre-registration on its own in ``base/project``, then the
    rest of the example, then adopt with --with-graph and commit."""
    (base / "home").mkdir()
    env = _env(base / "home")
    root = base / "project"
    root.mkdir()
    project = Project(root, env)
    project.git("init", "-q", "-b", "main")
    for name in PREREG_FILES:
        shutil.copy2(EXAMPLE / name, root / name)
    project.commit_all("pre-register the toy experiment")
    shutil.copytree(EXAMPLE, root, dirs_exist_ok=True)
    project.commit_all("toy experiment sources")
    result = run_adopt(root, "--with-graph", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    project.commit_all("adopt agentic-starter")
    return project


def copy_project(project: Project, dest: Path) -> Project:
    shutil.copytree(project.root, dest, symlinks=True)
    return Project(dest, project.env)
