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


def reply(prompt: str, plan: dict[str, Any]) -> dict[str, Any]:
    agent = re.search(r"You are agent `([^`]+)`", prompt)
    name = agent.group(1) if agent else ""
    if name == "coordinator":
        return act(send=[("proposer", "Plan the experiment in the run goal.")])
    if name == "proposer":
        if "[from human]" in prompt:
            return act()  # the gate forwards the approval; nothing more to say
        return act(artifacts={"preregistration": plan["preregistration"]})
    if name == "implementer":
        path = Path.cwd() / plan["file"]
        text = path.read_text(encoding="utf-8")
        if text.count(plan["old"]) != 1:
            raise SystemExit(f"{plan['file']} has no single `{plan['old']}` in {Path.cwd()}")
        path.write_text(text.replace(plan["old"], plan["new"]), encoding="utf-8")
        return act(send=[("job", "implemented; please run the experiment")])
    if name == "verifier":
        said = str(plan.get("verdict", "pass: scripted"))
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
