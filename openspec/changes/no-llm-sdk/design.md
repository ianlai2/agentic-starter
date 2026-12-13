## Decisions

1. **Every tracked Python file, `graph/` included.** The template's own packages (`experiment_graph/`, `kits/`, `scripts/`, `examples/`, `tests/`) and the vendored `graph/`, which says the same of itself: a re-vendor that brings an SDK in is then seen before it lands. Read from `git ls-files`, so an untracked scratch file doesn't count.
2. **Read as Python, never as text.** An AST walk: `Import`, `ImportFrom` (absolute), and calls to `importlib.import_module` or `__import__` whose first argument is a string literal. A test's string that mentions a vendor's name is no import.
3. **One list, by top-level module and by distribution name.** `LLM_SDKS` maps each module (`anthropic`, `openai`, `google.genai`, `google.generativeai`, `mistralai`, `cohere`, `ollama`, `langchain`, `langchain_*`, `litellm`, `groq`, `claude_agent_sdk`, `vertexai`) and the dependency check reads each tracked `pyproject.toml`'s `dependencies` and `optional-dependencies` by distribution name.
4. **A floor.** The rule fails if it reads fewer than 150 Python files (184 are tracked today).
