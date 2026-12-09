# graph-self-tuning notes

## Corrections

- [wrong-command] Rebasing onto experiment-graph `ce60e59` stopped on a conflict in `tests/mutants.toml` (both branches appended mutants). I didn't see it stop, and committed a note in the middle of the rebase, so the conflict markers went in, then a resolution that dropped one `[[mutant]]` header. Caught before push by parsing the file → resolved by hand, parse checked (14 mutants), suite rerun. `tests/test_mutants.py` loads the file at import, so CI would have failed too.

- [masked-failure] Review of the first implementation (blocker 2): rewards counted only finished runs, so a run stopped by the budget, a dead letter or the watchdog vanished instead of counting against its implementer → `metrics.planned_runs` lists every run in the routing table, and an unfinished one is a failure; `test_unfinished_planned_runs_count_as_failures`.
- [masked-failure] Review (blocker 1): `ablate` grouped finished runs only, so an arm whose runs all stopped was invisible, and an ablation arm with no normal arm beside it was "compared" with nothing → every planned arm is shown (planned and finished counts, pass rate over planned), the normal arm is always listed, and every arm, the normal one included, needs `MIN_RUNS` finished runs; `test_an_ablation_without_normal_runs_proposes_nothing`, `test_planned_runs_that_never_finished_are_shown_and_count_as_failed`.
- [gate-trusts-agent] Review: the reward went to the vendor and model the implementer's runner reported → it goes to the implementer the routing plan chose; runs without a plan earn nothing; `test_the_reward_goes_to_the_planned_implementer_not_the_reported_one`.
- [masked-failure] Review: a verifier call that didn't end `ok` could still supply a gate result → only an `ok` verifier call counts; `test_a_verifier_call_that_did_not_end_ok_gives_no_gate_result` (added at wrap-up: the fix had no test until then).
- [config] Review: one run could get two plans (two arms), a candidate could be listed twice, and `"Anthropic "` and `"anthropic"` were different vendors → `routing.record` refuses a second plan and `planned_runs` fails closed on one; `load_config` refuses duplicates; `same_vendor` compares case- and space-insensitively; `test_a_run_planned_twice_is_refused`, `test_duplicate_candidates_are_refused`, `test_vendor_spelling_doesnt_make_a_verifier_independent`.
- [unstated-mechanism] Review: the design didn't say whether ablation runs feed the routing reward → they don't (a component was off), stated in `rewards` and the spec; `test_ablation_runs_earn_no_reward`. And a gate pass with an agent "fail" is a pass for routing, now tested: `test_gate_pass_with_an_agent_fail_is_a_pass`.
- [platform] Windows CI failed at `0c260dc` and `8bf432e`: the conflict-marker lint opened every path `git ls-files` lists, and the tracked symlink `.claude/skills/openspec` is a directory in the Windows checkout, so it raised `PermissionError` → the lint reads only regular tracked files (index mode 100644 or 100755); `test_the_conflict_lint_reads_only_regular_files` (with every tracked name selected: `assert ['link', 'skills/a.md'] == ['skills/a.md']`).
- [masked-failure] Review at `efe2e5a` (fresh reviewer, same vendor), FAIL with one blocker: `rewards` returned nothing while `run_records` was empty or missing, even with plans in the routing table. The orchestrator writes a record only after a call returns, so a run planned while the first run's first call was still going (or killed during it) was ignored, and the same implementer was picked again as "untried". This is the same hole as blocker 2, one step earlier → `rewards` reads the routing table whether or not any run record exists (`metrics.connect(require_records=False)`, and `finished_runs` treats a missing table as none finished); `test_a_plan_counts_before_any_run_record_lands` (empty table, and no table).
- [gate-trusts-agent] Steering's batch-4 review (11:28), defect 3: `data/runs.db` is reachable from an implementer worktree, so an agent can write its own routing reward → **half fixed** (steering's 11:52 heartbeat): `routing.rewards`, `plan` and `record` refuse a registry under any directory holding `.git` (a checkout or a linked worktree), so the reward file can't sit where an implementer works; `test_a_registry_inside_a_git_work_tree_is_refused[main checkout|linked worktree]` (before: `Failed: DID NOT RAISE`), plus a mutant. **Still open (task 6.1b):** rows carry no integrity check, so a process that can write outside the repo (an agent CLI that isn't contained) can still forge them. The reward rows are written by the vendored orchestrator from the gate node's output, and a MAC would need either an upstream change or a gate-written table, which didn't fit.
- [missing-test] The full suite at the stack top failed `test_every_check_and_parser_has_both_cases`: the new public `routing.outside_work_trees` had no empty or unparseable case. I had run only the routing, mutants, tooling, governance and adoption tests before committing → `NOT_APPLICABLE` entries with reasons (it checks where a path is and reads no file).
- [gate-trusts-agent] Steering's batch-5 item 6 (`routing.py:140-169`): rewards came from `run_records`' `gate_result` and the registry, rows with no integrity check → every gate signs its stage outcome to a `ledger` table with HMAC-SHA256 (key file outside every work tree, each row chained to the last), and routing and ablation read only `registry.read_ledger`, which refuses the whole ledger on one bad row; `test_run_records_without_signed_rows_earn_nothing`, `test_a_forged_ledger_row_refuses_the_rewards`, `tests/graph/test_ledger.py`.
- [masked-failure] Steering's batch-5 item 6 (`:158-169`): every unfinished planned run counted against the implementer, including runs the proposer or the human stopped → `routing.outcome` attributes a run to the stage it stopped at (design T2 table); `test_only_implementer_stage_failures_count`.
- [unstated-mechanism] Steering's batch-5 item 6 (`:223`): routing learned on every plan with no bounds and no human gate → `plan` draws from configured shares and reads no results; `propose` writes a bounded OpenSpec change (`exploration_floor`, `min_runs`, `max_shift`, all required) and never edits `routing.toml`; `test_a_plan_reads_no_results`, `test_a_shift_is_proposed_never_applied`, `test_a_shift_stops_at_the_exploration_floor`, `test_too_few_runs_to_propose`.
- [unstated-mechanism] Steering's batch-5 item 6 (`:234`): plans had no seed or code SHA, and `record` accepted any run id → `seed`, `code_sha` and `config_digest` columns; `record` refuses a run the orchestrator's store doesn't have, a non-hex SHA, and an older table; `test_a_plan_is_recorded`, `test_a_plan_for_a_run_that_doesnt_exist_is_refused`, `test_an_old_routing_table_is_refused`.
- [masked-failure] Steering's batch-5 item 6 (`ablate.py`): arms were compared as unpaired groups, means covered passing runs only, and nothing checked an ablation run really ran as its arm → pairs by seed and implementer, reported per implementer, differences over every gated pair, and a run whose signed arm isn't its planned arm is left out; `test_pairs_share_a_seed_and_an_implementer`, `test_the_paired_difference_is_over_every_gated_pair`, `test_a_run_whose_signed_arm_isnt_its_plan_is_left_out`.
- [masked-failure] `reflect` read only `gate_result == "fail"`, so an inconclusive gate with an agent "pass" was no finding → anything but `pass` is a finding; `test_an_inconclusive_gate_is_a_finding`.
- [gate-trusts-agent] Steering's order A1, the routing-rewards occurrence swept with the gate-input inventory: the inventory found seven unlisted read sites here. `ablate` read the routing table's arms and seeds, which aren't signed, from a registry it never checked was outside every work tree, and a handoff could change `experiments/routing.toml` (the shares that decide who gets the next run) → `ablate.compare` refuses a registry inside a work tree (`outside_work_trees`, as `routing.rewards` and `routing.record` do); `declared_protected` adds `experiments/routing.toml` where it exists at the base; each read site's entry in `SOURCES` says why its input is safe; three mutants.

