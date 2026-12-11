"""Parse the Corrections log in every OpenSpec change's notes.md.

Each entry is one line inside a Corrections section of ``notes.md`` (any heading
level; the heading text starts with "Correction"):

    - [class] what happened → what fixed it

Usage: ``python scripts/corrections.py [repo-root]``. Prints counts per class
and exits 1 on malformed lines or unknown classes.
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
CORRECTIONS_HEADING = re.compile(r"^corrections?\b", re.I)
OTHER_CHANGE_FILES = ("proposal.md", "design.md", "tasks.md", "plan.md")
ENTRY = re.compile(r"^- \[([a-z0-9][a-z0-9-]*)\] (.+?) (?:→|->) (.+)$")
DEFAULT_CLASSES = Path(__file__).with_name("correction-classes.txt")


@dataclass(frozen=True)
class Correction:
    cls: str
    what: str
    fix: str
    source: str


@dataclass
class Found:
    corrections: list[Correction] = field(default_factory=list)
    malformed: list[str] = field(default_factory=list)


def _parse(text: str, source: str, found: Found) -> None:
    # A section starts at any heading whose text begins with "Correction(s)", at any
    # level, and runs until the next heading at the same level or higher.
    level = 0  # level of the open Corrections heading; 0 means not in the section
    for lineno, line in enumerate(text.splitlines(), start=1):
        heading = HEADING.match(line)
        if heading:
            depth, title = len(heading.group(1)), heading.group(2)
            if CORRECTIONS_HEADING.match(title):
                level = depth
            elif level and depth <= level:
                level = 0
            continue
        if not level:
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith("<!--"):
            continue
        match = ENTRY.match(stripped)
        if match:
            cls, what, fix = match.groups()
            found.corrections.append(Correction(cls, what.strip(), fix.strip(), source))
        else:
            found.malformed.append(
                f"{source}:{lineno}: expected '- [class] what happened → fix', got: {stripped}"
            )


def collect(root: Path) -> Found:
    """All corrections in openspec/changes/**/notes.md, archived changes included."""
    found = Found()
    changes = root / "openspec" / "changes"
    for notes in sorted(changes.rglob("notes.md")):
        source = notes.relative_to(root).as_posix()
        _parse(notes.read_text(encoding="utf-8"), source, found)
    for name in OTHER_CHANGE_FILES:
        for path in sorted(changes.rglob(name)):
            for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                heading = HEADING.match(line)
                if heading and CORRECTIONS_HEADING.match(heading.group(2)):
                    found.malformed.append(
                        f"{path.relative_to(root).as_posix()}:{lineno}: corrections belong in "
                        "the change's notes.md under '## Corrections', where the twice rule "
                        "counts them. Move them there"
                    )
    return found


def count(corrections: list[Correction]) -> Counter[str]:
    return Counter(x.cls for x in corrections)


def load_classes(path: Path = DEFAULT_CLASSES) -> dict[str, str]:
    """Known classes. ValueError on a line that isn't `class — what it covers`, or on none."""
    classes: dict[str, str] = {}
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, dash, description = line.partition("—")
        name, description = name.strip(), description.strip()
        if not dash or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name) or not description:
            raise ValueError(
                f"{path.name}:{number}: expected 'class — what it covers' with a lowercase,"
                f" hyphenated class name, got: {line}"
            )
        classes[name] = description
    if not classes:
        raise ValueError(f"{path.name} lists no correction classes")
    return classes


def check(root: Path, classes_file: Path = DEFAULT_CLASSES) -> list[str]:
    """Problems with the Corrections log: malformed lines and unknown classes."""
    found = collect(root)
    known = load_classes(classes_file)
    problems = list(found.malformed)
    for x in found.corrections:
        if x.cls not in known:
            problems.append(
                f"{x.source}: unknown correction class [{x.cls}]: reuse an existing class or "
                f"add this one to {classes_file.name}. Known: {', '.join(sorted(known))}"
            )
    return problems


def main(argv: list[str]) -> int:
    root = Path(argv[1]) if len(argv) > 1 else Path.cwd()
    for cls, n in count(collect(root).corrections).most_common():
        print(f"{n:3d}  {cls}")
    problems = check(root)
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
