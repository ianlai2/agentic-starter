## 1. The evidence index

- [x] 1.1 Test first (red in `notes.md`): every `template_sha` and `clone_sha` of a `report.json` under `live-run/` is listed in `live-run/README.md`'s table of commits. A mutant.
- [x] 1.2 The table: each commit, its tree and `graph/` tree, its subject, that it is on no branch (as found from a full clone on 2026-12-12), and the commit with the same subject on `stats-verdict`; the clone commits as the run's own.

## 2. The PR body check

- [x] 2.1 Test first (red in `notes.md`): a body naming a commit on no branch, one the checkout lacks, and one the head holds, in a small repository: the first two named, and passed once their lines say so. A mutant.
- [x] 2.2 `cited_commit_problems` in `governance.py`, called by `--pr-body` with `--head`.

## 3. Records

- [ ] 3.1 The agent-governance spec, the AGENTS PR body row, `notes.md`; PR 5's body passes the new check; the run before a push; one report with head and run.
