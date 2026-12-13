"""scripts/vendor_graph.py: one command copies graph/ from a named commit and records it, and
a check fails when that record no longer holds. Every upstream here is a local git repo: no
network."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
import vendor_graph
from vendor_graph import VendorError

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid"]


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        [*GIT, "-C", str(repo), *args], capture_output=True, encoding="utf-8", check=True
    ).stdout.strip()


def commit_all(repo: Path, message: str) -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", message)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def upstream(tmp_path: Path) -> Path:
    """An agentgraph stand-in: graph/ on main, one commit."""
    up = tmp_path / "agentgraph"
    (up / "graph" / "agentgraph").mkdir(parents=True)
    git(up.parent, "init", "-q", "-b", "main", str(up))
    (up / "graph" / "agentgraph" / "core.py").write_text("X = 1\n", encoding="utf-8")
    (up / "graph" / "run.sh").write_text("echo hi\n", encoding="utf-8")
    commit_all(up, "first")
    return up


@pytest.fixture
def template(tmp_path: Path) -> Path:
    """The template stand-in: a repo with a vendor/ folder and nothing vendored yet."""
    root = tmp_path / "template"
    (root / "vendor").mkdir(parents=True)
    git(root.parent, "init", "-q", "-b", "main", str(root))
    (root / "README.md").write_text("t\n", encoding="utf-8")
    commit_all(root, "start")
    return root


def review(commit: str, verdict: str = "PASS") -> dict[str, str]:
    return {
        "commit": commit,
        "verdict": verdict,
        "reviewer_vendor": "openai",
        "implementer_vendor": "anthropic",
        "posted": "https://github.com/example/agentgraph/pull/1#issuecomment-1",
    }


def vendored(template: Path, upstream: Path, verdict: str = "PASS", decision: str = "") -> str:
    """Vendor upstream's HEAD into the template and commit it; returns the pinned commit."""
    sha = git(upstream, "rev-parse", "HEAD")
    vendor_graph.vendor(template, upstream, sha, review(sha, verdict), decision, "main")
    commit_all(template, "vendor graph")
    return sha


def record(template: Path) -> dict[str, object]:
    data: dict[str, object] = json.loads(
        (template / "vendor" / "graph.json").read_text(encoding="utf-8")
    )
    return data


def rewrite(template: Path, **changes: object) -> None:
    data = record(template)
    data.update(changes)
    (template / "vendor" / "graph.json").write_text(json.dumps(data), encoding="utf-8")
    commit_all(template, "edit record")


@pytest.mark.scenario("One command vendors graph/ from a named commit")
def test_one_command_copies_graph_and_records_the_commit_tree_and_verdict(
    template: Path, upstream: Path
) -> None:
    sha = vendored(template, upstream)
    assert (template / "graph" / "agentgraph" / "core.py").read_text(encoding="utf-8") == "X = 1\n"
    data = record(template)
    assert data["commit"] == sha
    assert data["tree"] == git(upstream, "rev-parse", f"{sha}:graph")
    assert data["tree"] == git(template, "rev-parse", "HEAD:graph"), "copied byte for byte"
    assert data["review"] == review(sha)
    assert data["owner_decision"] == ""
    problems, behind = vendor_graph.check(template, upstream, "main")
    assert problems == []
    assert behind == f"the pin {sha[:12]} is 0 commits behind main"


def test_a_second_vendoring_keeps_the_earlier_commit_and_drops_removed_files(
    template: Path, upstream: Path
) -> None:
    first = vendored(template, upstream)
    (upstream / "graph" / "run.sh").unlink()
    (upstream / "graph" / "new.py").write_text("Y = 2\n", encoding="utf-8")
    commit_all(upstream, "second")
    second = vendored(template, upstream)
    assert not (template / "graph" / "run.sh").exists()
    assert record(template)["previous"] == [first]
    assert record(template)["commit"] == second
    assert vendor_graph.check(template, upstream, "main")[0] == []


@pytest.mark.scenario("The staleness check says how far behind the pin is")
def test_the_check_says_how_far_behind_upstream_the_pin_is(template: Path, upstream: Path) -> None:
    sha = vendored(template, upstream)
    for n in range(3):
        (upstream / f"later{n}.txt").write_text("x\n", encoding="utf-8")
        commit_all(upstream, f"later {n}")
    problems, behind = vendor_graph.check(template, upstream, "main")
    assert problems == []
    assert behind == f"the pin {sha[:12]} is 3 commits behind main"


