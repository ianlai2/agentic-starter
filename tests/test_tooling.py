"""The scratch_repo fixture must give each test an empty git repo and an isolated HOME."""

import ast
import functools
import os
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

import governance
from paths import REPO_ROOT


def test_scratch_repo_is_isolated_empty_git_repo(scratch_repo: Path) -> None:
    out = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=scratch_repo,
        capture_output=True,
        text=True,
        check=True,
    )
    assert out.stdout == ""
    assert [p.name for p in scratch_repo.iterdir()] == [".git"]
    assert os.environ["HOME"].startswith(str(scratch_repo.parent))
    assert os.environ["XDG_CONFIG_HOME"].startswith(str(scratch_repo.parent))
    assert os.environ["OPENSPEC_TELEMETRY"] == "0"


def test_shell_scripts_keep_lf_endings() -> None:
    """Git Bash on Windows fails on CRLF; .gitattributes must pin *.sh to LF."""
    import subprocess

    from paths import REPO_ROOT

    out = subprocess.run(
        ["git", "check-attr", "eol", "scripts/adopt.sh", "scripts/install-superpowers.sh"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert out.count("eol: lf") == 2, out


def test_workflow_actions_are_pinned_by_commit_sha() -> None:
    """Review risk 25: a tag like @v4 can be moved to different code; a commit SHA can't."""
    import re

    from paths import REPO_ROOT

    unpinned = []
    for workflow in sorted((REPO_ROOT / ".github" / "workflows").glob("*.y*ml")):
        for n, line in enumerate(workflow.read_text().splitlines(), 1):
            m = re.match(r"\s*-?\s*uses:\s*(\S+)", line)
            if (
                m
                and not m.group(1).startswith("./")
                and not re.search(r"@[0-9a-f]{40}$", m.group(1))
            ):
                unpinned.append(f"{workflow.name}:{n}: {m.group(1)}")
    assert not unpinned, (
        "pin each action to a full commit SHA, with the tag in a comment, e.g. "
        "`uses: actions/checkout@<sha>  # v4.4.0`: " + ", ".join(unpinned)
    )


@pytest.mark.parametrize(
    "path", ["pkg.egg-info/PKG-INFO", "src/__pycache__/m.cpython-312.pyc", ".venv/bin/python"]
)
def test_build_outputs_are_gitignored(path: str) -> None:
    """[artifact] twice: build output (an egg-info folder) was committed once."""
    from paths import REPO_ROOT

    ignored = subprocess.run(
        ["git", "check-ignore", "-q", "--no-index", path], cwd=REPO_ROOT, check=False
    )
    assert ignored.returncode == 0, f"{path} is not gitignored: add its pattern to .gitignore"


# How CI is allowed to spend runner minutes, read from the parsed workflow: one run per ref
# (a new push cancels the old), pushes only on main, every PR push runs both OSes (no draft
# or label gate), a PR's changed files are always its whole diff against its base, only
# docs skip the code jobs, and every job has a time limit.
CI_GROUP = "${{ github.workflow }}-${{ github.ref }}"
OSES = {"ubuntu-latest", "windows-latest"}
# changed files -> whether the code jobs must run
DOCS_CASES = {
    ("README.md",): False,
    ("openspec/changes/c/notes.md", "openspec/changes/c/tasks.md"): False,
    ("openspec/changes/c/.openspec.yaml",): True,
    ("README.md", "scripts/adopt.sh"): True,
    (".agents/skills/verify-experiment/SKILL.md",): True,
    ("kits/ml/templates/experiment.md",): True,
    ("AGENTS.md",): True,
    ("graph/README.md",): True,
    (".github/pull_request_template.md",): True,
    (): True,  # an empty or failed diff counts as code
}


CODE_ONLY = "needs.changes.outputs.code == 'true'"  # the one condition a job or step may have


def _mappings(node: object, where: str = "") -> list[tuple[str, dict[str, Any]]]:
    """Every mapping in the parsed workflow, with its path (jobs, steps, ...)."""
    found: list[tuple[str, dict[str, Any]]] = []
    if isinstance(node, dict):
        found.append((where, node))
        found += [m for k, v in node.items() for m in _mappings(v, f"{where}.{k}")]
    elif isinstance(node, list):
        found += [m for i, v in enumerate(node) for m in _mappings(v, f"{where}[{i}]")]
    return found


def _strings(node: object, where: str = "") -> list[tuple[str, str]]:
    if isinstance(node, dict):
        return [s for k, v in node.items() for s in _strings(v, f"{where}.{k}")]
    if isinstance(node, list):
        return [s for i, v in enumerate(node) for s in _strings(v, f"{where}[{i}]")]
    return [(where, node)] if isinstance(node, str) else []


def _decide(step: dict[str, Any], event: str, files: tuple[str, ...], tmp: Path) -> tuple[str, str]:
    """Run the changes job's script under bash with `git` stubbed: (git's argv, code)."""
    log, out, listing = tmp / "git.log", tmp / "out", tmp / "files"
    for f in (log, out):
        f.write_text("")
    # newline="\n": on Windows write_text would end each name with \r, which no pattern
    # in the script expects.
    listing.write_text("".join(f"{f}\n" for f in files), newline="\n")
    env = {k: str(v) for k, v in (step.get("env") or {}).items() if "${{" not in str(v)}
    env.update(
        EVENT=event, ACTION="synchronize", BEFORE="before0", AFTER="after0", SHA="sha0",
        PR_BASE="base0", PR_HEAD="head0",
        GITHUB_OUTPUT=out.as_posix(), LOG=log.as_posix(), FILES=listing.as_posix(),
    )  # fmt: skip
    stub = 'git() { printf "%s\\n" "$*" >> "$LOG"; cat "$FILES"; [ -s "$FILES" ]; }\n'
    from adopt_helpers import bash  # Git Bash on Windows; a bare "bash" can be WSL's

    ran = subprocess.run(
        [bash(), "-c", stub + str(step["run"])], env={**os.environ, **env}, check=False,
        capture_output=True, text=True,
    )  # fmt: skip
    assert ran.returncode == 0, f"the decide script failed: {ran.stderr}"
    code = dict(line.split("=", 1) for line in out.read_text().split())
    return log.read_text().strip(), code.get("code", "")


# The suite runs in shards, in parallel, on both systems: the test job's matrix crosses `os`
# with `shard`, and tests/shards.py says which shard runs each test. The check lists what each
# shard runs (pytest --collect-only with TEST_SHARD set, as the job runs it), and on each
# system the union must be the whole suite. TEST_SHARD is a shard name or exactly
# `${{ matrix.shard }}`: any other form is refused, never evaluated.
SHARD_FROM_MATRIX = "${{ matrix.shard }}"
# The only arguments a CI pytest step may pass, each a whole-argument pattern with its value
# form (codex's second round, row 3: an allow-list, not a list of what narrows). Anything
# else is refused, a path, a filter, `-o`/`--override-ini`, `-p` or an unknown option alike;
# a new argument needs a form here, with the reason it can't run less than the shard.
PYTEST_ALLOWED = {
    r"-r[fEsxXpPaAwN]+": "-r with report letters attached (-rs): what the summary shows",
    r"--durations=[0-9]+": "--durations=N, value attached: prints the slowest N",
    r"-q": "-q: quieter output",
    r"-v": "-v: longer output",
}


# pytest reads arguments and plugins from these too, so a step or job that sets one passes
# them around the allow-list.
AROUND_THE_LIST = ("PYTEST_ADDOPTS", "PYTEST_PLUGINS")


def unlisted(args: list[str]) -> list[str]:
    """The arguments in `args` (pytest's, after the program) that no PYTEST_ALLOWED form
    matches whole."""
    return [a for a in args if not any(re.fullmatch(form, a) for form in PYTEST_ALLOWED)]


# Each job's limit must be at least MARGIN times its measured minutes (the highest seen per
# system), so growth shows as this rule failing, not as a cancelled run. Runs 48762984735
# (PR 3 at 51e6481), 48767720915 and 48767725175 (PRs 4 and 5): changes 0.0, openspec 0.2,
# lint 0.7, graph 10.5. The test job's shards, from the first sharded runs 48781300640,
# 48783284709 and 48785210651 (PRs 3, 4 and 5 at d77382e, dad79a2 and e81f303): the slowest
# shard on Linux took 9.2 min (graph, PR 3), on Windows 16.5 (graph, PR 5). Then run
# 48888289116 (PR 5 at 25c8b43, 168 mutants): mutants-1 took 11.5 on Linux and 27.4 on
# Windows. Then the mutants in three shards, run 48904420443 (PR 5 at 66b97ee): on Windows
# mutants-1 12.8, mutants-2 14.2, mutants-3 15.1, live 12.9, rest 15.9 and graph 16.4, the
# slowest; on Linux graph 10.3, the slowest. The test values were that run's, as steering asked
# once the mutants were split; otherwise update a value when a run takes longer. Run
# 48913580586 (PR 5 at 1937f092) took longer: the graph job 10.7, the graph shard 21.6 on
# Windows and 12.7 on Linux, the slowest of each; then run 48918771110 (at 9b5f07e) took
# 21.8 on Windows (mutants-2). Then the graph file split between graph-1 and graph-2
# (graph-shard-split): run 48988809079 (PR 5 at 1e4a109, every test job green on attempt 1)
# took 19.1 on Windows (mutants-2), the slowest, and 10.9 on Linux (mutants-3); graph-1 11.2
# and graph-2 12.1 on Windows. The test values were that run's, as for the mutants' split;
# then run 48993811380 (at 52f441a) took 21.4 on Windows (mutants-3, green), longer.
# Since steering's word of 12 Dec, the test job's time is the largest of the last three green
# runs, kept by run id below. A green run is a CI run in which every leg of the test job (each
# shard on each system) ended in success on attempt 1: a leg that failed or was re-run may
# have stopped early, so its time says nothing about the limit. Each value is the slowest
# leg's minutes on that system, from the job's start to its end. Add each new green run and
# drop the oldest; the times of the three-shard runs stay until three green runs of four
# mutant shards replace them.
TEST_RUNS: dict[str, dict[str, float]] = {
    "48918771110": {"ubuntu-latest": 12.2, "windows-latest": 21.9},  # 9b5f07e
    "48988809079": {"ubuntu-latest": 10.9, "windows-latest": 19.1},  # 1e4a109
    "48999180151": {"ubuntu-latest": 10.6, "windows-latest": 24.1},  # 77fb5b5
}


def largest(runs: dict[str, dict[str, float]]) -> dict[str, float]:
    """Per system, the largest minutes any of `runs` took: never only the latest run's."""
    systems = {system for times in runs.values() for system in times}
    return {system: max(t[system] for t in runs.values() if system in t) for system in systems}


MARGIN = 2
MEASURED: dict[str, float | dict[str, float]] = {
    "changes": 0.1,
    "openspec": 0.2,
    "lint": 0.7,
    "graph": 10.7,
    "test": largest(TEST_RUNS),
    "proofs": 1.6,  # runs 49496036765 (1.5), 49502680596 (1.6); room for a slow Mathlib cache
}


@pytest.mark.scenario("The test job's measured time is the largest of the last three green runs")
def test_the_test_jobs_time_is_the_largest_of_the_last_three_green_runs() -> None:
    """Steering, 12 Dec: one run's time set the limit, and the next run took longer (21.4
    then 24.1 minutes on Windows). The test job's measured time is the largest of the last
    three green runs, kept by run id, never the latest alone."""
    assert len(TEST_RUNS) == 3, "keep exactly the last three green runs"
    assert all(run.isdigit() for run in TEST_RUNS), list(TEST_RUNS)
    assert MEASURED["test"] == largest(TEST_RUNS)
    older, latest = {"ubuntu-latest": 12.0}, {"ubuntu-latest": 10.0}
    assert largest({"1": older, "2": latest}) == {"ubuntu-latest": 12.0}


def _pytest_steps(job: Any) -> list[tuple[list[str], dict[str, Any]]]:
    """Each pytest step of `job`: its argv (comment cut) and its env, the job's included."""
    import shlex

    steps = job.get("steps") if isinstance(job, dict) else None
    return [
        (
            shlex.split(str(s["run"]).split("#")[0]),
            {**(job.get("env") or {}), **(s.get("env") or {})},
        )
        for s in steps or []
        if isinstance(s, dict) and str(s.get("run", "")).strip().startswith("pytest")
    ]


def _collected(shard: str | None) -> frozenset[str]:
    """The test ids pytest collects with TEST_SHARD set to `shard` (None: unset)."""
    return _collected_cached(shard)


@functools.cache
def _collected_cached(shard: str | None) -> frozenset[str]:
    from paths import REPO_ROOT

    env = {k: v for k, v in os.environ.items() if k != "TEST_SHARD"}
    env.update({"TEST_SHARD": shard} if shard is not None else {})
    res = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"],
        cwd=REPO_ROOT, env=env, capture_output=True, text=True, encoding="utf-8", check=False,
    )  # fmt: skip
    assert res.returncode == 0, f"pytest could not collect shard {shard!r}:\n{res.stdout[-2000:]}"
    return frozenset(line for line in res.stdout.splitlines() if "::" in line)


def shard_gaps(
    jobs: dict[str, Any],
    listed: Any = _collected,
    whole: Any = lambda: _collected(None),
) -> list[str]:
    """What runs where: each pytest step's shards, listed, and on each system their union
    against the whole suite; a TEST_SHARD in another form, an unknown shard, or a pytest step
    that narrows the suite another way is a gap."""
    from shards import SHARDS

    gaps: list[str] = []
    ran: dict[str, set[str]] = {}
    for name, job in jobs.items():
        if not isinstance(job, dict):
            continue
        matrix = (job.get("strategy") or {}).get("matrix") or {}
        runs_on = job.get("runs-on")
        oses = matrix.get("os") if runs_on == "${{ matrix.os }}" else [runs_on]
        for argv, env in _pytest_steps(job):
            if around := sorted(k for k in env if k in AROUND_THE_LIST):
                gaps.append(
                    f"job {name}: its pytest step sets {', '.join(around)}, which passes pytest"
                    " arguments around the allow-list; put them on the pytest line, where"
                    " PYTEST_ALLOWED reads them"
                )
                continue
            raw = str(env.get("TEST_SHARD", ""))
            shards: Any = (
                matrix.get("shard") if raw == SHARD_FROM_MATRIX
                else [None] if raw == "" else [raw] if raw in SHARDS else None
            )  # fmt: skip
            if shards is None:
                gaps.append(
                    f"job {name}: a TEST_SHARD this check cannot read: {raw!r} (write a shard"
                    f" name or {SHARD_FROM_MATRIX})"
                )
                continue
            unknown = (
                [x for x in shards if x is not None and x not in SHARDS]
                if isinstance(shards, list)
                else [shards]
            )
            if unknown or not shards:
                gaps.append(f"job {name}: shards {unknown or shards} aren't in tests/shards.py")
                continue
            if extra := unlisted(argv[1:]):
                gaps.append(
                    f"job {name}: its pytest step passes {' '.join(extra)}, which the allow-list"
                    " doesn't name (PYTEST_ALLOWED in tests/test_tooling.py:"
                    f" {'; '.join(PYTEST_ALLOWED.values())}); a shard is chosen by TEST_SHARD"
                    " alone, so take it out or add its form there with why it runs the whole shard"
                )
                continue
            for system in oses if isinstance(oses, list) else []:
                for shard in shards:
                    ran.setdefault(str(system), set()).update(listed(shard) if shard else whole())
    for system in sorted(OSES):
        if missing := whole() - ran.get(system, set()):
            gaps.append(f"on {system} no job runs {len(missing)} tests, e.g. {sorted(missing)[:2]}")
    return gaps


def limit_gaps(jobs: dict[str, Any]) -> list[str]:
    """Each job's limit against MARGIN times its measured minutes, on each system it runs on."""
    gaps = []
    for name, job in jobs.items():
        limit = job.get("timeout-minutes") if isinstance(job, dict) else None
        if not isinstance(limit, int):
            continue  # reported as a missing timeout
        took = MEASURED.get(name)
        if took is None:
            gaps.append(f"job {name} has no measured time in MEASURED (tests/test_tooling.py)")
            continue
        matrix = (job.get("strategy") or {}).get("matrix") or {}
        oses = (
            matrix.get("os") if job.get("runs-on") == "${{ matrix.os }}" else [job.get("runs-on")]
        )
        for system in oses if isinstance(oses, list) else []:
            t = took.get(str(system), max(took.values())) if isinstance(took, dict) else took
            if limit < MARGIN * t:
                gaps.append(
                    f"job {name} on {system}: timeout {limit} min is under {MARGIN}x its measured"
                    f" {t} min"
                )
    return gaps


def ci_cost_gaps(ci: str, tmp: Path) -> list[str]:
    """How `ci` (the text of ci.yml) breaks the rules above."""
    import yaml

    try:
        doc = yaml.safe_load(ci)
    except yaml.YAMLError as exc:
        return [f"ci.yml doesn't parse: {exc}"]
    if not isinstance(doc, dict):
        return ["ci.yml isn't a mapping"]
    gaps = []
    raw_on = doc.get("on", doc.get(True))  # YAML 1.1 reads a bare `on` key as true
    on: dict[Any, Any] = raw_on if isinstance(raw_on, dict) else {}
    if not isinstance(on.get("push"), dict) or on["push"].get("branches") != ["main"]:
        gaps.append("push runs CI on main only")
    pr = on.get("pull_request", "missing")
    types = pr.get("types") if isinstance(pr, dict) else None
    if pr == "missing" or (types is not None and not {"opened", "synchronize"} <= set(types)):
        gaps.append("every PR push runs CI (pull_request, default types)")
    conc: dict[str, Any] = doc["concurrency"] if isinstance(doc.get("concurrency"), dict) else {}
    if conc.get("group") != CI_GROUP:
        gaps.append(f"concurrency group is {CI_GROUP}")
    if conc.get("cancel-in-progress") is not True:
        gaps.append("cancel-in-progress: true")
    jobs: dict[str, Any] = doc["jobs"] if isinstance(doc.get("jobs"), dict) else {}
    for name, job in jobs.items():
        if not isinstance(job, dict) or not isinstance(job.get("timeout-minutes"), int):
            gaps.append(f"timeout-minutes on job {name}")
    matrix = ((jobs.get("test") or {}).get("strategy") or {}).get("matrix") or {}
    if not (isinstance(matrix.get("os"), list) and set(matrix["os"]) >= OSES):
        gaps.append("the test job lists ubuntu-latest and windows-latest in its matrix")
    if isinstance(matrix, dict) and ({"exclude", "include"} & set(matrix)):
        gaps.append(
            "the test job's matrix has no exclude or include (it could drop windows-latest)"
        )
    if (jobs.get("test") or {}).get("runs-on") != "${{ matrix.os }}":
        gaps.append("the test job runs on ${{ matrix.os }}")
    gaps += shard_gaps(jobs) + limit_gaps(jobs)
    for where, node in _mappings(doc):
        if "if" in node and str(node["if"]).strip() != CODE_ONLY:
            gaps.append(f"only `{CODE_ONLY}` may skip a job or step: {where}.if")
        if node.get("continue-on-error") not in (None, False):
            gaps.append(f"no continue-on-error (a failure must fail the run): {where}")
    for where, value in _strings(doc):
        if "draft" in value or "labels" in value or "full-ci" in value:
            gaps.append(f"no draft or label gate (jobs run on every PR push): {where}")
    steps = (jobs.get("changes") or {}).get("steps") or []
    decide = next((s for s in steps if isinstance(s, dict) and s.get("id") == "decide"), None)
    if decide is None:
        return [*gaps, "the changes job has a `decide` step"]
    for event in ("pull_request", "push"):
        want = "diff --name-only " + (
            "base0...head0" if event == "pull_request" else "before0..sha0"
        )
        argv, _ = _decide(decide, event, ("x.py",), tmp)
        if argv != want:
            gaps.append(f"on {event}, changed files come from `git {want}`, not `git {argv}`")
    for files, code in DOCS_CASES.items():
        _, said = _decide(decide, "pull_request", files, tmp)
        if said != str(code).lower():
            gaps.append(f"changes {list(files)} should {'' if code else 'not '}run the code jobs")
    return gaps


def test_ci_keeps_its_cost_controls(tmp_path: Path) -> None:
    """[ci-cost] Five stacked draft PRs ran the full matrix on every push; then a draft
    gate kept Windows off PR pushes and a Linux-only fix went red on Windows. This fails
    if ci.yml drifts from the rules above."""
    from paths import REPO_ROOT

    gaps = ci_cost_gaps((REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(), tmp_path)
    assert not gaps, f"ci.yml breaks its rules: {gaps}; see the comment above CI_GROUP"


def test_the_cost_check_catches_the_old_ci(tmp_path: Path) -> None:
    """The check fails on the workflow that burned the minutes and on the draft-gated one
    that kept Windows off PR pushes (both as they were committed)."""
    burning = (
        "on:\n  push:\n    branches: [main]\n  pull_request:\n\njobs:\n"
        "  lint:\n    runs-on: ubuntu-latest\n    steps:\n      - run: ruff check .\n"
        "  test:\n    strategy:\n      matrix:\n        os: [ubuntu-latest, windows-latest]\n"
        "    runs-on: ${{ matrix.os }}\n    timeout-minutes: 30\n"
    )
    gaps = ci_cost_gaps(burning, tmp_path)
    assert "cancel-in-progress: true" in gaps
    assert "timeout-minutes on job lint" in gaps
    assert "timeout-minutes on job test" not in gaps
    gated = ci_cost_gaps((Path(__file__).parent / "fixtures" / "ci_draft_gated.yml").read_text(),
                         tmp_path)  # fmt: skip
    assert "the test job lists ubuntu-latest and windows-latest in its matrix" in gated
    assert any(g.startswith("no draft or label gate") for g in gated), gated
    assert any(g.startswith("on pull_request, changed files come from") for g in gated), gated
    assert "changes ['openspec/changes/c/.openspec.yaml'] should run the code jobs" in gated


WINDOWS_DROPPED = {
    "test-job-if-false": (
        "  test:\n    needs: changes\n    if: needs.changes.outputs.code == 'true'\n",
        "  test:\n    needs: changes\n    if: false\n",
        "only `needs.changes.outputs.code == 'true'` may skip a job or step: .jobs.test.if",
    ),
    "matrix-exclude-windows": (
        "        os: [ubuntu-latest, windows-latest]\n",
        "        os: [ubuntu-latest, windows-latest]\n        exclude:\n"
        "          - os: windows-latest\n",
        "the test job's matrix has no exclude or include (it could drop windows-latest)",
    ),
    "pytest-step-if-false": (
        "      - name: pytest (one shard on each system; a skipped test fails the run)\n",
        "      - name: pytest (one shard on each system; a skipped test fails the run)\n"
        "        if: ${{ false }}\n",
        "only `needs.changes.outputs.code == 'true'` may skip a job or step:"
        " .jobs.test.steps[5].if",
    ),
    "continue-on-error": (
        "    timeout-minutes: 49\n",
        "    timeout-minutes: 49\n    continue-on-error: true\n",
        "no continue-on-error (a failure must fail the run): .jobs.test",
    ),
    "runs-on-ubuntu": (
        "    runs-on: ${{ matrix.os }}\n    # Run whole",
        "    runs-on: ubuntu-latest\n    # Run whole",
        "the test job runs on ${{ matrix.os }}",
    ),
}


MATRIX = (
    "        shard: [graph-1, graph-2, live, rest, mutants-1, mutants-2, mutants-3, mutants-4]\n"
)
SHARDS_BROKEN = {
    "a-shard-dropped": (
        MATRIX,
        MATRIX.replace(", mutants-4]", "]"),
        "on windows-latest no job runs",
    ),
    "a-shard-written-inline": (
        "          TEST_SHARD: ${{ matrix.shard }}\n",
        "          TEST_SHARD: graph-and-live\n",
        "job test: a TEST_SHARD this check cannot read: 'graph-and-live'",
    ),
    "a-shard-by-expression": (
        "          TEST_SHARD: ${{ matrix.shard }}\n",
        "          TEST_SHARD: ${{ matrix.os == 'windows-latest' && 'graph-1' || matrix.shard }}\n",
        "job test: a TEST_SHARD this check cannot read",
    ),
    "an-unknown-shard": (
        MATRIX,
        MATRIX.replace("mutants-4]", "mutants-4, extra]"),
        "job test: shards ['extra'] aren't in tests/shards.py",
    ),
    "a-filter-beside-the-shard": (
        "        run: pytest -rs --durations=30  # ",
        "        run: pytest -rs --durations=30 -k graph  # ",
        "job test: its pytest step passes -k graph, which the allow-list doesn't name",
    ),
    "a-filter-attached-to-its-flag": (
        "        run: pytest -rs --durations=30  # ",
        "        run: pytest -rs --durations=30 -kgraph  # ",
        "job test: its pytest step passes -kgraph, which the allow-list doesn't name",
    ),
    "an-ini-override-that-collects-only": (
        "        run: pytest -rs --durations=30  # ",
        "        run: pytest -rs --durations=30 -o addopts=--collect-only  # ",
        "job test: its pytest step passes -o addopts=--collect-only, which the allow-list",
    ),
    "an-ini-override-by-its-long-name": (
        "        run: pytest -rs --durations=30  # ",
        "        run: pytest -rs --durations=30 --override-ini=addopts=-x  # ",
        "job test: its pytest step passes --override-ini=addopts=-x, which the allow-list",
    ),
    "an-unknown-long-option": (
        "        run: pytest -rs --durations=30  # ",
        "        run: pytest -rs --durations=30 --frobnicate  # ",
        "job test: its pytest step passes --frobnicate, which the allow-list doesn't name",
    ),
    "a-plugin-loaded-by-p": (
        "        run: pytest -rs --durations=30  # ",
        "        run: pytest -rs --durations=30 -p myplugin  # ",
        "job test: its pytest step passes -p myplugin, which the allow-list doesn't name",
    ),
    "addopts-in-the-env": (
        '          FAIL_ON_SKIP: "1"\n',
        '          FAIL_ON_SKIP: "1"\n          PYTEST_ADDOPTS: -x\n',
        "job test: its pytest step sets PYTEST_ADDOPTS",
    ),
    "the-test-limit-under-twice-its-time": (
        "    timeout-minutes: 49\n",
        "    timeout-minutes: 48\n",
        "job test on windows-latest: timeout 48 min is under 2x its measured 24.1 min",
    ),
    "the-graph-limit-under-twice-its-time": (
        "    timeout-minutes: 22\n",
        "    timeout-minutes: 19\n",
        "job graph on ubuntu-latest: timeout 19 min is under 2x its measured 10.7 min",
    ),
}


@pytest.mark.scenario("A pytest step passes only the arguments the allow-list names")
def test_a_pytest_step_passes_only_listed_arguments() -> None:
    """Codex, second round on 661709c..25c8b43, row 3 (the owner's decision, 2026-12-11):
    the deny-list missed `-o addopts=--collect-only`, `--override-ini`, an unknown long
    option and a `-p` plugin, any of which can run less than the shard. Every argument of a
    pytest step must now be one `PYTEST_ALLOWED` names, in its allowed form; anything else
    is refused, and the message names the forms."""
    for argv in (
        ["-o", "addopts=--collect-only"], ["-oaddopts=-x"], ["--override-ini=addopts=-x"],
        ["--override-ini", "addopts=-x"], ["-kgraph"], ["-k", "graph"], ["-mslow"], ["-qx"],
        ["-x"], ["--exitfirst"], ["--last-failed"], ["--lf"], ["--maxfail=1"],
        ["--deselect=t.py"], ["--co"], ["--frobnicate"], ["--durations-min=1"],
        ["-p", "myplugin"], ["-pmyplugin"], ["-p", "no:cacheprovider"], ["tests/graph"],
        ["-q", "t.py::f"], ["--durations", "30"], ["--durations=x"], ["-r"], ["-rk"],
    ):  # fmt: skip
        assert unlisted(argv), argv
    for argv in (["-rs"], ["-rsx"], ["-rfE"], ["--durations=30"], ["-q"], ["-v"], []):
        assert unlisted(argv) == [], argv
    import yaml

    from paths import REPO_ROOT

    jobs = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text())["jobs"]
    steps = [argv for job in jobs.values() for argv, _ in _pytest_steps(job)]
    assert steps, "ci.yml has no pytest step: this test checks nothing"
    for argv in steps:
        assert unlisted(argv[1:]) == [], argv


@pytest.mark.parametrize("case", list(SHARDS_BROKEN), ids=list(SHARDS_BROKEN))
def test_each_shard_and_limit_rule_fails_on_its_mutant(tmp_path: Path, case: str) -> None:
    """[ci-limit] The Windows leg ran into its 52 minutes on PRs 4 and 5 (runs 48767720915
    and 48767725175, cancelled in tests/test_mutants.py), warned of at 39 minutes. The suite
    now runs in shards; no shard may drop a test or be chosen another way, and no limit may
    sit under twice its measured time."""
    from paths import REPO_ROOT

    real = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text()
    find, replace, gap = SHARDS_BROKEN[case]
    assert real.count(find) == 1, f"ci.yml changed: this case no longer applies ({case})"
    assert ci_cost_gaps(real, tmp_path) == []
    gaps = ci_cost_gaps(real.replace(find, replace), tmp_path)
    assert any(g.startswith(gap) for g in gaps), gaps


def test_the_shards_split_the_suite_and_a_missing_test_is_seen() -> None:
    """Every test is in exactly one shard, no shard is empty, and the check fails when a
    shard's listing leaves a test out (a stand-in listing)."""
    import yaml
    from shards import SHARDS

    from paths import REPO_ROOT

    whole = _collected(None)
    each = {s: _collected(s) for s in SHARDS}
    assert all(each.values()), {s: len(t) for s, t in each.items()}
    assert sum(len(t) for t in each.values()) == len(whole) == len(set().union(*each.values()))
    jobs = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text())["jobs"]
    one = sorted(each["mutants-2"])[0]
    short = lambda s: _collected(s) - {one}  # noqa: E731
    assert "on windows-latest no job runs 1 tests" in " ".join(shard_gaps(jobs, short))


