# prereg-hypothesis-baseline notes

## Corrections

- [wrong-command] Committed (96e534a6) after ruff and the targeted tests but before mypy: `bind.problems` read `block.get("name")` where mypy can't see `block` is a dict (`union-attr`) → the check for a per-seed baseline now tests `block` itself, and mypy runs before the next commit.
- [wrong-command] `test_the_gpu_allowance_is_reserved_before_the_job_starts` stands in for `ExperimentJob.verify` with the old signature; once the job passed `baseline`, the stand-in raised, the job reported it, and the test failed on `seen == []` → the stand-in takes `baseline`. The test caught it as written; a stand-in that changes signature with the code it replaces is the existing mutant row's concern, so no new check.
- [wrong-command] "Every caller updated" missed `tests/graph/test_bind.py`: its blocks (`_prereg`) stated no hypothesis or baseline and its settings registered none, so 8 of its tests failed on the gate's new refusal in the first run of the gate files → the blocks state both and the settings register `default`; the regression showed only in the whole-file run, which the local run before a push repeats in every shard.
- [masked-failure] The mutant run refused the bind mutant (`if ran != baseline:` → `if False:`): with the name check gone, `bind.problems` went on to the re-run and hit `settings.run_timeout`, missing from the test's stand-in settings, so the test failed by `AttributeError`, which the harness doesn't count → the stand-in has `run_timeout` and a re-run that agrees with the evidence, so only the name can refuse it and the mutant fails the test's assertion. The harness's rule did its job.
- [nondeterminism] Seen in CI at bbf9dc2 (run 48906545755), outside this change: `test_a_patch_that_isnt_utf8_is_named_not_shown_or_mangled` asserted `"caf" not in shown`, and the text names two commit ids that change every run; on Linux one held `…eabcafb…`, on Windows `…459caf5…`, so the graph shard failed on both systems while the local run before the push had passed → the file holds `quixotic café` and the test asserts `"quixotic"` is absent; a lint (`hex_absence_checks`, `test_no_test_asserts_a_short_hex_string_is_absent`) fails any test that asserts a string of fewer than 40 hex digits is absent, its proof on the committed line; the nondeterminism row names both. Sweep: the lint read every test file and found only this one.
- [wrong-command] Rewording the verifier's instructions (the hypothesis sentence) moved the text the mutant "the verifier isn't told to judge the change only" finds; `test_every_mutant_still_matches_the_code` failed → the mutant finds the reworded line and is caught again.
- [missing-test] The build added two public functions to `verify`, `read_baselines` and `choose_baseline`, with no empty and unparseable cases, and the commit's local checks ran the gate and kit files but not `tests/test_empty_and_unparseable.py`, so `test_every_check_and_parser_has_both_cases` failed at c620d421; it was seen in a later local run, before any push, and the run before a push (every shard from a clone of the commit) was stopped as it would fail → each has both cases (an empty `[verify.baselines]`, an entry that is a string; no name among none, several and none named), each failing by `VerifyError` with its message. The check that caught it is the meta-test's own (the "fails on empty input and on unparseable input" row); the local checks before each commit now include it. Sweep: the meta-test lists every public function of the parser modules; no other is without cases at this head.

## Proofs that checks fail

- The hex-absence lint, run before the fix (2026-12-12): `AssertionError: a short hex string asserted absent at ['tests/graph/test_experiment_graph.py:1954']: commit ids in the text can hold it; assert on a word with a letter past `f`` (1 failed); `test_the_hex_absence_rule_catches_the_ci_mistake` holds the committed line.

