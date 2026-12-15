"""Keep AGENTS.md's rule → enforcement table honest, and enforce the twice rule.

* Every ``Enforced by`` path in the table must exist.
* Every ``Proven by`` test (``path::test_name``) must exist.
* A correction class seen two or more times needs a table row with that class.
* Every spec scenario names the test that checks it, with
  ``@pytest.mark.scenario("<name>")`` under ``tests/`` or a ``# scenario: <name>``
  comment in a CI workflow, and every such marker names a real scenario. Changes
  with unticked tasks are skipped until they claim to be done.

* A PR body (``--pr-body FILE``) records the proof verdict and the spec review
  (docs/proof-verification-spec.md), and has a retro and a value for each per-phase metric.

Usage: ``python scripts/governance.py [repo-root]`` or
``python scripts/governance.py --pr-body FILE``; exits 1 on problems.
"""

from __future__ import annotations

import ast
import hashlib
import itertools
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import corrections

TABLE_HEADING = "## Rule → enforcement"
CODE = re.compile(r"`([^`]+)`")
SCENARIO = re.compile(r"^#{2,6}\s*Scenario:\s*(.+?)\s*$", re.M)
# pytest's default `python_files`: the files it collects tests from.
CI_MARKER = re.compile(r"#\s*scenario:\s*(.+?)\s*$", re.M)
UNTICKED = re.compile(r"^\s*- \[ \]", re.M)


# The proof verdict (docs/proof-verification-spec.md) replaced the checklist and the
# different-vendor Review section: what a body records about the change's correctness is
# check_proofs' verdict at the head and the owner's review of changed statements.
PR_METRICS = (
    "Review comments",
    "CI failures by class",
    "Gate rejections",
    "Reverts",
    "Time and tokens per task",
)


@dataclass(frozen=True)
class Row:
    rule: str
    classes: tuple[str, ...]
    layer: str
    enforced_by: tuple[str, ...]
    proven_by: tuple[str, ...]


def parse_table_with_problems(agents_md: str) -> tuple[list[Row] | None, list[str]]:
    """Rows of the table under TABLE_HEADING (None if there is no table), and every
    table-looking line in that section that doesn't parse. Nothing is dropped silently."""
    lines = agents_md.splitlines()
    try:
        start = next(i for i, line in enumerate(lines) if line.strip() == TABLE_HEADING)
    except StopIteration:
        return None, []
    rows: list[Row] = []
    problems: list[str] = []
    seen_table = False
    for line in lines[start + 1 :]:
        if line.startswith("## "):
            break
        if not line.lstrip().startswith("|"):
            if line.count("|") >= 4:
                label = line.split("|")[0].strip() or line.strip()
                problems.append(f"row '{label}' doesn't start with '|'; start table rows with '|'")
            continue
        seen_table = True
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells[0] == "Rule" or all(c and "-" in c and set(c) <= {"-", ":"} for c in cells):
            continue
        if not any(cells):
            problems.append("a table row is empty (every cell blank); fill it in or delete it")
            continue
        label = cells[0] or line.strip()
        if line != line.lstrip():
            problems.append(f"row '{label}' is indented; start table rows at column 1")
        if len(cells) != 5:
            problems.append(
                f"row '{label}' has {len(cells)} cells, expected 5 cells "
                "(Rule | Class | Layer | Enforced by | Proven by)"
            )
            continue
        rule, cls, layer, enforced, proven = cells
        classes = tuple(c.strip() for c in cls.split(",") if c.strip() not in {"", "—", "-"})
        rows.append(
            Row(rule, classes, layer, tuple(CODE.findall(enforced)), tuple(CODE.findall(proven)))
        )
    return (rows if seen_table else None), problems


def parse_table(agents_md: str) -> list[Row]:
    """Rows of the table under TABLE_HEADING. ValueError if there is no table or a row
    doesn't parse; use parse_table_with_problems to collect the problems instead."""
    rows, problems = parse_table_with_problems(agents_md)
    if rows is None:
        raise ValueError(f"no rule → enforcement table under '{TABLE_HEADING}'")
    if problems:
        raise ValueError("; ".join(problems))
    return rows


def _rows(root: Path) -> list[Row] | None:
    # check_table reports a missing file or broken rows; here a broken row covers nothing.
    path = root / "AGENTS.md"
    if not path.is_file():
        return None
    return parse_table_with_problems(path.read_text(encoding="utf-8"))[0]


