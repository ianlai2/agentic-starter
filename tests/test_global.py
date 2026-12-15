"""global/: install.sh against a temporary HOME, and the proof-gate Stop hook.

install.sh only ever runs here with HOME set to a temporary folder and CLAUDE_CONFIG_DIR
removed, so no test touches a real ~/.claude. The hook runs with a stand-in checker
(PROOF_GATE_CHECKER) that records how it was called and answers as told; the checker's own
rules are tested in tests/test_check_proofs.py, `--any-layout` included.

Can't see: Claude Code itself reading settings.json or acting on the hook's exit code (the
hook's contract is taken from Claude Code's hooks reference), a real lake, dafny or TLC run
through the hook.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from adopt_helpers import bash
from paths import REPO_ROOT

GLOBAL = REPO_ROOT / "global"
INSTALL = GLOBAL / "install.sh"
HOOK = GLOBAL / "hooks" / "proof-gate.sh"
SECTION = (GLOBAL / "CLAUDE.md.section").read_text(encoding="utf-8")
BAK = ".pre-proof-verification"
START = "<!-- proof-verification:start -->"


def _env(home: Path, **extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}
    env["HOME"] = str(home)
    env.update(extra)
    return env


def _install(home: Path, *args: str, **extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [bash(), INSTALL.as_posix(), *args],
        capture_output=True,
        text=True,
        env=_env(home, **extra),
        check=False,
    )


def _snapshot(home: Path) -> dict[str, bytes]:
    return {
        p.relative_to(home).as_posix(): p.read_bytes()
        for p in sorted(home.rglob("*"))
        if p.is_file()
    }


def _stop_commands(settings: dict[str, Any]) -> list[str]:
    return [h["command"] for g in settings.get("hooks", {}).get("Stop", []) for h in g["hooks"]]


def _ours(settings: dict[str, Any]) -> list[str]:
    return [c for c in _stop_commands(settings) if "proof-gate.sh" in c]


EXISTING: dict[str, Any] = {
    "model": "something",
    "hooks": {
        "Stop": [{"hooks": [{"type": "command", "command": "echo mine"}]}],
        "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "true"}]}],
    },
}
MINE = "# My notes\n\nkeep this line\n"


def _home_with_files(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / "settings.json").write_text(json.dumps(EXISTING, indent=2) + "\n", "utf-8")
    (home / ".claude" / "CLAUDE.md").write_text(MINE, "utf-8")
    return home


def _refuses_without_jq(home: Path) -> bool:
    """On a system with no jq: install.sh refused, said why, and wrote nothing."""
    before = _snapshot(home)
    ran = _install(home)
    return ran.returncode != 0 and "jq is needed" in ran.stderr and _snapshot(home) == before


@pytest.mark.scenario("Install merges the proof gate and keeps what was there")
def test_install_into_an_empty_home_adds_the_hook_section_skill_and_checker(
    tmp_path: Path,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    if shutil.which("jq") is None:
        assert _refuses_without_jq(home)
        return
    ran = _install(home)
    assert ran.returncode == 0, ran.stderr
    claude = home / ".claude"
    settings = json.loads((claude / "settings.json").read_text("utf-8"))
    assert len(_stop_commands(settings)) == 1 and len(_ours(settings)) == 1
    group = settings["hooks"]["Stop"][0]["hooks"][0]
    assert group["type"] == "command" and group["timeout"] == 3600
    assert (claude / "CLAUDE.md").read_text("utf-8") == SECTION
    assert (claude / "skills" / "prove" / "SKILL.md").read_bytes() == (
        GLOBAL / "skills" / "prove" / "SKILL.md"
    ).read_bytes()
    assert (claude / "hooks" / "proof-gate.sh").read_bytes() == HOOK.read_bytes()
    assert (claude / "proof-gate" / "check_proofs.py").read_bytes() == (
        REPO_ROOT / "scripts" / "check_proofs.py"
    ).read_bytes()
    assert not [p for p in _snapshot(home) if p.endswith(BAK)], "nothing existed to back up"
    if os.name == "posix":
        assert os.access(claude / "hooks" / "proof-gate.sh", os.X_OK)
    else:
        assert "bash " in group["command"], "on Windows the hook runs through bash, not +x"


@pytest.mark.scenario("Install merges the proof gate and keeps what was there")
@pytest.mark.scenario("A second install changes nothing")
@pytest.mark.scenario("Uninstall removes only what install added")
def test_install_keeps_other_hooks_runs_twice_unchanged_and_uninstalls_cleanly(
    tmp_path: Path,
) -> None:
    home = _home_with_files(tmp_path)
    claude = home / ".claude"
    original_settings = (claude / "settings.json").read_bytes()
    if shutil.which("jq") is None:
        assert _refuses_without_jq(home)
        return
    assert _install(home).returncode == 0
    settings = json.loads((claude / "settings.json").read_text("utf-8"))
    assert _stop_commands(settings)[0] == "echo mine"
    assert len(_ours(settings)) == 1
    assert settings["model"] == "something"
    assert settings["hooks"]["PreToolUse"] == EXISTING["hooks"]["PreToolUse"]
    md = (claude / "CLAUDE.md").read_text("utf-8")
    assert md.startswith(MINE) and md.count(START) == 1 and md.endswith(SECTION)
    assert (claude / ("settings.json" + BAK)).read_bytes() == original_settings
    assert (claude / ("CLAUDE.md" + BAK)).read_text("utf-8") == MINE

    once = _snapshot(home)
    again = _install(home)
    assert again.returncode == 0
    assert _snapshot(home) == once, "a second install wrote or backed up something"
    assert "wrote" not in again.stdout and "saved" not in again.stdout

    gone = _install(home, "--uninstall")
    assert gone.returncode == 0, gone.stderr
    assert json.loads((claude / "settings.json").read_text("utf-8")) == EXISTING
    assert (claude / "CLAUDE.md").read_text("utf-8") == MINE
    for installed in ("hooks/proof-gate.sh", "proof-gate/check_proofs.py", "skills/prove/SKILL.md"):
        assert not (claude / installed).exists(), installed
    assert (claude / ("settings.json" + BAK)).exists() and (claude / ("CLAUDE.md" + BAK)).exists()


@pytest.mark.scenario("A second install changes nothing")
def test_a_new_section_replaces_the_marked_block_in_place(tmp_path: Path) -> None:
    home = _home_with_files(tmp_path)
    md = home / ".claude" / "CLAUDE.md"
    md.write_text(
        MINE + "\n" + START + "\nan old section\n<!-- proof-verification:end -->\n\n# After\n",
        "utf-8",
    )
    if shutil.which("jq") is None:
        assert _refuses_without_jq(home)
        return
    assert _install(home).returncode == 0
    text = md.read_text("utf-8")
    assert text == MINE + "\n" + SECTION + "\n# After\n"
    backup = home / ".claude" / ("CLAUDE.md" + BAK)
    first = backup.read_bytes()
    assert b"an old section" in first
    md.write_text(text.replace("## Proof verification", "## Edited since"), "utf-8")
    assert _install(home).returncode == 0
    assert md.read_text("utf-8") == text
    assert backup.read_bytes() == first, "the backup is the file before the first install"


@pytest.mark.scenario("A second install changes nothing")
def test_a_claude_md_with_windows_line_endings_is_recognised(tmp_path: Path) -> None:
    """A CLAUDE.md with CRLF lines (a Windows editor, or the section checked out with CRLF
    on Windows): the markers are found, so the section is replaced, never added twice, and
    uninstall takes it out."""
    home = _home_with_files(tmp_path)
    md = home / ".claude" / "CLAUDE.md"
    crlf = (MINE + "\n" + SECTION + "\n# After\n").replace("\n", "\r\n")
    md.write_bytes(crlf.encode("utf-8"))
    if shutil.which("jq") is None:
        assert _refuses_without_jq(home)
        return
    assert _install(home).returncode == 0
    once = md.read_bytes()
    assert once.count(START.encode()) == 1
    assert _install(home).returncode == 0
    assert md.read_bytes() == once
    assert _install(home, "--uninstall").returncode == 0
    left = md.read_bytes().replace(b"\r\n", b"\n").decode("utf-8")
    assert left == MINE + "\n# After\n"


TEXT_MODE_AWK = r"""#!/bin/sh
# Stand-in for Git for Windows's awk, which reads files in text mode: each CR LF reaches
# the program as LF. Every file argument, and a -v f=<file>, is read with its CRs dropped.
here=$(cd "$(dirname "$0")" && pwd)
PATH=$(printf '%s' "$PATH" | tr ':' '\n' | grep -vxF "$here" | paste -sd: -)
real=$(command -v awk)
d=$(mktemp -d)
n=0
for a in "$@"; do
  n=$((n + 1))
  case "$a" in
    f=*) [ -f "${a#f=}" ] && { tr -d '\r' < "${a#f=}" > "$d/$n"; a="f=$d/$n"; } ;;
    *) [ -f "$a" ] && { tr -d '\r' < "$a" > "$d/$n"; a="$d/$n"; } ;;
  esac
  set -- "$@" "$a"
  shift
