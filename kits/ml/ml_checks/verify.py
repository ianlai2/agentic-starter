"""Reproducible experiment verification: ``python -m ml_checks.verify <step>``.

Steps, in order (the verify-experiment skill walks an agent through them):

* ``doctor``          environment and config checks; names the fix for each problem
* ``launch``          the smoke command, bounded by ``launch_timeout`` seconds
* ``drive``           the eval command once per seed (at least 5, none repeated), plus the
                      registered baseline on the same seeds (``--baseline NAME`` picks one
                      of ``[verify.baselines.<name>]``; the old single ``baseline`` is
                      ``default``), whose name the evidence records
* ``evidence``        writes ``experiments/runs/<code_sha>/evidence.json``
* ``check-evidence``  is this evidence still valid at the current HEAD?
* ``cleanup``         removes temporary outputs listed in ``verify.toml``

Configured by ``experiments/verify.toml``. The eval and baseline commands get
``{seed}`` and ``{out}`` substituted, and must write a JSON object of metrics
to ``{out}``. Both must pass ``{seed}`` as an argument (a ``{seed}`` in a shell
comment doesn't count), and every eval metric must vary
with the seed: identical values across all seeds are refused, because they
usually mean the seed never reached the randomness. Report constants (such as
the test-set size) somewhere other than the metrics file.

``preregistration`` lists the files that fix the metric and threshold.
check-evidence refuses unless they were committed in an earlier commit than
``code_sha`` and are unchanged since, so a threshold can't be chosen after the
results and committed with them.

Evidence records ``code_sha``, the commit the runs were made from. Committing
the evidence moves HEAD, so evidence stays valid at a later HEAD only while
``git diff --no-renames --name-only <code_sha>..HEAD`` touches nothing outside
``experiments/runs/`` and the working tree has no uncommitted changes outside it.
Only verify's own files under ``experiments/runs/<sha>/`` (``drive.json``,
``seed-*.json``, ``baseline-seed-*.json``, ``evidence.json``) are exempt; any
other file there counts as code.

check-evidence also requires the committed ``seed-*.json`` files to match the
metrics in evidence, the summary to match the per-seed values, and the run
folder to be unedited since it was committed. Config values under keys that look
secret (token, secret, password, api_key, credential, private_key) are written
as ``<redacted>``. A timeout or Ctrl-C kills the command and every process it
started.

Can't detect or prevent:

* changes to gitignored files: ``git status`` and ``git diff`` don't see them,
  so a gitignored config or helper the eval reads can change without
  invalidating evidence. List such inputs under ``data`` so they are hashed
* secrets written into the commands themselves (only the config is redacted)
* a committed edit that changes a seed file, the evidence and its summary
  together, consistently: the files agree with each other, so only review of
  the commit catches it
* commands are split with POSIX shell rules (``shlex``), so on Windows write
  paths in ``verify.toml`` with forward slashes

Verification proves the run is reproducible and recorded. It doesn't judge
whether the result is good: that's the verifier's job, against the
pre-registered threshold.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.metadata
import io
import json
import math
import os
import platform
import re
import shlex
import shutil
import signal
import statistics
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
MIN_SEEDS = 5  # never fewer, whatever the test and alpha (user-approved floor)
STEPS = ("doctor", "launch", "drive", "evidence", "check-evidence", "cleanup")
RUNS_DIR = "experiments/runs"
# Only the files verify itself writes are exempt from "the code changed" checks.
# Anything else under experiments/runs/ (a helper script, say) counts as code.
TOOL_OUTPUT = re.compile(
    r"experiments/runs/(?:[0-9a-f]{40}|[0-9a-f]{64})/"
    r"(?:drive|evidence|seed-\d+|baseline-seed-\d+)\.json"
)
COMMIT_ID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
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
    # name -> command: each [verify.baselines.<name>] command, or the old single
    # `baseline` read as "default" (read_baselines).
    baselines: dict[str, str]
    launch_timeout: float
    run_timeout: float
    data: list[str]
    config: str | None
    cleanup: list[str]
    required_packages: list[str]
    preregistration: list[str]


# --- helpers -------------------------------------------------------------------


def _git(root: Path, *args: str, strip: bool = True) -> str:
    # git prints UTF-8 whatever the locale; decoding it in the locale's codepage
    # crashed check-evidence on Windows on a pre-registration with a dash in it.
    result = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, encoding="utf-8", check=False
    )
    if result.returncode != 0:
        raise VerifyError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout.strip() if strip else result.stdout


def _head(root: Path) -> str:
    return _git(root, "rev-parse", "HEAD")


def _dirty_outside_runs(root: Path) -> list[str]:
    # -z keeps the two status columns intact and paths unquoted; --no-renames lists
    # a renamed file under its old path as well as its new one.
    out = _git(
        root, "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all", strip=False
    )
    paths = [entry[3:] for entry in out.split("\0") if entry]
    return [p for p in paths if not TOOL_OUTPUT.fullmatch(p)]


def _changed_since(root: Path, code_sha: str) -> list[str]:
    # --no-renames: a rename into runs/ must still list the file it removed.
    changed = _git(root, "diff", "--no-renames", "--name-only", f"{code_sha}..HEAD").splitlines()
    return [p for p in changed if p and not TOOL_OUTPUT.fullmatch(p)]


DEFAULT_BASELINE = "default"


def read_baselines(raw: dict[str, Any]) -> dict[str, str]:
    """The baselines a [verify] table registers, name -> command: each
    `[verify.baselines.<name>] command = "..."`, or the old single `baseline = "..."` read
    as "default"; none is {}. Both forms at once, an empty table, a name without a command
    or a command without {seed} is refused, naming the fix. The experiment graph's gate
    reads the same way (`gates.registered_baselines`), and a test holds the two together."""
    old, named = raw.get("baseline"), raw.get("baselines")
    if old is not None and named is not None:
        raise VerifyError(
            f"{CONFIG_PATH}: [verify] has both 'baseline' and [verify.baselines]: keep one,"
            " moving the single command to [verify.baselines.default]"
        )
    if named is None and old is None:
        return {}
    if named is None:
        named = {DEFAULT_BASELINE: {"command": old}}
    if not isinstance(named, dict) or not named:
        raise VerifyError(
            f"{CONFIG_PATH}: [verify.baselines] names no baseline: add"
            ' [verify.baselines.<name>] with command = "<command with {seed}>"'
        )
    out = {}
    for name, entry in named.items():
        command = entry.get("command") if isinstance(entry, dict) else None
        if not isinstance(command, str) or not command.strip():
            raise VerifyError(
                f'{CONFIG_PATH}: baseline {name!r} needs command = "<command with {{seed}}>"'
            )
        if not _uses_seed(command):
            raise VerifyError(
                f"{CONFIG_PATH}: the baseline {name!r} command has no {{seed}}, so every seed"
                " would run the same thing. Pass the seed to your script with {seed}"
            )
        out[str(name)] = command
    return out


def choose_baseline(settings: Settings, name: str | None) -> str | None:
    """The baseline a run compares with: `name` (`--baseline`), which must be registered;
    unnamed, the only registered one, or none when none is registered. Several and none
    named is refused: the run would have to guess which one the pre-registration meant."""
    if name is not None:
        if name not in settings.baselines:
            raise VerifyError(
                f"--baseline {name!r}: {CONFIG_PATH} registers baselines"
                f" {sorted(settings.baselines)}"
            )
        return name
    if len(settings.baselines) > 1:
        raise VerifyError(
            f"{CONFIG_PATH} registers baselines {sorted(settings.baselines)}: pass --baseline"
            " NAME, the one the pre-registration names"
        )
    return next(iter(settings.baselines), None)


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
    prereg = raw.get("preregistration")
    if (
        not isinstance(prereg, list)
        or not prereg
        or not all(isinstance(p, str) and p for p in prereg)
    ):
        raise VerifyError(
            f"{CONFIG_PATH}: [verify] needs 'preregistration' with at least one file, the files "
            'that fix the metric and threshold before any run (e.g. ["openspec/changes/<id>/'
            'experiment.md"]). check-evidence refuses results run in the same commit that wrote '
            "them, and an empty list would switch that check off"
        )
    if not _uses_seed(str(raw["eval"])):
        raise VerifyError(
            f"{CONFIG_PATH}: the 'eval' command has no {{seed}}, so every seed would run "
            "the same thing. Pass the seed to your script with {seed}"
        )
    return Settings(
        smoke=str(raw["smoke"]),
        eval=str(raw["eval"]),
        seeds=[int(s) for s in raw["seeds"]],
        baselines=read_baselines(raw),
        launch_timeout=float(raw.get("launch_timeout", 120)),
        run_timeout=float(raw.get("run_timeout", 3600)),
        data=[str(p) for p in raw.get("data", [])],
        config=str(raw["config"]) if raw.get("config") else None,
        cleanup=[str(p) for p in raw.get("cleanup", [])],
        required_packages=[str(p) for p in raw.get("required_packages", [])],
        preregistration=list(prereg),
    )


def _uses_seed(command: str) -> bool:
    """True if {seed} is in an argument of the command, not in a shell comment."""
    try:
        words = shlex.split(command, comments=True)
    except ValueError as err:
        raise VerifyError(f"{CONFIG_PATH}: can't parse the command {command!r}: {err}") from None
    return any("{seed}" in word for word in words)


def _kill_tree(proc: subprocess.Popen[str]) -> None:
    """Kill the command and everything it started, so no grandchild keeps its pipes open."""
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, check=False
        )
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
    proc.kill()


def _run(root: Path, command: str, timeout: float, what: str) -> subprocess.CompletedProcess[str]:
    group: dict[str, Any] = (
        {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
        if sys.platform == "win32"
        else {"start_new_session": True}
    )
    try:
        proc = subprocess.Popen(
            shlex.split(command),
            cwd=root,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            **group,
        )
    except FileNotFoundError as err:
        raise VerifyError(f"{what} could not start: {err}") from None
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except BaseException as err:  # timeout, Ctrl-C, anything: never leave the run going
        _kill_tree(proc)
        if not isinstance(err, subprocess.TimeoutExpired):
            raise
        # A process outside the tree may still hold the pipes; report the timeout anyway.
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.communicate(timeout=5)
        raise VerifyError(f"{what} timed out after {timeout:g}s: {command}") from None
    result = subprocess.CompletedProcess(proc.args, proc.returncode, stdout, stderr)
    if result.returncode != 0:
        tail = (result.stdout + result.stderr).strip().splitlines()[-15:]
        raise VerifyError(
            f"{what} exited {result.returncode}: {command}\n" + "\n".join(f"  {t}" for t in tail)
        )
    return result


def _hash_paths(root: Path, paths: list[str]) -> str:
    if not paths:
        raise VerifyError(
            f"{CONFIG_PATH}: 'data' is empty, so the runs can't record what data they used. "
            "List the data files or folders"
        )
    digest = hashlib.sha256()
    for rel in sorted(paths):
        base = root / rel
        if not base.exists():
            raise VerifyError(f"data path {rel} does not exist, so it can't be hashed")
        files = sorted(p for p in base.rglob("*") if p.is_file()) if base.is_dir() else [base]
        if not files:
            raise VerifyError(
                f"data path {rel} has no files, so its hash would prove nothing about the"
                " data the runs saw. Point 'data' at the files, or put them there"
            )
        for file in files:
            digest.update(file.relative_to(root).as_posix().encode())
            digest.update(b"\0")
            digest.update(hashlib.sha256(file.read_bytes()).digest())
    return digest.hexdigest()


# A key is secret when its last word names a credential (api_token, client_secret,
# password, passphrase, credentials), when it is spelled as one word (apikey,
# privatekey, accessToken), or when it ends in "key" (openai_key, a bare `key`
# under [wandb]) unless the key is a known non-secret one (sort_key, rng_key).
# Settings that only mention tokens (max_tokens, pad_token_id, bos_token) are kept.
_SECRET_LAST_WORD = {
    "token", "secret", "password", "passwd", "pwd", "passphrase", "credential", "credentials",
}  # fmt: skip
_SECRET_JOINED = ("apikey", "privatekey", "secretkey", "accesskey", "accesstoken", "authtoken")
REDACTED = "<redacted>"
_TOKENIZER_TOKENS = {"bos", "eos", "pad", "unk", "sep", "cls", "mask"}
_NOT_SECRET_KEY = {
    "sort", "primary", "foreign", "cache", "group", "join", "hash", "partition", "index",
    "lookup", "dict", "metric", "label", "target", "id", "feature", "column", "split",
    "seed", "rng", "prng", "random", "monitor",
}  # fmt: skip


def _is_secret_key(key: str) -> bool:
    words = [w.lower() for w in re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])", key)]
    if not words:
        return False
    last, before = words[-1], words[-2] if len(words) > 1 else ""
    if last == "token" and before in _TOKENIZER_TOKENS:
        return False
    if last in _SECRET_LAST_WORD or "".join(words).endswith(_SECRET_JOINED):
        return True
    return last == "key" and before not in _NOT_SECRET_KEY


def _redact(value: Any) -> Any:
    """Replace values under secret-looking keys, so evidence can be committed safely."""
    if isinstance(value, dict):
        return {k: REDACTED if _is_secret_key(str(k)) else _redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact(v) for v in value]
    return value


def _resolved_config(root: Path, rel: str | None) -> Any:
    if rel is None:
        return None
    path = root / rel
    text = path.read_text(encoding="utf-8")
    return _redact(tomllib.loads(text) if path.suffix == ".toml" else json.loads(text))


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


def _repeated_seeds(seeds: list[int]) -> list[int]:
    """Seeds listed more than once: each seed is one pair, so a repeat would count twice."""
    return sorted({s for s in seeds if seeds.count(s) > 1})


def _require_seeds(settings: Settings) -> None:
    for seed in _repeated_seeds(settings.seeds):
        raise VerifyError(
            f"{CONFIG_PATH}: seed {seed} is listed more than once; each seed is one paired run,"
            " so list every seed once"
        )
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
    if not settings.data:
        problems.append(
            f"{CONFIG_PATH}: list the data files or folders in 'data' so they are hashed"
        )
    for rel in settings.data:
        if not (root / rel).exists():
            problems.append(f"data path {rel} does not exist, so it can't be hashed")
    if settings.config and not (root / settings.config).is_file():
        problems.append(f"config file {settings.config} does not exist")
    if not settings.config:
        problems.append(f"{CONFIG_PATH}: set 'config' to the run config file to record")
    for rel in settings.preregistration:
        if not _git_ok(root, "ls-files", "--error-unmatch", "--", rel):
            problems.append(
                f"pre-registration {rel} is not committed: commit it on its own, before the "
                "code that runs the experiment"
            )
    for name, version in _versions(settings.required_packages)["packages"].items():
        if version is None:
            problems.append(f"required package {name} is not installed")
    return problems


def _runs_root(root: Path) -> Path:
    """`experiments/runs`, refused if it or a folder above it inside the repository is a
    link: drive and evidence would otherwise write their files wherever it points."""
    path = root
    for part in Path(RUNS_DIR).parts:
        path = path / part
        if path.is_symlink() or (
            path.exists() and not path.resolve().is_relative_to(root.resolve())
        ):
            raise VerifyError(
                f"{path.relative_to(root).as_posix()} links outside the repository, so run"
                f" files would be written there: make {RUNS_DIR} a real folder"
            )
    return path


def _inside_runs(root: Path, path: Path) -> Path:
    """`path`, refused if it or any folder between it and the repository is a link or
    resolves outside the repository: an eval can swap `runs/<sha>` for a link while it
    runs, and verify would then read and write its files wherever that points."""
    _runs_root(root)
    rel = path.relative_to(root)
    here = root
    for part in rel.parts:
        here = here / part
        if here.is_symlink() or (
            here.exists() and not here.resolve().is_relative_to(root.resolve())
        ):
            raise VerifyError(
                f"{here.relative_to(root).as_posix()} links outside the repository, so run"
                f" files would be read or written there: make {RUNS_DIR} and everything in it"
                " real folders and files"
            )
    return path


def launch(root: Path) -> str:
    settings = load_settings(root)
    return _run(root, settings.smoke, settings.launch_timeout, "smoke run").stdout


def _seed_metrics(root: Path, command: str, seed: int, out: Path, timeout: float, what: str) -> Any:
    in_runs = out.is_relative_to(root / RUNS_DIR)  # a caller may write elsewhere (a temp dir)
    if in_runs:
        _inside_runs(root, out.parent)
    out.parent.mkdir(parents=True, exist_ok=True)
    if in_runs:
        _inside_runs(root, out)
    out.unlink(missing_ok=True)
    # Quote the path: the command is split with shell rules, and a repo path can contain spaces.
    cmd = command.replace("{seed}", str(seed)).replace("{out}", shlex.quote(out.as_posix()))
    _run(root, cmd, timeout, f"{what} (seed {seed})")
    if in_runs:
        _inside_runs(root, out)  # the eval may have swapped its folder for a link
    if not out.is_file():
        raise VerifyError(f"{what} (seed {seed}) did not write metrics to {{out}}: {cmd}")
    data = json.loads(out.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not data:
        raise VerifyError(
            f"{what} (seed {seed}) wrote {out.name}, but not a JSON object of metrics"
        )
    return data


def drive(root: Path, baseline: str | None = None) -> Path:
    runs = _runs_root(root)
    settings = load_settings(root)
    name = choose_baseline(settings, baseline)
    _require_seeds(settings)
    dirty = _dirty_outside_runs(root)
    if dirty:
        raise VerifyError(f"uncommitted changes outside {RUNS_DIR}/: {dirty[:10]}; commit or stash")
    code_sha = _head(root)
    run_dir = runs / code_sha
    # Hash the data before the runs, so evidence can prove the runs saw this data.
    record: dict[str, Any] = {
        "code_sha": code_sha,
        "seeds": settings.seeds,
        "data_hash": _hash_paths(root, settings.data),
        "per_seed": {},
    }
    for seed in settings.seeds:
        record["per_seed"][str(seed)] = _seed_metrics(
            root, settings.eval, seed, run_dir / f"seed-{seed}.json", settings.run_timeout, "eval"
        )
    if name is not None:
        record["baseline_name"] = name
        record["baseline"] = {
            str(seed): _seed_metrics(
                root,
                settings.baselines[name],
                seed,
                run_dir / f"baseline-seed-{seed}.json",
                settings.run_timeout,
                "baseline",
            )
            for seed in settings.seeds
        }
    path = _inside_runs(root, run_dir / "drive.json")
    path.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")
    return path


def _latest_drive(root: Path) -> dict[str, Any]:
    candidates = sorted(
        (root / RUNS_DIR).glob("*/drive.json"), key=lambda p: p.stat().st_mtime, reverse=True
    )
    if not candidates:
        raise VerifyError("no drive results found: run drive first")
    latest = _inside_runs(root, candidates[0])
    data: dict[str, Any] = json.loads(latest.read_text(encoding="utf-8"))
    return data


def evidence(root: Path, baseline: str | None = None) -> Path:
    runs = _runs_root(root)
    settings = load_settings(root)
    record = _latest_drive(root)
    # A drive from before named baselines ran the single one, "default".
    ran = str(record.get("baseline_name", DEFAULT_BASELINE)) if "baseline" in record else None
    if baseline is not None and ran != baseline:
        raise VerifyError(
            f"--baseline {baseline!r}, but the latest drive ran baseline {ran!r}:"
            f" repeat drive with --baseline {baseline}"
        )
    bad = _non_finite(record["per_seed"], "metric") + _non_finite(
        record.get("baseline", {}), "baseline"
    )
    if bad:
        raise VerifyError("evidence refused: " + "; ".join(bad))
    code_sha = str(record["code_sha"])
    data_hash = _hash_paths(root, settings.data)
    if data_hash != record.get("data_hash"):
        raise VerifyError(
            "the data changed since drive (its hash differs), so the metrics don't match it. "
            "repeat drive"
        )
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
        "data_hash": data_hash,
        "commands": {
            "smoke": settings.smoke,
            "eval": settings.eval,
            "baseline": settings.baselines.get(ran) if ran is not None else None,
        },
        "versions": _versions(settings.required_packages),
    }
    if "baseline" in record:
        data["baseline"] = {
            "name": ran,
            "per_seed": record["baseline"],
            "summary": _summary(record["baseline"]),
        }
    problems = validate_evidence(data)
    if problems:
        raise VerifyError("evidence is incomplete: " + "; ".join(problems))
    path = _inside_runs(root, runs / code_sha / "evidence.json")
    path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    return path


def _non_finite(per_seed: dict[str, Any], what: str) -> list[str]:
    bad = []
    for seed, metrics in per_seed.items():
        for name, value in (metrics or {}).items():
            number = (
                value if isinstance(value, int | float) and not isinstance(value, bool) else None
            )
            if number is None or not math.isfinite(number):
                bad.append(f"{what} {name} for seed {seed} is {value!r}, not a finite number")
    return bad


def _identical_across_seeds(per_seed: dict[str, Any], what: str) -> list[str]:
    if len(per_seed) < 2:
        return []
    names = set.intersection(*(set(m or {}) for m in per_seed.values()))
    return [
        f"{what} {name} is identical across all seeds ({next(iter(per_seed.values()))[name]!r}): "
        "the seed probably isn't reaching the randomness"
        for name in sorted(names)
        if len({repr(m[name]) for m in per_seed.values()}) == 1
    ]


def validate_evidence(data: dict[str, Any]) -> list[str]:
    if not isinstance(data, dict):
        return [f"evidence is not a JSON object (got {type(data).__name__})"]
    problems = [f"missing field {f}" for f in EVIDENCE_FIELDS if data.get(f) in (None, "", [], {})]
    code_sha = data.get("code_sha")
    if code_sha and not COMMIT_ID.fullmatch(str(code_sha)):
        problems.append(f"code_sha {code_sha!r} is not a full commit id")
    if data.get("schema_version") not in (None, SCHEMA_VERSION):
        problems.append(f"unknown schema_version {data.get('schema_version')}")
    seeds = data.get("seeds") or []
    if not isinstance(seeds, list) or any(type(s) is not int for s in seeds):
        problems.append(f"seeds must be a list of integers, got {seeds!r}")
        seeds = [s for s in seeds if type(s) is int] if isinstance(seeds, list) else []
    problems += [f"seed {s} is listed more than once" for s in _repeated_seeds(seeds)]
    if seeds and len(set(seeds)) < MIN_SEEDS:
        problems.append(f"only {len(set(seeds))} seeds; at least {MIN_SEEDS} required")
    metrics, per_seed, shape = _metric_block(data.get("metrics"), "metrics")
    problems += shape
    missing = [str(s) for s in seeds if str(s) not in per_seed]
    if missing:
        problems.append(f"metrics missing for seeds {missing}")
    problems += _unlisted_seeds(per_seed, seeds, "metrics")
    problems += _non_finite(per_seed, "metric")
    problems += _identical_across_seeds(per_seed, "metric")
    problems += _uneven_metrics(per_seed, "metric")
    problems += _summary_mismatch(metrics, "metrics")
    if "baseline" in data:
        baseline, base, shape = _metric_block(data["baseline"], "baseline")
        problems += shape
        unpaired = [str(s) for s in seeds if str(s) not in base]
        if unpaired:
            problems.append(f"baseline missing for seeds {unpaired}")
        problems += _unlisted_seeds(base, seeds, "baseline")
        problems += _non_finite(base, "baseline")
        problems += _uneven_metrics(base, "baseline")
        problems += _summary_mismatch(baseline, "baseline")
        named = data["baseline"].get("name") if isinstance(data["baseline"], dict) else None
        if named is not None and (not isinstance(named, str) or not named.strip()):
            problems.append(f"baseline name must be a non-empty string, got {named!r}")
    versions = data.get("versions")
    packages = versions.get("packages") if isinstance(versions, dict) else None
    if not isinstance(packages, dict):
        problems.append(
            f"versions.packages must be an object of package versions, got {packages!r}"
        )
    else:
        absent = sorted(name for name, version in packages.items() if not version)
        if absent:
            problems.append(f"required packages with no recorded version: {absent}")
    return problems


def _metric_block(
    block: Any, what: str
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], list[str]]:
    """A metrics or baseline block, its per-seed entries that are objects, and what is
    wrong with its shape: the checks after this read only the shape they expect, so
    malformed evidence is reported, never a crash."""
    if block is None:
        return {}, {}, []
    if not isinstance(block, dict):
        return {}, {}, [f"{what} must be an object with per_seed, got {type(block).__name__}"]
    raw = block.get("per_seed") or {}
    if not isinstance(raw, dict):
        return {**block, "per_seed": {}}, {}, [f"{what} per_seed must be an object keyed by seed"]
    found = _empty_metrics(raw, "metric" if what == "metrics" else what)
    kept = {k: v for k, v in raw.items() if isinstance(v, dict) and v}
    return {**block, "per_seed": kept}, kept, found


def _unlisted_seeds(per_seed: Any, seeds: list[Any], what: str) -> list[str]:
    """Every per-seed entry must belong to a listed seed, or it has no seed file behind it."""
    if not isinstance(per_seed, dict):
        return [f"{what} per_seed must be an object keyed by seed"]
    extra = sorted(set(map(str, per_seed)) - {str(s) for s in seeds})
    return [f"{what} has entries for seeds {extra} that aren't in seeds"] if extra else []


def _empty_metrics(per_seed: Any, what: str) -> list[str]:
    """A seed with no metrics has nothing to verify; every other check would pass vacuously."""
    if not isinstance(per_seed, dict):
        return []
    bad = sorted(str(s) for s, m in per_seed.items() if not isinstance(m, dict) or not m)
    return [f"{what}s: seeds {bad} have no metrics (an empty or non-object entry)"] if bad else []


def _uneven_metrics(per_seed: dict[str, Any], what: str) -> list[str]:
    """Every seed must report the same metrics, or the summary compares unlike things."""
    if not per_seed:
        return []
    names = [set(m or {}) for m in per_seed.values()]
    every = set.union(*names)
    partial = sorted(every - set.intersection(*names))
    return [f"{what} {name} is missing for some seeds" for name in partial]


def _summary_mismatch(block: dict[str, Any], what: str) -> list[str]:
    """The stored summary must be the one the per-seed metrics give (no hand edits)."""
    per_seed = block.get("per_seed") or {}
    stored = block.get("summary")
    if not per_seed or _non_finite(per_seed, what) or _uneven_metrics(per_seed, what):
        return []
    expected = _summary(per_seed)
    ok = isinstance(stored, dict) and set(stored) == set(expected)
    if isinstance(stored, dict) and ok:
        for name, stats in expected.items():
            got = stored[name] if isinstance(stored[name], dict) else {}
            ok = ok and all(
                isinstance(got.get(k), int | float) and math.isclose(got[k], v, abs_tol=1e-12)
                for k, v in stats.items()
            )
    return [] if ok else [f"{what} summary doesn't match the per-seed values; don't edit evidence"]


def _require_seed_files_match(run_dir: Path, data: dict[str, Any]) -> None:
    """The per-seed metrics in evidence must be the ones the runs wrote."""
    blocks = [("seed", data["metrics"]["per_seed"])]
    if "baseline" in data:
        blocks.append(("baseline-seed", data["baseline"]["per_seed"]))
    for prefix, per_seed in blocks:
        for seed in data["seeds"]:
            name = f"{prefix}-{seed}.json"
            file = run_dir / name
            if not file.is_file():
                raise VerifyError(
                    f"{name} is missing next to evidence.json, so its metrics can't be checked. "
                    f"Commit the whole {RUNS_DIR}/<code_sha>/ folder"
                )
            try:
                written = json.loads(file.read_text(encoding="utf-8"))
            except json.JSONDecodeError as err:
                raise VerifyError(f"{name} is not valid JSON ({err})") from None
            if written != per_seed[str(seed)]:
                raise VerifyError(
                    f"evidence.json and {name} disagree on the metrics for seed {seed}: "
                    "one was edited. Repeat drive and evidence"
                )


def _require_unedited_since_commit(root: Path, path: Path) -> None:
    """Once evidence is committed, the copy being checked must be the committed one."""
    rel = path.resolve().relative_to(root.resolve()).as_posix()
    tracked = subprocess.run(
        ["git", "ls-files", "--error-unmatch", "--", rel], cwd=root, capture_output=True
    )
    if tracked.returncode != 0:
        return  # not committed yet: the checks above are all there is
    edited = _git(root, "status", "--porcelain", "--", f"{Path(rel).parent.as_posix()}/")
    if edited:
        raise VerifyError(
            f"the run folder of {rel} differs from the committed copy: {edited.splitlines()[:5]}. "
            "Evidence is never edited by hand; repeat drive and evidence"
        )


def _git_ok(root: Path, *args: str) -> bool:
    return subprocess.run(["git", *args], cwd=root, capture_output=True).returncode == 0


def _require_preregistered_first(
    root: Path, code_sha: str, files: list[str], metrics: set[str] | None = None
) -> None:
    """The pre-registration must be committed in an earlier commit than the code that ran,
    say something there, and name at least one of the evidence's `metrics`.

    Changes after code_sha are refused by the changed-since check. What this can't see:
    results looked at before the pre-registration was committed, but never committed;
    and whether its text fixes a threshold (the kit doesn't parse its format).
    """
    if not files:
        raise VerifyError(
            "the pre-registration lists no files: name at least one file that fixed the metric"
            " and threshold before the runs, or the order check has nothing to check"
        )
    missing = [f for f in files if not _git_ok(root, "cat-file", "-e", f"{code_sha}:{f}")]
    if missing:
        raise VerifyError(
            f"pre-registration {missing} is not in commit {code_sha[:12]}, which produced the "
            "results: a threshold written after the runs isn't pre-registered. Commit the "
            "pre-registration first, then run on fresh seeds"
        )
    texts = {f: _git(root, "show", f"{code_sha}:{f}") for f in files}
    empty = [f for f, text in texts.items() if not text.strip()]
    if empty:
        raise VerifyError(
            f"pre-registration {empty} is empty at {code_sha[:12]}: an empty file fixes"
            " nothing. Write the metric and threshold, commit, then run on fresh seeds"
        )
    joined = "\n".join(texts.values())
    if metrics and not any(re.search(rf"\b{re.escape(m)}\b", joined) for m in metrics):
        raise VerifyError(
            f"pre-registration {files} names none of the metrics the evidence reports"
            f" ({sorted(metrics)}), so it didn't fix what is compared. Name the metric and"
            " its threshold, commit, then run on fresh seeds"
        )
    last = _git(root, "log", "-1", "--format=%H", code_sha, "--", *files)
    if last == code_sha:
        raise VerifyError(
            f"pre-registration {files} was written in the same commit as the code that "
            f"produced the results ({code_sha[:12]}), so nothing shows it came first. "
            "Commit the pre-registration on its own, then the code, then run on fresh seeds"
        )


def check_evidence(root: Path, path: Path, *, skip_data_hash: bool = False) -> dict[str, Any]:
    """Refuse evidence that no longer matches the code or the data, or whose
    pre-registration wasn't committed before the code that produced it.

    ``skip_data_hash`` is for places that don't have the data, such as CI with a
    gitignored dataset. The CLI says so when it is used.
    """
    if not path.resolve().is_relative_to(root.resolve()):
        raise VerifyError(
            f"{path} is outside the repository at {root}: check the evidence where it was "
            f"committed, under {RUNS_DIR}/<code_sha>/"
        )
    if not path.is_file():
        raise VerifyError(f"{path} not found")
    try:
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as err:
        raise VerifyError(
            f"{path} is not valid JSON ({err}); don't edit evidence by hand"
        ) from None
    problems = validate_evidence(data)
    if problems:
        raise VerifyError(f"{path}: " + "; ".join(problems))
    if path.resolve().parent.name != data["code_sha"]:
        raise VerifyError(
            f"{path} records code_sha {data['code_sha'][:12]}, but its directory is "
            f"{path.resolve().parent.name[:12]}. Evidence lives in {RUNS_DIR}/<code_sha>/"
        )
    _require_seed_files_match(path.parent, data)
    _require_unedited_since_commit(root, path)
    metrics = {m for seed in data["metrics"]["per_seed"].values() for m in seed}
    prereg = load_settings(root).preregistration
    _require_preregistered_first(root, data["code_sha"], prereg, metrics)
    changed = _changed_since(root, data["code_sha"]) + _dirty_outside_runs(root)
    if changed:
        raise VerifyError(
            f"evidence is from {data['code_sha'][:12]}, and these files changed since: "
            f"{sorted(set(changed))[:10]}. repeat the runs at the current commit"
        )
    if not skip_data_hash:
        try:
            current = _hash_paths(root, load_settings(root).data)
        except VerifyError as err:
            raise VerifyError(
                f"{err}. Run with --skip-data-hash where the data isn't available"
            ) from err
        if current != data["data_hash"]:
            raise VerifyError(
                f"the data changed since the evidence was recorded at {data['code_sha'][:12]} "
                "(its hash differs). repeat the runs, or restore the data"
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
        git_dir = resolved_root / ".git"
        if target == git_dir or git_dir in target.parents:
            raise VerifyError(f"cleanup path {rel} is inside .git; refusing to delete")
        tracked = _git(root, "ls-files", "--", target.relative_to(resolved_root).as_posix())
        if tracked:
            raise VerifyError(
                f"cleanup path {rel} holds files tracked by git ({tracked.splitlines()[0]}…); "
                "refusing to delete. List only generated outputs in 'cleanup'"
            )
        if target.is_dir():
            shutil.rmtree(target)
            removed.append(rel)
        elif target.exists():
            target.unlink()
            removed.append(rel)
    return removed


# --- CLI -----------------------------------------------------------------------


TERMINATION_SIGNALS = tuple(
    getattr(signal, name) for name in ("SIGTERM", "SIGHUP") if hasattr(signal, name)
)


def _exit_on_termination() -> None:
    """Turn SIGTERM/SIGHUP into SystemExit, so ``_run`` kills the command's process tree.

    The command runs in its own process group (so a timeout can kill the whole
    tree), which also means it no longer dies with verify. On Windows a
    termination can't be caught; only Ctrl-C and timeouts clean up there.
    """

    def stop(signum: int, _frame: object) -> None:
        raise SystemExit(128 + signum)

    for sig in TERMINATION_SIGNALS:
        signal.signal(sig, stop)


NOT_ISOLATED = "inconclusive (gate not isolated)"
NOT_ISOLATED_WHY = (
    "these checks ran from a tree the implementer could write (the checker, its compute"
    " and the evidence), so they can't accept a result; a human decides"
)
"""The owner decided on 10 December that the test gate is inconclusive unless it is
isolated. Nothing here is isolated yet (that is agentgraph's work), so every
check-evidence that finds nothing wrong ends with this verdict, never a pass."""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ml_checks.verify", description=__doc__)
    parser.add_argument("step", choices=STEPS)
    parser.add_argument("path", nargs="?", help="evidence.json for check-evidence")
    parser.add_argument("--root", default=".", help="repository root (default: .)")
    parser.add_argument(
        "--baseline",
        metavar="NAME",
        help="drive, evidence: the registered baseline to run (the one the pre-registration"
        " names); may be left out when one is registered",
    )
    parser.add_argument(
        "--skip-data-hash",
        action="store_true",
        help="check-evidence: don't re-hash the data (for CI without the dataset)",
    )
    args = parser.parse_args(argv)
    _exit_on_termination()
    # Windows pipes default to a legacy code page without ✓ and ✗; never crash on output.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="replace")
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
            print(f"✓ runs recorded in {drive(root, args.baseline).relative_to(root)}")
        elif args.step == "evidence":
            print(f"✓ evidence written to {evidence(root, args.baseline).relative_to(root)}")
        elif args.step == "check-evidence":
            if not args.path:
                parser.error("check-evidence needs the path to an evidence.json")
            data = check_evidence(root, root / args.path, skip_data_hash=args.skip_data_hash)
            print(f"✓ evidence from {data['code_sha'][:12]} is valid at HEAD")
            print(f"verdict: {NOT_ISOLATED}: {NOT_ISOLATED_WHY}")
            if args.skip_data_hash:
                print("! data hash not checked (--skip-data-hash)")
        elif args.step == "cleanup":
            print(f"✓ removed {cleanup(root) or 'nothing'}")
    except VerifyError as err:
        print(f"✗ {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
