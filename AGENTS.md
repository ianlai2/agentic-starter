# AGENTS.md

Instructions for every coding agent that works in this repo: Claude Code, Codex,
OpenCode, Gemini CLI, Gemini Code Assist, Antigravity, Jules, Copilot, and any
other agent. `CLAUDE.md` and `.gemini/settings.json` point here, so this file is
the single source of truth. Instructions in this file take precedence over skill
defaults (Superpowers says so itself).

## Project

<!-- Fill this in per project. Keep it short; agents can read the code. -->

- **What it is:** TODO, one or two sentences
- **Stack:** TODO
- **Install:** `TODO`
- **Test (all):** `TODO`
- **Test (one file):** `TODO`
- **Lint / typecheck:** `TODO`
- **Build / run:** `TODO`
- **Never do:** TODO (e.g. edit generated files, touch `prod` config)

## How work happens here

This repo is worked on by several different models and agents, often one after
another on the same change. **The repo is the memory, not the chat.**

- `openspec/specs/` is how the system behaves right now.
- `openspec/changes/<change-id>/` is work in progress: `proposal.md`,
  `design.md`, `specs/` (spec deltas), `tasks.md` (the progress tracker), and
  optionally `plan.md` and `notes.md` (see below).

Two tools, two jobs:

- **OpenSpec** owns *what* we build and the plan: proposals, specs, tasks,
  archive.
- **Superpowers** owns *how* we build it: TDD, debugging, review, verification.

### Lifecycle

| Phase | OpenSpec | Superpowers (if installed in your harness) | Output |
|---|---|---|---|
| 1. Explore (optional) | `openspec-explore` | `brainstorming` | Decisions go into the change, not a separate doc |
| 2. Propose | `openspec-propose` | — | `openspec/changes/<id>/` with proposal, design, spec deltas, tasks. **Stop for human review.** |
| 3. Detailed plan (big changes only) | — | `writing-plans` | `openspec/changes/<id>/plan.md` |
| 4. Implement | `openspec-apply-change` | `test-driven-development`, plus `subagent-driven-development` (or `executing-plans` if your harness has no subagents), `systematic-debugging` when stuck | Code, with `tasks.md` ticked as you go |
| 5. Verify | `openspec-verify-change` | `verification-before-completion`, `requesting-code-review` | Green tests, review findings fixed |
| 6. Finish | `openspec-archive-change` | `finishing-a-development-branch` | Specs updated, change archived, branch merged or PR opened |

How to invoke these differs by agent. See the table in `README.md`.

**Each spec scenario names the test that checks it.** In Python, mark the test
with `@pytest.mark.scenario("<scenario name>")`; for a check that only runs in
CI, put `# scenario: <scenario name>` next to the CI step. Projects adopted with
`--with-graph` get a CI check that fails on a finished change whose scenarios
aren't all named, so the spec and its tests can't silently disagree.

### Superpowers overrides for this repo

These override the Superpowers skill defaults:

1. **Don't write to `docs/superpowers/`.** Brainstorming results go into the
   change's `proposal.md` / `design.md` (via `openspec-propose`, or by editing
   them). `writing-plans` saves to `openspec/changes/<id>/plan.md`.
2. **One plan.** `tasks.md` is the progress tracker. If `plan.md` exists, each
   of its tasks says which `tasks.md` item it implements, and you tick
   `tasks.md`, not `plan.md`.
3. **Read before you ask.** If a change folder already exists, read it before
   brainstorming, and don't re-ask questions it already answers.
4. **Small stuff skips ceremony.** Typos, one-line fixes, dependency bumps and
   config tweaks don't need an OpenSpec change or brainstorming. They still need
   a test where one makes sense, and verification.
5. **Worktrees go in `.worktrees/`**, which is gitignored.

### No Superpowers in your harness?

Follow the same discipline by hand: write a failing test first and watch it
fail, write the smallest code that passes, run the full suite before claiming
anything is done, and show the command output as evidence.

## Handoff protocol (switching models or agents)

**Starting a session:**

1. Run `openspec list` to see the changes in progress.
2. Read the change's `proposal.md`, `design.md`, `tasks.md` and `notes.md`
   (and `plan.md` if present) before touching code.
3. Run the test suite so you know the baseline.

**Ending a session, or when you are about to run out of context:**

1. Tick every finished task in `tasks.md`. Only tick a task once its test
   passes.
2. Add an entry to the end of `openspec/changes/<id>/notes.md`:

   ```markdown
   ## YYYY-MM-DD — <agent / model>
   - Done: …
   - Next: … (the exact next task)
   - Watch out: … (failing tests, surprises, decisions made and why)
   ```

3. Commit, with the change id in the message (e.g. `add-auth: task 3.2 token refresh`).

## Review

The final review of a change is done by a model from a **different vendor**
than the one that implemented it, against the change's spec deltas and not just
the diff. Green CI is not a verdict. The reviewer starts fresh, checks the head
SHA, and gives **PASS** or **FAIL**. Record it in the PR's Review section: the
reviewing vendor, the verdict and the head SHA.

If only one vendor is available, record "same vendor (override), cross-vendor
review pending" and get the cross-vendor review before merge.

## Corrections become checks

A correction is anything that had to be fixed after an agent called it done:
review comments, the user's edits, CI failures, and your own failed attempts.

1. **Log it** in the change's `notes.md` under `## Corrections`, as
   `- [class] what happened → what fixed it`. Use a class from
   `scripts/correction-classes.txt`, or add one there if none fits. CI rejects
   unknown classes, because synonyms would dodge rule 2.
2. **The second time a class happens, turn it into a check** in the same
   change. Use the highest layer that works: architecture (make the mistake
   impossible to write), then types, then lint or CI with an error message that
   names the fix, then tests, and docs last. Add a lint first to stop the
   mistake spreading, then clean up.
3. **Prove the check fails** on the real past mistake: reintroduce it, show the
   failure, and record the output in `notes.md` under "Proofs that checks fail".
4. **Add a row** to the table below with that class.

<!-- template-only:start -->
In this template, `scripts/governance.py` runs in CI and fails when a class has
two or more corrections and no row, when a row points at a path or test that
doesn't exist, when a class is unknown, or when a spec scenario of a finished
change names no test. `adopt.sh --with-graph` installs the same check into a
project.
<!-- template-only:end -->

## Rule → enforcement

