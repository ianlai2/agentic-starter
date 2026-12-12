## Decisions

1. **Where each field is read** (the lint that every approved field is applied, `unread_fields`, names these):
   - `hypothesis`: `parse_preregistration` (present, a string, one line, 1 to 300 characters after trimming); the verifier's input; the human's question.
   - `baseline`: `parse_preregistration` (a non-empty name); the proposer gate (registered at the base); the job (`--baseline`); `bind` (the evidence names it, and its command at the base gives the evidence's per-seed values).
2. **One refusal, fixes first.** A missing or malformed field is a parse problem; the proposer gate today stops at the first parse error. It now collects every parse problem and every difference from the registered terms into the one refusal, each led by its fix (`write hypothesis = "<one line>"`, `write baseline = "<one of: default>"`), inside agentgraph's 500-character cut. A test holds the order and the length.
3. **Registered baselines.** `registered_terms` returns the base's baselines as `{name: command}`: `[baselines.<name>] command = "<cmd with {seed}>"`, or the old `baseline = "<cmd>"` as `{"default": cmd}`; both forms, an empty table, a name without a command, or a command without `{seed}` are a ValueError naming the fix, and the gate refuses, failing closed. The kit's `Settings.baseline` becomes `baselines: dict[str, str]`, read the same way.
4. **The kit's evidence step** takes `--baseline NAME`; with one registered baseline it may be left out; with several and none named it refuses. The evidence's `baseline` block gains `"name"`. `check-evidence` refuses a baseline block without a name.
5. **The job** passes the approved name; **bind** reads the name from the approved pre-registration, refuses evidence whose `baseline.name` differs, and re-runs that baseline's command at the base. A name the base doesn't register is a problem (it can't happen after the proposer gate, but bind doesn't trust that).
6. **The question's text.** Before the terms: `Hypothesis: <text>`, then `Baseline: <name>, registered at <base[:12]> as: <command>`, then one sentence: "The verifier is asked to check that the change tests this hypothesis; no code checks it." The approval code covers the text as today.
7. **The verifier's input.** The verifier's instructions carry the approved hypothesis, whole, read by code from the approved pre-registration (never from the implementer's checkout), with the request to fail a change whose diff doesn't test it. The stated limit: that judgment is the verifier agent's, and its verdict is the only record of it.
8. **The brief's block** gains `baseline = "<the only name>"` when the base registers one, or names the choices when it registers several; it carries no hypothesis line, and the brief says to add one in the proposer's own words. The brief's sentence "a block the gate accepts" becomes "a block the gate accepts once you add your hypothesis line".

## Risks

- Every pre-registration in the tests and the toy changes; a missed caller fails at once, which is the point of refusing at once.
- The question grows by three lines; it stays inside what the request file carries (no cut there).
