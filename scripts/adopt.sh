#!/usr/bin/env bash
# Adds this OpenSpec + Superpowers setup to an existing project.
#
#   ./scripts/adopt.sh /path/to/project
#   ./scripts/adopt.sh --with-graph /path/to/project   # plus the opt-in ML kit
#
# Without --with-graph it stays language-agnostic: no Python files are added.
#
# It never overwrites a file that already exists. It tells you what to merge
# by hand instead.

set -euo pipefail

TEMPLATE="$(cd "$(dirname "$0")/.." && pwd)"

# One EXIT trap for everything that must be undone if the script stops early:
# a second `trap ... EXIT` would replace the first.
PROBE_DIR=""
SAVED_CONFIG=""
OPENSPEC_HOME=""      # a throwaway XDG_CONFIG_HOME, so the user's global config is never touched
on_exit() {
  local status=$?
  [[ -n "$PROBE_DIR" ]] && rm -rf "$PROBE_DIR"
  [[ -n "$OPENSPEC_HOME" ]] && rm -rf "$OPENSPEC_HOME"
  if [[ -n "$SAVED_CONFIG" ]]; then
    cp "$SAVED_CONFIG" "$TARGET/openspec/config.yaml"
    rm -f "$SAVED_CONFIG"
  fi
  exit "$status"
}
trap on_exit EXIT
USAGE="usage: adopt.sh [--with-graph] /path/to/project"
WITH_GRAPH=0
TARGET=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --with-graph) WITH_GRAPH=1 ;;
    -h|--help) echo "$USAGE"; exit 0 ;;
    -*) echo "unknown option: $1" >&2; echo "$USAGE" >&2; exit 2 ;;
    *) TARGET="$1" ;;
  esac
  shift
done
[[ -n "$TARGET" ]] || { echo "$USAGE" >&2; exit 2; }
TARGET="$(cd "$TARGET" && pwd)"
TOOLS="claude,codex,opencode,gemini,antigravity,github-copilot,agents"

# Refuse before writing anything if a file adopt (or openspec init) touches is a
# symlink to a missing file: writing through it would create a file outside the
# project. .gitignore is appended to, and openspec/config.yaml is rewritten by
# openspec init and copied back, so any symlink at either is refused.
unsafe=()
for rel in AGENTS.md CLAUDE.md .gitignore .gemini/settings.json \
  scripts/correction-classes.txt openspec/config.yaml; do
  path="$TARGET/$rel"
  if [[ -L "$path" && ! -e "$path" ]]; then
    unsafe+=("$rel is a symlink to a missing file")
  elif [[ "$rel" == .gitignore && -L "$path" ]]; then
    unsafe+=(".gitignore is a symlink, and adopt.sh appends to it")
  elif [[ "$rel" == openspec/config.yaml && -L "$path" ]]; then
    unsafe+=("openspec/config.yaml is a symlink, and openspec init rewrites it")
  fi
done
# A symlinked directory that adopt (or openspec init) writes into would put the
# new files wherever the link points, possibly outside the project.
writes_into=(.agents .agents/skills .claude .claude/skills .gemini openspec openspec/changes scripts)
if [[ $WITH_GRAPH -eq 1 ]]; then
  writes_into+=(openspec/schemas experiments ml_checks graph experiment_graph vendor)
fi
for rel in "${writes_into[@]}"; do
  if [[ -L "$TARGET/$rel" ]]; then
    unsafe+=("$rel is a symlinked directory, and adopt.sh writes into it")
  fi
