"""What the gates read: the implementer's worktree, not its words; folded paths; the job's
own evidence."""

from __future__ import annotations

import json
import re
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
from experiment_graph.registry import Registry

PREREG = (
    'hypothesis = "the change lifts accuracy"\nbaseline = "default"\n'
    'metric = "accuracy"\nmin_improvement = 0.01\nhigher_is_better = true\n'
    "seeds = [3, 4, 5, 6, 7]\n"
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
    (r / "src").mkdir()
    (r / "src" / "score.py").write_text("def score(): ...\n")  # protected: must exist at base
    (r / "experiments").mkdir()
    (r / "experiments" / "verify.toml").write_text('[verify]\nprotected = ["src/score.py"]\n')
    git(r, "add", "-A")
    git(r, "commit", "-qm", "base")
    return r


def commit(repo: Path, files: dict[str, str]) -> str:
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "change")
    return git(repo, "rev-parse", "HEAD")


def _objects(repo: Path, *args: str, stdin: str = "") -> str:
    out = subprocess.run(
        ["git", "-C", str(repo), *args], input=stdin, check=True, capture_output=True,
        text=True, encoding="utf-8",
    )  # fmt: skip
    return out.stdout.strip()


def _tree_with(repo: Path, tree: str | None, parts: list[str], blob: str) -> str:
    entries = {}
    if tree:
        for line in _objects(repo, "ls-tree", "-z", tree).split("\0"):
            if line:
                meta, name = line.split("\t", 1)
                entries[name] = meta
    if len(parts) == 1:
        entries[parts[0]] = f"100644 blob {blob}"
    else:
        sub = entries.get(parts[0], "").split(" ")[-1] or None
        entries[parts[0]] = f"040000 tree {_tree_with(repo, sub, parts[1:], blob)}"
    listing = "".join(f"{meta}\t{name}\0" for name, meta in entries.items())
    return _objects(repo, "mktree", "-z", stdin=listing)


def commit_entry(repo: Path, parent: str, path: str, text: str) -> str:
    """A commit adding `path` built from Git objects, never through the file system,
    so the entry's exact name survives on Windows (which drops trailing dots and
    spaces and ignores case on disk). This is how a commit made elsewhere arrives."""
    blob = _objects(repo, "hash-object", "-w", "--stdin", stdin=text)
    tree = _tree_with(repo, f"{parent}^{{tree}}", path.split("/"), blob)
    return _objects(repo, "commit-tree", tree, "-p", parent, "-m", "change")


def test_protected_paths_ignore_case_and_unicode_form(repo: Path) -> None:
    base = git(repo, "rev-parse", "HEAD")
    nfd = unicodedata.normalize("NFD", "café.toml")
    sha = commit(repo, {"JUDGE.py": "", nfd: "", "train.py": "x = 2\n"})
    found = gates.protected_changes(repo, base, sha, ["judge.py", "café.toml"])
    assert sorted(map(gates._fold, found)) == sorted(["judge.py", gates._fold("café.toml")]), found


def link(repo: Path, path: str, target: str) -> str:
    """Commit `path` as a symlink (tree mode 120000) to `target`, through the index only:
    the same tree on every OS, including Windows, where git checks a symlink out as a
    text file holding the target."""
    blob = subprocess.run(
        ["git", "-C", str(repo), "hash-object", "-w", "--stdin"],
        input=target, check=True, capture_output=True, text=True,
    ).stdout.strip()  # fmt: skip
    git(repo, "update-index", "--add", "--cacheinfo", f"120000,{blob},{path}")
    git(repo, "commit", "-qm", f"link {path}")
    return git(repo, "rev-parse", "HEAD")


