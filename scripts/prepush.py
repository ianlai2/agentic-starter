"""The run before a push, and the pre-push hook that asks for it.

    python scripts/prepush.py run [REV]   # every shard from a depth-1 clone of REV
    python scripts/prepush.py install     # opt-in: the pre-push hook below, in this clone
    python scripts/prepush.py check       # the hook itself: git passes the pushed refs

`run` clones the commit to be pushed at depth 1 (as CI's checkout is), runs every
shard in it (`TEST_SHARD`, three groups at a time, as `tests/shards.py` splits them), and
records the result against that commit id in the repository's git folder
(`prepush/<sha>.json`). It is green only when every shard exits 0 and their passed counts
add up to the whole suite collected in the same clone. A test that passes alone and fails
in its whole shard (four times on this stack: the commit was made after running only the
tests near the change) is caught here, before the push, and not by CI after it.

`check` refuses a push of any commit with no green record, naming the command that makes
one. What it can't enforce: a hook runs only in a clone where someone ran `install`, and
`git push --no-verify` skips it; the record is a file anyone with the clone can write; and
the shards run on this machine's system only. CI, on both systems, stays the check that
counts; this only keeps a push from being the first whole run.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

# Run in parallel as CI runs them, one group per worker, the shards of a group in turn.
GROUPS: tuple[tuple[str, ...], ...] = (
    ("graph-1", "mutants-3"),
    ("live", "rest", "mutants-2"),
    ("graph-2", "mutants-1"),
    ("mutants-4",),
)
ZERO = "0" * 40
HOOK = (
    "#!/bin/sh\n# installed by scripts/prepush.py install\n"
    "exec '{python}' '{script}' check \"$@\"\n"
)


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", check=True
    ).stdout.strip()


def records(repo: Path) -> Path:
    """Where the results are kept: the git folder every worktree of `repo` shares."""
    common = Path(_git(repo, "rev-parse", "--git-common-dir"))
    return (common if common.is_absolute() else repo / common) / "prepush"


def counts(output: str) -> dict[str, int]:
    """pytest's last summary line, as numbers: {'passed': 83, 'failed': 1, ...}."""
    found = re.findall(r"(\d+) (passed|failed|errors?|skipped|xfailed|xpassed)", output)
    return {word.rstrip("s") if word.startswith("error") else word: int(n) for n, word in found}


def pytest_run(clone: Path, shard: str | None, extra: Sequence[str] = ()) -> tuple[int, str]:
    """One pytest in `clone`, the shard `shard` (None: no shard) as CI runs it."""
    env = {k: v for k, v in os.environ.items() if k not in ("TEST_SHARD", "PYTHONPATH")}
    env["FAIL_ON_SKIP"] = "1"  # what CI's test step sets, and nothing more
    if shard is not None:
        env["TEST_SHARD"] = shard
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *extra]
    r = subprocess.run(cmd, cwd=clone, env=env, capture_output=True, text=True, encoding="utf-8",
                       errors="replace")  # fmt: skip
    return r.returncode, r.stdout + r.stderr


def judge(collected: int, shards: dict[str, dict[str, Any]]) -> list[str]:
    """Why a run is not green: a shard that didn't exit 0 or failed a test, or passed
    counts that don't add up to the whole suite. [] when green."""
    problems = [
        f"{name}: exit {s['exit']}, {s['counts']}"
        for name, s in shards.items()
        if s["exit"] != 0 or set(s["counts"]) - {"passed"}
    ]
    passed = sum(s["counts"].get("passed", 0) for s in shards.values())
    if collected <= 0 or passed != collected:
        problems.append(f"the shards passed {passed} tests of the {collected} collected")
    return problems


