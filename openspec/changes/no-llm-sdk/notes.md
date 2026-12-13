## Corrections

- [missing-test] Steering's audit, item 3: the template says it makes no LLM API call itself, and nothing checked it → a lint test over every tracked Python file and `pyproject.toml` (`test_the_template_imports_no_llm_sdk`), proven on a planted file (`test_the_llm_sdk_rule_catches_a_planted_import`), a floor of 150 files, a mutant.
- [masked-failure] 1.1 and 1.2 were committed without mypy, which then failed: `tests/test_tooling.py:1637: error: "AST" has no attribute "lineno"` → the line is read with `getattr`; mypy is one of the checks before every push, and it ran before this one.

## Proofs that checks fail

- Before the rule (2026-12-12): both tests failed, `NameError: name 'llm_sdk_imports' is not defined` and `NameError: name '_tracked' is not defined`; `2 failed`.
- A planted import: with `experiment_graph/planted_sdk.py` holding `import anthropic` (added with `git add -N`, then removed), `test_the_template_imports_no_llm_sdk` failed with `AssertionError: the template imports an LLM SDK: ['experiment_graph/planted_sdk.py:1: anthropic']; ...`; `1 failed`.
- At the WIP commit, `still_matches` and the mutant that drops the `importlib`/`__import__` spelling, with the vacuity rule's tests: `6 passed`; `tests/test_tooling.py`: `67 passed`.

## Spec gaps not closed

- An API called over HTTP without an SDK (`urllib` to an API host), and a module named only at run time (`import_module(name)` with a computed name), are not seen. The agents the graph drives are separate programs and outside the rule.

## Decisions made while user away

- The rule reads every tracked Python file, the vendored `graph/` included: agentgraph says it makes no API call either, and a re-vendor that brings one in is then seen before it lands. It reads no file git doesn't track.
