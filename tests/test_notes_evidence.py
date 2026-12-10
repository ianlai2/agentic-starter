"""Seed counts and metric numbers in a change's notes match the committed evidence.

The owner asked for this check on 10 December, after the toy experiment's notes said
"the run used 5 fresh seeds" beside evidence with three (codex round 2, PR 2).

What it cannot observe (checklist item 33): numbers outside a run section (a
heading with the word "run"), such as the Decisions section; claims phrased in forms
it doesn't parse (see ``scripts/notes_evidence.py``); PR bodies, READMEs and commit
messages; whether the evidence itself is genuine (an implementer can commit
fabricated but consistent evidence; that waits on gate isolation); and other repos.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import notes_evidence as ne
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]


def commit(root: Path, *paths: str) -> None:
    """Commit ``paths`` in ``root``, making it a git repo first if it isn't one."""

    def git(*args: str) -> None:
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
            cwd=root,
            check=True,
            capture_output=True,
        )

    if not (root / ".git").exists():
        git("init", "-q")
    git("add", "--", *paths)
    git("commit", "-qm", "evidence")


def _evidence(
    root: Path, seeds: list[int], cand: list[float], base: list[float], *, committed: bool = True
) -> str:
    path = root / "ev" / "evidence.json"
    path.parent.mkdir(parents=True, exist_ok=True)

    def block(values: list[float]) -> dict[str, object]:
        return {"per_seed": {str(s): {"accuracy": v} for s, v in zip(seeds, values, strict=True)}}

    data = {"seeds": seeds, "metrics": block(cand), "baseline": block(base)}
    path.write_text(json.dumps(data), encoding="utf-8")
    if committed:
        commit(root, "ev/evidence.json")
    return "ev/evidence.json"


GOOD = """# notes

## Confirmatory run

Evidence: `{path}`

Seeds 3, 4 and 5, three seeds in all.

```
PASS: mean paired improvement in accuracy over 3 seeds: +0.2750 (per seed +0.3125, +0.2125, +0.3000); min_improvement 0.15
```

Candidate accuracy 0.808 ± 0.007, baseline accuracy 0.533 ± 0.058 (n = 3).

## Decisions

- Five seeds would be needed for a test (not a run section, so not checked).
"""  # noqa: E501


@pytest.fixture
def good(tmp_path: Path) -> tuple[Path, str]:
    path = _evidence(tmp_path, [3, 4, 5], [0.8125, 0.8125, 0.8], [0.5, 0.6, 0.5])
    return tmp_path, GOOD.format(path=path)


def test_notes_that_match_their_evidence_pass(good: tuple[Path, str]) -> None:
    root, text = good
    problems, compared = ne.check_notes(text, root)
    assert problems == []
    assert compared == 5  # the control: a pass that compared nothing would fail here


@pytest.mark.parametrize(
    ("old", "new", "expect"),
    [
        ("three seeds in all", "five fresh seeds in all", "5 seeds"),
        ("over 3 seeds", "over 5 seeds", "5 seeds"),
        ("+0.2750 (per", "+0.3000 (per", "mean +0.3000"),
        ("+0.2125,", "+0.2500,", "per seed"),
        ("0.808 ± 0.007", "0.771 ± 0.126", "candidate accuracy"),
        ("(n = 3)", "(n = 5)", "5 seeds"),
        ("Evidence: `ev/evidence.json`\n", "", "names no evidence"),
        ("Evidence: `ev/evidence.json`", "Evidence: `ev/missing.json`", "not a committed file"),
        ("Evidence: `ev/evidence.json`", "Evidence: `../outside.json`", "not a committed file"),
        ("Evidence: `ev/evidence.json`", "Evidence: none kept", "exploratory"),
    ],
    ids=[
        "seed-count-in-prose",
        "judge-seed-count",
        "judge-mean",
        "judge-per-seed",
        "summary-mean-and-std",
        "summary-n",
        "no-evidence-line",
        "missing-evidence",
        "evidence-outside-the-repo",
        "none-kept-but-not-exploratory",
    ],
)
def test_a_claim_the_evidence_contradicts_is_reported(
    good: tuple[Path, str], old: str, new: str, expect: str
) -> None:
    root, text = good
    assert old in text
    problems, _ = ne.check_notes(text.replace(old, new), root)
    assert any(expect in p for p in problems), problems


def test_an_exploratory_run_without_evidence_keeps_numbers_to_its_quoted_output(
    tmp_path: Path,
) -> None:
    """What was seen may be quoted (in a code block); a claim in prose needs evidence."""
    text = (
        "## By-hand run, exploratory\n\nEvidence: none kept\n\n"
        "```\nPASS: mean paired improvement in accuracy over 3 seeds: +0.3542"
        " (per seed +0.3250, +0.4500, +0.2875); min_improvement 0.15\n```\n"
    )
    assert ne.check_notes(text, tmp_path) == ([], 0)
    problems, _ = ne.check_notes(text + "\nThe run used 5 fresh seeds.\n", tmp_path)
    assert any("no committed evidence backs" in p for p in problems), problems


