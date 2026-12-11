# Bounded live run, 2026-12-10: evidence

Steering started the bounded live run on the owner's delegation (the owner decided on
2026-12-10 that steering answers the human gate for this run). Every case ran from the top
of the stack, `stats-verdict` at `62501df46138e109c32ae48b84e16816e02b3d3b`. Each ran in a
Linux container, in a temporary clone, with the committed driver
(`python -m experiment_graph.live_run`). The driver is unchanged and was run with
`--seconds 900 --calls 12 --allow-same-vendor --agents claude-cli:sonnet`. Local paths are
redacted to `<scratch>` and `<repo>`; nothing else in these files was edited.

## Setup

- **CLI.** The container's `claude` is 2.1.341, which is not a probed version, so agentgraph's
  `check_graph` refuses every node before any call. The output is in `preflight/dry-check.md`.
  The run used `@anthropic-ai/claude-code@2.1.340` from npm instead, a probed version, installed
  in a scratch prefix and put first on `PATH` for the driver only.
- **Model.** Pinned to `sonnet`, because the vendor gate reads the vendor from the pinned model.
- **Python.** The driver's child imports `agentgraph`, which the repo's dev venv does not
  install. The run used a scratch venv with the dev requirements plus the vendored `graph/`
  (tree `256e32c27a762114ecfea407596423fb512c8fdb`), installed non-editable:
  - `preflight/pip-freeze.txt` lists the venv;
  - `preflight/agentgraph-identity.txt` shows the installed sources are byte-identical to
    `graph/agentgraph`.
- **Dry check, no calls** (`preflight/dry-check.md`):
  - `live_child` imports under `job_env`;
  - `check_graph` passes with 2.1.340;
  - the variable names of the agents' and the child's environments contain no
    `ANTHROPIC_API_KEY`;
  - no `--bare` in the claude argv.

## Cases

| Case | Attempt | Calls (records) | Model calls | Seconds (driver / records) | Approval | End |
|---|---|---|---|---|---|---|
| control | 1 | 0 | 0 | 1.0 / 0 | none | never started: setup (the driver's child could not import agentgraph under the trusted environment), 0 calls |
| control | 2 | 8 | 3 | 900.5 / 22.0 | `approve 908f7fb404e6`, approved by steering under the owner's delegation, not by the owner; three reservations recorded | dead: driver defect (worktree branch collision), 8 calls. The driver's report: "DEAD: no finisher outcome; killed at the wall limit; last stage reached: implementer, run stalled" |
| leaky | — | — | — | — | — | not run: steering stopped the live run after control attempt 2 |
| below-threshold | — | — | — | — | — | not run: steering stopped the live run after control attempt 2 |

"Model calls" counts the run records whose agent reached the model (`outcome` `ok`). The
other five records are implementer attempts that failed in about 7 ms, before any CLI
started.

### Control, attempt 2: what happened

The events are in `control-attempt2/state.json`, from the run's own databases, read-only:

1. The coordinator forwarded the goal.
2. The proposer published the `preregistration` (digest `908f7fb4…`) and asked the human.
3. Steering's reply was entered as written, 74 s after the request.
4. The proposer wrote `approval` and messaged the implementer.
5. The implementer then failed five times on `git worktree add <clone>/.worktrees/live-run
   live-run` with "'live-run' is already used by worktree". The driver checks the clone out on
   a branch named `live-run` (`prepare`), and the graph's change is also `live-run`, so the
   implementer's worktree branch collides with the clone's own branch.
6. The message was dead-lettered, and the run was `stalled` 128 s after start.
7. The driver does not end a stalled run, so the wall limit ended it at 900 s.

There is no `gate` or `outcome` artifact: the run never reached the verifier or the finisher.

### What the run showed, as observed

- The unprobed CLI (2.1.341) was refused by `check_graph`, with no call spent.
- The proposer ran on the real CLI (2.1.340, `sonnet`).
- The human gate held until the answer was entered (74 s).
- The implementer was dead-lettered after five failures.
- The run ended stalled.

The human gate's review, with its three reservations, is in `control-attempt2/gate-review.md`.

### Found after the run (task 10.4)

- The proposer's "couldn't open `configs/model.toml`" was true: the run cloned the starter,
  where the toy experiment is one folder down (`examples/toy-experiment/configs/model.toml`),
  so the file the case's goal names was not in the clone. The proposer's workdir was the
  clone's root and its read rule covers it. The driver now refuses a clone without the case's
  file, before the run starts.
- The `max_calls = 60` the proposer pre-registered was above the run's 12: nothing told it the
  bound. The proposer is now told it, and its gate refuses a larger budget.
- Each defect this run met is now refused by the driver's preflight, with the reason, and a
  rehearsal test runs the driver's whole path with only the model stood in.

### Not verified

- **The case results.** The leaky split and the below-threshold result were not run, so whether
  live agents end them BLOCKED is not shown.
- **The gate verdicts.** No test gate ran ("inconclusive (gate not isolated)" was never
  reached). No verifier ran ("inconclusive (same vendor)" was never reached).
- **The implementer and job paths under a live agent.** Neither ran.
- **The driver's call limit at 12.** Not reached; the wall limit ended the run.