@pytest.mark.scenario("The graph tests are dealt between two shards")
def test_the_graph_tests_are_dealt_between_two_shards() -> None:
    """Steering's item 2 (2026-12-12): the graph file's tests are dealt between `graph-1`
    and `graph-2` by the Windows seconds `tests/graph_seconds.json` measured, longest first
    to the shard with the least so far; together they run each of the file's tests once,
    neither is empty, and their loads differ by at most the longest test's time (a test the
    file doesn't time counts at the shortest it gives). Every timed test is still collected,
    so a renamed test can't leave its time behind unseen."""
    from shards import GRAPH_FILE, GRAPH_SHARDS, graph_measured

    seconds = graph_measured()
    assert seconds, "tests/graph_seconds.json times no test"
    fallback = min(seconds.values())
    whole = {t for t in _collected(None) if t.startswith(GRAPH_FILE + "::")}
    each = {s: _collected(s) for s in GRAPH_SHARDS}
    assert all(each.values()), {s: len(t) for s, t in each.items()}
    assert set().union(*each.values()) == whole, "the graph shards don't run the graph file"
    assert sum(len(t) for t in each.values()) == len(whole), "a graph test in two shards"

    def took(test: str) -> float:
        return seconds.get(test.split("::", 1)[1], fallback)

    load = {s: sum(took(t) for t in tests) for s, tests in each.items()}
    assert max(load.values()) - min(load.values()) <= max(took(t) for t in whole), load
    timed = {t.split("::", 1)[1] for t in whole}
    assert set(seconds) <= timed, sorted(set(seconds) - timed)


