"""Run the broken variants in tests/mutants.toml: each must make its named test fail.

A mutant counts as caught only when (codex, PRs 3 and 4, 2026-12-11):
- its test, unchanged, passes in the same copy of the repository (`baseline`); the copy is
  a git repository at this checkout's HEAD with the working tree as it is, because a test
  that needs git (the rehearsals build the project from the template commit) failed in a
  copy without `.git` whatever the mutation;
- the mutated file still compiles and names nothing undefined that the original didn't
  (`broken`), so a mutant can't count by breaking the code's loading, in this process or
  in a child the test starts;
- and the test then fails by an assertion raised in the tests or by pytest itself
  (`pytest.raises(match=...)`), or by `pytest.fail`, or by an exception the mutant names in
  `expect` (only where the test's claim is that the exception never happens: its name says
  "never raises" or "without raising", and the type is neither broad nor a loading error),
  never by an import, name or syntax error raised in the test (`mutant_probe`).
- and the pytest session ended normally (exit status 0 or 1, and the status the probe's
  session-end hook recorded is the process's), so a crash or kill is no catch (codex,
  second round, row 2).
- and no child process the test started died by a loading error, a wait that ran out, or
  an exception that is neither an assertion raised in the tests nor one `expect` names,
  unless a child in any test of the unchanged run died the same way (the same exception,
  raised in a file of the same name), each run's children read from its whole record, also
  a line written after its test's row: the probe records each child's
  exit status, and `mutant_child/sitecustomize.py` a Python child's uncaught exception, also
  when the test gives the child an environment of its own (codex, second round, row 1, a
  limit until `child-probe`). A child run with `-I` or `-E`, or one that isn't Python, is
  seen by its exit status only.
"""

from __future__ import annotations

import contextlib
import json
import os
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import tomllib
import uuid
from collections.abc import Iterable
from collections.abc import Set as AbstractSet
from pathlib import Path
from typing import Any

import pytest
import waits

ROOT = Path(__file__).resolve().parent.parent
MUTANTS: list[dict[str, Any]] = tomllib.loads(
    (ROOT / "tests" / "mutants.toml").read_text(encoding="utf-8")
)["mutant"]
SKIP = shutil.ignore_patterns(".git", ".venv", ".worktrees", "__pycache__", "node_modules")
KEYS = {"name", "file", "find", "replace", "test", "expect"}
# A test that fails by one of these was stopped by the mutant breaking the code's loading.
BROKEN = frozenset(
    {"NameError", "UnboundLocalError", "SyntaxError", "IndentationError", "ImportError"}
    | {"ModuleNotFoundError"}
)
BROAD = frozenset({"Exception", "BaseException"})
# A wait whose polls ran out (`waits.WaitedOut`): never a catch, by name, since a test may
# import the helper as `waits` or `tests.waits`, two different classes (steering's audit, 1).
WAITED = waits.WaitedOut.__name__
CLAIMS = ("never_raises", "without_raising")


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", check=True
    ).stdout.strip()


def make_copy(root: Path, dest: Path) -> Path:
    """The working tree of `root` at `dest`, as a git repository whose HEAD is `root`'s
    HEAD: the copied files stay as they are (uncommitted changes show as changes). It holds
    HEAD alone, shallow (`--depth 1`), the same from a full checkout as from CI's one-commit
    one: fetched whole from a shallow checkout it named a parent it didn't have."""
    shutil.copytree(root, dest, ignore=SKIP)
    head = _git(root, "rev-parse", "HEAD")
    _git(dest, "init", "-q")
    _git(dest, "fetch", "-q", "--no-tags", "--depth", "1", root.resolve().as_uri(), head)
    _git(dest, "reset", "-q", "--mixed", head)
    return dest


def _matches(nodeid: str, target: str) -> bool:
    return nodeid == target or nodeid.startswith(target + "[")


def _where(c: dict[str, Any]) -> str:
    """The file name a child's exception was raised in, without its folder: a test's own
    temporary folder is numbered afresh in each run (pytest-12900, then pytest-12913)."""
    return str(c.get("file")).replace("\\", "/").rsplit("/", 1)[-1]


def failures_of(children: Iterable[dict[str, Any]]) -> set[tuple[str, str]]:
    """Each child failure as (exception, the file name it was raised in)."""
    return {(str(c["exception"]), _where(c)) for c in children if c.get("exception")}


def _child_problem(
    children: Iterable[dict[str, Any]], before: AbstractSet[tuple[str, str]], allowed: set[str]
) -> str:
    """Why a failure of a child the test started keeps the test's failure from counting
    ('' when none does): a child's failure counts as the parent's would."""
    for c in children:
        exc = c.get("exception")
        if not exc or (str(exc), _where(c)) in before:
            continue
        who = f"a child it started ({' '.join(c.get('argv') or ['?'])[:120]}) died by {exc}"
        if exc in BROKEN:
            return f"{who}: the mutant broke the code's loading, not its behaviour"
        if exc == WAITED:
            return f"{who}: a wait ran out, which shows no state the test asserts"
        if exc in allowed - BROAD or (c.get("assertion") and c.get("in_tests")):
            continue
        return f"{who}, not an assertion in the tests, nor an exception it names in `expect`"
    return ""