def test_every_entry_added_beside_a_listed_script_is_refused(repo: Path) -> None:
    """Steering's review of items 1-5, finding 1: any new entry in a protected script's
    directory can be imported ahead of an installed module: a module, a package, a
    suffix-less symlink or a new directory. Only data files and changes inside
    directories that already existed are allowed."""
    (repo / "src" / "old").mkdir(parents=True)
    base = commit(repo, {"src/score.py": "", "src/old/a.py": ""})
    for d in ("numpy", "newdir", "deep/pkg"):
        (repo / "src" / d).mkdir(parents=True)
    commit(
        repo,
        {
            "src/sklearn.py": "",
            "src/accel.pyx": "",
            "src/numpy/__init__.py": "",
            "src/newdir/decoder.py": "",
            "src/deep/pkg/mod.py": "",
            "src/notes.txt": "",
            "src/extra.csv": "",
            "src/old/b.py": "",
            "root.py": "",
        },
    )
    sha = link(repo, "src/json", "../elsewhere")
    found = gates.shadowing_additions(repo, base, sha, ["src/score.py", "data/"])
    assert sorted(found) == [
        "src/accel.pyx",
        "src/deep/pkg/mod.py",
        "src/json",
        "src/newdir/decoder.py",
        "src/numpy/__init__.py",
        "src/sklearn.py",
    ], found


@pytest.mark.scenario("A module that shadows an import of a command run with -m")
@pytest.mark.parametrize(
    "command", ["python -m scoring.eval --out {out}", "python -c 'import scoring.eval'"]
)
def test_a_root_module_shadows_a_protected_package_run_with_dash_m(
    repo: Path, command: str
) -> None:
    """Codex, PR 3 row 2 (2026-12-11): with only a directory protected, the folders the
    shadow check watched came from protected `.py` files alone, so none; but `python -m`
    and `-c` put the working folder (the checkout's root) first on the import path, so a
    new root `numpy.py` ran in place of numpy. The watched folders now follow Python's
    rule for each verify command: the root for `-m` and `-c`, a script's own folder."""
    settings = f'[verify]\nprotected = ["scoring/"]\neval = "{command}"\n'
    base = commit(repo, {"scoring/eval.py": "import numpy\n", "experiments/verify.toml": settings})
    assert gates.declared_protected(repo, base) == ("scoring/",)
    sha = commit(repo, {"numpy.py": "", "notes.csv": "a\n", "src/extra.py": ""})
    assert gates.shadowing_additions(repo, base, sha, ["scoring/"]) == ["numpy.py"]


def test_a_script_run_by_path_watches_its_own_folder(repo: Path) -> None:
    """`python tools/score.py` puts `tools/`, not the root, first on the import path."""
    settings = '[verify]\nprotected = ["tools/"]\neval = "python tools/score.py"\n'
    base = commit(repo, {"tools/score.py": "", "experiments/verify.toml": settings})
    sha = commit(repo, {"tools2.py": "", "numpy.py": ""})
    assert gates.shadowing_additions(repo, base, sha, ["tools/"]) == []
    sha = commit(repo, {"tools/sklearn.py": ""})
    assert gates.shadowing_additions(repo, base, sha, ["tools/"]) == ["tools/sklearn.py"]


def test_a_data_file_turned_into_a_symlink_is_refused(repo: Path) -> None:
    base = commit(repo, {"src/score.py": "", "src/table.csv": "a\n"})
    git(repo, "rm", "-q", "--cached", "src/table.csv")
    sha = link(repo, "src/table.csv", "/etc/passwd")
    assert gates.shadowing_additions(repo, base, sha, ["src/score.py"]) == ["src/table.csv"]


@pytest.mark.scenario("A symlink where protected files live")
def test_a_symlink_where_protected_files_live_is_refused(repo: Path) -> None:
    """Batch-5 item 10: a symlink beside a protected file, in a protected directory, or
    in place of a directory on a protected path is refused by its tree mode, which holds
    on Windows too; a symlink elsewhere in the repo is not the gate's business."""
    commit(repo, {"src/score.py": ""})
    link(repo, "src/helper", "../../outside")
    link(repo, "data/rows.csv", "/etc/passwd")
    link(repo, "lib", "/usr/lib")
    sha = link(repo, ".claude/skills/openspec", "../../.agents/skills/openspec")
    protected = ["src/score.py", "data/", "lib/model/weights.py"]
    assert gates.protected_symlinks(repo, sha, protected) == ["data/rows.csv", "lib", "src/helper"]


