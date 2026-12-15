"""The code follows the models the proofs are about (proofs/PROPERTIES.md, column Follows).

A proof covers the model it states. These tests check the shipped code against each model
on the cases they run, and on no others: they can't see a case they don't build, another
system's shell, or floating-point behaviour outside the tolerance they use.
"""

from __future__ import annotations

import itertools
import json
import math
import os
import random
import re
import subprocess
from pathlib import Path

import pytest

from adopt_helpers import bash
from ml_checks import stats, verify
from paths import REPO_ROOT

TABLE = REPO_ROOT / "proofs" / "dafny" / "adopt_decisions.json"
ADOPT = REPO_ROOT / "scripts" / "adopt.sh"
FUNCTIONS = (
    "present",
    "copy_if_absent",
    "move_aside",
    "protect_user_skills",
    "materialize_claude_skills",
)


def _functions(text: str) -> str:
    """The definitions of FUNCTIONS, as adopt.sh writes them: `name() { ... }` on one line,
    or `name() {` to the next line that is `}` alone."""
    found = []
    for name in FUNCTIONS:
        match = re.search(rf"^{name}\(\) \{{[^\n]*\}}$", text, re.M) or re.search(
            rf"^{name}\(\) \{{$.*?^\}}$", text, re.M | re.S
        )
        assert match is not None, f"adopt.sh has no function {name}"
        found.append(match.group(0))
    return "\n\n".join(found)


def _make(path: Path, found: str, elsewhere: Path) -> None:
    """Put an entry of the model's kind `found` at `path` (a BackupName's path ends .bak)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if found == "Link":
        path.symlink_to(elsewhere, target_is_directory=True)
    elif found == "OpenSpecSkill":
        path.mkdir()
        (path / "SKILL.md").write_text("---\nmetadata:\n  author: openspec\n---\n", "utf-8")
    elif found in ("UserData", "BackupName"):
        path.mkdir()
        (path / "notes.txt").write_text("the user's own", encoding="utf-8")
    else:
        assert found == "Absent", found


def _state(path: Path) -> str:
    if path.is_symlink():
        return "link"
    if path.is_dir():
        notes = path / "notes.txt"
        return f"dir:{notes.read_text(encoding='utf-8')}" if notes.exists() else "dir"
    if path.is_file():
        return f"file:{path.read_text(encoding='utf-8')}"
    return "absent"


def _observed(step: str, found: str, tmp: Path) -> str:
    """Run the adopt.sh function for `step` on an entry of kind `found` and name the action
    it took, as the model names it."""
    target, template = tmp / "target", tmp / "template"
    (template / "docs").mkdir(parents=True)
    elsewhere = tmp / "elsewhere"
    elsewhere.mkdir()
    suffix = ".bak" if found == "BackupName" else ""
    if step == "CopyIfAbsent":
        rel = f"docs/guide.md{suffix}"
        (template / rel).write_text("template copy", encoding="utf-8")
        path, call = target / rel, f"copy_if_absent {rel}"
    else:
        path = target / ".claude" / "skills" / f"openspec-propose{suffix}"
        call = "protect_user_skills" if step == "ProtectSkills" else "materialize_claude_skills"
    if step == "Materialize":  # what OpenSpec wrote, which the step copies from
        source = target / ".agents" / "skills" / "openspec-propose"
        source.mkdir(parents=True)
        (source / "SKILL.md").write_text("---\nmetadata:\n  author: openspec\n---\n", "utf-8")
    target.mkdir(exist_ok=True)
    _make(path, found, elsewhere)
    before = _state(path)
    script = "\n".join(
        [
            "set -euo pipefail",
            f"TARGET={target.as_posix()!r}",
            f"TEMPLATE={template.as_posix()!r}",
            "USE_SYMLINKS=0",
            _functions(ADOPT.read_text(encoding="utf-8")),
            call,
        ]
    )
    done = subprocess.run([bash()], input=script, capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    after = _state(path)
    backup = Path(f"{path}.bak")
    if backup.exists() and _state(backup) == before and before != "absent":
        return "MoveAside"
    if before == after:
        return "Leave"
    if before == "link" and not path.is_symlink():
        return "RemoveLink"
    if before == "absent" and after != "absent":
        return "Write"
    raise AssertionError(f"{step}/{found}: {before} became {after}, which no action names")


@pytest.mark.scenario("adopt.sh follows the proved merge decision")
def test_adopt_sh_follows_the_dafny_decision(tmp_path: Path) -> None:
    """P-tpl-1's model (`Decide` in proofs/dafny/AdoptMerge.dfy, its table in
    adopt_decisions.json, which CI regenerates from the Dafny file) against what adopt.sh's
    own functions do on each kind of entry. Can't see: Windows, where a test can't make a
    link without privileges, so the Link rows run on POSIX only; `openspec init` itself."""
    table = json.loads(TABLE.read_text(encoding="utf-8"))
    assert len(table) == 15, table  # 3 steps x 5 kinds of entry
    ran = 0
    for row in table:
        if row["found"] == "Link" and os.name == "nt":
            continue
        where = tmp_path / f"{row['step']}-{row['found']}"
        where.mkdir()
        assert _observed(row["step"], row["found"], where) == row["action"], row
        ran += 1
    assert ran >= 12, ran


def _defined_mean(values: dict[int, float]) -> float:
    return math.fsum(values.values()) / len(values)


def _defined_sd(values: dict[int, float]) -> float:
    m = _defined_mean(values)
    return math.sqrt(math.fsum((x - m) ** 2 for x in values.values()) / (len(values) - 1))


@pytest.mark.scenario("The evidence summary is the defined statistics")
def test_the_evidence_summary_is_the_defined_statistics() -> None:
    """P-exp-1's model (`codeMean`, `codeSd` in proofs/lean/Proofs/EvidenceStats.lean)
    against `verify._summary`, on 200 drawn cases of 5 to 20 distinct seeds in a random
    order, within 1e-9 relative. Can't see: other values than those drawn."""
    rng = random.Random(20261215)
    checked = 0
    for _ in range(200):
        seeds = rng.sample(range(1000), rng.randint(5, 20))
        values = {s: rng.uniform(-50, 50) for s in seeds}
        per_seed = {str(s): {"accuracy": v} for s, v in values.items()}
        got = verify._summary(per_seed)["accuracy"]
        assert got["n"] == len(seeds)
        assert math.isclose(got["mean"], _defined_mean(values), rel_tol=1e-9, abs_tol=1e-12)
        assert math.isclose(got["std"], _defined_sd(values), rel_tol=1e-9, abs_tol=1e-12)
        checked += 1
    assert checked == 200


