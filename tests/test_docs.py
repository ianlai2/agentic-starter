"""README: every script, flag, skill and path it names exists."""

from __future__ import annotations

import re
import subprocess

from adopt_helpers import bash
from paths import REPO_ROOT

README = (REPO_ROOT / "README.md").read_text(encoding="utf-8")


def test_named_scripts_exist() -> None:
    scripts = set(re.findall(r"\./scripts/([\w.-]+)", README))
    assert scripts, "the README names no ./scripts/ file: this test would check nothing"
    for script in scripts:
        assert (REPO_ROOT / "scripts" / script).is_file(), f"README names missing scripts/{script}"


def test_adopt_flags_exist() -> None:
    flags = set(re.findall(r"adopt\.sh (--[\w-]+)", README))
    assert flags == {"--with-graph"}
    usage = subprocess.run(
        [bash(), (REPO_ROOT / "scripts" / "adopt.sh").as_posix(), "--help"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    for flag in flags:
        assert flag in usage


def test_named_skills_and_paths_exist() -> None:
    skills = set(re.findall(r"`(verify-experiment)`", README))
    assert skills, "the README no longer names `verify-experiment`"
    for skill in skills:
        assert (REPO_ROOT / "skills" / skill / "SKILL.md").is_file()
    for rel in ["kits/ml", "scripts/governance.py", "scripts/correction-classes.txt"]:
        assert rel in README and (REPO_ROOT / rel).exists()


def test_verify_cli_steps_mentioned_exist() -> None:
    """The README names the CLI (`python -m ml_checks.verify`) and the skill that gives its
    steps; every step either names must exist. Until 2026-12-11 this read the README only,
    which names no step, so it checked nothing (found by the vacuous-test rule)."""
    from ml_checks import verify

    skill = (REPO_ROOT / "skills" / "verify-experiment" / "SKILL.md").read_text(encoding="utf-8")
    steps = set(re.findall(r"ml_checks\.verify ([a-z-]+)", README + skill))
    assert steps, "neither the README nor the skill names an ml_checks.verify step"
    for step in steps:
        assert step in verify.STEPS
