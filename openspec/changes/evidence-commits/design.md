## Decisions

1. **Tokens.** Every 40-hex id in the body, and every backticked token of 7 to 39 hex characters with at least one letter and one digit (so a run id, all digits, isn't one). Each is judged on its own line.
2. **Reachable means `git merge-base --is-ancestor <id> <head>`** in the checkout the workflow makes (`fetch-depth: 0`). A token that names a tree or blob here is no commit claim and passes. A token the checkout doesn't hold is judged unreachable: a commit on no branch is never fetched, so CI can't tell it from a typo, and both need words.
3. **The words are fixed**: "not reachable from the head" or "not a commit of this repository", on the token's line. A reason can follow them.
4. **The evidence index is checked from data, not git.** The test job's checkout is shallow, so the test reads each `report.json`'s `template_sha` and `clone_sha` and the index's table; whether a listed commit is on a branch was stated once, by hand, from a full clone, with the date.