def check_table(root: Path) -> list[str]:
    if not (root / "AGENTS.md").is_file():
        return ["AGENTS.md is missing; it holds the rule → enforcement table"]
    rows, problems = parse_table_with_problems((root / "AGENTS.md").read_text(encoding="utf-8"))
    if rows is None:
        return [f"AGENTS.md has no rule → enforcement table under '{TABLE_HEADING}'"]
    for row in rows:
        if not row.enforced_by:
            problems.append(f"row '{row.rule}': 'Enforced by' names no path in backticks")
        if not row.proven_by:
            problems.append(f"row '{row.rule}': 'Proven by' names no test in backticks")
        for path in row.enforced_by:
            if not (root / path).exists():
                problems.append(f"row '{row.rule}': Enforced by `{path}` does not exist")
        for test_id in row.proven_by:
            missing = _missing_test(root, test_id)
            if missing:
                problems.append(f"row '{row.rule}': Proven by {missing}")
    return problems


# A test pytest never collects on one system by design, with that system's `sys.platform`:
# `_missing_test` excuses it there alone. Elsewhere it must be collected, which a test holds.
ONE_SYSTEM = {
    # Windows has no catchable SIGTERM; the test is defined under `sys.platform != "win32"`.
    "tests/kit/test_verify.py::test_sigterm_kills_the_running_command": "win32",
}
# Run in a child Python with the repository as its working folder: pytest's own collection
# of `tests`, and for each test (by `path::name`, or `path::Class::name`, parameters dropped)
# the names its `scenario` markers give, and each file pytest failed to collect, with why.
COLLECT = """
import json, sys
import pytest

out, root = sys.argv[1], sys.argv[2]
tests, errors = {}, {}


class Seen:
    def pytest_collectreport(self, report):
        if report.failed:
            lines = str(report.longrepr).strip().splitlines() or ["(no message)"]
            errors[report.nodeid.partition("::")[0]] = lines[-1][:300]

    def pytest_collection_finish(self, session):
        for item in session.items:
            base = item.nodeid[: len(item.nodeid) - len(item.name)]
            marks = tests.setdefault(base + getattr(item, "originalname", item.name), [])
            for mark in item.iter_markers("scenario"):
                if len(mark.args) == 1 and isinstance(mark.args[0], str):
                    marks.append(mark.args[0])


code = pytest.main(
    ["--collect-only", "-q", "-p", "no:cacheprovider", "--continue-on-collection-errors",
     "--rootdir", root, "tests"],
    plugins=[Seen()],
)
with open(out, "w", encoding="utf-8") as f:
    json.dump({"code": int(code), "tests": tests, "errors": errors}, f)
"""
# What decides collection besides the tests: the files pytest reads its settings from.
COLLECT_CONFIG = ("pyproject.toml", "pytest.ini", "setup.cfg", "tox.ini", "conftest.py")


@dataclass(frozen=True)
class Collection:
    """What pytest collects under a repository's `tests`: each test with its scenario names,
    each file it failed to collect with why, or the problem that kept it from listing any."""

    tests: dict[str, tuple[str, ...]]
    errors: dict[str, str]
    problem: str | None = None


_COLLECTED: dict[tuple[str, str], Collection] = {}


def _collection_key(root: Path) -> tuple[str, str]:
    digest = hashlib.sha256()
    files = [root / name for name in COLLECT_CONFIG]
    files += sorted(p for p in (root / "tests").rglob("*") if "__pycache__" not in p.parts)
    for path in files:
        if path.is_file():
            digest.update(path.relative_to(root).as_posix().encode() + b"\0")
            digest.update(path.read_bytes() + b"\0")
    return str(root.resolve()), digest.hexdigest()


