"""Seed counts and metric numbers in a change's notes match the committed evidence.

A run section is a heading (``##`` to ``######``) with the word "run" in it. Each one
says where its numbers come from, on a line of its own:

* ``Evidence: `<path>``` names a committed ``evidence.json`` (relative to the repo
  root), read as committed at HEAD; an untracked or edited file is refused, and so are
  repeated seeds. Every claim in the section is recomputed from it, and a section
  that compares no claim is reported, as is a repo whose notes compare none.
* ``Evidence: none kept`` says there is none. The heading must then call the run
  exploratory, and numbers may appear only in quoted output (a code block): a claim
  in prose has nothing behind it and is reported.

Claims it parses, in prose and in code blocks:

* a seed count: "<n> seeds", with any of fresh, distinct, paired, new or
  confirmatory between (digits or one to ten in words), and "n = <n>";
* the toy judge's line: "improvement in <metric> over <n> seeds: <mean> (per seed
  <d1>, <d2>, ...)", where each difference is candidate minus baseline, negated when
  the line says "lower is better";
* a summary: "candidate|baseline <metric> <mean> ± <std>" (sample standard deviation).

Each printed number must equal the recomputed one at the digits printed. A rule stated
inside a run section ("at least 5 seeds") reads as a claim about the run: write it as
"the 5-seed floor".

What it cannot observe: numbers outside a run section; claims phrased any other way;
PR bodies, READMEs and commit messages; whether the evidence is genuine.

Usage: ``python scripts/notes_evidence.py [repo-root]``; exits 1 on problems.
"""

from __future__ import annotations

import json
import math
import re
import statistics
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HEADING = re.compile(r"^(#{2,6})\s+(.*?)\s*$")
RUN = re.compile(r"\brun\b", re.I)
EXPLORATORY = re.compile(r"\bexploratory\b", re.I)
EVIDENCE = re.compile(r"^Evidence:\s*(?:`([^`]+)`|(none kept))\s*$", re.I)
WORDS = dict(
    zip(
        ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"),
        range(1, 11),
        strict=True,
    )
)
NUMBER = r"(\d+|" + "|".join(WORDS) + r")"
COUNT = re.compile(NUMBER + r"\s+(?:(?:fresh|distinct|paired|new|confirmatory)\s+)*seeds\b", re.I)
N_EQUALS = re.compile(r"\bn\s*=\s*(\d+)\b")
JUDGE = re.compile(r"improvement in (\w+) over (\d+) seeds: ([+-]?\d+\.\d+) \(per seed ([^)]*)\)")
SUMMARY = re.compile(r"\b(candidate|baseline)\s+(\w+)\s+(\d+\.\d+)\s*±\s*(\d+\.\d+)", re.I)
VALUE = re.compile(r"[+-]?\d+\.\d+")


@dataclass
class Evidence:
    path: str
    seeds: list[int]
    candidate: dict[str, dict[str, Any]]
    baseline: dict[str, dict[str, Any]]

    def values(self, side: str, metric: str) -> list[float]:
        block = self.candidate if side == "candidate" else self.baseline
        out = []
        for seed in self.seeds:
            value = (block.get(str(seed)) or {}).get(metric)
            if not isinstance(value, int | float) or isinstance(value, bool):
                raise ValueError(f"{self.path} has no {side} {metric} for seed {seed}")
            out.append(float(value))
        return out


def _same(printed: str, actual: float) -> bool:
    digits = len(printed.split(".")[1]) if "." in printed else 0
    return math.isclose(float(printed), actual, abs_tol=0.5 * 10**-digits + 1e-9)


def _count(word: str) -> int:
    return int(word) if word.isdigit() else WORDS[word.lower()]


def _committed(root: Path, rel: str) -> bytes | str:
    """The file's contents at HEAD when the work tree matches them, or why not. Git
    judges "matches" (`git diff`), so a CRLF checkout of an LF blob still matches."""

    def git(*args: str) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, check=False)

    shown = git("show", f"HEAD:{rel}")
    if shown.returncode != 0 or git("ls-files", "--error-unmatch", "--", rel).returncode:
        return f"`{rel}` is not a committed file in this repo"
    if git("diff", "--quiet", "HEAD", "--", rel).returncode != 0:
        return f"`{rel}` has changes not committed: commit the evidence the notes cite"
    return shown.stdout


