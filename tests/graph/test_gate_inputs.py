"""What the gates read: the implementer's worktree, not its words; folded paths; the job's
own evidence."""

from __future__ import annotations

import json
import subprocess
import unicodedata
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from agentgraph.core import RunContext
from agentgraph.runners.worktree import Worktrees

from experiment_graph import gates
from experiment_graph.graph import EDGES

PREREG = (
    'metric = "accuracy"\nmin_improvement = 0.01\nhigher_is_better = true\nseeds = [3, 4, 5]\n'
    "[budget]\nmax_calls = 9\n"
)


def git(repo: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    )
    return out.stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    r = tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.email", "t@example.invalid")
    git(r, "config", "user.name", "t")
    (r / "train.py").write_text("x = 1\n")
    (r / "experiments").mkdir()
    (r / "experiments" / "verify.toml").write_text('[verify]\nprotected = ["src/score.py"]\n')
    git(r, "add", "-A")
    git(r, "commit", "-qm", "base")
    return r


def commit(repo: Path, files: dict[str, str]) -> str:
    for name, text in files.items():
        (repo / name).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "change")
    return git(repo, "rev-parse", "HEAD")


def test_protected_paths_ignore_case_and_unicode_form(repo: Path) -> None:
    base = git(repo, "rev-parse", "HEAD")
    nfd = unicodedata.normalize("NFD", "café.toml")
    sha = commit(repo, {"JUDGE.py": "", nfd: "", "train.py": "x = 2\n"})
    found = gates.protected_changes(repo, base, sha, ["judge.py", "café.toml"])
    assert sorted(map(gates._fold, found)) == sorted(["judge.py", gates._fold("café.toml")]), found


def test_a_shadowing_module_or_package_beside_a_listed_script_is_found(repo: Path) -> None:
    """Only additions Python would import before an installed module: a module or a
    package in a listed script's directory; not data, and not deeper files."""
    base = git(repo, "rev-parse", "HEAD")
    assert gates.declared_protected(repo, base) == ("src/score.py",)
    (repo / "src" / "numpy").mkdir(parents=True)
    (repo / "src" / "deep" / "pkg").mkdir(parents=True)
    sha = commit(
        repo,
        {
            "src/sklearn.py": "",
            "src/numpy/__init__.py": "",
            "src/notes.txt": "",
            "src/deep/pkg/mod.py": "",
            "root.py": "",
        },
    )
    found = gates.shadowing_additions(repo, base, sha, ["src/score.py", "data/"])
    assert sorted(found) == ["src/numpy/__init__.py", "src/sklearn.py"], found


class Inner:
    vendor, name, change_id = "scripted", "scripted", "c1"


def board(base: str) -> dict[str, str]:
    approval = {"digest": gates.digest(PREREG), "base": base, "by": "human"}
    return {gates.PREREG: PREREG, gates.APPROVAL: json.dumps(approval)}


def act(handoff: dict[str, str]) -> dict[str, Any]:
    return {
        "notes": "",
        "send": [{"to": "job", "content": "go"}],
        "artifacts": [{"key": gates.HANDOFF, "content": json.dumps(handoff)}],
        "final": "",
    }


def test_the_handoff_is_the_worktree_head_not_what_the_agent_says(repo: Path) -> None:
    base = git(repo, "rev-parse", "HEAD")
    worktree = Worktrees(repo).implementer("c1")
    head = commit(worktree, {"train.py": "x = 3\n"})
    gate = gates.ImplementerGate(Inner(), EDGES["implementer"], repo)
    inp = SimpleNamespace(artifacts=board(base))
    forged = act({"branch": "main", "sha": base})
    action, _ = gate.after(inp, RunContext("r", "implementer"), forged, {})  # type: ignore[no-untyped-call]
    handoff = json.loads(next(a["content"] for a in action["artifacts"] if a["key"] == "handoff"))
    assert handoff["sha"] == head and "refused" not in handoff, handoff
    assert [s["to"] for s in action["send"]] == ["job"]


def test_a_cancelled_implementer_hands_nothing_off(repo: Path) -> None:
    """Cancelled, the handoff wrapper returns the agent's own action unchanged."""
    base = git(repo, "rev-parse", "HEAD")
    gate = gates.ImplementerGate(Inner(), EDGES["implementer"], repo)
    ctx = RunContext("r", "implementer")
    ctx.cancel.set()
    forged = act({"branch": "main", "sha": base})
    action, _ = gate.after(SimpleNamespace(artifacts=board(base)), ctx, forged, {})  # type: ignore[no-untyped-call]
    assert action["artifacts"] == [] and action["send"] == [], action


def test_the_implementer_cannot_reach_the_finisher() -> None:
    """Refusals go through the job, which is code: the implementer's only edge."""
    assert EDGES["implementer"] == ["job"]


def test_evidence_from_another_commit_is_refused() -> None:
    """Question 11: the evidence's own code_sha must be the commit the job ran."""
    job, other = "a" * 40, "b" * 40
    record = {"code_sha": job, "path": f"experiments/runs/{job}/evidence.json"}
    gates.for_job(record, {"code_sha": job})
    with pytest.raises(ValueError, match="not the job's code"):
        gates.for_job(record, {"code_sha": other})
    with pytest.raises(ValueError, match="isn't the job's"):
        gates.for_job({**record, "path": f"experiments/runs/{other}/evidence.json"}, {})