def judge(
    rows: Iterable[dict[str, Any]], target: str, expect: Iterable[str] = (),
    before: AbstractSet[tuple[str, str]] = frozenset(),
    children: list[dict[str, Any]] | None = None,
) -> str:  # fmt: skip
    """'' when the probe's rows show `target` failing as a caught mutant must; otherwise
    why it doesn't count. A child's failure is the failed row's own `children`, or all of
    `children` when given (a run of the one target: every child failure its file holds,
    also one written after the row); one in `before` (the unchanged run had it) is not the
    mutant's."""
    rows = list(rows)
    mine = [r for r in rows if _matches(r["nodeid"], target)]
    if not mine:
        return "the test didn't run"
    failed = [r for r in mine if r["outcome"] == "failed"]
    if not failed:
        return "the test passed with the mistake put back"
    allowed = set(expect)
    for r in failed:
        how = f"{r['nodeid']} ({r['when']}): {r.get('exception', '?')}"
        if r["when"] != "call":
            return f"{how}: an error in set-up or teardown, not the test's check"
        if r.get("exception") in BROKEN:
            return f"{how}: the mutant broke the code's loading, not its behaviour"
        if r.get("exception") == WAITED:
            return f"{how}: a wait ran out, which shows no state the test asserts"
        if child := _child_problem(
            r.get("children", []) if children is None else children, before, allowed
        ):
            return f"{how}: {child}"
        if r.get("exception") in allowed - BROAD:
            continue
        if r.get("pytest_fail") or (
            r.get("assertion") and (r.get("in_tests") or r.get("in_pytest"))
        ):
            continue
        return f"{how}: not an assertion in the tests, nor an exception it names in `expect`"
    return ""


