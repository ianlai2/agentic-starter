"""scripts/prepush.py: the run before a push and the hook that asks for it (steering, after
CI at 62ff88a: a test that passed alone and failed in its whole shard was pushed four
times on this stack)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import prepush  # noqa: E402

SHARDS = (("a",), ("b",))
CONFTEST = """
import os


def pytest_collection_modifyitems(config, items):
    shard = os.environ.get("TEST_SHARD")
    if shard:
        items[:] = [i for i in items if i.path.name.startswith(f"test_{shard}")]
"""
FILES = {
    "tests/conftest.py": CONFTEST,
    "tests/state.py": "SEEN = []\n",
    "tests/test_a.py": "def test_a():\n    assert True\n",
    "tests/test_b1.py": "import state\n\n\ndef test_b1():\n    state.SEEN.append(1)\n",
    # Passes alone; fails after test_b1 in the same process, as in its whole shard.
    "tests/test_b2.py": "import state\n\n\ndef test_b2():\n    assert state.SEEN == []\n",
}


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        cwd=cwd, capture_output=True, text=True, encoding="utf-8", check=True,
    ).stdout.strip()  # fmt: skip


def commit(repo: Path, files: dict[str, str], message: str) -> str:
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    r = tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-q")
    (r / "scripts").mkdir()
    shutil.copy(ROOT / "scripts" / "prepush.py", r / "scripts" / "prepush.py")
    commit(r, FILES, "a test that fails only in its whole shard")
    return r


def push(repo: Path, remote: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "push", "-q", str(remote), "HEAD:refs/heads/topic"],
        cwd=repo, capture_output=True, text=True, encoding="utf-8",
    )  # fmt: skip


@pytest.mark.scenario("A commit that fails only in its whole shard is refused at push")
def test_a_commit_that_fails_only_in_its_whole_shard_is_refused_at_push(
    repo: Path, tmp_path: Path
) -> None:
    alone, out = prepush.pytest_run(repo, None, ["tests/test_b2.py"])
    assert alone == 0, out  # the test near the change passes
    sha = git(repo, "rev-parse", "HEAD")
    record = prepush.run(repo, "HEAD", groups=SHARDS)
    assert record["sha"] == sha and record["green"] is False
    assert record["shards"]["b"]["counts"] == {"failed": 1, "passed": 1}
    assert record["problems"][0].startswith("b: exit 1")
    saved = json.loads((prepush.records(repo) / f"{sha}.json").read_text(encoding="utf-8"))
    assert saved["green"] is False

    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    prepush.install(repo)
    refused = push(repo, remote)
    assert refused.returncode != 0
    assert (
        f"pre-push refused: HEAD at {sha[:12]}: b: exit 1" in refused.stderr
        and sha[:12] in refused.stderr
    )
    assert "prepush.py run" in refused.stderr

    commit(repo, {"tests/test_b2.py": "def test_b2():\n    assert True\n"}, "fixed")
    fixed = git(repo, "rev-parse", "HEAD")
    assert push(repo, remote).returncode != 0  # no record yet for the new commit
    assert prepush.run(repo, "HEAD", groups=SHARDS)["green"] is True
    allowed = push(repo, remote)
    assert allowed.returncode == 0, allowed.stderr
    assert git(remote, "rev-parse", "refs/heads/topic") == fixed


def test_a_run_is_green_only_when_every_shard_passes_and_they_add_up() -> None:
    ok = {"exit": 0, "counts": {"passed": 2}}
    assert prepush.judge(4, {"a": ok, "b": ok}) == []
    assert prepush.judge(5, {"a": ok, "b": ok}) == ["the shards passed 4 tests of the 5 collected"]
    skipped = {"exit": 0, "counts": {"passed": 2, "skipped": 1}}
    assert prepush.judge(4, {"a": ok, "b": skipped})[0].startswith("b: exit 0")
    assert prepush.judge(0, {}) == ["the shards passed 0 tests of the 0 collected"]
    assert prepush.counts("83 passed, 1138 deselected in 640.11s") == {"passed": 83}
    assert prepush.counts("1 failed, 2 errors in 1s") == {"failed": 1, "error": 2}


def test_the_hook_allows_only_a_green_record_of_the_pushed_commit(repo: Path) -> None:
    sha = git(repo, "rev-parse", "HEAD")
    line = f"refs/heads/topic {sha} refs/heads/topic {prepush.ZERO}"
    assert "no record" in prepush.check(repo, [line])[0]
    where = prepush.records(repo)
    where.mkdir(parents=True)
    other = "1" * 40
    (where / f"{sha}.json").write_text(json.dumps({"sha": other, "green": True}), "utf-8")
    assert prepush.check(repo, [line]), "a record of another commit counts for nothing"
    (where / f"{sha}.json").write_text(json.dumps({"sha": sha, "green": True}), "utf-8")
    assert prepush.check(repo, [line]) == []
    deletion = f"(delete) {prepush.ZERO} refs/heads/old {sha}"
    assert prepush.check(repo, [deletion]) == []


def test_install_leaves_a_hook_it_did_not_write_alone(repo: Path) -> None:
    hooks = repo / ".git" / "hooks"
    hooks.mkdir(exist_ok=True)
    (hooks / "pre-push").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="isn't this script's"):
        prepush.install(repo)
    assert (hooks / "pre-push").read_text(encoding="utf-8") == "#!/bin/sh\nexit 0\n"


def test_each_shard_runs_with_what_ci_sets_and_nothing_more(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The first run on this repository failed a test CI passes: the script set
    `PYTHONDONTWRITEBYTECODE`, and `test_with_graph_ignores_pycache_so_doctor_sees_a_clean_tree`
    needs the bytecode written. A shard runs with the variables CI's test step sets, and
    without `PYTHONPATH` or a `TEST_SHARD` from the caller."""
    import yaml

    ci = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    step = next(s for s in ci["jobs"]["test"]["steps"] if "TEST_SHARD" in s.get("env", {}))
    seen: dict[str, dict[str, str]] = {}

    def fake(cmd: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
        env = kw["env"]
        assert isinstance(env, dict)
        seen["env"] = env
        return subprocess.CompletedProcess(cmd, 0, "1 passed in 0.1s", "")

    monkeypatch.setenv("PYTHONPATH", "elsewhere")
    monkeypatch.delenv("PYTHONDONTWRITEBYTECODE", raising=False)
    for name in step["env"]:  # set by the caller too when this runs inside a shard, as on CI
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TEST_SHARD", "rest")
    monkeypatch.setattr(subprocess, "run", fake)
    prepush.pytest_run(tmp_path, "graph")
    added = {k for k in seen["env"] if k not in os.environ or k == "TEST_SHARD"}
    assert added == set(step["env"]) and seen["env"]["TEST_SHARD"] == "graph"
    assert "PYTHONPATH" not in seen["env"]


def test_the_run_covers_every_shard_once() -> None:
    """Each shard is in exactly one of the run's groups, so a shard added to
    tests/shards.py is run before a push too (the run is not green without it anyway:
    the passed counts would not add up to the suite)."""
    from shards import SHARDS

    flat = [s for group in prepush.GROUPS for s in group]
    assert sorted(flat) == sorted(SHARDS) and len(flat) == len(set(flat))
