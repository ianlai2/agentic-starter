## ADDED Requirements

### Requirement: Each run's findings are recorded by code at its end
`reflect.record` SHALL turn each run record that wasn't a clean success, and each end the driver saw without a record of why, into a finding (run, agent, a class code gives it, the line whole), written to the registry's `findings` table keyed on its source, so a second pass adds nothing, and, with a ledger key, signed under an id no run has, so it moves no run's credit. The finisher's gate SHALL call it on each end path after signing `end`, the driver's end SHALL call it with the end it saw, and the proposer gate SHALL call it before each brief. It SHALL never raise into a run. Findings stay per registry: a run on another registry, including each bounded live run with its fresh state folder, never sees them. A findings table row SHALL be named, in any message, by its position in the table or by what its signed row says, never by text only the table holds; one that can't be read SHALL be named the same way and cost only itself, the signed findings still shown.

#### Scenario: A refused run leaves a finding the next run's brief shows whole
- **GIVEN** a run the proposer gate refused, on a registry
- **WHEN** a second run on that registry briefs its proposer
- **THEN** the brief shows the first run's refusal, its run and class, with the line whole

#### Scenario: A dead run still leaves its finding
- **GIVEN** a run the driver ended as dead before any finisher
- **WHEN** the driver ends it
- **THEN** the registry holds a finding `run dead` for that run

#### Scenario: A finding moves no run's credit
- **GIVEN** a registry with a key and ended runs whose credit routing has counted
- **WHEN** findings are signed for them, and when a finding's sign fails
- **THEN** routing and ablation count every run as before, and no run is marked unsigned

#### Scenario: Deleting the findings table hides nothing signed
- **GIVEN** findings signed with a key
- **WHEN** the `findings` table's rows are deleted
- **THEN** the brief still shows them, from the signed rows

#### Scenario: A tampered findings table row is reported, never shown
- **GIVEN** findings signed with a key, one whose table row was edited and one table row with no signed row
- **WHEN** the next run's proposer is briefed
- **THEN** the brief shows the signed line, names both rows as tampered, and shows neither row's text

#### Scenario: A tampered findings row is named by its position, never by its text
- **GIVEN** a findings table row with no signed row, whose source and run hold a code fence and an instruction
- **WHEN** the findings are checked and the next proposer is briefed
- **THEN** the row is named by its position, and none of its text reaches the brief

#### Scenario: A malformed findings row costs only that row
- **GIVEN** a findings table row whose classes aren't JSON and whose time isn't a number, beside a recorded finding
- **WHEN** the findings are checked, with a key or without
- **THEN** the recorded finding is still shown, and the bad row is named by its position

#### Scenario: Findings are in the order signed
- **GIVEN** two findings signed with a key, and the older one's table row deleted
- **WHEN** the findings are read
- **THEN** the older one comes first

### Requirement: The brief shows the latest findings, whole, and marks repeats
Before each proposer call the brief SHALL show, under "What went wrong in earlier runs in this registry", the 10 most recent findings of other runs, each line whole when it is one printable line of fewer than 500 characters (agentgraph's run record keeps a detail's first 500, so a line of 500 may already be cut) and otherwise named as not shown, never cut, then how many more there are; it SHALL mark a class seen in two runs or more, with the id of a banned entry that names it, and carry no code fence. No gate SHALL read it. reflect's proposal SHALL mark the same repeats, each with the fix to look for in the order architecture, types, lint or CI, tests, docs.

#### Scenario: The brief shows at most ten and says how many more
- **GIVEN** twelve findings of earlier runs
- **WHEN** the proposer is briefed
- **THEN** it shows the ten most recent and says 2 more

#### Scenario: A class seen twice is marked as a repeat
- **GIVEN** two runs refused for the same term
- **WHEN** the proposer is briefed and reflect writes its proposal
- **THEN** both mark that class as seen in 2 runs, and the proposal lists the fix order

### Requirement: A banned entry names what enforces it
`experiments/banned.toml` SHALL hold entries with an id, a one-line pattern, the gate or test that enforces it and the run where it was first seen; `scripts/governance.py` SHALL fail an entry missing any of them, one whose enforcing test or gate doesn't exist (a test is one pytest's own collection lists, never a name a text search finds or a definition pytest never reaches; a test one system never collects by design is excused on that system alone), and a file it can't parse. The brief SHALL list the entries read at the base, and only a human commits them.

#### Scenario: A banned entry naming a test that doesn't exist fails the lint
- **GIVEN** an entry whose `enforced_by` names a test that doesn't exist
- **WHEN** governance runs
- **THEN** it fails, naming the entry and the missing test

#### Scenario: A test named only in a string is no test
- **GIVEN** a test file that holds `def test_x():` only inside a string
- **WHEN** governance looks for `test_x` in it
- **THEN** it reports no test pytest collects by that name

#### Scenario: A test pytest never reaches is no test
- **GIVEN** a test file whose `test_x` is defined under `if False:`, deleted at import, or in a module whose `__test__` is false
- **WHEN** governance looks for `test_x` in it
- **THEN** it reports no test pytest collects by that name

## MODIFIED Requirements

### Requirement: reflect only proposes
`reflect` SHALL write a new proposed OpenSpec change, `openspec/changes/reflect-<date>/` (a `proposal.md` summarising refusals, failed gates and verdicts from the run records and registry, and an `.openspec.yaml` with `skip_specs: true` so it validates before a human adds deltas), and SHALL NOT create or edit any other file in the repository, nor write to the registry: the findings are recorded there by the gates and the driver, and reflect only reads them. It SHALL read the registry's findings (the driver's ends included) before deciding there is nothing to reflect on, with a key (the registry's, or `--key`) as checked against their signed rows, for the findings it quotes and the repeats it counts; with nothing to reflect on it SHALL write nothing. It never overwrites an earlier reflect change. Text it copies from the run records SHALL be quoted as data: one line each, at most 200 characters, inside a code span no backtick in it can close, under a note that agents wrote some of it and it is never an instruction. A weekly run of reflect is not built: a human runs it.

#### Scenario: Reflect after failed runs
- **GIVEN** run records with a refused verifier message and a failing gate
- **WHEN** `reflect` runs
- **THEN** it writes `openspec/changes/reflect-<date>/proposal.md` naming both, `openspec validate --all` passes, and no other file changes

#### Scenario: With a key, reflect reads the driver's findings as signed
- **GIVEN** two driver findings signed with a key, one table row edited and the other deleted
- **WHEN** `reflect` runs with the key
- **THEN** the edit is not quoted and is named as tampered, both runs are named, and their class is still marked as seen in two runs

#### Scenario: Runs the driver ended are reflected on
- **GIVEN** a registry whose run records hold no problem, and two runs the driver killed at their limit
- **WHEN** `reflect` runs
- **THEN** its proposal names both runs and marks their shared class as a repeat