def test_the_graph_seconds_come_from_a_runs_log() -> None:
    """`python tests/shards.py --graph LOG` reads the `--durations` lines of a graph shard's
    log (with the runner's timestamps or without): each graph test's call, by its id in the
    file; set-up and tear-down lines, other files' tests and lines that aren't a time are
    skipped."""
    from shards import graph_seconds_from_log

    log = "\n".join([
        "2026-12-12T03:26:48.9578779Z 58.10s call     tests/graph/test_experiment_graph.py::test_a",
        "49.19s call     tests/graph/test_experiment_graph.py::test_b[second-verify-refused]",
        "2026-12-12T03:26:48.9Z 30.51s call     tests/graph/test_experiment_graph.py::test_c[x, y]",
        "12.00s setup    tests/graph/test_experiment_graph.py::test_a",
        "9.00s call     tests/graph/test_live_run.py::test_d",
        "============== 104 passed, 1287 deselected in 997.45s (0:16:37) ===============",
        "6.25s call     tests\\graph\\test_experiment_graph.py::test_e",
    ])  # fmt: skip
    assert graph_seconds_from_log(log) == {
        "test_a": 58.1, "test_b[second-verify-refused]": 49.19, "test_c[x, y]": 30.51,
        "test_e": 6.25,
    }  # fmt: skip
    assert graph_seconds_from_log("no times here\n") == {}


