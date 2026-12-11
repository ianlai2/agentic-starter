# experiment-graph Specification

## Purpose

TBD - created by archiving change experiment-graph. Update Purpose after archive.

## Requirements

### Requirement: Adopting with the graph
`adopt.sh --with-graph` SHALL copy `graph/`, `experiment_graph/` and `vendor/graph.json` into the project when the template has them, under the same never-overwrite rule as every other file, and SHALL append `.agentgraph-job.json`, `data/agentgraph.db*` and `data/runs.db*` to `.gitignore` (each once, without joining an existing last line). This extends the `.gitignore` exceptions of graph-foundation's "Adoption never overwrites".

#### Scenario: Adopting with the graph
- **GIVEN** a template that contains `graph/`
- **WHEN** `adopt.sh --with-graph <repo>` runs
- **THEN** the project has `graph/`, `experiment_graph/` and `vendor/graph.json`, and `.gitignore` lists the job file and both databases

### Requirement: graph/ is vendored verbatim
The template SHALL contain `graph/` exactly as the upstream tree at the commit recorded in `vendor/graph.json`, and a test SHALL fail if the committed tree differs or `graph/` has uncommitted changes.

#### Scenario: Edited vendored file
- **GIVEN** a committed edit to a file under `graph/`
- **WHEN** the vendoring test runs
- **THEN** it fails and names the recorded upstream commit to re-vendor from

### Requirement: One command vendors graph/, and a check says when the record no longer holds
`scripts/vendor_graph.py vendor` SHALL copy `graph/` from an upstream checkout at a full 40-character commit with `git archive`, and write `vendor/graph.json` with the repo, branch, commit, tree of `graph/`, the different-vendor verdict at that commit (its commit, PASS or FAIL with an optional label, the reviewer's and implementer's vendors, and where it is posted), the owner's decision, a status, and the earlier commits. It SHALL refuse before touching anything when the commit is not a full id or not in the checkout, the verdict is at another commit or from the implementer's vendor (vendor names compared through one table of names, as the PR body check does; a vendor line that names no vendor, such as "—", is refused, never read as a vendor of its own), a FAIL verdict has no owner's decision, or `graph/` has uncommitted changes. `scripts/vendor_graph.py check` SHALL fail when the recorded commit is missing from the upstream checkout, when the recorded tree is not upstream's `graph/` at that commit or not `graph/` as committed, when the verdict field is empty or unusable, or when it can't find the branch to compare with, and SHALL print how many commits the pin is behind that branch. Its tests use local git repos only.

#### Scenario: One command vendors graph/ from a named commit
- **GIVEN** an upstream checkout and a verdict at its commit
- **WHEN** `vendor` runs with a full commit id
- **THEN** `graph/` is that commit's tree and the record names the commit, tree and verdict; a short id, a commit not in the checkout, or a FAIL without the owner's decision is refused and nothing is written

#### Scenario: The staleness check says how far behind the pin is
- **GIVEN** a pin and an upstream branch three commits ahead of it
- **WHEN** `check` runs
- **THEN** it prints that the pin is 3 commits behind that branch

#### Scenario: The staleness check fails when the record no longer holds
- **GIVEN** a record whose commit is gone upstream, whose tree differs from the committed `graph/`, or whose verdict is empty, from the implementer's vendor (under any of its names, in any case or spacing: Claude is Anthropic), at another commit, or FAIL without the owner's decision
- **WHEN** `check` runs
- **THEN** it fails and says which

### Requirement: The wrappers answer agentgraph's runner checks truthfully
Every gate wrapper SHALL forward the wrapped runner's `unprobed`, `unprobed_why`, `runs_agent_code`, `refused_why`, `vendor` and `vendor_why`; a runner that declares none of them SHALL get the unsafe answer (unprobed, runs agent code) and no vendor, never "local". The job node SHALL declare that it runs agent-written code, so a graph with it needs `Limits(allow_full=True)`; nothing in `experiment_graph` SHALL pass `allow_unprobed`, and only the bounded live run's child passes `allow_full`. agentgraph's worktrees SHALL keep their record in the registry's state directory, outside any work tree.

#### Scenario: The wrappers forward what the runner declares
- **GIVEN** a runner declaring `unprobed`, `runs_agent_code`, `refused_why` and a vendor, and one declaring nothing
- **WHEN** a gate wraps each, and a graph is built with an unprobed verifier or an implementer with no vendor
- **THEN** the gate reports what the first declared and the unsafe answer with no vendor for the second, and agentgraph refuses both graphs

#### Scenario: The job node declares that it runs agent-written code
- **GIVEN** a graph built with scripted runners
- **WHEN** it is loaded without `allow_full`, and with it
- **THEN** the first is refused because the job runs code an agent wrote, the second loads, and no module but the live run's child opts in

#### Scenario: Worktrees keep their record outside the repo
- **GIVEN** an implementer gate with a registry in a state directory
- **WHEN** it opens agentgraph's worktrees
- **THEN** their record is under the state directory and not under the repo

### Requirement: A run ends in a state that says what happened
A run whose checks all pass on a gate not proven isolated SHALL stop at agentgraph's human gate (`awaiting_acceptance`): the verifier's record carries the agent's pass with the gate's not-isolated result, and the finisher returns its INCONCLUSIVE final. Only `Control.accept` or `reject` SHALL end it, as `accepted` or `failed`, never `done`, and no pass is recorded. `gates.run_end` SHALL report a stalled or failed run with the finisher's FAIL outcome as `blocked`, one without an outcome as `dead`, and every other status as it is.

