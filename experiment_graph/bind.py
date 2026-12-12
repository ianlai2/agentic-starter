"""bind: is the evidence about the approved base commit's data and baseline?

    python -P -m experiment_graph.bind --base <checkout> --evidence <evidence.json>
        --metric accuracy --seeds 3 4 5 --baseline default

The implementer can edit any file the gate doesn't protect, including the baseline's
code and the data. So the verifier gate runs this from the trusted project tree,
against a read-only checkout of the commit the human approved (`--base`):

- the evidence's ``data_hash`` must equal the hash of the data that ``verify.toml``
  at the base lists, as it is at the base;
- the evidence must name the baseline the approved pre-registration names
  (``--baseline``; a block without a name, from before named baselines, ran
  ``default``), and that baseline's command from the base's ``verify.toml``, run at the
  base, must give the evidence's baseline value of the metric for every seed.

- the approved metric, bar and direction must match every pre-registration file the
  base's ``verify.toml`` lists: a TOML file directly, a Markdown file through its
  fenced ```toml block.

Exit 0 when all hold; exit 1 with one problem per line; exit 2 when nothing could be
compared (inconclusive, never a pass). It fails closed: evidence it can't read, a
listed file it can't compare, or a base without a baseline, is a problem, not a pass.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import re
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Any, TypeGuard

from ml_checks import verify

DEFAULT_ALPHA = 0.05  # as gates.DEFAULT_ALPHA: the level when a file states none
TOLERANCE = 1e-9  # the same seed at the same commit must give the same baseline
INCONCLUSIVE = "inconclusive: "  # a problem that says nothing was checked, not that it failed
TOML_BLOCK = re.compile(r"^```toml[ \t]*\r?\n(.*?)^```", re.M | re.S)


def _finite(v: object) -> TypeGuard[float]:
    return isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v)


def _committed_preregistration(
    base: Path, prereg: list[str], metric: str, bar: float, higher: bool, alpha: float = 0.05
) -> list[str]:
    """The approved text's metric, bar and direction must match every pre-registration
    file committed at the base: threshold.toml (which the project's judge reads) and the
    fenced ```toml block of experiment.md. A file it can't compare is a problem; comparing
    none at all is inconclusive."""
    found, compared = [], 0
    for rel in prereg:
        try:
            text = (base / rel).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as err:
            found.append(f"pre-registration {rel} at the approved base can't be read: {err}")
            continue
        if rel.endswith(".toml"):
            source: str | None = text
        elif rel.endswith(".md"):
            blocks = TOML_BLOCK.findall(text)
            if len(blocks) > 1:
                found.append(
                    f"pre-registration {rel} has {len(blocks)} fenced ```toml blocks: keep"
                    " exactly one, so there is one statement of what it fixes"
                )
                continue
            source = blocks[0] if blocks else None
        else:
            source = None
        if source is None:
            found.append(
                f"bind can't compare pre-registration {rel}: list a .toml file, or a .md file"
                " with a fenced ```toml block stating metric, min_improvement and"
                " higher_is_better"
            )
            continue
        try:
            committed = tomllib.loads(source)
        except tomllib.TOMLDecodeError as err:
            found.append(f"pre-registration {rel} at the approved base can't be read: {err}")
            continue
        missing = [
            k for k in ("metric", "min_improvement", "higher_is_better") if k not in committed
        ]
        if missing:
            found.append(
                f"pre-registration {rel} at the approved base doesn't state {missing}:"
                " a TOML pre-registration names the metric, min_improvement and"
                " higher_is_better it fixes"
            )
            continue
        compared += 1
        if committed["metric"] != metric:
            found.append(
                f"{rel} at the approved base says metric {committed['metric']!r},"
                f" the approved text {metric!r}"
            )
        if committed["min_improvement"] != bar:
            found.append(
                f"{rel} at the approved base says min_improvement {committed['min_improvement']!r},"
                f" the approved text {bar!r}"
            )
        if committed["higher_is_better"] is not higher:
            found.append(
                f"{rel} at the approved base says higher_is_better"
                f" {committed['higher_is_better']!r}, the approved text {higher!r}"
            )
        if committed.get("alpha", DEFAULT_ALPHA) != alpha:  # unstated is the default
            found.append(
                f"{rel} at the approved base says alpha {committed.get('alpha', DEFAULT_ALPHA)!r},"
                f" the approved text {alpha!r}"
            )
    if not found and compared == 0:
        found.append(INCONCLUSIVE + "no pre-registration file was compared with the approved text")
    return found


def exit_code(found: list[str]) -> int:
    """0 when nothing was found, 1 on any real problem, 2 when the only problem is that
    nothing was compared."""
    if not found:
        return 0
    return 2 if all(f.startswith(INCONCLUSIVE) for f in found) else 1


