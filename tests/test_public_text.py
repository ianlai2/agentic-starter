"""scripts/public_text.py: no local paths, emails or whose-machine phrases in public text.

Can't observe: names written as plain words, `~` or relative paths, hostnames, tokens,
images, commit messages, deleted lines, vendored code, comments posted outside the body.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import public_text as pt
from paths import REPO_ROOT

LEAKS = [
    ("see /home/alice/project/notes.md", "home-directory path"),
    ("open /Users/bob/work", "home-directory path"),
    ("C:\\Users\\carol\\repo", "home-directory path"),
    ("in /root/.config", "root user"),
    ("mail someone@company.io", "email address"),
    ("it ran on my PC", "my PC"),
    ("tested on the user's PC", "the user's PC"),
]


@pytest.mark.scenario("Public text with a local path, an email or a whose-machine phrase")
@pytest.mark.parametrize(("text", "what"), LEAKS, ids=[w for _, w in LEAKS])
def test_public_text_finds_what_should_not_be_public(text: str, what: str) -> None:
    found = pt.problems(f"fine line\n{text}\n")
    assert len(found) == 1 and what in found[0] and found[0].startswith("2:"), found


def test_text_with_nothing_private_passes() -> None:
    """Control: the check is not just failing everything."""
    clean = (
        "@pytest.mark.xfail and '\\n@dataclass' are decorators, not addresses\n"
        "t@example.invalid, a@example.com and noreply@anthropic.com identify nobody\n"
        "<tmp>/home/.codex and ~/projects are not a user's home path\n"
        "it ran on Windows and Linux in CI\n"
    )
    assert pt.problems(clean) == []


DIFF = """\
diff --git a/notes.md b/notes.md
--- a/notes.md
+++ b/notes.md
@@ -1,2 +1,2 @@
-old line from /home/alice/x
+new line from /home/alice/x
 context from /home/bob/y
diff --git a/graph/tests/t.py b/graph/tests/t.py
--- a/graph/tests/t.py
+++ b/graph/tests/t.py
@@ -0,0 +1 @@
+HOME = "/home/u"
"""


def test_the_diff_check_reads_only_added_lines_outside_vendored_code() -> None:
    own = DIFF.replace("graph/tests/t.py", "tests/test_public_text.py")
    assert pt.check_diff(own) == pt.check_diff(DIFF)  # the check's own test is exempt
    found = pt.check_diff(DIFF)
    assert found == ["notes.md:1: a local home-directory path: '/home/alice'"], found
    assert pt.check_diff("") != []


def test_the_cli_checks_a_body_and_a_range(tmp_path: Path) -> None:
    body = tmp_path / "body.md"
    body.write_text("ran on my PC\n", encoding="utf-8")
    assert pt.main(["public_text.py", "--body", str(body)]) == 1
    body.write_text("ran in CI\n", encoding="utf-8")
    assert pt.main(["public_text.py", "--body", str(body)]) == 0
    body.write_text("", encoding="utf-8")
    assert pt.main(["public_text.py", "--body", str(body)]) == 1


def test_ci_checks_the_diff_and_the_body() -> None:
    import yaml

    flow = yaml.safe_load(
        (REPO_ROOT / ".github" / "workflows" / "pr-body.yml").read_text(encoding="utf-8")
    )
    runs = " ".join(str(s.get("run", "")) for j in flow["jobs"].values() for s in j["steps"])
    assert "public_text.py --diff" in runs and "public_text.py --body" in runs


@pytest.mark.scenario("Text that is not a diff is refused")
def test_text_that_is_not_a_diff_is_refused() -> None:
    """Codex row 10 on PR 1: `check_diff("garbage")` found no added lines and passed."""
    assert any("not a git diff" in p for p in pt.check_diff("garbage\n"))
    deletion_only = (
        "diff --git a/old.txt b/old.txt\ndeleted file mode 100644\nindex 1234567..0000000\n"
        "--- a/old.txt\n+++ /dev/null\n@@ -1 +0,0 @@\n-gone\n"
    )
    binary = (
        "diff --git a/x.png b/x.png\nindex 1..2 100644\nBinary files a/x.png and b/x.png differ\n"
    )
    assert pt.check_diff(deletion_only) == []
    assert pt.check_diff(binary) == []