def test_the_long_mutant_runs_come_first_in_their_shard() -> None:
    """The mutants are dealt by measured time (steering, 2026-12-11): every mutant of one
    target test is in one shard, whose baseline runs that test once; each shard runs its
    groups longest first; and no shard's load is ahead of another's by more than one group,
    at the Windows seconds `tests/mutant_seconds.json` measured."""
    import statistics
    import tomllib

    from shards import MUTANT_SHARDS, measured

    from paths import REPO_ROOT

    mutants = tomllib.loads((REPO_ROOT / "tests" / "mutants.toml").read_text(encoding="utf-8"))
    target = {m["name"]: m["test"] for m in mutants["mutant"]}
    seconds = measured()
    fallback = statistics.median(seconds.values())
    where: dict[str, str] = {}
    load = dict.fromkeys(MUTANT_SHARDS, 0.0)
    biggest = 0.0
    for shard in MUTANT_SHARDS:
        res = subprocess.run(
            [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"],
            cwd=REPO_ROOT, env={**os.environ, "TEST_SHARD": shard}, capture_output=True,
            text=True, encoding="utf-8", check=False,
        )  # fmt: skip
        assert res.returncode == 0, (shard, "collects nothing or fails", res.stdout[-500:])
        order = [
            line.split("[", 1)[1][:-1]
            for line in res.stdout.splitlines()
            if line.startswith("tests/test_mutants.py::test_mutant_is_caught[")
        ]
        tests = [target[n] for n in order]
        groups = list(dict.fromkeys(tests))
        assert order and tests == sorted(tests, key=groups.index), (shard, "a group split")
        cost = [(tests.count(t) + 1) * seconds.get(t, fallback) for t in groups]
        assert cost == sorted(cost, reverse=True), (shard, cost)
        for t in groups:
            assert where.setdefault(t, shard) == shard, (t, "in two shards")
        load[shard] = sum(cost)
        biggest = max(biggest, *cost)
    assert len(where) == len(set(target.values()))
    assert max(load.values()) - min(load.values()) <= biggest, load


def test_the_measured_times_come_from_a_runs_log() -> None:
    """`python tests/shards.py LOG` reads the lines the mutant shards print (with the
    runner's timestamps or without), each target's longest mutant call (a line with a call
    column gives the call, not the whole, which for a shard's first mutant includes the
    harness's set-up); a mutant it doesn't time is left out, and a line that isn't a time
    is skipped."""
    from shards import seconds_from_log

    mutants = [
        {"name": "a", "test": "t::one"},
        {"name": "b (x)", "test": "t::one"},
        {"name": "c", "test": "t::two"},
        {"name": "d", "test": "t::three"},
    ]
    log = (
        "2026-12-11T22:49:33.9054557Z slowest mutant: b (x) (9.5 s); 3 mutants\n"
        "2026-12-11T22:49:33.9054557Z    9.5 s  b (x)\n"
        "   2.0 s  a\n"
        "  12.0 s  c\n"
        "2026-12-12T01:00:00.0000000Z  700.0 s  call    4.0 s  d\n"
        "collected 3 items\n"
    )
    assert seconds_from_log(log, mutants) == {"t::one": 9.5, "t::two": 12.0, "t::three": 4.0}


def test_an_unknown_shard_is_refused() -> None:
    from paths import REPO_ROOT

    res = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"],
        cwd=REPO_ROOT, env={**os.environ, "TEST_SHARD": "nosuch"}, capture_output=True,
        text=True, encoding="utf-8", check=False,
    )  # fmt: skip
    assert res.returncode == 4 and "TEST_SHARD 'nosuch'" in res.stdout + res.stderr


@pytest.mark.parametrize("case", list(WINDOWS_DROPPED), ids=list(WINDOWS_DROPPED))
def test_the_ci_rules_catch_a_test_job_that_skips_windows(tmp_path: Path, case: str) -> None:
    """Codex round 2: `if: false` on the test job, or a matrix `exclude` that drops
    Windows, kept every rule above green. Limit: the rules read ci.yml as written; a
    required-check setting on GitHub, or a reusable workflow it calls, isn't seen."""
    from paths import REPO_ROOT

    real = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text()
    find, replace, gap = WINDOWS_DROPPED[case]
    assert real.count(find) == 1, f"ci.yml changed: this case no longer applies ({case})"
    gaps = ci_cost_gaps(real.replace(find, replace), tmp_path)
    assert gap in gaps, gaps


def bare_bash_calls(source: str) -> list[int]:
    """Lines that start a process as `["bash", ...]`. On Windows a bare "bash" is found
    by CreateProcess's own search, System32 first, so it can start WSL's bash instead
    of Git Bash; tests use `adopt_helpers.bash()`, the full path."""
    import ast

    return sorted(
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.List)
        and node.elts
        and isinstance(node.elts[0], ast.Constant)
        and node.elts[0].value == "bash"
    )


def test_tests_start_bash_by_its_full_path() -> None:
    """[platform] The CI guard test ran `["bash", "-c", ...]` and failed only on Windows
    (run 48403554493). This fails on any test that starts bash by its bare name."""
    from paths import REPO_ROOT

    found = [
        f"{path.relative_to(REPO_ROOT).as_posix()}:{line}"
        for path in sorted((REPO_ROOT / "tests").rglob("*.py"))
        for line in bare_bash_calls(path.read_text(encoding="utf-8"))
    ]
    assert not found, f"bash started by bare name at {found}: use adopt_helpers.bash()"


def test_the_bash_rule_catches_the_windows_mistake() -> None:
    """The call as it was committed."""
    past = (
        "subprocess.run(\n"
        '    ["bash", "-c", stub + str(step["run"])], env={**os.environ, **env}, check=True,\n'
        "    capture_output=True,\n"
        ")\n"
    )
    assert bare_bash_calls(past) == [2]


