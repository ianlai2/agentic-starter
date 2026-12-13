"""Shared fixtures for the template's own tests."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
from fail_on_skip import pytest_sessionfinish  # noqa: F401  (hook, see fail_on_skip.py)

from paths import REPO_ROOT  # noqa: F401  (re-exported)

SHARD = pytest.StashKey[str]()


def pytest_configure(config: pytest.Config) -> None:
    # CI's test job runs one shard (tests/shards.py). The variable is taken out of the
    # environment, so the pytest a test starts (the mutants' runs) runs its whole selection.
    shard = os.environ.pop("TEST_SHARD", "")
    if shard:
        from shards import SHARDS

        if shard not in SHARDS:
            raise pytest.UsageError(f"TEST_SHARD {shard!r} is not a shard: {', '.join(SHARDS)}")
        config.stash[SHARD] = shard
    config.addinivalue_line(
        "markers", "not_isolated: use the real gates.isolation_problems (no stand-in probe)"
    )
    config.addinivalue_line(
        "markers", "scenario(name): this test checks the named spec scenario (see governance.py)"
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    shard = config.stash.get(SHARD, "")
    if shard:
        from shards import select

        kept = select(items, shard)
        chosen = {id(i) for i in kept}
        config.hook.pytest_deselected(items=[i for i in items if id(i) not in chosen])
        items[:] = kept


def pytest_terminal_summary(terminalreporter: Any) -> None:
    """Each mutant's time and the slowest, in the output CI keeps (steering's item 2c)."""
    from shards import mutant_times

    # Every group pytest keeps: a passed set-up or tear-down is filed under "", none of
    # "passed", "failed" or "error" (codex's second round on PR 5, row 6).
    reports = [r for group in terminalreporter.stats.values() for r in group if hasattr(r, "when")]
    lines = mutant_times(reports)
    if lines:
        terminalreporter.write_sep("-", "mutant times")
        for line in lines:
            terminalreporter.write_line(line)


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


@pytest.fixture(autouse=True)
def stand_in_isolation_probe(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Graph tests: a stand-in for the gate isolation probe.

    Gate isolation and its canary probe are agentgraph's work (the owner, 10 Dec); until
    they land, `gates.isolation_problems` always says the gate is not isolated, and a run
    whose checks all pass ends "inconclusive (gate not isolated)". Most graph tests check
    what the gates do on the way there, so under tests/graph they stand in a probe that
    found nothing; tests marked `not_isolated` use the real function. (It lives here, not
    in a tests/graph conftest, because two `conftest` modules clash on mypy's path.)

    Can't observe: a real probe (none exists here), what an isolated gate would see, or a
    gate run in another process.
    """
    if "graph" not in request.node.path.parent.parts[-1:]:
        return
    if request.node.get_closest_marker("not_isolated") is None:
        from experiment_graph import gates

        monkeypatch.setattr(gates, "isolation_problems", lambda repo: [])
