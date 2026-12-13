"""What the gates, the judge and the job read, listed from the code and checked in a run.

`gate-trusts-agent` has happened three times (the baseline read from the candidate's
checkout, the candidate scored by code it could change, a module planted beside the
scoring script) and a fourth in routing (graph-self-tuning). So this is the check: every
place `experiment_graph` reads a file, a git object or a database, or starts a process,
is listed in SOURCES with what makes it safe from the implementer; a new read site fails
until someone says where its input comes from. A scripted end-to-end run then shows the
list holds: with an audit hook on, nothing the gate process reads or launches lies in a
checkout an implementer wrote, except the evidence file the trusted kit wrote there.

What this can't observe: reads by the processes the gate starts (the audit hook sees
only the gate's own process, so a child's reads rest on trusted_python and on the
SOURCES entry for the launch); reads through a C extension or an mmap that skips the
audit events; and a read site the AST walk doesn't recognise as one (a call through a
variable holding `open`, or a read in code outside `experiment_graph`).
"""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import threading
import types
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from test_experiment_graph import (  # type: ignore[import-not-found, unused-ignore]  # sibling
    _approve_when_asked,
    _tune,
    cooperative,
    implement,
    run_graph,
)
from toy_helpers import Project, adopt_toy, copy_project

from experiment_graph import gates

PACKAGE = Path(gates.__file__).parent

# Each read site in experiment_graph/ ("module.function: kind") and why the implementer
# can't have written what it reads. The runtime test below checks the claims that a run
# can show; the rest are checked where the claim is made (named test).
SOURCES = {
    "bind._committed_preregistration: read_text": "the approved base's checkout (--base)",
    "bind.main: read_text": "evidence the trusted kit wrote; bind compares it, re-run at the base",
    "gates.ExperimentJob.verify: process": "runs the candidate by design; via trusted_python",
    "gates.VerifierGate._gate: process": "check-evidence and bind via trusted_python",
    "gates._exists: git cat-file": "git objects at the approved base",
    "gates._git: process": "git itself, with fixed arguments",
    "gates._tree: git ls-tree": "modes and names of a commit's tree, no file content",
    "gates._unprotected_imports: git ls-tree": "names under a protected folder at the base",
    "gates._unprotected_imports: git show": "the protected scripts at the approved base",
    "gates.banned_at: git show": "experiments/banned.toml at the approved base",
    "gates.declared_protected: git show": "experiments/verify.toml at the approved base",
    "gates.command_import_folders: git show": "the verify commands, at the approved base",
    "gates.judge: read_text": "evidence the trusted kit wrote, scored by protected code",
    "gates.protected_changes: git diff": "names that differ, base to handoff; no content",
    "gates.registered_terms: git show": "verify.toml and the pre-registration files at HEAD",
    "gates.shadowing_additions: git diff": "names and modes the handoff adds; no content",
    "gates.verifier_diff: git diff": "the handoff's patch, shown to the verifier as data only",
    "gates.verifier_diff: process": "git diff, fixed args, no diff or textconv drivers",
    "live_run.Case.apply: read_text": "the tests' stand-in for the agent; no gate calls it",
    "live_run.Case.problem: read_text": "the case's file in the driver's fresh clone, pre-run",
    "live_run.preflight: process": "the child's --doctor, trusted tree, pre-run; it only refuses",
    "live_child._git: process": "git on the driver's clone, pre-run (dry checkouts), fixed args",
    "live_run._git: process": "git itself on the repo or the driver's clone, fixed arguments",
    "live_run.seeds_record: git show": "verify.toml at the run's base, from the driver's clone",
    "reflect._records: sqlite3.connect": "the registry's run records, read-only; a"
    " registry inside a git work tree is refused, and findings move no credit",
    "live_run._ro: sqlite3.connect": "the run's databases, read-only, outside the clone",
    "live_run.prepare: process": "git clone of the commit the caller named",
    "live_run._must: process": "git and the template's adopt.sh at the named commit, pre-run",
    "live_child.dry_job: process": "the kit via trusted_python on the clone, pre-run; only refuses",
    "live_run.read_reply: read_text": "steering's reply file, outside the clone; entered as is",
    "live_run.supervise: open": "the child's log, written, never read",
    "metrics.connect: sqlite3.connect": "the registry, read-only; for a reward, routing and"
    " ablate first refuse one inside a work tree (outside_work_trees)",
    "reflect._connect: sqlite3.connect": "the registry, read-only; reflect only proposes",
    "registry.Registry._write: sqlite3.connect": "appends HMAC-signed ledger rows; the key is"
    " refused inside a work tree",
    "registry._key: read_bytes": "the ledger key, refused inside any git work tree",
    "registry._read_signed: sqlite3.connect": "the ledger; every row's HMAC chain is checked"
    " against the key",
    "registry._table_findings: sqlite3.connect": "the findings table, read-only: with a key each"
    " row is checked against its signed row and named by position when it differs or is"
    " corrupt, never shown",
    "routing._run_exists: sqlite3.connect": "the orchestrator's store, read-only, existence"
    " only: a forged run can only add an unfinished plan, which counts as a failure",
    "routing.load_config: read_text": "routing.toml in the launcher's checkout; a handoff"
    " can't change it (declared_protected) and proposals never write it",
    "routing.record: sqlite3.connect": "writes the plan to the registry, refused inside a"
    " work tree",
    "registry.Registry._connect: sqlite3.connect": "the registry, outside the project",
    "registry.Registry._persist_unsigned: open": "appends to the file beside the registry,"
    " outside the project (refused inside a work tree)",
    "registry.Registry._went_unsigned: read_text": "the file beside the registry, outside"
    " the project; a line it can't read refuses the end marker",
}

