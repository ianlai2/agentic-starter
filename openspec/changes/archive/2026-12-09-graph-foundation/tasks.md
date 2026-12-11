# Tasks

Each task names the test that proves it, and the test is written first. Order
follows principle 3: CI and the guarantee tests first, so nothing can spread
before it is checked. Push after each task.

## 1. Tooling and CI first

- [x] 1.1 Add `pyproject.toml` (pytest, ruff, mypy and the kit deps as pinned dev deps; no torch) and `tests/conftest.py` with a `scratch_repo` fixture that isolates `HOME`/`XDG_CONFIG_HOME` and sets `OPENSPEC_TELEMETRY=0`. Test: `tests/test_tooling.py::test_scratch_repo_is_isolated_empty_git_repo`
- [x] 1.2 Add `.github/workflows/ci.yml`: `openspec validate --all` (pinned `@fission-ai/openspec@2.3.0`, Node 22.20+), pytest, ruff, mypy (`kits/`, `scripts/`, `tests/`), shellcheck (`scripts/*.sh`); adopt tests on `ubuntu-latest` and `windows-latest` (Git Bash). Test: each job's command run locally; workflow checked with actionlint (or a recorded substitute)
- [x] 1.3 Language-agnostic guarantee. Test first: `tests/test_adopt.py::test_plain_adopt_adds_no_python_or_graph`. It must pass against today's `adopt.sh`, and fail when a `.py` file is planted in the copy list: prove it once and record the failing output in notes.md
- [x] 1.4 Never-overwrite guarantee for the current files. Test: `tests/test_adopt.py::test_adopt_preserves_existing_files` (hashes every pre-existing file before and after)
- [x] 1.5 Windows: `adopt.sh` copies skills when symlinks aren't supported (D9), including replacing OpenSpec's `.claude` links. Tests: `tests/test_adopt.py::test_skills_are_readable_files` (both platforms), `::test_copies_when_symlinks_unsupported` (forced through an env override)

## 2. Governance checks (before any kit code, so kit work is already under them)

- [x] 2.1 `scripts/correction-classes.txt` (fixed list) and `scripts/corrections.py`: parse `## Corrections` entries across `openspec/changes/**/notes.md`, archive included; count classes; reject unknown classes. Tests: `tests/test_corrections.py` (parsing, archived changes, malformed lines, unknown class message)
- [x] 2.2 AGENTS.md rule → enforcement table plus its checker. Tests: `tests/test_governance.py::test_table_paths_exist`, `::test_table_tests_exist`, each proven to fail on a planted dangling row
- [x] 2.3 Repeated-class rule. Test: `tests/test_governance.py::test_repeated_class_needs_row` (fails with two `[x]` entries and no row; passes with one). Add the `platform` row now: the first correction is already logged
- [x] 2.4 AGENTS.md sections: "Orchestrated mode" (marked as arriving with `experiment-graph`), the "Corrections become checks" procedure, the different-vendor review rule. Add `.github/pull_request_template.md` with fields for vendor, verdict and head SHA. Test: `tests/test_governance.py::test_pr_template_has_review_fields`

- [x] 2.5 Project version of AGENTS.md (D11): `adopt.sh` strips template-only paragraphs and empties the table; README "New project" goes through `adopt.sh`. Test: `tests/test_adopt.py::test_adopted_agents_md_has_empty_enforcement_table`

## 3. ML check kit (`kits/ml/ml_checks/`)