done
exec "$real" "$@"
"""


@pytest.mark.scenario("A second install changes nothing")
def test_install_keeps_a_files_line_endings_where_awk_reads_in_text_mode(
    tmp_path: Path,
) -> None:
    """CI on Windows: Git for Windows's awk dropped the CRs of a CRLF CLAUDE.md, so the
    second install rewrote the file the first had appended to. Install and uninstall copy
    text byte for byte, never through awk."""
    home = _home_with_files(tmp_path)
    md = home / ".claude" / "CLAUDE.md"
    original = MINE.replace("\n", "\r\n").encode("utf-8")
    md.write_bytes(original)
    shim = tmp_path / "shim"
    shim.mkdir()
    (shim / "awk").write_text(TEXT_MODE_AWK, encoding="utf-8", newline="\n")
    (shim / "awk").chmod(0o755)
    path = str(shim) + os.pathsep + os.environ.get("PATH", "")
    if shutil.which("jq") is None:
        assert _refuses_without_jq(home)
        return
    assert _install(home, PATH=path).returncode == 0
    once = _snapshot(home)
    assert md.read_bytes().startswith(original)
    assert _install(home, PATH=path).returncode == 0
    assert _snapshot(home) == once, "a second install rewrote a file"
    assert _install(home, "--uninstall", PATH=path).returncode == 0
    assert md.read_bytes() == original


STRICT_HEAD = r"""#!/bin/sh
# Stand-in for a head (older BSD and macOS) that refuses a count of 0.
here=$(cd "$(dirname "$0")" && pwd)
PATH=$(printf '%s' "$PATH" | tr ':' '\n' | grep -vxF "$here" | paste -sd: -)
for a in "$@"; do
  case "$a" in 0|-n0) echo "head: illegal line count -- 0" >&2; exit 1 ;; esac
