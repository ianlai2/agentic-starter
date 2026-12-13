"""Vendor graph/ from agentgraph at a named commit, and check that the record still holds.

    python scripts/vendor_graph.py vendor --upstream <agentgraph checkout> --commit <40 hex> \\
        --verdict PASS|FAIL --reviewer-vendor <v> --implementer-vendor <v> --posted <url> \\
        [--owner-decision "<the owner decided on <date> that ...>"] [--branch <name>]
    python scripts/vendor_graph.py check --upstream <agentgraph checkout> [--ref <branch>]

`vendor` refuses before touching anything unless the commit is a full 40-character id
present in the upstream checkout, the different-vendor verdict is at that commit, and a
FAIL verdict carries the owner's decision; then it replaces graph/ with `git archive` of
that commit and writes vendor/graph.json (repo, branch, commit, tree, review,
owner_decision, previous). Commit the result yourself.

`check` exits 1 when the recorded commit is missing from the upstream checkout, when the
recorded tree is not upstream's graph/ at that commit or not graph/ as committed here, when
the verdict field is empty or unusable, or when it can't tell how far behind the pin is;
it prints how many commits the pin is behind the branch the record names (`origin/<branch>`,
else `<branch>`, in the upstream checkout; `--ref` names another), never the checkout's
default branch (steering's audit, item 2: the pin is on a branch other than upstream's
default, and the check printed 0 while that branch was 52 commits on). A record with no
branch, or a branch the checkout lacks, fails the check. The distance is reported, not
judged: only a re-vendor, on the owner's decision, could clear it.

Can't check: that the verdict was really posted where the record says (no network), what
the review said, or whether the owner's decision is genuine: the record carries what the
person vendoring wrote, and the PR's reviewer reads it.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

from governance import vendor_of  # one table of vendor names (codex, PR 3 row 7)

ROOT = Path(__file__).resolve().parents[1]
RECORD = Path("vendor") / "graph.json"
REPO = "ianlai2/agentgraph"
SHA = re.compile(r"[0-9a-f]{40}")
VERDICT = re.compile(r"(PASS|FAIL)\b")  # "FAIL (codex round 8)" names the round


class VendorError(Exception):
    """Vendoring refused, or the record can't be read."""


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=False)


def _out(repo: Path, *args: str) -> str | None:
    """git's stdout as UTF-8, or None when git fails."""
    result = _git(repo, *args)
    return result.stdout.decode("utf-8").strip() if result.returncode == 0 else None


def _has_commit(repo: Path, commit: str) -> bool:
    return _git(repo, "cat-file", "-e", f"{commit}^{{commit}}").returncode == 0


def record_problems(record: object) -> list[str]:
    """What is missing or unusable in a vendor/graph.json record (empty means usable)."""
    if not isinstance(record, dict) or not record:
        return [f"{RECORD.as_posix()} is not a JSON object with the vendoring record"]
    problems = []
    for key in ("commit", "tree"):
        if not isinstance(record.get(key), str) or not SHA.fullmatch(record[key]):
            problems.append(f"'{key}' must be a full 40-character id")
    if not isinstance(record.get("repo"), str) or "/" not in record["repo"]:
        problems.append("'repo' must name the upstream as owner/name")
    review = record.get("review")
    if not isinstance(review, dict) or not review:
        return [
            *problems,
            "no different-vendor verdict recorded: 'review' needs commit, verdict, "
            "reviewer_vendor, implementer_vendor and posted (where the verdict is posted)",
        ]
    if review.get("commit") != record.get("commit"):
        problems.append(
            f"the verdict is at {str(review.get('commit'))[:12]}, not at the vendored commit "
            f"{str(record.get('commit'))[:12]}: vendor only from a commit with its own verdict"
        )
    verdict = review.get("verdict")
    found = VERDICT.match(verdict) if isinstance(verdict, str) else None
    word = found.group(1) if found else ""
    if not word:
        problems.append(f"the verdict must be PASS or FAIL, not {verdict!r}")
    reviewer, implementer = review.get("reviewer_vendor"), review.get("implementer_vendor")
    if not reviewer or not implementer or not isinstance(reviewer, str):
        problems.append("name the reviewer's vendor and the implementer's vendor")
    else:
        try:
            same = vendor_of(reviewer) == vendor_of(str(implementer))  # "Claude" is anthropic
        except ValueError as e:
            problems.append(f"review: {e}")
        else:
            if same:
                problems.append("the reviewer's vendor must differ from the implementer's")
    posted = review.get("posted")
    if not isinstance(posted, str) or not posted.startswith("https://"):
        problems.append("name where the verdict is posted (an https link) in review.posted")
    decision = record.get("owner_decision")
    if word == "FAIL" and (not isinstance(decision, str) or not decision.strip()):
        problems.append(
            "a FAIL verdict needs the owner's decision in 'owner_decision' (passed on with the yes)"
        )
    return problems


