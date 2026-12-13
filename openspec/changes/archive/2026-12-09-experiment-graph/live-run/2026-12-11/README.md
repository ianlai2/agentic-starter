# Bounded live run, 2026-12-11: evidence

Steering gave the go for the bounded live run on the owner's delegation (the owner decided
on 2026-12-10 that steering answers the human gate for this run).

**Setup**
- **Code.** Everything came from the trusted checkout of `stats-verdict` at
  `346bb2676da09aaed5084dd7bc212f6158f45c49`: the driver (`python -m
  experiment_graph.live_run`, unchanged) and `experiment_graph`.
- **Project.** The project was the toy as its own repo: the tree of
  `examples/toy-experiment` at that commit (`325ef6613498a8462b41e522e5ce87a337a4a0a5`),
  unchanged, as one commit `b555fdd6f3f67d985c881368ffea00820b25ec75` in a new temporary
  repo (`preflight/toy-repo.txt` shows the trees are equal).
- **Python.** A scratch venv with the vendored `graph/` (tree
  `256e32c27a762114ecfea407596423fb512c8fdb`) installed non-editable. Its sources are
  byte-identical to `graph/agentgraph` (`preflight/agentgraph-identity.txt`); the
  installed packages are in `preflight/pip-freeze.txt`.
- **Arguments.** Linux container, temporary clone, `--seconds 900 --calls 12
  --allow-same-vendor --agents claude-cli:sonnet`.
- **Redaction.** Local paths are redacted to `<scratch>`, `<repo>` and `<home>`; nothing
  else in these files was edited.

## Preflight (no calls)

| CLI | Result | Output |
|---|---|---|
| The container's `claude` 2.1.345 | refused | `preflight/doctor-claude-2.1.345.txt`: "version 2.1.345 is not one the probe covered (2.1.303, 2.1.340)" |
| The probed 2.1.340, first on `PATH` for the driver only | passes | `preflight/doctor-claude-2.1.340.txt`, and the driver's own preflight in `control-attempt1/preflight.json` |

With 2.1.340:
- the proposer's call bound is 12;
- no `ANTHROPIC_API_KEY` is in the agents' or the child's environment;
- no `--bare` is in any argv.

The rehearsal test passed under the same venv before the run.

## Cases

| Case | Attempt | Call records | Model calls | Seconds (driver / records / reply wait) | Approval | End |
|---|---|---|---|---|---|---|
| control | 1 | 6 | 5 | 34.1 / 32.5 / 45.0 | `approve e0ad256fbe18`: approved by steering under the owner's delegation, not by the owner; two reservations recorded (`control-attempt1/gate-review.md`) | BLOCKED before the verifier: the verify doctor failed (the project has no `ml_checks`). Expected: INCONCLUSIVE (gate not isolated) |
| leaky | — | — | — | — | — | not run: steering stopped the live run after the control |
| below-threshold | — | — | — | — | — | not run: steering stopped the live run after the control |

The call records are: coordinator, proposer twice, implementer, job, finisher. The five
agent records are model calls on `claude` 2.1.340 with `sonnet`. The job's record is local.
The implementer committed `c0619016de510922003695ecc79bd5cdfa740f69` (SHA only).

The `outcome` artifact (`control-attempt1/state.json`, read read-only from the run's
databases) begins: "FAIL: no passing gate (gate None, verdict None); FAIL: verify doctor
failed at c0619016de51: … ModuleNotFoundError: No module named 'ml_checks'". No verifier ran,
so there is no `gate` artifact, and no judge ran. Nothing was recorded about seed freshness:
the seeds the proposer pre-registered (3 to 7) are the toy's own, which
`experiments/verify.toml` marks not fresh, so a result on them would have been exploratory
at most.

### Why

- The job runs `ml_checks.verify` with the project clone as its trusted tree.
- The project was the toy without `adopt.sh --with-graph`, so the clone had no `ml_checks/`.
- The rehearsal test builds an adopted toy, so it couldn't show this. The driver's preflight
  checked the kit only from the driver's own tree.
- The setup was built by hand next to a tested path, and it differed from what that path
  builds.
- Calls were spent, so the result stands.

### What the run showed, as observed

- On the real CLI, these ran:
  - the proposer;
  - the human gate, which held until the reply was entered;
  - the implementer, whose worktree and commit got past the point where the first run died;
  - the job.
- The run ended BLOCKED with its reason, not as a dead run.

### Not verified

- The verifier, the judge, the `gate` artifact and any test-gate result. The expected
  "inconclusive (gate not isolated)" was not reached.
- The verifier's "inconclusive (same vendor)".
- The leaky split and below-threshold cases.
- Any CLI but `claude` 2.1.340 on Linux; Windows.
- A run with fresh seeds.
