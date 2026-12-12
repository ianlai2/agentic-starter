## Corrections

- [wrong-command] The index mutant's `find` named the row as `| template |`, which the row as written (`| template; on no branch, ...`) doesn't hold, and `still_matches` failed at the WIP commit → `find` is the row's text.
- [missing-test] Steering's audit, item 5: the live-run evidence names the template commits it ran from (`62501df4…`, `346bb267…`, `fe22390a…`, `bd3b93d8…`), and every restack since left them on no branch, with nothing saying so; and nothing checked that a commit a PR body cites is one its head holds → the evidence index lists each commit the reports name, with its tree, `graph/` tree, subject and the same-subject commit on `stats-verdict`, and the clones' commits as never in this repository (a test reads every report); the PR body check fails on a cited commit the head doesn't reach, or one the checkout lacks, unless its line says so (`cited_commit_problems`, run by `--pr-body` with `--head`). A mutant each.
- [masked-failure] `cited_commit_problems` as first committed judged every cited id against the head it was given, and never the head itself: a head naming no commit (empty, or a typo) passed any body that cites nothing, and `test_every_check_and_parser_has_both_cases` failed on the commit for want of its empty and unparseable cases (found running the file before the run before a push) → a head that names no commit of the checkout is reported first, the two cases are in `CASES`, and a mutant (the head check made `if False`) targets the empty case.

## Proofs that checks fail

- Before the change (2026-12-12): `test_every_commit_the_live_run_evidence_names_is_in_its_index` failed listing all 13 report commits the index didn't name (`... 2026-12-11-fourth-attempt/below-threshold/report.json: template_sha bd3b93d81c5f49ee5ecba37f372bd3e56f3e755a`, ...), and `test_a_cited_commit_the_head_cant_reach_fails_the_body_check` failed with `AttributeError: module 'governance' has no attribute 'cited_commit_problems'`; `2 failed`.
- Found from a full clone on 2026-12-12: `git branch -r --contains` names no branch for any of the four template commits; `git diff --stat` between each and the same-subject commit on `stats-verdict` (in the order above): 61, 46, 28 and 14 files differ.
- At the WIP commit, `still_matches` and the two mutants (the index row cut to a short id; the reachability test replaced by `if False:`): `3 passed`, after the index mutant's `find` was corrected to the row as written (its first run: `still_matches` failed, the text matched nothing).
- The two cases, before the head check (2026-12-12): `governance.cited_commit_problems accepted empty input and reported nothing: []` and `... accepted unparseable input and reported nothing: []`, `2 failed, 117 passed`; after it, with `test_evidence_commits.py` and `test_governance.py`, `236 passed`.

## Spec gaps not closed

- A short id outside backticks is not read, and either phrase on a line excuses every id on it.
- The four template commits are on no branch and a fresh clone doesn't fetch them; nothing here puts them back on a ref (that would publish new refs, left to the owner). Their trees are recorded; their content is not recoverable from the remote by id once it collects them.
- The index's "on no branch" was found by hand from a full clone; the test reads only that each commit is listed (the test job's checkout is shallow).

## Decisions made while user away

- The phrases are fixed words ("not reachable from the head", "not a commit of this repository"), so a body can't satisfy the check by any wording that mentions a commit.
- An id the checkout lacks is treated as not reachable, not ignored: in CI a commit on no branch is never fetched, so ignoring unknown ids would let exactly the restacked evidence commits through.
