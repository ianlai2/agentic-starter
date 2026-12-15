# agent-governance Specification

## Purpose

How agent mistakes are recorded and turned into durable deterministic checks, and how reviews stay independent of the model that wrote the code.

## Requirements

### Requirement: Rule to enforcement table is accurate
AGENTS.md SHALL contain a rule → enforcement table with the columns Rule, Class, Layer, Enforced by and Proven by, and CI SHALL fail if any `Enforced by` path does not exist or any `Proven by` test cannot be found.

#### Scenario: Dangling enforcement reference
- **GIVEN** a table row whose `Enforced by` path was deleted
- **WHEN** CI runs
- **THEN** the governance test fails and names the row and the missing path

### Requirement: Repeated corrections become checks
Corrections SHALL be logged in each change's `notes.md` under `## Corrections` as `- [class] what happened → fix`, and CI SHALL fail when any class appears two or more times across active and archived changes without a row for that class in the enforcement table.

#### Scenario: Second occurrence without a check
- **GIVEN** two corrections tagged `[leakage]` in different changes and no `leakage` row in the table
- **WHEN** CI runs
- **THEN** the governance test fails with a message telling the agent to add a check for `leakage` and a table row

#### Scenario: First occurrence is allowed
- **GIVEN** one correction tagged `[shape]` and no `shape` row
- **WHEN** CI runs
- **THEN** the governance test passes

### Requirement: Every spec scenario names its test
Each scenario in `openspec/specs/` and in the spec deltas of a change whose tasks are all ticked SHALL be named by at least one test marker (`@pytest.mark.scenario("<name>")` under `tests/`, or `# scenario: <name>` in a CI workflow), and CI SHALL fail on a scenario with no marker or a marker that names no scenario.

#### Scenario: Scenario with no test
- **GIVEN** a finished change whose spec has the scenario "Evidence at a later commit" and no test marked with it
- **WHEN** CI runs
- **THEN** governance fails, names the scenario and shows the marker to add

### Requirement: Correction classes come from a fixed list
Every correction class SHALL appear in `scripts/correction-classes.txt`, and CI SHALL fail on an unknown class with a message telling the agent to reuse an existing class or add the new one to that file.

#### Scenario: Unknown class
- **GIVEN** a correction tagged `[leak]` when the list has `leakage` but not `leak`
- **WHEN** CI runs
- **THEN** the governance test fails and says to reuse an existing class or add `leak` to `scripts/correction-classes.txt`

