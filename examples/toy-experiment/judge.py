"""Judge recorded evidence against the pre-registered threshold.

    python judge.py experiments/runs/<code_sha>/evidence.json

Reads ``threshold.toml`` (``metric``, ``min_improvement``) and passes only if the
mean over seeds of (candidate - baseline) for that metric is at least
``min_improvement``. Fails closed: missing baseline, missing seed pair, missing
metric, unparseable evidence or an incomplete threshold are failures, never a
pass. It makes no significance claim; three seeds can't support one.

``verify`` records; this decides. Run ``verify check-evidence`` first, so the
evidence is known to match the code and data.
"""

from __future__ import annotations

import json
import math
import sys
import tomllib
from pathlib import Path
from typing import Any

from ml_checks.errors import CheckFailed
from ml_checks.regression import assert_golden_metric

THRESHOLD = Path("threshold.toml")


def load_threshold(path: Path = THRESHOLD) -> tuple[str, float]:
    if not path.is_file():
        raise CheckFailed(f"{path} not found: pre-register the threshold before judging")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as err:
        raise CheckFailed(f"{path} is not valid TOML: {err}") from None
    metric, bar = data.get("metric"), data.get("min_improvement")
    if not isinstance(metric, str) or not metric:
        raise CheckFailed(f'{path} needs metric = "<name>"')
    if not isinstance(bar, int | float) or isinstance(bar, bool):
        raise CheckFailed(f"{path} needs min_improvement = <number>, got {bar!r}")
    return metric, float(bar)


def paired_improvements(evidence: dict[str, Any], metric: str) -> list[float]:
    seeds = evidence.get("seeds") or []
    candidate = (evidence.get("metrics") or {}).get("per_seed") or {}
    baseline = (evidence.get("baseline") or {}).get("per_seed") or {}
    if not seeds:
        raise CheckFailed("evidence lists no seeds, so there is nothing to judge")
    if not baseline:
        raise CheckFailed("evidence has no baseline to compare with: add a baseline command")
    diffs = []
    for seed in seeds:
        key = str(seed)
        if key not in candidate or key not in baseline:
            raise CheckFailed(f"seed {seed} has no candidate/baseline pair in the evidence")
        a, b = candidate[key].get(metric), baseline[key].get(metric)
        if not isinstance(a, int | float) or not isinstance(b, int | float):
            raise CheckFailed(
                f"{metric} is missing for seed {seed} (candidate {a!r}, baseline {b!r})"
            )
        diffs.append(float(a) - float(b))
    return diffs


def judge(evidence_path: Path, threshold_path: Path = THRESHOLD) -> str:
    metric, bar = load_threshold(threshold_path)
    try:
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as err:
        raise CheckFailed(f"{evidence_path} is not valid JSON evidence ({err})") from None
    if not isinstance(evidence, dict):
        raise CheckFailed(f"{evidence_path} is not valid JSON evidence (not an object)")
    diffs = paired_improvements(evidence, metric)
    mean = math.fsum(diffs) / len(diffs)
    summary = (
        f"mean paired improvement in {metric} over {len(diffs)} seeds: {mean:+.4f} "
        f"(per seed {', '.join(f'{d:+.4f}' for d in diffs)}); min_improvement {bar}"
    )
    try:
        assert_golden_metric(mean, golden=bar, tolerance=0.0, name=f"{metric} improvement")
    except CheckFailed as err:
        raise CheckFailed(f"{summary}: below the pre-registered bar. {err}") from None
    return summary


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        summary = judge(Path(argv[1]))
    except CheckFailed as err:
        print(f"FAIL: {err}", file=sys.stderr)
        return 1
    print(f"PASS: {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
