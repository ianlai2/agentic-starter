## Corrections

- [wrong-command] Steering's audit, item 2: `scripts/vendor_graph.py check` measured the pin against the upstream checkout's default branch (`origin/HEAD`, then `origin/main`, then `main`), not the branch `vendor/graph.json` names, so CI printed "the pin 56005bb89b03 is not on origin/HEAD; origin/HEAD has 0 commits the pin lacks" while `origin/runner-hardening` held 52 commits after the pin → without `--ref` it measures against `origin/<branch>`, else `<branch>`, and a record with no branch, or one the checkout lacks, fails the check; `test_a_pin_behind_its_own_branch_is_reported_with_the_real_distance`, `test_a_recorded_branch_the_checkout_lacks_fails_the_check`, a mutant.

## Proofs that checks fail

- Before the fix (2026-12-12), on a fresh `git clone --filter=blob:none --no-checkout` of upstream as CI makes it: `the pin 56005bb89b03 is not on origin/HEAD; origin/HEAD has 0 commits the pin lacks` (exit 0), while `git rev-list --count 56005bb..origin/runner-hardening` is 52. After: `the pin 56005bb89b03 is 52 commits behind origin/runner-hardening` (exit 0).
- The new tests before the fix: `- the pin 0384623ec9c6 is 50 commits behind origin/hardening` / `+ the pin 0384623ec9c6 is not on origin/HEAD; origin/HEAD has 0 commits the pin lacks`, and the missing branch gave no problem (`AssertionError: []`); `2 failed`.
- At the WIP commit, `still_matches` and the mutant that puts the default branch back: `2 passed`.

## Spec gaps not closed

- The check reports the distance; it does not fail on it (see the decision below).

## Decisions made while user away

- Distance is reported, not judged: failing on it would fail every pull request while upstream moves (52 commits now), and only a re-vendor, which needs the owner's decision, could clear it. If a bound on distance is wanted, it is a number for the owner to set.