### Requirement: Proof verification
AGENTS.md SHALL require that a change's correctness claims are machine-checked proofs, judged by `scripts/check_proofs.py` and never by an agent (docs/proof-verification-spec.md): TLA+ for protocols, state machines and agent communication, Dafny for core logic that ships, Lean 4 with Mathlib for math and statistics claims, each property listed in `proofs/PROPERTIES.md`. The verdict SHALL be proved only when every checker with files exits 0 (a needed checker that is missing fails), no escape hatch is found outside comments and strings, TLC finished, PROPERTIES.md and the files map both ways, each TLA+ invariant has a seeded bug TLC rejects, and every statement changed since the base has the owner's accept of its fingerprint under `## Spec review`; it SHALL be unreviewed when only an accept is missing, and failed otherwise. Tests and CI SHALL stay green beside it. A cross-vendor review MAY run and SHALL be advisory only. The PR template SHALL hold `## Proof verdict` (verdict, checker versions, head SHA) and `## Spec review` (statements changed, the owner's Accepted line).

#### Scenario: PR template asks for the proof verdict and spec review
- **WHEN** a pull request is opened
- **THEN** the PR template has `## Proof verdict` with fields for the verdict, the checker versions and the head SHA, and `## Spec review` with the statements changed and an Accepted line, and no reviewer vendor, PASS/FAIL verdict or checklist

#### Scenario: Rule 1: every checker with files exits 0, and a missing one fails
- **GIVEN** a project whose `lake build`, `dafny verify` or TLC fails, whose Dafny run reports an error, or where lake, dafny or java is not installed
- **WHEN** `check_proofs` runs
- **THEN** the verdict is failed, naming the checker, or "missing tool" with the tool's name

#### Scenario: Rule 2: no escape hatch, outside comments and strings
- **GIVEN** a proof with Lean `sorry`, `admit`, `native_decide` or an axiom not in the allowlist, a build that reports "declaration uses 'sorry'" or `#print axioms` naming `sorryAx`, a Dafny `assume`, `{:axiom}`, `{:verify false}`, `{:extern}` or body-less lemma, or a TLA+ property its `.cfg` doesn't check
- **WHEN** `check_proofs` runs, its checkers all saying yes
- **THEN** the verdict is failed, naming the hatch and where; the same words in a comment or a string, and an allowlisted axiom, pass

#### Scenario: Rule 3: TLC stopped at a limit or the time limit is a FAIL
- **GIVEN** a TLC run stopped at `--tlc-timeout`, or out of memory
- **WHEN** `check_proofs` runs
- **THEN** the verdict is failed under rule 3: an unfinished search proves nothing

#### Scenario: Rule 4: PROPERTIES.md and the proof files map both ways
- **GIVEN** a row naming a file, code or test that doesn't exist, an id comment with no row, an id on two rows or two statements, a proof file with no property, or an id comment not on the line before a statement
- **WHEN** `check_proofs` runs
- **THEN** the verdict is failed, naming each; and a repository with no proofs at all is failed, never proved

#### Scenario: Rule 5: a changed statement needs the owner's accept of its fingerprint
- **GIVEN** a statement, a definition it uses, a PROPERTIES.md row or the axiom allowlist changed since the base
- **WHEN** `check_proofs --base <base> --pr-body <body>` runs
- **THEN** the verdict is unreviewed until `## Spec review` holds `- Accepted: <id> <fingerprint>` with the statement's current fingerprint; an accept outside that section or of an older fingerprint counts for nothing, and a new proof of the same statement changes no fingerprint

#### Scenario: Each TLA+ invariant has a seeded bug TLC rejects
- **GIVEN** an invariant with no bug spec in `proofs/tla/bugs/`, a bug spec TLC accepts, or one TLC rejects for another reason
- **WHEN** `check_proofs` runs
- **THEN** the verdict is failed, naming the invariant or the bug spec

#### Scenario: Rule 6: the proofs are added to CI's gates, not put in their place
- **WHEN** CI's workflow is read
- **THEN** it has both the test jobs and a `proofs` job that runs `check_proofs` with lake, Dafny and tla2tools pinned by sha256, and a "yes" needs every job green

#### Scenario: The repository's proofs check with the pinned tools
- **WHEN** CI's `proofs` job runs at the head
- **THEN** `check_proofs` exits 0, and the table `tests/test_proof_models.py` reads is the one the Dafny model prints

### Requirement: Proof verification is global Claude Code behaviour
`global/` SHALL package proof verification for every repository a user works in: a CLAUDE.md section between `<!-- proof-verification:start -->` and `<!-- proof-verification:end -->` (state correctness claims as theorems or invariants, prove them, never weaken a statement to make a proof pass, not done until the checker passes with no escape hatch, ask the human to review statements), the `prove` skill, and the `proof-gate` Stop hook with its own copy of the checker. `global/install.sh` SHALL check everything before it writes, back up a file once before first changing it, merge the hook into `settings.json` with jq keeping every other hook, change nothing on a second run, and `--uninstall` SHALL remove only what it added. The hook SHALL pass a repository with no proofs, run the checker (the full check with `proofs/PROPERTIES.md`, `--any-layout` without) and exit 2 with the checker's last lines unless it passes, and report a missing tool, never pass it.

#### Scenario: Install merges the proof gate and keeps what was there
- **GIVEN** a HOME whose `~/.claude` has no files, or a `settings.json` with other hooks and a `CLAUDE.md` with the user's text
- **WHEN** `global/install.sh` runs
- **THEN** it installs the hook, the checker, the skill and the section, adds exactly one Stop entry, keeps every other hook, setting and line, and backs up each file it changed that existed

#### Scenario: A second install changes nothing
- **GIVEN** an installed HOME, or a `CLAUDE.md` with an older marked section
- **WHEN** `global/install.sh` runs again
- **THEN** no file changes and no backup is written, and an older section is replaced in place, the text around it kept

#### Scenario: Install refuses before writing anything
- **GIVEN** no jq, a `settings.json` that is not a JSON object with a list of Stop hooks, or a `CLAUDE.md` with broken markers
- **WHEN** `global/install.sh` runs
- **THEN** it exits non-zero, says why and that nothing was changed, and no file under HOME changed

#### Scenario: Uninstall removes only what install added
- **GIVEN** an installed HOME
- **WHEN** `global/install.sh --uninstall` runs
- **THEN** `settings.json` and `CLAUDE.md` are as they were before install, the installed files are gone, a file the user changed since is left and named, and `--dry-run` writes nothing

#### Scenario: The proof gate passes a repository with no proofs
- **GIVEN** a repository with no `proofs/`, lakefile, `.dfy`, or `.tla` with a `.cfg` (outside `.git`, `.lake`, `node_modules` and similar)
- **WHEN** the Stop hook runs
- **THEN** it exits 0 without running the checker

#### Scenario: The proof gate blocks until the checker passes
- **GIVEN** a repository with proofs, the hook started in a folder below its top
- **WHEN** the Stop hook runs
- **THEN** it runs the checker on the repository's top (the full check with `proofs/PROPERTIES.md`, `--any-layout` without), exits 0 when it passes, and otherwise exits 2 with the checker's last lines on stderr, also when Claude is stopping again

#### Scenario: A missing checker is reported, never passed
- **GIVEN** a repository with proofs and a checker, Python or the installed checker file missing
- **WHEN** the Stop hook runs
- **THEN** it exits 2 naming what is missing; when Claude stops again straight after and a missing tool is the only problem, it lets the turn end with a message to the user that the proofs were not checked

#### Scenario: The proof gate checks proofs kept outside proofs/
- **GIVEN** a repository without `proofs/PROPERTIES.md` holding a Lean project, Dafny files and a TLA+ spec with a `.cfg` in folders of its own
- **WHEN** `check_proofs.py --any-layout` runs
- **THEN** each checker runs on what was found and the Lean and Dafny files are scanned for escape hatches (pruned folders not read), a missing tool fails, and a pass says checked, never proved

### Requirement: Each CI shard runs its share and nothing narrows it
The test job SHALL choose each shard by `TEST_SHARD` alone; the CI check SHALL refuse a pytest step any of whose arguments is not one the allow-list (`PYTEST_ALLOWED`) names, in its allowed form: a path, a node id, a filter in any spelling (`-kgraph`, `-qx`, `--last-failed`), `-o` or `--override-ini`, `-p` and an option the list doesn't know are all refused, and the message names the allowed forms; a step or job that sets `PYTEST_ADDOPTS` or `PYTEST_PLUGINS` is refused too, since pytest reads arguments from them. A run of the mutant shards SHALL report each mutant's time and name the slowest in its output, so the time the longest jobs spend is seen where CI keeps it.

#### Scenario: A pytest step passes only the arguments the allow-list names
- **GIVEN** a pytest step that adds `-o addopts=--collect-only`, `--override-ini=addopts=-x`, `-kgraph`, an unknown long option or `-p myplugin`, and the workflow's own pytest steps (`-rs --durations=30`)
- **WHEN** the CI check reads the workflow
- **THEN** each of the first is refused, naming the argument and the allowed forms, and the workflow's own steps pass

#### Scenario: The mutant run reports each mutant's time and names the slowest
- **GIVEN** a test run that ran mutants (`tests/test_mutants.py::test_mutant_is_caught`) and other tests
- **WHEN** the run ends
- **THEN** its output names the slowest mutant first, with the number of mutants and their total time, then each mutant's time, slowest first, from pytest's own durations, set-up, call and tear-down together, with its call alone beside it; a run with no mutant prints none of it

### Requirement: A mutant counts as caught only when it proves something
A mutant in `tests/mutants.toml` SHALL count as caught only when its target test passes unchanged in the harness's copy, the mutated file still loads, and the target then fails by an assertion (or `pytest.fail`, or an exception its `expect` names), in a pytest session that ended normally (exit status 0 or 1, with the session-end status the probe recorded equal to the process's): a crash, a kill or a session that never finished counts for nothing, the unchanged run's included. Stated limit, by the owner's decision: the probe sees how the parent test failed, not why a child process it started exited, so a target that asserts on a child's exit code counts the child's failure whatever its cause.

