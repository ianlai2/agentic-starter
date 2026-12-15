# Properties

Every property this repository proves, one row each. `scripts/check_proofs.py` checks that
each row names a statement that exists and is checked, and that every statement carrying a
`P-` id has a row (docs/proof-verification-spec.md, section 2). A change to a row, or to a
statement it names, needs the owner's accept under `## Spec review` in the PR.

| Id | Reads | File | Tool | Covers | Follows |
|---|---|---|---|---|---|
| P-exp-1 | The evidence mean and sd over 5 or more distinct seeds are the defined statistics | proofs/lean/Proofs/EvidenceStats.lean | lean | kits/ml/ml_checks/verify.py::_summary | tests/test_proof_models.py::test_the_evidence_summary_is_the_defined_statistics |
| P-exp-2 | Under sign symmetry of the differences, the exact sign-flip test rejects with probability at most alpha | proofs/lean/Proofs/SignFlip.lean | lean | kits/ml/ml_checks/stats.py::paired_permutation_test | tests/test_proof_models.py::test_the_exact_sign_flip_p_value_is_the_proved_one |
| P-tpl-1 | adopt.sh's merge decision never overwrites or deletes a user's file without moving it aside first | proofs/dafny/AdoptMerge.dfy | dafny | scripts/adopt.sh | tests/test_proof_models.py::test_adopt_sh_follows_the_dafny_decision |

How each statement reads in full, and what it assumes:

- **P-exp-1.** For a list of seeds with no repeats and at least 5 of them, and any value per
  seed, the code's mean (`sum / length`) and sd (`sqrt(sum of squared deviations /
  (length - 1))`) equal the textbook mean and sample sd over the set of those seeds. Over
  real numbers: floating-point rounding is outside it, and the test compares within 1e-9.
- **P-exp-2.** For any n differences `a`, tie tolerance `tie >= 0` and level `alpha >= 0`, the
  share of the 2^n sign patterns `e` for which the test run on the flipped differences
  `e * a` gives `p <= alpha` is at most `alpha`. When the null hypothesis makes every sign
  pattern equally likely (the differences are symmetric about 0 and independent), that
  share is the probability of rejecting, so the test's size is at most alpha. It covers the
  exact path only (up to 16 differences); the Monte Carlo path beyond is not proved.
- **P-tpl-1.** For each of adopt.sh's three merge steps (copy a template file if absent,
  protect the user's skill folders before `openspec init`, replace skill links with copies),
  when the entry found is the user's own data, the decision is never to write over it or
  remove it, and if anything is written at that path afterwards, the decision was to move
  the entry aside to a `.bak` name first.