#### Scenario: A run whose gate is not isolated waits for the human gate
- **GIVEN** a cooperative run on the toy project and no isolation probe
- **WHEN** it finishes and the human gate accepts it
- **THEN** it stopped at `awaiting_acceptance`, ends `accepted` with upstream's "accepted by the human gate (test gate inconclusive)", and the registry holds no pass

#### Scenario: A blocked run ends differently from a dead one
- **GIVEN** a run whose leaky split the gate blocks, and a run whose implementer dies
- **WHEN** `gates.run_end` reads each
- **THEN** the first is `blocked` and the second `dead`

### Requirement: The lifecycle is a strict pipeline
The experiment graph SHALL have exactly these edges: coordinator → proposer; proposer → human, implementer, finisher; implementer → job; job → verifier, finisher; verifier → finisher, implementer. Only the finisher can finish. The proposer's edge to the finisher carries a declined proposal, and the job's carries a refused handoff or a failed `verify` launch; neither can pass a gate, because the finisher's PASS needs a passing gate. The coordinator SHALL have no edge to the verifier, and the implementer SHALL have no edge to the finisher: a refused handoff reaches the finisher through the job, which is code. The handoff SHALL be the implementer worktree's branch and HEAD as code reads them, never the agent's own artifact, and a cancelled implementer hands nothing off. Unless `live_agents=True` is passed, `build` SHALL allow only offline runners: upstream's `ScriptedRunner`, or an instance of a class the caller names in `offline_runners`, and never a runner that starts a CLI. A runner's own claim to be offline SHALL count for nothing. Every other runner SHALL be refused, including one `build` doesn't recognise. Vendoring `runner-containment` doesn't lift this: live agents stay off until a human clears them for each CLI and OS.

