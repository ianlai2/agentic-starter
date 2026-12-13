## Why

`tests/waits.py` raises `AssertionError` when a wait's polls run out, and the mutant harness counts an `AssertionError` raised in `tests/` as a catch. So a mutant whose only effect is that a state the test waits for never arrives (a hang, a run that never asks the human) counts as caught by the wait running out, whatever the test claims. A wait that runs out shows that something didn't happen within a number of polls, not which state the code got wrong.

## What Changes

- **The wait helpers raise their own exception**, `waits.WaitedOut`, which is not an `AssertionError`, when their polls run out.
- **The harness never counts it**: a target that fails because a wait ran out is not a catch, and is named as such; an `expect` naming it is refused, as a broad type or a loading error is.
- **Each mutant that then stops counting** is made to die on a state its test asserts (the test waits for "the expected state, or the run reached an end it can reach instead", then asserts the expected state), or is listed in `notes.md` with the claim it backed.
- **Tests, red first**: a target in the harness's small repository that fails only because a wait ran out is not counted; `WaitedOut` is not an `AssertionError`; an `expect` naming it is refused. A mutant each.

## Out of scope

- How long a wait polls: unchanged. A test never shortens its polls to fail sooner.
- Anything else the harness counts, the reaper, `graph/`, the pin, or a live run.

## Impact

- `tests/waits.py`, `tests/test_mutants.py`, `tests/mutants.toml`, the tests whose mutants stop counting, the agent-governance spec (one requirement), AGENTS.md (the harness row and the waits row).
