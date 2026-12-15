---
name: prove
description: Use when making or relying on a correctness claim about code (an algorithm, a statistic, a decision rule, a protocol, a state machine, agent communication) or before calling such work done, verified or correct. States the claim as a theorem or invariant in Lean 4, Dafny or TLA+, proves it with the checker, ties the code to the model with a test, and asks the human to review the statement.
---

# Prove

A claim is done when a checker says so, not when an agent does. This skill turns a
correctness claim into a machine-checked property, following the layout and pass rule of
agentic-starter's `docs/proof-verification-spec.md`.

## 1. Pick the tool by what the claim is about

| Claim | Tool | Where | Checker |
|---|---|---|---|
| Math, statistics (a mean, a test's level, a bound) | Lean 4 + Mathlib | `proofs/lean` (a lake project) | `lake build` |
| Core logic that ships (a decision function, a parser, a merge rule) | Dafny | `proofs/dafny/*.dfy` | `dafny verify` |
| Protocols, state machines, agent communication | TLA+ | `proofs/tla/<Spec>.tla` + `<Spec>.cfg` | TLC |

## 2. Write the statement first, and show it to the human

- Give the property an id, `P-<area>-<n>`, and add a row to `proofs/PROPERTIES.md`:
  the id, a one-line English reading, the file, the tool, the code it covers and the test
  that checks the code follows the model. Below the table, state its assumptions (reals or
  floats, which code path, what the model leaves out).
- Write the formal statement (the Lean `theorem` up to `:=`, the Dafny signature with its
  `requires`/`ensures`, the TLA+ invariant and its `.cfg` entry) and mark the id in a comment
  beside it (`-- P-exp-1`, `// P-tpl-1`, `\* P-net-1`).
- Ask the human to read the English and the formal statement side by side and accept them.
  Their accept goes under `## Spec review` in the PR, bound to the statement's fingerprint
  (`check_proofs` prints it). Never write that line yourself.

## 3. Prove it

- Lean: model the code's computation as definitions, prove the theorem about them. Search
  Mathlib before proving a lemma yourself.
- Dafny: write the decision as a function, the property as a lemma with a body; methods
  with `ensures`.
- TLA+: write the invariant, put it under `INVARIANT` in the `.cfg`, keep the model finite
  so TLC finishes. For each invariant add at least one seeded bug,
  `proofs/tla/bugs/<Spec>_<Invariant>_<k>.tla` starting with `\* bug for: <Spec>.<Invariant>`,
  that TLC must reject.

Never use an escape hatch: no `sorry`, `admit`, `native_decide` or `axiom` (unless the
human put it in `proofs/axioms-allowlist.txt`); no Dafny `assume`, `{:axiom}`,
`{:verify false}`, `{:extern}` or a lemma without a body; no TLA+ property missing from its
`.cfg`. If the proof won't go through, the statement may be false: say so, find the
counterexample, and fix the code or ask the human. Never weaken the statement, a
`requires`, an invariant or a definition it uses to make a proof pass.

## 4. Tie the code to the model

A proof is about the model. Add a test that runs the real code against the model on many
inputs (or regenerates a table from the Dafny function and compares it with what the code
does), name it in the property's row, and state what it can't see.

## 5. Run the checker and report its verdict as printed

```bash
python scripts/check_proofs.py                 # rules 1-4: checkers, escape hatches, the map
python scripts/check_proofs.py --base <base> --pr-body body.md   # and rule 5, the review
```

In a repository without `scripts/check_proofs.py`, the copy the global install put in
`~/.claude/proof-gate/check_proofs.py` does the same, and with `--any-layout` checks proofs
kept elsewhere than `proofs/`. The verdict is **proved**, **failed** or **unreviewed**;
only proved counts as done. A missing checker is a failure: report which one, don't install
tools on someone's machine without asking. TLC stopping at a state or time limit is a
failure. Quote the checker's own lines when you report.
