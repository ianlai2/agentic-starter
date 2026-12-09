"""Keep AGENTS.md's rule → enforcement table honest, and enforce the twice rule.

* Every ``Enforced by`` path in the table must exist.
* Every ``Proven by`` test (``path::test_name``) must exist.
* A correction class seen two or more times needs a table row with that class.
* Every spec scenario names the test that checks it, with
  ``@pytest.mark.scenario("<name>")`` under ``tests/`` or a ``# scenario: <name>``
  comment in a CI workflow, and every such marker names a real scenario. Changes
  with unticked tasks are skipped until they claim to be done.

Usage: ``python scripts/governance.py [repo-root]``; exits 1 on problems.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

import corrections

TABLE_HEADING = "## Rule → enforcement"
CODE = re.compile(r"`([^`]+)`")
SCENARIO = re.compile(r"^#### Scenario:\s*(.+?)\s*$", re.M)
PY_MARKER = re.compile(r"""^\s*@pytest\.mark\.scenario\(\s*["']([^"']+)["']\s*\)""", re.M)
CI_MARKER = re.compile(r"#\s*scenario:\s*(.+?)\s*$", re.M)
UNTICKED = re.compile(r"^\s*- \[ \]", re.M)


@dataclass(frozen=True)
class Row:
    rule: str
    classes: tuple[str, ...]
    layer: str
    enforced_by: tuple[str, ...]
    proven_by: tuple[str, ...]


def parse_table(agents_md: str) -> list[Row] | None:
    """Rows of the table under TABLE_HEADING, or None if there is no table."""
    lines = agents_md.splitlines()
    try:
        start = next(i for i, line in enumerate(lines) if line.strip() == TABLE_HEADING)
    except StopIteration:
        return None
    rows: list[Row] = []
    seen_table = False
    for line in lines[start + 1 :]:
        if line.startswith("## "):
            break
        if not line.startswith("|"):
            if seen_table and line.strip():
                break
            continue
        seen_table = True
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != 5 or cells[0] == "Rule" or set(cells[0]) <= {"-", ":"}:
            continue
        rule, cls, layer, enforced, proven = cells
        classes = tuple(c.strip() for c in cls.split(",") if c.strip() not in {"", "—", "-"})
        rows.append(
            Row(rule, classes, layer, tuple(CODE.findall(enforced)), tuple(CODE.findall(proven)))
        )
    return rows if seen_table else None


def _rows(root: Path) -> list[Row] | None:
    return parse_table((root / "AGENTS.md").read_text(encoding="utf-8"))


def check_table(root: Path) -> list[str]:
    rows = _rows(root)
    if rows is None:
        return [f"AGENTS.md has no rule → enforcement table under '{TABLE_HEADING}'"]
    problems = []
    for row in rows:
        if not row.enforced_by:
            problems.append(f"row '{row.rule}': 'Enforced by' names no path in backticks")
        if not row.proven_by:
            problems.append(f"row '{row.rule}': 'Proven by' names no test in backticks")
        for path in row.enforced_by:
            if not (root / path).exists():
                problems.append(f"row '{row.rule}': Enforced by `{path}` does not exist")
        for test_id in row.proven_by:
            file, _, name = test_id.partition("::")
            test_file = root / file
            if not test_file.is_file():
                problems.append(f"row '{row.rule}': Proven by `{test_id}`: {file} does not exist")
            elif name and not re.search(
                rf"^\s*(?:async\s+)?def {re.escape(name)}\(",
                test_file.read_text(encoding="utf-8"),
                re.M,
            ):
                problems.append(f"row '{row.rule}': Proven by `{test_id}`: no test named {name}")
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


def _markers(root: Path) -> set[str]:
    found: set[str] = set()
    for path in sorted((root / "tests").glob("**/*.py")):
        found |= set(PY_MARKER.findall(path.read_text(encoding="utf-8")))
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


def main(argv: list[str]) -> int:
    root = Path(argv[1]) if len(argv) > 1 else Path.cwd()
    problems = (
        check_table(root) + check_repeated(root) + check_scenarios(root) + corrections.check(root)
    )
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
