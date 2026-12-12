# Notes

## Corrections

## Proofs that checks fail

Expected red before each fix, measured on 2026-12-11 at `ea6e1bd` in a scratch copy of experiment-graph `e29cd635` with only `graph/` replaced (design, "What was measured"). Task 1.2 measures again at the head named at the owner's word; a fix is done only when its red here is seen to turn green there.

- Before change 1 (`parse_commit` for `SHA`): the suite fails at import, `ImportError: cannot import name 'SHA' from 'agentgraph.runners.worktree'`; no test runs.
- Before change 2 (the verifier declares `handoff`), with change 1 shimmed: `graph` shard `6 failed, 69 passed`, all six with `InvalidAction: finisher may not finish the run yet: verifier 'verifier' declares no 'handoff', so its verdict is for no handoff` and the run `dead_lettered`: `test_clean_experiment_end_to_end`, `test_each_reserved_key_has_one_writer`, `test_only_the_finisher_ends_a_run`, and `test_the_gate_records_seed_freshness_and_labels_the_result` in its three cases (the toy: every seed used; fresh seeds, not confirmatory; fresh and confirmatory). In the `live` shard, two of its three failures are this break: `test_each_case_reaches_its_end_with_scoring_protection_on[control-...]` and `test_the_driver_rehearses_its_real_path_with_only_the_model_stood_in[control]` (UNEXPECTED, expected INCONCLUSIVE (gate not isolated)).
- Before change 3 (a FAIL ends `goal_failed`): no red at the pin; the leaky and below-threshold cases still pass, ending `stalled` as today. The red comes from the tests task 2.3 changes first (`goal_failed` with the FAIL's text expected), and from the mutant that lets an agent's `fail` through `Gate.clean`.
- Before change 4 (`dead_lettered` and `timed_out`): the third `live` failure, `test_the_rehearsal_refuses_a_proposer_that_lowers_the_threshold`, ends `NOT APPROVED ... run dead_lettered` instead of REFUSED.
- Before change 5 (the refusal kept whole): no red measured; the test that the REFUSED end carries a refusal over 500 characters whole is written first.
- Not measured: the `rest`, `mutants-1` and `mutants-2` shards, and Windows.

## Spec gaps not closed

- The live evidence (attempts 1 to 4) was produced on agentgraph `56005bb`. Until a live run at the new pin, on the owner's word and a new delegation, the new graph has no live evidence; the rehearsal stands in only the model.

## Decisions made while user away

- 2026-12-12, steering's audit item 4: the proposal names no commit until steering sends one (`ea6e1bd` stays only where it is where the breaks were measured), and lists agentgraph's registry lock (`registry-os-lock`) as change 6, read from that change's proposal on agentgraph's `runner-hardening`; text only, no `graph/` or pin change.

- 2026-12-11: the proposal is committed on stats-verdict, the top of the stack, so that nothing below it moves before the owner's word; it moves to experiment-graph, where `graph/` is vendored, with task 1.3.

## 2026-12-11 — Claude Code (agentic-starter cloud session)

- Done: the proposal, design and tasks, on steering's acceptance of the migration proposal, with steering's four additions (the pin named at the owner's word, the rehearsal task, the live-evidence statement, the two refusals in change 2). The breaks were measured at `ea6e1bd` in a scratch copy (design, "What was measured").
- Next: nothing until the owner's word; then task 1.1.
- Watch out: the candidate may move; read agentgraph's notes at the named head first.
