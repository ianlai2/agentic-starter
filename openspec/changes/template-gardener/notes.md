## Corrections

- [missing-test] An audit of the template (item 6) found no log of the code patterns the template bans and no gardener section: the bans lived only as rows of the AGENTS table and as lint tests, with nothing a reader checks before writing code → `banned-patterns.toml` at the root, read by `governance.check_banned` with the same schema as `experiments/banned.toml`, required by `tests/test_governance.py::test_the_templates_banned_pattern_log_names_only_tests_that_exist`, a mutant for each half (governance skips the file; the check reads `experiments/banned.toml` whatever it is given), the AGENTS row, and the template-only "Gardener" section of AGENTS.md.

## Proofs that checks fail

- The log test, run before the code existed (2026-12-12): `test_the_templates_banned_pattern_log_names_only_tests_that_exist` failed with `AttributeError: module 'governance' has no attribute 'BANNED_PATTERNS'`; with the code and the file, `16 passed` for `-k banned`.
- The two mutants (governance leaves the log unchecked; the check reads `experiments/banned.toml` whatever file it is given), at the WIP commit: `2 passed`, each caught by the log test; `test_governance.py` and `test_adopt.py`: `158 passed` (the adopted AGENTS.md keeps no Gardener section: it is template-only).

## The one test defined for one system

`tests/kit/test_verify.py::test_sigterm_kills_the_running_command` is defined only when `sys.platform != "win32"`, so it runs on Linux (and would on macOS) and never on Windows: Windows has no catchable SIGTERM (a process ended with `TerminateProcess` can't handle it), so there is no Windows behaviour for the test to check. `governance.ONE_SYSTEM` excuses it on `win32` alone, and governance fails on another system that doesn't collect it. Every other `sys.platform` check in `tests/` is a branch inside a test that runs on both systems; the tests that call `pytest.skip` when a symlink can't be made fail CI on any system that skips them (`tests/fail_on_skip.py`), so they must run on both.

## Spec gaps not closed

- The log is checked for shape and for each entry naming a test pytest collects; nothing checks that a correction which became a ban has an entry. A gardening pass reads for that, and it is a reading, not a check.
- "When a change is archived" is guidance for a pass; nothing runs a pass or records the commit the last one read up to beyond its change's notes.

## Decisions made while user away

- The template must have its log; a project adopted from it need not. Governance runs in adopted projects, which have no `banned-patterns.toml`, so it checks the file when present and the template's own test requires it. The more conservative choice keeps adoption unchanged.
- The Gardener section is template-only (between AGENTS.md's template-only markers), since it names `scripts/governance.py`, which a plain adoption doesn't install.
- Each entry's `first_seen` names the notes file that records the correction, not details copied from memory.
- The ten entries are the patterns the AGENTS table's lint and harness tests already ban; no new ban is added here.
