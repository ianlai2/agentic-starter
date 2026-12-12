"""A commit that adds a run's evidence folder must name the run's seeds as used.

The end of a bounded live run writes `seeds-used.json` beside its evidence (the run id, the
approved base, the seeds its job recorded as used in the run's registry, the label, the
settings file whose `used_seeds` must name them, and the line that adds them). The seeds
count as used in other registries only once that line is committed: this check fails a
commit that adds a `seeds-used.json` while the settings file it names, at that same commit,
leaves any of its seeds out of `used_seeds`. With `--base`, every commit in `base..HEAD`
that adds one is checked at that commit; the tree at HEAD is always checked. A record, a
settings file or a list it can't read fails, never passes.

A record must name the settings of the project the driver builds its run from (`OWN`),
never another file of that name (a decoy holding the seeds). A commit in the range that adds
a driver's `report.json` with no record beside it fails too, merges included (each against
each parent), and so does such a report in HEAD's tree: the evidence committed without its
seeds. Reports that came onto HEAD's first-parent line before this check (the live runs of
10 and 11 Dec) aren't held to it.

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
# The project the live-run driver builds every run from (`live_run.TEMPLATE_TOY`): the one
# settings file a record may name.
OWN = f"examples/toy-experiment/{SETTINGS}"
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
    if settings != OWN:
        return [
            f"{where} names {settings}: it must name {OWN}, the settings of the project the"
            " driver builds its run from"
        ]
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


def _is_report(path: str) -> bool:
    return path == REPORT or path.endswith("/" + REPORT)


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
        f"{path} at {'HEAD' if commit == 'HEAD' else commit[:12]} is a run's report with no"
        f" {NAME} beside it: commit the record the driver wrote with it, and its seeds in"
        " `used_seeds`"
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


def _came_on(repo: Path, commit: str, path: str) -> str | None:
    """The commit that brought `path`'s content in `commit` onto `commit`'s first-parent line:
    the latest one there that changed it (a merge, for content a branch brought), never the
    earliest that added the path (codex, row 2 of the review of 995264c..77fb5b5: a report
    added before the check, deleted and added again, or written over, kept the first
    addition's exemption). None when git can't say."""
    log = _git(
        repo, "log", "--first-parent", "--diff-merges=first-parent", "-1", "--format=%H",
        commit, "--", path,
    )  # fmt: skip
    ids = [x for x in log.stdout.split() if len(x) == 40 and set(x) <= set("0123456789abcdef")]
    return ids[0] if log.returncode == 0 and ids else None


def _blob(repo: Path, commit: str, path: str) -> str | None:
    shown = _git(repo, "rev-parse", "--verify", "-q", f"{commit}:{path}")
    return shown.stdout.strip() if shown.returncode == 0 and shown.stdout.strip() else None


def _held(repo: Path, rule: str | None, commit: str, path: str) -> bool:
    """Whether the report at `path` in `commit` is held to the rule: it is unless the commit
    that brought its content onto `commit`'s first-parent line came before the check. A merge
    that brought it from a parent holding the same content and the check (CI's checkout of a
    pull request is GitHub's merge of its head, check and all, into its base) leaves it to
    that parent's history; brought from a parent without the check, the merge is where it
    meets the rule, and content no parent holds is the merge's own."""
    came = _came_on(repo, commit, path)
    if came is None:
        return True
    if _before(repo, rule, came):
        return False
    others = _git(repo, "rev-list", "--parents", "-n", "1", came).stdout.split()[2:]
    blob = _blob(repo, came, path)
    holding = [p for p in others if blob is not None and _blob(repo, p, path) == blob]
    if not holding:
        return True  # `came` added it itself: a commit, or a merge that wrote it
    return any(_before(repo, rule, p) or _held(repo, rule, p, path) for p in holding)


def problems(repo: Path, base: str | None = None) -> list[str]:
    """Every record a commit in `base..HEAD` added or changed, checked at that commit (with a base),
    and every record in HEAD's tree, checked at HEAD; a merge counts what it adds against
    each parent. A driver's report needs a record beside it, in the range and in HEAD's
    tree, unless it came in a commit from before the check was in the history (`_rule_from`;
    at HEAD, the commit that brought it onto the first-parent line)."""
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
                repo, "diff-tree", "-m", "--root", "--no-commit-id", "--name-only", "-r",
                "--diff-filter=ACMRT", commit,
            )  # fmt: skip
            names = "\n".join(dict.fromkeys(added.stdout.splitlines()))
            for path in _records(names):
                found += check_record(repo, commit, path)
            for path in names.splitlines():
                if _is_report(path) and _held(repo, rule, commit, path):
                    found += unrecorded_report(repo, commit, path)
    tree = _git(repo, "ls-tree", "-r", "--name-only", "HEAD")
    if tree.returncode != 0:
        return [*found, f"can't list HEAD's tree: {tree.stderr.strip()}"]
    for path in _records(tree.stdout):
        found += check_record(repo, "HEAD", path)
    head_rule = _rule_from(repo)
    for path in tree.stdout.splitlines():
        if _is_report(path) and _held(repo, head_rule, "HEAD", path):
            found += unrecorded_report(repo, "HEAD", path)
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
