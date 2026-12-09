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
Routing SHALL choose the implementer from the configured candidates using the gate result of finished runs, and SHALL NOT use any agent's verdict. Candidates with no finished runs SHALL be tried first. The same records and seed SHALL give the same choice.

#### Scenario: Untried candidate first
- **GIVEN** two implementer candidates, one with finished runs and one with none
- **WHEN** routing picks an implementer
- **THEN** it picks the untried one

#### Scenario: Reward ignores agent verdicts
- **GIVEN** runs where the verifier agent said "pass" but the gate failed
- **WHEN** rewards are computed
- **THEN** those runs count as failures for the implementer that ran them

#### Scenario: Better implementer is preferred
- **GIVEN** one candidate that passed 8 of 8 finished runs and another that passed 0 of 8
- **WHEN** routing picks an implementer with any of 20 seeds
- **THEN** it picks the first candidate every time

### Requirement: The verifier is never the implementer's vendor
Routing SHALL choose the first configured verifier whose vendor differs from the chosen implementer's, and SHALL fail with an error naming `allow_same_vendor` if none does.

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
`python -m experiment_graph.ablate --runs <runs.db> --repo <repo>` SHALL compare gate outcomes of finished runs between ablation arms and normal runs, grouping runs by the arm in their routing rows. It SHALL write nothing while any compared arm has fewer than the minimum finished runs, and otherwise SHALL write only a new proposal-only change folder.

#### Scenario: Too few runs
- **GIVEN** an ablation arm with fewer finished runs than the minimum
- **WHEN** ablation runs
- **THEN** it reports that there are not enough runs and the repo is unchanged

#### Scenario: Enough runs
- **GIVEN** normal and ablation arms, each with at least the minimum finished runs
- **WHEN** ablation runs
- **THEN** it writes one new `openspec/changes/ablate-<date>/` with a proposal comparing the arms, `openspec validate --all` passes, and no other file changes
