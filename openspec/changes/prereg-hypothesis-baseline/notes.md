# prereg-hypothesis-baseline notes

## Corrections

## Proofs that checks fail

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
