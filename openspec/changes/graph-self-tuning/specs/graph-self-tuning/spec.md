# graph-self-tuning

## ADDED Requirements

### Requirement: Metrics per role and runner
`python -m experiment_graph.metrics --runs <runs.db>` SHALL report, for each agent and runner (vendor, model), the calls, outcomes by kind, refusal rate, tokens, wall time and, for the implementer, the gate pass rate over finished runs. It SHALL fail with an error naming the cause when the database is missing or holds no run records.

#### Scenario: Metrics from run records
- **GIVEN** a `runs.db` with two finished runs by different implementers, one passing the gate and one failing it
- **WHEN** metrics are computed
- **THEN** each implementer has one run, with a gate pass rate of 1.0 and 0.0 respectively, and the call counts match the records

#### Scenario: Metrics on an empty database
- **GIVEN** a `runs.db` with no run records
- **WHEN** metrics are computed
- **THEN** it fails with an error saying there are no run records

### Requirement: Routing learns only from the gate
Routing SHALL choose the implementer from the configured candidates using the gate result of the normal (non-ablation) runs it planned, and SHALL NOT use any agent's verdict. The implementer of a run SHALL be the one its routing plan chose, not the vendor or model a runner reported. A planned run that never finished (budget spent, a dead letter, the watchdog) SHALL count as a failure. Candidates with no planned runs SHALL be tried first. The same records and seed SHALL give the same choice. Each run SHALL have exactly one plan: recording a second one is refused, and a run with two plans fails closed.

#### Scenario: Untried candidate first
- **GIVEN** two implementer candidates, one with finished runs and one with none
- **WHEN** routing picks an implementer
- **THEN** it picks the untried one

#### Scenario: Reward ignores agent verdicts
- **GIVEN** runs where the verifier agent said "pass" but the gate failed
- **WHEN** rewards are computed
- **THEN** those runs count as failures for the implementer that ran them

#### Scenario: Unfinished runs count as failures
- **GIVEN** planned runs by one implementer that stopped before the finisher, and one that passed
- **WHEN** rewards are computed
- **THEN** the stopped runs count as failures

#### Scenario: Better implementer is preferred
- **GIVEN** one candidate that passed 8 of 8 finished runs and another that passed 0 of 8
- **WHEN** routing picks an implementer with any of 20 seeds
- **THEN** it picks the first candidate every time

#### Scenario: A registry inside a work tree
- **GIVEN** a routing registry under a directory that holds a `.git` directory or file (a checkout or a linked worktree)
- **WHEN** routing reads rewards, plans or records a plan
- **THEN** it refuses, naming the work tree, so no implementer worktree can reach the file its reward comes from

### Requirement: The verifier is never the implementer's vendor
Routing SHALL choose the first configured verifier whose vendor differs from the chosen implementer's, comparing vendors without regard to case or surrounding spaces, and SHALL fail with an error naming `allow_same_vendor` if none does. A config that lists the same candidate twice SHALL be refused.

#### Scenario: Only same-vendor verifiers
- **GIVEN** a routing config whose only verifier has the same vendor as every implementer candidate
- **WHEN** routing plans a run
- **THEN** it fails with an error that names `allow_same_vendor`

### Requirement: Routing decisions are recorded
Each routing plan SHALL be written to a `routing` table in `runs.db`, one row per role, with the run id, vendor, model, ablation arm (empty for a normal run) and the reason for the choice.

#### Scenario: A plan is recorded
- **GIVEN** a routing plan for a run
- **WHEN** it is recorded
- **THEN** `runs.db` has one `routing` row per role for that run, each with a non-empty reason

### Requirement: Ablation only proposes
`python -m experiment_graph.ablate --runs <runs.db> --repo <repo>` SHALL compare gate outcomes between ablation arms and normal runs, grouping the runs routing planned by the arm in their routing rows. Every planned arm SHALL be shown, with its planned and finished runs, and the pass rate SHALL be over planned runs. It SHALL write nothing while the normal arm or any ablation arm has fewer than the minimum finished runs, so an ablation is never compared with nothing, and otherwise SHALL write only a new proposal-only change folder.

#### Scenario: Too few runs
- **GIVEN** an ablation arm with fewer finished runs than the minimum
- **WHEN** ablation runs
- **THEN** it reports that there are not enough runs and the repo is unchanged

#### Scenario: No normal runs to compare with
- **GIVEN** an ablation arm with enough finished runs and no normal runs
- **WHEN** ablation runs
- **THEN** it reports the normal arm has too few runs and the repo is unchanged

#### Scenario: Enough runs
- **GIVEN** normal and ablation arms, each with at least the minimum finished runs
- **WHEN** ablation runs
- **THEN** it writes one new `openspec/changes/ablate-<date>/` with a proposal comparing the arms, `openspec validate --all` passes, and no other file changes