def read_record(root: Path) -> dict[str, object]:
    """vendor/graph.json under root; VendorError when missing, empty or not JSON."""
    path = root / RECORD
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise VendorError(f"no {RECORD.as_posix()} under {root}: nothing is vendored") from None
    if not text.strip():
        raise VendorError(f"{RECORD.as_posix()} is empty")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise VendorError(f"{RECORD.as_posix()} is not valid JSON: {e}") from None
    if not isinstance(data, dict):
        raise VendorError(f"{RECORD.as_posix()} is not a JSON object")
    return data


def _refs(branch: object, ref: str | None) -> tuple[str, ...]:
    """The names to measure the pin against: `--ref`, else the record's branch as a clone
    has it, then as a checkout of upstream has it; none when the record names no branch."""
    if ref:
        return (ref,)
    if not isinstance(branch, str) or not branch.strip():
        return ()
    return (f"origin/{branch}", branch)


def _behind(upstream: Path, commit: str, refs: tuple[str, ...]) -> tuple[str | None, str]:
    if not refs:
        return (
            "can't tell how far behind the pin is: vendor/graph.json names no branch "
            "(re-vendor with --branch, or name one with --ref)"
        ), ""
    for name in refs:
        if _out(upstream, "rev-parse", "--verify", "--quiet", f"{name}^{{commit}}"):
            break
    else:
        return (
            f"can't tell how far behind the pin is: none of {', '.join(refs)} exists in the "
            "upstream checkout (fetch it, or name one with --ref)"
        ), ""
    count = int(_out(upstream, "rev-list", "--count", f"{commit}..{name}") or 0)
    noun = "commit" if count == 1 else "commits"
    if _git(upstream, "merge-base", "--is-ancestor", commit, name).returncode == 0:
        return None, f"the pin {commit[:12]} is {count} {noun} behind {name}"
    return None, f"the pin {commit[:12]} is not on {name}; {name} has {count} {noun} the pin lacks"


def check(root: Path, upstream: Path, ref: str | None = None) -> tuple[list[str], str]:
    """Problems with the record at root against the upstream checkout, and how far behind."""
    try:
        record = read_record(root)
    except VendorError as e:
        return [str(e)], ""
    problems = record_problems(record)
    commit, tree = record.get("commit"), record.get("tree")
    if not isinstance(commit, str) or not SHA.fullmatch(commit):
        return problems, ""
    if not _has_commit(upstream, commit):
        return [
            *problems,
            f"the recorded commit {commit[:12]} is not in the upstream checkout {upstream}: "
            "fetch it; if upstream rewrote it, re-vendor from a commit that exists",
        ], ""
    theirs = _out(upstream, "rev-parse", f"{commit}:graph")
    if theirs != tree:
        problems.append(
            f"the recorded tree {str(tree)[:12]} is not upstream's graph/ at {commit[:12]} "
            f"({str(theirs)[:12]}): re-vendor with this script"
        )
    ours = _out(root, "rev-parse", "HEAD:graph")
    if ours != tree:
        problems.append(
            f"graph/ as committed here ({str(ours)[:12]}) is not the recorded tree "
            f"{str(tree)[:12]}: don't edit graph/ here; fix it upstream and re-vendor"
        )
    missing, behind = _behind(upstream, commit, _refs(record.get("branch"), ref))
    if missing:
        problems.append(missing)
    return problems, behind


