"""Judge recorded evidence against the pre-registered threshold.

    python judge.py experiments/runs/<code_sha>/evidence.json

Runs ``verify check-evidence`` on the evidence first (it must match the code and
data, and the pre-registration must have been committed before the code that
produced it), then reads ``threshold.toml`` (``metric``, ``min_improvement``,
``higher_is_better``, and ``alpha``, default 0.05) and judges the paired
differences with ``ml_checks.stats.verdict``: PASS only if the mean improvement is
at least ``min_improvement``, its 95% interval excludes 0, and the one-sided
sign-flip p is at most ``alpha``. The improvement is candidate - baseline when
higher is better, and baseline - candidate when lower is better (a loss); the
direction is applied once, in ``stats``. Too few seeds to reach ``alpha`` (5 for
0.05) is INCONCLUSIVE ("insufficient seeds"), exit 3, never a pass.
Fails closed: evidence check-evidence refuses, fewer than 5 distinct seeds, a
repeated seed, a missing baseline, seed pair or metric, a metric that isn't a number
(a boolean included), a metric block that isn't an object, unparseable evidence or an
incomplete threshold are failures, never a pass.

``verify`` records; this decides. Run it from the project root.
"""

from __future__ import annotations

import math
import sys
import tomllib
from pathlib import Path
from typing import Any

from ml_checks import stats
from ml_checks.errors import CheckFailed
from ml_checks.verify import VerifyError, check_evidence

THRESHOLD = Path("threshold.toml")
MIN_SEEDS = 5
DEFAULT_ALPHA = 0.05
EXIT_INCONCLUSIVE = 3  # 0 pass, 1 fail, 2 usage


class Inconclusive(CheckFailed):
    """Too few seeds to test at the pre-registered alpha: never a pass."""


def load_threshold(path: Path = THRESHOLD) -> tuple[str, float, bool, float]:
    if not path.is_file():
        raise CheckFailed(f"{path} not found: pre-register the threshold before judging")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as err:
        raise CheckFailed(f"{path} is not valid TOML: {err}") from None
    metric, bar = data.get("metric"), data.get("min_improvement")
    if not isinstance(metric, str) or not metric:
        raise CheckFailed(f'{path} needs metric = "<name>"')
    if not isinstance(bar, int | float) or isinstance(bar, bool) or not math.isfinite(bar):
        raise CheckFailed(f"{path} needs min_improvement = <finite number>, got {bar!r}")
    higher = data.get("higher_is_better")
    if not isinstance(higher, bool):
        raise CheckFailed(
            f"{path} needs higher_is_better = true (accuracy, AUC) or false (a loss, an error"
            f" rate), got {higher!r}: without it a worse loss reads as a gain"
        )
    alpha = data.get("alpha", DEFAULT_ALPHA)
    if (
        not isinstance(alpha, int | float)
        or isinstance(alpha, bool)
        or not math.isfinite(alpha)
        or not 0 < alpha < 1
    ):
        raise CheckFailed(f"{path}: alpha must be a number in (0, 1), got {alpha!r}")
    return metric, float(bar), higher, float(alpha)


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
    """The verdict on evidence already checked. Raises CheckFailed on a fail, and
    Inconclusive (a CheckFailed) on insufficient seeds."""
    metric, bar, higher_is_better, alpha = load_threshold(threshold_path)
    if not isinstance(evidence, dict):
        raise CheckFailed("evidence is not valid JSON evidence (not an object)")
    raw = paired_improvements(evidence, metric)  # candidate - baseline; stats orients it
    v = stats.verdict(raw, min_improvement=bar, higher_is_better=higher_is_better, alpha=alpha)
    summary = (
        f"{metric}, {'higher' if higher_is_better else 'lower'} is better: {v.summary()}"
        f" (per seed {', '.join(f'{d:+.4f}' for d in v.per_seed)}); min_improvement {bar},"
        f" alpha {alpha:g}"
    )
    if v.status == "inconclusive":
        raise Inconclusive(f"{summary}: " + "; ".join(v.reasons))
    if v.status != "pass":
        raise CheckFailed(f"{summary}: " + "; ".join(v.reasons))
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
    except Inconclusive as err:
        print(f"INCONCLUSIVE: {err}", file=sys.stderr)
        return EXIT_INCONCLUSIVE
    except CheckFailed as err:
        print(f"FAIL: {err}", file=sys.stderr)
        return 1
    print(f"PASS: {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
