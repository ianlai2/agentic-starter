# graph-self-tuning Specification

## Purpose

TBD - created by archiving change graph-self-tuning. Update Purpose after archive.

## Requirements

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

### Requirement: Routing results come only from signed gate rows
Routing and ablation SHALL read results only from ledger rows the gates signed with a key kept outside every git work tree, and SHALL refuse the whole ledger when any row fails its integrity check. A run record, the registry's `experiments` table and any agent's verdict SHALL NOT count. The implementer of a run SHALL be the one its routing plan chose. Only implementer-stage outcomes SHALL count against the implementer, by the stage rule in `routing.outcome`. Ablation runs, and runs whose signed arm isn't the planned arm, SHALL earn no reward.

#### Scenario: Reward ignores agent verdicts
- **GIVEN** runs where the verifier agent said "pass" but the gate failed
- **WHEN** rewards are computed
- **THEN** those runs count as failures for the implementer that ran them

#### Scenario: Rewards come only from signed gate rows
- **GIVEN** a planned run whose run records say the gate passed, with no signed ledger rows
- **WHEN** rewards are computed
- **THEN** the run earns nothing

#### Scenario: A forged reward row
- **GIVEN** a ledger row changed by something that doesn't hold the key
- **WHEN** rewards are computed
- **THEN** it fails with an error naming the integrity check

#### Scenario: Only implementer-stage failures count
- **GIVEN** planned runs that stopped before approval, without a handoff, at a refused handoff, at a failed job, at the verifier, with an inconclusive gate, a failing gate and a passing gate
- **WHEN** rewards are computed
- **THEN** the runs with no handoff, a refused handoff, a failed job or a failing gate are failures, the passing gate is a pass, and the rest don't count

#### Scenario: Gates sign each stage
- **GIVEN** a scripted graph run that passes, built with an ablation arm and a ledger key
- **WHEN** the run ends
- **THEN** the ledger has, for that run, a signed approval with the arm, an accepted handoff, a passing job and a passing gate with its mean improvement

#### Scenario: A registry inside a work tree
- **GIVEN** a routing registry under a directory that holds a `.git` directory or file (a checkout or a linked worktree)
- **WHEN** routing reads rewards or records a plan
- **THEN** it refuses, naming the work tree, so no implementer worktree can reach the file its reward comes from

### Requirement: Rewards read only signed, ordered, ended runs
Routing rewards and ablation SHALL take each run's implementer, arm and seed from the plan the ledger signed (`routing.record` signs it), never from the unsigned routing table, and one plan per run SHALL be a uniqueness constraint. A run SHALL count only once its signed `end` marker (signed by the finisher, with the number of the run's stage rows before it) is its last stage row; then the latest decisive row SHALL decide, in order. Once a stage row of a run can't be signed, the registry SHALL refuse that run's `end` marker, also after a restart: it SHALL persist the failed stage before `sign` returns, in the registry, or in the file beside it (`<runs.db>.unsigned`) when the database refuses that row too, and SHALL refuse the end marker when either names the run or can't be read. When neither can record it, `sign` SHALL raise `UnrecordedSign`, naming the run, and refuse every later sign of that run in the same process; a process started after that can't know of the failure, which is why the error is raised and not kept quiet. The ledger SHALL refuse a detail that is not a finite JSON object, and the gates SHALL never sign one. A routing proposal's shares SHALL load back as a config, and an ablation proposal SHALL say an arm is a label while `graph.build(arm=...)` switches nothing off.

#### Scenario: A later failure outranks an earlier gate pass
- **GIVEN** a run whose gate passed, then a reworked handoff whose job failed, then its end marker
- **WHEN** routing reads its outcome
- **THEN** it is a failure

#### Scenario: An inconclusive gate earns nothing and still ends the run
- **GIVEN** a run whose checks all pass at a gate not proven isolated, or whose gate is plainly inconclusive
- **WHEN** the finisher ends it
- **THEN** the signed gate row is `inconclusive (gate not isolated)` or `inconclusive`, the finisher signs the end marker, and the run counts neither as a pass nor as a failure for its implementer

#### Scenario: A run that has not ended does not count
- **GIVEN** an approved run with no end marker, and a run whose end marker counts other rows
- **WHEN** routing reads their outcomes
- **THEN** neither counts; cutting a run's failing tail with its end marker never makes a pass

