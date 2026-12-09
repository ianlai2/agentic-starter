# Tasks

Each task names the test that proves it, and the test is written first. Order
follows principle 3: CI and the guarantee test first, so nothing can spread
before it is checked.

## 1. Tooling and CI first

- [ ] 1.1 Add `pyproject.toml` (pytest, ruff, mypy and the kit deps as pinned dev deps) and `tests/conftest.py` with a `scratch_repo` fixture. Test: `tests/test_tooling.py::test_scratch_repo_is_empty_git_repo`
- [ ] 1.2 Add `.github/workflows/ci.yml` with jobs: `openspec validate --all`, pytest, ruff, mypy (`kits/`, `scripts/`, `tests/`), shellcheck (`scripts/*.sh`). Test: run each job's command locally; the workflow file passes `actionlint`
- [ ] 1.3 Language-agnostic guarantee. Test first: `tests/test_adopt.py::test_plain_adopt_adds_no_python_or_graph` (must pass against today's `adopt.sh`, and must fail when a `.py` file is planted in the copy list: prove it once, record it in notes.md)
- [ ] 1.4 Never-overwrite guarantee for the current files. Test: `tests/test_adopt.py::test_adopt_preserves_existing_files` (hashes every pre-existing file before and after)

## 2. Governance checks (before any kit code, so kit work is already under them)

- [ ] 2.1 `scripts/corrections.py`: parse `## Corrections` entries across `openspec/changes/**/notes.md`, count classes. Tests: `tests/test_corrections.py` (parsing, archived changes included, malformed lines reported)
- [ ] 2.2 AGENTS.md rule → enforcement table plus its checker. Tests: `tests/test_governance.py::test_table_paths_exist`, `::test_table_tests_exist`, each proven to fail on a planted dangling row
- [ ] 2.3 Repeated-class rule. Tests: `tests/test_governance.py::test_repeated_class_needs_row` (fails with two `[x]` entries and no row; passes with one)
- [ ] 2.4 AGENTS.md sections: "Orchestrated mode" (marked as arriving with `experiment-graph`), "Corrections become checks" procedure, different-vendor review rule. Add `.github/pull_request_template.md` with vendor / verdict / head-SHA fields. Test: `tests/test_governance.py::test_pr_template_has_review_fields`

## 3. ML check kit (`kits/ml/ml_checks/`)

- [ ] 3.1 Meta-test first: `tests/kit/test_every_check_is_proven.py` fails if a public check has no test expecting it to fail
- [ ] 3.2 Leakage: row/key overlap, group overlap, temporal order, preprocessing fitted on test rows. Tests: `tests/kit/test_leakage.py` (scaler-before-split, shared patient id, future rows in train, plus clean cases)
- [ ] 3.3 Contracts: pandera schema helper, jaxtyping+beartype `shapecheck` decorator, pydantic `RunConfig` base with `extra="forbid"`. Tests: `tests/kit/test_contracts.py` (1-D array into a 2-D annotation, `learnig_rate` typo, schema violation)
- [ ] 3.4 Regression and determinism: `assert_golden_metric`, `assert_deterministic`. Tests: `tests/kit/test_regression.py` (0.880 vs 0.910±0.005; unseeded RNG)
- [ ] 3.5 Example tests in `ml_checks/examples/` that a project copies. Test: they run green under pytest against a toy dataset

## 4. Experiment verification

- [ ] 4.1 `ml_checks.verify` CLI with `doctor`, `launch`, `drive`, `evidence`, `cleanup` driven by `verify.toml`; evidence JSON schema. Tests: `tests/kit/test_verify.py` (dirty tree, 2 seeds rejected, evidence complete at HEAD, stale SHA refused) on a toy project in a scratch repo
- [ ] 4.2 `skills/verify-experiment/SKILL.md` and `experiments/README.md` + `verify.toml` templates. Test: `tests/test_skill.py` (frontmatter valid, every CLI step named in the skill exists)
- [ ] 4.3 `ml-experiment` schema forked from `spec-driven` with a `preregistration` artifact (`experiment.md`) required by `tasks`. Tests: `tests/test_schema.py::test_tasks_blocked_without_preregistration` (runs `openspec status`), `::test_fork_matches_upstream_except_preregistration`

## 5. Adoption with the flag

- [ ] 5.1 `adopt.sh --with-graph`: copy kit, experiments map, skill (+ `.claude` symlink), schema; set `schema: ml-experiment` only in a newly created config; print the `graph/` notice. Tests: `tests/test_adopt.py::test_with_graph_installs_kit`, `::test_with_graph_never_overwrites`, `::test_with_graph_project_validates`
- [ ] 5.2 shellcheck clean. Test: CI shellcheck job

## 6. Docs

- [ ] 6.1 README: "Orchestrated mode and the trust ladder" (single agent until its verification skill passes end to end, then parallel helpers, then the graph), and how to use `--with-graph`. Test: `tests/test_docs.py` (every script flag and skill named in the README exists)

## 7. Verification and retro

- [ ] 7.1 Full suite, lint, types, `openspec validate --all` green locally and in CI on the draft PR
- [ ] 7.2 `openspec-verify-change` against these spec deltas; record gaps in notes.md
- [ ] 7.3 Review by a different vendor at the head SHA (PASS/FAIL recorded in the PR)
- [ ] 7.4 Retro: mine Corrections; propose any rule or skill edits as principles; put per-phase metrics in the PR (review comments, CI failures by class, reverts, time per task)