def _undefined(name: str, source: str) -> list[str]:
    """ruff's undefined-name findings in `source`, without their positions."""
    cmd = [sys.executable, "-m", "ruff", "check", "--isolated", "--no-cache", "--select"]
    out = subprocess.run(
        [*cmd, "F821,F822,F823", "--output-format", "json", "--stdin-filename", name, "-"],
        input=source,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    found = json.loads(out.stdout or "null")
    assert isinstance(found, list), f"ruff didn't report on {name}: {out.stderr}"
    return sorted(f"{f['code']} {f['message']}" for f in found)


def broken(name: str, before: str, after: str) -> str:
    """Why the mutated Python file `name` no longer loads: a syntax error, or an undefined
    name the original didn't have. '' when it loads as the original did."""
    if not name.endswith(".py"):
        return ""
    try:
        compile(after, name, "exec")
    except SyntaxError as err:
        return f"{type(err).__name__}: {err}"
    new = set(_undefined(name, after)) - set(_undefined(name, before))
    return f"{sorted(new)}" if new else ""


def caught(copy: Path, mutant: dict[str, Any], baseline: list[dict[str, Any]]) -> str:
    """'' when `mutant` counts as caught in `copy`; otherwise why not."""
    if getattr(baseline, "problem", ""):
        return (
            f"the unchanged run didn't end normally ({baseline.problem}), so"  # type: ignore[attr-defined]
            " nothing it reports counts: fix the copy or the test, not the mutant"
        )
    unchanged = [r for r in baseline if _matches(r["nodeid"], mutant["test"])]
    bad = [r["nodeid"] for r in unchanged if r["outcome"] != "passed"]
    if not unchanged or bad:
        own = [f"\n{r['nodeid']} ({r['when']}), its own failure:\n{r['tail']}" for r in unchanged
               if r["outcome"] != "passed" and r.get("tail")]  # fmt: skip
        return (
            f"{mutant['test']} doesn't pass unchanged in the harness's copy"
            f" ({bad or 'it did not run'}), so its failure with the mistake would prove"
            " nothing: the copy or the test must be fixed, not the mutant" + "".join(own)
        )
    target = copy / mutant["file"]
    original = target.read_text(encoding="utf-8")
    if original.count(mutant["find"]) != 1:
        return "stale mutant: `find` doesn't match its file exactly once"
    mutated = original.replace(mutant["find"], mutant["replace"])
    why = broken(mutant["file"], original, mutated)
    if why:
        return f"the mutant breaks the code's loading ({why}), not its behaviour"
    target.write_text(mutated, encoding="utf-8")
    try:
        rows = _probe(copy, [mutant["test"]], copy.parent / "mutant.jsonl", timeout=600)
    finally:
        target.write_text(original, encoding="utf-8")
    if rows.problem:
        return f"the run with the mistake didn't end normally ({rows.problem}): a crash is no catch"
    # Any child failure the unchanged run had, in any test: a line written after its test's
    # row is the run's, not that test's (seen in the sweep: a grandchild's CheckFailed).
    before = failures_of(getattr(baseline, "children", []))
    return judge(rows, mutant["test"], mutant.get("expect", ()), before, rows.children)


class Probe(list[dict[str, Any]]):
    """The probe's rows from one pytest run; `problem` says why they can't count ('' when the
    session ended normally: exit 0 or 1, and the probe's record of the session's end says
    the same)."""

    problem = ""
    reaped: list[int]  # the processes the run left that the harness found, then ended
    children: list[dict[str, Any]]  # every child failure the run's file holds, in its order


NORMAL = (0, 1)  # all passed; some failed. Interrupted, internal error, usage: not normal.


REAP = "MUTANT_RUN"  # each run's processes carry MUTANT_RUN=<the run's token>


def _carries(pid: int, token: str) -> bool:
    """Linux: whether the process now at `pid` holds this run's marker in its environment.
    Elsewhere: never (no `/proc` to read it from)."""
    try:
        environ = Path(f"/proc/{pid}/environ").read_bytes()
    except OSError:  # gone, a zombie, or not ours to read
        return False
    return f"{REAP}={token}".encode() in environ.split(b"\0")


def _scan(token: str) -> list[int]:
    """Linux: the pids whose process holds this run's marker, never this one. Elsewhere:
    none (no `/proc` to read). A pid is only a number: what it names can change before it
    is used, so `_held` takes a handle on each before anything is signalled."""
    proc = Path("/proc")
    if sys.platform != "linux" or not proc.is_dir():
        return []
    return [
        int(path.name)
        for path in proc.iterdir()
        if path.name.isdigit() and int(path.name) != os.getpid() and _carries(int(path.name), token)
    ]


class _Handles:
    """A handle on a process that names it for as long as it lives, so a pid reused later is
    never signalled through it: a pidfd on Linux (`os.pidfd_open`, kernel 5.3 and later), a
    process handle on Windows (`OpenProcess`). None where neither is open to the harness."""

    def open(self, pid: int) -> int | None:
        if sys.platform == "win32":
            import ctypes

            k32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
            k32.OpenProcess.restype = ctypes.c_void_p
            # PROCESS_TERMINATE | SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
            handle = k32.OpenProcess(0x0001 | 0x00100000 | 0x1000, False, pid)
            return int(handle) if handle else None
        pidfd_open = getattr(os, "pidfd_open", None)
        if pidfd_open is None:
            return None
        try:
            return int(pidfd_open(pid))
        except OSError:  # gone since the scan
            return None

    def kill(self, handle: int) -> None:
        if sys.platform == "win32":
            import ctypes

            k32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
            k32.TerminateProcess(ctypes.c_void_p(handle), 1)
            return
        with contextlib.suppress(ProcessLookupError, PermissionError):
            signal.pidfd_send_signal(handle, signal.SIGKILL)

    def exited(self, handle: int) -> bool:
        if sys.platform == "win32":
            import ctypes

            k32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
            return bool(k32.WaitForSingleObject(ctypes.c_void_p(handle), 0) == 0)
        poller = select.poll()
        poller.register(handle, select.POLLIN)
        return bool(poller.poll(0))  # a pidfd reads ready once its process has exited

    def close(self, handle: int) -> None:
        if sys.platform == "win32":
            import ctypes

            k32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
            k32.CloseHandle(ctypes.c_void_p(handle))
            return
        os.close(handle)


HANDLES = _Handles()


def _held(token: str) -> dict[int, int]:
    """A handle on each process the scan found, kept only when the process the handle names
    still carries the run's marker, checked after the handle was opened (codex, row 3 of the
    review of 995264c..77fb5b5): a pid the scan found that has since ended and been reused
    is never signalled. Windows can't read another process's environment, so nothing is
    held there (the job's handle ends the run's processes); with no handle to open (a Linux
    kernel before 5.3), nothing is held: no process is signalled by its number alone."""
    found: dict[int, int] = {}
    for pid in _scan(token):
        handle = HANDLES.open(pid)
        if handle is None:
            continue
        if _carries(pid, token):
            found[pid] = handle
        else:
            HANDLES.close(handle)
    return found


def _job_pids(tree: Any) -> list[int]:
    """Windows: the processes in the run's job, read through the job's handle before it is
    ended (`QueryInformationJobObject`, `JobObjectBasicProcessIdList`). Elsewhere, or with
    no job: none."""
    job = getattr(tree, "job", None)
    if sys.platform != "win32" or job is None:
        return []
    import ctypes

    class IdList(ctypes.Structure):
        _fields_ = [
            ("assigned", ctypes.c_ulong),
            ("listed", ctypes.c_ulong),
            ("ids", ctypes.c_size_t * 256),
        ]

    ids = IdList()
    if not job.k32.QueryInformationJobObject(
        job.handle, 3, ctypes.byref(ids), ctypes.sizeof(ids), None
    ):
        return []
    return [int(ids.ids[i]) for i in range(ids.listed)]


def _reap(tree: Any, token: str) -> list[int]:
    """End what a run left and say what that was: the processes still running once pytest
    ended, found by the run's marker (Linux, held by pidfd) or in its job (Windows), then the
    process group or job ended, then each held process signalled through its pidfd, which
    ends one that started a session of its own; it waits until each held one has exited.
    Returns the pids it found. On Windows the job's handle names its processes, so no pid is
    signalled by number; on macOS only the group is ended."""
    held = _held(token)
    in_job = _job_pids(tree)
    tree.kill()
    tree.close()
    try:
        for handle in held.values():
            HANDLES.kill(handle)
        waits.until_sync(
            "every process the run left is gone",
            lambda: all(HANDLES.exited(h) for h in held.values()),
        )
    finally:
        for handle in held.values():
            HANDLES.close(handle)
    return sorted({*held, *in_job})


def _probe(copy: Path, tests: list[str], out: Path, timeout: int) -> Probe:
    from agentgraph.runners.procs import ProcessTree, leader_exited

    out.unlink(missing_ok=True)
    # No bytecode: a mutant of the same size written in the same second as the last run
    # would load the stale .pyc, the code without the mistake (seen in the harness test).
    token = uuid.uuid4().hex
    env = dict(os.environ, MUTANT_PROBE=str(out), PYTHONDONTWRITEBYTECODE="1", **{REAP: token})
    # Each Python child that inherits this environment records an uncaught exception there.
    children = out.with_suffix(".children")
    children.unlink(missing_ok=True)
    env["MUTANT_CHILD"] = str(children)
    env["PYTHONPATH"] = os.pathsep.join(
        p for p in (str(copy / "tests" / "mutant_child"), str(copy / "tests"),
                    env.get("PYTHONPATH", "")) if p
    )  # fmt: skip
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "mutant_probe"]
    # An owned tree (a new session on POSIX, a job on Windows), waited for without reaping
    # its leader, so the group it leads is still its own when what it left is ended.
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        tree = ProcessTree(
            [*cmd, *tests], cwd=str(copy), env=env, stdin=subprocess.DEVNULL,
            stdout=stdout, stderr=stderr,
        )  # fmt: skip
        leader: subprocess.Popen[bytes] = tree.proc  # type: ignore[has-type]  # set in a branch upstream
        try:
            waits.until_sync(
                f"pytest ended within {timeout} s", lambda: leader_exited(leader),
                polls=int(timeout / waits.POLL),
            )  # fmt: skip
        finally:
            reaped = _reap(tree, token)
    returncode = leader.returncode
    lines = out.read_text(encoding="utf-8").splitlines() if out.exists() else []
    found = [json.loads(x) for x in lines if x]
    rows = Probe(r for r in found if "session" not in r)
    rows.reaped = reaped
    found_children = children.read_text(encoding="utf-8").splitlines() if children.exists() else []
    argv = {c["pid"]: c["argv"] for r in rows for c in r.get("children", []) if c.get("argv")}
    rows.children = [json.loads(x) for x in found_children if x]
    for c in rows.children:  # a line written after its test's row has no argv of its own
        c["argv"] = c.get("argv") or argv.get(c.get("pid"), [])
    ends = [r["session"] for r in found if "session" in r]
    if returncode not in NORMAL:
        rows.problem = f"pytest exited {returncode}"
    elif ends != [returncode]:
        rows.problem = (
            f"pytest exited {returncode} without finishing its session"
            if not ends
            else f"pytest exited {returncode}, but its session ended {ends}"
        )
    return rows


