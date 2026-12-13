## Why

The template turns a correction seen twice into a check, and AGENTS.md's table says what enforces each rule. Two things are missing. Nobody's job is to look for drift between passes (a rule whose test went soft, a doc that names a command that changed, a pattern banned in one place and written in another), and there is no list of the code patterns the template bans, each with what bans it, that an agent can read before writing code. The experiment graph has one for runs (`experiments/banned.toml`, checked by governance); the template's own code has none. The one test defined for one system only is excused in code (`governance.ONE_SYSTEM`) but its reason is stated nowhere a reader of the notes would look.

## What Changes

- **A gardener section in AGENTS.md**: what a gardening pass reads and checks, when it runs, and that it only proposes (an OpenSpec change or a draft PR), never merges, deletes or changes a check's meaning on its own.
- **A first banned-pattern log for the template**, `banned-patterns.toml` at the root: one `[[banned]]` entry per code pattern the template bans (id, one-line pattern, the test that enforces it, where it was first seen, its correction classes). Governance checks it, when present, with the rules it applies to `experiments/banned.toml` (an adopted project has none), and a template test fails when the template has no log.
- **The one test defined for one system** (`tests/kit/test_verify.py::test_sigterm_kills_the_running_command`, POSIX only) named in `notes.md` with its reason.
- **Tests, red first**, and a mutant.

## Out of scope

- Running gardening passes on a schedule: no scheduler is set up here.
- Making the SIGTERM test run on Windows: it needs a different product mechanism there (no catchable SIGTERM).

## Impact

- `AGENTS.md`, `banned-patterns.toml` (new), `scripts/governance.py`, `tests/test_governance.py`, `tests/mutants.toml`, the agent-governance spec (one requirement).
