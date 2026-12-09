## Context

`experiment-graph` writes two tables to `runs.db`:

- agentgraph's `run_records`: one row per runner call, with `run_id`, `agent`, `vendor`, `model`, `tokens_in`, `tokens_out`, `wall_seconds`, `outcome`, `gate_result` and `verdict`. The verifier's row carries the gate result.
- the template's `experiments` registry: one row per run that finished with a passing gate.

A run is finished once the finisher has a row. Real agent CLIs must not run until upstream's `runner-containment` is vendored, so everything here is tested with scripted runners, whose `vendor` and `model` are set by the test.

## Decisions

### T1. Metrics read `runs.db` directly

`metrics.summary(runs_db)` groups `run_records` by `(agent, vendor, model)` and returns:

- calls and outcomes by kind
- the refusal rate: `invalid_action`, `edge_violation` and `precondition_missing` over calls
- tokens and wall time
- for the implementer, the gate pass rate over finished runs

A missing file, a database without `run_records`, or no rows raises an error that names the cause.
- Rejected: **adding metrics to `graph status --json`.** That is upstream code; editing it here breaks the vendoring rule.
- Rejected: **an empty report on no data.** That passes silently, which the template's fail-closed rule forbids.

### T2. Only the implementer is routed by outcome

The reward is the code-made gate result of each run routing planned (revised after review; `metrics.planned_runs`):

- 1 if the run finished and an `ok` verifier row says `gate_result = pass`;
- 0 if it says `fail`, if the run finished without reaching the verifier (for example a leaky split), or if the run never finished (budget, dead letter, watchdog, or still in progress), including before any run record has landed.

The implementer is the one the plan chose, not what its runner reported. Ablation runs earn no reward.
- Rejected: **routing the verifier by its agreement with the gate.** That would learn to pick lenient verifiers.
- Rejected: **routing other roles by run outcome.** Their effect on the outcome isn't separable with the few runs a project has.

### T3. Thompson sampling, seeded, with untried candidates first

Each candidate gets Beta(1 + passes, 1 + failures). The router draws from each with `random.Random(seed)` and picks the highest draw. Candidates with no planned runs are tried first, in config order, so every candidate gets data. The same records and seed give the same choice.
- Rejected: **epsilon-greedy.** It needs a tuned epsilon, and it keeps exploring a candidate that is clearly worse.
- Rejected: **UCB.** It is fine, but it is deterministic, so with many runs in flight every run would make the same pick.

### T4. The verifier is chosen by rule, never learned

The verifier is the first candidate in `[roles.verifier]` whose vendor differs from the chosen implementer's. If there is none, routing raises an error that names `allow_same_vendor`. Upstream's build-time vendor check is the backstop (experiment-graph's `test_same_vendor_verifier_is_refused`).

### T5. Decisions are recorded, with the arm

`routing.record(runs_db, run_id, plan)` writes one row per role to a `routing` table: `run_id`, `role`, `vendor`, `model`, `arm`, `reason`, `ts`. The reason holds the draws, or "untried", or "fixed by config". `arm` is empty for a normal run, or names the component an ablation run switches off. `metrics` and `ablate` can then explain a choice and group runs.

### T6. Ablation compares arms, and proposes only

`ablate.compare(runs_db)` groups planned runs by the arm in their routing rows; the normal arm is always listed (revised after review). For each arm it reports planned and finished counts, passes, failures (from the verifier's `gate_result`, as in T2) and the mean improvement of passing runs (from the registry). With fewer than `MIN_RUNS = 5` finished runs in any arm, the normal one included, it reports "not enough runs" and writes nothing. Otherwise it writes `openspec/changes/ablate-<date>/` (`proposal.md` and `.openspec.yaml` with `skip_specs: true`), using `reflect`'s folder rule.
- Rejected: **an `arm` column on the registry.** The registry holds only passing runs, so it can't count an arm's failures.
- Rejected: **removing a component automatically when its arm does as well.** That decision is the human's.
- Rejected: **a significance test.** That is `stats-verdict`. The report says it makes no significance claim.

## Riskiest assumption

That the reward can't be gamed: an implementer can't raise its pass rate without passing the real gate. The reward comes only from the verifier row's `gate_result`, which the verifier gate writes from code. `test_reward_ignores_agent_verdicts` gives a candidate whose verifier agent always says "pass" on a failing gate, and asserts its reward stays 0.

## Risks

- **Few runs make the bandit noisy.** Untried-first and Beta(1, 1) priors keep it exploring. With so few runs the choice is a preference, not a conclusion, and `metrics` shows the counts.
- **A run with no routing rows** (wired by hand) has no arm, and ablation leaves it out. The report says how many finished runs it left out.
