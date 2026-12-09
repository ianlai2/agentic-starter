## Context

`verify` evidence holds per-seed metrics for the candidate (`metrics.per_seed`) and the baseline (`baseline.per_seed`), run on the same seeds. So the natural unit is the paired difference per seed. Projects run few seeds, often 3 to 10.

## Decisions

### S1. A sign-flip permutation test, exact when possible

Under "no effect", each paired difference is as likely positive as negative. The test enumerates all 2ⁿ sign patterns for n ≤ 16 (65,536), so the p-value is exact and valid for any symmetric noise. Above 16 it draws 20,000 random sign patterns with a seeded generator and uses (k + 1) / (m + 1), which is never 0. The test is one-sided: the question is whether the candidate is better.
- Rejected: **a paired t-test.** It assumes normal differences, which 3 to 10 seeds can't support.
- Rejected: **the Wilcoxon signed-rank test.** It needs scipy (the kit stays numpy-only), and its exact small-n p-value has the same 2⁻ⁿ floor.

### S2. Refuse what can't succeed

The exact test's smallest p-value is 2⁻ⁿ. If 2⁻ⁿ > alpha, no data can pass. `assert_significant_improvement` refuses before computing anything, names the smallest n that could pass (5 for alpha = 0.05), and doesn't report the weak p as a near miss.

### S3. A percentile bootstrap interval

The bootstrap resamples the paired differences with replacement (seeded, 10,000 by default) and takes percentiles of the mean. It is simple and needs no distributional assumption. Its known weakness is undercoverage at small n; the coverage test pins how much, at n = 20.
- Rejected: **BCa intervals.** They are more complex, and their gain at n < 20 is small.

### S4. Three conditions, all reported

The verdict passes only if all three hold:
- the mean ≥ `min_improvement` (the pre-registered practical bar);
- the interval's lower bound > 0;
- p ≤ alpha.

Each condition is reported, so a failure says which one. Significance without the practical bar isn't enough, and neither is the bar without significance.

### S5. Fail closed

Empty input, fewer than 2 differences, NaN or infinite values, non-numbers, seeds missing from either side, alpha or confidence outside (0, 1), and resamples < 1 all raise. None of them returns a verdict.

## Riskiest assumption

That the false-positive rate holds at small n. `test_no_effect_false_positive_rate` draws 400 no-effect datasets at n = 8 and asserts that the rate of p ≤ 0.05 is at most 0.08. The exact test should give about 0.05.
