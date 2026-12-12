## 1. No LLM SDK in the template

- [ ] 1.1 Test first (red in `notes.md`): the rule finds each spelling in a planted file and a planted dependency; an `import anthropic` planted in `experiment_graph/` fails the repository's test. A mutant that drops a spelling.
- [ ] 1.2 `llm_sdk_imports` and `llm_sdk_dependencies` in `tests/test_tooling.py`, over the tracked files, with a floor.

## 2. Records

- [ ] 2.1 The agent-governance spec, an AGENTS row, `notes.md`; the run before a push; one report with head and run.
