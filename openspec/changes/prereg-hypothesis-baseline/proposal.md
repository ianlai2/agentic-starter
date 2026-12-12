## Why

A pre-registration fixes the metric, the bar, the direction, the seeds and the budget, but not what the change is meant to show or what it is compared against. The baseline is implicit (the base's one `baseline` command), and nothing states the hypothesis, so neither the human who approves nor the verifier who judges sees it. Steering's item 5d, approved as proposed, with three conditions: the joined refusal keeps its fixes first; the question shows the baseline's command as registered at the base; and the limit (only the verifier agent judges whether the change tests the hypothesis) is in the spec and in the question's words.

## What Changes

- **Two required fields** in the pre-registration block: `hypothesis = "<one line>"` (what the change is and what it should do to the metric; non-empty, one line, at most 300 characters) and `baseline = "<name>"` (a baseline the project registers at the base). A block without either is refused at once: no grace period, every caller (the toy's files, the rehearsal's stand-in proposer, the tests) updated in the same change.
- **Named baselines** in `experiments/verify.toml`: `[baselines.<name>] command = "..."`. The old `baseline = "<command>"` reads as one baseline named `default`, so no project breaks; both forms at once are refused.
- **Gates**:
  - the proposer gate refuses a missing, empty, multi-line or over-long hypothesis, and a baseline name the base doesn't register (listing the registered names), in the same one refusal, fixes first;
  - the job runs the approved baseline (`verify evidence --baseline <name>`), and the evidence records its name;
  - `bind` re-runs that baseline's command as registered at the base and refuses evidence that names another baseline, or whose per-seed baseline differs;
  - the verifier is handed the approved hypothesis by code, whole, and asked to check that the diff tests it.
- **The human's question** shows the hypothesis first, then the baseline's name, its command as registered at the base, and the base commit, then the existing side-by-side terms; it says the verifier is asked to check that the change tests the hypothesis, and that no code checks it.
- **The proposer's brief** lists the registered baselines with their commands; its block carries `baseline`, and the brief tells the proposer to add its own `hypothesis` line.

## Out of scope

- Any code check that a diff tests its hypothesis: only the verifier agent judges it (the stated limit).
- Comparing against more than one baseline in one run.
- Any live run; any change to `graph/` or the pin.

## Impact

`experiment_graph/gates.py`, `experiment_graph/bind.py`, `experiment_graph/graph.py`, `kits/ml/ml_checks/verify.py`, `examples/toy-experiment/` (experiment.md block), `tests/graph/fake_claude.py`, the tests that write pre-registrations, `tests/mutants.toml`, AGENTS.md rows, the experiment-graph and experiment-verification specs.