done
if [[ ${#unsafe[@]} -gt 0 ]]; then
  printf 'adopt.sh: refusing to run, nothing was changed:\n' >&2
  printf '  - %s\n' "${unsafe[@]}" >&2
  echo "Replace the symlink with a regular file or directory (or remove it), then run adopt.sh again." >&2
  exit 1
fi

command -v openspec >/dev/null || { echo "openspec not found: run scripts/install-superpowers.sh first"; exit 1; }
export OPENSPEC_TELEMETRY="${OPENSPEC_TELEMETRY:-0}"

# A path counts as present if it exists or is a symlink, even a dangling one:
# writing through a dangling link would create a file outside the project.
present() { [[ -e "$1" || -L "$1" ]]; }

copy_if_absent() {
  local rel="$1"
  if present "$TARGET/$rel"; then
    echo "  – $rel exists, left alone. Merge from: $TEMPLATE/$rel"
  else
    mkdir -p "$(dirname "$TARGET/$rel")"
    cp "$TEMPLATE/$rel" "$TARGET/$rel"
    echo "  ✓ $rel"
  fi
}

# Windows checkouts (Git Bash without symlink support) turn symlinks into plain
# copies or short text files, and Claude Code can't load skills from those.
# Set AGENTIC_STARTER_NO_SYMLINKS=1 to force copy mode.
symlinks_supported() {
  [[ "${AGENTIC_STARTER_NO_SYMLINKS:-0}" == "1" ]] && return 1
  local probe ok=1
  probe="$(mktemp -d "$TARGET/.adopt-symlink-probe.XXXXXX")"
  PROBE_DIR="$probe"
  mkdir "$probe/dir" && echo ok > "$probe/dir/file"
  if ln -s dir "$probe/link" 2>/dev/null && [[ -L "$probe/link" && -f "$probe/link/file" ]]; then
    ok=0
  fi
  rm -rf "$probe"
  PROBE_DIR=""
  return $ok
}

# Replace OpenSpec-managed .claude/skills links with real copies when symlinks
# don't work here, or when a link is a broken stub.
# Move a path aside to <path>.bak (or .bak.N) instead of deleting it.
move_aside() {
  local path="$1" bak="$1.bak" n=1
  while present "$bak"; do bak="$1.bak.$n"; n=$((n + 1)); done
  mv "$path" "$bak"
  echo "  ! ${path#"$TARGET"/} moved aside to ${bak#"$TARGET"/} (not made by OpenSpec; check and merge)"
}

# openspec init deletes and rewrites skill folders with OpenSpec's names. Before it
# runs, move aside anything under those names that OpenSpec didn't make, so a
# user's own folder or file is kept. OpenSpec's skills say "author: openspec".
protect_user_skills() {
  local dir entry
  for dir in "$TARGET/.claude/skills" "$TARGET/.agents/skills"; do
    [[ -d "$dir" ]] || continue
    for entry in "$dir"/openspec*; do
      present "$entry" || continue
      [[ -L "$entry" ]] && continue
      [[ "$entry" == *.bak || "$entry" == *.bak.* ]] && continue
      if [[ -d "$entry" ]] && grep -qs '^  author: openspec' "$entry/SKILL.md"; then
        continue
      fi
      move_aside "$entry"
    done
  done
}

materialize_claude_skills() {
  local dir="$TARGET/.claude/skills" entry name src
  [[ -d "$dir" ]] || return 0
  for entry in "$dir"/openspec*; do
    [[ -e "$entry" || -L "$entry" ]] || continue
    name="$(basename "$entry")"
    src="$TARGET/.agents/skills/$name"
    [[ -d "$src" ]] || continue
    if [[ $USE_SYMLINKS -eq 1 && -L "$entry" && -f "$entry/SKILL.md" ]]; then
      continue
    fi
    if [[ -d "$entry" && ! -L "$entry" && -f "$entry/SKILL.md" ]]; then
      continue
    fi
    # A symlink holds no data, so it can go; anything real is moved aside.
    if [[ -L "$entry" ]]; then rm -f "$entry"; else move_aside "$entry"; fi
    cp -R "$src" "$entry"
    echo "  ✓ .claude/skills/$name (copied: symlinks unavailable)"
  done
}

# Copy a template folder to a project path, only if the path doesn't exist yet.
copy_dir_if_absent() {
  local src="$1" rel="$2"
  if present "$TARGET/$rel"; then
    echo "  – $rel exists, left alone. Merge from: $src"
    return
  fi
  mkdir -p "$(dirname "$TARGET/$rel")"
  cp -R "$src" "$TARGET/$rel"
  find "$TARGET/$rel" -name __pycache__ -type d -prune -exec rm -rf {} +
  echo "  ✓ $rel"
}

copy_file_if_absent() {
  local src="$1" rel="$2"
  if present "$TARGET/$rel"; then
    echo "  – $rel exists, left alone. Merge from: $src"
    return
  fi
  mkdir -p "$(dirname "$TARGET/$rel")"
  cp "$src" "$TARGET/$rel"
  echo "  ✓ $rel"
}

# Install a skill for every agent: .agents/skills/<name>, plus .claude/skills/<name>
# as a symlink where that works and a copy where it doesn't.
install_skill() {
  local name="$1"
  copy_dir_if_absent "$TEMPLATE/skills/$name" ".agents/skills/$name"
  local link="$TARGET/.claude/skills/$name"
  if [[ -e "$link" || -L "$link" ]]; then
    echo "  – .claude/skills/$name exists, left alone"
    return
  fi
  mkdir -p "$TARGET/.claude/skills"
  if [[ $USE_SYMLINKS -eq 1 ]]; then
    ln -s "../../.agents/skills/$name" "$link"
  else
    cp -R "$TARGET/.agents/skills/$name" "$link"
  fi
  echo "  ✓ .claude/skills/$name"
}

install_graph_extras() {
  local kit="$TEMPLATE/kits/ml"
  echo
  echo "Installing the opt-in ML kit (--with-graph)"
  copy_dir_if_absent "$kit/ml_checks" ml_checks
  copy_file_if_absent "$kit/experiments/README.md" experiments/README.md
  copy_file_if_absent "$kit/experiments/verify.toml" experiments/verify.toml
  copy_dir_if_absent "$kit/openspec/schemas/ml-experiment" openspec/schemas/ml-experiment
  copy_file_if_absent "$TEMPLATE/scripts/governance.py" scripts/governance.py
  copy_file_if_absent "$TEMPLATE/scripts/corrections.py" scripts/corrections.py
  install_skill verify-experiment
  # Python writes __pycache__/ next to ml_checks the first time it runs, and verify
  # would then see an untracked, dirty tree.
  if ! grep -qx '__pycache__/' "$TARGET/.gitignore" 2>/dev/null; then
    printf '\n# Python bytecode (ml_checks)\n__pycache__/\n' >> "$TARGET/.gitignore"
    echo "  ✓ .gitignore: added __pycache__/"
  fi
  if [[ -d "$TEMPLATE/graph" ]]; then
    copy_dir_if_absent "$TEMPLATE/graph" graph
    copy_dir_if_absent "$TEMPLATE/experiment_graph" experiment_graph
    copy_file_if_absent "$TEMPLATE/vendor/graph.json" vendor/graph.json
    copy_file_if_absent "$kit/experiments/routing.toml" experiments/routing.toml
    # The job runner's scratch file and the graph's databases are state, not source.
    local line header=0
    for line in .agentgraph-job.json 'data/agentgraph.db*' 'data/runs.db*'; do
      if ! grep -qxF "$line" "$TARGET/.gitignore" 2>/dev/null; then
        # The leading newline keeps a .gitignore without a final newline intact.
        ((header)) || printf '\n# agentgraph state (--with-graph)\n' >> "$TARGET/.gitignore"
        header=1
        printf '%s\n' "$line" >> "$TARGET/.gitignore"
        echo "  ✓ .gitignore: added $line"
      fi
    done
  else
    echo "note: graph/ arrives with the experiment-graph change; installed the ML kit without it" >&2
  fi
}

USE_SYMLINKS=0
symlinks_supported && USE_SYMLINKS=1

# AGENTS.md for a project: drop template-only paragraphs and start the rule →
# enforcement table empty (the template's rows point at its own scripts/tests).
write_project_agents_md() {
  if present "$TARGET/AGENTS.md"; then
    echo "  – AGENTS.md exists, left alone. Merge from: $TEMPLATE/AGENTS.md"
    return
  fi
  awk '
    /<!-- template-only:start -->/ { skip = 1; next }
    /<!-- template-only:end -->/   { skip = 0; next }
    skip { next }
    /^## Rule → enforcement$/ { intable = 1; print; next }
    intable && /^## / { intable = 0 }
    intable && /^\|/ { rows++; if (rows <= 2) print; next }
    { print }
  ' "$TEMPLATE/AGENTS.md" > "$TARGET/AGENTS.md"
  echo "  ✓ AGENTS.md"
}

echo "Copying instruction files into $TARGET"
write_project_agents_md
copy_if_absent scripts/correction-classes.txt
copy_if_absent .gemini/settings.json
# The copied files are MIT-licensed: keep the template's notice beside them, never in
# place of the project's own LICENSE.
copy_file_if_absent "$TEMPLATE/LICENSE" .agents/AGENTIC-STARTER-LICENSE
if present "$TARGET/CLAUDE.md"; then
  if grep -q '@AGENTS.md' "$TARGET/CLAUDE.md"; then
    echo "  – CLAUDE.md already imports AGENTS.md"
  else
    echo "  – CLAUDE.md exists. Move its content into AGENTS.md, then make CLAUDE.md just: @AGENTS.md"
  fi
else
  cp "$TEMPLATE/CLAUDE.md" "$TARGET/CLAUDE.md"; echo "  ✓ CLAUDE.md"
fi
if ! grep -qx '.worktrees/' "$TARGET/.gitignore" 2>/dev/null; then
  printf '\n# Superpowers git worktrees\n.worktrees/\n' >> "$TARGET/.gitignore"
  echo "  ✓ .gitignore: added .worktrees/"
fi

echo
echo "Setting the OpenSpec workflow profile (adds 'verify' to the core set)"
# OpenSpec reads its profile from a global config only. XDG_CONFIG_HOME takes precedence
# on every platform, so point it at a throwaway folder for these calls: the user's own
# config is never written, even if this script is killed.
OPENSPEC_HOME="$(mktemp -d)"
openspec_xdg="$OPENSPEC_HOME"
# Git Bash: hand node a Windows path, not /tmp/...
command -v cygpath >/dev/null && openspec_xdg="$(cygpath -m "$OPENSPEC_HOME")"
openspec_here() { XDG_CONFIG_HOME="$openspec_xdg" openspec "$@"; }
openspec_here config set profile custom >/dev/null
openspec_here config set workflows '["propose","explore","apply","update","verify","sync","archive"]' >/dev/null

echo "Running openspec init"
had_config=0; present "$TARGET/openspec/config.yaml" && had_config=1
# openspec init rewrites an existing config.yaml; keep the project's own copy.
# The EXIT trap restores it even if init fails.
if [[ $had_config -eq 1 ]]; then
  SAVED_CONFIG="$(mktemp)"
  cp "$TARGET/openspec/config.yaml" "$SAVED_CONFIG"
fi
protect_user_skills
openspec_here init "$TARGET" --tools "$TOOLS" --profile custom --no-copilot-cloud --scope project
rm -rf "$OPENSPEC_HOME"
OPENSPEC_HOME=""
echo "  ✓ global OpenSpec config untouched (init used a temporary one)"
if [[ -n "$SAVED_CONFIG" ]]; then
  cp "$SAVED_CONFIG" "$TARGET/openspec/config.yaml"
  rm -f "$SAVED_CONFIG"
  SAVED_CONFIG=""
fi
materialize_claude_skills

if [[ $had_config -eq 0 ]]; then
  cp "$TEMPLATE/openspec/config.yaml" "$TARGET/openspec/config.yaml"
  echo "  ✓ openspec/config.yaml (context, rules and apply/archive guidance)"
else
  echo "  – openspec/config.yaml existed. Merge rules from: $TEMPLATE/openspec/config.yaml"
fi

if [[ $WITH_GRAPH -eq 1 ]]; then
  install_graph_extras
  if [[ $had_config -eq 0 ]]; then
    sed 's/^schema: spec-driven$/schema: ml-experiment/' "$TARGET/openspec/config.yaml" \
      > "$TARGET/openspec/config.yaml.tmp" && mv "$TARGET/openspec/config.yaml.tmp" "$TARGET/openspec/config.yaml"
    echo "  ✓ openspec/config.yaml: schema: ml-experiment (pre-registration before tasks)"
  else
    echo "  – openspec/config.yaml existed: set 'schema: ml-experiment' yourself to require pre-registration"
  fi
fi

cat <<EOF

Next:
  1. Fill in the "Project" section of $TARGET/AGENTS.md (commands matter most).
  2. Existing codebase? Ask an agent: "use openspec-explore to map the current
     behaviour of <area>, then write it as specs". Do it one area at a time,
     as you touch it. You don't need to spec everything up front.
  3. Commit the new files.
EOF