| Rule | Class | Layer | Enforced by | Proven by |
|---|---|---|---|---|
| A plain `adopt.sh` adds no Python files and no `graph/` | — | test | `scripts/adopt.sh` | `tests/test_adopt.py::test_plain_adopt_adds_no_python_or_graph` |
| `adopt.sh` never modifies a file that already exists | — | test | `scripts/adopt.sh` | `tests/test_adopt.py::test_adopt_preserves_existing_files` |
| Adoption tests check every file `adopt.sh` actually writes, not a hand-picked list | missing-test | test | `tests/test_adopt.py` | `tests/test_adopt.py::test_adopt_never_overwrites_any_file_it_writes`, `tests/test_adopt.py::test_adopted_agents_md_has_empty_enforcement_table` |
| Skills load where symlinks don't work (Windows) | platform | test, CI on windows-latest | `scripts/adopt.sh`, `.github/workflows/ci.yml` | `tests/test_adopt.py::test_copies_when_symlinks_unsupported`, `tests/test_adopt.py::test_skills_are_readable_files` |
| Corrections use a known class | — | CI test | `scripts/corrections.py`, `scripts/correction-classes.txt` | `tests/test_corrections.py::test_unknown_class_message_names_the_fix` |
| A class seen twice gets a check and a row here | — | CI test | `scripts/governance.py` | `tests/test_governance.py::test_repeated_class_needs_row` |
| This table only points at real files and tests | — | CI test | `scripts/governance.py` | `tests/test_governance.py::test_table_paths_exist`, `tests/test_governance.py::test_table_tests_exist` |
| Checks fail closed: input a check can't judge (NaN, empty, never fitted, renamed or uncommitted code) is an error, not a pass | masked-failure | test | `kits/ml/ml_checks/leakage.py`, `kits/ml/ml_checks/regression.py`, `kits/ml/ml_checks/verify.py` | `tests/kit/test_fail_closed.py::test_fail_closed`, `tests/kit/test_fail_closed.py::test_every_check_has_a_fail_closed_case`, `tests/kit/test_verify.py::test_rename_into_runs_is_refused`, `tests/kit/test_verify.py::test_non_finite_metric_is_refused` |
| Every spec scenario names the test that checks it, so a spec and its tests can't silently disagree | spec-contradiction | CI test | `scripts/governance.py` | `tests/test_governance.py::test_scenario_without_a_test_is_reported`, `tests/test_governance.py::test_repo_scenarios_all_name_a_test` |
| Every check, parser and validator fails on empty input and on unparseable input | masked-failure | test | `kits/ml/ml_checks/leakage.py`, `kits/ml/ml_checks/verify.py`, `scripts/governance.py`, `scripts/corrections.py` | `tests/test_empty_and_unparseable.py::test_fails_on_empty_and_unparseable_input`, `tests/test_empty_and_unparseable.py::test_every_check_and_parser_has_both_cases` |
| CI runs the whole suite on Windows and Linux, and a skipped or xfail test fails the run | platform | CI test | `tests/fail_on_skip.py`, `.github/workflows/ci.yml` | `tests/test_fail_on_skip.py::test_skip_fails_the_run_when_flag_is_set`, `tests/test_fail_on_skip.py::test_an_xfail_fails_the_run_when_flag_is_set`, `tests/test_fail_on_skip.py::test_ci_sets_the_flag` |
| Nothing generated gets committed with build output or secrets in it: build folders are gitignored, and evidence redacts secret-looking config values | artifact | test | `.gitignore`, `kits/ml/ml_checks/verify.py` | `tests/test_tooling.py::test_build_outputs_are_gitignored`, `tests/kit/test_verify.py::test_secret_looking_config_values_are_redacted` |
| `verify` settings can't do damage or lose information: cleanup refuses `.git` and tracked paths, and evidence redacts only credential keys, keeping every real setting | config | test | `kits/ml/ml_checks/verify.py` | `tests/kit/test_verify.py::test_cleanup_refuses_git_and_tracked_paths`, `tests/kit/test_verify.py::test_redaction_keeps_hyperparameters_that_mention_tokens` |
| A pre-registration is committed before the code that produced the results, and unchanged since | prereg-order | test | `kits/ml/ml_checks/verify.py` | `tests/kit/test_verify.py::test_preregistration_in_the_same_commit_as_the_code_is_refused`, `tests/kit/test_verify.py::test_preregistration_changed_after_the_runs_is_refused` |
| CI spends minutes only where needed and never skips Windows on a PR: no condition but the docs-only one skips a job or step, the test matrix drops no OS, nothing continues on error, superseded runs are cancelled, pushes run CI on main only, every PR push runs both OSes (no draft or label gate), a PR is judged by its whole diff against its base, only docs-only PRs skip the code jobs, every job has a measured timeout | ci-cost | CI test | `.github/workflows/ci.yml`, `tests/fixtures/ci_draft_gated.yml` | `tests/test_tooling.py::test_ci_keeps_its_cost_controls`, `tests/test_tooling.py::test_the_cost_check_catches_the_old_ci`, `tests/test_tooling.py::test_the_ci_rules_catch_a_test_job_that_skips_windows` |
| No CI job runs into its limit as the suite grows: the test job runs in shards in parallel on each system (`tests/shards.py` puts each test in exactly one, and deals the mutants between three shards by the Windows seconds `tests/mutant_seconds.json` measured, all of one target test's mutants together and the longest group first, to the shard with the least so far), the union of what the shards run, listed as the job runs them, is the whole suite on each system, `TEST_SHARD` is a shard name or `${{ matrix.shard }}`, and a pytest step passes only the arguments an allow-list names, in their forms (`PYTEST_ALLOWED`: a filter, `-o`, `-p` or an unknown option is refused, as is a `PYTEST_ADDOPTS` or `PYTEST_PLUGINS` in the step's or job's env), every limit is at least twice its measured time (`MEASURED`), a run's output names its slowest mutant and each mutant's time, set-up and tear-down included, its call beside it (`shards.mutant_times`; the dealing reads the call), and a "yes" needs every shard green on both systems | ci-limit | CI test, mutant | `.github/workflows/ci.yml`, `tests/shards.py`, `tests/mutant_seconds.json`, `tests/conftest.py`, `scripts/governance.py` | `tests/test_tooling.py::test_ci_keeps_its_cost_controls`, `tests/test_tooling.py::test_each_shard_and_limit_rule_fails_on_its_mutant`, `tests/test_tooling.py::test_a_pytest_step_passes_only_listed_arguments`, `tests/test_tooling.py::test_the_shards_split_the_suite_and_a_missing_test_is_seen`, `tests/test_tooling.py::test_the_long_mutant_runs_come_first_in_their_shard`, `tests/test_tooling.py::test_the_measured_times_come_from_a_runs_log`, `tests/test_tooling.py::test_the_mutant_run_reports_each_mutants_time_and_names_the_slowest`, `tests/test_tooling.py::test_a_real_run_reports_each_mutants_set_up_call_and_tear_down`, `tests/test_tooling.py::test_an_unknown_shard_is_refused`, `tests/test_governance.py::test_the_required_jobs_are_the_ci_workflow_s_jobs` |
| Tests start bash by its full path (`adopt_helpers.bash()`), never by bare name, which on Windows can start WSL's bash | platform | lint test | `tests/adopt_helpers.py` | `tests/test_tooling.py::test_tests_start_bash_by_its_full_path`, `tests/test_tooling.py::test_the_bash_rule_catches_the_windows_mistake` |
| Product code decodes a child process's output with a named encoding (git's as UTF-8), never the locale's codepage, which is cp1252 on Windows | platform | lint test | `kits/ml/ml_checks/verify.py`, `scripts/build_ml_schema.py` | `tests/test_tooling.py::test_product_code_names_the_encoding_of_child_output`, `tests/test_tooling.py::test_the_encoding_rule_catches_the_windows_mistake`, `tests/kit/test_verify.py::test_a_utf8_preregistration_is_read_in_a_non_utf8_locale` |
| Tests replace a `.git` file by deleting it first, never by writing over it in place: Git for Windows creates `.git` hidden, and Windows refuses to open a hidden file for writing | platform | lint test | `tests/test_tooling.py` | `tests/test_tooling.py::test_tests_never_write_over_a_dotgit_in_place`, `tests/test_tooling.py::test_the_dotgit_rule_catches_the_windows_mistake` |
| A PR body answers all 34 checklist items (pass, fail, inconclusive or n/a, each with evidence), has a retro, per-phase metrics, each changed file that judges it named under `## Changes to what judges this PR`, and a Review section (implementing and reviewing vendor, verdict, head), each read whole, never by a prefix or a substring (a verdict is PASS, FAIL or none alone, a vendor line names exactly one known vendor, the head is the full SHA alone, the status line is the not-isolated one, whole, a run is CI's only at the workflow's own path and a test job only by its whole name); while the test gate is not isolated its only status is "Ready to merge: no (test gate not isolated)"; once isolated, a "yes" names the head, a PASS at it from a vendor other than the implementing one, and a CI run in which every job and step ran green on attempt 1 (a green that needed a re-run never counts); CI fails it otherwise | unstated-mechanism | CI check | `scripts/governance.py`, `.github/workflows/pr-body.yml`, `.github/pull_request_template.md` | `tests/test_governance.py::test_the_template_as_written_fails`, `tests/test_governance.py::test_each_gap_in_the_pr_body_is_reported`, `tests/test_governance.py::test_ci_checks_the_pr_body_on_every_edit`, `tests/test_governance.py::test_ready_to_merge_yes_needs_a_green_run_on_both_oses_at_the_head`, `tests/test_governance.py::test_a_green_that_needed_a_re_run_never_counts`, `tests/test_governance.py::test_a_skipped_or_missing_job_is_not_run`, `tests/test_governance.py::test_only_not_ready_is_allowed_while_the_test_gate_is_not_isolated`, `tests/test_governance.py::test_the_review_section_names_vendor_verdict_and_head`, `tests/test_governance.py::test_a_yes_needs_a_reviewer_from_another_vendor`, `tests/test_governance.py::test_a_job_is_green_only_when_every_step_ran_green`, `tests/test_governance.py::test_a_change_to_what_judges_the_pr_must_be_named`, `tests/test_governance.py::test_a_verdict_vendor_head_or_status_counts_only_when_exact`, `tests/test_governance.py::test_a_run_and_its_test_jobs_count_only_by_their_exact_names` |
| Public text names no local home path, email address or whose machine: the PR's added lines (vendored code aside) and its body are checked by the PR-body workflow | docs-drift | CI test | `scripts/public_text.py`, `.github/workflows/pr-body.yml` | `tests/test_public_text.py::test_public_text_finds_what_should_not_be_public`, `tests/test_public_text.py::test_text_with_nothing_private_passes`, `tests/test_public_text.py::test_ci_checks_the_diff_and_the_body` |
| A change's notes report results only as its committed evidence supports them: each run section names its evidence or says none was kept and is called exploratory, and every seed count and metric number in it is recomputed from that evidence, read as committed at HEAD with no repeated seed; an evidence-backed section, or a repo, that compared no claim fails | masked-failure | test | `scripts/notes_evidence.py` | `tests/test_notes_evidence.py::test_the_repo_notes_match_their_committed_evidence`, `tests/test_notes_evidence.py::test_a_claim_the_evidence_contradicts_is_reported`, `tests/test_notes_evidence.py::test_a_repo_with_no_notes_or_no_claims_fails`, `tests/test_notes_evidence.py::test_a_run_section_with_evidence_that_compares_nothing_is_reported`, `tests/test_notes_evidence.py::test_evidence_not_committed_or_changed_since_is_refused` |
| Rewards and ablation read only signed, ordered, ended runs: the runs, and their implementer, arm and seed, come from the one signed plan per run (deleting routing rows hides nothing), a run counts only once the finisher's signed end marker closes it, the latest decisive row decides, a run with a stage that failed to sign is never ended, also after a restart (the failed stage is persisted before `sign` returns, in the registry or the file beside it; when neither can record it, `sign` raises `UnrecordedSign` and the run signs nothing more in that process), nor is a run whose ledger holds fewer stage rows than the registry signed for it (a tail cut before the end), and no signed detail is non-finite (`1e999` included) or not an object; ablation's means take only counted pairs, and a run whose signed plan the routing table doesn't match blocks the proposal | gate-trusts-agent | test | `experiment_graph/routing.py`, `experiment_graph/registry.py`, `experiment_graph/gates.py` | `tests/graph/test_reward_integrity.py::test_credit_follows_the_signed_plan_not_the_routing_table`, `tests/graph/test_reward_integrity.py::test_a_later_failure_outranks_an_earlier_gate_pass`, `tests/graph/test_reward_integrity.py::test_cutting_the_ledger_tail_never_makes_a_pass`, `tests/graph/test_reward_integrity.py::test_a_non_finite_or_misshapen_signed_event_is_refused`, `tests/graph/test_reward_integrity.py::test_deleting_routing_rows_hides_no_signed_failure`, `tests/graph/test_reward_integrity.py::test_a_failed_stage_sign_keeps_an_old_pass_from_counting`, `tests/graph/test_reward_integrity.py::test_a_failed_stage_sign_still_refuses_the_end_marker_after_a_restart`, `tests/graph/test_reward_integrity.py::test_a_ledger_cut_before_the_end_is_refused_after_a_restart`, `tests/graph/test_reward_integrity.py::test_a_failed_sign_that_cant_be_recorded_anywhere_fails_closed`, `tests/graph/test_ablate.py::test_ablation_means_only_over_ended_counted_pairs`, `tests/graph/test_ablate.py::test_deleted_routing_rows_block_the_proposal` |
| The verdict, the check and the gate refuse an alpha the sign-flip test cannot resolve on the path it takes (2**-n exact up to 16 seeds, 1/20001 by Monte Carlo beyond), and the gate's limits equal the kit's; whether p can reach alpha is the test's own p for the differences' sizes, and differences whose sums overflow are refused, as is a difference of two finite metrics that overflows (the kit's reader and the gate's) | masked-failure | test | `kits/ml/ml_checks/stats.py`, `experiment_graph/gates.py` | `tests/kit/test_stats.py::test_an_alpha_the_test_cannot_resolve_is_inconclusive`, `tests/graph/test_gate_inputs.py::test_an_alpha_the_test_cannot_resolve_is_refused`, `tests/graph/test_gate_inputs.py::test_the_gate_and_the_kit_agree_on_what_the_test_can_resolve`, `tests/kit/test_stats.py::test_a_difference_whose_flip_moves_the_sum_past_the_tie_counts`, `tests/kit/test_stats.py::test_finite_differences_whose_sum_overflows_are_refused`, `tests/kit/test_stats.py::test_differences_fail_closed`, `tests/graph/test_gate_inputs.py::test_finite_metrics_whose_difference_overflows_are_refused_by_name` |
| The small-sample line counts what the test counts: it names the non-zero differences the sign-flip test needs, how many there are now of how many seeds, and that a seed whose difference is zero adds none, never a number of seeds alone | unstated-mechanism | test, mutant | `kits/ml/ml_checks/stats.py`, `tests/mutants.toml` | `tests/kit/test_stats.py::test_the_small_sample_sentence_counts_non_zero_differences_not_seeds`, `tests/kit/test_stats.py::test_too_few_seeds` |
| No seed is added to a run after its differences are seen: the small-sample line says the pre-registered seed list was too small, names the non-zero differences needed and seen, and gives a new pre-registration with a longer seed list, fixed before any run, as the remedy, never more seeds in the run, and that only fresh seeds (not in `used_seeds`) can give a confirmatory result; the gate's judge compares exactly the approved seeds, so evidence with more fails it | prereg-order | test, mutant | `kits/ml/ml_checks/stats.py`, `experiment_graph/gates.py`, `tests/mutants.toml` | `tests/kit/test_stats.py::test_the_small_sample_remedy_is_a_new_preregistration_never_added_seeds`, `tests/kit/test_stats.py::test_the_small_sample_remedy_says_only_fresh_seeds_can_confirm`, `tests/graph/test_gate_inputs.py::test_a_job_with_more_seeds_than_approved_is_refused` |
| A seed is confirmatory once: the job records the approved seeds as used in the registry before it runs them (nothing runs if it can't), and the proposer's brief, the proposer gate and the verifier's gate count seeds another run in the same registry recorded, beside `used_seeds`, never the run's own, so a second run on them is refused as confirmatory and labelled exploratory, and a rework round on the run's own seeds is labelled exploratory too; with a ledger key the job also signs its seeds as a ledger row, and the used seeds are read from the table and the signed rows together, so deleting the table's rows makes no seed fresh; the confirmatory path is rehearsed end to end on five fresh seeds (the human asked to approve a confirmatory pre-registration, the control ending inconclusive labelled confirmatory, never "not a confirmed pass") | prereg-order | test, mutant | `experiment_graph/registry.py`, `experiment_graph/gates.py`, `tests/mutants.toml` | `tests/graph/test_experiment_graph.py::test_a_seed_a_run_recorded_as_used_is_not_fresh_again`, `tests/graph/test_experiment_graph.py::test_a_rework_round_on_the_same_seeds_is_exploratory`, `tests/graph/test_reward_integrity.py::test_deleting_the_seeds_table_makes_no_seed_fresh`, `tests/graph/test_live_run.py::test_the_confirmatory_path_is_rehearsed_on_fresh_seeds` |
| A run's used seeds reach `used_seeds` only by a human's commit, and CI holds that commit to it: the end of a bounded live run writes `seeds-used.json` beside its evidence (run, base, the seeds its registry recorded for it, the gate's label, the settings file, the `used_seeds` line that adds them) and its report and end text say the seeds count as used elsewhere only once that line is committed; `scripts/seeds_used.py` fails a commit that adds one while the settings file it names leaves a seed out of `used_seeds` at that commit (each commit since the base, and the head), fails a commit that adds a driver's `report.json` with no record beside it (one made after the earliest commit that added the check; the eight reports committed before it existed aren't held to it, and a test holds them to that list and every seed their runs ran to the toy's `used_seeds`), refuses a record that names a file other than `experiments/verify.toml` or carries the driver's `problem` (the record never raises, so a run never loses its report), and fails closed on a record, settings or list it can't read; the gate reads `used_seeds` only at the approved base, never an evidence folder | prereg-order | CI test, test, mutant | `experiment_graph/live_run.py`, `scripts/seeds_used.py`, `.github/workflows/ci.yml`, `tests/mutants.toml` | `tests/test_seeds_used.py::test_a_commit_adding_evidence_without_its_seeds_in_used_seeds_fails`, `tests/test_seeds_used.py::test_a_record_or_settings_it_cant_read_fails_closed`, `tests/test_seeds_used.py::test_ci_runs_the_seed_record_check`, `tests/test_seeds_used.py::test_a_driver_report_committed_without_its_seed_record_fails`, `tests/test_seeds_used.py::test_a_report_committed_before_the_check_existed_is_not_held_to_it`, `tests/test_seeds_used.py::test_the_reports_the_check_exempts_ran_only_seeds_used_seeds_names`, `tests/graph/test_live_run.py::test_a_seed_record_it_cant_read_never_costs_the_report`, `tests/graph/test_live_run.py::test_the_end_of_a_run_records_the_seeds_its_job_used`, `tests/graph/test_live_run.py::test_the_confirmatory_path_is_rehearsed_on_fresh_seeds`, `tests/graph/test_bind.py::test_the_gate_reads_used_seeds_only_at_the_base_never_an_evidence_folder` |
| Every `ml_checks` module, nested and namespace packages (no `__init__.py`) included, with a public function registers `CHECKS` (so the meta-tests see it) or is named in `NOT_CHECK_MODULES` with a reason | missing-test | test | `tests/kit/test_every_check_is_proven.py` | `tests/kit/test_every_check_is_proven.py::test_every_module_with_public_functions_registers_checks_or_says_why`, `tests/kit/test_every_check_is_proven.py::test_a_module_with_a_public_check_and_no_registration_is_found`, `tests/kit/test_every_check_is_proven.py::test_discovery_finds_a_module_in_a_nested_package`, `tests/kit/test_every_check_is_proven.py::test_discovery_finds_a_module_in_a_namespace_package` |
| Each reserved artifact key in the experiment graph has one writer, named in `gates.WRITERS`: every other node's copy is stripped, and the writer's own output survives | unstated-mechanism | test | `experiment_graph/gates.py` | `tests/graph/test_experiment_graph.py::test_each_reserved_key_has_one_writer` |
| The experiment graph's gate never runs or trusts what the gated agent can write: Python starts only via `gates.trusted_python` (`-P`, trusted tree, trusted cwd), and the evidence's data, baseline and pre-registration are re-checked at the approved base (the job runs the approved baseline by name, the evidence records it, and bind refuses evidence against another or an approved name the base doesn't register); every read site says where its input comes from, and an audited run reads nothing an implementer wrote but its worktree's `.git`, read twice by agentgraph's pointer check, which refuses a tampered one before any git runs there; the files the scoring commands run, and every script under a protected folder's imports, must be protected, and a handoff adds no module where Python imports ahead of an installed one for those commands (a protected script's folder, the root for `-m` and `-c`); and until a probe proves the gate isolated, a run whose checks pass ends "inconclusive (gate not isolated)", never passed; the verifier agent is told to judge the change only, never the gate's isolation, and its fail stands, named with its words | gate-trusts-agent | lint test, test | `experiment_graph/gates.py`, `experiment_graph/bind.py` | `tests/graph/test_experiment_graph.py::test_gates_launch_python_only_from_the_trusted_tree`, `tests/graph/test_experiment_graph.py::test_baseline_and_data_are_the_approved_ones`, `tests/graph/test_experiment_graph.py::test_the_job_runs_the_approved_baseline_by_name`, `tests/graph/test_bind.py::test_evidence_against_another_baseline_is_refused`, `tests/kit/test_verify.py::test_the_evidence_names_the_baseline_it_ran`, `tests/graph/test_gate_reads.py::test_every_read_site_says_where_its_input_comes_from`, `tests/graph/test_gate_reads.py::test_a_run_reads_nothing_an_implementer_wrote`, `tests/graph/test_gate_reads.py::test_the_audit_allows_only_the_pointer_checks_two_reads_of_dotgit`, `tests/graph/test_gate_reads.py::test_a_tampered_dotgit_is_refused_before_any_git_runs_there`, `tests/graph/test_gate_inputs.py::test_the_files_the_scoring_commands_run_must_be_protected`, `tests/graph/test_gate_inputs.py::test_a_root_module_shadows_a_protected_package_run_with_dash_m`, `tests/graph/test_gate_inputs.py::test_a_script_run_by_path_watches_its_own_folder`, `tests/graph/test_isolation.py::test_a_run_whose_checks_pass_ends_inconclusive_when_the_gate_is_not_isolated`, `tests/graph/test_experiment_graph.py::test_the_verifier_is_told_to_judge_the_change_only`, `tests/graph/test_live_run.py::test_a_rehearsed_verifier_that_fails_only_for_isolation_is_named` |
| The human's approval code binds the pre-registration, the run and the base commit (`gates.approval_code`, written by `gates.approval_record`): the question shows the run and base it covers, and an approval typed in another run, carried to another run's board, or made after the base moved approves nothing | unstated-mechanism | test, mutant | `experiment_graph/gates.py`, `experiment_graph/live_run.py`, `tests/mutants.toml` | `tests/graph/test_bind.py::test_the_approval_code_binds_the_run_and_the_base`, `tests/graph/test_bind.py::test_the_right_code_from_another_agent_approves_nothing` |
| What an agent judges or summarises is handed to it by code, whole or as code's digest, never its first part: the verifier gets `git diff <base>..<handoff>` read from the trusted repository (`gates.verifier_diff`) and is told to check that nothing else changed; the finisher gets `gate`, `verdict` and `approval` (`gates.finisher_record`) | unstated-mechanism | test, mutant | `experiment_graph/gates.py`, `experiment_graph/graph.py`, `tests/mutants.toml` | `tests/graph/test_experiment_graph.py::test_the_verifier_is_handed_the_diff_against_the_approved_base`, `tests/graph/test_experiment_graph.py::test_a_diff_too_long_to_hand_over_is_never_cut`, `tests/graph/test_experiment_graph.py::test_a_patch_that_isnt_utf8_is_named_not_shown_or_mangled`, `tests/graph/test_experiment_graph.py::test_the_finisher_is_handed_the_gate_verdict_and_approval_whole`, `tests/graph/test_experiment_graph.py::test_an_artifact_too_long_to_hand_over_is_never_cut`, `tests/graph/test_experiment_graph.py::test_agentgraph_inlines_no_cut_copy_beside_the_finishers_record` |
| Every pre-registration field the human approves is applied by a gate: `[budget]` takes only `max_calls` and `gpu_hours`, each gated agent call spends one of `max_calls` from the registry's ledger, and the job's verify steps stop at the `gpu_hours` left | missing-test | lint test, test | `experiment_graph/gates.py`, `experiment_graph/registry.py` | `tests/graph/test_experiment_graph.py::test_every_preregistration_field_is_applied`, `tests/graph/test_experiment_graph.py::test_a_zero_call_budget_invokes_no_agent_after_approval`, `tests/graph/test_experiment_graph.py::test_the_gpu_hours_budget_stops_the_job` |
| The proposer gate refuses, before the human is asked, a pre-registration whose metric, `min_improvement` or `higher_is_better` differ from any registered file's at HEAD (read with `git show`, never a working copy), or whose seeds differ, as a set, from the `seeds` the project lists (the seeds the job runs), or whose registered terms it can't read, and a `confirmatory = true` one on a seed `used_seeds` marks (no list: every seed used); left out, `confirmatory` is false; the human's question shows each proposed term beside each registered value, the seeds, the used and fresh seeds, and whether it approves an exploratory or a confirmatory pre-registration; the gate and `bind` read the same fenced block; the verifier's gate records the used and fresh seeds and the label (confirmatory only on all-fresh seeds; missing, exploratory), and every outcome from a gate carries it, an exploratory one never a confirmed pass, as does the registry's pass row (a row from before the column reads exploratory); a pre-registration states its `hypothesis` (one printable line, 1 to 300 characters) and names a `baseline` the base registers (`[verify.baselines.<name>]`, or the old `baseline` as `default`, read by the kit and the gate alike), each problem one more fix in the joined refusal; the question shows the hypothesis, the baseline's command at the base and that no code checks the change tests the hypothesis, and the verifier is handed the approved hypothesis whole; before each call the proposer is handed what code reads at the base with that reader (terms, seeds, used and fresh seeds, the run's bound, the baselines, a block the gate accepts once the proposer adds its hypothesis line, to publish without its fence, carrying `confirmatory = true` only when every seed is fresh and the registry was read, with a line that an exploratory run on fresh seeds uses them up), and every difference comes in one refusal whose fixes lead, inside agentgraph's 500-character cut, since each refusal costs a call | gate-trusts-agent | test, mutant | `experiment_graph/gates.py`, `tests/mutants.toml` | `tests/graph/test_experiment_graph.py::test_code_hands_the_proposer_the_registered_terms`, `tests/graph/test_experiment_graph.py::test_the_brief_offers_confirmatory_only_when_every_seed_is_fresh`, `tests/graph/test_experiment_graph.py::test_one_refusal_names_every_difference`, `tests/graph/test_bind.py::test_the_brief_says_when_the_registered_terms_cant_be_read`, `tests/graph/test_live_run.py::test_a_rehearsed_proposer_refused_once_reaches_the_end_within_the_calls`, `tests/graph/test_live_run.py::test_the_runs_twelve_calls_can_all_be_spent`, `tests/graph/test_bind.py::test_a_preregistration_published_inside_its_fence_is_refused_with_the_fix`, `tests/graph/test_experiment_graph.py::test_the_proposer_cant_pre_register_other_terms_than_the_projects`, `tests/graph/test_experiment_graph.py::test_the_human_sees_the_registered_terms_beside_the_proposal`, `tests/graph/test_bind.py::test_registered_terms_the_gate_cant_read_are_refused`, `tests/graph/test_bind.py::test_the_gate_and_bind_read_the_same_block`, `tests/graph/test_bind.py::test_a_preregistration_that_doesnt_say_confirmatory_is_exploratory`, `tests/graph/test_bind.py::test_a_confirmatory_preregistration_on_used_seeds_is_refused`, `tests/graph/test_bind.py::test_seeds_other_than_the_projects_list_are_refused`, `tests/graph/test_experiment_graph.py::test_the_proposer_cant_pre_register_seeds_the_job_wont_run`, `tests/graph/test_experiment_graph.py::test_the_gate_records_seed_freshness_and_labels_the_result`, `tests/graph/test_ledger.py::test_a_pass_row_from_before_labels_reads_as_exploratory`, `tests/graph/test_experiment_graph.py::test_implementer_cannot_change_the_gate`, `tests/graph/test_experiment_graph.py::test_a_preregistration_must_state_its_hypothesis_and_baseline`, `tests/graph/test_experiment_graph.py::test_a_verbatim_copy_of_the_brief_is_refused_once_with_the_hypothesis_fix`, `tests/graph/test_experiment_graph.py::test_a_baseline_registered_only_in_the_working_copy_is_refused`, `tests/graph/test_experiment_graph.py::test_the_question_shows_the_hypothesis_and_the_baselines_command_at_the_base`, `tests/graph/test_experiment_graph.py::test_the_verifier_is_handed_the_approved_hypothesis_whole`, `tests/kit/test_verify.py::test_the_kit_and_the_gate_read_baselines_the_same_way` |
| The bounded live run's driver enforces 900 s and 12 calls itself and ends the whole process tree at either, or at once when the run is dead or stalled with no question open to the human; a run with no finisher outcome, or whose graph process exited, is DEAD, never BLOCKED or NOT APPROVED, unless it stopped on the proposer gate's refusal, which ends REFUSED with the refusal's text; a judge's block carries the judge's line, and the below-threshold case is as expected only on its comparison with the registered bar; at the human gate it enters only the reply it is handed, off the wall clock; it starts only after the child's preflight (`live_child --doctor`) finds nothing in the way, and its whole path is rehearsed in a test where only the model is stood in ("a stand-in may replace the model, nothing else"); a case marked rehearsal-only (the confirmatory one) is refused by the live command before it builds anything | missing-test | test, mutant | `experiment_graph/live_run.py`, `experiment_graph/live_child.py`, `tests/graph/fake_claude.py` | `tests/graph/test_live_run.py::test_the_driver_rehearses_its_real_path_with_only_the_model_stood_in`, `tests/graph/test_live_run.py::test_the_preflight_refuses_to_start_with_the_reason`, `tests/graph/test_live_run.py::test_the_driver_kills_the_whole_tree_at_its_own_limit`, `tests/graph/test_live_run.py::test_a_run_that_died_is_never_reported_as_blocked`, `tests/graph/test_live_run.py::test_a_child_that_exited_is_dead_not_unapproved`, `tests/graph/test_live_run.py::test_the_driver_writes_to_the_graph_only_the_reply_it_was_given`, `tests/graph/test_live_run.py::test_the_below_threshold_case_ends_at_the_threshold_comparison`, `tests/graph/test_live_run.py::test_a_run_the_proposer_gate_refused_ends_refused_by_name`, `tests/graph/test_live_run.py::test_the_rehearsal_refuses_a_proposer_that_lowers_the_threshold`, `tests/graph/test_live_run.py::test_the_live_command_refuses_a_rehearsal_only_case` |
| The live run's project is built from a template commit by one builder (`live_run.build_project`, the toy adopted with `--with-graph`), never by hand, and the rehearsal builds its project with the same builder and runs all three cases through it; the preflight imports the kit and runs the job's `verify doctor` in the clone, as the job does | hand-setup | architecture, test, mutant | `experiment_graph/live_run.py`, `experiment_graph/live_child.py`, `tests/mutants.toml` | `tests/graph/test_live_run.py::test_the_live_project_is_built_from_the_template_commit`, `tests/graph/test_live_run.py::test_the_driver_rehearses_its_real_path_with_only_the_model_stood_in`, `tests/graph/test_live_run.py::test_the_preflight_refuses_to_start_with_the_reason`, `tests/graph/test_live_run.py::test_the_command_line_needs_a_case_a_commit_and_the_agents` |
| `graph/` is vendored only by `scripts/vendor_graph.py vendor`, from a full commit with a different-vendor verdict recorded at it (vendor names compared through governance's one table, so Claude is Anthropic, and a vendor line with no name in it is refused, here and in the PR body) (and the owner's decision for a FAIL); CI's check fails when the recorded commit is missing upstream, the tree differs, or the verdict field is empty, and prints how far behind the pin is | — | CI test | `scripts/vendor_graph.py`, `.github/workflows/ci.yml` | `tests/test_vendor_graph.py::test_one_command_copies_graph_and_records_the_commit_tree_and_verdict`, `tests/test_vendor_graph.py::test_the_check_fails_without_a_usable_different_vendor_verdict`, `tests/test_vendor_graph.py::test_the_check_fails_when_the_recorded_commit_is_missing_upstream`, `tests/test_vendor_graph.py::test_the_check_fails_when_the_tree_does_not_match` |
| The experiment graph's wrappers answer agentgraph's runner checks with what the wrapped runner declares (undeclared is unsafe, no vendor is no vendor); the job declares that it runs agent-written code; no module opts every graph in to `allow_full` or `allow_unprobed` | gate-trusts-agent | test, lint test | `experiment_graph/gates.py` | `tests/graph/test_runner_flags.py::test_the_gate_forwards_what_its_runner_declares`, `tests/graph/test_runner_flags.py::test_an_undeclared_runner_gets_the_unsafe_answer_and_no_vendor`, `tests/graph/test_runner_flags.py::test_the_job_node_declares_that_it_runs_agent_written_code`, `tests/graph/test_runner_flags.py::test_no_graph_opts_in_to_full_or_unprobed_for_everyone` |
| Every mutant in `tests/mutants.toml` still matches its code exactly once and is caught by its test, on every CI run, so a change that moves or duplicates a mutant's code must update the mutant (and the local run before a push includes `tests/test_mutants.py`) | wrong-command | CI test | `tests/mutants.toml`, `tests/test_mutants.py` | `tests/test_mutants.py::test_every_mutant_still_matches_the_code`, `tests/test_mutants.py::test_mutant_is_caught` |
| A mutant counts as caught only when it proves something: the copy is a git repository holding HEAD alone, shallow, so CI's one-commit checkout copies as a full one does, written with no bytecode; its test passes unchanged in that copy; the mutated file still loads (compiles, no new undefined name); and the test then fails by an assertion in the tests or pytest, `pytest.fail`, or an exception named in `expect`, which takes one narrow type and only for a test claiming it never raises; never by a name, syntax or import error or a set-up error; the session must end normally (status 0 or 1, as its session-end hook recorded), so a crash or kill counts for nothing; and the rule is tested on a small repo and by a mutant of the harness; each run is an owned process tree (agentgraph's `ProcessTree`) and, once it ends, the harness ends everything it left (the group or job, and on Linux each process carrying the run's `MUTANT_RUN` marker). Stated limits: the probe sees how the parent test failed, not why a child process it started exited; a POSIX process that starts its own session and drops the marker, or one on macOS, is not ended | masked-failure | CI test, mutant | `tests/test_mutants.py`, `tests/mutant_probe.py`, `tests/mutants.toml` | `tests/test_mutants.py::test_the_copy_is_a_git_repository_at_this_head`, `tests/test_mutants.py::test_the_copy_of_a_shallow_checkout_can_be_cloned`, `tests/test_mutants.py::test_a_mutant_counts_only_when_its_test_fails_by_an_assertion`, `tests/test_mutants.py::test_the_harness_counts_only_real_catches`, `tests/test_mutants.py::test_an_expect_that_could_go_soft_is_refused`, `tests/test_mutants.py::test_a_session_that_did_not_end_normally_counts_for_nothing`, `tests/test_mutants.py::test_a_tests_children_dont_outlive_the_harnesss_run` |
| A push is of a commit whose shards all passed from a depth-1 clone of it with what CI's test step sets and nothing more, recorded against its id (`scripts/prepush.py run`); the opt-in pre-push hook (`scripts/prepush.py install`) refuses any other, and a mutant whose target fails unchanged in the harness's copy is shown with that target's own failure; a hook can be skipped and its record is a local file, so CI on both systems stays the check that counts | masked-failure | test, mutant | `scripts/prepush.py`, `tests/mutant_probe.py`, `tests/test_mutants.py` | `tests/test_prepush.py::test_a_commit_that_fails_only_in_its_whole_shard_is_refused_at_push`, `tests/test_prepush.py::test_a_run_is_green_only_when_every_shard_passes_and_they_add_up`, `tests/test_prepush.py::test_the_hook_allows_only_a_green_record_of_the_pushed_commit`, `tests/test_prepush.py::test_install_leaves_a_hook_it_did_not_write_alone`, `tests/test_prepush.py::test_each_shard_runs_with_what_ci_sets_and_nothing_more`, `tests/test_mutants.py::test_a_target_that_fails_unchanged_is_shown_with_its_own_failure` |
| No test can pass by checking nothing: a test that returns before any check, keeps every assert in a loop that may run zero times, or asserts only that a list built from a name is empty fails the lint (`vacuous_paths`, whose docstring says what it can't see), and so does the lint itself when it reads fewer test files or test functions than its floors (`VACUITY_FLOOR_FILES`, `VACUITY_FLOOR_TESTS`) | masked-failure | lint test | `tests/test_tooling.py` | `tests/test_tooling.py::test_no_test_can_pass_by_checking_nothing`, `tests/test_tooling.py::test_the_vacuous_test_rule_catches_the_past_mistakes`, `tests/test_tooling.py::test_the_vacuity_rule_fails_when_it_reads_too_few_tests` |
| Tests wait for a state, never for time: no sleep, clock read or discarded timed wait in `tests/` outside `tests/waits.py`, whatever the module is imported as; no test asserts a string of fewer than 40 hex digits is absent (commit ids in the text can hold it); a helper process does what the test waits for before it trips what ends it (the kill test's child publishes its pids, then holds until they are read), and a scripted clock moves past a limit only on a state the driver has already had a snapshot of | nondeterminism | CI test, test, mutant | `tests/waits.py`, `tests/graph/test_live_run.py`, `tests/mutants.toml` | `tests/test_tooling.py::test_tests_never_sleep_or_read_the_clock`, `tests/test_tooling.py::test_the_clock_rule_catches_the_old_sleeps`, `tests/test_tooling.py::test_the_clock_rule_catches_aliases_and_timed_waits`, `tests/test_tooling.py::test_no_test_asserts_a_short_hex_string_is_absent`, `tests/test_tooling.py::test_the_hex_absence_rule_catches_the_ci_mistake`, `tests/graph/test_live_run.py::test_a_child_that_trips_its_limit_before_publishing_its_pids_loses_them`, `tests/graph/test_live_run.py::test_a_stall_between_the_drivers_snapshot_and_its_clock_ends_as_a_stall` |
| No commit carries merge-conflict markers (a commit made while a rebase was stopped on a conflict) | wrong-command | CI test | `tests/test_tooling.py` | `tests/test_tooling.py::test_no_conflict_markers_are_committed`, `tests/test_tooling.py::test_the_conflict_lint_catches_the_committed_mistake` |
| Every folder under `openspec/changes/` but `archive/` is a whole change in progress: it has `proposal.md` and is not also archived (a restack onto a branch where the change is archived recreates its folder with only the restacked files) | wrong-command | test | `tests/test_tooling.py` | `tests/test_tooling.py::test_every_change_folder_is_a_whole_change`, `tests/test_tooling.py::test_the_change_folder_rule_catches_the_restacked_stray` |
| What went wrong in a run is recorded by code in its registry (`reflect.record`): at the finisher's signed end on each of its paths, at the driver's end (a run it ended DEAD: killed at its limit, stalled or dead) and before each proposer brief, which catches what no end saw; each finding is signed under `finding:<run>`, which no run has, before the table holds it (a sign that fails is tried again at the next pass), so a finding, signed or failing to sign, moves no run's credit, and deleting the table hides nothing signed; its classes are parsed from the gate's own refusal, also when agentgraph's cut took its `; why:`; the brief shows the 10 latest findings of other runs, newest first, each line whole only when it is one printable line under 500 characters (agentgraph keeps a detail's first 500, so one of 500 may be cut) and named otherwise, how many more, each class seen in two runs marked and tagged with a banned entry that names it, the entries read at the base, and no code fence; reflect's proposal marks the same repeats with the fix order (architecture, types, lint or CI, tests, docs); each `experiments/banned.toml` entry names a test or gate that exists, or governance fails | unstated-mechanism | test, mutant, CI test | `experiment_graph/reflect.py`, `experiment_graph/registry.py`, `experiment_graph/gates.py`, `experiment_graph/live_run.py`, `scripts/governance.py`, `tests/mutants.toml` | `tests/graph/test_findings.py::test_a_refused_run_leaves_a_finding_with_its_class`, `tests/graph/test_findings.py::test_the_finisher_records_the_runs_findings_at_its_end`, `tests/graph/test_findings.py::test_every_signed_end_of_the_finisher_records_the_findings`, `tests/graph/test_findings.py::test_the_class_parse_holds_to_the_gates_own_refusal`, `tests/graph/test_findings.py::test_a_refusal_cut_before_its_why_still_names_its_terms`, `tests/graph/test_findings.py::test_the_driver_records_how_it_ended_a_run_with_no_finisher`, `tests/graph/test_findings.py::test_the_next_runs_brief_shows_the_refusal_whole`, `tests/graph/test_findings.py::test_a_finding_signed_or_not_moves_no_credit`, `tests/graph/test_findings.py::test_deleting_the_findings_table_hides_nothing_signed`, `tests/graph/test_findings.py::test_the_brief_shows_at_most_ten_and_says_how_many_more`, `tests/graph/test_findings.py::test_a_line_too_long_or_of_several_lines_is_named_never_cut`, `tests/graph/test_findings.py::test_a_class_seen_in_two_runs_is_marked_as_a_repeat`, `tests/graph/test_findings.py::test_the_brief_lists_the_banned_entries_at_the_base_and_tags_a_finding`, `tests/graph/test_reflect.py::test_the_proposal_marks_a_repeated_class_with_the_fix_order`, `tests/test_governance.py::test_a_banned_entry_naming_a_test_that_doesnt_exist_fails`, `tests/test_governance.py::test_each_gap_in_a_banned_entry_is_reported` |
| PRs record the reviewer's vendor, verdict and head SHA | — | template, CI test | `.github/pull_request_template.md` | `tests/test_governance.py::test_pr_template_has_review_fields` |

## Orchestrated mode

> **Don't run the graph with real agent CLIs yet.** `graph/` is vendored at
> upstream's `runner-hardening` (`56005bb`, see `vendor/graph.json`), with open findings:
> the different-vendor verdict at that commit is FAIL, and it was vendored on the owner's
> decision of 2026-12-10. Only `claude` on Linux was ever cleared; the other CLIs and
> Windows are unverified. Run it with scripted or replay runners until a human says
> otherwise. Unless you pass `live_agents=True`,
> `experiment_graph.graph.build` allows only offline runners (upstream's `ScriptedRunner`,
> or a class you name in `offline_runners=(...)`; a runner's own claim counts for
> nothing) and refuses the rest.

`adopt.sh --with-graph` adds an opt-in orchestrator, `graph/`, that drives
terminal coding agents (`claude -p`, `codex exec`, `gemini -p`,
`opencode run`) through a fixed experiment lifecycle: coordinator → proposer →
human gate → implementer → job runner → verifier → finisher, with `reflect`
running afterwards. It makes no LLM API calls itself. `graph/` is vendored:
never edit it here; fix it upstream and re-vendor. The lifecycle and its gates
live in `experiment_graph/` (`graph.build`, `gates.py`), and
`python -m experiment_graph.reflect --runs data/runs.db` proposes fixes from
the run records. Re-vendor only with `python scripts/vendor_graph.py vendor` (a full
commit, the different-vendor verdict at it and where it is posted, and the owner's
decision for a FAIL); CI's `graph` job runs `scripts/vendor_graph.py check`.

No gate is isolated yet, so a run whose checks all pass stops at agentgraph's human gate
(`awaiting_acceptance`) and ends `accepted` or `failed`, never `done`; every graph with
the job node needs `Limits(allow_full=True)`, because the job runs the implementer's
commit. `gates.run_end` tells a run the gate blocked from one that died.

The bounded live run goes through `python -m experiment_graph.live_run` (one case, 900 s
and 12 calls enforced by the driver, a stalled or dead run ended at once; at the human gate
it writes a request file and enters the reply file as written). A go names a template
commit and nothing else: the driver builds the project from it (`build_project`: the toy,
its pre-registration committed first, adopted with that commit's `adopt.sh --with-graph`),
the same builder the rehearsal test uses, and clones it. It first runs the child's
preflight (`live_child --doctor`, which also imports the kit and runs `verify doctor` in
the clone as the job does) and refuses to start, with the reason, if anything is in the
way. Only on a human's yes.

Routing and ablation read only the ledger the gates sign (`runs.db`'s `ledger` table,
HMAC-SHA256 with a key file you create, 32+ random bytes). Keep both the registry and
the key outside any git work tree (for example `~/.local/state/<project>/`): they are
refused inside one, where an implementer's worktree could write or sign its own reward.
The commands below take them with `--runs` and `--key`.

- `python -m experiment_graph.metrics --runs data/runs.db [--json]`: calls,
  refusals, tokens, wall time and gate pass rate per role and runner.
- `experiment_graph.routing` (`plan`, `record`, `factory`, for a launcher you write)
  draws a run's implementer from the shares in `experiments/routing.toml` with a seed,
  and reads no results. **The graph doesn't call it: today routing changes no real
  run.** `python -m experiment_graph.routing --runs ... --key ...` only proposes a
  change of shares as an OpenSpec change, within the config's bounds
  (`exploration_floor`, `min_runs`, `max_shift`), counting only implementer-stage
  outcomes; it never edits the config. The verifier is always another vendor, chosen
  by rule, never learned. Each run gets exactly one plan, recorded with its seed and
  code SHA, and only for a run the orchestrator started.
- `python -m experiment_graph.ablate --runs ... --key ...` pairs runs with a component
  switched off (an ablation arm in the routing plan) with normal runs of the same seed
  and implementer, and only proposes an OpenSpec change. `graph.build(arm=...)`
  records the arm but switches nothing off yet. Schedule it yourself if you want it.

Climb the trust ladder in order and don't skip a rung:

1. **One agent, by hand.** Use the normal lifecycle above until the project's
   verification skill (for ML, `verify-experiment`) passes end to end.
2. **One agent plus parallel helpers,** once step 1 is reliable.
3. **The graph,** once both are reliable.

Rules that hold in orchestrated mode:

- Gates are code, not prose. The verifier must be a different vendor from the
  implementer unless `--allow-same-vendor` is passed for single-CLI testing.
- The graph never merges, deploys, force-pushes or deletes. It stops at
  merge-ready and waits for a human.
- `reflect` only proposes fixes, as OpenSpec changes behind a human gate. It
  never applies anything itself. What went wrong in each run is recorded by code in
  the registry (`runs.db`'s `findings`, signed, moving no run's credit) and shown in
  the next proposer's brief; `experiments/banned.toml` entries are committed by a
  human, each naming the test or gate that enforces it, or governance fails.

## Conventions

- Commit messages: `<change-id>: <what>`, or `chore: …` / `fix: …` for work
  outside a change.
- Don't commit secrets, `.env` files, or anything under `.worktrees/`.
- Before a push, run `python scripts/prepush.py run` (every shard from a depth-1 clone
  of HEAD, as CI checks out, recorded against the commit) and push only a commit it records
  green: a test that passes alone can fail in its whole shard. `python scripts/prepush.py
  install` adds a pre-push hook to your clone that refuses any other commit; nothing installs
  it for you, `git push --no-verify` skips it, and CI on both systems is the check that counts.
- Generated agent files (`.agents/skills/openspec-*`, `.claude/skills/openspec-*`)
  are managed by `openspec update`. Don't hand-edit them.