HEX_ONLY = re.compile(r"[0-9a-fA-F]+")


def hex_absence_checks(source: str) -> list[int]:
    """Lines that assert a string of fewer than 40 hex digits is absent: text that names a
    commit holds 40 hex digits that change with every run, so such a string turns up in it
    now and then and the test fails at random. Assert on a word with a letter past `f`."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Compare) or not isinstance(node.left, ast.Constant):
            continue
        left = node.left.value
        if (
            isinstance(left, str)
            and len(left) < 40
            and HEX_ONLY.fullmatch(left)
            and any(isinstance(op, ast.NotIn) for op in node.ops)
        ):
            found.append(node.lineno)
    return found


def test_no_test_asserts_a_short_hex_string_is_absent() -> None:
    """[nondeterminism] `assert "caf" not in shown` failed in CI on both systems (run
    48906545755): each run's commit ids held `caf`. This fails on any such check."""
    from paths import REPO_ROOT

    found = [
        f"{path.relative_to(REPO_ROOT).as_posix()}:{line}"
        for path in sorted((REPO_ROOT / "tests").rglob("*.py"))
        for line in hex_absence_checks(path.read_text(encoding="utf-8"))
    ]
    assert not found, (
        f"a short hex string asserted absent at {found}: commit ids in the text can hold it;"
        " assert on a word with a letter past `f`"
    )


def test_the_hex_absence_rule_catches_the_ci_mistake() -> None:
    """The check as it was committed, and one the rule must leave alone."""
    assert hex_absence_checks('assert "caf" not in shown, shown\n') == [1]
    assert hex_absence_checks('assert "quixotic" not in shown, shown\n') == []


DOTGIT_WRITE = re.compile(r"""["']\.git["']\)\.write_(?:text|bytes)\(""")
NEW_FILE = "# a new file, not one git made"


def dotgit_overwrites(source: str) -> list[int]:
    """Lines that write over a `.git` file in place: Git for Windows creates `.git` hidden,
    and Windows refuses to open a hidden file for writing. Delete it first (the line
    before unlinks it), or mark a file the test itself creates with NEW_FILE."""
    lines = source.splitlines()
    return [
        i
        for i, line in enumerate(lines, 1)
        if DOTGIT_WRITE.search(line)
        and NEW_FILE not in line
        and not (i > 1 and '.git").unlink()' in lines[i - 2])
    ]


def test_tests_never_write_over_a_dotgit_in_place() -> None:
    """[platform] The tampered-`.git` test wrote over the worktree's `.git` and failed only
    on Windows (run 48641385042): the write was refused, so nothing was tested."""
    from paths import REPO_ROOT

    found = [
        f"{path.relative_to(REPO_ROOT).as_posix()}:{line}"
        for path in sorted((REPO_ROOT / "tests").rglob("*.py"))
        for line in dotgit_overwrites(path.read_text(encoding="utf-8"))
    ]
    assert not found, f".git written over in place at {found}: unlink it first"


def test_the_dotgit_rule_catches_the_windows_mistake() -> None:
    """The writes as they were committed, and the fix."""
    git = '(workdir / ".git")'  # split, so this file doesn't match its own rule
    past = f"def _no_gitdir(workdir, tmp):\n    {git}.write_text('not a pointer')\n"
    assert dotgit_overwrites(past) == [2]
    fixed = f"    {git}.unlink()\n    {git}.write_text(text)\n"
    assert dotgit_overwrites(fixed) == []


GIT_HEAD_NAMES = {"HEAD", "FETCH_HEAD", "ORIG_HEAD", "MERGE_HEAD", "CHERRY_PICK_HEAD"}
BRANCH_FLAGS = {"-b", "-B", "-c", "-C", "--orphan", "branch"}


def head_named_branches(source: str) -> list[int]:
    """Lines where a test names a git branch HEAD in any case (`-b head`): on Windows, whose
    file system ignores case, git reads the branch `head` as `HEAD`, so a checkout or merge of
    it does nothing and the test checks nothing."""
    import ast
    import itertools

    found = []
    for node in ast.walk(ast.parse(source)):
        items: list[ast.expr]
        if isinstance(node, ast.Call):
            items = list(node.args)
        elif isinstance(node, ast.List | ast.Tuple):
            items = node.elts
        else:
            continue
        words = [i.value if isinstance(i, ast.Constant) else None for i in items]
        for flag, name in itertools.pairwise(words):
            if flag in BRANCH_FLAGS and isinstance(name, str) and name.upper() in GIT_HEAD_NAMES:
                found.append(node.lineno)
    return sorted(set(found))


def test_tests_never_name_a_branch_head() -> None:
    """[platform] The merge-checkout test named its branch `head` and failed only on Windows
    (run 48993811380): `checkout head` and `merge head` read `HEAD` there, so its first half
    passed checking nothing and its second failed."""
    from paths import REPO_ROOT

    found = [
        f"{path.relative_to(REPO_ROOT).as_posix()}:{line}"
        for path in sorted((REPO_ROOT / "tests").rglob("*.py"))
        for line in head_named_branches(path.read_text(encoding="utf-8"))
    ]
    assert not found, f"a git branch named HEAD in some case at {found}: name it otherwise"


def test_the_head_branch_rule_catches_the_windows_mistake() -> None:
    """The line as it was committed, the same name in a list, and the fix."""
    flag = '"-b"'  # split, so this file doesn't match its own rule
    past = f'_git(root, "checkout", "-q", {flag}, "he" "ad")\n'
    assert head_named_branches(past.replace('"he" "ad"', '"head"')) == [1]
    assert head_named_branches('run(["git", "switch", "-c", "Head"])\n') == [1]
    assert head_named_branches(f'_git(root, "checkout", "-q", {flag}, "pr")\n') == []


PRODUCT_DIRS = ("kits", "scripts", "experiment_graph")


def locale_decoded_calls(source: str) -> list[int]:
    """Lines of calls that decode a child's output as text without naming an encoding
    (`text=True` or `universal_newlines=True` alone): Python then uses the locale's
    codepage, cp1252 on Windows, and UTF-8 output crashes the read."""
    import ast

    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        names = {k.arg: k.value for k in node.keywords if k.arg}
        texty = any(
            isinstance(value, ast.Constant) and value.value is True
            for value in (names.get("text"), names.get("universal_newlines"))
        )
        if texty and "encoding" not in names:
            found.append(node.lineno)
    return found


def test_product_code_names_the_encoding_of_child_output() -> None:
    """[platform] check-evidence read `git show` in the locale's codepage and crashed on
    Windows on a pre-registration with a dash in it (toy run 48534255030). Product code
    decodes a child's output with an explicit encoding."""
    from paths import REPO_ROOT

    found = [
        f"{path.relative_to(REPO_ROOT).as_posix()}:{line}"
        for top in PRODUCT_DIRS
        if (REPO_ROOT / top).is_dir()
        for path in sorted((REPO_ROOT / top).rglob("*.py"))
        for line in locale_decoded_calls(path.read_text(encoding="utf-8"))
    ]
    assert not found, f"output decoded in the locale's codepage at {found}: pass encoding="


def test_the_encoding_rule_catches_the_windows_mistake() -> None:
    """The call as it was committed."""
    past = (
        "def _git(root, *args):\n"
        '    result = subprocess.run(["git", *args], cwd=root, capture_output=True,'
        " text=True, check=False)\n"
    )
    assert locale_decoded_calls(past) == [2]
    fixed = past.replace("text=True", 'encoding="utf-8"')
    assert locale_decoded_calls(fixed) == []


def test_vendored_graph_is_checked_by_its_own_tools() -> None:
    """graph/ keeps upstream's lint and types; template tools skip it, CI runs its own."""
    import tomllib

    from paths import REPO_ROOT

    project = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text())
    # Anchored: a bare "graph" would also skip tests/graph/.
    assert "./graph" in project["tool"]["ruff"]["extend-exclude"]
    assert any("graph" in e for e in project["tool"]["mypy"]["exclude"])
    ci = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "graph/scripts/check.sh" in ci


def test_template_lint_covers_tests_graph_but_not_vendored_graph() -> None:
    import shutil

    ruff = shutil.which("ruff") or str(Path(sys.executable).parent / "ruff")
    listed = subprocess.run(
        [ruff, "check", "--show-files", "."], cwd=REPO_ROOT, capture_output=True, text=True
    ).stdout
    files = {Path(line.strip()).resolve() for line in listed.splitlines() if line.strip()}
    tests_graph = (REPO_ROOT / "tests" / "graph").resolve()
    vendored = (REPO_ROOT / "graph").resolve()
    assert any(f.is_relative_to(tests_graph) for f in files), "tests/graph/ is not linted"
    assert not any(f.is_relative_to(vendored) for f in files), "vendored graph/ is linted"


# Calls that sleep or read the wall clock. A test that uses one waits for time instead of
# for a state, and passes or fails with the machine's speed (a flaky test).
CLOCK_CALLS = {
    ("time", "sleep"), ("asyncio", "sleep"), ("time", "time"), ("time", "time_ns"),
    ("time", "monotonic"), ("time", "monotonic_ns"), ("time", "perf_counter"),
    ("datetime", "now"), ("datetime", "utcnow"), ("datetime", "today"), ("date", "today"),
}  # fmt: skip
WAITS = "tests/waits.py"  # the one module allowed to sleep: it waits for a named state


