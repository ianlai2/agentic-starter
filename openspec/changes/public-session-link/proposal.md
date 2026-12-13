## Why

The repository and its PR bodies are public. A PR body here carried the address of the coding agent's own session page, and nothing caught it: the public-text check looks for home paths, email addresses and whose-machine phrases only. A session page is an account's page, and a line that puts an operating system's version next to the word "machine" says what someone's machine is. Both should be refused by the check that already reads every body and every added line.

## What Changes

- **`scripts/public_text.py`** fails on a coding agent's session-page address (`claude.ai/code/session_...`, or a bare `session_01...` id) and on a line that names an operating system followed by its version number (Linux, Windows, macOS, a kernel and others) beside the word "machine". It reads PR bodies (the PR-body workflow's `--body`) and a PR's added lines (`--diff`), as it does today.
- **Red first**: each rule fails on its own case, and the check run on the body as it was (the session-page line in place) fails, before the rule exists and after; the output in `notes.md`, the session id masked. A mutant of each rule.

## Out of scope

- Commit messages, which the check never reads, and text already pushed: history is not rewritten.
- A machine described in words without a version.

## Impact

- `scripts/public_text.py`, `tests/test_public_text.py`, `tests/mutants.toml`, the agent-governance spec (one scenario), AGENTS.md (the public-text row).