def test_unparseable_evidence_is_reported(good: tuple[Path, str]) -> None:
    root, text = good
    (root / "ev" / "evidence.json").write_text("{not json", encoding="utf-8")
    commit(root, "ev/evidence.json")
    problems, compared = ne.check_notes(text, root)
    assert compared == 0
    assert any("not valid evidence" in p for p in problems), problems


def test_a_repo_with_no_notes_or_no_claims_fails(tmp_path: Path) -> None:
    """The control for the repo-wide run: finding nothing to compare is a failure."""
    assert any("no notes" in p for p in ne.check_repo(tmp_path)[0])
    notes = tmp_path / "openspec" / "changes" / "c" / "notes.md"
    notes.parent.mkdir(parents=True)
    notes.write_text("# notes\n", encoding="utf-8")
    (notes.parent / "evidence").mkdir()
    assert any("compared no claim" in p for p in ne.check_repo(tmp_path)[0])


@pytest.mark.scenario("Notes that compare nothing")
def test_notes_that_compare_nothing_fail_without_an_evidence_folder(tmp_path: Path) -> None:
    """Codex, next round, row 2 on PR 2: with no `evidence/` folder beside the notes, a
    repo whose notes compared nothing passed. Evidence can live anywhere, so the repo as
    a whole must compare at least one claim."""
    notes = tmp_path / "openspec" / "changes" / "c" / "notes.md"
    notes.parent.mkdir(parents=True)
    notes.write_text("# notes\n", encoding="utf-8")
    problems, compared = ne.check_repo(tmp_path)
    assert compared == 0
    assert any("compared no claim" in p for p in problems), problems


@pytest.mark.scenario("Notes that compare nothing")
def test_a_run_section_with_evidence_that_compares_nothing_is_reported(
    good: tuple[Path, str],
) -> None:
    """Row 3: comparisons were totalled across sections, so a second evidence-backed
    section whose claims the checker can't parse passed beside a good one."""
    root, text = good
    second = "\n## Second run\n\nEvidence: `ev/evidence.json`\n\nIt clearly beat the bar.\n"
    problems, compared = ne.check_notes(text + second, root)
    assert compared == 5  # the first section's claims still count
    assert any("'Second run'" in p and "compared no claim" in p for p in problems), problems


@pytest.mark.scenario("Evidence that is not committed")
def test_evidence_not_committed_or_changed_since_is_refused(tmp_path: Path) -> None:
    """Row 4: the checker read the file on disk, so untracked evidence, or a tracked file
    edited and not committed, counted as committed evidence."""
    rel = _evidence(tmp_path, [3, 4, 5], [0.9, 0.9, 0.9], [0.5, 0.5, 0.5], committed=False)
    (tmp_path / "README").write_text("x\n", encoding="utf-8")
    commit(tmp_path, "README")
    assert "not a committed file" in str(ne.load_evidence(tmp_path, rel))
    commit(tmp_path, rel)
    assert not isinstance(ne.load_evidence(tmp_path, rel), str)  # the control
    path = tmp_path / rel
    path.write_text(path.read_text(encoding="utf-8").replace("0.9", "0.95"), encoding="utf-8")
    assert "not committed" in str(ne.load_evidence(tmp_path, rel))


@pytest.mark.scenario("Evidence with a repeated seed or a malformed seed entry")
def test_evidence_with_a_repeated_seed_is_refused(tmp_path: Path) -> None:
    """Row 5: seeds [3, 3, 3, 3, 3] made a note claiming five seeds pass."""
    rel = _evidence(tmp_path, [3, 3, 3, 3, 3], [0.9] * 5, [0.5] * 5)
    assert "repeat" in str(ne.load_evidence(tmp_path, rel))


@pytest.mark.scenario("Evidence with a repeated seed or a malformed seed entry")
def test_a_per_seed_value_that_is_not_an_object_is_refused(tmp_path: Path) -> None:
    """Row 6: `per_seed["3"] = 0.9` raised AttributeError instead of being reported."""
    data = {
        "seeds": [3],
        "metrics": {"per_seed": {"3": 0.9}},
        "baseline": {"per_seed": {"3": {"accuracy": 0.5}}},
    }
    (tmp_path / "evidence.json").write_text(json.dumps(data), encoding="utf-8")
    commit(tmp_path, "evidence.json")
    assert "not valid evidence" in str(ne.load_evidence(tmp_path, "evidence.json"))


@pytest.mark.scenario("Notes that claim more seeds than the evidence")
def test_the_repo_notes_match_their_committed_evidence() -> None:
    problems, compared = ne.check_repo(REPO_ROOT)
    assert problems == []
    assert compared > 0
