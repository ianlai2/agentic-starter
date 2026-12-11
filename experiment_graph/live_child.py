"""The graph process the live-run driver starts (``experiment_graph.live_run``).

It builds the experiment graph on the driver's clone with live CLI runners and starts
one run, then serves it until the driver ends this process tree. It never answers the
human gate: the driver enters the reply it is handed.

With ``--doctor`` it starts no run: it builds the same graph in the same environment and
prints, as one JSON line, what the run would meet (the CLI and version each agent gets,
agentgraph's `check_graph`, the environment's variable names, each agent's argv) and
creates and removes the implementer's worktree, the verifier's checkout and the gate's
checkout in the clone. ``problems`` lists why the run could not go; the driver refuses
to start unless it is empty. The rehearsal test runs both with only the model stood in.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agentgraph.core import Limits, Orchestrator
from agentgraph.core.orchestrator import check_graph
from agentgraph.core.types import Node, RunContext
from agentgraph.runners.env import child_env
from agentgraph.runners.headless import HeadlessRunner
from agentgraph.runners.specs import make_runner
from agentgraph.runners.worktree import Worktrees

from .gates import gate_checkout, kit, trusted_python
from .graph import build
from .live_run import CHANGE
from .registry import Registry

ROLES = ("coordinator", "proposer", "implementer", "verifier", "finisher")


def specs(agents: str) -> dict[str, str]:
    """One runner spec (``claude-cli:sonnet``) for every role, or ``role=spec,...`` naming
    each one; a bare ``claude`` is refused by agentgraph's ``parse_spec``."""
    if "=" not in agents:
        return dict.fromkeys(ROLES, agents)
    named = dict(item.split("=", 1) for item in agents.split(","))
    if missing := sorted(set(ROLES) - set(named)):
        raise SystemExit(f"--agents names no CLI for {', '.join(missing)}")
    return named


def graph(
    args: argparse.Namespace, registry: Registry
) -> tuple[list[Node], Limits, dict[str, HeadlessRunner]]:
    """The run's nodes and limits, and the CLI runner each agent got."""
    spec, made = specs(args.agents), {}

    def runner(agent: str, permission: str) -> HeadlessRunner:
        made[agent] = make_runner(agent, spec[agent], permission, timeout=args.seconds)
        return made[agent]

    nodes = build(
        runner,
        repo=args.repo,
        change=CHANGE,
        registry=registry,
        python=sys.executable,
        live_agents=True,
        max_calls=args.calls,  # the run's bound, which the proposer is told and its gate applies
    )
    # allow_full, and only here: the job node runs the implementer's commit (verify), which
    # agentgraph counts as full permission. The live run itself happens only on a human's yes.
    limits = Limits(
        max_calls=args.calls,
        lease_seconds=300,
        allow_same_vendor=args.allow_same_vendor,
        allow_full=True,
    )
    return nodes, limits, made


def _git(repo: Path, *args: str) -> str:
    r = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8"
    )
    return r.stdout.strip()


def dry_worktrees(repo: Path, scratch: Path) -> list[str]:
    """Create and remove, in the clone, every checkout the run makes there, as the graph
    makes them; the clone's branches and worktrees must be as they were afterwards."""
    problems, before = [], (_git(repo, "worktree", "list"), _git(repo, "branch", "--list"))
    trees = Worktrees(repo, scratch)
    head = _git(repo, "rev-parse", "HEAD")
    checkouts: tuple[tuple[str, Callable[[], Path]], ...] = (
        ("the implementer's worktree", lambda: trees.implementer(CHANGE)),
        ("the verifier's checkout", lambda: trees.verifier(head)),
        ("the gate's checkout", lambda: gate_checkout(repo, head)),
    )
    for name, make in checkouts:
        try:
            path = make()
        except Exception as exc:
            problems.append(f"{name} could not be made in the clone: {exc}")
            continue
        if name == "the implementer's worktree" and (why := trees.pointer_problem(path)):
            problems.append(f"{name}: {why}")
    trees.cleanup()
    for path in (repo / ".worktrees").glob("gate-*"):
        _git(repo, "worktree", "remove", "--force", str(path))
    if CHANGE not in before[1].split():
        _git(repo, "branch", "-D", CHANGE)
    _git(repo, "worktree", "prune")
    if (_git(repo, "worktree", "list"), _git(repo, "branch", "--list")) != before:
        problems.append("the dry run left worktrees or branches behind in the clone")
    return problems


def _tail(r: subprocess.CompletedProcess[str]) -> str:
    return " ".join((r.stdout + r.stderr).strip().splitlines()[-6:])[-800:]


