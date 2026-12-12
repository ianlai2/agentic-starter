"""A commit that adds a run's evidence folder must name the run's seeds as used.

The end of a bounded live run writes `seeds-used.json` beside its evidence (the run id, the
approved base, the seeds its job recorded as used in the run's registry, the label, the
settings file whose `used_seeds` must name them, and the line that adds them). The seeds
count as used in other registries only once that line is committed: this check fails a
commit that adds a `seeds-used.json` while the settings file it names, at that same commit,
leaves any of its seeds out of `used_seeds`. With `--base`, every commit in `base..HEAD`
that adds one is checked at that commit; the tree at HEAD is always checked. A record, a
settings file or a list it can't read fails, never passes.

A commit in the range that adds a driver's `report.json` with no record beside it fails
too: the evidence committed without its seeds. Folders committed before this check (the
live runs of 11 Dec) have none and are not in any later range.

Can't see: a run whose evidence folder is never committed, or one not started by the
driver (it writes no `seeds-used.json`).

    python scripts/seeds_used.py [--repo PATH] [--base REV]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any, TypeGuard

NAME = "seeds-used.json"
REPORT = "report.json"  # the driver's report, written beside the record
SETTINGS = "experiments/verify.toml"
NO_BASE = ("", "0" * 40)  # a push that opens a branch has no previous commit


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8"
    )


def _records(names: str) -> list[str]:
    return [n for n in names.splitlines() if n == NAME or n.endswith("/" + NAME)]


def _ints(value: Any) -> TypeGuard[list[int]]:
    return isinstance(value, list) and all(type(v) is int for v in value)


def check_record(repo: Path, commit: str, path: str) -> list[str]:
    """The problems of the record at `path` as committed at `commit`: its seeds must all be
    in `used_seeds` of the settings file it names, at the same commit."""
    where = f"{path} at {'HEAD' if commit == 'HEAD' else commit[:12]}"
    shown = _git(repo, "show", f"{commit}:{path}")
    try:
        record = json.loads(shown.stdout) if shown.returncode == 0 else None
    except json.JSONDecodeError:
        record = None
    if not isinstance(record, dict):
        return [f"{where} can't be read as a JSON object: the driver writes it, don't edit it"]
    settings, seeds = record.get("settings"), record.get("seeds")
    if not isinstance(settings, str) or not settings:
        return [f"{where} names no settings file whose `used_seeds` must name its seeds"]
    if not _ints(seeds):
        return [f"{where}: its seeds must be a list of integers"]
    if record.get("problem"):
        return [
            f"{where}: the driver couldn't read the seeds its run used ({record['problem']}):"
            " add every seed the run pre-registered to `used_seeds` and replace this record"
            " with one that names them"
        ]
    if settings != SETTINGS and not settings.endswith("/" + SETTINGS):
        return [f"{where} names {settings}: it must name the project's {SETTINGS}"]
    text = _git(repo, "show", f"{commit}:{settings}")
    if text.returncode != 0:
        return [f"{where} names {settings}, which isn't committed there"]
    try:
        used = tomllib.loads(text.stdout).get("verify", {}).get("used_seeds")
    except tomllib.TOMLDecodeError as e:
        return [f"{where}: {settings} can't be read ({e})"]
    if not _ints(used):
        return [f"{where}: {settings} has no `used_seeds` list of integers to name its seeds in"]
    if missing := sorted(set(seeds) - set(used)):
        line = f"used_seeds = {sorted(set(used) | set(seeds))}"
        return [
            f"{where}: seeds {missing} of run {record.get('run_id')!r} aren't in `used_seeds` of"
            f" {settings} at that commit: commit `{line}` there in the commit that adds the"
            " run's evidence, so its seeds count as used in every registry"
        ]
    return []


def unrecorded_report(repo: Path, commit: str, path: str) -> list[str]:
    """A driver's report (naming its case and its clone) added at `commit` with no record
    beside it: the run's evidence committed without its seeds."""
    shown = _git(repo, "show", f"{commit}:{path}")
    try:
        report = json.loads(shown.stdout) if shown.returncode == 0 else None
    except json.JSONDecodeError:
        return []
    if not isinstance(report, dict) or not {"case", "clone_sha"} <= report.keys():
        return []
    beside = path[: -len(REPORT)] + NAME
    if _git(repo, "cat-file", "-e", f"{commit}:{beside}").returncode == 0:
        return []
    return [
        f"{path} at {commit[:12]} is a run's report with no {NAME} beside it: commit the"
        f" record the driver wrote with it, and its seeds in `used_seeds`"
    ]


CHECK = "scripts/seeds_used.py"


def _rule_from(repo: Path) -> str | None:
    """The earliest commit reachable from HEAD that added this check, or None when the
    history never added it. A report committed before it was made before the rule existed
    and isn't held to it; deleting and re-adding the check later moves nothing."""
    added = _git(repo, "log", "--diff-filter=A", "--reverse", "--format=%H", "HEAD", "--", CHECK)
    first = added.stdout.split()
    return first[0] if added.returncode == 0 and first else None


def _before(repo: Path, rule: str | None, commit: str) -> bool:
    if rule is None:
        return False
    return _git(repo, "merge-base", "--is-ancestor", rule, commit).returncode != 0


def problems(repo: Path, base: str | None = None) -> list[str]:
    """Every record a commit in `base..HEAD` added, checked at that commit (with a base),
    and every record in HEAD's tree, checked at HEAD. A driver's report added in a commit
    from before the check was in the history (`_rule_from`) isn't held to need a record."""
    found: list[str] = []
    if base is not None and base not in NO_BASE:
        listed = _git(repo, "rev-list", "--reverse", f"{base}..HEAD")
        if listed.returncode != 0:
            return [
                f"can't list the commits {base[:12]}..HEAD ({listed.stderr.strip()}): the check"
                " needs the whole history (fetch-depth: 0)"
            ]
        rule = _rule_from(repo)
        for commit in listed.stdout.split():
            added = _git(
                repo, "diff-tree", "--root", "--no-commit-id", "--name-only", "-r",
                "--diff-filter=A", commit,
            )  # fmt: skip
            for path in _records(added.stdout):
                found += check_record(repo, commit, path)
            for path in added.stdout.splitlines():
                if (path == REPORT or path.endswith("/" + REPORT)) and not _before(
                    repo, rule, commit
                ):
                    found += unrecorded_report(repo, commit, path)
    tree = _git(repo, "ls-tree", "-r", "--name-only", "HEAD")
    if tree.returncode != 0:
        return [*found, f"can't list HEAD's tree: {tree.stderr.strip()}"]
    for path in _records(tree.stdout):
        found += check_record(repo, "HEAD", path)
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", default=".")
    parser.add_argument("--base", help="check each commit after this one that adds a record")
    args = parser.parse_args(argv)
    found = problems(Path(args.repo), args.base)
    for p in found:
        print(p)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
