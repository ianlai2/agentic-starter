## 1. The pin measured against its own branch

- [ ] 1.1 Test first (red in `notes.md`): a clone whose default branch is `main`, a record pinned on a branch 50 commits ahead of the pin: the check says 50 behind that branch; a recorded branch the clone lacks fails the check. A mutant that puts the default branch back.
- [ ] 1.2 `_behind` reads the record's branch: `origin/<branch>`, else `<branch>`; no branch or a missing one is a problem.

## 2. Records

- [ ] 2.1 The experiment-graph spec, the AGENTS vendoring row, `notes.md` (the real distance before and after); the run before a push; one report with head and run.