def dry_job(repo: Path) -> list[str]:
    """The job's first step, as the job runs it, with no agent called: the kit imported
    with the clone as the trusted tree (the job's `gates.kit` takes the kit from the
    project, not from this process), then `verify doctor` on a checkout of the clone's HEAD.
    The second live run's project was not adopted, and its job found no kit only after
    five model calls."""
    run = {"capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace"}
    argv, env = trusted_python(sys.executable, repo, "ml_checks.verify", "--help")
    r = subprocess.run(argv, cwd=repo, env=env, **run)  # type: ignore[call-overload]
    if r.returncode != 0:
        return [f"the job can't import the kit with the clone as the trusted tree: {_tail(r)}"]
    path = repo / ".worktrees" / "preflight-doctor"
    _git(repo, "worktree", "add", "--detach", str(path), _git(repo, "rev-parse", "HEAD"))
    try:
        argv, env = kit(sys.executable, repo, "doctor", path)
        r = subprocess.run(argv, cwd=repo, env=env, **run)  # type: ignore[call-overload]
    finally:
        _git(repo, "worktree", "remove", "--force", str(path))
        _git(repo, "worktree", "prune")
    if r.returncode != 0:
        return [f"the job's verify doctor fails in the clone: {_tail(r)}"]
    return []


# The kit's modules the gates import in the graph's own process.
KIT = ("ml_checks",)


def doctor(args: argparse.Namespace) -> dict[str, Any]:
    """What the run would meet, and every reason it could not go (see the module doc)."""
    scratch = Path(args.state) / "preflight"
    out: dict[str, Any] = {"problems": [], "python": sys.executable}
    problems: list[str] = out["problems"]
    for name in ("ANTHROPIC_API_KEY",):
        if name in os.environ:
            problems.append(f"{name} is in the child's environment")
        if name in child_env():
            problems.append(f"{name} is in the environment agents get")
    out["child_env"], out["agent_env"] = sorted(os.environ), sorted(child_env())
    for module in KIT:
        try:
            importlib.import_module(module)
        except Exception as exc:
            problems.append(f"the child can't import {module}, which the gates import: {exc}")
    try:
        nodes, limits, made = graph(args, Registry(scratch / "runs.db"))
    except Exception as exc:
        problems.append(f"the graph could not be built: {exc}")
        nodes, limits, made = [], None, {}
    out["cli"] = {a: {"exe": r.exe[0], "version": r.cli_version} for a, r in made.items()}
    proposer = next((n.runner for n in nodes if n.name == "proposer"), None)
    out["proposer_bound"] = getattr(proposer, "max_calls", None)
    if out["proposer_bound"] != args.calls:
        problems.append(
            f"the proposer's gate is bound to {out['proposer_bound']}, not {args.calls}"
        )
    if limits is not None:
        try:
            check_graph(nodes, limits)
            out["check_graph"] = "passes"
        except ValueError as exc:
            out["check_graph"] = str(exc)
            problems.append(f"check_graph refuses: {exc}")
    out["argv"] = {}
    for agent, r in made.items():
        argv = r.command(RunContext(run_id="preflight", agent=agent, workdir="<work>")).argv
        out["argv"][agent] = " ".join(argv)
        if "--bare" in argv:
            problems.append(f"{agent}'s argv has --bare")
    problems += dry_worktrees(Path(args.repo), scratch)
    problems += dry_job(Path(args.repo))
    shutil.rmtree(scratch, ignore_errors=True)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m experiment_graph.live_child")
    for name in ("--repo", "--state", "--goal", "--agents"):
        ap.add_argument(name, required=True)
    ap.add_argument("--calls", type=int, required=True)
    ap.add_argument("--seconds", type=float, required=True)
    ap.add_argument("--allow-same-vendor", action="store_true")
    ap.add_argument(
        "--doctor", action="store_true", help="check, print one JSON line, start nothing"
    )
    args = ap.parse_args(argv)
    if args.doctor:
        out = doctor(args)
        print(json.dumps(out))
        return 1 if out["problems"] else 0
    state = Path(args.state)
    nodes, limits, _ = graph(args, Registry(state / "runs.db"))
    orc = Orchestrator(nodes, str(state / "mailbox.db"), limits, runs_db=str(state / "runs.db"))

    async def serve() -> None:
        orc.start()  # type: ignore[no-untyped-call]
        orc.start_run(args.goal, "coordinator")
        await asyncio.Event().wait()  # until the driver ends this process tree

    asyncio.run(serve())
    return 0


if __name__ == "__main__":
    sys.exit(main())