## Proofs that checks fail

- Defect 3: with the old `routing.py`, `test_a_registry_inside_a_git_work_tree_is_refused` fails for both a checkout and a linked worktree (`Failed: DID NOT RAISE`); the location check is a mutant.

- Twice rule, [wrong-command] (the first was experiment-graph's job running the system `python`): `test_no_conflict_markers_are_committed` scans every tracked file for conflict-marker lines and names the fix. On the commit with the markers in `tests/mutants.toml` (seen before the fix by `git grep`: lines 63 and 103), it fails: `AssertionError: merge-conflict markers at ['tests/mutants.toml:63', 'tests/mutants.toml:103']: finish the merge or rebase (git status says which), resolve each file, and check it parses before committing`; `test_the_conflict_lint_catches_the_committed_mistake` keeps that mistake as a fixture. Row added to AGENTS.md.

- Each review fix has a mutant in `tests/mutants.toml`, re-proven in CI by `tests/test_mutants.py`: counting only finished runs, rewarding ablation runs, dropping the always-present normal arm, allowing a second plan, and comparing vendors verbatim. Each mutant makes its named test fail (`14 passed` for the harness, 5 of them this change's).

- `test_a_verifier_call_that_did_not_end_ok_gives_no_gate_result`, with the `outcome == "ok"` condition removed from `metrics.finished_runs`: `AssertionError: assert {('A', 'a1'): (1, 0)} == {('A', 'a1'): (0, 1)}` (a rejected verifier call's `pass` became a reward). It is a mutant in `tests/mutants.toml` too.
- `test_a_plan_counts_before_any_run_record_lands`, before the fix: `assert {} == {('A', 'a1'): (0, 1)}` in both cases (an empty `run_records` table, and none).
- `test_unreached_verifier_is_a_failed_gate`, with a finished run counted as passed unless its gate said `fail`: `FAILED tests/graph/test_metrics.py::test_unreached_verifier_is_a_failed_gate` (a leaky run that never reached the verifier would count as a pass).
- `test_metrics_from_run_records` first asserted 2 verifier calls; the unfinished run reaches the verifier too, so 3 is right. That was a test mistake, not a code mistake.

- `test_reward_ignores_agent_verdicts`, with every `ok` verifier call counted as a pass: `{('A', 'a1'): (3, 0)} == {('A', 'a1'): (0, 3)}`. This is the riskiest assumption in the design: a reward that a cooperative verifier could earn.
- `test_only_same_vendor_verifiers_is_refused` and `test_verifier_is_another_vendor_and_fixed_roles_follow_config`, with the vendor comparison in `_verifier` removed: both fail.

- `test_too_few_runs`, with `MIN_RUNS = 1`: the 3-run arm gets a proposal (`assert PosixPath('…/ablate-2026-12-09/proposal.md') is None`).

- Batch-5 item 6, seen failing first: the new `test_routing.py`, `test_ablate.py`, `test_ledger.py` and `test_reflect.py` run against the old `348c957` code (with only the new ledger module copied in, so they import): `62 failed, 21 passed`. Each fix also has a mutant in `tests/mutants.toml` (15 for item 6: unsigned rewards, forged rows, unchained rows, the stage rule twice, the floor, `min_runs`, record's run check, cross-implementer pairing, the arm check, passing-only means, a refused handoff signed as accepted, reflect's inconclusive gate, ablation rewards, the work-tree check); `tests/test_mutants.py` runs them all.

- Gate-input inventory on this change (steering's order A1, the fourth past occurrence): with `outside_work_trees` taken out of `routing.rewards` (the original routing-rewards mistake, a reward computed from a registry an implementer's worktree could reach), `test_a_registry_inside_a_git_work_tree_is_refused` fails with `Failed: DID NOT RAISE any of (RoutingError, AblationError)`. Before `ablate.compare` had the check, the same test failed on the `ablate` case (it read the copied registry, then refused only for a missing routing table). The inventory test, run after the restack onto experiment-graph, failed with `read sites with no entry in SOURCES: ['metrics.connect: sqlite3.connect', 'registry.Registry.sign: sqlite3.connect', 'registry._key: read_bytes', 'registry.read_ledger: sqlite3.connect', 'routing._run_exists: sqlite3.connect', 'routing.load_config: read_text', 'routing.record: sqlite3.connect']`. `test_the_routing_config_is_protected_where_it_exists` failed before the fix (`assert 'src/score.py' == 'experiments/routing.toml'`).

## Decisions made while user away

- Archived by steering's order C: `openspec archive graph-self-tuning` merged its spec delta into `openspec/specs/`; no later branch edits this change. The user's amendment of 2026-12-09 confirms the routing decision above: routing changes are proposed as human-gated OpenSpec changes, never applied.

- Steering relayed the user's approval of all proposals until 13:00 UTC ("i approve everything until then"), so this change goes from proposal straight to implementation, without stopping for review. Its precondition, steering's end-to-end bar for `experiment-graph`, is recorded in that change's `notes.md`.
- Metrics in upstream's `graph status --json` stay an upstream request: `graph/` is vendored and has one writer.
- Only the implementer is routed by outcome (design T2): routing a verifier by agreement with the gate would learn to pick lenient verifiers.
- The ablation arm is recorded with the routing plan, not on the registry, which holds only passing runs (design T6).
- `routing.rewards` treats a missing `runs.db`, or one with no run records, as no history, so the first run explores. That is the normal state before any run. An unreadable file is still an error. `metrics` stays strict, because a report on nothing is a silent pass.
- `metrics` and `routing` joined the empty-and-unparseable meta-test's parser modules, so every public function in them needs both cases or a stated reason. `metrics.connect`, `summary`, `routing.load_config`, `rewards` and `record` have cases.
- `experiments/routing.toml` is installed by `--with-graph` only when the template has `graph/`, next to `experiment_graph/`. Its vendors are placeholders with `model = "default"` (the CLI's default), so it names no model.
- `reflect`'s folder rule became the public `reflect.new_change(repo, prefix, date, proposal)`, so `ablate` writes its proposal the same way (a new folder, never reused; `skip_specs: true`). The `reflect` tests are unchanged and pass.
- `ablate` with no ablation arm at all reports that and writes nothing, the same as too few runs.
- Rewards now come only from runs routing planned. A `runs.db` with run records but no routing table gives no rewards (as before the first run), because nothing says which implementer the plan chose. A run still in progress when the next plan is made counts as a failure; plans are made one run at a time, so that only happens if two runs overlap.
- `model = "default"` in the routing config is the plan's identity for the CLI's default model. Since rewards no longer read the runner's reported model, a runner reporting `None` for it can't split one candidate in two.
- `routing` stays a library (`plan`, `record`, `factory`), called from your launcher; it has no CLI. The docs now say so.
- Batch 5 (needs your call): an inconclusive gate doesn't count for or against the implementer; a run that handed off and passed verify but never reached a gate result doesn't count (it stopped at the verifier); a gate fail counts against the implementer even when the hypothesis, not the code, was wrong, as in the first version.
- Batch 5 (needs your call): the ledger key is a file you create (32+ random bytes) outside every git work tree; with no key, gates sign nothing and routing and ablation refuse to run. A key readable by an uncontained agent CLI running as your user defeats the check: that is a known limit, in `registry.py`'s docstring and the design.
- Batch 5: `graph.build(arm=...)` only records the arm; no component is switched off by arm yet, so an ablation today compares two labels. Real switches per component are a follow-up.
- `metrics` and `routing` count differently, on purpose. `metrics` describes what happened: the pass rate over *finished* runs, per implementer *as its runner reported it*, including runs nobody planned. `routing` learns only from runs it planned: unfinished ones count as failures, the implementer is the one the plan chose, and ablation runs are left out. So the two numbers can differ for the same implementer. `metrics` is the report; the routing reward is the one that decides.

## Review risks left open (non-blocking, from the review at `efe2e5a`)

- **With a rework loop, the last `ok` verifier row's gate result counts.** If a gate passes, the verifier agent asks for rework, and the reworked job fails before reaching the verifier again, routing still credits the earlier pass. It is always a real, code-made gate pass, not gaming. But a verifier can give an implementer a second attempt, and the docstring "can't lower it any more than raise it" holds only for single-round runs. A verifier or finisher that times out also makes the run unfinished, which is a failure (as the spec requires).
- **"Reward ignores agent verdicts" never stores an agent "pass".** The fixture folds the agent's word into `verdict`, so the guarantee really rests on `VerifierGate` overriding the runner's `gate_result` (experiment-graph).
- **`record` checks, then inserts, without a UNIQUE constraint.** Two concurrent plans for one run can both go in; `planned_runs` then fails closed.
- **A candidate whose only runs were ablation runs** is treated as untried.
- Fixed at wrap-up from the same review:
  - the stale "finished runs" wording in `routing`'s docstring and design T2, T3 and T6;
  - the `routing.toml` header, which named a CLI that doesn't exist;
  - "No normal runs to compare with" now asserts the repo is unchanged.

## 2026-12-09 — Claude Code (Anthropic)
- Done:
  - all tasks;
  - the review blockers on the first implementation;
  - the review blocker at `efe2e5a` (plans before any run record);
  - the Windows fix for the conflict lint;
  - the missing test for `ok`-only verifier calls.
- Next: a cross-vendor review against the spec deltas; the user's call on scheduling `ablate`.
- Watch out: the open risks above.

## 2026-12-09 — Claude Code (Anthropic), after steering's batch-4 review
- Done: defect 3's location half (task 6.1), test-first, after steering's 11:52 heartbeat. Risks 6–9 are recorded as tasks 6.2–6.6.
- Next: task 6.1b (integrity-checked, gate-written reward rows), after experiment-graph's 7.2. This change is not ready to merge until 6.1b is done.
- Watch out: `routing.plan()` has no caller outside tests, so nothing routes real runs yet.

## 2026-12-09 — Claude Code (Anthropic), batch-5 item 6
- Done: tasks 6.1b–6.6 (signed ledger; routing proposed, not applied, with bounds; stage rule; seed/SHA/digest and run check in `record`; paired, stratified ablation from signed rows; `plan` left unwired, with a test that the graph never imports routing). `reflect` treats an inconclusive gate as a finding.
- Next: steering's seven follow-ups from the items 1–5 review (on #3 and #2/#5), then the proposer-gate seed check, then items 7–9.
- Watch out: routing is built and tested but changes no real run; ablation arms switch nothing off yet.

## 2026-12-09 — Claude Code (agentic-starter cloud session), steering's orders A and B
- Done: the reward half of the gate-input inventory (task 6.7); the stack restacked onto the CI change (order B: Windows on every PR push).
- Next: one push of the whole stack; confirm a full green run on stats-verdict's head, Windows included, and quote its id in PR 5's report; then order C (PR template and governance require a retro, per-phase metrics and the 27-item checklist; archive finished OpenSpec changes).
- Watch out: `tests/mutants.toml` and the AGENTS.md table conflict on every restack; resolve with line-anchored markers only (a keep-both helper that matched markers mid-line left one in `tests/test_tooling.py`; the restack was aborted and redone, and every commit was checked for markers).
