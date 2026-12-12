# stats-verdict Specification

## Purpose

TBD - created by archiving change stats-verdict. Update Purpose after archive.

## Requirements

### Requirement: Paired significance over seeds
The ML kit SHALL provide a one-sided paired sign-flip permutation test and a paired bootstrap confidence interval over per-seed differences between candidate and baseline. Both SHALL be reproducible for a given seed. The permutation test SHALL be exact for up to 16 differences.

#### Scenario: Real effect
- **GIVEN** 10 paired differences drawn with a true mean improvement of 0.1 and small noise
- **WHEN** the verdict is computed with `min_improvement` 0.05 and alpha 0.05
- **THEN** it passes, and the confidence interval contains 0.1

#### Scenario: No effect
- **GIVEN** 400 datasets of 8 paired differences each, drawn with a true mean of 0
- **WHEN** each is tested at alpha 0.05
- **THEN** at most 8% of them are significant

#### Scenario: Interval coverage
- **GIVEN** 300 datasets of 20 paired differences each, drawn with a known mean
- **WHEN** a 95% bootstrap interval is computed for each
- **THEN** between 88% and 98% of the intervals contain the true mean

### Requirement: The verdict refuses what it can't judge
`assert_significant_improvement` SHALL raise `CheckFailed` unless the mean improvement meets `min_improvement`, the interval's lower bound is above 0 and p ≤ alpha, and SHALL name each failed condition. It SHALL refuse before testing when the test can't reach alpha: too few non-zero differences (a zero difference can't make p smaller), naming the number needed and the number seen, saying the pre-registered seed list was too small, that the remedy is a new pre-registration with a longer seed list fixed before any run, and that seeds are never added to a run after its differences are seen, and that a confirmatory result needs fresh seeds (not in `used_seeds`) while reused seeds give an exploratory one, or an alpha below the smallest p the test can give (2⁻ⁿ exact up to 16 seeds, 1/20001 by Monte Carlo beyond), saying it cannot resolve that alpha. `verdict` SHALL report a status of `pass`, `fail` or `inconclusive`: insufficient seeds as the only reason SHALL be `inconclusive`, never `pass`, and any other reason SHALL be `fail`. The verdict SHALL keep the per-seed improvements, oriented by the direction, which is applied in one place. It SHALL fail on empty, non-finite or non-numeric input, and on seeds missing from either side. It SHALL refuse a metric whose direction (`higher_is_better`) isn't declared, and SHALL judge a lower-is-better metric on baseline minus candidate.

#### Scenario: Too few seeds
- **GIVEN** 3 seeds with a large, consistent improvement
- **WHEN** the check runs at alpha 0.05
- **THEN** it fails, saying that 3 seeds can't reach p ≤ 0.05 and that at least 5 non-zero differences are needed

#### Scenario: Zero differences in the small-sample sentence
- **GIVEN** 6 seeds, 2 of them with no difference
- **WHEN** the verdict runs at alpha 0.05
- **THEN** it says at least 5 non-zero differences are needed, that 4 were seen in 6 seeds, and that a seed whose difference is zero adds none, never "run at least 5 seeds"

#### Scenario: The small-sample remedy is a new pre-registration
- **GIVEN** 6 seeds, 2 of them with no difference
- **WHEN** the verdict runs at alpha 0.05
- **THEN** it says the pre-registered seed list was too small for the test, that the remedy is a new pre-registration with a longer seed list fixed before any run, and that seeds are never added to a run after its differences are seen, never "run seeds until" enough differ

#### Scenario: The small-sample remedy says which seeds can confirm
- **GIVEN** 6 seeds, 2 of them with no difference
- **WHEN** the verdict runs at alpha 0.05
- **THEN** its sentence says that to report a confirmatory result the new pre-registration's seeds must be fresh (not in `used_seeds`), and that a result on reused seeds is exploratory

#### Scenario: Insufficient seeds are inconclusive
- **GIVEN** 3 seeds with a large, consistent improvement, or 6 seeds of which 2 differences are zero
- **WHEN** the verdict is computed at alpha 0.05
- **THEN** its status is `inconclusive` with the reason "insufficient seeds", never `pass`; 3 seeds below the bar are a `fail`

#### Scenario: An alpha the test cannot resolve
- **GIVEN** 17 or 20 strong seeds at alpha 1e-6 (beyond 16 seeds the test is Monte Carlo, smallest p 1/20001), or 5 seeds at alpha 1e-320
- **WHEN** the verdict is computed, and the check runs
- **THEN** the verdict is `inconclusive` saying the test cannot resolve that alpha, the check fails saying the same, and nothing overflows; 20 strong seeds at alpha 0.001 still pass

#### Scenario: A difference counts once its flip can move p
- **GIVEN** five differences of 7e-13 (each flip moves the sum by 1.4e-12, past the 1e-12 tie), or ten of 3e-13 (single flips stay inside the tie, pairs don't)
- **WHEN** the verdict runs with `min_improvement` 0 and alpha 0.05
- **THEN** p is 1/32 or 11/1024, the seeds count, and the verdict is not "insufficient seeds": the floor is the test's own p for the same sizes all in the candidate's favour

#### Scenario: Differences too large to sum are refused
- **GIVEN** finite differences whose sums overflow a float, such as five of 1e308
- **WHEN** the interval, the sign-flip test or the verdict runs
- **THEN** it refuses them, never returning a non-finite end or computing `inf - inf`

#### Scenario: A check in a nested package is found
- **GIVEN** a module in a package nested under `ml_checks`, such as `ml_checks/extra/checks.py`
- **WHEN** the meta-tests list the check modules
- **THEN** that module is listed, so a public check in it must register `CHECKS` or be exempted with a reason

#### Scenario: A check in a namespace package is found
- **GIVEN** a module in a folder under `ml_checks` with no `__init__.py` (a namespace package Python imports all the same), such as `ml_checks/extra/checks.py`, and one a folder deeper
- **WHEN** the meta-tests list the check modules
- **THEN** both modules and their folders are listed, and nothing under `__pycache__` is

#### Scenario: Improvement below the bar
- **GIVEN** 10 seeds with a significant but small improvement of 0.02
- **WHEN** the check runs with `min_improvement` 0.05
- **THEN** it fails, naming the threshold and not significance

#### Scenario: Evidence with a missing baseline seed
- **GIVEN** `verify` evidence whose baseline lacks one of the candidate's seeds
- **WHEN** the paired differences are read
- **THEN** it fails, naming the seed

#### Scenario: Finite metrics whose difference overflows
- **GIVEN** evidence whose candidate scores `1e308` and baseline `-1e308` on one seed, both finite
- **WHEN** the kit's or the gate's reader takes the paired differences
- **THEN** it fails, naming the seed and that the difference overflows, never returning an infinite difference

#### Scenario: A lower-is-better metric that got worse
- **GIVEN** 10 seeds where the candidate's loss is 0.4 higher than the baseline's
- **WHEN** the check runs with `higher_is_better` False
- **THEN** it fails with a negative mean improvement, and it refuses outright when no direction is given
