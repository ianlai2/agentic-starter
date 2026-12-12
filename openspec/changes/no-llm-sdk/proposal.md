## Why

The template says it makes no LLM API calls itself: the orchestrator drives terminal coding agents (`claude -p`, `codex exec`, ...), and the gates are code. Nothing checks it. One `import anthropic` or `openai` in a gate, a check or a script would put an API key and a paid call path into the template, and no test would see it.

## What Changes

- **A CI rule** (a lint test in `tests/test_tooling.py`, run by CI's test job on both systems): no Python file the repository tracks imports an LLM SDK (`import`, `from ... import`, `importlib.import_module("...")` or `__import__("...")` with a literal name), and no `pyproject.toml` it tracks lists one as a dependency. The list of SDKs is one constant. The lint fails when it reads fewer files than a floor, so it can't pass by reading nothing.
- **Red first, on a planted import**: the rule finds each spelling in a planted file; and an `import anthropic` planted in `experiment_graph/` makes the repository's test fail (the output in `notes.md`). A mutant that drops a spelling.

## Out of scope

- Calls made over HTTP without an SDK (`urllib` to an API host), and a module named only at run time: stated limits.
- What the agents the graph drives do: they are separate programs.

## Impact

- `tests/test_tooling.py`, `tests/mutants.toml`, the agent-governance spec (one requirement), AGENTS.md (one row).
