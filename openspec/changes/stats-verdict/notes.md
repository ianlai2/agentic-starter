# stats-verdict notes

## Corrections

- [masked-failure] CI lint failed at `6f9d6ca`: ruff formats Python code blocks in Markdown, and the new example in the `verify-experiment` skill wasn't formatted. I had pushed without running `ruff format --check .` on this branch → formatted; the full chain runs before every push.
- [masked-failure] Review at `8bf432e` (fresh reviewer, same vendor), FAIL with one blocker: `paired_differences` didn't refuse repeated seeds, so `seeds = [0,1,2,0,1,2]` gave 6 pairs and p = 1/64 where 3 real pairs can't go below 1/8. `verify` keeps repeated seeds and only counts distinct ones, so this was reachable → `paired_differences` refuses a repeated seed, and also a seed with results that isn't in `seeds`; `_validated` refuses a dict or string (a dict was judged on its keys); `test_differences_fail_closed[repeated seeds]`, `[unlisted seed]`, `test_differences_must_be_a_sequence_of_numbers`.
- [platform] Windows CI failed at `8bf432e`: `tests/test_skill.py` read the skill with the platform encoding, and the new text has `⁻`, `ⁿ` and `±`, which cp1252 can't decode (`UnicodeDecodeError: 'charmap' codec can't decode byte 0x81`; reproduced here with `read_bytes().decode("cp1252")`) → the test reads UTF-8.

## Proofs that checks fail

- The review's blocker and risks 1–2, with the old `paired_differences` and `_validated`: `4 failed` (`[repeated seeds]`, `[unlisted seed]`, `[dict]`, `[str]`). The repeated-seed check is a mutant in `tests/mutants.toml`.

- `test_exact_p_values` and `test_real_effect`, with the observed sign pattern left out of the count (`>` instead of `>=`): `assert 0.0 == 0.125` (a p-value of 0, which no permutation test can give).
- `test_too_few_seeds`, with the up-front refusal removed: the check fails only as "not significant" and doesn't say how many seeds are needed (`Regex pattern did not match`).
- `test_meta_tests_cover_every_check_module` is new: three meta-tests each keep their own `CHECK_MODULES` list, and a new module could be added to one and missed in another. Adding `ml_checks.stats` to only two of them is what it catches; it reads each list with `ast` and compares it with the `ml_checks` modules that define `CHECKS`.

## Decisions made while user away

- Proposal pre-approved: steering relayed the user's "i approve everything until then" (13:00 UTC). Taken from steering's list of items that don't touch `graph/`. `skill-evals`, the next item in the backlog, needs real `claude` CLI runs as judge, which spend the user's usage, so it is left for the user's call.
- Not wired into the toy judge or the graph's gate: that needs an `alpha` in the pre-registration, which changes what a project commits to before it runs. That is the user's call.
