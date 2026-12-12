## Corrections

- [docs-drift] A PR body as published carried the address of the coding agent's session page on a line of its own (the repository and its bodies are public), and the public-text check, run on every body by the PR-body workflow, passed it: it looked for home paths, email addresses and whose-machine phrases only → the check fails on a session-page address or a bare session id, and on an operating system's version on a line with the word "machine"; the body was edited to drop the line, and the bodies and comments of PRs 1 to 5 were read for the same (none).
- [wrong-command] The change to `scripts/public_text.py` was pushed (`ea1d856f`) before PR 5's body named it under "Changes to what judges this PR", so the PR-body run on the push (49033397732) failed, as F53's rule says it must → the body was edited to name it (run 49033434256 green); a change to a judging file gets its body line before the push, not after.

## Proofs that checks fail

- Before the rules (2026-12-12): `tests/test_public_text.py` `5 failed, 12 passed`: the two session-page cases, the two system-version cases and `test_the_body_as_it_was_with_its_session_line_fails`. The check as it was, run on the PR body as it was published (`public_text.py --body`): exit 0.
- With the rules: `17 passed`; the same body: exit 1, `public text: PR body line 148: a session page (an account's page: leave it out of public text): 'claude.ai/code/session_…'` (the id masked here); the bodies of PRs 1 to 5 as they are now: exit 0 each.

## Spec gaps not closed

- Commit messages are not read by the check, and the commits already pushed to this repository's branches carry a `Claude-Session:` trailer with the session page's address. History is not rewritten (no force-push but a lease on one's own branch, and no amending of pushed commits), so those stay; commits from this one on carry no such trailer.
- A machine described in words with no version, and a system version on the line next to "machine" rather than on its line, pass.

## Decisions made while user away

- The rule lives in `scripts/public_text.py`, which the PR-body workflow already runs on every body and on the PR's added lines, rather than in `governance.py --pr-body`: one reader of public text, as the AGENTS row says.
- New commits leave out the `Claude-Session:` trailer, the most conservative reading of "no account details in public text"; the `Co-Authored-By:` line stays. This is the owner's open question, and may be reversed.