#### Scenario: A session that did not end normally counts for nothing
- **GIVEN** a mutant whose target's run ends by the process exiting before pytest's session ends, with exit status 0 or 1
- **WHEN** the harness judges it
- **THEN** it is not counted as caught, and the reason says the run didn't end normally

### Requirement: A push is of a commit whose whole shards passed
The run before a push SHALL be `scripts/prepush.py run`, which runs every shard (`tests/shards.py`) from a depth-1 clone of the commit to be pushed (as CI checks out) and records the result against that commit id; it is green only when every shard exits 0 and their passed counts add up to the suite collected in that clone. The pre-push hook that `scripts/prepush.py install` writes, opt-in and installed by nothing else, SHALL refuse a push of a commit with no green record, naming the command that makes one. A hook can be skipped (`--no-verify`, a clone without it) and its record is a local file: CI on both systems remains the check that counts.

#### Scenario: A commit that fails only in its whole shard is refused at push
- **GIVEN** a commit with a test that passes alone and fails in its whole shard, and the hook installed
- **WHEN** the run before a push records it and the commit is pushed
- **THEN** the record is not green and names the shard, and the push is refused with the command that makes a record; once a fixed commit's record is green, its push goes through

### Requirement: The PR body check holds the merge line
The PR-body workflow SHALL fail a body whose `## Proof verdict` lacks the verdict, the checker versions or the head SHA, or whose `## Spec review` lacks the statements changed or the Accepted line, and SHALL read each whole, never by a prefix or a substring: a verdict SHALL be proved, failed or unreviewed alone, each checker SHALL be named with its version, the head SHALL be the full SHA alone, the statements changed SHALL be ids or none, the status line SHALL be the not-isolated one whole, a run SHALL count as CI's only at the workflow's own path, and a test job only by its whole name. A body that says proved SHALL hold an accept with a fingerprint for each changed statement. While the test gate is not isolated the only allowed status SHALL be "Ready to merge: no (test gate not isolated)", and "Ready to merge: yes" SHALL be refused whatever CI says. Once it is isolated, "yes" SHALL need a proved verdict at the head and a run of the CI workflow at the head, on attempt 1, in which every job ran and succeeded; a skipped job SHALL count as not run, and a run green only on a re-run SHALL never count. The workflow SHALL also fail when the PR's added lines (vendored code aside) or its body carry a local home-directory path, an email address outside the reserved example and no-reply domains, or a phrase saying whose machine something ran on (the list is in `scripts/public_text.py`).

