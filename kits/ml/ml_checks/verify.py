"""Reproducible experiment verification: ``python -m ml_checks.verify <step>``.

Steps, in order (the verify-experiment skill walks an agent through them):

* ``doctor``          environment and config checks; names the fix for each problem
* ``launch``          the smoke command, bounded by ``launch_timeout`` seconds
* ``drive``           the eval command once per seed (at least 3), plus the
                      optional ``baseline`` command on the same seeds
* ``evidence``        writes ``experiments/runs/<code_sha>/evidence.json``
* ``check-evidence``  is this evidence still valid at the current HEAD?
* ``cleanup``         removes temporary outputs listed in ``verify.toml``

Configured by ``experiments/verify.toml``. The eval and baseline commands get
``{seed}`` and ``{out}`` substituted, and must write a JSON object of metrics
to ``{out}``.

Evidence records ``code_sha``, the commit the runs were made from. Committing
the evidence moves HEAD, so evidence stays valid at a later HEAD only while
``git diff --name-only <code_sha>..HEAD`` touches nothing outside
``experiments/runs/``.

Verification proves the run is reproducible and recorded. It doesn't judge
whether the result is good: that's the verifier's job, against the
pre-registered threshold.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import platform
import shlex
import shutil
import statistics
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
MIN_SEEDS = 3
STEPS = ("doctor", "launch", "drive", "evidence", "check-evidence", "cleanup")
RUNS_DIR = "experiments/runs"
CONFIG_PATH = "experiments/verify.toml"
EVIDENCE_FIELDS = (
    "schema_version",
    "code_sha",
    "seeds",
    "metrics",
    "config",
    "data_hash",
    "commands",
    "versions",
)


class VerifyError(Exception):
    """A step failed; the message says why and what to do."""


@dataclass
class Settings:
    smoke: str
    eval: str
    seeds: list[int]
    baseline: str | None
    launch_timeout: float
    run_timeout: float
    data: list[str]
    config: str | None
    cleanup: list[str]
    required_packages: list[str]


# --- helpers -------------------------------------------------------------------


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise VerifyError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def _head(root: Path) -> str:
    return _git(root, "rev-parse", "HEAD")


def _dirty_outside_runs(root: Path) -> list[str]:
    lines = _git(root, "status", "--porcelain", "--untracked-files=all").splitlines()
    paths = [line[3:].strip().strip('"') for line in lines if line.strip()]
    return [p for p in paths if not p.startswith(RUNS_DIR + "/")]


def _changed_since(root: Path, code_sha: str) -> list[str]:
    changed = _git(root, "diff", "--name-only", f"{code_sha}..HEAD").splitlines()
    return [p for p in changed if p and not p.startswith(RUNS_DIR + "/")]


def load_settings(root: Path) -> Settings:
    path = root / CONFIG_PATH
    if not path.is_file():
        raise VerifyError(f"{CONFIG_PATH} not found: copy the template and fill in your commands")
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8")).get("verify", {})
    except tomllib.TOMLDecodeError as err:
        raise VerifyError(f"{CONFIG_PATH} is not valid TOML: {err}") from None
    for key in ("smoke", "eval", "seeds"):
        if key not in raw:
            raise VerifyError(f"{CONFIG_PATH}: [verify] needs '{key}'")
    return Settings(
        smoke=str(raw["smoke"]),
        eval=str(raw["eval"]),
        seeds=[int(s) for s in raw["seeds"]],
        baseline=str(raw["baseline"]) if raw.get("baseline") else None,
        launch_timeout=float(raw.get("launch_timeout", 120)),
        run_timeout=float(raw.get("run_timeout", 3600)),
        data=[str(p) for p in raw.get("data", [])],
        config=str(raw["config"]) if raw.get("config") else None,
        cleanup=[str(p) for p in raw.get("cleanup", [])],
        required_packages=[str(p) for p in raw.get("required_packages", [])],
    )


def _run(root: Path, command: str, timeout: float, what: str) -> subprocess.CompletedProcess[str]:
    try:
        result = subprocess.run(
            shlex.split(command),
            cwd=root,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise VerifyError(f"{what} timed out after {timeout:g}s: {command}") from None
    except FileNotFoundError as err:
        raise VerifyError(f"{what} could not start: {err}") from None
    if result.returncode != 0:
        tail = (result.stdout + result.stderr).strip().splitlines()[-15:]
        raise VerifyError(
            f"{what} exited {result.returncode}: {command}\n" + "\n".join(f"  {t}" for t in tail)
        )
    return result


def _hash_paths(root: Path, paths: list[str]) -> str:
    digest = hashlib.sha256()
    for rel in sorted(paths):
        base = root / rel
        files = sorted(p for p in base.rglob("*") if p.is_file()) if base.is_dir() else [base]
        for file in files:
            digest.update(file.relative_to(root).as_posix().encode())
            digest.update(b"\0")
            digest.update(hashlib.sha256(file.read_bytes()).digest())
    return digest.hexdigest()


def _resolved_config(root: Path, rel: str | None) -> Any:
    if rel is None:
        return None
    path = root / rel
    text = path.read_text(encoding="utf-8")
    return tomllib.loads(text) if path.suffix == ".toml" else json.loads(text)


def _versions(packages: list[str]) -> dict[str, Any]:
    found: dict[str, str | None] = {}
    for name in packages:
        try:
            found[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            found[name] = None
    return {"python": platform.python_version(), "packages": found}


def _summary(per_seed: dict[str, dict[str, float]]) -> dict[str, dict[str, float]]:
    names = sorted({m for metrics in per_seed.values() for m in metrics})
    out = {}
    for name in names:
        values = [float(per_seed[s][name]) for s in per_seed if name in per_seed[s]]
        out[name] = {
            "mean": statistics.fmean(values),
            "std": statistics.stdev(values) if len(values) > 1 else 0.0,
            "n": len(values),
        }
    return out


def _require_seeds(settings: Settings) -> None:
    if len(set(settings.seeds)) < MIN_SEEDS:
        raise VerifyError(
            f"{CONFIG_PATH} lists {len(set(settings.seeds))} distinct seeds; "
            f"at least {MIN_SEEDS} seeds are required"
        )


# --- steps ---------------------------------------------------------------------


def doctor(root: Path) -> list[str]:
    """Every problem found, each with its fix. Empty means ready."""
    problems = []
    dirty = _dirty_outside_runs(root)
    if dirty:
        problems.append(
            f"uncommitted changes outside {RUNS_DIR}/: {dirty[:10]}. "
            "commit or stash them so the runs map to an exact commit"
        )
    try:
        settings = load_settings(root)
    except VerifyError as err:
        return [*problems, str(err)]
    try:
        _require_seeds(settings)
    except VerifyError as err:
        problems.append(str(err))
    for rel in settings.data:
        if not (root / rel).exists():
            problems.append(f"data path {rel} does not exist, so it can't be hashed")
    if settings.config and not (root / settings.config).is_file():
        problems.append(f"config file {settings.config} does not exist")
    if not settings.config:
        problems.append(f"{CONFIG_PATH}: set 'config' to the run config file to record")
    for name, version in _versions(settings.required_packages)["packages"].items():
        if version is None:
            problems.append(f"required package {name} is not installed")
    return problems


def launch(root: Path) -> str:
    settings = load_settings(root)
    return _run(root, settings.smoke, settings.launch_timeout, "smoke run").stdout


def _seed_metrics(root: Path, command: str, seed: int, out: Path, timeout: float, what: str) -> Any:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.unlink(missing_ok=True)
    cmd = command.replace("{seed}", str(seed)).replace("{out}", out.as_posix())
    _run(root, cmd, timeout, f"{what} (seed {seed})")
    if not out.is_file():
        raise VerifyError(f"{what} (seed {seed}) did not write metrics to {{out}}: {cmd}")
    data = json.loads(out.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not data:
        raise VerifyError(
            f"{what} (seed {seed}) wrote {out.name}, but not a JSON object of metrics"
        )
    return data


def drive(root: Path) -> Path:
    settings = load_settings(root)
    _require_seeds(settings)
    dirty = _dirty_outside_runs(root)
    if dirty:
        raise VerifyError(f"uncommitted changes outside {RUNS_DIR}/: {dirty[:10]}; commit or stash")
    code_sha = _head(root)
    run_dir = root / RUNS_DIR / code_sha
    record: dict[str, Any] = {"code_sha": code_sha, "seeds": settings.seeds, "per_seed": {}}
    for seed in settings.seeds:
        record["per_seed"][str(seed)] = _seed_metrics(
            root, settings.eval, seed, run_dir / f"seed-{seed}.json", settings.run_timeout, "eval"
        )
    if settings.baseline:
        record["baseline"] = {
            str(seed): _seed_metrics(
                root,
                settings.baseline,
                seed,
                run_dir / f"baseline-seed-{seed}.json",
                settings.run_timeout,
                "baseline",
            )
            for seed in settings.seeds
        }
    path = run_dir / "drive.json"
    path.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")
    return path


def _latest_drive(root: Path) -> dict[str, Any]:
    candidates = sorted(
        (root / RUNS_DIR).glob("*/drive.json"), key=lambda p: p.stat().st_mtime, reverse=True
    )
    if not candidates:
        raise VerifyError("no drive results found: run drive first")
    data: dict[str, Any] = json.loads(candidates[0].read_text(encoding="utf-8"))
    return data


def evidence(root: Path) -> Path:
    settings = load_settings(root)
    record = _latest_drive(root)
    code_sha = str(record["code_sha"])
    changed = _changed_since(root, code_sha) + _dirty_outside_runs(root)
    if changed:
        raise VerifyError(
            f"the code changed since the runs at {code_sha[:12]}: {sorted(set(changed))[:10]}. "
            "repeat drive at the current commit"
        )
    data: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "code_sha": code_sha,
        "seeds": record["seeds"],
        "metrics": {"per_seed": record["per_seed"], "summary": _summary(record["per_seed"])},
        "config": _resolved_config(root, settings.config),
        "data_hash": _hash_paths(root, settings.data),
        "commands": {"smoke": settings.smoke, "eval": settings.eval, "baseline": settings.baseline},
        "versions": _versions(settings.required_packages),
    }
    if "baseline" in record:
        data["baseline"] = {
            "per_seed": record["baseline"],
            "summary": _summary(record["baseline"]),
        }
    problems = validate_evidence(data)
    if problems:
        raise VerifyError("evidence is incomplete: " + "; ".join(problems))
    path = root / RUNS_DIR / code_sha / "evidence.json"
    path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    return path


def validate_evidence(data: dict[str, Any]) -> list[str]:
    problems = [f"missing field {f}" for f in EVIDENCE_FIELDS if data.get(f) in (None, "", [], {})]
    if data.get("schema_version") not in (None, SCHEMA_VERSION):
        problems.append(f"unknown schema_version {data.get('schema_version')}")
    seeds = data.get("seeds") or []
    if seeds and len(set(seeds)) < MIN_SEEDS:
        problems.append(f"only {len(set(seeds))} seeds; at least {MIN_SEEDS} required")
    per_seed = (data.get("metrics") or {}).get("per_seed") or {}
    missing = [str(s) for s in seeds if str(s) not in per_seed]
    if missing:
        problems.append(f"metrics missing for seeds {missing}")
    if "baseline" in data:
        base = data["baseline"].get("per_seed", {})
        unpaired = [str(s) for s in seeds if str(s) not in base]
        if unpaired:
            problems.append(f"baseline missing for seeds {unpaired}")
    return problems


def check_evidence(root: Path, path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise VerifyError(f"{path} not found")
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    problems = validate_evidence(data)
    if problems:
        raise VerifyError(f"{path}: " + "; ".join(problems))
    changed = _changed_since(root, data["code_sha"])
    if changed:
        raise VerifyError(
            f"evidence is from {data['code_sha'][:12]}, and these files changed since: "
            f"{changed[:10]}. repeat the runs at the current commit"
        )
    return data


def cleanup(root: Path) -> list[str]:
    settings = load_settings(root)
    removed = []
    resolved_root = root.resolve()
    for rel in settings.cleanup:
        target = (root / rel).resolve()
        if target == resolved_root or resolved_root not in target.parents:
            raise VerifyError(f"cleanup path {rel} is outside the repository; refusing to delete")
        if target.is_dir():
            shutil.rmtree(target)
            removed.append(rel)
        elif target.exists():
            target.unlink()
            removed.append(rel)
    return removed


# --- CLI -----------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ml_checks.verify", description=__doc__)
    parser.add_argument("step", choices=STEPS)
    parser.add_argument("path", nargs="?", help="evidence.json for check-evidence")
    parser.add_argument("--root", default=".", help="repository root (default: .)")
    args = parser.parse_args(argv)
    root = Path(args.root)
    try:
        if args.step == "doctor":
            problems = doctor(root)
            for problem in problems:
                print(f"✗ {problem}")
            if problems:
                return 1
            print("✓ ready to verify")
        elif args.step == "launch":
            print(launch(root), end="")
            print("✓ smoke run passed")
        elif args.step == "drive":
            print(f"✓ runs recorded in {drive(root).relative_to(root)}")
        elif args.step == "evidence":
            print(f"✓ evidence written to {evidence(root).relative_to(root)}")
        elif args.step == "check-evidence":
            if not args.path:
                parser.error("check-evidence needs the path to an evidence.json")
            data = check_evidence(root, root / args.path)
            print(f"✓ evidence from {data['code_sha'][:12]} is valid at HEAD")
        elif args.step == "cleanup":
            print(f"✓ removed {cleanup(root) or 'nothing'}")
    except VerifyError as err:
        print(f"✗ {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
