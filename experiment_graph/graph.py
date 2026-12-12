"""The experiment lifecycle graph: a strict pipeline (design G3).

    from experiment_graph.graph import build
    registry = Registry(state / "runs.db", key_file=state / "ledger.key")
    nodes = build(make, repo=".", change="my-change", registry=registry)

``state`` is a directory outside any git work tree (routing refuses a registry inside one,
and the registry refuses a key inside one). Every gate signs its stage outcome to the
registry's ledger; routing and ablation read only those rows. ``arm`` names an ablation
arm: the proposer gate signs it at approval, but no component is switched off by it yet.

``make(agent, permission) -> runner`` builds each agent's runner (for real CLIs, use
``agentgraph.runners.specs.make_runner``). The job node is code, not an agent.

Live agents aren't cleared yet (upstream's ``runner-containment`` review cleared only
``claude`` on Linux), so ``build`` allows only offline runners unless ``live_agents=True``
is passed: upstream's ``ScriptedRunner``, or a runner whose class says
``offline = "scripted"`` or ``offline = "replay"``. Anything else is refused, and so is a
runner marked offline that still starts a CLI (a ``command`` method, as
``HeadlessRunner`` has).
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agentgraph.core import HUMAN, Node
from agentgraph.runners.handoff import ImplementerHandoff
from agentgraph.runners.headless import HeadlessRunner
from agentgraph.runners.scripted import ScriptedRunner

from .gates import (
    PROTECTED,
    ExperimentJob,
    FinisherGate,
    Gate,
    ImplementerGate,
    JobGate,
    ProposerGate,
    VerifierGate,
)
from .registry import Registry


class LiveAgentsRefused(RuntimeError):
    """A runner not known to be offline, without the explicit opt-in."""


def offline(runner: Any, allowed: tuple[type, ...] = ()) -> bool:
    """An allow-list decided by the caller, never by the runner: upstream's
    ScriptedRunner, or an instance of a class the caller names in `allowed`
    (`build(offline_runners=...)`). A runner that starts a CLI (a HeadlessRunner, or
    anything with a `command`) is never offline, and a runner's own claim (an
    `offline` attribute) counts for nothing."""
    if isinstance(runner, HeadlessRunner) or hasattr(runner, "command"):
        return False
    return isinstance(runner, (ScriptedRunner, *allowed))


EDGES: dict[str, list[str]] = {
    "coordinator": ["proposer"],
    "proposer": [HUMAN, "implementer", "finisher"],
    "implementer": ["job"],
    "job": ["verifier", "finisher"],
    "verifier": ["finisher", "implementer"],
    "finisher": [],
}

COORDINATOR = """You coordinate one ML experiment. Send the proposer the goal and any constraints.
You can only message the proposer; everything after that is a fixed pipeline."""

PROPOSER = """You pre-register the experiment before any code is written. Publish an artifact
`preregistration` in TOML with: hypothesis = "<one line, at most 300 characters, in your own
words: what the change should show>", baseline = "<the registered baseline it is compared
with>", metric = "<name>", min_improvement = <number> (the mean paired
improvement over the baseline that counts as success), higher_is_better = true or false (false
for a loss or an error rate), seeds = [at least 5 distinct integers, none repeated, and at
least n with 2**-n <= alpha (7 for alpha 0.01); seeds whose differences are zero don't count, and
too few non-zero ones make the gate inconclusive], optionally alpha = <number in (0, 1)>
(default 0.05), and a [budget] table with max_calls = <integer, agent calls after approval>
and/or gpu_hours = <number, wall-clock hours the job may run>; code enforces both and refuses
any other key. Code asks the human to approve it and starts the implementer only after the human
approves that exact text. If the human declines, tell the finisher why."""

IMPLEMENTER = """You implement the approved pre-registration in your working directory, a git
worktree. Change only what the experiment tunes: judge.py, threshold.toml, experiment.md,
experiments/verify.toml, ml_checks/, experiment_graph/, graph/ and every path listed under
`protected` in experiments/verify.toml are protected, and a change to any of them, or a new
module next to a protected script, is refused. Don't commit; code commits your changes and runs
the experiment."""

VERIFIER = """You review one committed experiment, checked out read-only in your working
directory. The `gate` artifact holds code's result: check-evidence and the paired improvement
against the approved threshold. Code adds below the approved hypothesis and the diff: every
change of the handoff against the approved base, read from the trusted repository. Read the
diff and the gate. Judge the change only: whether the diff tests the approved hypothesis and
does what the approved pre-registration says, and check that
nothing else changed (no file, setting, data or scoring the pre-registration doesn't ask
for: an unasked change is a fail), and whether the gate's checks support it. Whether the
gate is isolated is a fact the gate reports, never a
reason to fail the change: a run whose every check passes on a gate not isolated ends
"inconclusive (gate not isolated)" and goes to the human gate, whatever you say. Publish
`verdict` starting with "pass:" or "fail:" and one sentence of reasons about the change. A
failing gate is a failure whatever you say, and a fail from you stands: code only lets you
make a result stricter. On a fail you may send the implementer findings once; otherwise tell
the finisher."""

FINISHER = """You write the run's final summary: what was tried, the gate result, the evidence
path and the code SHA. Code adds below what the gates recorded (the gate, the verifier's
verdict and the approval), each whole or as code's digest of it: take the figures from there.
Never merge, deploy or push; a human does that."""


def bound(max_calls: int) -> str:
    return (
        f"\n\nThis run is bound to at most {max_calls} agent calls: set [budget] max_calls to"
        f" at most {max_calls}; the gate refuses a larger budget."
    )


def build(
    make: Callable[[str, str], Any],
    *,
    repo: str | Path,
    change: str,
    registry: Registry,
    python: str = sys.executable,
    protected: tuple[str, ...] = PROTECTED,
    live_agents: bool = False,
    offline_runners: tuple[type, ...] = (),
    arm: str = "",
    max_calls: int | None = None,
) -> list[Node]:
    """The experiment graph's nodes. ``max_calls`` is the run's own call bound (the live
    run's driver passes its limit): the proposer is told it, and its gate refuses a
    pre-registered budget above it."""
    root = Path(repo).resolve()

    def checked(agent: str, permission: str) -> Any:
        runner = make(agent, permission)
        if not live_agents and not offline(runner, offline_runners):
            raise LiveAgentsRefused(
                f"{agent}: {type(runner).__name__} isn't an offline runner, and live agents"
                " aren't cleared yet (runner-containment's review cleared only claude on"
                " Linux); use ScriptedRunner, name your own scripted or replay runner class"
                " in offline_runners=(...), or pass live_agents=True to accept that risk"
            )
        return runner

    work = str(root)
    e = EDGES
    implementer = ImplementerHandoff(checked("implementer", "edit"), change)
    nodes = [
        Node(
            "coordinator",
            Gate(checked("coordinator", "read-only"), e["coordinator"]),
            COORDINATOR,
            e["coordinator"],
            workdir=work,
        ),
        Node(
            "proposer",
            ProposerGate(
                checked("proposer", "read-only"), e["proposer"], root, arm, max_calls, registry
            ),
            PROPOSER if max_calls is None else PROPOSER + bound(max_calls),
            e["proposer"],
            workdir=work,
        ),
        Node(
            "implementer",
            ImplementerGate(implementer, e["implementer"], root, protected, registry=registry),
            IMPLEMENTER,
            e["implementer"],
            role="implementer",
            permission="edit",
            workdir=work,
        ),
        Node(
            "job",
            JobGate(ExperimentJob(root, change, python, registry), e["job"]),
            "",
            e["job"],
            permission="edit",
            workdir=work,
        ),
        Node(
            "verifier",
            VerifierGate(
                checked("verifier", "read-only"), e["verifier"], root, python, registry=registry
            ),
            VERIFIER,
            e["verifier"],
            role="verifier",
            workdir=work,
        ),
        Node(
            "finisher",
            FinisherGate(checked("finisher", "read-only"), registry, change),
            FINISHER,
            e["finisher"],
            can_finish=True,
            workdir=work,
        ),
    ]
    for node in nodes:  # every gate signs its stage outcome to the registry's ledger
        node.runner.ledger = registry  # type: ignore[attr-defined]
    return nodes