#### Scenario: A proof verdict, checker, head or status counts only when exact
- **GIVEN** a proof verdict reading "proved, mostly" or "Proved?", a checker named without a version, a head SHA inside a sentence, changed statements in words, or a status line with words after it
- **WHEN** the PR-body check reads it
- **THEN** each is refused with the form it must take, and the same sections written exactly pass

#### Scenario: Ready to merge while the test gate is not isolated
- **GIVEN** a body saying "Ready to merge: yes" beside a green run and a proved verdict, or "Ready to merge: no" without the reason, or no status line
- **WHEN** the PR-body check runs while the test gate is not isolated
- **THEN** it fails, naming the one allowed line

#### Scenario: A PR body without a proof verdict or spec review
- **GIVEN** a body with no `## Proof verdict` or `## Spec review`, or one missing the verdict, the checker versions, the head SHA, the statements changed or the Accepted line
- **WHEN** the PR-body check runs
- **THEN** it fails naming the missing field; and a "yes" fails on a verdict other than proved, or one for another head

#### Scenario: A proved verdict lists an accept for each changed statement
- **GIVEN** a body whose verdict is proved and whose Accepted line has no `<id> <fingerprint>` for a statement it lists as changed
- **WHEN** the PR-body check runs
- **THEN** it fails, naming the statement

#### Scenario: A skipped or missing CI job is not run
- **GIVEN** a "yes" whose linked run skipped `lint`, or lacks the `openspec` job
- **WHEN** the PR-body check runs with the test gate isolated
- **THEN** it fails, saying the job was not run

#### Scenario: A green that needed a re-run never supports Ready to merge
- **GIVEN** a "yes" whose linked run at the head is green on attempt 2, or whose attempt is unknown
- **WHEN** the PR-body check runs with the test gate isolated
- **THEN** it fails, saying the run is not attempt 1 and that a red turned green on a re-run is a flake to record and fix

#### Scenario: Public text with a local path, an email or a whose-machine phrase
- **GIVEN** added lines or a body with a user's home directory (under home, Users or root's home), an email address, or a phrase saying whose machine something ran on
- **WHEN** the public-text check runs
- **THEN** it fails naming the line and what it found; reserved example addresses, decorators and vendored code pass

#### Scenario: A job is green only when every step ran green
- **GIVEN** a "Ready to merge: yes" whose run lists every CI job as a success, but one job's test step was skipped or the job lists no steps
- **WHEN** the PR body check runs with the gate isolated
- **THEN** it fails, naming the skipped step or the job with no steps: a job's success doesn't stand in for its steps

#### Scenario: A change to what judges the PR is named in its body
- **GIVEN** a PR whose diff changes a script or workflow that judges it (the PR-body check runs the PR's own copy)
- **WHEN** the PR body check runs with the PR's changed files
- **THEN** it fails unless the body names each such path under `## Changes to what judges this PR`; a mention elsewhere doesn't count, and other changed files need nothing

#### Scenario: Text that is not a diff is refused
- **GIVEN** input to the diff check that has no `diff --git` header, or a git diff that only deletes a file or changes a binary one
- **WHEN** the check runs
- **THEN** the input with no header is refused as not a diff, since nothing in it was checked, and the deletion-only and binary diffs pass
