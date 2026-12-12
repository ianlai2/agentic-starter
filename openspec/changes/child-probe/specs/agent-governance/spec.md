## ADDED Requirements

### Requirement: A mutant's target counts its children's failures as its own
The mutant harness SHALL record, with each target's result, every child process the target started (its argv, pid and exit status) and, for a Python child that ends by an uncaught exception, that exception and where it was raised, also when the test gives the child an environment of its own. It SHALL NOT count a mutant whose target failed while a child it started died by a loading error, a wait that ran out, or an exception that is neither an assertion raised in the tests nor one the mutant's `expect` names; a child failure the unchanged run's children had too, in any of its tests, by the same exception raised in a file of the same name, SHALL NOT count against the mutant. A mutant's run has one target, so every child failure its record holds is that target's, also one written after the target's result.

#### Scenario: A child's failure counts as a parent's would
- **GIVEN** a target that starts children which die by an import error, a value error, an assertion in the tests, exit 1 with no exception, or a value error under an environment of their own
- **WHEN** the harness judges the target's failure
- **THEN** each child's exit status is recorded; the import error and the value errors keep the mutant from counting (a value error counts when `expect` names it, or when the unchanged run's child had it too); the assertion in the tests and the plain exit count; through the harness, a child's failure the unchanged run had too, written after its test's row and from a temporary folder of that run, is not the mutant's, and one it didn't have is, also when written after the row