def _clone_pinned_on_a_moving_branch(template: Path, upstream: Path, moves: int) -> Path:
    """Upstream with `main` its default branch and the pin on `hardening`, which then moves
    on `moves` commits; returns a clone made as CI makes its own."""
    git(upstream, "checkout", "-qb", "hardening")
    (upstream / "graph" / "h.py").write_text("H = 1\n", encoding="utf-8")
    commit_all(upstream, "hardening")
    sha = git(upstream, "rev-parse", "HEAD")
    vendor_graph.vendor(template, upstream, sha, review(sha), "", "hardening")
    commit_all(template, "vendor graph")
    for n in range(moves):
        git(upstream, "commit", "-q", "--allow-empty", "-m", f"hardening moves {n}")
    git(upstream, "checkout", "-q", "main")
    clone = upstream.parent / "clone"
    git(upstream.parent, "clone", "-q", "--no-checkout", str(upstream), str(clone))
    return clone


@pytest.mark.scenario("A pin behind its own branch is reported with the real distance")
def test_a_pin_behind_its_own_branch_is_reported_with_the_real_distance(
    template: Path, upstream: Path
) -> None:
    """Steering's audit, item 2: the check measured the pin against upstream's default
    branch, so it printed 0 while the branch the record names was 52 commits on."""
    clone = _clone_pinned_on_a_moving_branch(template, upstream, 50)
    sha = record(template)["commit"]
    assert isinstance(sha, str)
    problems, behind = vendor_graph.check(template, clone)
    assert problems == []
    assert behind == f"the pin {sha[:12]} is 50 commits behind origin/hardening"


@pytest.mark.scenario("A recorded branch the checkout lacks fails the check")
def test_a_recorded_branch_the_checkout_lacks_fails_the_check(
    template: Path, upstream: Path
) -> None:
    """Steering's audit, item 2: with no branch to measure against, the check says it
    can't tell, never falls back to the default branch."""
    clone = _clone_pinned_on_a_moving_branch(template, upstream, 1)
    rewrite(template, branch="gone")
    problems, _ = vendor_graph.check(template, clone)
    assert any("can't tell how far behind" in p and "gone" in p for p in problems), problems
    rewrite(template, branch="")
    problems, _ = vendor_graph.check(template, clone)
    assert any("can't tell how far behind" in p for p in problems), problems


def test_a_pin_off_the_named_branch_is_reported_with_the_commits_it_lacks(
    template: Path, upstream: Path
) -> None:
    git(upstream, "checkout", "-qb", "feature")
    (upstream / "graph" / "f.py").write_text("F = 1\n", encoding="utf-8")
    commit_all(upstream, "feature")
    sha = vendored(template, upstream)
    git(upstream, "checkout", "-q", "main")
    (upstream / "m.txt").write_text("m\n", encoding="utf-8")
    commit_all(upstream, "main moves")
    problems, behind = vendor_graph.check(template, upstream, "main")
    assert problems == []
    assert behind == f"the pin {sha[:12]} is not on main; main has 1 commit the pin lacks"


@pytest.mark.scenario("The staleness check fails when the record no longer holds")
def test_the_check_fails_when_the_recorded_commit_is_missing_upstream(
    template: Path, upstream: Path
) -> None:
    vendored(template, upstream)
    gone = "0123456789abcdef0123456789abcdef01234567"
    rewrite(template, commit=gone, review=review(gone))
    problems, _ = vendor_graph.check(template, upstream, "main")
    assert any("is not in the upstream checkout" in p for p in problems), problems


@pytest.mark.scenario("The staleness check fails when the record no longer holds")
def test_the_check_fails_when_the_tree_does_not_match(template: Path, upstream: Path) -> None:
    vendored(template, upstream)
    (template / "graph" / "agentgraph" / "core.py").write_text("X = 2\n", encoding="utf-8")
    commit_all(template, "edit vendored code")
    problems, _ = vendor_graph.check(template, upstream, "main")
    assert any("graph/ as committed here" in p for p in problems), problems


def test_the_check_fails_when_the_recorded_tree_is_not_upstreams(
    template: Path, upstream: Path
) -> None:
    vendored(template, upstream)
    rewrite(template, tree="f" * 40)
    problems, _ = vendor_graph.check(template, upstream, "main")
    assert any("upstream's graph/ at" in p for p in problems), problems


