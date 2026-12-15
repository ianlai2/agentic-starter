# Proof verification for Claude Code, everywhere

This folder makes proof verification (`docs/proof-verification-spec.md`) Claude Code's
behaviour in every repository you work in, not only this one. It installs into your Claude
directory (`~/.claude`, or `CLAUDE_CONFIG_DIR` if you set it):

| What | Installed as | Does |
|---|---|---|
| `CLAUDE.md.section` | the block between `<!-- proof-verification:start -->` and `<!-- proof-verification:end -->` in `~/.claude/CLAUDE.md` | tells Claude to state correctness claims as theorems or invariants, prove them, never weaken a statement to make a proof pass, call nothing done until the checker passes with no escape hatch, and ask you to review each statement |
| `skills/prove/SKILL.md` | `~/.claude/skills/prove/SKILL.md` | the workflow: pick Lean, Dafny or TLA+, write and show the statement, prove it, tie the code to the model, run the checker |
| `hooks/proof-gate.sh` | `~/.claude/hooks/proof-gate.sh`, run as a `Stop` hook from `~/.claude/settings.json` | when a repository has proofs, Claude can't end its turn until they pass |
| `../scripts/check_proofs.py` | `~/.claude/proof-gate/check_proofs.py` | the checker the hook runs (stdlib Python, no packages) |

## Install

From a checkout of this repository, on your own machine:

```bash
bash global/install.sh
```

Then restart Claude Code. You need `bash`, `jq` (to merge the hook into `settings.json`)
and Python 3.10 or later. The checkers themselves (`lake` from elan, `dafny`, and `java` with
`tla2tools.jar` named by `TLA2TOOLS_JAR`) are needed only in repositories that have proofs of
that kind; install the ones you use. See `.github/workflows/ci.yml`'s `proofs` job for the
pinned versions and their sha256 sums.

To see what it would do without writing anything:

```bash
bash global/install.sh --dry-run
```

What the installer promises:

- **It checks first.** Without `jq`, with a `settings.json` that isn't a JSON object (or whose
  `hooks.Stop` isn't a list), or with a `CLAUDE.md` whose markers are broken, it stops and
  changes nothing.
- **It keeps what you have.** Your other hooks, in `Stop` and every other event, and the rest
  of `settings.json` stay as they are: it adds one `Stop` entry. Your `CLAUDE.md` keeps its
  text; the section goes at the end, or replaces the marked block if there is one.
- **It backs up once.** Before it first changes a file that exists, it copies it to
  `<file>.pre-proof-verification`, and never overwrites that copy.
- **It is idempotent.** Run it again and nothing changes; run it after pulling a newer version
  and only what changed is rewritten.

## Uninstall

```bash
bash global/install.sh --uninstall
```

It removes the `Stop` entry and the marked section, and nothing else, from `settings.json`
and `CLAUDE.md`, and removes the hook, the checker and the skill (or puts back the copy it saved
before installing over one of them). A file you changed since the install is left in place
and named. The `.pre-proof-verification` copies of `settings.json` and `CLAUDE.md` stay, for
you to delete.

## What the hook does

At every stop, in the repository Claude is working in (the git top level of the hook's `cwd`):

1. **No proofs, no check.** Without a `proofs/` folder, a `lakefile.lean` or `lakefile.toml`,
   a `*.tla` with a `.cfg` beside it, or a `*.dfy` (outside `.git`, `.lake`, `node_modules`,
   virtual environments and `.worktrees`), it exits 0 at once.
2. **The checker.** With `proofs/PROPERTIES.md`, it runs the full check (rules 1 to 4: every
   checker, the escape-hatch scan, the two-way map). Without it, `--any-layout`: every Lean
   project, Dafny file and TLA+ spec with a `.cfg` it finds is checked and scanned, and the
   result is "checked", never "proved", because no property is mapped. Rule 5, your review of
   changed statements, belongs to the pull request and is not run here.
3. **Failure blocks.** Unless the checker passes, the hook exits 2 and prints the checker's last
   lines (`PROOF_GATE_TAIL`, 25) on stderr; Claude Code hands them to Claude and the turn goes on.
4. **A missing tool is reported, never passed.** The first stop is blocked with the report. When
   Claude stops again straight after (`stop_hook_active`) and a missing tool is the only
   problem, Claude can't fix that, so the hook lets the turn end and shows you a message that
   the proofs were not checked. No Python 3.10+ or a missing checker file is treated the same way.

The hook always runs its own installed copy of the checker, never a `scripts/check_proofs.py`
in the repository, which the agent being checked could edit.

Limits:

- Claude Code ends a turn its stop hooks have continued 8 times in a row
  (`CLAUDE_CODE_STOP_HOOK_BLOCK_CAP`), so a proof Claude can't fix stops the turn unproved; the
  CLAUDE.md section tells it not to call such work done.
- The hook's timeout in `settings.json` is 3600 s; each checker gets `PROOF_GATE_CHECKER_TIMEOUT`
  (900 s) and each TLC run `PROOF_GATE_TLC_TIMEOUT` (600 s). A hook Claude Code cancels at its
  timeout does not block, so keep proofs that fast or raise the timeout.
- It runs the checkers at every stop; an unchanged Lean project rebuilds in seconds, but Dafny
  and TLC run again.
- On a fresh clone of a Lean project that uses Mathlib, `lake build` compiles Mathlib unless
  its cache is there: run `lake exe cache get` in the project first, or the first stop will
  hit the checker's time limit and block.
- Markers in `CLAUDE.md` are matched with or without a trailing CR, so Windows line endings
  work; a line that differs otherwise (spaces around the marker) is not a marker.
- `--any-layout` can't see a TLA+ property its `.cfg` leaves out or an axiom only
  `#print axioms` would show: those need `proofs/PROPERTIES.md`.

Tested by `tests/test_global.py`, against a temporary HOME.