#### Scenario: Credit follows the signed plan
- **GIVEN** a planned run that passed, and its routing table row edited to another implementer
- **WHEN** rewards are computed
- **THEN** the credit goes to the implementer the ledger signed

#### Scenario: Deleting routing rows hides no signed failure
- **GIVEN** four signed passes and four signed failures of one implementer, and the unsigned routing rows of the four failed runs deleted
- **WHEN** rewards are computed, or ablation pairs runs
- **THEN** rewards still count the four failures, because the runs come from the signed plans; ablation reports a signed run with no routing row as mismatched instead of dropping it

#### Scenario: A stage that failed to sign keeps the run from ending
- **GIVEN** a run with a signed gate pass, whose later stage row (a rework's failing job) could not be written to the ledger
- **WHEN** the finisher signs the end marker
- **THEN** the registry refuses the end marker, so the run never ends and counts neither way, and the old pass earns nothing

#### Scenario: A failed sign that can't be recorded anywhere fails closed
- **GIVEN** a stage row that can't be signed, while neither the database nor the file beside it can record the failure
- **WHEN** the gate signs it, and then signs the run's end marker
- **THEN** the first sign raises `UnrecordedSign` naming the run, the end marker is refused the same way, and another run still signs

#### Scenario: A stage that failed to sign keeps the run from ending after a restart
- **GIVEN** a run with a signed gate pass, whose later stage row could not be signed, because its detail isn't finite or because the database was locked
- **WHEN** the orchestrator restarts (a new registry on the same file) and the finisher signs the end marker
- **THEN** the end marker is refused, so the run counts neither way, while another run's end marker is still signed

#### Scenario: A ledger cut before the end marker is refused
- **GIVEN** a run with a signed gate pass and a later signed failing job, whose failing job row is deleted from the end of the ledger before the end marker is signed (the chain stays valid)
- **WHEN** a restarted orchestrator (a new registry on the same file) signs the end marker
- **THEN** the end marker is refused, because the registry counted the run's stage rows as it signed them and the ledger now holds fewer, so the run counts neither way; a run whose rows are all there still ends

#### Scenario: One plan per run, even from two connections
- **GIVEN** a run with a recorded plan
- **WHEN** a second plan row for it is inserted directly
- **THEN** the database refuses it

#### Scenario: A signed number must be finite
- **GIVEN** a gate outcome with a NaN gain, and ledger rows whose detail is NaN, a number such as `1e999` that parses to infinity (at the top or nested), or not an object, under a valid MAC
- **WHEN** the gate signs it, and the ledger is read
- **THEN** nothing is signed, and reading refuses the ledger

#### Scenario: Proposed shares still load
- **GIVEN** three implementers at a third each and a shift of 0.1
- **WHEN** a proposal writes the new shares
- **THEN** they sum to 1 within the loader's tolerance

#### Scenario: An ablation proposal says the arm is a label
- **GIVEN** the ablation proposal text
- **WHEN** it describes an arm
- **THEN** it never says a component was switched off without saying nothing is switched off yet

### Requirement: Routing is proposed, not applied
`routing.plan` SHALL draw the implementer from the configured shares with the given seed and SHALL read no results; the same config and seed SHALL give the same plan. The graph SHALL NOT call routing. `routing.propose` SHALL write only a proposal-only OpenSpec change that moves at most `max_shift` of share from the lowest pass rate to the highest, leaves every share at or above `exploration_floor`, and SHALL propose nothing until every implementer has `min_runs` counted runs; it SHALL NOT edit the routing config. The three bounds and every implementer's share SHALL be required in the config.

#### Scenario: A plan reads no results
- **GIVEN** a routing config with shares
- **WHEN** plans are drawn for 200 seeds
- **THEN** the picks follow the shares and `plan` takes no registry to read

#### Scenario: Routing changes no run
- **GIVEN** the graph and its gates
- **WHEN** their imports are read
- **THEN** neither imports routing

#### Scenario: A shift is proposed, never applied
- **GIVEN** two implementers with enough counted runs and different pass rates
- **WHEN** routing proposes
- **THEN** it writes one new `openspec/changes/routing-<date>/` moving `max_shift` of share to the better one, `openspec validate --all` passes, and `routing.toml` is byte-identical

#### Scenario: Too few runs to propose
- **GIVEN** an implementer with fewer counted runs than `min_runs`
- **WHEN** routing proposes
- **THEN** it says so and the repo is unchanged

#### Scenario: A shift is bounded
- **GIVEN** a worse implementer whose share is less than `max_shift` above the floor
- **WHEN** routing proposes
- **THEN** the proposed share stops at the floor, and once at the floor nothing is proposed

### Requirement: The verifier is never the implementer's vendor
Routing SHALL choose the first configured verifier whose vendor differs from the chosen implementer's, comparing vendors without regard to case or surrounding spaces, and SHALL fail with an error naming `allow_same_vendor` if none does. A config that lists the same candidate twice SHALL be refused.

#### Scenario: Only same-vendor verifiers
- **GIVEN** a routing config whose only verifier has the same vendor as every implementer candidate
- **WHEN** routing plans a run
- **THEN** it fails with an error that names `allow_same_vendor`

### Requirement: Routing decisions are recorded
Each routing plan SHALL be written to a `routing` table in `runs.db`, one row per role, with the run id, vendor, model, ablation arm (empty for a normal run), the reason for the choice, the seed, the code SHA and the config digest. Recording SHALL be refused for a run the orchestrator's store doesn't have, and a second plan for a run SHALL be refused.

#### Scenario: A plan is recorded
- **GIVEN** a routing plan for a run the orchestrator started
- **WHEN** it is recorded
- **THEN** `runs.db` has one `routing` row per role for that run, each with a non-empty reason, the seed, the code SHA and the config digest

#### Scenario: A plan for a run that never started
- **GIVEN** a run id the orchestrator's store doesn't have
- **WHEN** a plan is recorded for it
- **THEN** it is refused and nothing is written

### Requirement: Ablation only proposes
`python -m experiment_graph.ablate --runs <runs.db> --key <ledger.key> --repo <repo>` SHALL pair each ablation run with a normal run of the same seed and planned implementer, and report per arm and implementer the pairs, counted pairs, passes on each side, and the mean paired difference of the signed gate mean improvement over every pair with two gate results, passing or not. A run whose signed arm isn't its planned arm SHALL be left out and listed. It SHALL write nothing while any arm has fewer than the minimum counted pairs, SHALL make no significance claim, and otherwise SHALL write only a new proposal-only change folder.

#### Scenario: Too few runs
- **GIVEN** an ablation arm with fewer counted pairs than the minimum
- **WHEN** ablation runs
- **THEN** it reports that there are not enough pairs and the repo is unchanged

#### Scenario: No normal runs to compare with
- **GIVEN** an ablation arm with enough runs and no normal runs
- **WHEN** ablation runs
- **THEN** it reports the arm has no counted pairs, its runs are listed as unpaired, and the repo is unchanged

#### Scenario: Pairs share a seed and an implementer
- **GIVEN** ablation and normal runs by two implementers, and ablation runs with no normal run of the same seed and implementer
- **WHEN** ablation compares them
- **THEN** each implementer's pairs are reported separately and the unmatched runs are unpaired

#### Scenario: Differences include failing runs
- **GIVEN** a pair whose ablation run failed the gate with a negative improvement
- **WHEN** ablation compares them
- **THEN** that pair's difference is in the mean

#### Scenario: The arm switch is verified
- **GIVEN** a run planned with an ablation arm whose gates signed a different arm
- **WHEN** ablation compares runs
- **THEN** that run is left out and listed

#### Scenario: Ablation means only over ended pairs
- **GIVEN** six pairs of one arm, one of whose ablation runs never ended, with a large gain
- **WHEN** ablation compares them
- **THEN** the mean paired difference is over the five counted pairs only, and says so

#### Scenario: Deleted routing rows block the proposal
- **GIVEN** enough pairs for a proposal, and the unsigned routing rows of one ablation run deleted
- **WHEN** ablation runs
- **THEN** it writes no proposal, and its message names the run whose signed plan the routing table no longer matches

#### Scenario: Enough runs
- **GIVEN** an ablation arm with at least the minimum counted pairs
- **WHEN** ablation runs
- **THEN** it writes one new `openspec/changes/ablate-<date>/` with a proposal comparing the pairs, `openspec validate --all` passes, and no other file changes
