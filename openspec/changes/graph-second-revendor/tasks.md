Nothing below starts before the owner's word on the re-vendor. Each change is test-first (red output in `notes.md`) with a mutant.

## 1. The pin

- [ ] 1.1 Steering names agentgraph's `runner-hardening` head at the owner's word (this change names none until then); read agentgraph's migration note and every commit after it at that head, and update `design.md` if the breaks differ (the registry lock and the 80-character prompt index are the two items known; for the lock, grep the template for `os.fork` and `multiprocessing`).
- [ ] 1.2 Before any template change, the whole suite in its five shards with `graph/` at that head (a scratch copy, nothing committed): record each failure and match it to a change below; a failure no change names is added here before going on.
- [ ] 1.3 On experiment-graph, one commit: `scripts/vendor_graph.py vendor` at the named head with its different-vendor verdict, where it is posted and the owner's decision; changes 1 and 2 (2.1, 2.2); their tests seen failing at the new pin before the template change.

## 2. Template changes

- [ ] 2.1 Change 1: `parse_commit` for `SHA` in the implementer's and the job's checks. Tests: a 12-character prefix and an upper-case id are refused at each.
- [ ] 2.2 Change 2: the verifier's gate declares `handoff`; refuses evidence whose `code_sha` is not the handoff's sha, naming both ids; refuses a 12-character handoff sha (`parse_commit`); records the handoff's full id as the verdict's `sha`. Tests: those two refusals, the approval's fields present as the finisher's action leaves the board, and the control ending `awaiting_acceptance`.
- [ ] 2.3 Change 3: on a FAIL the finisher's gate sets `fail` to the outcome's text; no agent's `fail` survives `Gate.clean` (test and mutant); `run_end` and the driver read `goal_failed` as the gate's block. The experiment-graph spec's "stalled for a human" for a failed run becomes `goal_failed`.
- [ ] 2.4 Change 4: `dead()` reads `dead` and `dead_lettered`; `ENDED` takes `timed_out` and `dead_lettered`; a refused run that ends `dead_lettered` still ends REFUSED (red first: the lowered-threshold rehearsal read NOT APPROVED at `ea6e1bd`). The kill test's stalled mode becomes `dead_lettered`.
- [ ] 2.5 Change 5: the REFUSED end carries a refusal over 500 characters whole; the notes' gap about the cut closes for the record.
- [ ] 2.6 If agentgraph's prompt index shows artifacts whole at the named head: a test that the graph delivers `gate`, `verdict` and `approval` whole to the finisher by itself, before `gates.finisher_record` is changed or removed; otherwise both stand.
- [ ] 2.7 Change 6, the registry lock: the re-vendor with no run in progress; the tests that read the state directory take `<registry>.oslock`; AGENTS.md says the state directory is never on a network file system; the driver's end for a run whose lock wait ran out carries agentgraph's text naming the holder (rehearsed if reachable, else a stated limit in the notes).

## 3. The rehearsal at the new pin, before any claim

- [ ] 3.1 The expected-end patterns in `live_run.CASES` and the rehearsal's `RUN_STATUS` updated test-first: `goal_failed` with the FAIL's text for leaky and below-threshold, `inconclusive` for the control.
- [ ] 3.2 The full rehearsal passes at the new pin: control, leaky, below-threshold, the lowered-threshold proposer, the verifier failing on isolation, the refused-once and reworked paths with their call counts (`test_a_rehearsed_proposer_refused_once_reaches_the_end_within_the_calls`, `test_the_runs_twelve_calls_can_all_be_spent`).

## 4. Docs, stack and CI

- [ ] 4.1 AGENTS.md's banner, `vendor/graph.json`'s previous pins, the PR bodies' Spec gaps line on the vendored commit's open findings, and CI's `graph` job time in `MEASURED` if it changes (with `.github/workflows/ci.yml` named under "Changes to what judges this PR" if it does).
- [ ] 4.2 This change's folder moves to experiment-graph with 1.3; graph-self-tuning and stats-verdict restacked; the whole suite in five shards on each branch, then CI green on every job and step on attempt 1, then the PR bodies.
- [ ] 4.3 The notes say that the live evidence (attempts 1 to 4) is from `56005bb`, and that there is none for the new pin until a live run on the owner's word and a new delegation. "Ready to merge: no (test gate not isolated)" stays.
