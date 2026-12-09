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

It copies the instruction files in, runs `openspec init` for every agent, and never overwrites a file that already exists.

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
| `.claude/skills/openspec-*` | Symlinks to the same skills, for Claude Code |
| `scripts/` | The per-computer installer and the script that adopts this setup into a project |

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

## Keeping it current

```bash
openspec version --check
```

```bash
openspec update
```

`openspec update` regenerates the skills in `.agents/skills/` after you upgrade the CLI. Superpowers usually updates through each agent's plugin manager. For Gemini CLI, run `gemini extensions update superpowers`. For Antigravity, re-run `agy plugin install https://github.com/obra/superpowers`.

## Notes

- **Windows:** `.claude/skills/` holds symlinks. Turn on `git config core.symlinks true` (it needs Developer Mode), or run `openspec init --tools claude --scope project` after cloning to regenerate them.
- **Telemetry:** OpenSpec sends anonymous usage stats; set `OPENSPEC_TELEMETRY=0` to turn them off. Superpowers' optional visual companion loads a logo; set `SUPERPOWERS_DISABLE_TELEMETRY=1` to stop that.
- **Workflows:** this setup uses OpenSpec's core workflows plus `verify`. To add more (`new`, `continue`, `ff`, `bulk-archive`, `onboard`), run `openspec config profile`, then `openspec update`.