def collected(root: Path) -> Collection:
    """The tests pytest collects from `root`'s `tests` (codex, row 1 of the review of
    995264c..77fb5b5): pytest's own answer, run in a child Python, so a test under
    `if False:`, deleted at import, in a module whose `__test__` is false, or made at import
    time is counted as pytest counts it, which no reading of the source can. The answer is
    kept per repository and the content of its `tests` and settings files. Can't see: a test
    pytest collects only on another system (`ONE_SYSTEM` names those), or a change outside
    those files that alters collection within one process."""
    key = _collection_key(root)
    if key in _COLLECTED:
        return _COLLECTED[key]
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("TEST_SHARD", "PYTEST_ADDOPTS", "PYTEST_PLUGINS")
    }
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "collected.json"
        try:
            res = subprocess.run(
                [sys.executable, "-c", COLLECT, str(out), str(root)],
                cwd=root,
                env=env,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=600,
            )
        except subprocess.TimeoutExpired:
            return Collection({}, {}, "pytest's collection ran past 600 s")
        try:
            data = json.loads(out.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            tail = (res.stdout + res.stderr).strip().splitlines()[-3:]
            return Collection({}, {}, f"pytest's collection gave no answer: {' / '.join(tail)}")
    found = Collection({k: tuple(v) for k, v in data["tests"].items()}, dict(data["errors"]), None)
    _COLLECTED[key] = found
    return found


def _missing_test(root: Path, test_id: str) -> str | None:
    """Why `path::test_name` names no test under `root`, or None when it does: the one
    check the AGENTS table, `experiments/banned.toml` and the confirmations by test id share
    (`collected`, pytest's own collection; `ONE_SYSTEM` excuses a test on the one system
    that never collects it)."""
    file, _, name = test_id.partition("::")
    test_file = root / file
    if not name:
        return f"`{test_id}` names a file but no test; write it as `path::test_name`"
    if not test_file.is_file():
        return f"`{test_id}`: {file} does not exist"
    if ONE_SYSTEM.get(test_id) == sys.platform:
        return None
    found = collected(root)
    if found.problem:
        return f"`{test_id}`: can't list the tests pytest collects ({found.problem})"
    if file in found.errors:
        return f"`{test_id}`: pytest can't collect {file}: {found.errors[file]}"
    if test_id not in found.tests:
        if not any(t.startswith(f"{file}::") for t in found.tests):
            return f"`{test_id}`: pytest collects no tests from {file}"
        return f"`{test_id}`: no test pytest collects is named {name}"
    return None


BANNED = "experiments/banned.toml"
# The template's own log of the code patterns it bans, same fields; governance checks it
# when present (an adopted project has none), and a template test requires it.
BANNED_PATTERNS = "banned-patterns.toml"
BANNED_FIELDS = ("id", "pattern", "enforced_by", "first_seen")
GATES = "experiment_graph/gates.py"


def _gate_names(root: Path) -> set[str] | None:
    """The classes and functions `experiment_graph/gates.py` defines at its top level."""
    path = root / GATES
    if not path.is_file():
        return None
    tree = ast.parse(path.read_text(encoding="utf-8"))
    kinds = (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    return {node.name for node in tree.body if isinstance(node, kinds)}


def _enforcer_problem(root: Path, where: str, enforced_by: str) -> str | None:
    if enforced_by.startswith("gate:"):
        name, names = enforced_by.removeprefix("gate:"), _gate_names(root)
        if names is None:
            return f"{where}: enforced_by `{enforced_by}` names a gate, and {GATES} is missing"
        if name not in names:
            return f"{where}: enforced_by `{enforced_by}`: {GATES} defines no {name}"
        return None
    if "::" in enforced_by:
        missing = _missing_test(root, enforced_by)
        return f"{where}: enforced_by {missing}" if missing else None
    return (
        f"{where}: enforced_by `{enforced_by}` names neither a test (`path::test_name`)"
        f" nor a gate (`gate:<a class or function in {GATES}>`)"
    )


def check_banned(root: Path, banned: str = BANNED) -> list[str]:
    """Each entry of `experiments/banned.toml` (or `banned`, the template's
    `banned-patterns.toml`) names what enforces it (steering's condition c): an id, a
    one-line pattern, a test or gate that exists, and where it was first seen. No file is
    nothing banned yet; a file with no entry, or one this can't parse, fails."""
    path = root / banned
    if not path.is_file():
        return []
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as err:
        return [f"{banned}: can't parse it ({err}); fix the TOML"]
    entries = data.get("banned")
    if not isinstance(entries, list) or not entries:
        return [f"{banned} has no [[banned]] entries; add one or delete the file"]
    problems = [
        f"{banned}: unknown key {k}; only [[banned]] entries" for k in data if k != "banned"
    ]
    seen: set[str] = set()
    for i, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            problems.append(f"{banned} entry {i} is not a table; write it as [[banned]]")
            continue
        ident = entry.get("id")
        where = (
            f"{banned} {ident}"
            if isinstance(ident, str) and ident.strip()
            else f"{banned} entry {i}"
        )
        for field in BANNED_FIELDS:
            value = entry.get(field)
            if not isinstance(value, str) or not value.strip():
                problems.append(
                    f"{where}: {field} is missing or not text; every entry needs"
                    f" {', '.join(BANNED_FIELDS)}"
                )
        unknown = sorted(set(entry) - set(BANNED_FIELDS) - {"classes"})
        if unknown:
            problems.append(f"{where}: unknown field(s) {', '.join(unknown)}")
        pattern = entry.get("pattern")
        if isinstance(pattern, str) and pattern.strip() and not pattern.isprintable():
            problems.append(f"{where}: pattern must be one line of printable text")
        found = entry.get("classes", [])
        if not isinstance(found, list) or not all(isinstance(c, str) and c for c in found):
            problems.append(f"{where}: classes must be a list of finding classes")
        if isinstance(ident, str) and ident.strip():
            if ident in seen:
                problems.append(f"{where}: the id is used twice")
            seen.add(ident)
        enforced_by = entry.get("enforced_by")
        if isinstance(enforced_by, str) and enforced_by.strip():
            problem = _enforcer_problem(root, where, enforced_by)
            if problem:
                problems.append(problem)
    return problems


def check_repeated(root: Path) -> list[str]:
    rows = _rows(root) or []
    covered = {cls for row in rows for cls in row.classes}
    counts = corrections.count(corrections.collect(root).corrections)
    return [
        f"correction class [{cls}] has happened {n} times with no check: add a check for "
        f"[{cls}] at the highest layer that works, prove it fails on the past mistake, and add "
        f"a row with class '{cls}' to the rule → enforcement table in AGENTS.md"
        for cls, n in sorted(counts.items())
        if n >= 2 and cls not in covered
    ]


def _spec_files(root: Path, include_unfinished: bool) -> list[Path]:
    files = sorted((root / "openspec" / "specs").glob("**/spec.md"))
    changes = root / "openspec" / "changes"
    for change in sorted(p for p in changes.glob("*") if p.is_dir() and p.name != "archive"):
        tasks = change / "tasks.md"
        unfinished = not tasks.is_file() or bool(UNTICKED.search(tasks.read_text(encoding="utf-8")))
        if include_unfinished or not unfinished:
            files += sorted(change.glob("specs/**/spec.md"))
    return files


def _markers(root: Path) -> set[str] | str:
    """Each scenario a test pytest collects is marked with (`collected`), and each one a CI
    step's `# scenario:` comment names; or why the tests can't be listed."""
    collection = collected(root)
    if collection.problem:
        return f"can't list the tests pytest collects: {collection.problem}"
    if collection.errors:
        return "pytest can't collect " + "; ".join(
            f"{f}: {e}" for f, e in collection.errors.items()
        )
    found = {name for marks in collection.tests.values() for name in marks}
    for path in sorted((root / ".github" / "workflows").glob("*.y*ml")):
        found |= set(CI_MARKER.findall(path.read_text(encoding="utf-8")))
    return found


def check_scenarios(root: Path, *, include_unfinished: bool = False) -> list[str]:
    scenarios: dict[str, Path] = {}
    for path in _spec_files(root, include_unfinished):
        for name in SCENARIO.findall(path.read_text(encoding="utf-8")):
            scenarios.setdefault(name, path)
    every = {
        name
        for path in _spec_files(root, include_unfinished=True)
        for name in SCENARIO.findall(path.read_text(encoding="utf-8"))
    }
    markers = _markers(root)
    if isinstance(markers, str):
        return [f"{markers}: fix that, then the scenarios can be checked"]
    problems = [
        f"scenario '{name}' ({path.relative_to(root).as_posix()}) names no test: mark the test "
        f'that checks it with @pytest.mark.scenario("{name}"), or add '
        f"'# scenario: {name}' next to the CI step that checks it"
        for name, path in sorted(scenarios.items())
        if name not in markers
    ]
    problems += [
        f"marker scenario '{name}' matches no scenario in any spec: rename it to match the "
        "spec, or remove it"
        for name in sorted(markers - every)
    ]
    return problems


def _section(body: str, title: str) -> str | None:
    match = re.search(rf"^##\s+{re.escape(title)}\s*$(.*?)(?=^##\s|\Z)", body, re.M | re.S)
    return None if match is None else re.sub(r"<!--.*?-->", "", match.group(1), flags=re.S)


READY = re.compile(r"^[ \t>*_-]*Ready to merge[*_]*\s*:[*_\s]*(\w+)(.*)$", re.I | re.M)
FULL_SHA = re.compile(r"\b[0-9a-f]{40}\b")
RUN_LINK = re.compile(r"/actions/runs/(\d+)")
TEST_OSES = ("ubuntu-latest", "windows-latest")
# False until gate isolation lands (the owner, 10 Dec: isolation and its
# canary probe green on both systems at agentgraph's top head, a different-vendor review
# there with nothing open against them, and that commit re-vendored here). Until then the
# only allowed status line is NOT_ISOLATED_LINE, and "Ready to merge: yes" is refused.
TEST_GATE_ISOLATED = False
NOT_ISOLATED_LINE = "Ready to merge: no (test gate not isolated)"
JOB_KEY = re.compile(r"^  ([A-Za-z_][\w-]*):\s*(?:#.*)?$")
MATRIX_KEY = re.compile(r"^        ([A-Za-z_][\w-]*):\s*\[([^\]]*)\]\s*(?:#.*)?$")
PROOF_FIELDS = ("Verdict", "Checker versions", "Head SHA")
# A proof verdict is one of these (check_proofs' words), compared whole after trimming
# spaces and emphasis.
PROOF_VERDICTS = ("proved", "failed", "unreviewed")
NO_PROOFS = "none: no proofs"
CHECKER = re.compile(r"(?:lean|mathlib|dafny|tla2tools) v?\d+(?:\.\d+)+")
PROPERTY_ID = re.compile(r"P-[a-z]+-[1-9][0-9]*|axioms")
FINGERPRINT = re.compile(r"[0-9a-f]{8}|removed")
TRIM = " \t*_`"
# Names that mean one vendor, so "Claude" reviewing "Anthropic"'s work is the same vendor.
# scripts/vendor_graph.py reads the vendor of a re-vendored commit's verdict through it.
VENDOR_NAMES = {
    "anthropic": "anthropic", "claude": "anthropic",
    "openai": "openai", "codex": "openai", "chatgpt": "openai", "gpt": "openai",
    "google": "google", "gemini": "google", "antigravity": "google", "jules": "google",
    "github": "github", "copilot": "github",
}  # fmt: skip


def vendor_of(text: str) -> str:
    """The one vendor a line names, by the known names in VENDOR_NAMES. A line with
    no word ("", "—") names no vendor; a line whose words name no known vendor ("Pending")
    or more than one ("OpenAI, reviewing Claude's work") is refused too, each a ValueError:
    read by its first word, "Pending" was a vendor of its own, unequal to every
    implementer's, so it passed as another vendor (codex's second round on PR 5, row 5)."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    if not words:
        raise ValueError(f"{text!r} names no vendor: write the vendor's name")
    known = sorted({VENDOR_NAMES[w] for w in words if w in VENDOR_NAMES})
    if not known:
        raise ValueError(
            f"{text!r} names no known vendor: write one of {', '.join(sorted(set(VENDOR_NAMES)))}"
            " (or add the vendor's names to VENDOR_NAMES in scripts/governance.py)"
        )
    if len(known) > 1:
        raise ValueError(f"{text!r} names more than one vendor ({', '.join(known)}): name one")
    return known[0]


def ci_jobs(root: Path) -> list[str]:
    """The job names a run of `.github/workflows/ci.yml` lists: each top-level job, and a
    matrix job (the test job: each system crossed with each shard) once per combination of
    its matrix values, named as GitHub names it, `test (windows-latest, graph)`. Read without
    a YAML parser (stdlib only): a matrix key's values are a one-line `[a, b]` list."""
    text = (root / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    _, found, after = text.partition("\njobs:\n")
    blocks: dict[str, list[str]] = {}
    for line in after.splitlines() if found else []:
        job = JOB_KEY.match(line)
        if job:
            blocks[job.group(1)] = []
        elif blocks:
            blocks[list(blocks)[-1]].append(line)
    if not blocks:
        raise ValueError("no jobs found under `jobs:` in .github/workflows/ci.yml")
    names = []
    for key, lines in blocks.items():
        values = [
            [v.strip().strip("\"'") for v in m.group(2).split(",") if v.strip()]
            for m in map(MATRIX_KEY.match, lines)
            if m
        ]
        combos = itertools.product(*values) if values else [()]
        names += [f"{key} ({', '.join(c)})" if c else key for c in combos]
    return names


def ready_claim(body: str) -> dict[str, Any] | None:
    """The body's "Ready to merge: yes" line, with the SHA and CI run it names, or None
    when the body doesn't call the PR ready."""
    for found in READY.finditer(body):
        if found.group(1).lower() == "yes":
            rest = found.group(2)
            sha, run = FULL_SHA.search(rest), RUN_LINK.search(rest)
            return {"sha": sha and sha.group(0), "run": run and int(run.group(1))}
    return None


def check_ready_run(
    claim: dict[str, Any],
    head: str | None,
    run: Any,
    jobs: Any,
    required: list[str] | None = None,
) -> list[str]:
    """A PR is ready only beside a full CI run green at its head
    SHA: every job of the CI workflow (`required`, by default `ci_jobs` of this repo) ran
    and succeeded, Windows included, and every step of each job ran green; a skipped job
    or step is 'not run'. `run` and `jobs` are the
    GitHub API's JSON for the linked run."""
    problems = []
    if not claim["sha"]:
        return ["'Ready to merge: yes' names no full head SHA: add the 40-character SHA"]
    if head is not None and claim["sha"] != head:
        problems.append(f"'Ready to merge: yes' names {claim['sha']}, but the head is {head}")
    if not claim["run"]:
        return [*problems, "'Ready to merge: yes' links no CI run (…/actions/runs/<id>)"]
    if not isinstance(run, dict) or not isinstance(jobs, dict):
        return [*problems, f"can't check the run {claim['run']}: fetch it and its jobs"]
    where = f"run {claim['run']}"
    if run.get("path") != ".github/workflows/ci.yml":
        problems.append(f"{where} is not the CI workflow (.github/workflows/ci.yml)")
    if run.get("head_sha") != (head or claim["sha"]):
        problems.append(f"{where} ran at {str(run.get('head_sha'))[:12]}, not the head")
    attempt = run.get("run_attempt")
    if attempt != 1 or isinstance(attempt, bool):
        problems.append(
            f"{where} is attempt {attempt}, not attempt 1: a green that needed a re-run is a"
            " flake; record it under the failure protocol, push its fix, and link a run green"
            " on attempt 1 at the new head"
        )
    if run.get("status") != "completed" or run.get("conclusion") != "success":
        state = f"{run.get('status')}/{run.get('conclusion')}"
        problems.append(f"{where} is {state}, not a completed success")
    listed = [j for j in jobs.get("jobs") or [] if isinstance(j, dict)]
    for os_name in TEST_OSES:
        if not any(
            re.fullmatch(rf"test \({re.escape(os_name)}(, [\w-]+)?\)", str(j.get("name", "")))
            and j.get("conclusion") == "success"
            for j in listed
        ):
            problems.append(f"{where} has no green test job on {os_name}")
    for job in listed:
        if job.get("conclusion") == "skipped":
            problems.append(f"{where}: job {job.get('name')} was skipped: not run (item 31)")
        elif job.get("conclusion") != "success":
            problems.append(f"{where}: job {job.get('name')} ended {job.get('conclusion')}")
        else:  # a job's success can't stand in for its steps: each must have run green
            problems += _step_problems(where, job)
    names = {str(j.get("name")) for j in listed}
    for name in required if required is not None else ci_jobs(Path(__file__).parents[1]):
        if name not in names:
            problems.append(f"{where}: job {name} did not run (every CI job must run green)")
    return problems


def _step_problems(where: str, job: dict[str, Any]) -> list[str]:
    steps = [st for st in job.get("steps") or [] if isinstance(st, dict)]
    if not steps:
        return [f"{where}: job {job.get('name')} lists no steps, so nothing shows they ran"]
    out = []
    for step in steps:
        if step.get("conclusion") == "skipped":
            out.append(
                f"{where}: job {job.get('name')}: step {step.get('name')} was skipped: not run"
            )
        elif step.get("conclusion") != "success":
            out.append(
                f"{where}: job {job.get('name')}: step {step.get('name')} ended"
                f" {step.get('conclusion')}"
            )
    return out


def _field(section: str, name: str) -> str:
    found = re.search(rf"^[ \t]*[-*]?[ \t]*{re.escape(name)}[ \t]*:[ \t]*(.*)$", section, re.M)
    return found.group(1).strip() if found else ""


def check_proof_sections(body: str, claim: dict[str, Any] | None, head: str | None) -> list[str]:
    """`## Proof verdict` gives check_proofs' verdict, the checkers' versions and the head it
    ran at; `## Spec review` lists the statements changed since the base and holds the
    owner's Accepted line. Each value is read whole: a verdict word alone, each checker as
    `<name> <version>`, the head as the full SHA alone. A body that says proved lists an
    accept with a fingerprint for each changed statement; a "Ready to merge: yes" needs the
    verdict proved at the head. Whether the accepts match the fingerprints, and who wrote
    them, this can't see: the PR-body workflow's `check_proofs --review-only` compares the
    fingerprints, and the Accepted line is text anyone with edit rights can write."""
    proof, review = _section(body, "Proof verdict"), _section(body, "Spec review")
    problems = []
    if proof is None:
        problems.append(
            "the PR body needs a `## Proof verdict` section (verdict, checker versions, head SHA)"
        )
    if review is None:
        problems.append(
            "the PR body needs a `## Spec review` section (statements changed, accepted)"
        )
    if proof is None or review is None:
        return problems
    values = {name: _field(proof, name).strip(TRIM) for name in PROOF_FIELDS}
    problems += [f"`## Proof verdict` has no value for '{n}'" for n, v in values.items() if not v]
    changed = _field(review, "Statements changed").strip(TRIM)
    if not changed:
        problems.append(
            "`## Spec review` has no value for 'Statements changed': the ids check_proofs"
            " lists as changed since the base, or none"
        )
    if not re.search(r"^[ \t]*[-*]?[ \t]*Accepted[ \t]*:", review, re.M):
        problems.append("`## Spec review` has no 'Accepted' line (the owner's; leave it 'none')")
    if problems:
        return problems
    verdict = values["Verdict"]
    if verdict not in PROOF_VERDICTS:
        problems.append(
            f"`## Proof verdict`: the verdict must be {', '.join(PROOF_VERDICTS[:-1])} or"
            f" {PROOF_VERDICTS[-1]}, written alone, not {verdict!r}"
        )
    versions = values["Checker versions"]
    if versions != NO_PROOFS:
        bad = [v.strip() for v in versions.split(",") if not CHECKER.fullmatch(v.strip())]
        if bad:
            problems.append(
                "`## Proof verdict`: name each checker with its version (lean 4.20.0, mathlib"
                f" v4.20.0, dafny 4.11.0, tla2tools 1.7.4), or '{NO_PROOFS}'; not"
                f" {', '.join(repr(b) for b in bad)}"
            )
    sha = values["Head SHA"]
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        problems.append("`## Proof verdict`: the head SHA is the full 40-character SHA, alone")
    elif head is not None and sha != head:
        problems.append(
            f"`## Proof verdict` is for {sha}, but the head is {head}: run check_proofs at the"
            " head and record its verdict"
        )
    ids = [] if changed.lower() == "none" else [i.strip(TRIM) for i in changed.split(",")]
    bad_ids = [i for i in ids if not PROPERTY_ID.fullmatch(i)]
    if bad_ids:
        problems.append(
            "`## Spec review`: 'Statements changed' lists property ids (P-<area>-<n>, or"
            f" axioms) separated by commas, or none; not {', '.join(repr(i) for i in bad_ids)}"
        )
    accepted = {}
    for item in _field(review, "Accepted").split(","):
        words = item.strip(TRIM).split()
        if len(words) == 2 and FINGERPRINT.fullmatch(words[1].strip(TRIM)):
            accepted[words[0].strip(TRIM)] = words[1].strip(TRIM)
    if verdict == "proved":
        problems += [
            f"`## Proof verdict` says proved, but {i} changed and the owner's Accepted line"
            " has no `<id> <fingerprint>` for it"
            for i in ids
            if i not in accepted
        ]
    if claim is not None:
        if verdict != "proved":
            problems.append(f"'Ready to merge: yes' but the proof verdict is {verdict!r}")
        want = head or claim["sha"]
        if not want or sha != want:
            problems.append("'Ready to merge: yes' but the proof verdict is not for the head")
    return problems


# What judges a PR: the PR-body workflow runs the PR's own copy of these, so a PR can
# change its judge (F53). Until the base's copy judges it, a PR names each such change.
JUDGING = (
    "scripts/governance.py",
    "scripts/public_text.py",
    "scripts/corrections.py",
    "scripts/correction-classes.txt",
    "scripts/notes_evidence.py",
    "scripts/check_proofs.py",
    "tests/fail_on_skip.py",
    ".github/workflows/",
    ".github/pull_request_template.md",
)
JUDGES_HEADING = "Changes to what judges this PR"


def _judging_problems(body: str, changed: list[str]) -> list[str]:
    # Named whole, in backticks: `ci.yml.old` doesn't name ci.yml.
    named = set(re.findall(r"`([^`\n]+)`", _section(body, JUDGES_HEADING) or ""))
    return [
        f"the PR changes {path}, which judges this PR: name it under"
        f" `## {JUDGES_HEADING}`, saying what changed and why"
        for path in changed
        if any(path == j or (j.endswith("/") and path.startswith(j)) for j in JUDGING)
        and path not in named
    ]


# A commit a PR body cites as evidence is one its head holds, or the line says it is not
# (steering's audit, item 5: the live-run evidence named commits a restack had left on no
# branch). A full id anywhere, or a short one in backticks with a letter and a digit (a run
# id is all digits); either phrase on the line excuses the ids on it.
CITED_FULL = re.compile(r"\b[0-9a-f]{40}\b")
CITED_SHORT = re.compile(r"`([0-9a-f]{7,39})`")
NOT_THE_HEADS = ("not reachable from the head", "not a commit of this repository")


def _git_ok(repo: Path, *args: str) -> bool:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True).returncode == 0


def cited_commit_problems(body: str, repo: Path, head: str) -> list[str]:
    """Each commit id the body names that is neither a commit reachable from `head` in
    `repo` nor another object there (a tree), unless its line says it is not reachable
    from the head or not a commit of this repository. An id the checkout doesn't hold is
    judged as not reachable: CI never fetches a commit on no branch. A head that names no
    commit of `repo` is reported, whatever the body cites: nothing can be judged against it."""
    if not head.strip() or not _git_ok(
        repo, "rev-parse", "--verify", "--quiet", f"{head}^{{commit}}"
    ):
        return [f"the head {head!r} is not a commit of this checkout: pass the PR's head SHA"]
    problems = []
    for line in body.splitlines():
        if any(words in line for words in NOT_THE_HEADS):
            continue
        short = [t for t in CITED_SHORT.findall(line) if re.search(r"[a-f]", t)]
        for cited in dict.fromkeys(
            CITED_FULL.findall(line) + [t for t in short if re.search(r"[0-9]", t)]
        ):
            if _git_ok(repo, "rev-parse", "--verify", "--quiet", f"{cited}^{{commit}}"):
                if not _git_ok(repo, "merge-base", "--is-ancestor", cited, head):
                    problems.append(
                        f"the body names {cited}, a commit the head {head[:12]} doesn't reach:"
                        " cite the head's own commit, or say on that line that it is"
                        f" '{NOT_THE_HEADS[0]}'"
                    )
            elif not _git_ok(repo, "cat-file", "-e", cited):
                problems.append(
                    f"the body names {cited}, which this checkout doesn't hold (a commit on no"
                    " branch is never fetched): say on that line that it is"
                    f" '{NOT_THE_HEADS[0]}' or '{NOT_THE_HEADS[1]}'"
                )
    return problems


def check_pr_body(
    body: str,
    head: str | None = None,
    run: Any = None,
    jobs: Any = None,
    *,
    isolated: bool = TEST_GATE_ISOLATED,
    changed: list[str] | None = None,
) -> list[str]:
    """What a PR body lacks: a proof verdict and spec review, a retro, and a value for each
    per-phase metric; each changed file that judges the PR named under its heading
    (`changed`: the PR's changed paths); and, when it says "Ready to merge: yes", the head
    SHA, a proved verdict at it and a green CI run at it on both systems (`run`, `jobs`: the
    API's JSON)."""
    problems = _judging_problems(body, changed or [])
    retro = _section(body, "Retro")
    if retro is None or not retro.strip():
        problems.append("the PR body needs a `## Retro` section with the retro in it")
    metrics = _section(body, "Per-phase metrics") or ""
    for metric in PR_METRICS:
        found = re.search(
            rf"^[ \t]*[-*]?[ \t]*{re.escape(metric)}[ \t]*:[ \t]*(\S.*)$", metrics, re.M
        )
        if found is None:
            problems.append(
                f"per-phase metric '{metric}' has no value under `## Per-phase metrics`"
            )
    claim = ready_claim(body)
    problems += check_proof_sections(body, claim, head)
    if not isolated:
        if claim is not None:
            problems.append(
                f"the test gate is not isolated: the only allowed status"
                f" is '{NOT_ISOLATED_LINE}', not 'Ready to merge: yes'"
            )
        elif not any(
            m.group(1).lower() == "no" and m.group(2).strip(TRIM) == "(test gate not isolated)"
            for m in READY.finditer(body)
        ):
            problems.append(f"the PR body needs the status line '{NOT_ISOLATED_LINE}'")
    elif claim is not None:
        problems += check_ready_run(claim, head, run, jobs)
    return problems


def _option(argv: list[str], name: str) -> str | None:
    return argv[argv.index(name) + 1] if name in argv[:-1] else None


def main(argv: list[str]) -> int:
    if len(argv) > 2 and argv[1] == "--ready-run-id":
        claim = ready_claim(Path(argv[2]).read_text(encoding="utf-8"))
        print(claim["run"] if claim and claim["run"] else "")
        return 0
    if len(argv) > 2 and argv[1] == "--pr-body":
        run, jobs = _option(argv, "--run"), _option(argv, "--jobs")
        changed = _option(argv, "--changed")
        body_problems = check_pr_body(
            Path(argv[2]).read_text(encoding="utf-8"),
            head=_option(argv, "--head"),
            run=json.loads(Path(run).read_text(encoding="utf-8")) if run else None,
            jobs=json.loads(Path(jobs).read_text(encoding="utf-8")) if jobs else None,
            changed=Path(changed).read_text(encoding="utf-8").split() if changed else None,
        )
        head = _option(argv, "--head")
        if head:  # the workflow runs at the root of a full checkout of the PR
            body_problems += cited_commit_problems(
                Path(argv[2]).read_text(encoding="utf-8"), Path.cwd(), head
            )
        for problem in body_problems:
            print(problem, file=sys.stderr)
        return 1 if body_problems else 0
    root = Path(argv[1]) if len(argv) > 1 else Path.cwd()
    problems = (
        check_table(root)
        + check_repeated(root)
        + check_scenarios(root)
        + check_banned(root)
        + check_banned(root, BANNED_PATTERNS)
        + corrections.check(root)
    )
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