def load_evidence(root: Path, rel: str) -> Evidence | str:
    """The evidence at ``rel`` under ``root``, as committed at HEAD, or why it can't be
    used: read from git, so an untracked or edited file is not evidence."""
    base = root.resolve()
    path = (base / rel).resolve()
    if base not in path.parents or not path.is_file():
        return f"`{rel}` is not a committed file in this repo"
    committed = _committed(base, path.relative_to(base).as_posix())
    if isinstance(committed, str):
        return committed
    try:
        data = json.loads(committed.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as err:
        return f"`{rel}` is not valid evidence: {err}"
    seeds = data.get("seeds") if isinstance(data, dict) else None
    blocks = (
        [
            (data.get(k) or {}).get("per_seed") if isinstance(data.get(k), dict) else None
            for k in ("metrics", "baseline")
        ]
        if isinstance(data, dict)
        else [None, None]
    )
    if (
        not isinstance(seeds, list)
        or not seeds
        or not all(isinstance(s, int) and not isinstance(s, bool) for s in seeds)
        or not all(isinstance(b, dict) for b in blocks)
    ):
        return f"`{rel}` is not valid evidence: needs seeds and per-seed metrics and baseline"
    if len(set(seeds)) != len(seeds):
        return f"`{rel}` is not valid evidence: seeds repeat ({seeds}), so they count once each"
    for block in blocks:
        bad = [k for k, v in block.items() if not isinstance(v, dict)]  # type: ignore[union-attr]
        if bad:
            return (
                f"`{rel}` is not valid evidence: per-seed entries {bad} are not objects"
                " of metric values"
            )
    return Evidence(rel, seeds, blocks[0], blocks[1])  # type: ignore[arg-type]


def _claims(line: str, ev: Evidence) -> tuple[list[str], int]:
    """Problems with the claims on one line, and how many claims it had."""
    problems: list[str] = []
    n = 0
    k = len(ev.seeds)
    rest = line
    for m in JUDGE.finditer(line):
        n += 1
        rest = rest.replace(m.group(0), " ")
        metric, said, mean, per_seed = m.groups()
        try:
            diffs = [
                c - b
                for c, b in zip(
                    ev.values("candidate", metric),
                    ev.values("baseline", metric),
                    strict=True,
                )
            ]
        except ValueError as err:
            problems.append(str(err))
            continue
        if "lower is better" in line:
            diffs = [-d for d in diffs]
        printed = VALUE.findall(per_seed)
        if int(said) != k:
            problems.append(f"the judge line says {said} seeds, but {ev.path} has {k}")
        if not _same(mean, math.fsum(diffs) / len(diffs)):
            problems.append(
                f"the judge line says mean {mean}, but {ev.path} gives"
                f" {math.fsum(diffs) / len(diffs):+.4f}"
            )
        if len(printed) != len(diffs) or not all(map(_same, printed, diffs)):
            problems.append(
                f"the judge line's per seed {', '.join(printed)} doesn't match {ev.path}:"
                f" {', '.join(f'{d:+.4f}' for d in diffs)}"
            )
    for m in SUMMARY.finditer(rest):
        n += 1
        side, metric, mean, std = m.groups()
        try:
            values = ev.values(side.lower(), metric)
        except ValueError as err:
            problems.append(str(err))
            continue
        sd = statistics.stdev(values) if len(values) > 1 else 0.0
        if not (_same(mean, statistics.fmean(values)) and _same(std, sd)):
            problems.append(
                f"'{m.group(0)}' doesn't match {ev.path}: {side.lower()} {metric}"
                f" {statistics.fmean(values):.3f} ± {sd:.3f}"
            )
    for m in [*COUNT.finditer(rest), *N_EQUALS.finditer(rest)]:
        n += 1
        if _count(m.group(1)) != k:
            said = _count(m.group(1))
            problems.append(f"'{m.group(0)}' says {said} seeds, but {ev.path} has {k}")
    return problems, n


def check_notes(text: str, root: Path) -> tuple[list[str], int]:
    """Problems in one notes file's run sections, and how many claims were compared."""
    problems: list[str] = []
    compared = 0
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        m = HEADING.match(lines[i])
        if not m or not RUN.search(m.group(2)):
            i += 1
            continue
        level, title = len(m.group(1)), m.group(2)
        end = i + 1
        while end < len(lines):
            h = HEADING.match(lines[end])
            if h and len(h.group(1)) <= level:
                break
            end += 1
        body = lines[i + 1 : end]
        where = f"run section '{title}'"
        marks = [e for e in map(EVIDENCE.match, body) if e]
        if len(marks) != 1:
            problems.append(
                f"{where} names no evidence: add one line `Evidence: `<path to evidence.json>``,"
                " or `Evidence: none kept` and call the run exploratory in its heading"
            )
        elif marks[0].group(2):
            if not EXPLORATORY.search(title):
                problems.append(
                    f"{where} has no evidence kept, so its heading must call it exploratory"
                )
            fenced = False
            for line in body:
                if line.lstrip().startswith("```"):
                    fenced = not fenced
                    continue
                if not fenced and any(p.search(line) for p in (COUNT, N_EQUALS, JUDGE, SUMMARY)):
                    problems.append(
                        f"{where}: '{line.strip()}' states numbers that no committed evidence"
                        " backs; quote them as output, or commit the evidence"
                    )
        else:
            ev = load_evidence(root, marks[0].group(1))
            if isinstance(ev, str):
                problems.append(f"{where}: {ev}")
            else:
                here = 0
                for line in body:
                    found, n = _claims(line, ev)
                    problems += [f"{where}: {p}" for p in found]
                    here += n
                if here == 0:
                    problems.append(
                        f"{where} names evidence but compared no claim with it: state its"
                        " seed count or quote the judge's line"
                    )
                compared += here
        i = end
    return problems, compared


def check_repo(root: Path) -> tuple[list[str], int]:
    """Every change's notes under ``openspec/changes``; a change with an ``evidence/``
    folder whose notes compare no claim is a problem (the check saw nothing)."""
    files = sorted((root / "openspec" / "changes").glob("**/notes.md"))
    if not files:
        return [f"no notes.md under {root / 'openspec' / 'changes'}: nothing was checked"], 0
    problems: list[str] = []
    total = 0
    for path in files:
        found, n = check_notes(path.read_text(encoding="utf-8"), root)
        rel = path.relative_to(root).as_posix()
        problems += [f"{rel}: {p}" for p in found]
        if (path.parent / "evidence").is_dir() and n == 0:
            problems.append(f"{rel}: has an evidence/ folder but compared no claim with it")
        total += n
    if total == 0:
        problems.append(
            "the notes under openspec/changes compared no claim with any evidence:"
            " nothing was checked"
        )
    return problems, total


def main(argv: list[str]) -> int:
    root = Path(argv[1]) if len(argv) > 1 else Path.cwd()
    problems, compared = check_repo(root)
    for p in problems:
        print(p, file=sys.stderr)
    print(f"{compared} claims compared, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