def run(
    repo: Path,
    rev: str,
    groups: Iterable[Sequence[str]] = GROUPS,
    runner: Callable[[Path, str | None, Sequence[str]], tuple[int, str]] = pytest_run,
) -> dict[str, Any]:
    """Run the shards from a depth-1 clone of `rev` and record the result against its id."""
    sha = _git(repo, "rev-parse", "--verify", f"{rev}^{{commit}}")
    with tempfile.TemporaryDirectory(prefix="prepush-", ignore_cleanup_errors=True) as tmp:
        clone = Path(tmp) / "clone"
        clone.mkdir()
        _git(clone, "init", "-q")
        _git(clone, "fetch", "-q", "--no-tags", "--depth", "1", repo.resolve().as_uri(), sha)
        _git(clone, "checkout", "-q", "--detach", "FETCH_HEAD")
        code, out = runner(clone, None, ["--collect-only"])
        found = re.search(r"(\d+) tests? collected", out) if code == 0 else None
        collected = int(found.group(1)) if found else 0

        def group(names: Sequence[str]) -> dict[str, dict[str, Any]]:
            done = {}
            for name in names:
                code, out = runner(clone, name, ())
                lines = out.strip().splitlines()
                done[name] = {"exit": code, "counts": counts(lines[-1] if lines else ""),
                              "tail": "\n".join(lines[-15:])}  # fmt: skip
            return done

        shards: dict[str, dict[str, Any]] = {}
        with ThreadPoolExecutor() as pool:
            for part in pool.map(group, list(groups)):
                shards.update(part)
    problems = judge(collected, shards)
    record = {"sha": sha, "green": not problems, "problems": problems,
              "collected": collected, "shards": shards}  # fmt: skip
    where = records(repo)
    where.mkdir(parents=True, exist_ok=True)
    (where / f"{sha}.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
    return record


def check(repo: Path, pushed: Iterable[str]) -> list[str]:
    """Why the push git describes in `pushed` (the hook's stdin lines: local ref, local
    sha, remote ref, remote sha) is refused: a commit with no green record. [] to allow."""
    problems = []
    for line in pushed:
        parts = line.split()
        if len(parts) != 4 or parts[1] == ZERO:  # a deletion pushes no commit
            continue
        sha = parts[1]
        path = records(repo) / f"{sha}.json"
        record = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
        if not record or record.get("sha") != sha or record.get("green") is not True:
            why = "no record" if not record else "; ".join(record.get("problems") or ["not green"])
            problems.append(
                f"{parts[0]} at {sha[:12]}: {why}. Run `python scripts/prepush.py run {sha}`"
                " and push once it is green (CI on both systems still decides)."
            )
    return problems


def install(repo: Path) -> Path:
    """Write the pre-push hook into this clone's hooks folder; an existing hook that this
    script didn't write is left alone, and that is an error."""
    hooks = Path(_git(repo, "rev-parse", "--git-path", "hooks"))
    hook = (hooks if hooks.is_absolute() else repo / hooks) / "pre-push"
    if hook.exists() and "scripts/prepush.py install" not in hook.read_text(encoding="utf-8"):
        raise SystemExit(f"{hook} exists and isn't this script's: merge it by hand")
    hook.parent.mkdir(parents=True, exist_ok=True)
    script = (repo / "scripts" / "prepush.py").resolve()
    python = Path(sys.executable).as_posix()
    hook.write_text(HOOK.format(python=python, script=script.as_posix()), encoding="utf-8")
    hook.chmod(0o755)
    return hook


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("run").add_argument("rev", nargs="?", default="HEAD")
    sub.add_parser("install")
    sub.add_parser("check").add_argument("remote", nargs="*")
    args = parser.parse_args(argv)
    repo = Path(_git(Path.cwd(), "rev-parse", "--show-toplevel"))
    if args.command == "run":
        record = run(repo, args.rev)
        for name, s in record["shards"].items():
            print(f"{name}: exit {s['exit']}, {s['counts']}")
        print(f"{record['sha'][:12]}: {'green' if record['green'] else 'NOT green'}"
              f" ({record['collected']} collected)")  # fmt: skip
        for p in record["problems"]:
            print(f"  {p}")
        return 0 if record["green"] else 1
    if args.command == "install":
        print(f"installed {install(repo)}")
        return 0
    problems = check(repo, sys.stdin.read().splitlines())
    for p in problems:
        print(f"pre-push refused: {p}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
