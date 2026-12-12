## Why

The bounded live run's evidence names the template commits it ran from (`template_sha` in each `report.json`, and the evidence index's prose), and those commits are on no branch: each was the top of the stack when the run started, and every restack since gave its changes new ids. A reader of the evidence, or of a PR body that cites it, can't check out what ran; a checkout of the repository doesn't even hold those commits.

## What Changes

- **The evidence index says which commits those were**: a table in `live-run/README.md` of every commit the live-run evidence names, with its tree and `graph/` tree, its subject, that it is on no branch, and the commit with the same subject on `stats-verdict` today (whose tree differs); and the driver's clone commits (`clone_sha`), which were only ever in the run's temporary clone. A test reads every `report.json` under `live-run/` and fails when a commit it names is not in that table.
- **The PR body check** (`governance.py --pr-body`, which runs with the PR's whole history and its head): every full commit id the body names, and every short one in backticks, is a commit reachable from the head or another object of this repository, or the line that names it says, in those words, that it is "not reachable from the head" or "not a commit of this repository"; otherwise the check fails, naming the id. An id the checkout doesn't hold (a commit on no branch is never fetched) is judged as not reachable.
- **Tests, red first**, and a mutant each.

## Out of scope

- Moving or recreating those commits on any branch or ref: that publishes new refs and is left to the owner.
- A short id outside backticks: not read (it can't be told from a word).

## Impact

- `scripts/governance.py`, `tests/test_governance.py`, `tests/mutants.toml`, the archived experiment-graph `live-run/README.md`, PR 5's body, the agent-governance spec (one requirement), AGENTS.md (the PR body row).
