## ADDED Requirements

### Requirement: The template imports no LLM SDK
No Python file the repository tracks SHALL import an LLM SDK (by `import`, `from ... import`, or `importlib.import_module` or `__import__` with a literal name), and no `pyproject.toml` it tracks SHALL list one as a dependency; CI's test job SHALL fail otherwise, naming the file, line and module, and SHALL fail when the rule reads fewer files than its floor.

#### Scenario: A planted SDK import fails the rule
- **GIVEN** a Python file that imports an LLM SDK in any of the spellings the rule reads, or a `pyproject.toml` that depends on one
- **WHEN** the rule reads it
- **THEN** it names each import with its line, and each dependency