def problems(
    base: Path,
    evidence: Any,
    metric: str,
    seeds: list[int],
    scratch: Path,
    bar: float | None = None,
    higher: bool | None = None,
    alpha: float = DEFAULT_ALPHA,
    baseline: str | None = None,
) -> list[str]:
    """What keeps `evidence` from being about the approved base: its data, its baseline
    (`baseline`, the name the approved pre-registration gives; none is a problem, failing
    closed) and the committed pre-registration."""
    if not isinstance(evidence, dict):
        return ["the evidence is not a JSON object"]
    if not seeds:  # nothing compared is not bound (codex, PR 3 row 5)
        return ["no seeds to compare the baseline on: the approved seeds are empty"]
    try:
        settings = verify.load_settings(base)
        data_hash = verify._hash_paths(base, settings.data)
    except verify.VerifyError as err:
        return [f"can't read the approved base's settings or data: {err}"]
    found = (
        [INCONCLUSIVE + "no approved threshold and direction to compare the pre-registration with"]
        if bar is None or higher is None
        else _committed_preregistration(base, settings.preregistration, metric, bar, higher, alpha)
    )
    if evidence.get("data_hash") != data_hash:
        found.append(
            "the evidence's data hash differs from the data at the approved base commit:"
            " the data was changed after approval"
        )
    if not settings.baselines:
        return [*found, "verify.toml at the approved base has no baseline command"]
    if baseline is None:
        return [*found, "no approved baseline name to compare the evidence's baseline with"]
    command = settings.baselines.get(baseline)
    if command is None:
        return [
            *found,
            f"the approved baseline {baseline!r} isn't registered at the approved base, which"
            f" registers {sorted(settings.baselines)}",
        ]
    block = evidence.get("baseline")
    if not isinstance(block, dict) or not isinstance(block.get("per_seed"), dict):
        return [*found, "the evidence has no per-seed baseline"]
    recorded = block["per_seed"]
    ran = block.get("name", verify.DEFAULT_BASELINE)  # unnamed: evidence from before names
    if ran != baseline:
        return [
            *found,
            f"the evidence ran baseline {ran!r}, but the approved pre-registration names"
            f" {baseline!r}: evidence against another baseline says nothing about this one",
        ]
    for seed in seeds:
        try:
            out = verify._seed_metrics(
                base,
                command,
                seed,
                scratch / f"baseline-seed-{seed}.json",
                settings.run_timeout,
                "baseline at the approved base",
            )
        except (verify.VerifyError, ValueError) as err:
            found.append(f"the baseline didn't run at the approved base (seed {seed}): {err}")
            continue
        row = recorded.get(str(seed))
        want, got = out.get(metric), row.get(metric) if isinstance(row, dict) else None
        if not (_finite(want) and _finite(got) and abs(want - got) <= TOLERANCE):
            found.append(
                f"seed {seed}: the evidence's baseline {metric} is {got!r}, but the baseline"
                f" at the approved base gives {want!r}: the baseline was changed after approval"
            )
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m experiment_graph.bind", description=__doc__)
    parser.add_argument("--base", required=True, type=Path, help="checkout of the approved base")
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--metric", required=True)
    parser.add_argument("--seeds", required=True, type=int, nargs="+")
    parser.add_argument("--min-improvement", type=float, help="the approved threshold")
    parser.add_argument(
        "--higher-is-better",
        choices=["true", "false"],
        help="the approved direction (with --min-improvement)",
    )
    parser.add_argument(
        "--alpha", type=float, default=DEFAULT_ALPHA, help="the approved significance level"
    )
    parser.add_argument(
        "--baseline", required=True, help="the baseline the approved pre-registration names"
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as err:  # argparse exits 2 on bad arguments: a failure, not inconclusive
        return 1 if err.code == 2 else int(err.code or 0)
    if isinstance(sys.stdout, io.TextIOWrapper):  # a console that can't show ✓ still gets the text
        sys.stdout.reconfigure(errors="replace")
    try:
        evidence = json.loads(args.evidence.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        print(f"✗ can't read the evidence: {err}")
        return 1
    with tempfile.TemporaryDirectory() as scratch:
        higher = None if args.higher_is_better is None else args.higher_is_better == "true"
        found = problems(
            args.base,
            evidence,
            args.metric,
            args.seeds,
            Path(scratch),
            args.min_improvement,
            higher,
            args.alpha,
            args.baseline,
        )
    for problem in found:
        print(f"✗ {problem}")
    if not found:
        print("✓ the evidence used the approved base's data, baseline and pre-registration")
    return exit_code(found)


if __name__ == "__main__":
    sys.exit(main())