def clock_calls(source: str) -> list[str]:
    """`line: module.name` for each sleep or clock read in `source`, however imported."""
    import ast

    tree = ast.parse(source)
    aliases: dict[str, tuple[str, str]] = {}  # `from time import sleep as nap`
    modules: dict[str, str] = {}  # `import time as t`
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            for a in node.names:
                aliases[a.asname or a.name] = (node.module.split(".")[-1], a.name)
        elif isinstance(node, ast.Import):
            for a in node.names:
                modules[a.asname or a.name] = a.name.split(".")[-1]
    found: list[tuple[int, int, str]] = []
    for node in ast.walk(tree):
        # A wait whose result is thrown away, with a timeout, is a sleep: `Event().wait(2)`.
        call = (
            node.value.value
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Await)
            else getattr(node, "value", None)
            if isinstance(node, ast.Expr)
            else None
        )
        if (
            isinstance(call, ast.Call)
            and isinstance(call.func, ast.Attribute)
            and call.func.attr == "wait"
            and (call.args or any(k.arg == "timeout" for k in call.keywords))
        ):
            found.append((call.lineno, call.col_offset, "a discarded wait with a timeout"))
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        if isinstance(f, ast.Attribute):
            owner = f.value
            name = owner.attr if isinstance(owner, ast.Attribute) else getattr(owner, "id", "")
            name = modules.get(name, name)
            pair = (aliases.get(name, ("", name))[1], f.attr)
        elif isinstance(f, ast.Name) and f.id in aliases:
            pair = aliases[f.id]
        else:
            continue
        if pair in CLOCK_CALLS:
            found.append((node.lineno, node.col_offset, ".".join(pair)))
    return [f"{line}: {name}" for line, _, name in sorted(found)]


def test_tests_never_sleep_or_read_the_clock() -> None:
    """[nondeterminism] Three graph tests waited `asyncio.sleep(2.0)` and then cancelled,
    so on a slow machine they could pass without the gate ever running. A test waits on a
    state through tests/waits.py, or bounds a subprocess with its own timeout and keeps
    what the wait returns. Can't observe: helpers outside `tests/`, or code a child runs."""
    from paths import REPO_ROOT

    found = []
    for path in sorted((REPO_ROOT / "tests").rglob("*.py")):
        rel = path.relative_to(REPO_ROOT).as_posix()
        if rel != WAITS:
            found += [f"{rel}:{hit}" for hit in clock_calls(path.read_text(encoding="utf-8"))]
    assert not found, (
        f"tests sleep or read the clock: {found}; wait for a state with waits.until or "
        "waits.until_sync, or give the subprocess a timeout"
    )


def test_the_clock_rule_catches_the_old_sleeps() -> None:
    """The rule fails on the three waits it replaced, and on the other spellings."""
    old = (
        "import asyncio, time\nfrom time import monotonic as now\nimport datetime\n"
        "async def cancel_later(orc, run_id):\n    await asyncio.sleep(2.0)\n"
        "x = time.monotonic(); y = now(); z = datetime.datetime.now()\n"
    )
    assert clock_calls(old) == [
        "5: asyncio.sleep", "6: time.monotonic", "6: time.monotonic", "6: datetime.now"
    ]  # fmt: skip
    assert clock_calls("print('time.sleep(60)')\n") == []  # text a child runs is not a wait


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("import time as t\nt.sleep(2)\n", ["2: time.sleep"]),
        ("import datetime as dt\nx = dt.datetime.now()\n", ["2: datetime.now"]),
        ("import threading\nthreading.Event().wait(2)\n", ["2: a discarded wait with a timeout"]),
        ("async def f(e):\n    await e.wait(timeout=1)\n", ["2: a discarded wait with a timeout"]),
    ],
    ids=["module-alias", "module-alias-datetime", "event-wait", "awaited-wait"],
)
def test_the_clock_rule_catches_aliases_and_timed_waits(source: str, expected: list[str]) -> None:
    """Codex round 3, row 7 on PR 3 (open since round 2): `import time as t; t.sleep(2)`
    and a discarded `Event().wait(n)` slept unseen. Can't observe: sleeps inside helpers
    outside `tests/` that a test calls, or a wait whose result is kept but ignored."""
    assert clock_calls(source) == expected


def test_a_bounded_wait_for_a_state_is_not_a_sleep() -> None:
    """Control: waiting on a state, with a bound, keeps its result and is allowed."""
    ok = "async def f(orc, r):\n    row = await orc.wait(r, timeout=5)\n    return row\n"
    assert clock_calls(ok) == []


def stray_changes(changes: Path) -> list[str]:
    """Folders under `openspec/changes/` that aren't a whole change in progress: no
    `proposal.md`, or the same change also archived. Restacking a commit that adds files to
    a change onto a branch where that change is archived recreates its folder with only
    those files, which `openspec validate --all` refuses ("no deltas") only in CI."""
    archived = {d.name[11:] for d in (changes / "archive").glob("????-??-??-*") if d.is_dir()}
    problems = []
    for d in sorted(p for p in changes.iterdir() if p.is_dir() and p.name != "archive"):
        if not (d / "proposal.md").is_file():
            problems.append(
                f"{d.name}: no proposal.md; move its files into the change they belong to"
            )
        if d.name in archived:
            problems.append(f"{d.name}: also archived; move its files into the archived change")
    return problems


def test_every_change_folder_is_a_whole_change() -> None:
    assert stray_changes(REPO_ROOT / "openspec" / "changes") == []


def test_the_change_folder_rule_catches_the_restacked_stray(tmp_path: Path) -> None:
    """stats-verdict at b8d178b: the live run's evidence, restacked onto a branch where
    experiment-graph is archived, made `openspec/changes/experiment-graph/live-run/`."""
    (tmp_path / "archive" / "2026-12-09-experiment-graph").mkdir(parents=True)
    (tmp_path / "experiment-graph" / "live-run").mkdir(parents=True)
    (tmp_path / "toy-experiment").mkdir()
    (tmp_path / "toy-experiment" / "proposal.md").write_text("# toy\n", encoding="utf-8")
    assert [p.split(";")[0] for p in stray_changes(tmp_path)] == [
        "experiment-graph: no proposal.md",
        "experiment-graph: also archived",
    ]


CONFLICT = __import__("re").compile(r"^(<{7}|>{7})( |$)", __import__("re").M)


def conflict_markers(files: dict[str, str]) -> list[str]:
    """`path:line` of each merge-conflict marker line in the given texts."""
    return [
        f"{path}:{text.count(chr(10), 0, m.start()) + 1}"
        for path, text in files.items()
        for m in CONFLICT.finditer(text)
    ]


def regular_tracked_files(root: Path) -> list[str]:
    """Tracked paths whose index entry is a regular file (mode 100644 or 100755)."""
    out = subprocess.run(
        ["git", "ls-files", "-s", "-z"], cwd=root, capture_output=True, check=True
    ).stdout
    entries = (e.decode("utf-8").split("\t", 1) for e in out.split(b"\0") if e)
    return [name for meta, name in entries if meta.split(" ", 1)[0] in ("100644", "100755")]


def test_no_conflict_markers_are_committed() -> None:
    """Class wrong-command: a commit made while a rebase was stopped on a conflict
    carried the markers into tests/mutants.toml."""
    files = {}
    for name in regular_tracked_files(REPO_ROOT):
        try:
            files[name] = (REPO_ROOT / name).read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError):
            continue  # binary, or deleted in the working tree
    found = conflict_markers(files)
    assert not found, (
        f"merge-conflict markers at {found}: finish the merge or rebase (git status says"
        " which), resolve each file, and check it parses before committing"
    )


def test_the_conflict_lint_reads_only_regular_files(tmp_path: Path) -> None:
    """Windows CI at `efe2e5a`: a tracked symlink to a directory is checked out as a
    directory there, and opening it raised PermissionError. Symlinks aren't text to lint."""
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(tmp_path)]
    subprocess.run([*git, "init", "-q"], check=True)
    (tmp_path / "skills").mkdir()
    (tmp_path / "skills" / "a.md").write_text("x\n", encoding="utf-8")
    (tmp_path / "link").symlink_to("skills", target_is_directory=True)
    subprocess.run([*git, "add", "-A"], check=True)
    assert sorted(regular_tracked_files(tmp_path)) == ["skills/a.md"]


def test_the_conflict_lint_catches_the_committed_mistake() -> None:
    """The mutants.toml that was committed mid-rebase, cut down."""
    past = (
        'test = "a"\n\n<<<<<<< HEAD\n[[mutant]]\nname = "x"\n=======\n[[mutant]]\n'
        'name = "y"\n>>>>>>> aab98ae (graph-self-tuning: review fixes)\n'
    )
    assert conflict_markers({"tests/mutants.toml": past}) == [
        "tests/mutants.toml:3",
        "tests/mutants.toml:9",
    ]


# --- a test can't pass by checking nothing ------------------------------------------------

_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
_LOOPS = (ast.For, ast.AsyncFor, ast.While)


def _own(node: ast.AST) -> Iterator[tuple[ast.AST, list[ast.AST]]]:
    """Each node in `node`'s own body (not in a nested def, class or lambda), with the
    loops around it."""
    stack: list[tuple[ast.AST, list[ast.AST]]] = [(c, []) for c in ast.iter_child_nodes(node)]
    while stack:
        n, loops = stack.pop()
        if isinstance(n, _SCOPES):
            continue
        yield n, loops
        inner = [*loops, n] if isinstance(n, _LOOPS) else loops
        stack.extend((c, inner) for c in ast.iter_child_nodes(n))


def _a_check(stmt: ast.stmt) -> bool:
    if isinstance(stmt, ast.Assert):
        return True
    if isinstance(stmt, ast.With):  # with pytest.raises(...) / pytest.warns(...)
        return any(
            isinstance(w.context_expr, ast.Call) and "pytest." in ast.unparse(w.context_expr.func)
            for w in stmt.items
        )
    return False


def _never_empty(loop: ast.AST) -> bool:
    it = getattr(loop, "iter", None)
    if isinstance(it, (ast.List, ast.Tuple, ast.Set)):
        return bool(it.elts)
    if isinstance(it, ast.Dict):
        return bool(it.keys)
    return False