done
exec "$(command -v head)" "$@"
"""


@pytest.mark.scenario("A second install changes nothing")
@pytest.mark.scenario("Uninstall removes only what install added")
def test_a_section_on_the_first_line_needs_no_zero_line_head(tmp_path: Path) -> None:
    """A CLAUDE.md that install.sh created starts with the marker, so the lines before it
    are none; a head that refuses `-n 0` must not stop a second install or the uninstall."""
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    shim = tmp_path / "shim"
    shim.mkdir()
    (shim / "head").write_text(STRICT_HEAD, encoding="utf-8", newline="\n")
    (shim / "head").chmod(0o755)
    path = str(shim) + os.pathsep + os.environ.get("PATH", "")
    if shutil.which("jq") is None:
        assert _refuses_without_jq(home)
        return
    assert _install(home, PATH=path).returncode == 0
    md = home / ".claude" / "CLAUDE.md"
    assert md.read_text("utf-8").startswith(START)
    once = _snapshot(home)
    again = _install(home, PATH=path)
    assert again.returncode == 0, again.stderr
    assert _snapshot(home) == once
    gone = _install(home, "--uninstall", PATH=path)
    assert gone.returncode == 0, gone.stderr
    assert not md.exists()
    assert _ours(json.loads((home / ".claude" / "settings.json").read_text("utf-8"))) == []


@pytest.mark.scenario("Install refuses before writing anything")
@pytest.mark.parametrize(
    ("settings", "claude_md", "extra", "says"),
    [
        ("{not json", MINE, {}, "is not a JSON object"),
        ('{"hooks": {"Stop": {"oops": 1}}}', MINE, {}, "is not a JSON object"),
        ("[1, 2]", MINE, {}, "is not a JSON object"),
        (None, MINE + START + "\n" + START + "\n", {}, "2 start and 0 end"),
        (None, "<!-- proof-verification:end -->\n" + START + "\n", {}, "end marker before"),
        (None, MINE, {"JQ": "no-such-jq-here"}, "jq is needed"),
    ],
    ids=["invalid-json", "stop-not-a-list", "not-an-object", "two-starts", "end-first", "no-jq"],
)
def test_install_refuses_and_changes_nothing(
    tmp_path: Path, settings: str | None, claude_md: str, extra: dict[str, str], says: str
) -> None:
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    if settings is not None:
        (home / ".claude" / "settings.json").write_text(settings, "utf-8")
    (home / ".claude" / "CLAUDE.md").write_text(claude_md, "utf-8")
    before = _snapshot(home)
    ran = _install(home, **extra)
    assert ran.returncode != 0
    assert says in ran.stderr or (shutil.which("jq") is None and "jq is needed" in ran.stderr)
    assert "nothing was changed" in ran.stderr
    assert _snapshot(home) == before


@pytest.mark.scenario("Uninstall removes only what install added")
def test_uninstall_leaves_a_file_changed_since_install_and_dry_run_writes_nothing(
    tmp_path: Path,
) -> None:
    home = _home_with_files(tmp_path)
    before = _snapshot(home)
    dry = _install(home, "--dry-run")
    if shutil.which("jq") is None:
        assert dry.returncode != 0 and "jq is needed" in dry.stderr
    else:
        assert dry.returncode == 0 and "wrote" in dry.stdout
    assert _snapshot(home) == before
    if shutil.which("jq") is None:
        assert _refuses_without_jq(home)
        return
    assert _install(home).returncode == 0
    skill = home / ".claude" / "skills" / "prove" / "SKILL.md"
    skill.write_text(skill.read_text("utf-8") + "\nmy own note\n", "utf-8")
    gone = _install(home, "--uninstall")
    assert gone.returncode == 0
    assert "my own note" in skill.read_text("utf-8")
    assert "SKILL.md: it changed since install.sh wrote it" in gone.stdout


# ------------------------------------------------------------------------ the Stop hook

FAKE_CHECKER = """
import json, os, sys
with open(os.environ["FAKE_ARGS"], "a", encoding="utf-8") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
sys.stdout.write(os.environ.get("FAKE_OUT", "check_proofs: proved\\n"))
sys.exit(int(os.environ.get("FAKE_CODE", "0")))
"""


def _repo(tmp_path: Path, files: dict[str, str]) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, "utf-8")
    return root


def _hook(
    tmp_path: Path, cwd: Path, *, again: bool = False, **extra: str
) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
    checker = tmp_path / "fake_checker.py"
    checker.write_text(FAKE_CHECKER, "utf-8")
    calls = tmp_path / "calls.jsonl"
    calls.unlink(missing_ok=True)
    settings = {
        "PROOF_GATE_CHECKER": checker.as_posix(),
        "PROOF_GATE_PYTHON": Path(sys.executable).as_posix(),
        "FAKE_ARGS": str(calls),
    }
    env = _env(tmp_path / "home", **{**settings, **extra})
    stdin = json.dumps({"cwd": cwd.as_posix(), "stop_hook_active": again, "session_id": "t"})
    ran = subprocess.run(
        [bash(), HOOK.as_posix()],
        input=stdin,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    seen = (
        [json.loads(line) for line in calls.read_text("utf-8").splitlines()]
        if calls.exists()
        else []
    )
    return ran, seen


@pytest.mark.scenario("The proof gate passes a repository with no proofs")
@pytest.mark.parametrize(
    "files",
    [
        {"README.md": "hi\n"},
        {"spec/Lonely.tla": "---- MODULE Lonely ----\n====\n"},
        {"node_modules/pkg/a.dfy": "lemma L() {}\n", ".lake/x/lakefile.toml": ""},
    ],
    ids=["nothing", "tla-without-cfg", "only-in-pruned-folders"],
)
def test_the_gate_passes_a_repository_with_no_proofs_without_checking(
    tmp_path: Path, files: dict[str, str]
) -> None:
    root = _repo(tmp_path, files)
    ran, calls = _hook(tmp_path, root, FAKE_CODE="1")
    assert ran.returncode == 0 and ran.stdout == "" and ran.stderr == ""
    assert calls == [], "the checker ran in a repository without proofs"


@pytest.mark.scenario("The proof gate blocks until the checker passes")
@pytest.mark.parametrize(
    ("files", "full"),
    [
        ({"proofs/PROPERTIES.md": "| Id |\n", "src/x.py": ""}, True),
        ({"proofs/notes.txt": ""}, False),
        ({"math/lakefile.toml": 'name = "m"\n'}, False),
        ({"tla/Spec.tla": "---- MODULE Spec ----\n====\n", "tla/Spec.cfg": ""}, False),
        ({"core/a.dfy": "lemma L() {}\n"}, False),
    ],
    ids=["properties", "proofs-folder", "lakefile", "tla-with-cfg", "dafny"],
)
def test_the_gate_runs_the_checker_on_the_repository_top_and_blocks_on_failure(
    tmp_path: Path, files: dict[str, str], full: bool
) -> None:
    root = _repo(tmp_path, files)
    sub = root / "deep" / "er"
    sub.mkdir(parents=True)
    ok, calls = _hook(tmp_path, sub)
    assert ok.returncode == 0, ok.stderr
    assert len(calls) == 1
    args = calls[0]
    assert Path(args[args.index("--root") + 1]).resolve() == root.resolve()
    assert ("--any-layout" not in args) is full

    out = "".join(f"line {i}\n" for i in range(40)) + "    [rule 1] dafny: dafny verify exited 4\n"
    bad, calls = _hook(tmp_path, sub, FAKE_CODE="1", FAKE_OUT=out)
    assert bad.returncode == 2 and len(calls) == 1
    assert "dafny verify exited 4" in bad.stderr and "line 39" in bad.stderr
    assert "line 5\n" not in bad.stderr, "only the checker's last lines are shown"
    assert "never the statements" in bad.stderr
    again, _ = _hook(tmp_path, sub, again=True, FAKE_CODE="1", FAKE_OUT=out)
    assert again.returncode == 2, "a proof that fails blocks again; Claude Code caps the loop"


MISSING = (
    "check_proofs: failed\n  problems:\n    [rule missing tool] dafny: dafny is not installed\n"
)


@pytest.mark.scenario("A missing checker is reported, never passed")
def test_a_missing_tool_blocks_first_then_tells_the_user_nothing_was_checked(
    tmp_path: Path,
) -> None:
    root = _repo(tmp_path, {"core/a.dfy": "lemma L() {}\n"})
    first, _ = _hook(tmp_path, root, FAKE_CODE="1", FAKE_OUT=MISSING)
    assert first.returncode == 2 and "dafny is not installed" in first.stderr
    again, _ = _hook(tmp_path, root, again=True, FAKE_CODE="1", FAKE_OUT=MISSING)
    assert again.returncode == 0
    message = json.loads(again.stdout)["systemMessage"]
    assert "dafny is not installed" in message and "NOT checked" in message
    mixed = MISSING + "    [rule 2] core/a.dfy:1: `assume` is an escape hatch\n"
    both, _ = _hook(tmp_path, root, again=True, FAKE_CODE="1", FAKE_OUT=mixed)
    assert both.returncode == 2, "a missing tool beside a real failure still blocks"


@pytest.mark.scenario("A missing checker is reported, never passed")
def test_no_python_or_no_checker_is_reported_never_passed(tmp_path: Path) -> None:
    root = _repo(tmp_path, {"core/a.dfy": "lemma L() {}\n"})
    first, calls = _hook(tmp_path, root, PROOF_GATE_PYTHON="no-such-python-here")
    assert first.returncode == 2 and "Missing tool: python3" in first.stderr and calls == []
    again, _ = _hook(tmp_path, root, again=True, PROOF_GATE_PYTHON="no-such-python-here")
    assert again.returncode == 0 and "NOT checked" in json.loads(again.stdout)["systemMessage"]
    gone, _ = _hook(tmp_path, root, PROOF_GATE_CHECKER=(tmp_path / "nowhere.py").as_posix())
    assert gone.returncode == 2 and "is missing" in gone.stderr
