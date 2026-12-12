## Decisions

1. **One schema for both logs.** `banned-patterns.toml` uses `experiments/banned.toml`'s fields, so `check_banned` reads both and an entry's `enforced_by` must name a test pytest collects or a gate. `first_seen` says where the pattern was first corrected (a change's notes, a CI run).
2. **The template must have its log; a project need not.** Governance runs in adopted projects too, which have no `banned-patterns.toml`, so it checks the file when present (as it does `experiments/banned.toml`: a file with no entry fails), and a template test fails when the template's own is missing.
3. **The gardener only proposes.** A pass reads; what it finds goes into an OpenSpec change or a draft PR with the evidence, for a human.
