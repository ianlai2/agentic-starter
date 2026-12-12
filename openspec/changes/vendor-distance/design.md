## Context

`_behind(upstream, commit, ref)` walks `(ref,)` or `DEFAULT_REFS = ("origin/HEAD", "origin/main", "main")` and counts `commit..name`. CI clones upstream with `git clone --filter=blob:none --no-checkout`, which makes a remote-tracking ref for every upstream branch, so `origin/runner-hardening` exists there.

## Decisions

1. **The record's branch, as the clone has it.** Without `--ref`, the names tried are `origin/<branch>` then `<branch>` (a local checkout of upstream has its branches under their own names). `DEFAULT_REFS` goes.
2. **No branch, or a branch the checkout lacks, is a problem.** The check exits 1 naming it, as it does today when none of the default names exists.
3. **Distance is reported, not judged.** Failing on it would fail every pull request while upstream moves, and only a re-vendor (the owner's decision) could clear it.
