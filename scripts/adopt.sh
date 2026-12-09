#!/usr/bin/env bash
# Adds this OpenSpec + Superpowers setup to an existing project.
#
#   ./scripts/adopt.sh /path/to/project
#
# It never overwrites a file that already exists. It tells you what to merge
# by hand instead.

set -euo pipefail

TEMPLATE="$(cd "$(dirname "$0")/.." && pwd)"
TARGET="${1:?usage: adopt.sh /path/to/project}"
TARGET="$(cd "$TARGET" && pwd)"
TOOLS="claude,codex,opencode,gemini,antigravity,github-copilot,agents"

command -v openspec >/dev/null || { echo "openspec not found: run scripts/install-superpowers.sh first"; exit 1; }
export OPENSPEC_TELEMETRY="${OPENSPEC_TELEMETRY:-0}"

copy_if_absent() {
  local rel="$1"
  if [[ -e "$TARGET/$rel" ]]; then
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
  mkdir "$probe/dir" && echo ok > "$probe/dir/file"
  if ln -s dir "$probe/link" 2>/dev/null && [[ -L "$probe/link" && -f "$probe/link/file" ]]; then
    ok=0
  fi
  rm -rf "$probe"
  return $ok
}

# Replace OpenSpec-managed .claude/skills links with real copies when symlinks
# don't work here, or when a link is a broken stub.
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
    rm -rf "$entry"
    cp -R "$src" "$entry"
    echo "  ✓ .claude/skills/$name (copied: symlinks unavailable)"
  done
}

USE_SYMLINKS=0
symlinks_supported && USE_SYMLINKS=1

# AGENTS.md for a project: drop template-only paragraphs and start the rule →
# enforcement table empty (the template's rows point at its own scripts/tests).
write_project_agents_md() {
  if [[ -e "$TARGET/AGENTS.md" ]]; then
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
if [[ -e "$TARGET/CLAUDE.md" ]]; then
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
openspec config set profile custom >/dev/null
openspec config set workflows '["propose","explore","apply","update","verify","sync","archive"]' >/dev/null

echo "Running openspec init"
had_config=0; [[ -e "$TARGET/openspec/config.yaml" ]] && had_config=1
openspec init "$TARGET" --tools "$TOOLS" --profile custom --no-copilot-cloud --scope project
materialize_claude_skills

if [[ $had_config -eq 0 ]]; then
  cp "$TEMPLATE/openspec/config.yaml" "$TARGET/openspec/config.yaml"
  echo "  ✓ openspec/config.yaml (context, rules and apply/archive guidance)"
else
  echo "  – openspec/config.yaml existed. Merge rules from: $TEMPLATE/openspec/config.yaml"
fi

cat <<EOF

Next:
  1. Fill in the "Project" section of $TARGET/AGENTS.md (commands matter most).
  2. Existing codebase? Ask an agent: "use openspec-explore to map the current
     behaviour of <area>, then write it as specs". Do it one area at a time,
     as you touch it. You don't need to spec everything up front.
  3. Commit the new files.
EOF
