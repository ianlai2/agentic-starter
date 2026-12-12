## ADDED Requirements

### Requirement: A wait that runs out is no catch
The test wait helpers (`tests/waits.py`) SHALL raise their own exception, `WaitedOut`, which is not an `AssertionError`, when their polls run out, and the mutant harness SHALL never count a target that failed by it as a catch, nor accept an `expect` that names it. A mutant SHALL die on a state its test asserts, or be listed in the change's notes with the claim it backed.

#### Scenario: A target that fails only because a wait ran out is not counted
- **GIVEN** a target test whose only failure is a wait whose polls ran out
- **WHEN** the harness judges how it failed
- **THEN** it is not counted as caught, and the reason names the wait that ran out

#### Scenario: The wait's exception is no assertion and no expect may name it
- **GIVEN** the wait helpers' exception
- **WHEN** it is checked against `AssertionError`, and named in a mutant's `expect`
- **THEN** it is not an `AssertionError`, and the `expect` is refused
