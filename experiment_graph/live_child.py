"""The graph process the live-run driver starts (``experiment_graph.live_run``).

It builds the experiment graph on the driver's clone with live CLI runners and starts
one run, then serves it until the driver ends this process tree. It never answers the
human gate: the driver enters the reply it is handed. No test starts it (it builds live
runners); the driver's tests use a stand-in child.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from agentgraph.core import Limits, Orchestrator
from agentgraph.runners.specs import make_runner

from .graph import build
from .registry import Registry

ROLES = ("coordinator", "proposer", "implementer", "verifier", "finisher")


def specs(agents: str) -> dict[str, str]:
    """``claude`` for every role, or ``role=spec,...`` naming each one."""
    if "=" not in agents:
        return dict.fromkeys(ROLES, agents)
    named = dict(item.split("=", 1) for item in agents.split(","))
    if missing := sorted(set(ROLES) - set(named)):
        raise SystemExit(f"--agents names no CLI for {', '.join(missing)}")
    return named


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m experiment_graph.live_child")
    for name in ("--repo", "--state", "--goal", "--agents"):
        ap.add_argument(name, required=True)
    ap.add_argument("--calls", type=int, required=True)
    ap.add_argument("--seconds", type=float, required=True)
    ap.add_argument("--allow-same-vendor", action="store_true")
    args = ap.parse_args(argv)
    spec, state = specs(args.agents), Path(args.state)
    registry = Registry(state / "runs.db")
    nodes = build(
        lambda agent, permission: make_runner(agent, spec[agent], permission, timeout=args.seconds),
        repo=args.repo,
        change="live-run",
        registry=registry,
        python=sys.executable,
        live_agents=True,
    )
    # allow_full, and only here: the job node runs the implementer's commit (verify), which
    # agentgraph counts as full permission. The live run itself happens only on a human's yes.
    limits = Limits(
        max_calls=args.calls,
        lease_seconds=300,
        allow_same_vendor=args.allow_same_vendor,
        allow_full=True,
    )
    orc = Orchestrator(nodes, str(state / "mailbox.db"), limits, runs_db=str(state / "runs.db"))

    async def serve() -> None:
        orc.start()  # type: ignore[no-untyped-call]
        orc.start_run(args.goal, "coordinator")
        await asyncio.Event().wait()  # until the driver ends this process tree

    asyncio.run(serve())
    return 0


if __name__ == "__main__":
    sys.exit(main())
