"""Judge recorded evidence against the pre-registered threshold.

    python judge.py experiments/runs/<code_sha>/evidence.json

Runs ``verify check-evidence`` on the evidence first (it must match the code and
data, and the pre-registration must have been committed before the code that
produced it), then reads ``threshold.toml`` (``metric``, ``min_improvement``,
``higher_is_better``) and passes only if the mean improvement over at least 5
distinct seeds is at least ``min_improvement``. The improvement is candidate -
baseline when higher is better, and baseline - candidate when lower is better
(a loss); a threshold that doesn't declare the direction is refused.
Fails closed: evidence check-evidence refuses, fewer than 5 distinct seeds, a
repeated seed, a missing baseline, seed pair or metric, a metric that isn't a number
(a boolean included), a metric block that isn't an object, unparseable evidence or an
incomplete threshold are failures, never a pass. It makes no significance claim.

``verify`` records; this decides. Run it from the project root.
"""

from __future__ import annotations

import math
import sys
import tomllib
from pathlib import Path
from typing import Any

from ml_checks.errors import CheckFailed
from ml_checks.regression import assert_golden_metric
from ml_checks.verify import VerifyError, check_evidence

THRESHOLD = Path("threshold.toml")
MIN_SEEDS = 5


def load_threshold(path: Path = THRESHOLD) -> tuple[str, float, bool]:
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
    higher = data.get("higher_is_better")
    if not isinstance(higher, bool):
        raise CheckFailed(
            f"{path} needs higher_is_better = true (accuracy, AUC) or false (a loss, an error"
            f" rate), got {higher!r}: without it a worse loss reads as a gain"
        )
    return metric, float(bar), higher


def _per_seed(evidence: dict[str, Any], side: str) -> dict[str, Any]:
    block = evidence.get(side)
    if block is None:
        return {}
    if not isinstance(block, dict) or not isinstance(block.get("per_seed", {}), dict):
        raise CheckFailed(f"evidence {side} is not an object with a per_seed object")
    return block.get("per_seed") or {}


def _number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def paired_improvements(evidence: dict[str, Any], metric: str) -> list[float]:
    seeds = evidence.get("seeds") or []
    if not isinstance(seeds, list) or not all(
        isinstance(s, int) and not isinstance(s, bool) for s in seeds
    ):
        raise CheckFailed(f"evidence seeds must be a list of integers, got {seeds!r}")
    keys = list(map(str, seeds))
    for seed in sorted({k for k in keys if keys.count(k) > 1}):
        raise CheckFailed(
            f"seed {seed} is listed more than once: each seed is one candidate/baseline pair,"
            " so a repeat would count it twice"
        )
    if len(set(keys)) < MIN_SEEDS:
        raise CheckFailed(
            f"evidence has seeds {seeds}: at least {MIN_SEEDS} distinct seeds are needed to judge"
        )
    candidate = _per_seed(evidence, "metrics")
    baseline = _per_seed(evidence, "baseline")
    if not seeds:
        raise CheckFailed("evidence lists no seeds, so there is nothing to judge")
    if not baseline:
        raise CheckFailed("evidence has no baseline to compare with: add a baseline command")
    diffs = []
    for seed in seeds:
        key = str(seed)
        if key not in candidate or key not in baseline:
            raise CheckFailed(f"seed {seed} has no candidate/baseline pair in the evidence")
        if not isinstance(candidate[key], dict) or not isinstance(baseline[key], dict):
            raise CheckFailed(f"seed {seed}'s metrics are not an object in the evidence")
        a, b = candidate[key].get(metric), baseline[key].get(metric)
        if not _number(a) or not _number(b):
            raise CheckFailed(
                f"{metric} for seed {seed} is missing or not a number"
                f" (candidate {a!r}, baseline {b!r})"
            )
        diffs.append(float(a) - float(b))
    return diffs


def decide(evidence: object, threshold_path: Path = THRESHOLD) -> str:
    """The verdict on evidence already checked; raises CheckFailed below the bar."""
    metric, bar, higher_is_better = load_threshold(threshold_path)
    if not isinstance(evidence, dict):
        raise CheckFailed("evidence is not valid JSON evidence (not an object)")
    raw = paired_improvements(evidence, metric)  # candidate - baseline
    diffs = raw if higher_is_better else [-d for d in raw]  # the direction, applied once
    mean = math.fsum(diffs) / len(diffs)
    summary = (
        f"mean paired improvement in {metric} over {len(diffs)} seeds: {mean:+.4f} "
        f"(per seed {', '.join(f'{d:+.4f}' for d in diffs)}); min_improvement {bar},"
        f" {'higher' if higher_is_better else 'lower'} is better"
    )
    try:
        assert_golden_metric(mean, golden=bar, tolerance=0.0, name=f"{metric} improvement")
    except CheckFailed as err:
        raise CheckFailed(f"{summary}: below the pre-registered bar. {err}") from None
    return summary


def judge(evidence_path: Path, root: Path | None = None) -> str:
    """check-evidence, then decide, on evidence committed in the project at ``root``."""
    root = Path.cwd() if root is None else root
    try:
        evidence = check_evidence(root, evidence_path)
    except VerifyError as err:
        raise CheckFailed(f"check-evidence refused {evidence_path}: {err}") from None
    return decide(evidence, root / THRESHOLD)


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
