## Decisions

1. **One schema for both logs.** `banned-patterns.toml` uses `experiments/banned.toml`'s fields, so `check_banned` reads both and an entry's `enforced_by` must name a test pytest collects or a gate. `first_seen` says where the pattern was first corrected (a change's notes, a CI run).
2. **The template must have its log.** An adopted project may have no `experiments/banned.toml` (nothing banned yet); the template's own `banned-patterns.toml` is required (governance fails without it, or with no entry), because the patterns it lists are already banned by tests.
3. **The gardener only proposes.** A pass reads; what it finds goes into an OpenSpec change or a draft PR with the evidence, for a human.
