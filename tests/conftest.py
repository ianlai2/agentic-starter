"""Shared fixtures for the template's own tests."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fail_on_skip import pytest_sessionfinish  # noqa: F401  (hook, see fail_on_skip.py)

from paths import REPO_ROOT  # noqa: F401  (re-exported)


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", "scenario(name): this test checks the named spec scenario (see governance.py)"
    )


@pytest.fixture
def scratch_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty git repo, with HOME and XDG_CONFIG_HOME isolated.

    adopt.sh writes OpenSpec's global config (profile, workflows), so tests must
    never touch the real HOME.
    """
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))  # Windows
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("OPENSPEC_TELEMETRY", "0")
    monkeypatch.setenv("GIT_AUTHOR_NAME", "test")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "test@example.invalid")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "test")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "test@example.invalid")
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    return repo