- The new and changed tests, run against the code before this change (7f652bc2, the tests copied in), 2026-12-12, selected by name: `42 failed, 8 passed, 206 deselected`. Every test the tasks name fails there: the eight statement cases (`test_a_preregistration_must_state_its_hypothesis_and_baseline`, the old gate accepts each block, `assert ['Approve thi...'] == []`), the working-copy baseline and the base's baselines (`'Registered' object has no attribute 'baselines'`, `DID NOT RAISE ValueError`), the verbatim brief (`DID NOT RAISE InvalidAction`), the worst-case refusal (it ends `max_calls at most 12; why:` with no hypothesis or baseline fix), the question (no hypothesis, no baseline command), the verifier's input (no `> <hypothesis>` line), the job (`verify drive` runs with no `--baseline`, the evidence has no `name`, `KeyError: 'name'`), bind (`problems()` takes no baseline), and the kit (`ml_checks.verify` has no `read_baselines`; the evidence names no baseline). The 8 that pass there are tests that already existed and the name filter also picked: `test_the_brief_offers_confirmatory_only_when_every_seed_is_fresh` (4 cases, only its parse changed) and `test_evidence_that_is_not_an_object_is_a_problem` (4 cases).

- The meta-test at c620d421 (the committed cases, 2026-12-12): `AssertionError: no empty/unparseable case for: ['verify.choose_baseline:empty', 'verify.choose_baseline:unparseable', 'verify.read_baselines:empty', 'verify.read_baselines:unparseable']` (1 failed, 106 passed); with the cases, 111 passed.

## Spec gaps not closed

- No code checks that a change tests its hypothesis: the verifier agent is asked to, and its verdict is the only record of that judgment (the stated limit, in the spec and the question's wording).
- The hypothesis is checked for form only (one printable line, 1 to 300 characters after trimming); its content is the proposer's words, which the human reads and approves.
- A project that registers no baseline can't pass the proposer gate at all: the brief says so and tells the proposer to tell the finisher.
- Seen while building this, outside it: the mutant harness doesn't reap a process a mutant leaves behind. A mutant that breaks the driver's tree kill leaves the kill test's grandchild (`python -c "import threading; threading.Event().wait()"`) running with no parent; in CI the runner is discarded, but a local run before a push left 37 of them over a day, stopped by hand by pid. Not fixed here; fixed in `mutant-reaping` (the harness ends what each run leaves).

## Decisions made while user away

- Named baselines live under `[verify]` (`[verify.baselines.<name>]`), beside the other verify settings the kit and the gate read from that table; the design's `[baselines.<name>]` is read as that.
- The kit's `--baseline` goes to `drive` (which runs the baseline) and to `evidence` (which refuses a name other than the one the drive ran); the design named `evidence` only, but the run happens in `drive`.
- Bind's `--baseline` is required: a call without the approved name can't say which baseline the evidence must be about.
- A `{seed}` only in a shell comment doesn't count for a baseline command, in the gate as in the kit (`verify._uses_seed`), so the two readers agree; a test holds them to the same cases.

## 2026-12-12 — Claude Code (agentic-starter cloud session), steering's item 5d

- Done: tasks 1.1–4.2: the fields, the registered baselines (both forms, read alike by the kit and the gate), the job, the evidence and bind by name, the question, the brief and the verifier's input. Tests red first (above), six mutants, each caught; a run of the gate and kit test files (`test_experiment_graph`, `test_bind`, `test_gate_inputs`, `test_gate_reads`, kit `test_verify`) found the 10 failures the corrections above name, each rerun green once fixed (the whole suite runs in the local run before the push); ruff, format, mypy, governance and `openspec validate --all` clean.
- Next: task 5.1: the local run before a push on the head that carries this change, then the push, CI on both systems, and one report with head and run.
- Watch out: every pre-registration now needs `hypothesis` and `baseline`; a block without them is refused at once (steering's condition), so a project or test that writes one by hand must add both lines.


## 2026-12-12 — Claude Code (agentic-starter cloud session), the report
- Done: the last task, pushed at 9b5f07e (CI run 48918771110 green on every job and step, attempt 1; 1392 collected in the run before the push); the report sent to steering with head and run.
- Next: steering's word on the report; the change stays in progress, not archived, until then.
- Watch out: nothing open from this push.
