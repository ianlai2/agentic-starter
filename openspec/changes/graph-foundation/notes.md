# Notes: graph-foundation

## Approvals

- 2026-12-09: the user typed "go" in this session (agentic-starter cloud session) and attached `ianlai2/agentgraph` read-only.
- 2026-12-09: steering review APPROVED at `38a35b6`, with 3 required changes and 6 suggestions (comment on PR #1). Steering says the user made it project manager while they're away (about 8 hours). **The user's own approval of PR #1 is still outstanding; the user decides the merge.**

## Corrections

<!-- One line per correction: - [class] what happened → what fixed it. Classes: scripts/correction-classes.txt -->
- [platform] Template shipped `.claude/skills/*` as symlinks; on the user's Windows/Git Bash checkout they arrive as small text files and skills don't load (steering review) → adopt.sh copies when symlinks are unsupported; adopt tests run on windows-latest (D9, task 1.5)
- [spec-contradiction] Spec required evidence at `HEAD`, but committing evidence moves `HEAD` (steering review) → evidence records `code_sha`; valid while the diff since then touches only `experiments/runs/` (D3)
- [unstated-mechanism] Preprocessing-leakage check had no stated detection mechanism (steering review) → fit guard recording row ids passed to `.fit`, limits documented (D8)
- [masked-failure] Committed 5037474 with mypy failing: `mypy | tail -1` in a `&&` chain hid the exit code (own mistake) → added `tests` to `mypy_path`; run checks without pipes

## Proofs that checks fail

- **1.3 plain-adopt guarantee:** a copy of the template had `copy_if_absent tools/leak.py` planted in `adopt.sh`, and the test failed with `AssertionError: A plain adopt.sh must stay language-agnostic, but it added Python files: [PosixPath('tools/leak.py')]. Move them behind --with-graph.` (2026-12-09)

- **1.5 copy fallback:** with `AGENTIC_STARTER_NO_SYMLINKS=1` and the old `adopt.sh`, `test_copies_when_symlinks_unsupported` failed with `symlinks were left in place without symlink support: ['openspec', 'openspec-apply-change', ...]`. Passes after the fix.

## Decisions made while user away

- ML rules: `ml-experiment` schema with a required pre-registration artifact, installed only by `--with-graph` (D1); the template's own config stays language-agnostic. Steering confirmed.
- `adopt.sh --with-graph` without `graph/`: notice on stderr, install the kit, exit 0. No `--require-graph` for now. Steering confirmed.
- Took all 6 steering suggestions: optional `baseline` command, `schema_version`, determinism tolerance, `launch_timeout`, fixed correction-class list, lazy imports.
- shellcheck and actionlint come from the pinned `shellcheck-py` and `actionlint-py` wheels, so CI and local runs use the same versions without system packages.
- Task 7.3: only `claude` is available; the review will be recorded as "same vendor (override), cross-vendor review pending".

## Handoffs

## 2026-12-09 — Claude Code (agentic-starter cloud session)
- Done: proposal, design (D1–D10), five spec deltas updated for the steering review, tasks rewritten; `openspec validate graph-foundation` passes.
- Next: task 1.1.
- Watch out: Phase 1 (`ianlai2/agentgraph` branch `terminal-runners`) isn't pushed; `experiment-graph` waits for steering's "go" with the SHA. If agentgraph isn't readable then, steering pushes `vendor-graph` to this repo to merge in.
