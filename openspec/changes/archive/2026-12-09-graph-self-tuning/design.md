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

### T2. Only implementer-stage outcomes, from signed rows (revised in batch 5)

Results come only from the gates' signed ledger (`registry.py`): each gate signs its stage outcome for the run (`approved` with the arm, `handoff` accepted or refused, `job` pass or fail, `gate` with the code-made result and mean improvement) with HMAC-SHA256, using a key read from a file outside every git work tree, each row chained to the one before. `read_ledger` re-checks the chain and refuses the whole ledger on any row written, edited, reordered or removed in the middle without the key. Run records, the `experiments` table and agents' verdicts never count.

`routing.outcome` attributes a run to the stage it stopped at, and only implementer-stage outcomes count against the implementer:

| Signed rows for the run | Counts as |
|---|---|
| last `gate` is pass / fail | pass / fail |
| last `gate` is inconclusive | not counted |
| no gate; `job` failed, or the handoff was refused | fail |
| approved, no handoff | fail |
| handed off, job passed, no gate | not counted (stopped at the verifier) |
| never approved | not counted (stopped before the implementer) |

The implementer is the one the plan chose, not what its runner reported. Ablation runs earn no reward, nor does a run whose signed arm isn't its planned arm.
- Rejected: **routing the verifier by its agreement with the gate.** That would learn to pick lenient verifiers.
- Rejected: **routing other roles by run outcome.** Their effect on the outcome isn't separable with the few runs a project has.
- Rejected: **counting every unfinished run as a failure** (the first version). A run stopped by the proposer, the human or the verifier said nothing about the implementer.

### T3. Plans draw from configured shares; results only feed bounded proposals (revised in batch 5)

`routing.plan(config, seed, arm)` draws the implementer from the `share` of each `[[implementer]]` with `random.Random(seed)`; it reads no results, so the same config and seed give the same plan. `routing.propose` (and `python -m experiment_graph.routing`) reads the rewards and writes a proposal-only OpenSpec change: it moves at most `max_shift` of share from the lowest pass rate to the highest (one change per proposal), never below `exploration_floor`, and proposes nothing until every implementer has `min_runs` counted runs or when pass rates are equal. It never edits `routing.toml`; a human applies a proposal by editing it. All three bounds are required keys under `[routing]`.

`graph.build` doesn't call `plan`; nothing in the graph imports routing. Routing is built and tested but changes no real run until a launcher a human writes calls it.
- Rejected: **Thompson sampling that learns on every plan** (the first version). It changed the routing table with no human gate and no bounds.
- Rejected: **a significance test before proposing.** `stats-verdict` sits above this change; the proposal says it makes no significance claim and a human decides.

### T4. The verifier is chosen by rule, never learned

The verifier is the first candidate in `[roles.verifier]` whose vendor differs from the chosen implementer's. If there is none, routing raises an error that names `allow_same_vendor`. Upstream's build-time vendor check is the backstop (experiment-graph's `test_same_vendor_verifier_is_refused`).

### T5. Decisions are recorded, with the arm

`routing.record(runs_db, run_id, plan, code_sha=..., mailbox=...)` writes one row per role to a `routing` table: `run_id`, `role`, `vendor`, `model`, `arm`, `reason`, `seed`, `code_sha`, `config_digest` (sha256 of the routing config), `ts`. It refuses a run the orchestrator's store (`mailbox`) doesn't have, a code SHA that isn't 40 hex, and a routing table from before these columns. The reason holds the seed, the draw and the shares, or "fixed by config". `arm` is empty for a normal run, or names the component an ablation run switches off. `metrics` and `ablate` can then explain a choice and group runs.

### T6. Ablation compares paired runs, and proposes only (revised in batch 5)

`ablate.compare(runs_db, key_file)` pairs each ablation run with a normal run that has the same seed and the same planned implementer, and reports per arm and implementer (strata): pairs, counted pairs (both runs count by T2), passes on each side, and the mean paired difference of the signed gate mean improvement over every pair with two gate results, passing or not. A run whose signed arm isn't its planned arm is left out and listed. With fewer than `MIN_PAIRS = 5` counted pairs in any arm it writes nothing; otherwise it writes `openspec/changes/ablate-<date>/` using `reflect`'s folder rule. It never says a component "helps".

`graph.build(arm=...)` records the arm (the proposer gate signs it at approval) but switches no component off by arm yet: today an ablation arm differs from a normal run only in its label. Wiring a real switch per component is a follow-up.
- Rejected: **means over passing runs only** (the first version). They hide the failures an ablation causes.
- Rejected: **comparing arms as unpaired groups** (the first version). The implementer and seed mix would dominate any component effect.
- Rejected: **removing a component automatically.** That decision is the human's.

## Riskiest assumption

That the reward can't be gamed: an implementer can't raise its pass rate without passing the real gate. The reward comes only from rows the gates sign with a key the implementer can't reach (`test_a_forged_ledger_row_refuses_the_rewards`, `test_run_records_without_signed_rows_earn_nothing`), and an agent's verdict never counts (`test_reward_ignores_agent_verdicts`). Known limits: removing rows from the end of the ledger leaves a valid chain (those runs then count less or not at all, never more), and an agent running as the same OS user with unrestricted reads could read the key file; keep it where the implementer's sandbox can't read.

## Risks

- **Few runs make pass rates noisy.** `min_runs`, `max_shift` and `exploration_floor` bound what one proposal can do, and a human decides each one.
- **A run with no routing rows** (wired by hand) has no plan, so neither routing nor ablation counts it.