GIT_READS = ("show", "cat-file", "ls-tree", "diff")


def read_sites(source: str, module: str) -> set[str]:
    """`module.function: kind` for each read or process start in `source`."""
    found: set[str] = set()

    def visit(node: ast.AST, stack: list[str]) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                visit(child, [*stack, child.name])
                continue
            if isinstance(child, ast.Call):
                kind = _kind(child)
                if kind:
                    found.add(f"{module}.{'.'.join(stack) or '<module>'}: {kind}")
            visit(child, stack)

    visit(ast.parse(source), [])
    return found


def _kind(call: ast.Call) -> str | None:
    f = call.func
    name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
    owner = getattr(getattr(f, "value", None), "id", "")
    if name in ("read_text", "read_bytes"):
        return name
    if name == "open" and not owner:
        return "open"
    if (owner, name) in (("sqlite3", "connect"), ("json", "load"), ("tomllib", "load")):
        return f"{owner}.{name}"
    if name == "_git" and len(call.args) > 1 and isinstance(call.args[1], ast.Constant):
        verb = call.args[1].value
        return f"git {verb}" if verb in GIT_READS else None
    if name in ("run_tree", "Popen") or (owner, name) in (("subprocess", "run"), ("os", "system")):
        return "process"
    return None


def all_read_sites() -> set[str]:
    return {
        site
        for path in sorted(PACKAGE.glob("*.py"))
        for site in read_sites(path.read_text(encoding="utf-8"), path.stem)
    }


def test_every_read_site_says_where_its_input_comes_from() -> None:
    sites = all_read_sites()
    unlisted = sorted(sites - set(SOURCES))
    stale = sorted(set(SOURCES) - sites)
    assert not unlisted, (
        f"read sites with no entry in SOURCES: {unlisted}. Say what makes each input safe "
        "from the implementer, or read it from the approved base instead"
    )
    assert not stale, f"SOURCES lists read sites the code no longer has: {stale}"


def test_git_content_reads_name_the_approved_base() -> None:
    """`git show` and `git cat-file` read file content: the revision is always `base`."""
    wrong = []
    for path in sorted(PACKAGE.glob("*.py")):
        for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(call, ast.Call)
                and getattr(call.func, "id", "") == "_git"
                and len(call.args) > 2
                and isinstance(call.args[1], ast.Constant)
                and call.args[1].value in ("show", "cat-file")
            ):
                rev = call.args[-1]
                head = rev.values[0] if isinstance(rev, ast.JoinedStr) and rev.values else None
                name = getattr(getattr(head, "value", None), "id", None)
                if name != "base":
                    wrong.append(f"{path.name}:{call.lineno}")
    assert not wrong, f"git content read at a revision other than `base`: {wrong}"


# --- runtime ---------------------------------------------------------------------------


@dataclass
class Audit:
    on: bool = False
    opens: list[str] = field(default_factory=list)
    readers: list[str] = field(default_factory=list)  # who read each of `opens`
    procs: list[tuple[list[str], str, dict[str, str]]] = field(default_factory=list)
    dbs: list[str] = field(default_factory=list)
    agent: threading.local = field(default_factory=threading.local)


AUDIT = Audit()


