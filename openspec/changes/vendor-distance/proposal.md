## Why

`scripts/vendor_graph.py check` says how far behind upstream the vendored `graph/` is, but without `--ref` it compares the pin with the upstream checkout's default branch (`origin/HEAD`, then `origin/main`, then `main`), not with the branch `vendor/graph.json` names. The pin is on `runner-hardening`; upstream's default branch is `main`. CI's check printed "the pin 56005bb89b03 is not on origin/HEAD; origin/HEAD has 0 commits the pin lacks" while `origin/runner-hardening` held 52 commits after the pin, so the distance it reported was never the one that matters.

## What Changes

- **The check compares the pin with the branch the record names**: `origin/<branch>`, else `<branch>`, in the upstream checkout. `--ref` still names another. A record with no branch, or a branch the checkout lacks, is a problem ("can't tell how far behind"), never a fallback to the default branch.
- **It prints the real distance** against that branch.
- **A test, red first**: an upstream clone whose default branch is `main`, a record pinned on another branch that has moved on 50 commits; the check reports 50 behind that branch. A mutant that puts the default branch back.

## Out of scope

- Failing on distance: the check still only reports it (a decision recorded in `notes.md`).
- Any change to `graph/`, `vendor/graph.json`, the pin, or a re-vendor.

## Impact

- `scripts/vendor_graph.py`, `tests/test_vendor_graph.py`, `tests/mutants.toml`, the experiment-graph spec (one requirement), AGENTS.md (the vendoring row).
