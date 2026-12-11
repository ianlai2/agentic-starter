"""Build the ml-experiment OpenSpec schema from upstream spec-driven.

The schema is upstream ``spec-driven`` plus one artifact, ``preregistration``
(``experiment.md``), which ``tasks`` requires. Keeping it generated means a
test can detect drift from upstream (tests/test_schema.py).

Usage: ``python scripts/build_ml_schema.py`` (needs the openspec CLI).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "kits" / "ml" / "openspec" / "schemas" / "ml-experiment"
NAME = "ml-experiment"

PREREGISTRATION = """  - id: preregistration
    generates: experiment.md
    description: Pre-registration of the experiment, written before any tasks
    template: experiment.md
    instruction: |
      Pre-register the experiment before anything is built. Fill in every
      field of the template; a field you can't fill means the experiment isn't
      ready. Once tasks exist, don't change the metric, threshold or seeds
      without recording the change and the reason under "Amendments".

      - **Hypothesis**: one falsifiable sentence.
      - **Primary metric**: exactly one, with the direction that is better and
        how it is computed (split, aggregation).
      - **Baseline**: what you compare against, run on the same seeds and data.
      - **Success threshold**: the minimum improvement over the baseline that
        counts as success, and the statistical test used to judge it.
      - **Seeds**: at least 5, each listed once.
      - **Compute budget**: GPU-hours or wall-clock limit; stop when reached.
      - **Data**: dataset version or hash, and how train/validation/test are split.
      - **Leakage risks**: what could leak and which ml_checks guard it.
    requires:
      - proposal

"""

TEMPLATE = """# Pre-registration

## Hypothesis

<!-- One falsifiable sentence. -->

## Primary metric

<!-- One metric, which direction is better, and how it is computed. -->

## Baseline

<!-- What we compare against, on the same seeds and data. -->

## Success threshold

<!-- Minimum improvement over the baseline, and the test used to judge it. -->

## Seeds

<!-- At least 3. -->

## Compute budget

<!-- GPU-hours or wall-clock limit. -->

## Data

<!-- Dataset version or hash; how train/validation/test are split. -->

## Leakage risks

<!-- What could leak, and which ml_checks guard it. -->

## Amendments

<!-- Any change after tasks exist: what, when, why. -->
"""


def build(upstream_schema: str) -> str:
    """Transform upstream spec-driven schema.yaml text into ml-experiment."""
    lines = upstream_schema.splitlines(keepends=True)
    out = []
    in_tasks = False
    for line in lines:
        if line.startswith("name:"):
            out.append(f"name: {NAME}\n")
            continue
        if line.startswith("description:"):
            out.append(
                "description: OpenSpec workflow for ML experiments - proposal → specs → design → "
                "preregistration → tasks\n"
            )
            continue
        if line.startswith("  - id: tasks"):
            out.append(PREREGISTRATION)
            in_tasks = True
        if in_tasks and line.startswith("apply:"):
            in_tasks = False
        out.append(line)
        if in_tasks and line.strip() == "- design" and out[-2].strip() in {"- specs", "requires:"}:
            out.append("      - preregistration\n")
    return "".join(out)


def fork_upstream(workdir: Path) -> Path:
    env = {**os.environ, "OPENSPEC_TELEMETRY": "0"}
    for args in (["init", "--tools", "none"], ["schema", "fork", "spec-driven", NAME]):
        subprocess.run(
            [shutil.which("openspec") or "openspec", *args],
            cwd=workdir,
            env=env,
            check=True,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
    return workdir / "openspec" / "schemas" / NAME


def generate(target: Path = TARGET) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["git", "init", "-q"], cwd=tmp, check=True)
        upstream = fork_upstream(Path(tmp))
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(upstream, target)
    schema = target / "schema.yaml"
    schema.write_text(build(schema.read_text(encoding="utf-8")), encoding="utf-8")
    (target / "templates" / "experiment.md").write_text(TEMPLATE, encoding="utf-8")


if __name__ == "__main__":
    generate()
    print(f"wrote {TARGET.relative_to(ROOT)}", file=sys.stderr)