class LiveCli:
    """Stands in for HeadlessRunner: anything with a `command` starts a CLI."""

    vendor = "cli"

    def command(self, ctx: RunContext, scratch: str) -> list[str]:
        return ["agent-cli"]


@pytest.mark.scenario("Live agent CLI without the opt-in")
def test_live_agent_runners_need_the_explicit_opt_in(tmp_path: Path) -> None:
    from experiment_graph.graph import LiveAgentsRefused, build
    from experiment_graph.registry import Registry

    registry = Registry(tmp_path / "runs.db")
    with pytest.raises(LiveAgentsRefused, match="runner-containment"):
        build(lambda a, p: LiveCli(), repo=tmp_path, change="c", registry=registry)
    nodes = build(
        lambda a, p: LiveCli(), repo=tmp_path, change="c", registry=registry, live_agents=True
    )
    assert len(nodes) == 6


class SdkWrapper:
    """A runner `build` can't recognise as a CLI: no `command`, not a HeadlessRunner,
    and not marked offline. It could call any agent, so it is refused too."""

    vendor = "sdk"

    def run(self, inp: Any, ctx: RunContext) -> Any:
        raise AssertionError("never run")


class Marked(SdkWrapper):
    offline = "scripted"


@pytest.mark.scenario("A runner not marked scripted or replay")
def test_only_runners_marked_offline_are_allowed(tmp_path: Path) -> None:
    from agentgraph.runners.scripted import ScriptedRunner

    from experiment_graph.graph import LiveAgentsRefused, build
    from experiment_graph.registry import Registry

    registry = Registry(tmp_path / "runs.db")
    with pytest.raises(LiveAgentsRefused, match="offline"):
        build(lambda a, p: SdkWrapper(), repo=tmp_path, change="c", registry=registry)
    allowed: list[Any] = [Marked(), ScriptedRunner(lambda inp: {})]
    for runner in allowed:
        nodes = build(lambda a, p: runner, repo=tmp_path, change="c", registry=registry)  # noqa: B023
        assert len(nodes) == 6
    lying = LiveCli()
    lying.offline = "scripted"  # type: ignore[attr-defined]
    with pytest.raises(LiveAgentsRefused):
        build(lambda a, p: lying, repo=tmp_path, change="c", registry=registry)


SHA = "c" * 40


@pytest.mark.parametrize(
    "payload",
    [
        "[1, 2]",
        "{not json",
        "",
        json.dumps({"code_sha": SHA, "seeds": [3, 4, 5], "metrics": [1], "baseline": {}}),
        json.dumps(
            {
                "code_sha": SHA,
                "seeds": [3, 4, 5],
                "metrics": {"per_seed": {"3": "x", "4": None, "5": []}},
                "baseline": {"per_seed": "nope"},
            }
        ),
        json.dumps({"code_sha": SHA, "seeds": "345"}),
    ],
    ids=["list", "not-json", "empty", "metrics-a-list", "rows-not-objects", "seeds-a-string"],
)
def test_malformed_evidence_fails_the_judge_without_raising(tmp_path: Path, payload: str) -> None:
    rel = f"experiments/runs/{SHA}/evidence.json"
    (tmp_path / rel).parent.mkdir(parents=True)
    (tmp_path / rel).write_text(payload)
    prereg = gates.parse_preregistration(PREREG)
    out = gates.judge(tmp_path, {"code_sha": SHA, "path": rel}, prereg)
    assert out["judge"] == "fail" and out["judge_output"], out


def _evidence_file(root: Path, candidate: float, baseline: float) -> str:
    rel = f"experiments/runs/{SHA}/evidence.json"
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    seeds = [3, 4, 5]
    (root / rel).write_text(
        json.dumps(
            {
                "code_sha": SHA,
                "seeds": seeds,
                "metrics": {"per_seed": {str(s): {"loss": candidate + s / 100} for s in seeds}},
                "baseline": {"per_seed": {str(s): {"loss": baseline} for s in seeds}},
            }
        )
    )
    return rel


LOSS = 'metric = "loss"\nmin_improvement = 0.15\nhigher_is_better = false\nseeds = [3, 4, 5]\n'


@pytest.mark.scenario("A loss that got worse reaches the gate")
def test_the_gate_refuses_a_loss_that_got_worse(tmp_path: Path) -> None:
    """Batch 4/5: the gate judged mean >= min_improvement with no direction, so a loss 0.4
    higher than the baseline passed as a 0.4 gain."""
    prereg = gates.parse_preregistration(LOSS + "[budget]\nmax_calls = 9\n")
    worse = gates.judge(
        tmp_path, {"code_sha": SHA, "path": _evidence_file(tmp_path, 0.9, 0.5)}, prereg
    )
    assert worse["judge"] == "fail" and worse["mean_improvement"] < 0, worse
    better = gates.judge(
        tmp_path, {"code_sha": SHA, "path": _evidence_file(tmp_path, 0.3, 0.6)}, prereg
    )
    assert better["judge"] == "pass" and better["mean_improvement"] > 0.15, better


@pytest.mark.parametrize("direction", ["", 'higher_is_better = "yes"\n', "higher_is_better = 1\n"])
def test_a_preregistration_without_a_direction_is_refused(direction: str) -> None:
    text = f'metric = "loss"\nmin_improvement = 0.1\n{direction}seeds = [3, 4, 5]\n'
    text += "[budget]\nmax_calls = 9\n"
    with pytest.raises(ValueError, match="higher_is_better"):
        gates.parse_preregistration(text)