def vacuous_paths(source: str, path: str = "<test>") -> list[str]:
    """Test functions in `source` that can end without checking anything on some path:
    (1) a `return` not right after an assert or a `with pytest.raises(...)` block; (2) every
    assert inside loops, and a loop over something that may be empty; (3) `assert not
    [... for x in NAME ...]` or `assert all(... for x in NAME)` with no other assert on
    NAME. It can't see: asserts in helpers (a test with none of its own isn't judged), an
    `if` that skips the asserts, an iterable other than a plain name in rule 3, and an
    exception caught and dropped."""
    found: list[str] = []
    for fn in ast.walk(ast.parse(source)):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not fn.name.startswith("test_"):
            continue
        where = f"{path}:{fn.lineno} {fn.name}"
        nodes = list(_own(fn))
        for block in (n for n, _ in nodes if hasattr(n, "body")):
            for field in ("body", "orelse", "finalbody", "handlers"):
                stmts = getattr(block, field, None)
                if not isinstance(stmts, list):
                    continue
                for i, s in enumerate(stmts):
                    if isinstance(s, ast.Return) and not (i and _a_check(stmts[i - 1])):
                        found.append(f"{where}: returns at line {s.lineno} before any check")
        for i, s in enumerate(fn.body):
            if isinstance(s, ast.Return) and not (i and _a_check(fn.body[i - 1])):
                found.append(f"{where}: returns at line {s.lineno} before any check")
        asserts = [(n, loops) for n, loops in nodes if isinstance(n, ast.Assert)]
        if asserts and all(loops for _, loops in asserts):
            open_loops = {id(lp): lp for _, loops in asserts for lp in loops[:1]}
            if not all(_never_empty(lp) for lp in open_loops.values()):
                found.append(f"{where}: every assert is in a loop that may run zero times")
        for a, _ in asserts:
            t = a.test.operand if isinstance(a.test, ast.UnaryOp) else a.test
            negated = isinstance(a.test, ast.UnaryOp) and isinstance(a.test.op, ast.Not)
            comp = None
            if negated and isinstance(t, (ast.ListComp, ast.SetComp, ast.GeneratorExp)):
                comp = t
            elif (
                isinstance(t, ast.Call)
                and ast.unparse(t.func) == "all"
                and t.args
                and isinstance(t.args[0], ast.GeneratorExp)
            ):
                comp = t.args[0]
            if comp is None or not isinstance(comp.generators[0].iter, ast.Name):
                continue
            name = comp.generators[0].iter.id
            others = [
                b for b, _ in asserts if b is not a and name in {
                    n.id for n in ast.walk(b.test) if isinstance(n, ast.Name)
                }
            ]  # fmt: skip
            if not others:
                found.append(
                    f"{where}: line {a.lineno} passes when `{name}` is empty; assert it isn't"
                )
    return sorted(set(found))


# What the vacuity rule must read to count as having checked the suite: the test files and
# test functions under tests/ at the commit that set them (40 and 619), rounded down. Lower
# them only when tests are removed on purpose.
VACUITY_FLOOR_FILES = 40
VACUITY_FLOOR_TESTS = 600


def vacuity_problems(root: Path) -> list[str]:
    """What `vacuous_paths` finds in every `test_*.py` under `root`/tests, and, when it read
    fewer test files or test functions than the floors, that too (a rule that read nothing
    checked nothing)."""
    found: list[str] = []
    files = sorted((root / "tests").rglob("test_*.py"))
    tests = 0
    for p in files:
        rel = p.relative_to(root).as_posix()
        source = p.read_text(encoding="utf-8")
        found += vacuous_paths(source, rel)
        tests += sum(
            isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.name.startswith("test_")
            for f in ast.walk(ast.parse(source))
        )
    if len(files) < VACUITY_FLOOR_FILES:
        found.append(f"read {len(files)} test files, fewer than {VACUITY_FLOOR_FILES}")
    if tests < VACUITY_FLOOR_TESTS:
        found.append(f"read {tests} test functions, fewer than {VACUITY_FLOOR_TESTS}")
    return found


def test_no_test_can_pass_by_checking_nothing() -> None:
    """Codex, PR 4 row 8 and PR 3 row 6 (2026-12-11): a wording test that searched the
    source, found nothing and passed; a symlink test that returned when it couldn't make
    the symlink. Every test under tests/ checks something on every path it can end by
    (`vacuous_paths` says what it can't see)."""
    found = vacuity_problems(REPO_ROOT)
    assert not found, (
        "these tests can pass without checking anything; assert what they search is"
        " non-empty, or fail instead of returning:\n" + "\n".join(found)
    )


def test_the_vacuity_rule_fails_when_it_reads_too_few_tests(tmp_path: Path) -> None:
    """Codex's second round on PR 5, row 7: the rule passed when it scanned no files (a
    moved `tests/`, a changed pattern), checking nothing itself. It names the files and
    tests it read against floors, and an empty or thin tree is a problem, not a pass."""
    (tmp_path / "tests").mkdir()
    empty = vacuity_problems(tmp_path)
    assert any("test files" in p and "fewer than" in p for p in empty), empty
    (tmp_path / "tests" / "test_one.py").write_text("def test_a():\n    assert 1\n")
    thin = vacuity_problems(tmp_path)
    assert any("test functions" in p and "fewer than" in p for p in thin), thin


VACUOUS_WORDING = """
def test_an_ablation_proposal_never_claims_a_component_was_switched_off() -> None:
    source = Path(ablate.__file__).read_text(encoding="utf-8")
    texts = re.findall(r'"([^"]*switched off[^"]*)"', source)
    assert not [t for t in texts if "nothing" not in t], texts
"""
VACUOUS_SYMLINK = """
def test_a_protected_path_that_resolves_outside_the_checkout_is_refused(tmp_path) -> None:
    assert gates.outside_checkout(checkout, ["src/score.py", "data/"]) == []
    try:
        (checkout / "data").symlink_to(tmp_path, target_is_directory=True)
    except OSError:
        return
    assert gates.outside_checkout(checkout, ["src/score.py", "data/"]) == ["data/"]
"""
VACUOUS_LOOP = """
def test_named_scripts_exist() -> None:
    for script in set(re.findall(r"scripts/([a-z]+)", README)):
        assert (REPO_ROOT / "scripts" / script).is_file()
"""
CHECKED = """
def test_fine(case) -> None:
    if case:
        assert case == 1
        return
    with pytest.raises(ValueError):
        f()
    for x in (1, 2):
        assert x
    found = g()
    assert found
    assert not [y for y in found if y]
"""


def test_the_vacuous_test_rule_catches_the_past_mistakes() -> None:
    assert vacuous_paths(VACUOUS_WORDING) == [
        "<test>:2 test_an_ablation_proposal_never_claims_a_component_was_switched_off:"
        " line 5 passes when `texts` is empty; assert it isn't"
    ]
    assert vacuous_paths(VACUOUS_SYMLINK) == [
        "<test>:2 test_a_protected_path_that_resolves_outside_the_checkout_is_refused:"
        " returns at line 7 before any check"
    ]
    assert vacuous_paths(VACUOUS_LOOP) == [
        "<test>:2 test_named_scripts_exist: every assert is in a loop that may run zero times"
    ]
    assert vacuous_paths(CHECKED) == []


@pytest.mark.scenario("The mutant run reports each mutant's time and names the slowest")
def test_the_mutant_run_reports_each_mutants_time_and_names_the_slowest() -> None:
    """Steering's item 2c: the mutant shards are the longest jobs, so a run reports each
    mutant's time (set-up, call and tear-down, as pytest measured them) and names the
    slowest first, in the output CI keeps. Other tests are left out; a run with no mutant
    reports nothing. It reads pytest's own durations, never a clock."""
    from types import SimpleNamespace

    from shards import mutant_times

    def rep(name: str, when: str, seconds: float) -> SimpleNamespace:
        node = f"tests/test_mutants.py::test_mutant_is_caught[{name}]"
        return SimpleNamespace(nodeid=node, when=when, duration=seconds)

    other = SimpleNamespace(nodeid="tests/test_x.py::test_y", when="call", duration=99.0)
    reports = [
        rep("a", "setup", 1.0), rep("a", "call", 2.0), rep("a", "teardown", 0.5),
        rep("b", "call", 12.25), other,
    ]  # fmt: skip
    assert mutant_times(reports) == [
        "slowest mutant: b (12.2 s); 2 mutants, 15.8 s in all",
        "  12.2 s  call   12.2 s  b",
        "   3.5 s  call    2.0 s  a",
    ]
    assert mutant_times([other]) == []


TIMED_RUN_CONFTEST = """
import importlib.util
import sys

import pytest

TESTS = {tests!r}
sys.path.insert(0, TESTS)
spec = importlib.util.spec_from_file_location("repo_conftest", TESTS + "/conftest.py")
repo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(repo)
pytest_terminal_summary = repo.pytest_terminal_summary  # the hook CI runs, unchanged

SECONDS = {{"a": {{"setup": 1.0, "call": 2.0, "teardown": 0.5}}, "b": {{"call": 12.0}}}}


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    rep.duration = SECONDS[item.callspec.params["mutant"]].get(rep.when, 0.0)
"""
TIMED_RUN_TESTS = """
import pytest


@pytest.fixture
def prepared():
    yield


@pytest.mark.parametrize("mutant", ["a", "b"])
def test_mutant_is_caught(prepared, mutant):
    assert mutant
"""