def vendor(
    root: Path,
    upstream: Path,
    commit: str,
    review: dict[str, str],
    owner_decision: str,
    branch: str,
    repo: str = REPO,
    status: str = "",
) -> dict[str, object]:
    """Replace graph/ with upstream's at commit and write the record; refuses first."""
    if not SHA.fullmatch(commit):
        raise VendorError(f"name a full 40-character commit, not {commit!r}")
    old: dict[str, object] = {}
    if (root / RECORD).exists():
        old = read_record(root)
    earlier = old.get("previous")
    previous = [c for c in earlier if isinstance(c, str)] if isinstance(earlier, list) else []
    if isinstance(old.get("commit"), str) and old["commit"] != commit:
        previous = [str(old["commit"]), *previous]
    record: dict[str, object] = {
        "repo": repo,
        "branch": branch,
        "commit": commit,
        "tree": "",
        "review": dict(review),
        "owner_decision": owner_decision,
        "status": status,
        "how": "python scripts/vendor_graph.py vendor (git archive of the commit's graph/)",
        "previous": previous,
    }
    problems = [p for p in record_problems(record) if "'tree'" not in p]
    if problems:
        raise VendorError("; ".join(problems))
    if not _has_commit(upstream, commit):
        raise VendorError(f"{commit[:12]} is not in the upstream checkout {upstream}: fetch it")
    tree = _out(upstream, "rev-parse", f"{commit}:graph")
    if not tree:
        raise VendorError(f"upstream has no graph/ at {commit[:12]}")
    record["tree"] = tree
    dirty = _out(root, "status", "--porcelain", "--untracked-files=all", "--", "graph")
    if dirty:
        raise VendorError(
            f"uncommitted changes under graph/ ({dirty.splitlines()[0]}): commit or drop them"
        )
    archive = _git(upstream, "archive", "--format=tar", commit, "graph")
    if archive.returncode != 0:
        raise VendorError(f"git archive failed: {archive.stderr.decode('utf-8', 'replace')}")
    shutil.rmtree(root / "graph", ignore_errors=True)
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(root, filter="tar")
    (root / RECORD).parent.mkdir(parents=True, exist_ok=True)
    (root / RECORD).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("vendor", "check"):
        p = sub.add_parser(name)
        p.add_argument("--root", type=Path, default=ROOT)
        p.add_argument("--upstream", type=Path, required=True)
    v = sub.choices["vendor"]
    v.add_argument("--commit", required=True)
    v.add_argument("--verdict", required=True)
    v.add_argument("--reviewer-vendor", required=True)
    v.add_argument("--implementer-vendor", required=True)
    v.add_argument("--posted", required=True)
    v.add_argument("--owner-decision", default="")
    v.add_argument("--branch", required=True)
    v.add_argument("--repo", default=REPO)
    v.add_argument("--status", default="", help='e.g. "yes, with open findings"')
    sub.choices["check"].add_argument("--ref")
    args = parser.parse_args(argv)
    if args.command == "vendor":
        review = {
            "commit": args.commit,
            "verdict": args.verdict,
            "reviewer_vendor": args.reviewer_vendor,
            "implementer_vendor": args.implementer_vendor,
            "posted": args.posted,
        }
        try:
            record = vendor(
                args.root,
                args.upstream,
                args.commit,
                review,
                args.owner_decision,
                args.branch,
                args.repo,
                args.status,
            )
        except VendorError as e:
            print(f"vendor_graph: refused: {e}", file=sys.stderr)
            return 1
        print(f"vendored graph/ at {args.commit[:12]} (tree {str(record['tree'])[:12]}); commit it")
        return 0
    problems, behind = check(args.root, args.upstream, args.ref)
    if behind:
        print(behind)
    for problem in problems:
        print(f"vendor_graph: {problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