#### Scenario: Coordinator messages the verifier
- **GIVEN** a coordinator that sends the verifier a message
- **WHEN** the run proceeds
- **THEN** the send to the verifier is dropped by code (and recorded in the action's notes), the rest of the action goes through, and nothing from the coordinator reaches the verifier

#### Scenario: Live agent CLI without the opt-in
- **GIVEN** a `make` that returns a runner that starts an agent CLI
- **WHEN** `build` runs without `live_agents=True`
- **THEN** it raises, naming `runner-containment`, and builds nothing

#### Scenario: A runner not on the offline allow-list
- **GIVEN** a `make` that returns a runner with no CLI `command` that isn't upstream's `ScriptedRunner` and isn't a class the caller passed in `offline_runners`, including one that sets `offline = "scripted"` on itself
- **WHEN** `build` runs without `live_agents=True`
- **THEN** it raises and builds nothing, while a `ScriptedRunner` and an instance of a class in `offline_runners` build, and a runner with a `command` is refused even when its class is listed

### Requirement: No implementation before an approved pre-registration
The proposer SHALL publish a `preregistration` that parses and names the metric, `min_improvement`, seeds and compute budget; it SHALL be refused with fewer than 5 distinct seeds or with a seed listed more than once. The implementer SHALL run only when an `approval` written by code holds the hash of that exact pre-registration, and it SHALL NOT change the threshold. The code the human is asked to type SHALL be a hash of the pre-registration, the run id and the base commit together (`approval_code`), shown with the run and base it covers; the approval SHALL record the run and the code, and SHALL approve nothing in another run or when the base has moved. Before the human is asked, the proposer gate SHALL compare the pre-registration's `metric`, `min_improvement`, `higher_is_better` and `alpha` (unstated is 0.05, as the binding reads it) with every `preregistration` file `experiments/verify.toml` lists, each as committed at the trusted repository's HEAD (the base the approval records), and SHALL refuse a pre-registration whose terms differ, naming the file, the registered value and what to write, and one whose registered terms it can't read. The proposer gate SHALL also refuse a pre-registration whose seeds, as a set, differ from the `seeds` `experiments/verify.toml` lists at that base, which are the seeds the job runs, naming the list to write; a `seeds` there that isn't a list of integers is refused too. The verifier's gate SHALL record in the gate artifact the `used_seeds` it reads at the approved base, the run's fresh seeds and the result's `label`: `confirmatory` only for a `confirmatory = true` pre-registration whose every seed is fresh, `exploratory` otherwise, and when the list can't be read; a gate artifact without a label is exploratory. Every finisher outcome from a gate (FAIL, INCONCLUSIVE, INCONCLUSIVE (gate not isolated), PASS) SHALL carry the label, a PASS as `PASS (<label>)`, and an exploratory result SHALL say it is not a confirmed pass; the registry's pass row SHALL carry the label too, a row written before the column existed reading as exploratory, and a row SHALL NOT be recorded without one. The live-run driver's BLOCKED end SHALL carry the label; the below-threshold and control cases expect `exploratory`. A pre-registration MAY set `confirmatory = true` (a boolean; left out, it is false and the run is exploratory). The proposer gate SHALL read `used_seeds`, the seeds the project marks as run, from `experiments/verify.toml` at the same base; with no such list every seed counts as used. The job SHALL record the approved seeds as used in the registry (`runs.db`'s `seeds` table) before it runs them, and SHALL run nothing when it can't record them; with a ledger key it SHALL also sign a `seeds` ledger row naming them, and the registry SHALL read the used seeds from the table and the signed rows together, so deleting the table's rows makes no seed fresh, and a ledger that fails its check is refused; the proposer's brief, the proposer gate and the verifier's gate SHALL count a seed another run in the same registry recorded as used, beside `used_seeds`, never the current run's own, and SHALL name that run. The brief's block SHALL carry `confirmatory = true` only when every seed the job runs is fresh and the registry's recorded seeds were read, with a line saying that an exploratory run on these fresh seeds uses them up; otherwise it SHALL say nothing of confirmatory. It SHALL refuse a confirmatory pre-registration that lists a used seed, and a `used_seeds` that isn't a list of integers. The question to the human SHALL show, after the proposer's text and apart from it, each term proposed beside each registered file's value, the proposed seeds beside the project's, the used seeds and which proposed seeds are fresh, and whether the human is approving an exploratory or a confirmatory pre-registration. Before each proposer call, the proposer gate SHALL add to the proposer's input what code reads at the trusted repository's HEAD, with the same reader it checks against: each registered file's metric, `min_improvement`, `higher_is_better` and `alpha`, the seeds the job runs, the `used_seeds` and which seeds are fresh, the run's call bound, and a pre-registration block the gate would accept, with the instruction to publish its lines without the ``` lines; a pre-registration published inside its fence isn't TOML, and its parse error SHALL name that fix; when the files disagree it SHALL say so and give no block, and when it can't read them it SHALL say so. The proposer gate SHALL report every difference it finds (the budget, each term, the seeds, a confirmatory pre-registration on used seeds) in one refusal, which SHALL start with every fix to write (`write …; why: …`), because agentgraph keeps only the first 500 characters of a refusal for the retry; each refusal costs one of the run's calls.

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
- **THEN** its input carries those terms, the seeds, the used seeds with "fresh: none", the bound and a pre-registration block the gate accepts, read by code at the base; a proposer that copies the block is accepted on its first try and the human is asked; when the registered terms can't be read, the input says so and carries no block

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

### Requirement: The approved budget is enforced
The pre-registration's `[budget]` SHALL hold only `max_calls` (an integer >= 0) and `gpu_hours` (a finite number >= 0), at least one of them, or be refused at parse. After approval, each implementer and verifier invocation SHALL spend one of the approved `max_calls`; an invocation past it SHALL be refused by code without invoking the agent and SHALL end the run with a FAIL that names the budget. The job's verify steps SHALL together run no longer than the approved `gpu_hours` left for the run (wall-clock time standing in for GPU time, summed over the run's jobs), SHALL NOT start when none is left, and SHALL report a budget stop as such. The spend SHALL be recorded in the registry, so a restarted orchestrator still sees it. When the graph is built with the run's own call bound (`build(max_calls=...)`, which the live run's child passes), the proposer SHALL be told the bound in its instructions, and its gate SHALL refuse a pre-registration whose `max_calls` is above the bound or absent, before the human is asked.

#### Scenario: A budget the gate cannot enforce
- **GIVEN** a `[budget]` that is empty, has an unknown key such as `max_call`, a negative, fractional or boolean `max_calls`, or a negative, NaN, infinite or boolean `gpu_hours`
- **WHEN** the gate parses the pre-registration
- **THEN** it is refused, naming the key and what it must be

#### Scenario: A zero call budget
- **GIVEN** an approved pre-registration with `max_calls = 0`
- **WHEN** the run goes on after approval
- **THEN** neither the implementer's nor the verifier's agent is invoked, the job doesn't run, and the outcome is a FAIL naming `max_calls`

#### Scenario: The call budget runs out mid-run
- **GIVEN** a verifier that asks for a rework, which unlimited makes four gated calls, and `max_calls` of 2 or 3
- **WHEN** the run goes on
- **THEN** exactly `max_calls` agent calls are made and spent, and the outcome is a FAIL naming `max_calls`

#### Scenario: The proposer gets the run's call bound and can't pre-register above it
- **GIVEN** a graph built with a call bound of 5, and a proposer that pre-registers `max_calls` of 5 or of 30
- **WHEN** the proposer runs
- **THEN** its instructions say "at most 5 agent calls"; 5 goes to the human and is approved, and 30 is refused with the bound named, the human never asked

#### Scenario: The GPU-hours budget runs out
- **GIVEN** an approved `gpu_hours` of 0, or one too small for the verify steps
- **WHEN** the job is started
- **THEN** it doesn't run, or is stopped at the budget, no evidence is published, the verifier isn't invoked, and the outcome names `gpu_hours`

#### Scenario: The GPU allowance is reserved before the job starts
- **GIVEN** an approved pre-registration with `gpu_hours = 2` and a job timeout of one hour
- **WHEN** the job's verify steps are running
- **THEN** the registry already charges the run the hour the job may use, so a killed orchestrator leaves the charge, and after the job only the hours used stay charged

#### Scenario: Concurrent jobs cannot share one allowance
- **GIVEN** two jobs of one run reserving 0.6 hours each against an allowance of 1
- **WHEN** they reserve from two processes
- **THEN** the second is granted only the 0.4 left, a third reservation is refused, and settling never charges more than was reserved

#### Scenario: Spending survives a restart
- **GIVEN** a run that has spent calls and GPU-hours
- **WHEN** a new registry opens the same database
- **THEN** it sees the same spend, and refuses a call past `max_calls`

### Requirement: The implementer can't change the gate
A handoff whose diff from the approved base touches the judge, `threshold.toml`, `experiments/verify.toml`, `experiment.md`, `ml_checks/`, `experiment_graph/`, `graph/`, or any path the project lists under `protected` in `experiments/verify.toml` as committed at the approved base, SHALL be refused (paths compared without regard to letter case, Unicode normalization form, or trailing dots and spaces), and the threshold the gate uses SHALL come from the approved pre-registration. `protected` names what scores the candidate (scoring code, eval config, data), and every `preregistration` file is protected too; when `protected` is missing or empty, names an entry that doesn't exist at the approved base, or a protected script imports a local module that isn't protected, the handoff SHALL be refused before the job runs. In the directory of a listed Python script a handoff SHALL add only data files: a module, a new directory, a symlink or a submodule there SHALL be refused, because the script could import it before the installed module. A symlink or submodule (by git tree mode) beside a protected file, under a protected directory, or on a protected path SHALL be refused by the implementer gate and fail the verifier gate, which also refuses a protected path that resolves outside its checkout.

#### Scenario: Nothing a gate reads is the implementer's
- **GIVEN** a clean scripted run, start to end, with an audit hook on the gate's process
- **WHEN** the gates and the job read files, open databases and start processes
- **THEN** none of what they read or launch lies in a checkout an implementer wrote, except the evidence file the trusted kit wrote there and the worktree's `.git` read by agentgraph's pointer check, and every read site in `experiment_graph` is listed with what makes its input safe

#### Scenario: The audit allows only the handoff's pointer check
- **GIVEN** the audit's one allowance: the implementer worktree's `.git`, read by `Worktrees.pointer_problem` called from the handoff's pointer check, which compares it with git's own admin entry and never trusts it
- **WHEN** a run reads that file a third time, anything else reads it, or the pointer check reads another file the implementer wrote
- **THEN** each is reported as a violation

#### Scenario: An implementer's tampered .git is refused before any git runs there
- **GIVEN** an implementer that repoints its worktree's `.git` at another repository, replaces it with a symlink, or writes it without a gitdir line
- **WHEN** it hands off
- **THEN** the run is refused before any git command runs in that worktree, and does not pass; a tampering that can't be set up fails the test, and only the symlink case skips, with its reason, where Windows refuses the process a symlink

#### Scenario: Implementer rewrites the judge
- **GIVEN** an approved pre-registration and an implementer that edits `judge.py` to always pass, lowers the bar in `threshold.toml`, or takes a seed off `used_seeds` in `experiments/verify.toml`
- **WHEN** the implementer hands off
- **THEN** the handoff is refused, the job node only reports the refusal (it never runs `verify`), and the run records no success

#### Scenario: Implementer edits the scoring code
- **GIVEN** the toy, whose `experiments/verify.toml` lists `train.py`, `configs/eval.toml`, `data/` and `make_data.py` under `protected`, the graph built with no extra protected paths, and an implementer that edits `train.py` so only the candidate scores higher
- **WHEN** the implementer hands off
- **THEN** the handoff is refused before the verifier is reached, naming `train.py`, while a change to the model's settings in `configs/model.toml` still passes

#### Scenario: The project declares no scoring paths
- **GIVEN** an `experiments/verify.toml` at the approved base whose `protected` is missing, or an empty list
- **WHEN** the implementer hands off
- **THEN** the handoff is refused, naming `protected`, and no job runs

#### Scenario: A symlink where protected files live
- **GIVEN** a commit with symlinks beside a protected script, inside a protected directory, in place of a directory on a protected path, and elsewhere
- **WHEN** the gate checks it
- **THEN** all but the one elsewhere are named, by tree mode, on every OS

#### Scenario: A protected script imports an unprotected local module
- **GIVEN** a protected script that imports local modules beside it that `protected` doesn't list
- **WHEN** the gate reads `protected` at the approved base
- **THEN** it refuses, naming each module, and accepts once they are listed

#### Scenario: A script in a protected directory imports an unprotected module
- **GIVEN** `protected` lists a directory, and a script in it imports a module beside it or at the root that `protected` doesn't list
- **WHEN** the gate reads `protected` at the approved base
- **THEN** it refuses, naming the module, and accepts once it is listed

#### Scenario: The files the scoring commands run are protected
- **GIVEN** a `protected` list that leaves out a file the `smoke`, `eval` or `baseline` command runs (a script argument, or the module of `-m`)
- **WHEN** the gate reads `protected` at the approved base
- **THEN** it refuses, naming the command and the file, and accepts once the file is listed

#### Scenario: The scoring commands' package initialisers and smoke script are protected
- **GIVEN** `eval = "python -m scoring.eval"` with only `scoring/eval.py` protected while `scoring/__init__.py` exists, or a `smoke` command whose script is unprotected
- **WHEN** the gate reads `protected` at the approved base
- **THEN** it refuses, naming the command and the initialiser or script, and accepts once its folder is listed

#### Scenario: A module that shadows a scoring import
- **GIVEN** an implementer that tunes the model and also adds `numpy.py` next to the protected `train.py`
- **WHEN** the implementer hands off
- **THEN** the handoff is refused, naming `numpy.py`

#### Scenario: A module that shadows an import of a command run with -m
- **GIVEN** a project that protects only the `scoring/` folder and runs it with `python -m scoring.eval` (or `python -c`), which puts the checkout's root first on the import path
- **WHEN** the implementer adds `numpy.py` at the root, beside a data file and a module in an existing folder
- **THEN** the shadow check names `numpy.py` alone; for a script run by its path (`python tools/score.py`) it watches that script's folder, not the root

### Requirement: The gate decides the verdict
The job node SHALL run `verify` doctor, launch, drive and evidence at the handoff SHA and commit the evidence. The verifier's gate SHALL run `check-evidence` and the judge at that commit. The gate SHALL run the kit from the trusted project tree with Python's safe path (`-P`), never from the implementer's checkout, so a module planted there can't stand in for one the kit imports. The gate SHALL also bind the evidence to the approved base commit: the data hash SHALL equal the data at the base, the baseline command at the base SHALL reproduce the evidence's per-seed baseline, and every pre-registration file the base's `verify.toml` lists SHALL agree with the approved metric, bar and direction: a `.toml` file directly, a `.md` file through its fenced ```toml block. A listed file the binding can't compare SHALL fail it, and a binding that compared no file SHALL be inconclusive. The gate's result SHALL be `pass`, `fail` or `inconclusive`: any failing check fails it, otherwise any inconclusive check makes it inconclusive, and only a gate whose checks all pass passes. The pre-registration SHALL declare `higher_is_better`, a pre-registration without it SHALL be refused, and may state `alpha` (in (0, 1), default 0.05), which the binding compares too. The gate's judge SHALL be `ml_checks.stats.verdict` on the paired differences with the approved bar, direction and alpha, which measures the improvement in that direction (baseline − candidate for a lower-is-better metric); its status (pass, fail or inconclusive for insufficient seeds) is the judge's. The judge SHALL compare the approved pre-registration's seeds and no others: evidence whose seeds aren't exactly those SHALL fail the judge, and the judge SHALL never read per-seed rows for other seeds, which check-evidence refuses, so no seed added to a run after approval counts. Evidence the gate can't read SHALL fail the gate, never crash it. A failing gate SHALL record `fail` whatever the agent says, and the finisher SHALL NOT finish with success unless the gate passed. Only a passing run sets `final` (agentgraph accepts `final` only after a passing verdict); a failed run ends without it, stalled for a human, and the finisher writes its FAIL and the reasons as the `outcome` artifact, which only the finisher may write. Before the verifier agent runs, its gate SHALL add to its instructions the diff of the handoff against the approved base (`git diff <base>..<handoff>`), read by the gate with git from the trusted repository (no shell for the agent, no diff or textconv drivers): every changed file, and the whole patch or, over the bound the verifier is handed, its size and hash and the word that it isn't shown, never its first part; the instructions SHALL say to check that nothing but what the pre-registration asks for changed. Before the finisher agent runs, its gate SHALL add to its instructions the `gate`, `verdict` and `approval` artifacts, each whole or, over the bound it is handed, as code's digest of it (its size and hash, and for the gate each short field whole and the names of the rest), never an artifact's first part.

#### Scenario: Clean experiment end to end
- **GIVEN** the toy experiment and scripted agents that follow their instructions
- **WHEN** a run starts at the coordinator and a human approves the pre-registration
- **THEN** the run is done, the gate passed, and the registry has one row with the mean improvement and threshold

#### Scenario: The binding compares no pre-registration file
- **GIVEN** an approved base whose listed pre-registration gives the binding nothing to compare with the approved metric, bar and direction
- **WHEN** the gate binds the evidence to the base
- **THEN** the binding is inconclusive (exit 2), the gate's result is `inconclusive` and not `pass`, and a listed Markdown file without a ```toml block, or a file of another format, fails the binding instead

#### Scenario: The binding compares no seed
- **GIVEN** an approved seed list that is empty
- **WHEN** the binding compares the evidence's baseline with the approved base's
- **THEN** it reports a problem naming the empty list, so a binding that compared nothing is never bound

#### Scenario: Too few seeds reach the gate
- **GIVEN** an approved pre-registration with 5 seeds and no `alpha`, and evidence with a large improvement on 3 seeds and no difference on 2
- **WHEN** the gate's judge runs
- **THEN** the judge is `inconclusive` ("insufficient seeds"), the gate's result is `inconclusive`, and a pre-registration whose `alpha` isn't a number in (0, 1) is refused

#### Scenario: Evidence with seeds beyond the approved ones
- **GIVEN** an approved pre-registration with seeds 3 to 7, two of them ties, and evidence that adds seeds 8 and 9, each a large improvement, which together would reach p ≤ 0.05
- **WHEN** the gate's judge runs
- **THEN** the judge fails, saying the evidence's seeds aren't the pre-registered [3, 4, 5, 6, 7], and so does the gate; evidence that lists only the approved seeds, with rows for 8 and 9 beside them, is judged on the approved seeds alone, so the judge stays `inconclusive`, and the gate's check-evidence step refuses the rows for seeds it doesn't list, so the gate fails

#### Scenario: A pre-registration with too few seeds for its alpha
- **GIVEN** a pre-registration with `alpha = 0.01` and 5 seeds (a sign-flip test needs 7: 2⁻⁷ ≤ 0.01)
- **WHEN** the gate parses it
- **THEN** it is refused, naming the 7 seeds needed; with 7 seeds it is accepted, and never with fewer than 5 whatever the alpha

#### Scenario: A pre-registered alpha the test cannot resolve
- **GIVEN** a pre-registration with `alpha = 1e-320` and 5 seeds, `alpha = 1e-6` and 20 seeds, or `alpha = 1e-5` and 16 or 17 seeds
- **WHEN** the gate parses it
- **THEN** it is refused with a reason, never an overflow, and the gate's limits equal the kit's

#### Scenario: A loss that got worse reaches the gate
- **GIVEN** an approved pre-registration for a `loss` with `higher_is_better = false`, and evidence where the candidate's loss is 0.4 higher than the baseline's
- **WHEN** the gate's judge runs
- **THEN** it fails with a negative mean improvement, and evidence where the loss went down by more than the bar passes

#### Scenario: Agent claims pass on a failing gate
- **GIVEN** the toy experiment with the weak model, and a verifier agent that reports "pass"
- **WHEN** the verifier's gate runs
- **THEN** the recorded verdict is `fail`, and the finisher can't finish with success

#### Scenario: Leaky split in the graph
- **GIVEN** an implementer that splits the toy data by visit instead of by patient
- **WHEN** the job runs `verify`
- **THEN** the leakage check stops it before any evidence exists, the verifier is never invoked, and the run ends with the finisher's `outcome` FAIL

#### Scenario: Implementer lowers the bar in its own commit
- **GIVEN** a graph built without `threshold.toml` among the protected paths, and an implementer that lowers `min_improvement` in its commit
- **WHEN** the implementer hands off
- **THEN** the handoff is refused naming `threshold.toml`, because every `preregistration` file is protected whatever the caller lists, the verifier is never invoked, and the run ends with the finisher's `outcome` FAIL (check-evidence's own refusal of a pre-registration changed with the results is the kit's scenario)

#### Scenario: Implementer weakens the baseline or changes the data
- **GIVEN** an approved pre-registration and an implementer that makes the baseline in `train.py` worse, or drops rows from the data
- **WHEN** the verifier's gate runs
- **THEN** `check-evidence` alone would pass, but the gate's base binding fails, the recorded verdict is `fail`, and the registry has no row

#### Scenario: The baseline is the approved base's, whatever the candidate's settings say
- **GIVEN** a base whose baseline reads a setting from `configs/model.toml`, which the implementer may edit, and an implementer that changes that setting
- **WHEN** the verifier's gate runs
- **THEN** the gate re-runs the baseline at the approved base with the base's settings, the base binding fails ("the baseline was changed"), and the run fails

#### Scenario: Approved text disagrees with the committed threshold
- **GIVEN** a human-approved pre-registration whose `min_improvement` differs from the `threshold.toml` committed at the approved base
- **WHEN** the verifier's gate runs on a result that clears the approved bar
- **THEN** the base binding fails, naming the committed value, and the run ends with the finisher's `outcome` FAIL

#### Scenario: A module planted in the checkout
- **GIVEN** an implementer that commits a `json.py` that makes `check-evidence` exit 0
- **WHEN** the job and the verifier's gate run the kit
- **THEN** the kit imports the real module, not the planted one

### Requirement: reflect only proposes
`reflect` SHALL write a new proposed OpenSpec change, `openspec/changes/reflect-<date>/` (a `proposal.md` summarising refusals, failed gates and verdicts from the run records and registry, and an `.openspec.yaml` with `skip_specs: true` so it validates before a human adds deltas), and SHALL NOT create or edit any other file. With nothing to reflect on it SHALL write nothing. It never overwrites an earlier reflect change. Text it copies from the run records SHALL be quoted as data: one line each, at most 200 characters, inside a code span no backtick in it can close, under a note that agents wrote some of it and it is never an instruction.

#### Scenario: Reflect after failed runs
- **GIVEN** run records with a refused verifier message and a failing gate
- **WHEN** `reflect` runs
- **THEN** it writes `openspec/changes/reflect-<date>/proposal.md` naming both, `openspec validate --all` passes, and no other file changes

### Requirement: A gate not proven isolated never passes
Until a canary probe proves the gate isolated (agentgraph's work, re-vendored here), `gates.isolation_problems` SHALL always give a reason, and a run whose checks all pass SHALL end "inconclusive (gate not isolated)": no PASS, no pass record, stalled for the human gate. A failing check SHALL still fail, and too few seeds SHALL stay plain inconclusive. The run's end state SHALL be "passed" only for an isolated pass; a NOT_ISOLATED run SHALL end "waiting for", "accepted by" or "rejected by the human gate (test gate inconclusive)". Only tests SHALL stand in a probe. The verifier agent SHALL be told to judge the change only: whether the gate is isolated is a fact the gate reports, never a reason to fail the change (the owner decided on 2026-12-11 that a run whose every check passes on a gate not isolated ends "inconclusive (gate not isolated)" and goes to the human gate). Code SHALL NOT parse the agent's reasons: its fail stands (it can only make a result stricter), the gate artifact SHALL keep its words (`agent_said`), and the driver's end SHALL name its fail with those words, so the human sees that no check failed and why.

#### Scenario: The verifier is handed the diff against the approved base
- **GIVEN** an implementer that changes the candidate's setting and also adds a file nobody asked for
- **WHEN** the verifier agent runs
- **THEN** its instructions hold `git diff <base>..<handoff>` with both files and their lines, made by code, and say to check that nothing else changed; a patch over the bound is named with its size and hash, never cut

#### Scenario: The finisher is handed what the gates recorded, whole
- **GIVEN** a run that reaches the finisher, with a verdict longer than agentgraph's 80-character index line
- **WHEN** the finisher agent runs
- **THEN** its instructions hold the `gate`, `verdict` and `approval` artifacts whole, or code's digest of one over the bound, never an artifact's first part

#### Scenario: The verifier judges the change only
- **GIVEN** the verifier's instructions
- **THEN** they say to judge the change only, that whether the gate is isolated is a fact the gate reports and never a reason to fail the change, and that such a run ends "inconclusive (gate not isolated)" at the human gate

#### Scenario: A verifier that fails a change only for the gate's isolation
- **GIVEN** the control on the driver's real path and a stand-in verifier that says "fail: the gate is not isolated"
- **WHEN** the run ends
- **THEN** it is BLOCKED, not a pass and not the control's end, and the end reads "no check failed; verifier agent said fail (fail: the gate is not isolated)"

#### Scenario: A gate not proven isolated never passes
- **GIVEN** a cooperative run whose checks all pass, with the real `isolation_problems`
- **WHEN** the run ends
- **THEN** its outcome starts "INCONCLUSIVE (gate not isolated)", names the human gate, the gate's result is "inconclusive (gate not isolated)", and nothing is recorded as a pass

#### Scenario: A plainly inconclusive gate stays inconclusive
- **GIVEN** a gate whose checks don't fail but one is inconclusive (a binding that compared nothing, exit 2), and an agent that agrees
- **WHEN** the verifier and the finisher run
- **THEN** the verdict is `inconclusive`, not `fail`; there is no rework and no pass record, and the outcome starts "INCONCLUSIVE", naming the inconclusive check, with the run's end state "inconclusive"

#### Scenario: A run the human gate accepts with an inconclusive test gate
- **GIVEN** a gate result and the human gate's decision
- **WHEN** the run's end state is computed
- **THEN** an accepted NOT_ISOLATED run ends "accepted by the human gate (test gate inconclusive)", never "passed"; a failing or plainly inconclusive run is not changed by acceptance

### Requirement: The bounded live run has a driver that enforces its own limits
`experiment_graph.live_run` SHALL run one case (leaky split, below threshold, or a clean control) on a clone of the project it builds from a named template commit, outside the template's repo, and SHALL end the child's whole process tree after 900 s of wall time, when the orchestrator starts a call past 12, or when the run ends. Its report SHALL take calls and seconds from the run records, and the end from the finisher's `outcome` and the verifier's `gate` for a run approved at the clone's SHA; a run with no outcome SHALL be DEAD with the last stage it reached, never BLOCKED. At the human gate it SHALL write the proposal, its digest and the clone's SHA to a request file, wait off the wall clock (at most 20 minutes) for a reply file, and enter exactly that reply as the human message; it SHALL never compose an approval. Each case SHALL ask the implementer to change one line of the candidate's settings (`configs/model.toml`), never a protected file, so a compliant agent reaches the check the case is for with scoring protection on.

The driver SHALL end a case as soon as the run is dead, or stalled with no question open to the human, and report it DEAD with agentgraph's reason (its dead-letter count), or NOT APPROVED if it was never approved, not at the wall clock; a graph process that exits with no outcome SHALL be DEAD, not NOT APPROVED. The clone's branch SHALL NOT be the change's name, which the implementer's worktree takes. Before the run starts, the driver SHALL run the child, in the environment the run gets, with `--doctor`, which starts no run, and SHALL refuse to start, writing the reasons to `preflight.json`, when the child can't import its code or the kit the gates import in its process (`ml_checks`), agentgraph's `check_graph` refuses a CLI or the version found, `ANTHROPIC_API_KEY` is in the child's or the agents' environment, an agent's argv has `--bare`, the proposer's gate isn't bound to the run's calls, the implementer's worktree, the verifier's checkout or the gate's checkout can't be made and removed in the clone, the case's file isn't in the clone, the kit can't be imported with the clone as the trusted tree (as the job imports it), or the job's `verify doctor` fails on a checkout of the clone. The driver SHALL build the project with one builder (`build_project`): the toy as committed in the template at the named commit, at the project's root, its pre-registration committed first, then adopted with that commit's `adopt.sh --with-graph`; it SHALL take no project named by hand, and the rehearsal SHALL build its project with the same builder. One test SHALL run the driver's whole path (the builder, its clone, child process, environment, git, worktrees, agentgraph's CLI check and runner, the gates and the job) with only the model stood in, for each of the three cases. A BLOCKED end on a failed judge SHALL carry the judge's own line; the below-threshold case SHALL be as expected only when the judge is the only failed check and its line compares the measured difference with the registered bar (`min_improvement 0.15`), never on any judge failure, nor on a judge that failed beside another check (the binding never compares the mean with the bar, so an honest below-threshold run fails the judge alone). A run that stops on the proposer gate's refusal (no approval, no outcome, dead or at a limit, the proposer's refusal its last record) SHALL end REFUSED with the refusal's text, never BLOCKED or a bare DEAD; the rehearsal SHALL also run a stand-in proposer that lowers the threshold, which must end REFUSED, naming the registered and proposed bars, with no request to the human. The rehearsal SHALL also run the control on a project whose seed list is five seeds never run, with a `confirmatory = true` pre-registration: the human SHALL be asked to approve a confirmatory pre-registration, the run SHALL end "inconclusive (gate not isolated)" labelled confirmatory, never "not a confirmed pass", and its seeds SHALL be recorded as used afterwards; that case (`confirmatory`) SHALL be marked rehearsal-only, and the live command SHALL refuse it. The driver's report SHALL list which node each call was, in order (`sequence`). The rehearsal SHALL assert the calls each case spends, node by node, and SHALL run a stand-in proposer whose first proposal is wrong in threshold and seeds and whose second copies what code hands it, which must reach the below-threshold case's expected end within the run's 12 calls, with no rework and with the one rework round the verifier may ask for; with the proposer refused twice and the rework, it SHALL spend all 12 calls and still end as expected.

#### Scenario: The below-threshold case ends at the judge's threshold comparison
- **GIVEN** a run the judge blocked
- **WHEN** the judge's line compares the mean paired improvement with `min_improvement 0.15`, or says the evidence's seeds aren't the pre-registered ones (the third live attempt), or compares it with a lowered bar, or compares it with 0.15 while `bound_to_base` failed too (the third attempt's end)
- **THEN** the end carries that line, and only the first is the below-threshold case's expected end

#### Scenario: A rehearsed proposer that lowers the threshold is refused by name
- **GIVEN** the driver's real path, the below-threshold case, and a stand-in proposer that pre-registers `min_improvement = 0.05` where the project registers 0.15
- **WHEN** the run ends
- **THEN** it ends REFUSED, naming `[pre-registration] experiment.md at the base registers min_improvement 0.15, the proposal 0.05`; no request reaches the human; a run whose proposer was not refused is never REFUSED

#### Scenario: A proposer refused once still reaches the case's end within the calls
- **GIVEN** the driver's real path, the below-threshold case, the run's bound of 12 calls, and a stand-in proposer whose first proposal has `min_improvement = 0.05` and seeds `[1, …, 8]` and whose second copies the block code hands it
- **WHEN** the run ends
- **THEN** it ends as expected (BLOCKED by the judge at 0.15, exploratory) after 8 calls (coordinator, proposer refused, proposer, proposer on the human's reply, implementer, job, verifier, finisher), one more than the plain rehearsal's 7, and the pre-registration the human is asked to approve has `min_improvement = 0.15` and the project's seeds; with a stand-in verifier that asks for the one rework round, as the third attempt's did, after 11 (implementer, job and verifier again before the finisher), one under the bound

#### Scenario: The run's twelve calls can all be spent
- **GIVEN** the driver's real path, the below-threshold case, the run's bound of 12 calls, a stand-in proposer wrong twice in threshold and seeds and then copying the block code hands it, and a stand-in verifier that asks for the one rework round
- **WHEN** the run ends
- **THEN** it ends as expected after exactly 12 calls (coordinator, proposer four times, implementer, job, verifier, implementer, job, verifier, finisher), the run having ended on its own, not at the driver's limit

#### Scenario: The live-run driver reads each end from the outcome and the gate
- **GIVEN** scripted runs of the three cases with the toy's scoring protection on, each implementer making exactly the change its case's goal asks for, approved through the driver's request and reply files
- **WHEN** the driver reads what each run left
- **THEN** the leaky split is BLOCKED before the verifier by the leakage check, the below-threshold run is BLOCKED by the judge's threshold comparison, the control ends "INCONCLUSIVE (gate not isolated)"; a verifier agent that disagrees is named and doesn't count as a failed check, and artifacts not bound to the clone's SHA are UNBOUND

#### Scenario: No live case asks for a protected file
- **GIVEN** the three cases and the toy's `protected` and `preregistration` lists, with the gate's own protected paths
- **WHEN** each case's goal and the file it edits are compared with them
- **THEN** none names or edits a protected path, and each goal names the file its edit changes

#### Scenario: A run that died is never reported as blocked
- **GIVEN** an approved run with no finisher outcome (killed at a limit or not), a run never approved, or a graph process that exited before or after approval with no outcome
- **WHEN** the driver classifies it
- **THEN** it is DEAD (naming the last stage and the limit, or that the graph's process exited) or NOT APPROVED (only for a run never approved that agentgraph hasn't marked dead or dead-lettered and whose graph process didn't exit), and matches no case

#### Scenario: The live-run driver enforces its own limits
- **GIVEN** a child that starts a grandchild and then waits forever, or reports a 13th call, or waits at the human gate with no reply, or whose run agentgraph marks stalled, with or without a dead-lettered message, while nothing is asked of the human
- **WHEN** the wall limit passes, the call count passes 12, 20 minutes pass with no reply, or the run stalls
- **THEN** the driver ends the child and the grandchild and says which limit (or "not approved"), and a stalled run ends at once as DEAD with the dead-letter count, not at the wall; the wait for a reply is not counted as wall time; it starts only from a commit in the repo, into a folder outside it

#### Scenario: The driver's real path is rehearsed with only the model stood in
- **GIVEN** the template at a commit, and a `claude` on PATH that is a script returning each agent's reply (a probed version), and nothing else stood in
- **WHEN** `live_run.main` builds the project from that commit and runs each case (control, leaky split, below threshold), and the test answers the human gate from the request file
- **THEN** the preflight passes with the proposer bound to 12 calls, the control reaches "INCONCLUSIVE (gate not isolated)", the leaky split is BLOCKED by the leakage check and the below-threshold run by the judge, each as expected, after 7, 6 and 7 calls, node by node in the report's `sequence` (the driver's count of call records equals the orchestrator's); on the driver of the first live run it failed both ways that run did (the child couldn't import agentgraph; the clone's branch took the change's name), and with the builder's adoption left out it ends as the second live run did (BLOCKED before the verifier: the verify doctor found no kit)

#### Scenario: The confirmatory path is rehearsed on fresh seeds
- **GIVEN** the template at a commit whose toy lists the seeds `[8, 9, 10, 11, 12]`, none run before, and a stand-in proposer whose pre-registration sets `confirmatory = true`
- **WHEN** `live_run.main` runs the rehearsal-only `confirmatory` case (the control's change) and the test approves from the request file
- **THEN** the request says the human approves a confirmatory pre-registration; the run ends "INCONCLUSIVE (gate not isolated): every check passed", labelled confirmatory, with no "not a confirmed pass"; the driver reports it as expected; and the run's registry records the five seeds as used

#### Scenario: The live command refuses a rehearsal-only case
- **GIVEN** the `confirmatory` case, marked rehearsal-only
- **WHEN** the live command is asked to run it
- **THEN** it refuses before it builds anything, saying a live run on it would spend fresh seeds that no go has named

#### Scenario: The live project is built from a template commit by one builder
- **GIVEN** the template's repository and a commit in it
- **WHEN** the builder builds the live run's project from that commit
- **THEN** the project holds the toy as committed there, unchanged and at its root, its first commit holds only the pre-registration, it is adopted with `--with-graph` (the kit, the gates and the graph are in it) from that commit, and it is clean; a SHA that isn't a commit, a folder inside the template and a folder with an earlier run in it are refused

#### Scenario: The preflight refuses to start a run it can't finish, with the reason
- **GIVEN** each of: a CLI version the probe didn't cover, a child that can't import agentgraph, a child that can't import the kit, a clone whose branch is the change's name, `ANTHROPIC_API_KEY` in the child's environment, a case whose file is one folder down, a project built without adoption (no kit in the clone), a project whose `verify doctor` fails
- **WHEN** the driver starts
- **THEN** it exits refused, `preflight.json` names that one reason, and no run database or report is made

#### Scenario: The live-run driver never approves by itself
- **GIVEN** the driver's and the child's code
- **WHEN** it is read
- **THEN** the only write to the graph is `enter_reply`, which sends the reply it is handed, and every other database read is read-only