- [x] 3.1 Meta-test first: `tests/kit/test_every_check_is_proven.py` fails if a public check has no test expecting it to fail
- [x] 3.2 Leakage: row/key overlap, group overlap, temporal order, and the `fit_guard` / `assert_fit_excludes` preprocessing guard (D8), with its limits documented. Tests: `tests/kit/test_leakage.py` (scaler fitted before the split, shared patient id, future rows in train, plus clean cases)
- [x] 3.3 Contracts: pandera schema helper, jaxtyping+beartype `shapecheck` decorator, pydantic `RunConfig` base with `extra="forbid"`. Tests: `tests/kit/test_contracts.py` (1-D array into a 2-D annotation, `learnig_rate` typo, schema violation)
- [x] 3.4 Regression and determinism: `assert_golden_metric`, and `assert_deterministic(atol, rtol)`, exact by default. Tests: `tests/kit/test_regression.py` (0.880 vs 0.910±0.005; unseeded RNG; 1e-7 difference passes with atol=1e-6 and fails when exact)
- [x] 3.5 Lazy imports (D10). Test: `tests/kit/test_lazy_imports.py` imports `ml_checks.leakage` in a subprocess with pandera/jaxtyping/beartype/pydantic blocked
- [x] 3.6 Example tests in `ml_checks/examples/` that a project copies. Test: they run green under pytest against a toy dataset

## 4. Experiment verification

- [x] 4.1 `ml_checks.verify` CLI: `doctor`, `launch` (with `launch_timeout`, default 120 s), `drive` (optional `baseline` on the same seeds), `evidence` (`schema_version`, `code_sha`), `check-evidence` (diff since `code_sha` limited to `experiments/runs/`), `cleanup`; evidence JSON schema. Tests: `tests/kit/test_verify.py` (dirty tree; 2 seeds rejected; complete evidence; baseline pairing; committed evidence accepted; code change refused; smoke-run timeout) on a toy project in a scratch repo
- [x] 4.2 `skills/verify-experiment/SKILL.md`, plus `experiments/README.md` and `verify.toml` templates. Test: `tests/test_skill.py` (frontmatter valid; every CLI step named in the skill exists)
- [x] 4.3 `ml-experiment` schema forked from `spec-driven`, with a `preregistration` artifact (`experiment.md`) required by `tasks`. Tests: `tests/test_schema.py::test_tasks_blocked_without_preregistration` (runs `openspec status`), `::test_fork_matches_upstream_except_preregistration`

## 5. Adoption with the flag

- [x] 5.1 `adopt.sh --with-graph`: copy the kit, experiments map, skill (`.claude` copy or link per D9), schema, and the governance check (`scripts/governance.py`, `scripts/corrections.py`); set `schema: ml-experiment` only in a newly created config; when `graph/` is absent, print a notice to stderr and exit 0. Tests: `tests/test_adopt.py::test_with_graph_installs_kit`, `::test_with_graph_never_overwrites`, `::test_with_graph_project_validates`, `::test_with_graph_notice_without_graph`
- [x] 5.2 shellcheck clean. Test: the CI shellcheck job

## 6. Docs

- [x] 6.1 README: "Orchestrated mode and the trust ladder" (one agent until its verification skill passes end to end, then parallel helpers, then the graph), how to use `--with-graph`, and Windows notes. Test: `tests/test_docs.py` (every script flag and skill named in the README exists)

## 7. Verification and retro

- [x] 7.1 Full suite, lint, types and `openspec validate --all` green locally and in CI on the draft PR (both OS)
- [x] 7.2 `openspec-verify-change` against these spec deltas; record gaps in notes.md
- [x] 7.3 Review at the head SHA. Tonight only `claude` is available: record "same vendor (override), cross-vendor review pending" with the SHA in the PR, and don't block
- [x] 7.4 Retro: mine the Corrections; propose any rule or skill edits as principles; put per-phase metrics in the PR (review comments, CI failures by class, reverts, time per task)

## 8. Fixes from the review at d3ee6dd (FAIL)