@pytest.mark.scenario("The staleness check fails when the record no longer holds")
@pytest.mark.parametrize(
    ("change", "says"),
    [
        ({"review": {}}, "no different-vendor verdict"),
        ({"review": None}, "no different-vendor verdict"),
        ("verdict", "verdict must be PASS or FAIL"),
        ("posted", "where the verdict is posted"),
        ("same_vendor", "the reviewer's vendor must differ from the implementer's"),
        ("same_vendor_by_another_name", "the reviewer's vendor must differ from the implementer's"),
        ("same_vendor_spaced", "the reviewer's vendor must differ from the implementer's"),
        ("reviewer_names_no_vendor", "names no vendor"),
        ("other_commit", "the verdict is at"),
        ("fail_without_owner", "a FAIL verdict needs the owner's decision"),
        ("named_fail_without_owner", "a FAIL verdict needs the owner's decision"),
    ],
)
def test_the_check_fails_without_a_usable_different_vendor_verdict(
    template: Path, upstream: Path, change: object, says: str
) -> None:
    sha = vendored(template, upstream)
    edits: dict[str, object]
    if isinstance(change, dict):
        edits = change
    else:
        r = review(sha)
        if change == "verdict":
            r["verdict"] = ""
        elif change == "posted":
            r["posted"] = ""
        elif change == "same_vendor":
            r["reviewer_vendor"] = "anthropic"
        elif change == "same_vendor_by_another_name":  # codex, PR 3 row 7
            r["reviewer_vendor"] = "Claude"
        elif change == "same_vendor_spaced":
            r["reviewer_vendor"] = " Anthropic "
        elif change == "reviewer_names_no_vendor":  # read as the empty vendor, unequal to any
            r["reviewer_vendor"] = "—"
        elif change == "other_commit":
            r["commit"] = "1" * 40
        elif change == "fail_without_owner":
            r["verdict"] = "FAIL"
        elif change == "named_fail_without_owner":
            r["verdict"] = "FAIL (codex round 8)"
        edits = {"review": r}
    rewrite(template, **edits)
    problems, _ = vendor_graph.check(template, upstream, "main")
    assert any(says in p for p in problems), problems


def test_a_fail_verdict_with_the_owners_decision_passes(template: Path, upstream: Path) -> None:
    decision = "owner's word: given 2026-12-10"
    sha = git(upstream, "rev-parse", "HEAD")
    named = review(sha, "FAIL (codex round 8)")
    status = "yes, with open findings"
    vendor_graph.vendor(template, upstream, sha, named, decision, "main", status=status)
    commit_all(template, "vendor graph")
    assert record(template)["owner_decision"] == decision
    assert record(template)["status"] == status
    assert vendor_graph.check(template, upstream, "main")[0] == []


@pytest.mark.scenario("One command vendors graph/ from a named commit")
@pytest.mark.parametrize(
    ("commit", "verdict", "decision", "says"),
    [
        ("HEAD", "PASS", "", "a full 40-character commit"),
        ("abc1234", "PASS", "", "a full 40-character commit"),
        (None, "FAIL", "", "a FAIL verdict needs the owner's decision"),
        ("0" * 40, "PASS", "", "is not in the upstream checkout"),
    ],
)
def test_vendoring_refuses_before_touching_graph(
    template: Path,
    upstream: Path,
    commit: str | None,
    verdict: str,
    decision: str,
    says: str,
) -> None:
    sha = commit or git(upstream, "rev-parse", "HEAD")
    with pytest.raises(VendorError, match=says):
        vendor_graph.vendor(template, upstream, sha, review(sha, verdict), decision, "main")
    assert not (template / "graph").exists()
    assert not (template / "vendor" / "graph.json").exists()


def test_vendoring_refuses_uncommitted_changes_under_graph(template: Path, upstream: Path) -> None:
    sha = vendored(template, upstream)
    (template / "graph" / "agentgraph" / "core.py").write_text("mine\n", encoding="utf-8")
    with pytest.raises(VendorError, match="uncommitted changes under graph/"):
        vendor_graph.vendor(template, upstream, sha, review(sha), "", "main")
    assert (template / "graph" / "agentgraph" / "core.py").read_text(encoding="utf-8") == "mine\n"


def test_the_cli_vendors_and_checks(
    template: Path, upstream: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sha = git(upstream, "rev-parse", "HEAD")
    r = review(sha)
    code = vendor_graph.main(
        [
            "vendor",
            "--root",
            str(template),
            "--upstream",
            str(upstream),
            "--commit",
            sha,
            "--verdict",
            r["verdict"],
            "--reviewer-vendor",
            r["reviewer_vendor"],
            "--implementer-vendor",
            r["implementer_vendor"],
            "--posted",
            r["posted"],
            "--branch",
            "main",
        ]
    )
    assert code == 0
    commit_all(template, "vendor")
    args = ["check", "--root", str(template), "--upstream", str(upstream), "--ref", "main"]
    assert vendor_graph.main(args) == 0
    assert "0 commits behind main" in capsys.readouterr().out
    rewrite(template, review={})
    assert vendor_graph.main(args) == 1
    assert "no different-vendor verdict" in capsys.readouterr().out


def test_the_check_fails_when_it_cannot_tell_how_far_behind(template: Path, upstream: Path) -> None:
    vendored(template, upstream)
    problems, _ = vendor_graph.check(template, upstream, "no-such-branch")
    assert any("can't tell how far behind" in p for p in problems), problems
