# prereg-hypothesis-baseline notes

## Corrections

- [wrong-command] Committed (96e534a6) after ruff and the targeted tests but before mypy: `bind.problems` read `block.get("name")` where mypy can't see `block` is a dict (`union-attr`) → the check for a per-seed baseline now tests `block` itself, and mypy runs before the next commit.
- [wrong-command] `test_the_gpu_allowance_is_reserved_before_the_job_starts` stands in for `ExperimentJob.verify` with the old signature; once the job passed `baseline`, the stand-in raised, the job reported it, and the test failed on `seen == []` → the stand-in takes `baseline`. The test caught it as written; a stand-in that changes signature with the code it replaces is the existing mutant row's concern, so no new check.
- [wrong-command] "Every caller updated" missed `tests/graph/test_bind.py`: its blocks (`_prereg`) stated no hypothesis or baseline and its settings registered none, so 8 of its tests failed on the gate's new refusal in the first run of the gate files → the blocks state both and the settings register `default`; the regression showed only in the whole-file run, which the local run before a push repeats in every shard.

## Proofs that checks fail

- The new and changed tests, run against the code before this change (7f652bc2, the tests copied in), 2026-12-12, selected by name: `42 failed, 8 passed, 206 deselected`. Every test the tasks name fails there: the eight statement cases (`test_a_preregistration_must_state_its_hypothesis_and_baseline`, the old gate accepts each block, `assert ['Approve thi...'] == []`), the working-copy baseline and the base's baselines (`'Registered' object has no attribute 'baselines'`, `DID NOT RAISE ValueError`), the verbatim brief (`DID NOT RAISE InvalidAction`), the worst-case refusal (it ends `max_calls at most 12; why:` with no hypothesis or baseline fix), the question (no hypothesis, no baseline command), the verifier's input (no `> <hypothesis>` line), the job (`verify drive` runs with no `--baseline`, the evidence has no `name`, `KeyError: 'name'`), bind (`problems()` takes no baseline), and the kit (`ml_checks.verify` has no `read_baselines`; the evidence names no baseline). The 8 that pass there are tests that already existed and the name filter also picked: `test_the_brief_offers_confirmatory_only_when_every_seed_is_fresh` (4 cases, only its parse changed) and `test_evidence_that_is_not_an_object_is_a_problem` (4 cases).

## Spec gaps not closed

- No code checks that a change tests its hypothesis: the verifier agent is asked to, and its verdict is the only record of that judgment (the stated limit, in the spec and the question's wording).
- The hypothesis is checked for form only (one printable line, 1 to 300 characters after trimming); its content is the proposer's words, which the human reads and approves.
- A project that registers no baseline can't pass the proposer gate at all: the brief says so and tells the proposer to tell the finisher.
- Seen while building this, outside it: the mutant harness doesn't reap a process a mutant leaves behind. A mutant that breaks the driver's tree kill leaves the kill test's grandchild (`python -c "import threading; threading.Event().wait()"`) running with no parent; in CI the runner is discarded, but a local run before a push left 37 of them over a day, stopped by hand by pid. Not fixed here.

## Decisions made while user away

- Named baselines live under `[verify]` (`[verify.baselines.<name>]`), beside the other verify settings the kit and the gate read from that table; the design's `[baselines.<name>]` is read as that.
- The kit's `--baseline` goes to `drive` (which runs the baseline) and to `evidence` (which refuses a name other than the one the drive ran); the design named `evidence` only, but the run happens in `drive`.
- Bind's `--baseline` is required: a call without the approved name can't say which baseline the evidence must be about.
- A `{seed}` only in a shell comment doesn't count for a baseline command, in the gate as in the kit (`verify._uses_seed`), so the two readers agree; a test holds them to the same cases.
