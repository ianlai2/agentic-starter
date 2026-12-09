# stats-verdict notes

## Corrections

- [masked-failure] CI lint failed at `6f9d6ca`: ruff formats Python code blocks in Markdown, and the new example in the `verify-experiment` skill wasn't formatted. I had pushed without running `ruff format --check .` on this branch → formatted; the full chain runs before every push.

## Proofs that checks fail

- `test_exact_p_values` and `test_real_effect`, with the observed sign pattern left out of the count (`>` instead of `>=`): `assert 0.0 == 0.125` (a p-value of 0, which no permutation test can give).
- `test_too_few_seeds`, with the up-front refusal removed: the check fails only as "not significant" and doesn't say how many seeds are needed (`Regex pattern did not match`).
- `test_meta_tests_cover_every_check_module` is new: three meta-tests each keep their own `CHECK_MODULES` list, and a new module could be added to one and missed in another. Adding `ml_checks.stats` to only two of them is what it catches; it reads each list with `ast` and compares it with the `ml_checks` modules that define `CHECKS`.

## Decisions made while user away

- Proposal pre-approved: steering relayed the user's "i approve everything until then" (13:00 UTC). Taken from steering's list of items that don't touch `graph/`. `skill-evals`, the next item in the backlog, needs real `claude` CLI runs as judge, which spend the user's usage, so it is left for the user's call.
- Not wired into the toy judge or the graph's gate: that needs an `alpha` in the pre-registration, which changes what a project commits to before it runs. That is the user's call.
