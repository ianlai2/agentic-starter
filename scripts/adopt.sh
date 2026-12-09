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

echo "Copying instruction files into $TARGET"
copy_if_absent AGENTS.md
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
