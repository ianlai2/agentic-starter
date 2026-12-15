# template-adoption Specification

## Purpose

How `scripts/adopt.sh` adds the agentic-starter setup to an existing project, with and without the opt-in `--with-graph` ML and orchestration extras.

## Requirements

### Requirement: Plain adoption is language-agnostic
Running `adopt.sh` without `--with-graph` SHALL add no Python files, no `graph/` directory, no `ml_checks/` directory, no `experiments/` directory and no `ml-experiment` schema to the target project.

#### Scenario: Adopt without the flag
- **GIVEN** an empty git repository
- **WHEN** `adopt.sh <repo>` runs
- **THEN** no file ending in `.py`, `.pyi` or `.ipynb` exists in the repository
- **AND** none of `graph/`, `ml_checks/`, `experiments/` or `openspec/schemas/ml-experiment/` exists

### Requirement: Opt-in adoption adds the ML kit
Running `adopt.sh --with-graph` SHALL add the ML check kit (`ml_checks/`), the experiments map (`experiments/`), the `verify-experiment` skill and the `ml-experiment` OpenSpec schema, and SHALL set `schema: ml-experiment` in a newly created `openspec/config.yaml`.

#### Scenario: Adopt with the flag
- **GIVEN** an empty git repository
- **WHEN** `adopt.sh --with-graph <repo>` runs
- **THEN** `ml_checks/__init__.py`, `experiments/README.md`, `experiments/verify.toml`, `.agents/skills/verify-experiment/SKILL.md` and `openspec/schemas/ml-experiment/schema.yaml` exist
- **AND** `openspec validate --all` exits 0

#### Scenario: Graph not yet available
- **GIVEN** the template has no `graph/` directory yet
- **WHEN** `adopt.sh --with-graph <repo>` runs
- **THEN** it prints that `graph/` arrives with the `experiment-graph` change and still installs the kit

### Requirement: Adoption never overwrites
`adopt.sh`, with or without `--with-graph`, SHALL NOT modify any file that existed in the target before it ran, with two exceptions: it appends `.worktrees/` (and, with `--with-graph`, `__pycache__/`) to `.gitignore`, and `openspec init` regenerates the OpenSpec-managed skill folders (`.agents/skills/openspec*`, `.claude/skills/openspec*`), which are generated files that `openspec update` also rewrites. Anything under those names that OpenSpec didn't make (no `author: openspec` in its `SKILL.md`) SHALL be moved to `<name>.bak` before `openspec init` runs, never deleted. `adopt.sh` SHALL NOT write the user's global OpenSpec config at all, on success, on failure or when killed: OpenSpec's config commands and `openspec init` run with a temporary `XDG_CONFIG_HOME`. If `adopt.sh` stops with an error, an existing `openspec/config.yaml` SHALL still be restored. Before writing anything, `adopt.sh` SHALL refuse to run if a file it or `openspec init` touches is a symlink to a missing file, or if `.gitignore` is a symlink.

#### Scenario: Existing files are preserved
- **GIVEN** a repository with its own `AGENTS.md`, `experiments/README.md` and `ml_checks/__init__.py`
- **WHEN** `adopt.sh --with-graph <repo>` runs
- **THEN** each of those files is byte-for-byte unchanged
- **AND** the output names each skipped file and the template path to merge from

#### Scenario: Dangling symlink in the target
- **GIVEN** a repository whose `AGENTS.md` is a symlink to a file that doesn't exist
- **WHEN** `adopt.sh <repo>` runs
- **THEN** it exits non-zero, names `AGENTS.md`, and writes nothing, inside or outside the repository

#### Scenario: Symlinked directory in the target
- **GIVEN** a repository whose `.claude`, `.agents`, `openspec`, `scripts` or `ml_checks` directory is a symlink
- **WHEN** `adopt.sh --with-graph <repo>` runs
- **THEN** it exits non-zero, names the directory, and writes nothing where the link points

#### Scenario: openspec init fails
- **GIVEN** a repository with its own `openspec/config.yaml`, and an `openspec init` that rewrites it and then fails
- **WHEN** `adopt.sh <repo>` runs
- **THEN** it exits non-zero, the config is byte-for-byte unchanged, and no symlink probe folder is left behind

### Requirement: Skills work where symlinks are unavailable
When the target does not support symlinks (for example a Windows checkout), `adopt.sh` SHALL install `.claude/skills/*` as copied folders, so every installed `SKILL.md` is a readable regular file.

#### Scenario: Adopt on a filesystem without symlinks
- **GIVEN** a target where creating a symlink fails or yields a plain text file
- **WHEN** `adopt.sh --with-graph <repo>` runs
- **THEN** `.claude/skills/verify-experiment/SKILL.md` and each `.claude/skills/openspec-*/SKILL.md` is a regular file whose frontmatter has `name` and `description`

#### Scenario: Adopt on Windows in CI
- **WHEN** the full test suite runs on `windows-latest` under Git Bash
- **THEN** it passes with no skipped tests (CI sets `FAIL_ON_SKIP=1`, so a skip fails the run)

### Requirement: Projects get a project version of AGENTS.md
When the target has no `AGENTS.md`, `adopt.sh` SHALL write one without the template-only paragraphs and with an empty rule → enforcement table (header and separator only), so the table's checker passes in the new project.

#### Scenario: Fresh project table
- **GIVEN** an empty git repository
- **WHEN** `adopt.sh <repo>` runs
- **THEN** the rule → enforcement table in the new `AGENTS.md` has no rows
- **AND** the template's own `AGENTS.md` still has its rows

### Requirement: Adoption's merge decision is proved
`adopt.sh`'s decision of what to do with an entry it finds where it writes SHALL be modelled in Dafny (`Decide` in `proofs/dafny/AdoptMerge.dfy`), and P-tpl-1 SHALL prove that for each merge step it never writes over or removes a user's file or folder, and that anything written at that path afterwards follows moving the entry aside to a `.bak` name. A test SHALL run `adopt.sh`'s own functions on each kind of entry and check they act as `Decide` says, from the table CI regenerates from the Dafny model.

#### Scenario: adopt.sh follows the proved merge decision
- **GIVEN** each of the three merge steps (copy if absent, protect the user's skills, replace skill links with copies) and each kind of entry (none, a link, an OpenSpec skill, a backup, the user's own data)
- **WHEN** `adopt.sh`'s function for that step runs on that entry
- **THEN** it writes, leaves, moves aside or removes the link exactly as `Decide` says; on Windows, where a test can't make a link, the link rows are not run and the test still runs at least twelve