def test_a_real_run_reports_each_mutants_set_up_call_and_tear_down(tmp_path: Path) -> None:
    """Codex's second round on PR 5, row 6: the hook read pytest's "passed", "failed" and
    "error" reports, and pytest files a passed set-up or tear-down under none of them, so a
    mutant's time was its call alone (the harness's 650 s baseline, a set-up, never showed).
    A real pytest run, through tests/conftest.py's own hook, with each phase's duration set
    by a hook instead of a clock: mutant a's line is its three phases added up."""
    (tmp_path / "tests").mkdir()
    tests = str(Path(__file__).parent)
    (tmp_path / "conftest.py").write_text(TIMED_RUN_CONFTEST.format(tests=tests))
    (tmp_path / "tests" / "test_mutants.py").write_text(TIMED_RUN_TESTS)
    env = {k: v for k, v in os.environ.items() if k not in ("TEST_SHARD", "PYTEST_ADDOPTS")}
    res = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "tests/test_mutants.py"],
        cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8", check=False,
    )  # fmt: skip
    assert res.returncode == 0, res.stdout[-2000:]
    lines = res.stdout.splitlines()
    assert "slowest mutant: b (12.0 s); 2 mutants, 15.5 s in all" in lines, res.stdout[-1500:]
    assert "   3.5 s  call    2.0 s  a" in lines, res.stdout[-1500:]


CONFIRMED = "openspec/changes/archive/2026-12-09-graph-foundation/notes.md"


def confirmation_problems(text: str, root: Path) -> list[str]:
    """What's wrong with a notes file's `## Confirmations by test id` table: a correction
    (a `- [class]` line under `## Corrections`) with no row, a row for a line that is no
    correction, a row that names no test and doesn't say "none", or a test that doesn't
    exist (none pytest collects by that name: `governance._missing_test`, codex row 7 of
    bbf9dc2..995264c and row 1 of 995264c..77fb5b5). It
    can't see whether a named test holds the fix: that was read, and the row says so."""
    lines = text.split("\n")
    if "## Corrections" not in lines:
        return ["the notes have no `## Corrections`"]
    wanted: set[int] = set()
    for n, x in enumerate(lines, 1):
        if n > lines.index("## Corrections") + 1 and x.startswith("## "):
            break
        if n > lines.index("## Corrections") + 1 and x.startswith("- ["):
            wanted.add(n)
    table = text.partition("## Confirmations by test id\n")[2].partition("\n## ")[0]
    rows = [x for x in table.splitlines() if re.match(r"\| \d+ \|", x)]
    if not rows:
        return ["the notes have no `## Confirmations by test id` rows"]
    problems: list[str] = []
    seen = set()
    for row in rows:
        cells = [c.strip() for c in row.strip().strip("|").split("|")]
        line = int(cells[0])
        seen.add(line)
        if line not in wanted:
            problems.append(f"line {line} is no correction under `## Corrections`")
        ids = re.findall(r"`(tests/[^`:]+)::(\w+)`", cells[2])
        if not ids and cells[2] != "none":
            problems.append(f"line {line}: names no test and doesn't say none")
        for file, name in ids:
            if governance._missing_test(root, f"{file}::{name}"):
                problems.append(f"line {line}: {file}::{name} doesn't exist")
    problems += [f"line {n}: a correction with no row" for n in sorted(wanted - seen)]
    return problems


def test_every_correction_is_confirmed_by_a_test_that_exists() -> None:
    """Steering's item 5h: each correction in the graph-foundation notes has a row naming the
    tests that fail if its fix is undone (or saying none does), and each test named exists."""
    root = Path(__file__).resolve().parent.parent
    text = (root / CONFIRMED).read_text(encoding="utf-8")
    assert confirmation_problems(text, root) == []


def test_the_confirmation_check_catches_a_gone_test_and_a_missing_row(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("def test_here():\n    pass\n", "utf-8")
    head = "# Notes\n\n## Corrections\n\n- [platform] one\n- [config] two\n- [config] three\n"
    table = (
        "\n## Confirmations by test id\n\n| Line | Class | Tests | Held |\n|---|---|---|---|\n"
        "| 5 | platform | `tests/test_a.py::test_here` | whole |\n"
        "| 6 | config | `tests/test_a.py::test_gone` | whole |\n"
        "| 9 | config | none | prose |\n"
        "\n## Proofs that checks fail\n"
    )
    assert confirmation_problems(head + table, tmp_path) == [
        "line 6: tests/test_a.py::test_gone doesn't exist",
        "line 9 is no correction under `## Corrections`",
        "line 7: a correction with no row",
    ]
    assert confirmation_problems(head, tmp_path) == [
        "the notes have no `## Confirmations by test id` rows"
    ]
    # Codex, row 7's sweep: a name held only in a string is no test.
    (tmp_path / "tests" / "test_a.py").write_text(
        'X = """\ndef test_gone():\n    pass\n"""\ndef test_here():\n    pass\n', "utf-8"
    )
    assert "line 6: tests/test_a.py::test_gone doesn't exist" in confirmation_problems(
        head + table, tmp_path
    )


# LLM SDKs by module: the template makes no LLM API call itself (steering's audit, item 3).
# A module counts as the SDK when it is one of these or under one; `langchain_*` too.
LLM_SDKS = (
    "anthropic", "openai", "google.genai", "google.generativeai", "mistralai", "cohere",
    "ollama", "langchain", "litellm", "groq", "claude_agent_sdk", "vertexai", "together",
)  # fmt: skip
# The same SDKs by the distribution name a pyproject.toml depends on (normalised).
LLM_DISTS = (
    "anthropic", "openai", "google-genai", "google-generativeai", "mistralai", "cohere",
    "ollama", "langchain", "litellm", "groq", "claude-agent-sdk", "google-cloud-aiplatform",
    "together",
)  # fmt: skip
SDK_FLOOR = 150  # Python files the rule reads at least (184 tracked when it was written)


def _is_sdk(module: str) -> bool:
    top = module.split(".")[0]
    return top.startswith("langchain_") or any(
        module == sdk or module.startswith(sdk + ".") for sdk in LLM_SDKS
    )


def llm_sdk_imports(source: str) -> list[str]:
    """`<line>: <module>` for each LLM SDK the source imports: `import`, an absolute
    `from ... import` (`from google import genai` is `google.genai`), and
    `importlib.import_module` or `__import__` with a literal first argument."""
    found: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(source)):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = [node.module, *(f"{node.module}.{a.name}" for a in node.names)]
        elif isinstance(node, ast.Call) and node.args:
            f, first = node.func, node.args[0]
            loads = (isinstance(f, ast.Name) and f.id == "__import__") or (
                isinstance(f, ast.Attribute) and f.attr == "import_module"
            )
            if loads and isinstance(first, ast.Constant) and isinstance(first.value, str):
                names = [first.value]
        hit = next((n for n in names if _is_sdk(n)), None)
        if hit:
            found.append((getattr(node, "lineno", 0), hit))
    return [f"{line}: {name}" for line, name in sorted(found)]


def llm_sdk_dependencies(pyproject: str) -> list[str]:
    """Each requirement in `[project]` `dependencies` or `optional-dependencies` whose
    distribution is an LLM SDK, as written."""
    import tomllib

    project = tomllib.loads(pyproject).get("project", {})
    reqs = list(project.get("dependencies", []))
    for group in project.get("optional-dependencies", {}).values():
        reqs += group
    found = []
    for req in reqs:
        name = re.match(r"[A-Za-z0-9._-]*", req)
        dist = re.sub(r"[._-]+", "-", name.group(0) if name else "").lower()
        if dist.startswith("langchain-") or dist in LLM_DISTS:
            found.append(req)
    return found


def _tracked(root: Path) -> list[str]:
    """The paths git tracks under root."""
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True
    ).stdout.decode("utf-8")
    return [p for p in out.split("\0") if p]


PLANTED_SDK = """
import anthropic
import openai as oa, json
from google import genai
from google.generativeai import types
from langchain_openai import ChatOpenAI
import importlib
mod = importlib.import_module("mistralai")
other = __import__("cohere")
from claude_agent_sdk import query
text = "import anthropic"  # a string: no import
from . import openai  # relative: the package's own module
"""

PLANTED_DEPENDENCY = """
[project]
dependencies = ["requests", "anthropic>=0.40"]
[project.optional-dependencies]
dev = ["pytest", "OpenAI"]
"""


@pytest.mark.scenario("A planted SDK import fails the rule")
def test_the_llm_sdk_rule_catches_a_planted_import() -> None:
    """Steering's audit, item 3: nothing checked that the template makes no LLM API call
    itself. Each spelling of an SDK import is named with its line; a string is not an
    import, nor is a relative one; a dependency on one is named by distribution."""
    assert llm_sdk_imports(PLANTED_SDK) == [
        "2: anthropic",
        "3: openai",
        "4: google.genai",
        "5: google.generativeai",
        "6: langchain_openai",
        "8: mistralai",
        "9: cohere",
        "10: claude_agent_sdk",
    ]
    assert llm_sdk_dependencies(PLANTED_DEPENDENCY) == ["anthropic>=0.40", "OpenAI"]


def test_the_template_imports_no_llm_sdk() -> None:
    """Steering's audit, item 3: no tracked Python file imports an LLM SDK and no tracked
    `pyproject.toml` depends on one. Can't see: an API called over HTTP without an SDK, or
    a module named only at run time."""
    files = _tracked(REPO_ROOT)
    sources = [f for f in files if f.endswith(".py")]
    assert len(sources) >= SDK_FLOOR, f"read {len(sources)} Python files, under {SDK_FLOOR}"
    found = [
        f"{f}:{hit}"
        for f in sources
        for hit in llm_sdk_imports((REPO_ROOT / f).read_text(encoding="utf-8"))
    ]
    found += [
        f"{f}: depends on {dep}"
        for f in files
        if f.endswith("pyproject.toml")
        for dep in llm_sdk_dependencies((REPO_ROOT / f).read_text(encoding="utf-8"))
    ]
    assert not found, (
        f"the template imports an LLM SDK: {found}; it makes no LLM API call itself (the "
        "graph drives agent CLIs): remove the import or the dependency"
    )
