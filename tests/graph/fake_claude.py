"""A stand-in for the model, and nothing else: it answers as `claude -p --output-format json`.

The rehearsal test (`test_live_run.py`) puts a `claude` launcher for this script first on
PATH, so the driver's real path runs: agentgraph's CLI check and runner, the scrubbed
child environment, real git, `Worktrees`, the job and the gates. Only the reply differs: a
scripted action per agent, read from the prompt the runner sends on stdin. What to
pre-register and which line to change come from `fake_claude.json` beside this script
(the child environment carries no variables a test could use).
"""

from __future__ import annotations

import json
import re
import sys
import uuid
from pathlib import Path
from typing import Any

VERSION = "2.1.340 (Claude Code)"  # a version agentgraph's probe covered; the plan can name another
PLAN = Path(__file__).with_suffix(".json")


def act(
    send: list[tuple[str, str]] | None = None,
    artifacts: dict[str, str] | None = None,
    final: str = "",
) -> dict[str, Any]:
    return {
        "notes": "",
        "send": [{"to": t, "content": c} for t, c in (send or [])],
        "artifacts": [{"key": k, "content": v} for k, v in (artifacts or {}).items()],
        "final": final,
    }


FROM_BRIEF = "FROM_BRIEF"
STAND_IN_HYPOTHESIS = "the candidate's change lifts accuracy over the baseline by the bar"
REWORKED = "- `rework` ("  # the board's index lists the gate's rework marker once it is set


def proposal(prompt: str, planned: str | list[str]) -> str:
    """The pre-registration to write: the plan's first, then its next on each later draft
    (a gate's refusal is retried; agentgraph's retry prompt carries only the latest one, so
    the drafts are counted in a file beside the plan). `FROM_BRIEF` copies the
    pre-registration the gate's brief in the prompt offers and adds its own hypothesis line
    first, as the brief tells a model to (steering's item 5d)."""
    texts = [planned] if isinstance(planned, str) else planned
    drafts = PLAN.with_suffix(".drafts")
    n = int(drafts.read_text(encoding="utf-8")) if drafts.exists() else 0
    drafts.write_text(str(n + 1), encoding="utf-8")
    text = texts[min(n, len(texts) - 1)]
    if text != FROM_BRIEF:
        return text
    block = re.search(r"```toml\n(.*?)```", prompt, re.S)
    if block is None:
        raise SystemExit("the prompt carries no pre-registration from the gate's brief")
    return f'hypothesis = "{STAND_IN_HYPOTHESIS}"\n' + block.group(1)


def reply(prompt: str, plan: dict[str, Any]) -> dict[str, Any]:
    agent = re.search(r"You are agent `([^`]+)`", prompt)
    name = agent.group(1) if agent else ""
    if name == "coordinator":
        return act(send=[("proposer", "Plan the experiment in the run goal.")])
    if name == "proposer":
        if "[from human]" in prompt:
            return act()  # the gate forwards the approval; nothing more to say
        return act(artifacts={"preregistration": proposal(prompt, plan["preregistration"])})
    if name == "implementer":
        path = Path.cwd() / plan["file"]
        text = path.read_text(encoding="utf-8")
        if REWORKED in prompt and plan["new"] in text:  # the verifier's findings: no change
            return act(send=[("job", "rechecked; please run the experiment again")])
        if text.count(plan["old"]) != 1:
            raise SystemExit(f"{plan['file']} has no single `{plan['old']}` in {Path.cwd()}")
        path.write_text(text.replace(plan["old"], plan["new"]), encoding="utf-8")
        return act(send=[("job", "implemented; please run the experiment")])
    if name == "verifier":
        said = str(plan.get("verdict", "pass: scripted"))
        if plan.get("rework") and REWORKED not in prompt:  # once, as the third attempt's did
            return act(
                send=[("implementer", "findings: recheck the change")],
                artifacts={"verdict": "fail: rework asked"},
            )
        return act(send=[("finisher", said.split(":")[0])], artifacts={"verdict": said})
    if name == "finisher":
        return act(final="experiment finished")
    raise SystemExit(f"no scripted reply for agent {name!r}")


def main(argv: list[str]) -> int:
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    if "--version" in argv:
        print(plan.get("version", VERSION))
        return 0
    prompt = sys.stdin.read()
    out = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": json.dumps(reply(prompt, plan)),
        "session_id": str(uuid.uuid4()),
        "usage": {"input_tokens": len(prompt) // 4, "output_tokens": 1},
    }
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
