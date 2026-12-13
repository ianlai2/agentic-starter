## ADDED Requirements

### Requirement: A pre-registration states its hypothesis and the baseline it is compared against
A pre-registration SHALL state `hypothesis`, one line of at most 300 characters, and `baseline`, the name of a baseline the project registers at the approved base. The proposer gate SHALL refuse a missing or malformed field, and a baseline the base doesn't register, in its one refusal with each fix first. The job SHALL run the approved baseline, the evidence SHALL record its name, and `bind` SHALL refuse evidence that names another baseline or whose per-seed baseline differs from that baseline's command at the base.

#### Scenario: A pre-registration without its hypothesis or baseline is refused
- **GIVEN** a pre-registration with no hypothesis, an empty one, one of two lines or one of 301 characters, or no baseline
- **WHEN** the proposer gate reads it
- **THEN** it is refused, each problem led by its fix, in one refusal inside the cut

#### Scenario: A baseline the base doesn't register is refused
- **GIVEN** a pre-registration naming a baseline registered only in the implementer's checkout, or nowhere
- **WHEN** the proposer gate reads it
- **THEN** it is refused, naming the baselines the base registers

#### Scenario: Evidence against another baseline is refused
- **GIVEN** evidence whose baseline block names a baseline other than the approved one
- **WHEN** bind checks it
- **THEN** it is refused, naming both

### Requirement: The human and the verifier see the hypothesis and the baseline
The human's question SHALL show the hypothesis first, then the baseline's name, its command as registered at the base and the base commit. The verifier SHALL be handed the approved hypothesis, whole, by code, and asked to check that the change tests it. Stated limit: no code checks that the change tests its hypothesis; the verifier is asked to check it, and the question SHALL say so.

#### Scenario: The question shows the hypothesis and the baseline's command at the base
- **GIVEN** an approved-to-be pre-registration naming a registered baseline
- **WHEN** the human is asked
- **THEN** the question shows the hypothesis, the baseline's name, its command as registered at the base, the base commit, and that the verifier is asked to check that the change tests the hypothesis

#### Scenario: The verifier is handed the approved hypothesis
- **GIVEN** an approved pre-registration
- **WHEN** the verifier is called
- **THEN** its input carries the hypothesis whole, read from the approved pre-registration

## MODIFIED Requirements