def test_a_protected_path_that_resolves_outside_the_checkout_is_refused(tmp_path: Path) -> None:
    """Batch-5 item 10: the gate resolves each protected path in its checkout. Where the
    OS can't make a symlink (Windows without the privilege), the tree-mode check above is
    what refuses it there, but this test fails rather than pass without its negative case
    (codex, PR 3 row 6: it returned and passed); CI's runners can make symlinks."""
    checkout = tmp_path / "checkout"
    (checkout / "src").mkdir(parents=True)
    (checkout / "src" / "score.py").write_text("")
    assert gates.outside_checkout(checkout, ["src/score.py", "data/"]) == []
    try:
        (checkout / "data").symlink_to(tmp_path, target_is_directory=True)
    except OSError as e:
        pytest.fail(f"can't make the symlink this test checks ({e}); run where symlinks work")
    assert gates.outside_checkout(checkout, ["src/score.py", "data/"]) == ["data/"]


class Inner:
    vendor, name, change_id = "scripted", "scripted", "c1"


def board(base: str) -> dict[str, str]:
    approval = gates.approval_record(PREREG, "r", base)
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
    worktree = Worktrees(repo, repo.parent).implementer("c1")
    head = commit(worktree, {"train.py": "x = 3\n"})
    gate = gates.ImplementerGate(
        Inner(), EDGES["implementer"], repo, registry=Registry(repo.parent / "runs.db")
    )
    inp = SimpleNamespace(artifacts=board(base))
    forged = act({"branch": "main", "sha": base})
    action, _ = gate.after(inp, RunContext("r", "implementer"), forged, {})  # type: ignore[no-untyped-call]
    handoff = json.loads(next(a["content"] for a in action["artifacts"] if a["key"] == "handoff"))
    assert handoff["sha"] == head and "refused" not in handoff, handoff
    assert [s["to"] for s in action["send"]] == ["job"]


def test_a_cancelled_implementer_hands_nothing_off(repo: Path) -> None:
    """Cancelled, the handoff wrapper returns the agent's own action unchanged."""
    base = git(repo, "rev-parse", "HEAD")
    gate = gates.ImplementerGate(
        Inner(), EDGES["implementer"], repo, registry=Registry(repo.parent / "runs.db")
    )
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
    and not on the caller's allow-list. It could call any agent, so it is refused too."""

    vendor = "sdk"

    def run(self, inp: Any, ctx: RunContext) -> Any:
        raise AssertionError("never run")


class Marked(SdkWrapper):
    offline = "scripted"  # says so itself: that proves nothing


@pytest.mark.scenario("A runner not on the offline allow-list")
def test_only_runner_classes_the_caller_allows_are_offline(tmp_path: Path) -> None:
    """Steering's review of items 1-5, finding 2: a runner that declares itself offline
    could be anything. Only upstream's ScriptedRunner, and classes the caller names in
    `offline_runners`, are offline; a runner with a `command` never is."""
    from agentgraph.runners.scripted import ScriptedRunner

    from experiment_graph.graph import LiveAgentsRefused, build
    from experiment_graph.registry import Registry

    registry = Registry(tmp_path / "runs.db")
    for refused in (SdkWrapper(), Marked()):
        with pytest.raises(LiveAgentsRefused, match="offline_runners"):
            build(lambda a, p: refused, repo=tmp_path, change="c", registry=registry)  # noqa: B023
    scripted = ScriptedRunner(lambda inp: {})
    assert len(build(lambda a, p: scripted, repo=tmp_path, change="c", registry=registry)) == 6
    nodes = build(
        lambda a, p: SdkWrapper(), repo=tmp_path, change="c", registry=registry,
        offline_runners=(SdkWrapper,),
    )  # fmt: skip
    assert len(nodes) == 6
    with pytest.raises(LiveAgentsRefused):  # a CLI stays live whatever the caller lists
        build(
            lambda a, p: LiveCli(), repo=tmp_path, change="c", registry=registry,
            offline_runners=(LiveCli,),
        )  # fmt: skip


