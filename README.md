# agentic-starter

A project template for spec-driven development with several AI coding agents.

- **[OpenSpec](https://github.com/Fission-AI/OpenSpec)** keeps the specs, the change proposals and the task list in the repo, so any agent from any provider can pick up where the last one stopped.
- **[Superpowers](https://github.com/obra/superpowers)** makes each agent work with discipline: test-driven development, systematic debugging, code review, verification.

Set up for: Claude Code, Codex CLI, OpenCode, Gemini CLI, Gemini Code Assist, Antigravity, Jules and GitHub Copilot.

## Setup

**Once per computer.** This installs the OpenSpec CLI and Superpowers into each agent it finds:

```bash
./scripts/install-superpowers.sh
```

Codex and OpenCode install plugins from inside the app, so for those two the script prints the steps instead. Use `--dry-run` to see what it would do first.

**New project:** create an empty repo, then run `adopt.sh` on it (below) and fill in the **Project** section of `AGENTS.md`. Don't use GitHub's **Use this template** button: this repo carries its own tests, CI and Python tooling, which a new project shouldn't inherit.

**Existing project:**

```bash
./scripts/adopt.sh /path/to/project
```

It copies the instruction files in, runs `openspec init` for every agent, and never overwrites a file that already exists. It adds no Python or other language-specific files.

**ML projects** add the opt-in kit:

```bash
./scripts/adopt.sh --with-graph /path/to/project
```

This also installs:
- `ml_checks/`: deterministic checks for leakage, data schemas, tensor shapes, run configs, metric regressions and determinism, and `ml_checks.stats` for a paired verdict (bootstrap interval plus exact sign-flip test; it needs at least 5 seeds at `alpha = 0.05` and a declared `higher_is_better`)
- the `verify-experiment` skill and its CLI (`python -m ml_checks.verify`)
- `experiments/` (the map and `verify.toml`)
- the `ml-experiment` OpenSpec schema, which requires a pre-registration (`experiment.md`) before tasks
- the governance check (`scripts/governance.py`)

- the orchestrator: `graph/` (vendored from agentgraph, recorded in `vendor/graph.json`) and `experiment_graph/`, the experiment lifecycle on top of it, with `reflect` (`python -m experiment_graph.reflect --runs data/runs.db`), and self-tuning tools: `metrics` from the run records, and `routing` (`experiments/routing.toml`; proposes, never applies, and isn't wired into the graph) and paired `ablate`, both from the gates' signed ledger (see AGENTS.md, Orchestrated mode)

> **Don't run the graph with real agent CLIs yet.** `graph/` is vendored at
> upstream's `runner-hardening` with open findings (a FAIL verdict at that commit,
> vendored on the owner's decision); only `claude` on Linux was ever cleared, and the
> other CLIs and Windows are unverified.
> Use scripted or replay runners until a human clears live agents; unless you pass
> `live_agents=True`, `build` refuses every runner not marked scripted or replay.

## What's in here

| Path | Purpose |
|---|---|
| `AGENTS.md` | The one instruction file. It holds the lifecycle, the overrides to Superpowers' defaults, and the handoff protocol. Codex, OpenCode, Antigravity, Jules and Copilot read it directly. |
| `CLAUDE.md` | `@AGENTS.md` (an import, so Claude Code reads the same file) |
| `.gemini/settings.json` | Points Gemini CLI at `AGENTS.md` |
| `openspec/config.yaml` | Context and rules added to every proposal, spec, design and task list (test-first tasks, small steps, self-contained artifacts) |
| `openspec/specs/` | How the system behaves now |
| `openspec/changes/<id>/` | Work in progress: proposal, design, spec deltas, `tasks.md`, plus `plan.md` and `notes.md` for handoffs |
| `.agents/skills/openspec-*` | OpenSpec skills. Codex, OpenCode, Gemini CLI, Antigravity and Copilot all read `.agents/skills` |
| `.claude/skills/openspec-*` | Symlinks to the same skills, for Claude Code (copies on Windows, see Notes) |
| `scripts/` | The per-computer installer, `adopt.sh`, and the governance checks (`governance.py`, `corrections.py`, `correction-classes.txt`) |
| `kits/ml/` | The opt-in ML kit that `adopt.sh --with-graph` installs |
| `skills/verify-experiment/` | The experiment verification skill (installed by `--with-graph`) |
| `proofs/`, `scripts/check_proofs.py` | This template's machine-checked properties (Lean, Dafny, TLA+), listed in `proofs/PROPERTIES.md`, and the script that gives the proof verdict (`docs/proof-verification-spec.md`) |
| `global/` | Proof verification as Claude Code behaviour in every repository: a CLAUDE.md section, the `prove` skill and the `proof-gate` Stop hook, installed by `global/install.sh` (see `global/README.md`) |
| `tests/`, `pyproject.toml`, `.github/` | This template's own tests and CI. Not copied into projects |

The OpenSpec skills are project-scoped, so they're committed with the repo. Cloud agents (Jules, Claude Code on the web, Copilot's coding agent) get them without any setup.

## The workflow

```
explore ─► propose ─► [you review] ─► (plan) ─► apply + TDD ─► verify + review ─► archive
```

1. **Explore** (optional): think it through. Superpowers' brainstorming starts on its own when you describe something new.
2. **Propose**: `openspec-propose "add X"` creates `openspec/changes/add-x/`. **Read it and edit it.** This is your main control point.
3. **Plan** (big changes only): ask for Superpowers' `writing-plans`. `AGENTS.md` makes it save to `openspec/changes/<id>/plan.md`.
4. **Apply**: `openspec-apply-change`. Superpowers enforces red/green TDD, and `tasks.md` gets ticked as tasks pass.
5. **Verify**: `openspec-verify-change`, then a code review, ideally by **a different provider**.
6. **Archive**: `openspec-archive-change` merges the spec deltas into `openspec/specs/`.

To switch agents in the middle of a change, end with "write the handoff". The agent ticks `tasks.md` and adds an entry to `notes.md`. Start the next agent with "continue change `<id>`".

### How to invoke it in each agent

| Agent | OpenSpec | Superpowers |
|---|---|---|
| Claude Code | `/openspec-propose add X` | Starts on its own; or `/superpowers:brainstorming` |
| Codex CLI | `$openspec-propose add X` | Starts on its own; or name the skill |
| OpenCode | `/openspec-propose add X` | Starts on its own (skill ids without a prefix, e.g. `brainstorming`) |
| Gemini CLI | `/openspec-propose add X` | Starts on its own (installed as an extension) |
| Antigravity | `/openspec-propose add X` | Starts on its own (installed as a plugin) |
| Copilot (IDE) | `/openspec-propose add X` | Install Superpowers via `copilot plugin` if you want it |
| Jules | "Follow `.agents/skills/openspec-apply-change/SKILL.md` for change `<id>`" | Not available. `AGENTS.md` has the same rules to follow by hand |

### Which agent for which job

This is a starting point; adjust it as you go.

| Job | Use | Why |
|---|---|---|
| Explore and propose | Your strongest reasoning model (top tier in Claude Code, Codex or Gemini CLI) | Planning mistakes cost the most to fix later |
| Implementing a big, careful change | Claude Code or Codex with Superpowers' subagent-driven development | Subagent workflows work best there |
| Implementing everyday tasks | Gemini CLI or Antigravity on your Google AI Pro quota | Lots of quota, and Superpowers works in both |
| Small, well-specified tasks, run in parallel | Jules, one task from `tasks.md` per Jules task, each on its own branch | Runs asynchronously in the cloud, so you can do other work meanwhile |
| Review | A provider that **didn't** write the code | Catches what the author's model misses |

### Jules setup

Jules reads `AGENTS.md` on its own. In the repo's Jules environment settings, add this to the setup script so the OpenSpec skills can run:

```bash
npm install -g @fission-ai/openspec@latest
```

Then run **Run and Snapshot** once.

## Mistakes become checks

When an agent's work has to be corrected, log it in the change's `notes.md`
under `## Corrections` as `- [class] what happened → fix`, using a class from
`scripts/correction-classes.txt`. The second time a class happens, turn it into
a check: lint or a test, proven to fail on the real mistake. Then add a row to
the rule → enforcement table in `AGENTS.md`. In this template (and in
`--with-graph` projects), `scripts/governance.py` enforces this in CI.

## Orchestrated mode and the trust ladder

`graph/`, driven by `experiment_graph/`, runs terminal coding agents through a
fixed experiment lifecycle, with gates in code and a human gate before
implementation (see the warning above: scripted runners only for now). Use it only after the rungs below it are reliable:

1. **One agent, by hand,** following the workflow above, until the
   verification skill (`verify-experiment` for ML) passes end to end.
2. **One agent with parallel helpers,** for independent tasks.
3. **The graph,** once both of those run without surprises.

It never merges, deploys or deletes; it stops at merge-ready.

### What the graph's gate needs from your repo layout

The gate reads `experiments/verify.toml` as committed at the approved base and refuses
to run unless it holds up:

- `protected` lists every file that scores the candidate (scoring scripts, eval config,
  data), as paths from the repo root. Each entry must exist at the base; a directory
  ends with `/` (`data/`), a file doesn't. Every `preregistration` file is protected
  too.
- A protected script may import local modules only if they are protected as well (list
  `utils.py` or `helpers/`). Keep anything a candidate may change, such as model
  settings, in files that aren't listed and that the scoring code doesn't import.
- Beside a protected script a handoff may add only data files (`.csv`, `.json`, `.toml`
  and similar): no modules, directories or symlinks, which Python could import ahead of
  an installed package. No symlink may sit where protected files live; the gate checks
  git's tree modes, so this holds on Windows too.

## Keeping it current

```bash
openspec version --check
```

```bash
openspec update
```

`openspec update` regenerates the skills in `.agents/skills/` after you upgrade the CLI. Superpowers usually updates through each agent's plugin manager. For Gemini CLI, run `gemini extensions update superpowers`. For Antigravity, re-run `agy plugin install https://github.com/obra/superpowers`.

## Notes

- **Windows:** `.claude/skills/` holds symlinks, which a default Windows checkout turns into small text files that Claude Code can't load. `adopt.sh` detects this and copies the skills instead, and CI runs the adoption tests on Windows. In a checkout of this template itself, clone with `git -c core.symlinks=true clone …` (needs Developer Mode), or run `adopt.sh` on your checkout to repair the links.
- **Telemetry:** OpenSpec sends anonymous usage stats; set `OPENSPEC_TELEMETRY=0` to turn them off. Superpowers' optional visual companion loads a logo; set `SUPERPOWERS_DISABLE_TELEMETRY=1` to stop that.
- **Workflows:** this setup uses OpenSpec's core workflows plus `verify`. OpenSpec keeps its workflow profile only in a global, per-machine config, so `adopt.sh` borrows that config for `openspec init` and puts it back unchanged afterwards. `openspec update` regenerates skills from your global profile. To keep `verify` (or add `new`, `continue`, `ff`, `bulk-archive`, `onboard`), set your global profile once with `openspec config profile`; that affects every project on the machine. Then run `openspec update`.

## License

MIT, see [`LICENSE`](LICENSE). The files `adopt.sh` copies into a project (instruction files, skills, scripts, and with `--with-graph` the ML kit and `graph/`) are MIT-licensed too. `adopt.sh` puts a copy of this license at `.agents/AGENTIC-STARTER-LICENSE` in the project, and never writes or changes the project's own `LICENSE`.