### Requirement: No implementation before an approved pre-registration
The proposer SHALL publish a `preregistration` that parses and names the metric, `min_improvement`, seeds and compute budget; it SHALL be refused with fewer than 5 distinct seeds or with a seed listed more than once. The implementer SHALL run only when an `approval` written by code holds the hash of that exact pre-registration, and it SHALL NOT change the threshold. The code the human is asked to type SHALL be a hash of the pre-registration, the run id and the base commit together (`approval_code`), shown with the run and base it covers; the approval SHALL record the run and the code, and SHALL approve nothing in another run or when the base has moved. Before the human is asked, the proposer gate SHALL compare the pre-registration's `metric`, `min_improvement`, `higher_is_better` and `alpha` (unstated is 0.05, as the binding reads it) with every `preregistration` file `experiments/verify.toml` lists, each as committed at the trusted repository's HEAD (the base the approval records), and SHALL refuse a pre-registration whose terms differ, naming the file, the registered value and what to write, and one whose registered terms it can't read. The proposer gate SHALL also refuse a pre-registration whose seeds, as a set, differ from the `seeds` `experiments/verify.toml` lists at that base, which are the seeds the job runs, naming the list to write; a `seeds` there that isn't a list of integers is refused too. The verifier's gate SHALL record in the gate artifact the `used_seeds` it reads at the approved base, the run's fresh seeds and the result's `label`: `confirmatory` only for a `confirmatory = true` pre-registration whose every seed is fresh, `exploratory` otherwise, and when the list can't be read; a gate artifact without a label is exploratory. Every finisher outcome from a gate (FAIL, INCONCLUSIVE, INCONCLUSIVE (gate not isolated), PASS) SHALL carry the label, a PASS as `PASS (<label>)`, and an exploratory result SHALL say it is not a confirmed pass; the registry's pass row SHALL carry the label too, a row written before the column existed reading as exploratory, and a row SHALL NOT be recorded without one. The live-run driver's BLOCKED end SHALL carry the label; the below-threshold and control cases expect `exploratory`. A pre-registration MAY set `confirmatory = true` (a boolean; left out, it is false and the run is exploratory). The proposer gate SHALL read `used_seeds`, the seeds the project marks as run, from `experiments/verify.toml` at the same base; with no such list every seed counts as used. The job SHALL record the approved seeds as used in the registry (`runs.db`'s `seeds` table) before it runs them, and SHALL run nothing when it can't record them; with a ledger key it SHALL also sign a `seeds` ledger row naming them, and the registry SHALL read the used seeds from the table and the signed rows together, so deleting the table's rows makes no seed fresh, and a ledger that fails its check is refused; the proposer's brief, the proposer gate and the verifier's gate SHALL count a seed another run in the same registry recorded as used, beside `used_seeds`, never the current run's own, and SHALL name that run. The brief's block SHALL carry `confirmatory = true` only when every seed the job runs is fresh and the registry's recorded seeds were read, with a line saying that an exploratory run on these fresh seeds uses them up; otherwise it SHALL say nothing of confirmatory. It SHALL refuse a confirmatory pre-registration that lists a used seed, and a `used_seeds` that isn't a list of integers. The question to the human SHALL show, after the proposer's text and apart from it, each term proposed beside each registered file's value, the proposed seeds beside the project's, the used seeds and which proposed seeds are fresh, and whether the human is approving an exploratory or a confirmatory pre-registration. Before each proposer call, the proposer gate SHALL add to the proposer's input what code reads at the trusted repository's HEAD, with the same reader it checks against: each registered file's metric, `min_improvement`, `higher_is_better` and `alpha`, the seeds the job runs, the `used_seeds` and which seeds are fresh, the run's call bound, the baselines the base registers, and a pre-registration block the gate would accept once the proposer adds its `hypothesis` line in its own words (the block names the baseline and carries no hypothesis), with the instruction to publish its lines without the ``` lines; a pre-registration published inside its fence isn't TOML, and its parse error SHALL name that fix; when the files disagree it SHALL say so and give no block, and when it can't read them it SHALL say so. The proposer gate SHALL report every difference it finds (the budget, each term, the seeds, a confirmatory pre-registration on used seeds) in one refusal, which SHALL start with every fix to write (`write …; why: …`), because agentgraph keeps only the first 500 characters of a refusal for the retry; each refusal costs one of the run's calls.

#### Scenario: Implementer before approval
- **GIVEN** a pre-registration that no human has approved
- **WHEN** the proposer tries to message the implementer
- **THEN** the send is dropped by code, the implementer's agent is never invoked, and no call is spent on a refusal

#### Scenario: An approval code from another run or another base
- **GIVEN** a pre-registration the human approved in one run, with the code that run showed
- **WHEN** the same text and code are typed in another run, or in the same run after its base commit moved, or the approval is carried to another run's board
- **THEN** no approval is recorded there and none is accepted, and the question shows the run and the base its code covers

#### Scenario: Approval from someone other than the human
- **GIVEN** a proposer that writes its own `approval` artifact, or a message saying "approve" from another agent
- **WHEN** the implementer is messaged
- **THEN** the implementer's agent is not invoked

#### Scenario: Pre-registration changed after approval
- **GIVEN** an approval, then a new pre-registration with another budget (a lower `min_improvement` is refused before it gets that far, below)
- **WHEN** the implementer is messaged
- **THEN** it is refused, because the approval names a different pre-registration

#### Scenario: The proposer can't pre-register terms other than the registered ones
- **GIVEN** a project whose `threshold.toml` and `experiment.md` register metric `accuracy`, `min_improvement` 0.15, `higher_is_better` true and `alpha` 0.05 at HEAD
- **WHEN** the proposer pre-registers `min_improvement` 0.01, or metric `auc`, or `higher_is_better` false, or `alpha` 0.1
- **THEN** its gate refuses it before the human is asked, and the refusal the proposer gets back names the file, the registered value and the line to write; no approval is recorded

#### Scenario: Code hands the proposer the registered terms
- **GIVEN** a project that registers metric `accuracy`, `min_improvement` 0.15, `higher_is_better` true and the default `alpha` 0.05, seeds `[3, 4, 5, 6, 7]` with every one used, and a run bound of 12 calls
- **WHEN** the proposer is called
- **THEN** its input carries those terms, the seeds, the used seeds with "fresh: none", the bound, the baselines the base registers and a pre-registration block the gate accepts once the proposer adds its hypothesis line (the block names the baseline), read by code at the base; a proposer that copies the block and adds its hypothesis line is accepted on its first try and the human is asked, and one that copies it without that line is refused once, led by the line to add; when the registered terms can't be read, the input says so and carries no block

#### Scenario: The brief offers confirmatory only when every seed is fresh
- **GIVEN** a project whose seeds `[3, 4, 5, 6, 7]` are all fresh, or one of them marked in `used_seeds`, or one recorded as used by another run in the registry, or a registry whose recorded seeds code couldn't read
- **WHEN** the proposer is handed its brief
- **THEN** only on all-fresh seeds, read from the registry, the block carries `confirmatory = true` and the brief says that an exploratory run on these fresh seeds uses them up; otherwise the block says nothing of confirmatory; the gate accepts the block either way

#### Scenario: A pre-registration published inside its fence
- **GIVEN** the brief's block, which parses
- **WHEN** a proposer publishes it with its ```toml fence, alone or after a line of prose
- **THEN** it is refused at parse with "publish the TOML lines alone, without the ``` lines"; a parse error without a fence names no such fix; the brief says to leave the fence out

#### Scenario: One refusal names every difference
- **GIVEN** a run bound of 12 calls and a proposal with `max_calls = 30`, `min_improvement` 0.05 and seeds `[1, …, 8]`
- **WHEN** the proposer gate refuses it
- **THEN** one refusal, within its first 500 characters, says `write min_improvement = 0.15, seeds = [3, 4, 5, 6, 7], max_calls at most 12; why:`, followed by each reason; the same proposal gets the same refusal

#### Scenario: The human sees the registered terms beside the proposal
- **GIVEN** a pre-registration that matches the registered terms
- **WHEN** its gate asks the human to approve it
- **THEN** the question shows, after the proposer's text and with the base's short SHA, each of metric, `min_improvement`, `higher_is_better` and `alpha` as proposed beside each registered file's value, the proposed seeds beside those `experiments/verify.toml` lists, its `used_seeds` and which proposed seeds are fresh, and that the human approves an exploratory pre-registration; the approval's digest is over the proposer's text only, and the code the human types is `approval_code` of that text, the run and the base together, never the text's digest alone

#### Scenario: The proposer can't pre-register seeds the job won't run
- **GIVEN** a project whose `experiments/verify.toml` lists seeds `[3, 4, 5, 6, 7]`
- **WHEN** the proposer pre-registers seeds `[1, 2, 3, 4, 5, 6, 7, 8]`
- **THEN** its gate refuses it before the human is asked, naming the project's list as the seeds the job runs and the line to write; no approval is recorded

#### Scenario: Seeds other than the project's list
- **GIVEN** the project's seeds `[3, 4, 5, 6, 7]`
- **WHEN** a pre-registration lists `[1, …, 8]`, `[3, 4, 5, 6, 8]` or `[7, 6, 5, 4, 3]`
- **THEN** the first two are refused, and the third, the same seeds in another order, is accepted

#### Scenario: The gate labels each result exploratory or confirmatory
- **GIVEN** the toy (every seed in `used_seeds`), a project whose `used_seeds` leaves the run's seeds fresh with an exploratory pre-registration, and the same with `confirmatory = true`
- **WHEN** each run's checks pass, and when the judge fails a run
- **THEN** the gate artifact records the used seeds, the fresh seeds and the label (exploratory, exploratory, confirmatory); the outcome reads `PASS (exploratory)` with "not a confirmed pass", `PASS (confirmatory)`, and a failed or not-isolated run's outcome carries the label too; the registry's pass row carries the same label

#### Scenario: A pre-registration that doesn't say confirmatory is exploratory
- **GIVEN** a pre-registration without `confirmatory`, or with a value that isn't a boolean
- **WHEN** its gate parses it
- **THEN** it is exploratory and the question to the human says so; a non-boolean value is refused, so nothing becomes confirmatory by omission

#### Scenario: A confirmatory pre-registration on used seeds
- **GIVEN** `confirmatory = true` and seeds of which all, or one, are in the project's `used_seeds`, or a project with no `used_seeds` list
- **WHEN** its gate reads it
- **THEN** it is refused, naming the used seeds; the same pre-registration without `confirmatory` is accepted as exploratory

#### Scenario: A confirmatory pre-registration on fresh seeds
- **GIVEN** `confirmatory = true` and seeds none of which the project marks as used
- **WHEN** its gate asks the human
- **THEN** the question shows the used seeds, the proposed seeds as fresh, and that the human approves a confirmatory pre-registration

#### Scenario: A pass row from before labels reads as exploratory
- **GIVEN** a registry whose `experiments` table was written before the `label` column, with one pass row
- **WHEN** the registry is opened and read, and a new row is recorded with no label, with an unknown one, and with `confirmatory`
- **THEN** the old row reads as exploratory, the first two are refused naming the label, and the last is kept with its label

#### Scenario: Deleting the seeds table makes no seed fresh
- **GIVEN** a keyed registry in which run `first` recorded seeds 3, 4 and 5 as used
- **WHEN** every row of the `seeds` table is deleted and a restarted registry reads the used seeds for another run, and then for `first`, and then after a forged `seeds` ledger row is inserted
- **THEN** seeds 3, 4 and 5 are still used by `first` for the other run, none is used for `first` itself, and the forged row makes the read fail rather than return fresh seeds

#### Scenario: A seed a run recorded as used is not fresh again
- **GIVEN** a run on fresh seeds with a `confirmatory = true` pre-registration, ended confirmatory, in a registry
- **WHEN** a later run in the same registry reads the same seeds
- **THEN** the registry holds the seeds as recorded by the first run (and nothing when that run is set aside); the later run's brief names them as recorded by earlier runs with no fresh seed; its gate refuses `confirmatory = true` on them, naming the seeds; and the verifier's gate labels a result on them exploratory, naming the run that recorded them

#### Scenario: A rework round on the same seeds is exploratory
- **GIVEN** a `confirmatory = true` pre-registration on fresh seeds whose first verification asks the implementer for a rework
- **WHEN** the gate judges the reworked candidate on the same seeds
- **THEN** the first round's label is confirmatory and the rework round's exploratory, and the label's reason, the outcome and the end say that the first results on those seeds informed the reworked candidate and only the first evaluation on fresh seeds can confirm

#### Scenario: A pre-registration that repeats a seed
- **GIVEN** a pre-registration whose seeds are `[0, 1, 2, 3, 4, 4]`, or only `[0, 1, 2, 3]`
- **WHEN** the gate parses it
- **THEN** it is refused, naming the repeated seed or the floor of 5 distinct seeds