@pytest.fixture(scope="session")
def copy(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return make_copy(ROOT, tmp_path_factory.mktemp("mutants") / "repo")


@pytest.fixture(scope="session")
def baseline(copy: Path, request: pytest.FixtureRequest) -> list[dict[str, Any]]:
    """One unchanged run, in the copy, of every test a mutant of this session reruns."""
    targets: set[str] = set()
    for item in request.session.items:
        params = getattr(getattr(item, "callspec", None), "params", {})
        if isinstance(params, dict) and isinstance(params.get("mutant"), dict):
            targets.add(str(params["mutant"]["test"]))
    return _probe(copy, sorted(targets), copy.parent / "baseline.jsonl", timeout=3600)


def test_every_mutant_still_matches_the_code() -> None:
    stale = [
        m["name"]
        for m in MUTANTS
        if (ROOT / m["file"]).read_text(encoding="utf-8").count(m["find"]) != 1
    ]
    assert not stale, (
        f"{stale}: `find` must match its file exactly once. The code moved: update the"
        " mutant in tests/mutants.toml so it still puts the same mistake back"
    )
    odd = [m["name"] for m in MUTANTS if not set(m) <= KEYS or not set(m) >= KEYS - {"expect"}]
    assert not odd, f"{odd}: a mutant has exactly the keys {sorted(KEYS)} (`expect` optional)"
    soft = [why for m in MUTANTS for why in expect_problems(m)]
    assert not soft, soft


def expect_problems(mutant: dict[str, Any]) -> list[str]:
    """Why the mutant's `expect` could let a proof go soft: each entry is one exception
    type, neither broad nor a loading error, and only for a test whose claim is that it
    never happens (its name says so)."""
    expect = mutant.get("expect")
    if expect is None:
        return []
    name = mutant["name"]
    if not isinstance(expect, list) or not expect:
        return [f"{name}: `expect` is a non-empty list of exception type names"]
    found = [
        f"{name}: `expect` names {e!r}, which is broad, a loading error or a wait running out"
        for e in expect
        if not isinstance(e, str) or not e.isidentifier() or e in BROAD | BROKEN | {WAITED}
    ]
    test = mutant["test"].split("::")[-1].split("[")[0]
    if not any(claim in test for claim in CLAIMS):
        found.append(
            f"{name}: `expect` is for a test whose claim is that the exception never"
            f" happens (a name with {' or '.join(CLAIMS)}); {test} makes no such claim:"
            " make it assert instead"
        )
    return found


@pytest.mark.parametrize("mutant", MUTANTS, ids=[m["name"] for m in MUTANTS])
def test_mutant_is_caught(
    copy: Path, baseline: list[dict[str, Any]], mutant: dict[str, Any]
) -> None:
    why = caught(copy, mutant, baseline)
    assert not why, f"{mutant['name']}: {mutant['test']} doesn't count as catching it: {why}"


def test_the_copy_is_a_git_repository_at_this_head(tmp_path: Path) -> None:
    """Codex, PR 3 row 1: the copy had no `.git`, so a rehearsal (which builds the project
    from the template commit) failed there whatever the mutation. The copy is a repository
    at this checkout's HEAD, so a test that needs git works in it as here."""
    from experiment_graph import live_run

    dest = make_copy(ROOT, tmp_path / "repo")
    assert live_run.head(dest) == live_run.head(ROOT)
    assert _git(dest, "cat-file", "-t", live_run.head(ROOT)) == "commit"


def test_the_copy_of_a_shallow_checkout_can_be_cloned(tmp_path: Path) -> None:
    """CI checks out one commit (a shallow clone). The copy fetched that commit without its
    shallow boundary, so its HEAD named a parent it didn't have, and the rehearsals' `git
    clone --no-local` of it died ("Failed to traverse parents"): every live-run mutant was
    refused on Linux CI as not passing unchanged. The copy holds HEAD alone, shallow, here
    as on CI, and can be cloned."""
    up = tmp_path / "up"
    up.mkdir()
    for args in (("init", "-q"), ("config", "user.email", "t@example.invalid")):
        _git(up, *args)
    _git(up, "config", "user.name", "t")
    for n in ("one", "two"):
        (up / "f.txt").write_text(n, encoding="utf-8")
        _git(up, "add", "f.txt")
        _git(up, "commit", "-q", "-m", n)
    shallow = tmp_path / "shallow"
    _git(tmp_path, "clone", "-q", "--depth", "1", up.resolve().as_uri(), str(shallow))
    assert _git(shallow, "rev-parse", "--is-shallow-repository") == "true"
    dest = make_copy(shallow, tmp_path / "copy")
    clone = subprocess.run(
        ["git", "clone", "-q", "--no-local", "--no-checkout", str(dest), str(tmp_path / "c")],
        capture_output=True, text=True, encoding="utf-8",
    )  # fmt: skip
    assert clone.returncode == 0, clone.stderr
    assert _git(tmp_path / "c", "rev-parse", "HEAD") == _git(shallow, "rev-parse", "HEAD")


ENDINGS = """
import pytest
from pathlib import Path

def test_asserts():
    assert 1 == 2

def test_name_error():
    undefined_name  # noqa: F821

def test_value_error():
    raise ValueError("from the code under test")

def test_fails():
    pytest.fail("named")

@pytest.fixture
def broken():
    raise RuntimeError("set-up")

def test_setup(broken):
    pass

def test_passes():
    assert True
"""


def test_a_mutant_counts_only_when_its_test_fails_by_an_assertion(tmp_path: Path) -> None:
    """Codex, PR 4 row 7: a mutant whose test died with `NameError` counted as caught. The
    probe records how each test ended; only an assertion raised in the tests,
    `pytest.fail`, or an exception the mutant names in `expect` counts."""
    (tmp_path / "tests").mkdir()
    shutil.copy(ROOT / "tests" / "mutant_probe.py", tmp_path / "tests" / "mutant_probe.py")
    (tmp_path / "tests" / "test_endings.py").write_text(ENDINGS, encoding="utf-8")
    rows = _probe(tmp_path, ["tests/test_endings.py"], tmp_path / "probe.jsonl", timeout=120)
    t = "tests/test_endings.py::"
    assert judge(rows, t + "test_asserts") == ""
    assert judge(rows, t + "test_fails") == ""
    assert "broke the code's loading" in judge(rows, t + "test_name_error")  # never counts
    assert "ValueError: not an assertion" in judge(rows, t + "test_value_error")
    assert judge(rows, t + "test_value_error", expect=["ValueError"]) == ""
    assert "NameError" in judge(rows, t + "test_name_error", expect=["NameError"])
    assert "not an assertion" in judge(rows, t + "test_value_error", expect=["Exception"])
    assert "set-up or teardown" in judge(rows, t + "test_setup")
    assert judge(rows, t + "test_passes") == "the test passed with the mistake put back"
    assert judge(rows, t + "test_absent") == "the test didn't run"


WAITS_OUT = """
from waits import until_sync


def test_waits_for_what_never_comes():
    until_sync("a state the code never reaches", lambda: False, polls=1)
"""


@pytest.mark.scenario("A target that fails only because a wait ran out is not counted")
def test_a_target_that_fails_only_because_a_wait_ran_out_is_not_counted(tmp_path: Path) -> None:
    """Steering's audit, item 1: `waits` raised `AssertionError` when its polls ran out, so
    a mutant whose only effect was that a state never arrived counted as caught. A target
    that fails that way is named, never counted, whatever `expect` says, and so is a row
    that calls the wait's exception an assertion (each layer holds alone)."""
    (tmp_path / "tests").mkdir()
    for name in ("mutant_probe.py", "waits.py"):
        shutil.copy(ROOT / "tests" / name, tmp_path / "tests" / name)
    (tmp_path / "tests" / "test_w.py").write_text(WAITS_OUT, encoding="utf-8")
    rows = _probe(tmp_path, ["tests/test_w.py"], tmp_path / "probe.jsonl", timeout=120)
    target = "tests/test_w.py::test_waits_for_what_never_comes"
    assert "a wait ran out" in judge(rows, target)
    assert "a wait ran out" in judge(rows, target, expect=[waits.WaitedOut.__name__])
    row = {"nodeid": target, "when": "call", "outcome": "failed", "exception": "WaitedOut"}
    assert "a wait ran out" in judge([{**row, "assertion": True, "in_tests": True}], target)


@pytest.mark.scenario("The wait's exception is no assertion and no expect may name it")
def test_the_waits_exception_is_no_assertion_and_no_expect_may_name_it() -> None:
    """Steering's audit, item 1: the wait's own exception is not an `AssertionError`, and a
    mutant can't name it in `expect` to count a wait that ran out."""
    assert not issubclass(waits.WaitedOut, AssertionError)
    with pytest.raises(waits.WaitedOut, match="never happened: a state never reached"):
        waits.until_sync("a state never reached", lambda: False, polls=1)
    ok = {"name": "m", "test": "t.py::test_reading_never_raises", "expect": ["IndexError"]}
    assert expect_problems(ok) == []
    assert "a wait running out" in " ".join(expect_problems({**ok, "expect": ["WaitedOut"]}))


CHILDREN = """
import subprocess
import sys
from pathlib import Path

CHILD = str(Path(__file__).with_name("child_asserts.py"))


def _child(*argv):
    return subprocess.run([sys.executable, *argv]).returncode


def test_a_child_dies_of_an_import_error():
    assert _child("-c", "from os import no_such_name") == 0


def test_a_child_dies_of_a_value_error():
    assert _child("-c", "raise ValueError('from the code under test')") == 0


def test_a_child_exits_one():
    assert _child("-c", "import sys; sys.exit(1)") == 0


def test_a_child_asserts_in_the_tests():
    assert _child(CHILD) == 0


def test_a_child_given_its_own_env_dies_of_a_value_error():
    import os

    env = {k: v for k, v in os.environ.items() if k not in ("MUTANT_CHILD", "PYTHONPATH")}
    code = "raise ValueError('from the code under test')"
    assert subprocess.run([sys.executable, "-c", code], env=env).returncode == 0
"""


@pytest.mark.scenario("A child's failure counts as a parent's would")
def test_the_probe_sees_how_each_child_the_test_started_ended(tmp_path: Path) -> None:
    """Codex's second round on PR 5, row 1 (a limit until now): the probe saw how the parent
    test failed, not why a child process it started exited, so a target asserting on a
    child's exit code counted the child's failure whatever its cause. Each child's exit
    status and uncaught exception are recorded with the test's row, and a child's failure
    counts as the parent's would: never a loading error, never a wait that ran out, an
    assertion only in the tests, another exception only if `expect` names it; a failure the
    unchanged run's children had too is not the mutant's."""
    tests = tmp_path / "tests"
    shutil.copytree(ROOT / "tests" / "mutant_child", tests / "mutant_child")
    shutil.copy(ROOT / "tests" / "mutant_probe.py", tests / "mutant_probe.py")
    (tests / "test_c.py").write_text(CHILDREN, encoding="utf-8")
    (tests / "child_asserts.py").write_text("assert 1 == 2\n", encoding="utf-8")
    rows = _probe(tmp_path, ["tests/test_c.py"], tmp_path / "probe.jsonl", timeout=120)
    # The run's own file, never one a run around it named (the harness runs this test too).
    assert (tmp_path / "probe.children").is_file()
    t = "tests/test_c.py::test_a_child_"
    exits = {r["nodeid"]: [c.get("returncode") for c in r.get("children", [])] for r in rows}
    names = ("dies_of_an_import_error", "dies_of_a_value_error", "exits_one",
             "asserts_in_the_tests", "given_its_own_env_dies_of_a_value_error")  # fmt: skip
    assert exits == {t + n: [1] for n in names}, exits
    why = judge(rows, t + "dies_of_an_import_error")
    assert "a child it started" in why and "ImportError" in why and "loading" in why, why
    why = judge(rows, t + "dies_of_a_value_error")
    assert "a child it started" in why and "ValueError" in why, why
    assert judge(rows, t + "dies_of_a_value_error", expect=["ValueError"]) == ""
    assert judge(rows, t + "exits_one") == ""  # its exit status is the code's behaviour
    assert judge(rows, t + "asserts_in_the_tests") == ""
    before = failures_of(rows.children)  # as if the unchanged run's children had them
    assert judge(rows, t + "dies_of_a_value_error", before=before) == ""  # not the mutant's
    assert "ImportError" in judge(rows, t + "exits_one", children=rows.children)
    assert "ValueError" in judge(rows, t + "given_its_own_env_dies_of_a_value_error")
    # Through `caught` (the sweep): a child failure the unchanged run had too is not held
    # against the mutant, though there its line came after the test's row (it belongs to
    # no row) and its file sat in a temporary folder numbered afresh in each run; a child
    # failure the unchanged run didn't have still is, also when its line comes late.
    (tmp_path / "calc.py").write_text("VALUE = 1\nLATE = True\n", encoding="utf-8")
    (tests / "test_v.py").write_text(NOISY_CHILD, encoding="utf-8")
    v = "tests/test_v.py::test_value"
    baseline = _probe(tmp_path, [v], tmp_path / "baseline.jsonl", timeout=120)
    assert [r["outcome"] for r in baseline] == ["passed"], baseline
    assert [(c["exception"], Path(c["file"]).name) for c in baseline.children] == [
        ("ValueError", "noise.py")
    ], baseline.children
    assert not failures_of(baseline[0]["children"]), "the line came after the test's row"
    mutant = {"name": "m", "file": "calc.py", "find": "VALUE = 1\nLATE = True"}
    assert caught(tmp_path, {**mutant, "replace": "VALUE = 2\nLATE = False", "test": v},
                  baseline) == ""  # fmt: skip
    noisier = {**mutant, "replace": "VALUE = 2\nLATE = True\nRAISE = 'TypeError'"}
    why = caught(tmp_path, {**noisier, "test": v}, baseline)
    assert "a child it started" in why and "TypeError" in why, why
    assert "(?)" not in why, why  # its argv, found by its pid though its line came late


NOISY_CHILD = """
import subprocess
import sys

import pytest

import calc


@pytest.fixture
def held():
    procs = []
    yield procs
    for p in procs:  # a held child reads its stdin to the end, then dies: after the call row
        p.stdin.close()
        p.wait()


def test_value(held, tmp_path):
    # The child dies in the unchanged run too, from a file in this run's own temporary
    # folder; the test doesn't look at how it ended.
    script = tmp_path / "noise.py"
    kind = getattr(calc, "RAISE", "ValueError")
    script.write_text(f"import sys\\nsys.stdin.read()\\nraise {kind}('noise')\\n")
    if calc.LATE:
        held.append(subprocess.Popen([sys.executable, str(script)], stdin=subprocess.PIPE))
    else:
        subprocess.run([sys.executable, str(script)], input=b"")
    assert calc.VALUE == 1
"""


def test_a_child_under_two_harnesses_records_its_failure_once(tmp_path: Path) -> None:
    """The sweep's run before a push at 11aa07e7: the harness runs its own tests inside a copy,
    so a child there has two `mutant_child` folders on `PYTHONPATH`, the copy's and the outer
    run's. Each hook ran the other as the `sitecustomize` it shadows, back and forth, and each
    load added a hook: one child's failure was written 245 times. A child's failure is written
    once, and the hook never runs another copy of itself."""
    outer, inner = tmp_path / "outer", tmp_path / "inner"
    for d in (outer, inner):
        shutil.copytree(ROOT / "tests" / "mutant_child", d / "mutant_child")
    other = tmp_path / "system"
    other.mkdir()
    (other / "sitecustomize.py").write_text(
        "import os\nopen(os.environ['MUTANT_CHILD'] + '.system', 'a').write('ran\\n')\n",
        encoding="utf-8",
    )
    record = tmp_path / "children"
    path = os.pathsep.join(str(d) for d in (inner / "mutant_child", outer / "mutant_child", other))
    env = {**os.environ, "MUTANT_CHILD": str(record), "PYTHONPATH": path}
    code = "raise ValueError('once')"
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    assert done.returncode == 1 and "ValueError: once" in done.stderr, done.stderr
    rows = [json.loads(x) for x in record.read_text(encoding="utf-8").splitlines()]
    assert [r["exception"] for r in rows] == ["ValueError"], rows
    # The system's own sitecustomize, shadowed by both, still runs, once.
    assert Path(str(record) + ".system").read_text(encoding="utf-8") == "ran\n"


UNCHANGED_FAILS = """
def test_clones():
    raise RuntimeError("cloning the template failed: Failed to traverse parents of commit")


def test_never_collected(missing_fixture):
    pass
"""


def test_a_target_that_fails_unchanged_is_shown_with_its_own_failure(tmp_path: Path) -> None:
    """Steering, after CI at 62ff88a: an unchanged target that failed in the copy was named
    with "doesn't pass unchanged" and its id alone, so the cause had to be reproduced by
    hand. The refusal carries the last lines of the target's own report, which CI keeps."""
    (tmp_path / "tests").mkdir()
    shutil.copy(ROOT / "tests" / "mutant_probe.py", tmp_path / "tests" / "mutant_probe.py")
    (tmp_path / "tests" / "test_u.py").write_text(UNCHANGED_FAILS, encoding="utf-8")
    rows = _probe(tmp_path, ["tests/test_u.py"], tmp_path / "probe.jsonl", timeout=120)
    mutant = {"name": "m", "file": "tests/test_u.py", "find": "x", "replace": "y"}
    why = caught(tmp_path, {**mutant, "test": "tests/test_u.py::test_clones"}, rows)
    assert "doesn't pass unchanged" in why
    assert "RuntimeError: cloning the template failed: Failed to traverse parents" in why
    why = caught(tmp_path, {**mutant, "test": "tests/test_u.py::test_never_collected"}, rows)
    assert "fixture 'missing_fixture' not found" in why


CALC = """
def add(a, b):
    return a + b


def scale(x):
    return 2 * x
"""
CALC_TESTS = """
from calc import add, scale


def test_add():
    assert add(1, 2) == 3


def test_add_wrong_unchanged():
    assert add(1, 1) == 3


def test_scale_checks_nothing():
    scale(2)
"""
FIXTURE_MUTANTS = {
    "caught": ("return a + b", "return a - b", "test_add"),
    "dies by NameError": ("return a + b", "return a + c", "test_add"),
    "does not compile": ("return a + b", "return a +", "test_add"),
    "its test fails unchanged": ("return a + b", "return a - b", "test_add_wrong_unchanged"),
    "its test passes with the mutant": (
        "return 2 * x",
        "return 3 * x",
        "test_scale_checks_nothing",
    ),
    "its test fails by the code raising": ("return a + b", "return a + int('b')", "test_add"),
}


ENDS_EARLY = """
import os

import pytest

import calc


@pytest.fixture
def ends_early():
    yield
    if calc.VALUE != 1:
        os._exit(1)  # after the failure is reported: pytest never finishes its session


def test_value(ends_early):
    assert calc.VALUE == 1, "the value changed"


def test_ok():
    assert True


def test_killed():
    os._exit(0)
"""


@pytest.mark.scenario("A session that did not end normally counts for nothing")
def test_a_session_that_did_not_end_normally_counts_for_nothing(tmp_path: Path) -> None:
    """Codex's second round on PR 5, row 2: the harness read the probe's rows whatever
    became of the pytest that wrote them, so an unchanged run or a catch could count from
    a session that died before it finished. A report counts only from a session that
    ended normally (exit 0 or 1, with the probe's record of its own end, at the same
    status); otherwise the mutant is not caught, and the reason says so."""
    (tmp_path / "tests").mkdir()
    shutil.copy(ROOT / "tests" / "mutant_probe.py", tmp_path / "tests" / "mutant_probe.py")
    (tmp_path / "calc.py").write_text("VALUE = 1\n", encoding="utf-8")
    (tmp_path / "tests" / "test_ends.py").write_text(ENDS_EARLY, encoding="utf-8")
    t = "tests/test_ends.py::"
    mutant = {"name": "m", "file": "calc.py", "find": "VALUE = 1", "replace": "VALUE = 2"}
    # The catch: test_value fails by its assertion, then its fixture ends the process.
    targets = [t + "test_value"]
    baseline = _probe(tmp_path, targets, tmp_path / "baseline.jsonl", timeout=120)
    assert [r["outcome"] for r in baseline] == ["passed"], baseline
    (tmp_path / "calc.py").write_text("VALUE = 2\n", encoding="utf-8")
    rows = _probe(tmp_path, targets, tmp_path / "m.jsonl", timeout=120)
    (tmp_path / "calc.py").write_text("VALUE = 1\n", encoding="utf-8")
    assert judge(rows, t + "test_value") == "", "the row alone looks like a catch"
    why = caught(tmp_path, {**mutant, "test": t + "test_value"}, baseline)
    assert "didn't end normally" in why, why
    # The unchanged run: test_ok passes, then test_killed ends the process.
    unchanged = _probe(tmp_path, [t + "test_ok", t + "test_killed"], tmp_path / "u.jsonl",
                       timeout=120)  # fmt: skip
    why = caught(tmp_path, {**mutant, "test": t + "test_ok"}, unchanged)
    assert "didn't end normally" in why, why


def test_the_harness_counts_only_real_catches(tmp_path: Path) -> None:
    """Steering, 2026-12-11: the harness's rule is itself under test. On a small repo: a
    mutant that dies by `NameError` or doesn't compile, one whose test fails unchanged,
    one whose test passes with it, and one whose test fails by the code raising are each
    NOT caught; only the honest one is."""
    (tmp_path / "tests").mkdir()
    shutil.copy(ROOT / "tests" / "mutant_probe.py", tmp_path / "tests" / "mutant_probe.py")
    (tmp_path / "calc.py").write_text(CALC, encoding="utf-8")
    (tmp_path / "tests" / "test_calc.py").write_text(CALC_TESTS, encoding="utf-8")
    mutants = {
        name: {
            "name": name,
            "file": "calc.py",
            "find": f,
            "replace": r,
            "test": f"tests/test_calc.py::{t}",
        }
        for name, (f, r, t) in FIXTURE_MUTANTS.items()
    }
    targets = sorted({m["test"] for m in mutants.values()})
    baseline = _probe(tmp_path, targets, tmp_path / "baseline.jsonl", timeout=120)
    why = {name: caught(tmp_path, m, baseline) for name, m in mutants.items()}
    assert why["caught"] == "", why
    assert "breaks the code's loading" in why["dies by NameError"], why
    assert "F821" in why["dies by NameError"], why
    assert "SyntaxError" in why["does not compile"], why
    assert "doesn't pass unchanged" in why["its test fails unchanged"], why
    assert why["its test passes with the mutant"] == "the test passed with the mistake put back"
    assert "ValueError: not an assertion" in why["its test fails by the code raising"], why
    assert (tmp_path / "calc.py").read_text(encoding="utf-8") == CALC  # put back


def test_an_expect_that_could_go_soft_is_refused() -> None:
    """Steering, 2026-12-11: `expect` names one exception type, for a test whose claim is
    that it never happens; never a broad type or a loading error."""
    ok = {"name": "m", "test": "t.py::test_reading_never_raises[x]", "expect": ["IndexError"]}
    assert expect_problems(ok) == []
    assert expect_problems({**ok, "expect": ["Exception"]})
    assert expect_problems({**ok, "expect": ["NameError"]})
    assert expect_problems({**ok, "expect": []})
    assert expect_problems({**ok, "test": "t.py::test_the_budget_goes_nowhere"})


LEAVES = """
import os
import subprocess
import sys
from pathlib import Path

HOLD = [sys.executable, "-c", "import threading; threading.Event().wait()"]
QUIET = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
APART = (
    {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    if sys.platform == "win32"
    else {"start_new_session": True}
)


def test_leaves_children():
    same = subprocess.Popen(HOLD, **QUIET)
    apart = subprocess.Popen(HOLD, **QUIET, **APART)
    Path(os.environ["LEFT_PIDS"]).write_text(f"{same.pid} {apart.pid}", encoding="utf-8")
"""


def _end(pid: int) -> None:
    """Stop a process this test started and the harness left running (the red run)."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, check=False)
    else:
        os.kill(pid, 9)


class _NoTree:
    """A process tree with nothing in it: the reaper's group and job steps do nothing."""

    job = None

    def kill(self) -> None:
        pass

    def close(self) -> None:
        pass


@pytest.mark.scenario("The reaper never signals a pid that no longer carries the run's marker")
def test_the_reaper_never_signals_a_pid_that_no_longer_carries_the_runs_marker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Codex, row 3 of the review of 995264c..77fb5b5: the reaper signalled the pids its
    scan found later, by number, and a pid can be reused. A pid the scan found that now
    belongs to a process without the run's marker (here, one that never had it) is left
    alone: the reaper takes a handle on the process (a pidfd on Linux, a process handle on
    Windows) and checks the marker again once it holds it, and signals only through that
    handle. The scan is stood in for, so the same claim is checked on both systems."""
    other = subprocess.Popen(
        [sys.executable, "-c", "import threading; threading.Event().wait()"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    try:
        monkeypatch.setattr(sys.modules[__name__], "_scan", lambda token: [other.pid])
        assert _reap(_NoTree(), uuid.uuid4().hex) == []
        assert other.poll() is None, "the reaper ended a process that wasn't the run's"
    finally:
        other.kill()
        other.wait()


@pytest.mark.scenario("A test's children don't outlive the harness's run")
def test_a_tests_children_dont_outlive_the_harnesss_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A local run before a push left 37 processes running over a day: a mutant broke the
    live-run driver's tree kill, and the kill test's grandchild outlived the harness's run.
    A target test here starts two children and returns, one in its process group and one
    in a session (a process group on Windows) of its own, as the driver's child is; once
    the harness's run of it ends, neither is running (waited for within a bounded number
    of polls, since Windows ends a job's processes asynchronously)."""
    from agentgraph.runners.procs import pid_alive

    (tmp_path / "tests").mkdir()
    shutil.copy(ROOT / "tests" / "mutant_probe.py", tmp_path / "tests" / "mutant_probe.py")
    (tmp_path / "tests" / "test_leaves.py").write_text(LEAVES, encoding="utf-8")
    left = tmp_path / "pids.txt"
    monkeypatch.setenv("LEFT_PIDS", str(left))
    rows = _probe(tmp_path, ["tests/test_leaves.py"], tmp_path / "p.jsonl", timeout=120)
    pids = [int(p) for p in left.read_text(encoding="utf-8").split()]
    try:
        assert [r["outcome"] for r in rows] == ["passed"], rows
        assert len(pids) == 2, pids
        # Codex, row 4 of the review of 995264c..77fb5b5: a state, not a wait running out.
        # The reaper records each process the run left that it found alive once pytest
        # ended (Linux: by the run's marker; Windows: in the run's job), then ends it.
        if sys.platform in ("linux", "win32"):
            assert set(pids) <= set(rows.reaped), (pids, rows.reaped)
        # Bounded: on Windows the job's termination is asynchronous, so "gone" may follow
        # the run's end by a moment; a child the harness left running is never gone.
        waits.until_sync(
            f"the children {pids} the run left are gone",
            lambda: not any(pid_alive(p) for p in pids),
        )
    finally:
        for pid in pids:
            if pid_alive(pid):
                _end(pid)
