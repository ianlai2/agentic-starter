## ADDED Requirements

### Requirement: A pre-registration states its hypothesis and the baseline it is compared against
A pre-registration SHALL state `hypothesis`, one line of at most 300 characters, and `baseline`, the name of a baseline the project registers at the approved base. The proposer gate SHALL refuse a missing or malformed field, and a baseline the base doesn't register, in its one refusal with each fix first. The job SHALL run the approved baseline, the evidence SHALL record its name, and `bind` SHALL refuse evidence that names another baseline or whose per-seed baseline differs from that baseline's command at the base.

#### Scenario: A pre-registration without its hypothesis or baseline is refused
- **GIVEN** a pre-registration with no hypothesis, an empty one, one of two lines or one of 301 characters, or no baseline
- **WHEN** the proposer gate reads it
- **THEN** it is refused, each problem led by its fix, in one refusal inside the cut

#### Scenario: A baseline the base doesn't register is refused
- **GIVEN** a pre-registration naming a baseline registered only in the implementer's checkout, or nowhere
- **WHEN** the proposer gate reads it
- **THEN** it is refused, naming the baselines the base registers

#### Scenario: Evidence against another baseline is refused
- **GIVEN** evidence whose baseline block names a baseline other than the approved one
- **WHEN** bind checks it
- **THEN** it is refused, naming both

### Requirement: The human and the verifier see the hypothesis and the baseline
The human's question SHALL show the hypothesis first, then the baseline's name, its command as registered at the base and the base commit. The verifier SHALL be handed the approved hypothesis, whole, by code, and asked to check that the change tests it. Stated limit: no code checks that the change tests its hypothesis; the verifier is asked to check it, and the question SHALL say so.

#### Scenario: The question shows the hypothesis and the baseline's command at the base
- **GIVEN** an approved-to-be pre-registration naming a registered baseline
- **WHEN** the human is asked
- **THEN** the question shows the hypothesis, the baseline's name, its command as registered at the base, the base commit, and that the verifier is asked to check that the change tests the hypothesis

#### Scenario: The verifier is handed the approved hypothesis
- **GIVEN** an approved pre-registration
- **WHEN** the verifier is called
- **THEN** its input carries the hypothesis whole, read from the approved pre-registration