- [x] 8.1 Windows CI: `test_with_graph_project_validates` resolves `openspec` with `shutil.which` (npm installs `openspec.cmd`); untrack `*.egg-info/`
- [x] 8.2 Checks fail closed on input they can't judge: NaN metric, never-fitted guard, `runs < 2`, empty test set, missing group ids; `fit_guard` covers `fit_predict`, `partial_fit` (accumulating), `fit_resample`; table-driven test plus a meta-test that every check has a fail-closed case
- [x] 8.3 Evidence validity: `--no-renames`; check-evidence refuses a dirty tree outside `experiments/runs/`; `code_sha` must be 40 hex and match its directory; non-finite metrics refused; empty `data` flagged by doctor; missing data path is a `VerifyError`
- [x] 8.4 Cleanup refuses `.git` and git-tracked paths; symlink-escape test
- [x] 8.5 `adopt.sh`: one EXIT trap restores `openspec/config.yaml` and removes the symlink probe on failure; test with a failing fake `openspec`; spec names the regenerated `openspec-*` skill folders as the second exemption
- [x] 8.6 Proven-by meta-test also fails on a public check missing from `CHECKS`; document the remaining can't-detect cases (grandchild processes on timeout, mixed-type group ids, nested config models)
- [x] 8.7 Log corrections, run governance, revise the 7.2 notes, and get a fresh review at the new head
- [x] 8.8 Fixes from the second review at 2c1b993 (PASS): data hashed at drive time and re-checked by evidence and check-evidence (`--skip-data-hash` for CI); tests for empty `data`, changes under `experiments/` outside `runs/` and duplicate seeds; proves-marked tests must expect a failure; NaN tolerance fails; adopt.sh treats dangling symlinks as present; `.gitattributes` keeps `*.sh` LF
- [x] 8.9 Fixes from the delta review at 9c1ed36 (PASS) and Windows CI: adopt refuses before writing if a touched file is a dangling symlink or `.gitignore` is a symlink; proves-marked tests must call the check (or what it returned) inside `pytest.raises`; test that `*.sh` stays LF
- [x] 8.10 `adopt.sh --with-graph` gitignores `__pycache__/`, so `verify doctor` sees a clean tree in an adopted project

## 9. Fixes from steering's code review at 3f759b1 (7 defects, 18 risks)

- [x] 9.1 Defects 1–3: `fit_guard`/`assert_fit_excludes` require a non-empty test set; a fresh 0..n-1 index (after `reset_index`) needs `ids=`; `assert_deterministic` deep-copies each output
- [x] 9.2 Defects 4–5: only the tool's own outputs under `experiments/runs/` are exempt from the dirty check and diff; eval and baseline commands must contain `{seed}`; evidence whose per-seed metrics are all identical is refused
- [x] 9.3 Defects 6–7: the table parser errors on rows it can't parse; corrections under any heading spelling, or in the wrong file, are reported
- [x] 9.4 Meta-test: every public check, parser and validator fails on empty and on unparseable input; table row
- [x] 9.5 Risks 19, 21, 24: adopt never deletes a user's `openspec-*` folder; the global OpenSpec config change is stated plainly; full suite on Windows, failing on unexpected skips
- [x] 9.6 Other risks taken (see notes.md), or recorded as declined with a reason
- [x] 9.7 Batch-2 review (steering) at d69ddaf, items 1–8 and the kit side of item 10: integer row labels need `ids=`; governance reports rows without a leading `|` and empty rows; the meta-test derives its subjects and names each failure; `{seed}` must be an argument; evidence outside the repo is a clear error; adopt never writes the global OpenSpec config; `check-evidence` refuses a pre-registration not committed before `code_sha`. Tests: see notes.md, Proofs (batch-2).
- [x] 9.8 Steering's item 5, PR-body side: every CI job must run green (a skipped job is not run); the Review section is required, and "yes" needs a different-vendor PASS at the head; while the test gate is not isolated only "Ready to merge: no (test gate not isolated)" is allowed; the public-text check runs on the PR's added lines and body (`tests/test_governance.py`, `tests/test_public_text.py`).
- [x] 9.9 Item 5, kit side: `check-evidence` and the verify-experiment skill end `inconclusive (gate not isolated)` (owner decision of 10 Dec; codex round 3 rows 2, 3 on PR 1); rows 4, 8, 9, 10, 11 fixed test-first; scenario markers may hold the other quote; git output is read as UTF-8 in any locale. Tests: see notes.md, Proofs (item 5, kit side).