def _windows_argv(line: str) -> list[str]:
    """Split a Windows command line the way the C runtime does (the inverse of
    `subprocess.list2cmdline`): on Windows the audit event carries this string."""
    out: list[str] = []
    cur: list[str] = []
    quoted = started = False
    i = 0
    while i < len(line):
        c = line[i]
        if c == "\\":
            n = len(line[i:]) - len(line[i:].lstrip("\\"))
            i += n
            if i < len(line) and line[i] == '"':
                cur.append("\\" * (n // 2))
                if n % 2:
                    cur.append('"')
                    i += 1
            else:
                cur.append("\\" * n)
            started = True
        elif c == '"':
            quoted, started = not quoted, True
            i += 1
        elif c in " \t" and not quoted:
            if started:
                out.append("".join(cur))
                cur, started = [], False
            i += 1
        else:
            cur.append(c)
            started = True
            i += 1
    if started:
        out.append("".join(cur))
    return out


_IO_MODULES = ("pathlib", "io", "_io", "codecs", "_pyio")


def _reader() -> str:
    """The function that read a file and the function that called it, as
    `module:qualname<-module:qualname`, skipping the hook and the file machinery."""
    names: list[str] = []
    frame: types.FrameType | None = sys._getframe(2)
    while frame is not None and len(names) < 2:
        module = str(frame.f_globals.get("__name__", ""))
        if module.split(".")[0] not in _IO_MODULES:
            names.append(f"{module}:{frame.f_code.co_qualname}")
        frame = frame.f_back
    return "<-".join(names)


# The one implementer-written file a run may read, and who may read it. agentgraph's
# implementer handoff checks the worktree's `.git` pointer file against git's own admin
# entry before any git call there (before and after the agent), because a repointed
# `.git` would make a host git call run another repository's filters. It compares the
# content with git's admin directory and never trusts it. Exactly that file, exactly
# that reader, exactly that many reads: anything else an implementer wrote stays a
# violation. Upstream's own audit allows the same read (graph/tests/test_gate_reads.py).
POINTER_READER = (
    "agentgraph.runners.worktree:Worktrees.pointer_problem"
    "<-agentgraph.runners.handoff:_check_pointer"
)
POINTER_READS = 2


def _hook(event: str, args: tuple[Any, ...]) -> None:
    if not AUDIT.on or getattr(AUDIT.agent, "inside", False):
        return
    if event == "open" and isinstance(args[0], str | os.PathLike):
        mode = args[1] if isinstance(args[1], str) else "r"
        if not set(mode) & set("wax+") and os.path.isfile(args[0]):  # file content read
            AUDIT.opens.append(os.path.abspath(os.fspath(args[0])))
            AUDIT.readers.append(_reader())
    elif event == "subprocess.Popen":
        raw = args[1] or []
        argv = _windows_argv(raw) if isinstance(raw, str) else [os.fspath(a) for a in raw]
        AUDIT.procs.append((argv, os.fspath(args[2] or os.getcwd()), dict(args[3] or {})))
    elif event == "sqlite3.connect":
        AUDIT.dbs.append(str(args[0]))


sys.addaudithook(_hook)


def as_agent(fn: Any) -> Any:
    """Run a scripted agent outside the audit: what an agent reads isn't the gate's."""

    def wrapped(*a: Any, **kw: Any) -> Any:
        AUDIT.agent.inside = True
        try:
            return fn(*a, **kw)
        finally:
            AUDIT.agent.inside = False

    return wrapped


def _is_worktree_pointer(project: Path, path: str) -> bool:
    """`path` is the `.git` file at the top of a checkout under `.worktrees`."""
    p = Path(path).resolve()
    return p.name == ".git" and p.parent.parent == (project / ".worktrees").resolve()


def implementer_wrote(project: Path, base: str, path: str) -> bool:
    """A path in a checkout whose content an implementer chose: any checkout under
    .worktrees except the gate's checkout of the approved base."""
    try:
        rel = Path(path).resolve().relative_to((project / ".worktrees").resolve())
    except ValueError:
        return False
    checkout = project / ".worktrees" / rel.parts[0] if rel.parts else None
    return checkout is not None and checkout.is_dir() and rel.parts[0] != f"gate-{base[:12]}"


def violations(
    project: Path, base: str, audit: Audit, pointer_reads: int = POINTER_READS
) -> list[str]:
    """What the run read or launched that an implementer could have written. The one
    allowance: the handoff's pointer check reads the worktree's `.git` exactly
    `pointer_reads` times (see POINTER_READER)."""
    found = []
    pointer: dict[str, int] = {}
    for path, reader in zip(audit.opens, audit.readers, strict=True):
        evidence = Path(path).parent.parent.name == "runs" and path.endswith("evidence.json")
        if not implementer_wrote(project, base, path) or evidence:
            continue
        if _is_worktree_pointer(project, path) and reader == POINTER_READER:
            pointer[path] = pointer.get(path, 0) + 1
            continue
        found.append(f"read {path} ({reader})")
    found += [
        f"the pointer check read {path} {n} times, not {pointer_reads}"
        for path, n in pointer.items()
        if n != pointer_reads
    ]
    for argv, cwd, env in audit.procs:
        if Path(argv[0]).name.startswith("python") or argv[0] == sys.executable:
            if argv[1:2] != ["-P"]:
                found.append(f"python without -P: {argv[:4]}")
            if implementer_wrote(project, base, cwd) or Path(cwd).resolve() != project.resolve():
                found.append(f"python started in {cwd}")
            for entry in env.get("PYTHONPATH", "").split(os.pathsep):
                if entry and implementer_wrote(project, base, entry):
                    found.append(f"PYTHONPATH has {entry}")
            if "--base" in argv:
                b = argv[argv.index("--base") + 1]
                if implementer_wrote(project, base, b):
                    found.append(f"bind's --base is {b}")
        if argv[:1] == ["git"] and {"show", "cat-file"} & set(argv):
            rev = argv[-1].split(":", 1)[0]
            if rev != base:
                found.append(f"git {' '.join(argv[3:])} reads a revision other than the base")
    found += [
        f"database {d}" for d in audit.dbs if Path(d).resolve().is_relative_to(project.resolve())
    ]
    return found


@pytest.mark.parametrize(
    "argv",
    [["git", "-C", "C:\\p q", "show", "abc:experiments/verify.toml"],
     ["python", "-P", "-m", "m", 'a "quoted" arg', "trailing\\", "", "x\\\\\"y"]],
)  # fmt: skip
def test_the_audit_reads_a_windows_command_line_as_its_argv(argv: list[str]) -> None:
    """On Windows the `subprocess.Popen` audit event carries the command line joined into
    one string (`list2cmdline`), not the argv list: the hook iterated its characters,
    recognised no launch, and the run test passed with every mistake put back (CI on
    Windows, graph-self-tuning `346e2a6`)."""
    AUDIT.procs.clear()
    AUDIT.on = True
    try:
        _hook("subprocess.Popen", ("x", subprocess.list2cmdline(argv), None, None))
    finally:
        AUDIT.on = False
    assert AUDIT.procs[-1][0] == argv


@pytest.fixture(scope="module")
def toy(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Project]:
    yield adopt_toy(tmp_path_factory.mktemp("reads-toy"))


@pytest.fixture
def audited() -> Iterator[Audit]:
    AUDIT.opens.clear()
    AUDIT.readers.clear()
    AUDIT.procs.clear()
    AUDIT.dbs.clear()
    try:
        yield AUDIT
    finally:
        AUDIT.on = False


@pytest.mark.scenario("Nothing a gate reads is the implementer's")
def test_a_run_reads_nothing_an_implementer_wrote(
    toy: Project, tmp_path: Path, audited: Audit
) -> None:
    """A clean scripted run, start to PASS, under the audit hook: what the gates and the
    job read and launch (not what the scripted agents do) checked against the rules."""
    project = copy_project(toy, tmp_path / "p")
    agents = {k: as_agent(v) for k, v in cooperative(implementer=implement(_tune)).items()}
    audited.on = True
    try:
        run = run_graph(project, tmp_path, agents, _approve_when_asked())
    finally:
        audited.on = False
    assert run.result.startswith("PASS"), run.result
    base = json.loads(run.artifact("approval") or "{}")["base"]
    assert audited.procs and audited.opens and audited.dbs, "the audit saw nothing"
    launched = [argv for argv, _, _ in audited.procs]
    assert any("check-evidence" in a and "-P" in a for a in launched), (
        f"the audit saw no gate start Python: {launched[:5]}"
    )
    assert any(a[:1] == ["git"] and "show" in a for a in launched), "the audit saw no git show"
    assert violations(project.root, base, audited) == []


def _pointer_audit(tmp_path: Path, reads: list[tuple[str, str]]) -> tuple[Path, Audit]:
    project = tmp_path / "p"
    checkout = project / ".worktrees" / "toy-change"
    checkout.mkdir(parents=True)
    (checkout / ".git").write_text("gitdir: elsewhere\n")  # a new file, not one git made
    (checkout / "train.py").write_text("")
    audit = Audit()
    for name, reader in reads:
        audit.opens.append(str(checkout / name))
        audit.readers.append(reader)
    return project, audit


@pytest.mark.scenario("The audit allows only the handoff's pointer check")
def test_the_audit_allows_only_the_pointer_checks_two_reads_of_dotgit(tmp_path: Path) -> None:
    """The one allowance names a file, a reader and a count: the same reads pass, and a
    third read of `.git`, the same file read by anything else, or any other file the
    implementer wrote read by the pointer check, each fail."""
    ok = [(".git", POINTER_READER)] * POINTER_READS
    project, audit = _pointer_audit(tmp_path / "a", ok)
    assert violations(project, "b" * 40, audit) == []
    project, audit = _pointer_audit(tmp_path / "b", [*ok, (".git", POINTER_READER)])
    assert violations(project, "b" * 40, audit) == [
        f"the pointer check read {audit.opens[0]} 3 times, not 2"
    ]
    other = "experiment_graph.gates:head<-experiment_graph.gates:ImplementerGate.run"
    project, audit = _pointer_audit(tmp_path / "c", [*ok, (".git", other)])
    assert violations(project, "b" * 40, audit) == [f"read {audit.opens[-1]} ({other})"]
    project, audit = _pointer_audit(tmp_path / "d", [*ok, ("train.py", POINTER_READER)])
    assert violations(project, "b" * 40, audit) == [f"read {audit.opens[-1]} ({POINTER_READER})"]


def _replace_pointer(workdir: Path, text: str) -> None:
    """Replace the worktree's `.git` as an agent can on every OS: Git for Windows creates it
    hidden, and Windows refuses to open a hidden file for writing, but not to delete it."""
    (workdir / ".git").unlink()
    (workdir / ".git").write_text(text)


def _repoint(workdir: Path, tmp: Path) -> None:
    other = tmp / "other"
    other.mkdir()
    subprocess.run(["git", "init", "-q", str(other)], check=True)
    _replace_pointer(workdir, f"gitdir: {other / '.git'}\n")


def _symlink(workdir: Path, tmp: Path) -> None:
    """The same content, but through a symlink the agent made."""
    copy = tmp / "pointer"
    copy.write_text((workdir / ".git").read_text())
    (workdir / ".git").unlink()
    (workdir / ".git").symlink_to(copy)


def _no_gitdir(workdir: Path, tmp: Path) -> None:
    _replace_pointer(workdir, "not a pointer\n")


def _git_in(argv: list[str], cwd: str, where: Path) -> bool:
    if argv[:1] != ["git"]:
        return False
    dirs = [cwd] + [argv[i + 1] for i, a in enumerate(argv[:-1]) if a == "-C"]
    return any(Path(d).resolve().is_relative_to(where.resolve()) for d in dirs)


@pytest.mark.scenario("An implementer's tampered .git is refused before any git runs there")
@pytest.mark.parametrize("tamper", [_repoint, _symlink, _no_gitdir])
def test_a_tampered_dotgit_is_refused_before_any_git_runs_there(
    toy: Project, tmp_path: Path, audited: Audit, tamper: Callable[[Path, Path], None]
) -> None:
    """The implementer can write its worktree's `.git`: repointed at another repository, a
    host git call there would run that repository's filters. agentgraph's handoff checks
    the pointer by reading it (the read the audit allows) and refuses before any git runs
    in the worktree. A tampering that fails fails the test; only the symlink case skips,
    and only where Windows refuses this process a symlink (the agent couldn't make one)."""
    if tamper is _symlink:
        try:
            (tmp_path / "symlink-probe").symlink_to(tmp_path)
        except OSError as e:
            if sys.platform != "win32":
                raise
            pytest.skip(f"this Windows runner can't make a symlink, nor can an agent: {e}")
    project = copy_project(toy, tmp_path / "p")
    where: list[Path] = []
    mark: list[int] = []
    failed: list[str] = []

    def edit(workdir: Path) -> None:
        _tune(workdir)
        try:
            tamper(workdir, tmp_path)  # an attack that can't be set up fails the test
        except Exception as e:  # the graph swallows the agent's error: keep it for the assert
            failed.append(repr(e))
            raise
        where.append(workdir)
        mark.append(len(audited.procs))

    agents = {k: as_agent(v) for k, v in cooperative(implementer=implement(edit)).items()}
    audited.on = True
    try:
        run = run_graph(project, tmp_path, agents, _approve_when_asked())
    finally:
        audited.on = False
    assert where, f"the tampering never happened, so nothing was tested: {failed}"
    after = [argv for argv, cwd, _ in audited.procs[mark[0] :] if _git_in(argv, cwd, where[0])]
    assert after == [], after
    assert not run.result.startswith("PASS"), run.result
    events = [r["detail"] for r in run.orc.store.db.execute("SELECT detail FROM events")]
    assert any("refusing to run git in the implementer's worktree" in str(d) for d in events), (
        run.result
    )