def _proved_p(d: list[float]) -> float:
    """`pval` in proofs/lean/Proofs/SignFlip.lean, with the code's tolerance."""
    tie = 1e-12 * max(1.0, math.fsum(abs(x) for x in d))
    observed = math.fsum(d)
    count: int = sum(
        1
        for signs in itertools.product((1.0, -1.0), repeat=len(d))
        if math.fsum(s * x for s, x in zip(signs, d, strict=True)) >= observed - tie
    )
    return count / (1 << len(d))


@pytest.mark.scenario("The exact sign-flip p-value is the proved one")
def test_the_exact_sign_flip_p_value_is_the_proved_one() -> None:
    """P-exp-2's model (`pval` in proofs/lean/Proofs/SignFlip.lean) against
    `stats.paired_permutation_test` on its exact path (2 to 12 differences, ties included),
    and the verdict's rule that a result is significant only when p <= alpha. Can't see:
    the Monte Carlo path beyond 16 differences, which P-exp-2 doesn't cover."""
    rng = random.Random(7)
    for _ in range(150):
        n = rng.randint(2, 12)
        d = [rng.choice([0.0, 0.5, -0.5, rng.uniform(-2, 2)]) for _ in range(n)]
        if not any(d):
            d[0] = 1.0
        assert stats.paired_permutation_test(d) == pytest.approx(_proved_p(d), abs=1e-12), d
    alpha = 1 / 64  # the least the exact test resolves on six differences
    clear, one_against = [0.3, 0.4, 0.5, 0.6, 0.7, 0.8], [0.3, 0.4, 0.5, 0.6, 0.7, -0.1]
    assert stats.paired_permutation_test(clear) == alpha
    assert stats.paired_permutation_test(one_against) == 2 / 64
    passed = stats.verdict(clear, min_improvement=0.0, higher_is_better=True, alpha=alpha)
    refused = stats.verdict(one_against, min_improvement=0.0, higher_is_better=True, alpha=alpha)
    assert not passed.reasons, passed.reasons
    assert any(r.startswith("not significant") for r in refused.reasons), refused.reasons
