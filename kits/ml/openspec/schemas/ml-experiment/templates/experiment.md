# Pre-registration

## Hypothesis

<!-- One falsifiable sentence. -->

## Primary metric

<!-- One metric, which direction is better, and how it is computed. -->

## Baseline

<!-- What we compare against, on the same seeds and data. -->

## Success threshold

<!-- Minimum improvement over the baseline, and the test used to judge it. -->

The same rule, machine-readable. The experiment graph's gate compares it with the
approved text and refuses a pre-registration without it. Replace each placeholder:
until you do, this block doesn't parse and the gate fails.

```toml
metric = "<metric name>"
min_improvement = <minimum mean paired improvement, a number>
higher_is_better = <true or false>
```

## Seeds

<!-- At least 3. -->

## Compute budget

<!-- GPU-hours or wall-clock limit. -->

## Data

<!-- Dataset version or hash; how train/validation/test are split. -->

## Leakage risks

<!-- What could leak, and which ml_checks guard it. -->

## Amendments

<!-- Any change after tasks exist: what, when, why. -->