SHA = "c" * 40


@pytest.mark.parametrize(
    "payload",
    [
        "[1, 2]",
        "{not json",
        "",
        json.dumps({"code_sha": SHA, "seeds": [3, 4, 5, 6, 7], "metrics": [1], "baseline": {}}),
        json.dumps(
            {
                "code_sha": SHA,
                "seeds": [3, 4, 5, 6, 7],
                "metrics": {"per_seed": {"3": "x", "4": None, "5": [], "6": {}, "7": 1}},
                "baseline": {"per_seed": "nope"},
            }
        ),
        json.dumps({"code_sha": SHA, "seeds": "34567"}),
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


@pytest.mark.scenario("Finite metrics whose difference overflows")
def test_finite_metrics_whose_difference_overflows_are_refused_by_name() -> None:
    """Codex, PR 5 row 4 (the kit's reader, swept to the gate's): 1e308 against -1e308
    are finite, their difference is not. The gate's reader names the overflow."""
    seeds = ["3", "4", "5", "6", "7"]
    candidate = {s: {"accuracy": 1e308 if s == "3" else 0.9} for s in seeds}
    baseline = {s: {"accuracy": -1e308 if s == "3" else 0.5} for s in seeds}
    evidence = {
        "seeds": seeds,
        "metrics": {"per_seed": candidate},
        "baseline": {"per_seed": baseline},
    }
    with pytest.raises(ValueError, match="difference overflows"):
        gates.paired_differences(evidence, gates.parse_preregistration(PREREG))


FIVE = [3, 4, 5, 6, 7]  # the fewest seeds a sign-flip test can take to p <= 0.05


def _evidence_file(root: Path, candidate: float, baseline: float, seeds: list[int] = FIVE) -> str:
    rel = f"experiments/runs/{SHA}/evidence.json"
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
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


LOSS = (
    'metric = "loss"\nmin_improvement = 0.15\nhigher_is_better = false\nseeds = [3, 4, 5, 6, 7]\n'
)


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
    text = f'metric = "loss"\nmin_improvement = 0.1\n{direction}seeds = [3, 4, 5, 6, 7]\n'
    text += "[budget]\nmax_calls = 9\n"
    with pytest.raises(ValueError, match="higher_is_better"):
        gates.parse_preregistration(text)


@pytest.mark.parametrize(
    ("said", "word"),
    [(":", "unclear"), (": pass", "unclear"), ("", "unclear"), ("  ", "unclear"),
     ("pass: fine", "pass"), ("FAIL", "fail"), ("passing", "unclear")],
)  # fmt: skip
def test_the_agent_verdict_word_never_raises(said: str, word: str) -> None:
    """Steering's review of items 1-5, finding 3: a verdict starting with ':' raised
    IndexError inside the verifier gate."""
    assert gates.agent_word(said) == word


@pytest.mark.parametrize(
    "name", ["src/score.py.", "src/score.py ", "src/score.py. .", "src/SCORE.PY."]
)
def test_a_trailing_dot_or_space_is_the_protected_name(repo: Path, name: str) -> None:
    """Steering's review of items 1-5, finding 4: Windows drops trailing dots and spaces,
    so `score.py.` is `score.py` there. The gate reads names from Git, where `score.py.`
    is its own entry, so the test builds that entry from Git objects: written through
    the file system, Windows would store it as `score.py` (CI run 48395131090)."""
    base = git(repo, "rev-parse", "HEAD")
    sha = commit_entry(repo, base, name, "x = 1\n")
    assert _objects(repo, "diff", "-z", "--name-only", base, sha).strip("\0") == name
    assert gates.protected_changes(repo, base, sha, ["src/score.py"]) == [name]


def test_every_preregistration_file_is_protected(repo: Path) -> None:
    """Steering's review of items 1-5, finding 5: the files `preregistration` names (the
    kit's is under openspec/changes/<id>/) decide the verdict, so they are protected."""
    (repo / "src").mkdir(exist_ok=True)
    (repo / "openspec" / "changes" / "c1").mkdir(parents=True)
    commit(repo, {"src/score.py": "", "openspec/changes/c1/experiment.md": "x"})
    settings = (
        '[verify]\npreregistration = ["openspec/changes/c1/experiment.md"]\n'
        'protected = ["src/score.py"]\n'
    )
    base = commit(repo, {"experiments/verify.toml": settings})
    assert gates.declared_protected(repo, base) == (
        "src/score.py",
        "openspec/changes/c1/experiment.md",
    )


def test_the_routing_config_is_protected_where_it_exists(repo: Path) -> None:
    """The routing shares decide which implementer gets the next run: a handoff can't
    change them (sweep of the routing-rewards occurrence). A project without routing
    has no routing.toml, and that is not an error."""
    assert "experiments/routing.toml" not in gates.declared_protected(repo, "HEAD")
    base = commit(repo, {"experiments/routing.toml": "[shares]\n"})
    assert gates.declared_protected(repo, base)[-1] == "experiments/routing.toml"
    sha = commit(repo, {"experiments/routing.toml": "[shares]\nme = 1.0\n"})
    protected = gates.declared_protected(repo, base)
    assert gates.protected_changes(repo, base, sha, protected) == ["experiments/routing.toml"]


@pytest.mark.parametrize("entry", ["src/missing.py", "nodata/"])
def test_a_protected_entry_missing_at_the_base_is_refused(repo: Path, entry: str) -> None:
    """Steering: a `protected` entry that doesn't exist at the approved base protects
    nothing (a typo, or `data` for `data/`), so it is refused, naming the entry."""
    (repo / "src").mkdir(exist_ok=True)
    settings = f'[verify]\nprotected = ["src/score.py", "{entry}"]\n'
    base = commit(repo, {"src/score.py": "", "experiments/verify.toml": settings})
    with pytest.raises(ValueError, match=f"{entry}.*doesn't exist at the approved base"):
        gates.declared_protected(repo, base)


def test_a_file_entry_spelled_as_a_directory_is_refused(repo: Path) -> None:
    (repo / "data").mkdir()
    settings = '[verify]\nprotected = ["data"]\n'
    base = commit(repo, {"data/rows.csv": "a\n", "experiments/verify.toml": settings})
    with pytest.raises(ValueError, match="'data' is a directory: write it as 'data/'"):
        gates.declared_protected(repo, base)


@pytest.mark.scenario("A script in a protected directory imports an unprotected module")
def test_scripts_in_a_protected_directory_are_checked_for_imports(repo: Path) -> None:
    """Codex round 3, row 2 on PR 3: only listed `.py` paths were read, so with
    `protected = ["scoring/"]` a script in it could import an unprotected module that
    the implementer edits; and `python -m` from the root resolves imports there too.
    Can't observe: imports built at run time (`importlib`, `__import__` of a string)."""
    settings = '[verify]\nprotected = ["scoring/"]\n'
    base = commit(
        repo,
        {
            "scoring/eval.py": "import helpers\nimport util\n",
            "scoring/util.py": "",
            "helpers.py": "",
            "experiments/verify.toml": settings,
        },
    )
    with pytest.raises(ValueError, match=r"scoring/eval\.py imports helpers\.py"):
        gates.declared_protected(repo, base)
    base = commit(
        repo, {"experiments/verify.toml": '[verify]\nprotected = ["scoring/", "helpers.py"]\n'}
    )
    assert gates.declared_protected(repo, base) == ("scoring/", "helpers.py")


@pytest.mark.scenario("The files the scoring commands run are protected")
@pytest.mark.parametrize(
    ("command", "names"),
    [
        ("python scoring/eval.py --seed {seed}", "scoring/eval.py"),
        ("python -m scoring.eval", "scoring/eval.py"),
    ],
    ids=["script", "module"],
)  # fmt: skip
def test_the_files_the_scoring_commands_run_must_be_protected(
    repo: Path, command: str, names: str
) -> None:
    """Codex round 3, row 3 on PR 3: any non-empty `protected` list passed, so one holding
    only `configs/eval.toml` let the implementer change the script the eval command runs.
    Can't observe: files a command reaches only through a shell script or an entry point."""
    bare = f'[verify]\neval = "{command}"\nprotected = ["configs/eval.toml"]\n'
    base = commit(
        repo, {"scoring/eval.py": "", "configs/eval.toml": "", "experiments/verify.toml": bare}
    )
    with pytest.raises(ValueError, match=f"`eval` runs {names}, which is unprotected"):
        gates.declared_protected(repo, base)
    covered = bare.replace('["configs/eval.toml"]', '["configs/eval.toml", "scoring/"]')
    base = commit(repo, {"experiments/verify.toml": covered})
    assert "scoring/" in gates.declared_protected(repo, base)


@pytest.mark.scenario("The scoring commands' package initialisers and smoke script are protected")
def test_a_module_command_s_package_initialiser_must_be_protected(repo: Path) -> None:
    """Codex, next round, row 2 on PR 3: `python -m scoring.eval` runs
    `scoring/__init__.py` before the protected scorer, and only `scoring/eval.py` was
    checked, so a changed initialiser changed the scoring unseen."""
    settings = (
        '[verify]\neval = "python -m scoring.eval"\n'
        'protected = ["scoring/eval.py", "configs/eval.toml"]\n'
    )
    files = {"scoring/__init__.py": "", "scoring/eval.py": "", "configs/eval.toml": ""}
    base = commit(repo, {**files, "experiments/verify.toml": settings})
    with pytest.raises(ValueError, match=r"`eval` runs scoring/__init__\.py, which is unprotected"):
        gates.declared_protected(repo, base)
    covered = settings.replace('"scoring/eval.py"', '"scoring/"')
    base = commit(repo, {"experiments/verify.toml": covered})
    assert "scoring/" in gates.declared_protected(repo, base)  # the control


@pytest.mark.scenario("The scoring commands' package initialisers and smoke script are protected")
def test_the_smoke_command_s_script_must_be_protected(repo: Path) -> None:
    """Row 3 on PR 3: only `eval` and `baseline` were inspected, so an unprotected
    `smoke.py` that `verify launch` runs could be replaced with anything."""
    settings = (
        '[verify]\nsmoke = "python smoke.py"\neval = "python train.py --seed {seed}"\n'
        'protected = ["train.py"]\n'
    )
    base = commit(repo, {"train.py": "", "smoke.py": "", "experiments/verify.toml": settings})
    with pytest.raises(ValueError, match=r"`smoke` runs smoke\.py, which is unprotected"):
        gates.declared_protected(repo, base)


@pytest.mark.scenario("A protected script imports an unprotected local module")
@pytest.mark.parametrize(
    ("source", "local"),
    [("from .. import helper\n", "pkg/helper.py"), ("from ..util import f\n", "pkg/util.py")],
    ids=["parent-name", "parent-module"],
)
def test_a_relative_import_resolves_from_the_script_s_package(
    repo: Path, source: str, local: str
) -> None:
    """Row 4 on PR 3: relative imports lost their depth and were looked up beside the
    script and at the root, so `from .. import helper` in pkg/scoring/eval.py never
    found pkg/helper.py, which stayed unprotected."""
    files = {
        "pkg/__init__.py": "",
        "pkg/scoring/__init__.py": "",
        "pkg/scoring/eval.py": source,
        "pkg/helper.py": "",
        "pkg/util.py": "",
    }
    settings = '[verify]\nprotected = ["pkg/scoring/", "pkg/__init__.py"]\n'
    base = commit(repo, {**files, "experiments/verify.toml": settings})
    with pytest.raises(ValueError, match=rf"imports {re.escape(local)}"):
        gates.declared_protected(repo, base)


@pytest.mark.scenario("A protected script imports an unprotected local module")
def test_a_protected_script_importing_an_unprotected_local_module_is_refused(
    repo: Path,
) -> None:
    """Steering's review of items 1-5, finding 5: scoring code that imports a local module
    nobody protected can be changed through that module."""
    (repo / "src" / "helpers").mkdir(parents=True)
    script = "import json\nimport metrics_util\nfrom helpers import scale\nfrom . import x\n"
    settings = '[verify]\nprotected = ["src/score.py"]\n'
    base = commit(
        repo,
        {
            "src/score.py": script,
            "src/metrics_util.py": "",
            "src/helpers/__init__.py": "",
            "src/helpers/scale.py": "",
            "src/x.py": "",
            "experiments/verify.toml": settings,
        },
    )
    with pytest.raises(ValueError, match=r"src/score\.py imports .*metrics_util.*unprotected"):
        gates.declared_protected(repo, base)
    settings = (
        '[verify]\nprotected = ["src/score.py", "src/metrics_util.py", "src/helpers/",'
        ' "src/x.py"]\n'
    )
    base = commit(repo, {"experiments/verify.toml": settings})
    assert "src/helpers/" in gates.declared_protected(repo, base)


@pytest.mark.scenario("Too few seeds reach the gate")
def test_too_few_seeds_make_the_gate_inconclusive_never_a_pass(tmp_path: Path) -> None:
    """Steering's batch 5, item 5: only non-zero differences count, so 5 seeds with 2 ties
    can't reach the default alpha 0.05; the judge is inconclusive, and so is the gate,
    however large the improvement. (Fewer than 5 seeds is refused when parsed.)"""
    prereg = gates.parse_preregistration(LOSS + "[budget]\nmax_calls = 9\n")
    assert prereg.alpha == 0.05
    rel = f"experiments/runs/{SHA}/evidence.json"
    (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
    tied = {"3": 0.6, "4": 0.6}  # candidate == baseline: a difference of 0
    (tmp_path / rel).write_text(
        json.dumps(
            {
                "code_sha": SHA,
                "seeds": FIVE,
                "metrics": {"per_seed": {str(s): {"loss": tied.get(str(s), 0.1)} for s in FIVE}},
                "baseline": {"per_seed": {str(s): {"loss": 0.6} for s in FIVE}},
            }
        )
    )
    out = gates.judge(tmp_path, {"code_sha": SHA, "path": rel}, prereg)
    assert out["judge"] == "inconclusive", out
    assert "insufficient seeds" in out["judge_output"], out
    assert gates.overall(["pass", "pass", out["judge"]]) == "inconclusive"
    worse = gates.judge(
        tmp_path, {"code_sha": SHA, "path": _evidence_file(tmp_path, 0.9, 0.5)}, prereg
    )
    assert worse["judge"] == "fail", worse


@pytest.mark.scenario("Evidence with seeds beyond the approved ones")
def test_a_job_with_more_seeds_than_approved_is_refused(tmp_path: Path) -> None:
    """Adding seeds to a run once its differences are known is optional stopping, which a
    pre-registration is there to rule out. Five approved seeds with two ties can't reach
    p <= 0.05; evidence that adds seeds 8 and 9, each a large improvement, would. The
    judge compares only the approved seeds: evidence whose seeds aren't exactly those
    fails it, and the gate with it. Evidence that lists the approved seeds with rows for
    8 and 9 beside them is judged on the approved seeds alone (still inconclusive), and
    the gate's check-evidence step refuses the unlisted rows, so the gate fails there."""
    from ml_checks import verify

    prereg = gates.parse_preregistration(LOSS + "[budget]\nmax_calls = 9\n")
    assert list(prereg.seeds) == FIVE
    tied = {"3": 0.6, "4": 0.6}
    more = [*FIVE, 8, 9]
    rows = {str(s): {"loss": tied.get(str(s), 0.1)} for s in more}
    base = {str(s): {"loss": 0.6} for s in more}
    rel = f"experiments/runs/{SHA}/evidence.json"
    (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)

    def judged(listed: list[int]) -> dict[str, object]:
        data = {
            "code_sha": SHA,
            "seeds": listed,
            "metrics": {"per_seed": rows},
            "baseline": {"per_seed": base},
        }
        (tmp_path / rel).write_text(json.dumps(data))
        return gates.judge(tmp_path, {"code_sha": SHA, "path": rel}, prereg)

    out = judged(more)
    assert out["judge"] == "fail", out
    assert "aren't the pre-registered [3, 4, 5, 6, 7]" in str(out["judge_output"]), out
    assert gates.overall(["pass", "pass", "pass", out["judge"]]) == "fail"
    out = judged(FIVE)
    assert out["judge"] == "inconclusive", out  # the approved seeds alone, 8 and 9 unread
    assert "insufficient seeds" in str(out["judge_output"]), out
    unlisted = verify.validate_evidence(
        {"seeds": FIVE, "metrics": {"per_seed": rows}, "baseline": {"per_seed": base}}
    )
    assert any("['8', '9'] that aren't in seeds" in u for u in unlisted), unlisted


@pytest.mark.scenario("A pre-registration with too few seeds for its alpha")
@pytest.mark.parametrize(
    ("alpha", "seeds", "ok"),
    [
        ("", FIVE, True),  # 2**-5 = 0.031 <= 0.05
        ("alpha = 0.01\n", FIVE, False),  # 0.031 > 0.01: 7 seeds needed
        ("alpha = 0.01\n", [*FIVE, 8, 9], True),  # 2**-7 = 0.0078 <= 0.01
        ("alpha = 0.001\n", [*FIVE, 8, 9], False),  # 10 needed
    ],
)
def test_the_gate_needs_enough_seeds_for_the_preregistered_alpha(
    alpha: str, seeds: list[int], ok: bool
) -> None:
    """The user's seed amendment: at least as many paired seeds as the sign-flip test
    needs to reach the pre-registered alpha, and never fewer than 5."""
    text = LOSS.replace(str(FIVE), str(seeds)) + alpha + "[budget]\nmax_calls = 9\n"
    if ok:
        assert gates.parse_preregistration(text).seeds == tuple(seeds)
    else:
        with pytest.raises(ValueError, match="can't reach alpha"):
            gates.parse_preregistration(text)


@pytest.mark.scenario("A pre-registered alpha the test cannot resolve")
@pytest.mark.parametrize(("alpha", "n"), [("1e-320", 5), ("1e-6", 20), ("1e-5", 17), ("1e-5", 16)])
def test_an_alpha_the_test_cannot_resolve_is_refused(alpha: str, n: int) -> None:
    """Codex rows 1-2 on PR 5: past 16 seeds the kit's test is Monte Carlo (smallest p
    1/20001), and a tiny alpha must be refused, not overflow."""
    seeds = list(range(n))
    text = LOSS.replace(str(FIVE), str(seeds)) + f"alpha = {alpha}\n[budget]\nmax_calls = 9\n"
    with pytest.raises(ValueError, match=r"cannot resolve|can.t reach alpha"):
        gates.parse_preregistration(text)


def test_the_gate_and_the_kit_agree_on_what_the_test_can_resolve() -> None:
    from ml_checks import stats

    assert gates.EXACT_UP_TO == stats.EXACT_UP_TO
    assert gates.PERMUTATION_RESAMPLES == stats.PERMUTATION_RESAMPLES


@pytest.mark.parametrize(
    ("alpha", "ok"),
    [("alpha = 0.01\n", True), ("alpha = 0\n", False), ("alpha = 1.5\n", False),
     ('alpha = "0.05"\n', False), ("alpha = true\n", False), ("alpha = nan\n", False)],
)  # fmt: skip
def test_alpha_comes_from_the_preregistration(alpha: str, ok: bool) -> None:
    seven = LOSS.replace(str(FIVE), str([*FIVE, 8, 9]))  # 0.01 needs 7 seeds
    text = seven + alpha + "[budget]\nmax_calls = 9\n"
    if ok:
        assert gates.parse_preregistration(text).alpha == 0.01
    else:
        with pytest.raises(ValueError, match="alpha"):
            gates.parse_preregistration(text)
