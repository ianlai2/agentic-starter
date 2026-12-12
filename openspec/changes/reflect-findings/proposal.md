## Why

`python -m experiment_graph.reflect` is run by hand after runs and writes a proposed OpenSpec change. Nothing it finds reaches the next run: a proposer refused for a missing hypothesis in one run can be refused for the same reason in the next. Steering's item 4, approved as proposed (reflect stays code, not an agent; findings are signed rows; the brief quotes them whole; findings stay per registry; N = 10), with four conditions: (a) it runs at the end of every run of the graph, also one the driver didn't start, and the design says how and lists any end it can't see; (b) a finding whose class has been seen twice is marked so in the brief and in reflect's proposal, with the proposed fix ordered architecture, types, lint or CI, tests, docs last; (c) an entry of `experiments/banned.toml` needs an enforcing gate or test, or the lint fails; (d) the plan's weekly run of reflect is recorded as not built.

## What Changes

- **Findings, recorded by code at the end of runs.** `reflect.record` turns each run record that wasn't a clean success (a refusal, an error, a failing gate or verdict), and each end the driver saw that left no record (dead, killed, stalled), into a finding: run id, agent, the class code gives it, the line whole. It writes them to a `findings` table in the registry (beside `seeds`, outside any work tree), keyed on their source so a second pass adds nothing; with a ledger key each is also a signed row, under an id no run has, so it moves no run's credit. It is called by the finisher's gate on every end path, by the driver's end, and before each proposer call for any record not yet recorded. It never raises into a run: a finding it can't record is a problem the brief names.
- **The proposer's brief** gains "What went wrong in earlier runs in this registry": the 10 most recent findings of other runs, each with its run, agent, class and line quoted whole (a line too long or of several lines is named as not shown, never cut), how many more there are, and, for a class seen in two runs or more, that it repeats and the banned entry that names it. Information only: no gate reads it.
- **The banned-pattern log, `experiments/banned.toml`**, committed by a human: each entry has an id, the pattern in one line, the gate or test that enforces it, and the run where it was first seen. The brief lists the entries read at the base; a finding whose class an entry names is tagged with its id. A lint fails an entry whose enforcing test or gate doesn't exist.
- **reflect's proposal** marks each class seen in two runs or more, with the fix to look for in the order architecture, types, lint or CI, tests, docs, and proposes banned entries for them as text. It still writes no file in the repository but its proposal folder.
- **Recorded as not built:** the plan's weekly run of reflect.

## Out of scope

- Findings across registries: the bounded live run gives each case a fresh state folder, so a live run never sees an earlier one's findings (stated in the spec).
- An agent that reads or summarises findings; a finding that changes a rule or a gate.
- Any live run; any change to `graph/` or the pin.

## Impact

`experiment_graph/reflect.py`, `experiment_graph/registry.py` (the `findings` table), `experiment_graph/gates.py` (the finisher's end and the proposer's brief), `experiment_graph/live_run.py` (the driver's end), `scripts/governance.py` (the banned-entry lint), `tests/`, `tests/mutants.toml`, AGENTS.md rows, the experiment-graph spec.
