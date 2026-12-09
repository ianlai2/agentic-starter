"""The verify-experiment skill and its templates match the CLI."""

from __future__ import annotations

import re
import tomllib

from ml_checks import verify
from paths import REPO_ROOT

SKILL = REPO_ROOT / "skills" / "verify-experiment" / "SKILL.md"


def test_frontmatter_is_valid() -> None:
    text = SKILL.read_text(encoding="utf-8")
    assert text.startswith("---\n")
    block = text.split("---\n", 2)[1]
    fields = dict(line.split(":", 1) for line in block.strip().splitlines())
    assert fields["name"].strip() == "verify-experiment"
    assert len(fields["description"].strip()) > 50


def test_every_step_named_in_the_skill_exists() -> None:
    named = set(
        re.findall(r"python -m ml_checks\.verify ([a-z-]+)", SKILL.read_text(encoding="utf-8"))
    )
    assert named == set(verify.STEPS), f"skill names {named}, CLI has {verify.STEPS}"


def test_template_verify_toml_loads(tmp_path) -> None:  # type: ignore[no-untyped-def]
    (tmp_path / "experiments").mkdir()
    template = REPO_ROOT / "kits" / "ml" / "experiments" / "verify.toml"
    (tmp_path / "experiments" / "verify.toml").write_text(template.read_text(encoding="utf-8"))
    settings = verify.load_settings(tmp_path)
    assert len(settings.seeds) >= verify.MIN_SEEDS
    assert "{seed}" in settings.eval and "{out}" in settings.eval
    assert tomllib.loads(template.read_text(encoding="utf-8"))["verify"]["launch_timeout"] == 120
