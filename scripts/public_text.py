"""Public-text check: the repository and its PR bodies are public, so added lines and the
PR body must not carry a local user path, an email address, or say whose machine
something ran on.

    python scripts/public_text.py --diff BASE...HEAD   # added lines, vendored code excluded
    python scripts/public_text.py --body body.md

Finds: home-directory paths (`/home/<name>/`, `/Users/<name>/`, `C:\\Users\\<name>\\`,
`/root/`), email addresses outside the reserved example domains and no-reply senders,
the phrases "my PC" and "the user's PC", a coding agent's session-page address or session id
(`claude.ai/code/session_...`, `session_01...`), and an operating system's version on a line
with the word "machine" (`a machine running Linux 6.18`).

Can't catch: a person's or account's name written as plain words, a path written
relative or with `~`, hostnames, tokens or keys (other scanners), text inside images or
binary files, commit messages, deleted lines, the vendored `graph/` and `vendor/` trees
(fixed upstream), this check's own two files, and anything a person posts outside the PR
body (comments, reviews).
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

PATTERNS = (
    (re.compile(r"(?<![\w.<>-])/home/[A-Za-z0-9][\w.-]*"), "a local home-directory path"),
    (re.compile(r"(?<![\w.<>-])/Users/[A-Za-z0-9][\w.-]*"), "a local home-directory path"),
    (re.compile(r"\b[A-Za-z]:\\+Users\\+[A-Za-z0-9]", re.I), "a local home-directory path"),
    (re.compile(r"(?<![\w.<>-])/root/"), "the root user's home directory"),
    (
        re.compile(
            r"(?<![\\\w.%+-])[A-Za-z0-9][\w.%+-]*@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b"
        ),
        "an email address",
    ),
    (re.compile(r"\bmy PC\b", re.I), 'the phrase "my PC" (say what ran, not whose machine)'),
    (
        re.compile(r"\bthe user['\u2019]s PC\b", re.I),
        'the phrase "the user\'s PC" (say what ran, not whose machine)',
    ),
    (
        re.compile(r"claude\.ai/code/session_\w+|\bsession_01[A-Za-z0-9]{16,}"),
        "a session page (an account's page: leave it out of public text)",
    ),
)
# An operating system and its version, which beside "machine" says what someone's machine is.
SYSTEM_VERSION = re.compile(
    r"\b(?:Linux|Windows|macOS|OS X|Darwin|Ubuntu|Debian|Fedora|kernel)\s+v?\d+(?:\.\d+)*\b", re.I
)
MACHINE = re.compile(r"\bmachines?\b", re.I)
# Addresses that identify nobody: RFC 2606 example domains and no-reply senders.
ALLOWED_EMAIL = re.compile(
    r"@(?:[\w-]+\.)*(?:example\.(?:com|org|net)|example|invalid|test|localhost)$"
    r"|^noreply@anthropic\.com$|@users\.noreply\.github\.com$",
    re.I,
)
VENDORED = ("graph/", "vendor/")
# The check and its tests must spell out what they look for.
SELF = ("scripts/public_text.py", "tests/test_public_text.py")


def problems(text: str, where: str = "") -> list[str]:
    """What in `text` should not be public, one line per finding."""
    found = []
    for n, line in enumerate(text.splitlines(), 1):
        for pattern, what in PATTERNS:
            for match in pattern.finditer(line):
                if what == "an email address" and ALLOWED_EMAIL.search(match.group(0)):
                    continue
                found.append(f"{where}{n}: {what}: {match.group(0)!r}")
        if MACHINE.search(line):
            for match in SYSTEM_VERSION.finditer(line):
                what = 'a system version beside "machine" (say what ran, not what machine)'
                found.append(f"{where}{n}: {what}: {match.group(0)!r}")
    return found


def added_lines(diff: str) -> dict[str, list[tuple[int, str]]]:
    """Each changed file's added lines with their line numbers in the new file, from a
    unified diff, without vendored files or this check's own."""
    files: dict[str, list[tuple[int, str]]] = {}
    current: str | None = None
    number = 0
    for line in diff.splitlines():
        if line.startswith("+++ "):
            path = line[4:].removeprefix("b/")
            skip = path == "/dev/null" or path.startswith(VENDORED) or path in SELF
            current = None if skip else path
            if current is not None:
                files.setdefault(current, [])
        elif line.startswith("@@"):
            hunk = re.search(r"\+(\d+)", line)
            number = int(hunk.group(1)) if hunk else 0
        elif current is not None and line.startswith("+"):
            files[current].append((number, line[1:]))
            number += 1
        elif not line.startswith("-"):
            number += 1
    return files


def check_diff(diff: str) -> list[str]:
    if not diff.strip():
        return ["no diff to check: give a range with changes (BASE...HEAD)"]
    if not any(line.startswith("diff --git ") for line in diff.splitlines()):
        return ["the input is not a git diff (no 'diff --git' header): nothing was checked"]
    return [
        f"{path}:{number}{found[found.index(':') :]}"
        for path, lines in added_lines(diff).items()
        for number, line in lines
        for found in problems(line)
    ]


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[1] not in ("--diff", "--body"):
        print(__doc__, file=sys.stderr)
        return 2
    if argv[1] == "--body":
        body = Path(argv[2]).read_text(encoding="utf-8")
        found = problems(body, "PR body line ") if body.strip() else ["the PR body is empty"]
    else:
        diff = subprocess.run(
            ["git", "diff", "--no-color", "--no-ext-diff", argv[2]],
            capture_output=True, text=True, encoding="utf-8", check=True,
        ).stdout  # fmt: skip
        found = check_diff(diff)
    for p in found:
        print(f"public text: {p}", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
