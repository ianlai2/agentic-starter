# stats-verdict notes

## Corrections

- [masked-failure] CI lint failed at `6f9d6ca`: ruff formats Python code blocks in Markdown, and the new example in the `verify-experiment` skill wasn't formatted. I had pushed without running `ruff format --check .` on this branch → formatted; the full chain runs before every push.
- [masked-failure] Review at `8bf432e` (fresh reviewer, same vendor), FAIL with one blocker: `paired_differences` didn't refuse repeated seeds, so `seeds = [0,1,2,0,1,2]` gave 6 pairs and p = 1/64 where 3 real pairs can't go below 1/8. `verify` keeps repeated seeds and only counts distinct ones, so this was reachable → `paired_differences` refuses a repeated seed, and also a seed with results that isn't in `seeds`; `_validated` refuses a dict or string (a dict was judged on its keys); `test_differences_fail_closed[repeated seeds]`, `[unlisted seed]`, `test_differences_must_be_a_sequence_of_numbers`.
- [masked-failure] Steering (11:22): with 3 seeds the smallest one-sided p is 1/8, but `verdict` (unlike `assert_significant_improvement`, which refuses up front) reported "not significant: one-sided p = 0.1250 > alpha 0.05", which reads as a finding → when n seeds can't reach alpha, `verdict`'s reason says n is too small to test, names the seeds needed, and points to the mean and interval; the verdict still fails; `test_verdict_at_three_seeds_says_n_is_too_small_to_test` (before: `AssertionError: ('not significant: one-sided p = 0.1250 > alpha 0.05',)`), plus a mutant.
- [platform] Windows CI failed at `8bf432e`: `tests/test_skill.py` read the skill with the platform encoding, and the new text has `⁻`, `ⁿ` and `±`, which cp1252 can't decode (`UnicodeDecodeError: 'charmap' codec can't decode byte 0x81`; reproduced here with `read_bytes().decode("cp1252")`) → the test reads UTF-8.

## Proofs that checks fail

- The review's blocker and risks 1–2, with the old `paired_differences` and `_validated`: `4 failed` (`[repeated seeds]`, `[unlisted seed]`, `[dict]`, `[str]`). The repeated-seed check is a mutant in `tests/mutants.toml`.

- `test_exact_p_values` and `test_real_effect`, with the observed sign pattern left out of the count (`>` instead of `>=`): `assert 0.0 == 0.125` (a p-value of 0, which no permutation test can give).
- `test_too_few_seeds`, with the up-front refusal removed: the check fails only as "not significant" and doesn't say how many seeds are needed (`Regex pattern did not match`).
- `test_meta_tests_cover_every_check_module` is new: three meta-tests each keep their own `CHECK_MODULES` list, and a new module could be added to one and missed in another. Adding `ml_checks.stats` to only two of them is what it catches; it reads each list with `ast` and compares it with the `ml_checks` modules that define `CHECKS`.

## Decisions made while user away

- Proposal pre-approved: steering relayed the user's "i approve everything until then" (13:00 UTC). Taken from steering's list of items that don't touch `graph/`. `skill-evals`, the next item in the backlog, needs real `claude` CLI runs as judge, which spend the user's usage, so it is left for the user's call.
- Not wired into the toy judge or the graph's gate: that needs an `alpha` in the pre-registration, which changes what a project commits to before it runs. That is the user's call.

## Review risks left open (non-blocking, from the review at `8bf432e`)

- **Lower-is-better metrics can't pass.** There is no direction flag, so a loss needs its differences negated by the caller. Neither the skill nor the README says so yet. **User's call:** add a `higher_is_better` field to the pre-registration, or document negating.
- **Zero differences aren't counted against the seed budget.** Four non-zero differences out of five can't reach 0.05, and that fails as "not significant" instead of "too few informative seeds". The p-value is right; only the message is weaker.
- **The up-front seed refusal only applies up to 16 seeds.** Beyond that, a very small `alpha` fails only after testing. This can only ever fail, never pass wrongly.
- **Tiny differences are treated as ties** (an absolute floor of 1e-12), which only ever pushes towards failing.
- **The false-positive test's margin is thin.** It is deterministic at its fixed seed (0.045 against 0.08); other seeds gave up to 0.0675.
- **The proposal and tasks name `kits/ml/README`, which doesn't exist.** The docs went into the root `README.md`.
- **Integer `per_seed` keys, which only a Python caller that skipped JSON would pass, are refused as unlisted.** This refuses; it never passes wrongly.

## 2026-12-09 — Claude Code (Anthropic)
- Done: all tasks. The review blocker (repeated seeds) and risks 1–2 are fixed test-first, the skill test reads UTF-8 for Windows, and a same-vendor review passed at `f2fabf8`.
- Next: a cross-vendor review against the spec deltas; the user's call on wiring the verdict into the judge or gate (needs `alpha` and 5+ seeds) and on lower-is-better metrics.
- Watch out: the open risks above.

