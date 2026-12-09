#!/usr/bin/env bash
# Per-machine setup: installs the OpenSpec CLI and Superpowers for each coding
# agent found on this computer. Run it once per machine, not per project.
# Safe to re-run: it skips what's already installed and prints the steps it
# can't do for you (Codex and OpenCode).
#
#   ./scripts/install-superpowers.sh            # install everything it can
#   ./scripts/install-superpowers.sh --dry-run  # only show what it would do

set -uo pipefail

SUPERPOWERS_REPO="https://github.com/obra/superpowers"
DRY_RUN=0
[[ "${1:-}" == "--dry-run" ]] && DRY_RUN=1

bold() { printf '\n\033[1m%s\033[0m\n' "$*"; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
skip() { printf '  \033[33m–\033[0m %s\n' "$*"; }
todo() { printf '  \033[36m→\033[0m %s\n' "$*"; }
run()  {
  printf '  $ %s\n' "$*"
  if [[ $DRY_RUN -eq 0 ]]; then "$@" || printf '  \033[31m✗ failed (exit %s)\033[0m\n' "$?"; fi
}
has()  { command -v "$1" >/dev/null 2>&1; }

# ---------------------------------------------------------------------------
bold "OpenSpec CLI"
if has openspec; then
  ok "openspec $(openspec --version 2>/dev/null) already installed (update: openspec version --check)"
else
  node_ok=0
  if has node; then
    # The npm package needs Node.js 22.20.0 or newer.
    node -e 'const [a,b]=process.versions.node.split(".").map(Number);process.exit(a>22||(a===22&&b>=20)?0:1)' && node_ok=1
  fi
  if [[ $node_ok -eq 1 ]] && has npm; then
    run npm install -g @fission-ai/openspec@latest
  else
    todo "No Node.js 22.20+, so using the standalone binary installer (installs to ~/.local/bin):"
    printf '  $ curl -fsSL https://raw.githubusercontent.com/Fission-AI/OpenSpec/main/scripts/binary/install.sh | sh\n'
    if [[ $DRY_RUN -eq 0 ]]; then
      curl -fsSL https://raw.githubusercontent.com/Fission-AI/OpenSpec/main/scripts/binary/install.sh | sh
    fi
  fi
fi

# ---------------------------------------------------------------------------
bold "Claude Code"
if has claude; then
  if claude plugin list 2>/dev/null | grep -qi superpowers; then
    ok "Superpowers already installed"
  else
    # Anthropic's official marketplace first; Superpowers' own marketplace as fallback.
    printf '  $ claude plugin install superpowers@claude-plugins-official\n'
    if [[ $DRY_RUN -eq 1 ]] || ! claude plugin install superpowers@claude-plugins-official; then
      [[ $DRY_RUN -eq 0 ]] && todo "Not in the official marketplace here; using obra/superpowers-marketplace"
      run claude plugin marketplace add obra/superpowers-marketplace
      run claude plugin install superpowers@superpowers-marketplace
    fi
  fi
else
  skip "claude not found"
fi

# ---------------------------------------------------------------------------
bold "Gemini CLI"
if has gemini; then
  if gemini extensions list 2>/dev/null | grep -qi superpowers; then
    ok "Superpowers already installed (update: gemini extensions update superpowers)"
  else
    run gemini extensions install "$SUPERPOWERS_REPO"
  fi
else
  skip "gemini not found (install: npm install -g @google/gemini-cli)"
fi

# ---------------------------------------------------------------------------
bold "Antigravity"
if has agy; then
  # Re-running the install also updates it.
  run agy plugin install "$SUPERPOWERS_REPO"
else
  skip "agy not found (open Antigravity and install its command-line tool, then re-run)"
fi

# ---------------------------------------------------------------------------
bold "Codex CLI"
if has codex; then
  todo "Codex installs plugins from inside the app. Run: codex, then type /plugins,"
  todo "search for 'superpowers' and choose Install Plugin."
else
  skip "codex not found"
fi

# ---------------------------------------------------------------------------
bold "OpenCode"
if has opencode; then
  cfg="${XDG_CONFIG_HOME:-$HOME/.config}/opencode/opencode.json"
  if [[ -f "$cfg" ]] && grep -q 'obra/superpowers' "$cfg"; then
    ok "Superpowers already in $cfg"
  else
    todo "Add this to $cfg, then restart OpenCode:"
    todo "  OpenCode 2.0.4 or newer:  \"plugins\": [\"superpowers@git+https://github.com/obra/superpowers.git\"]"
    todo "  OpenCode 1.x:            \"plugin\":  [\"superpowers@git+https://github.com/obra/superpowers.git\"]"
    todo "Your version: $(opencode --version 2>/dev/null || echo unknown)"
  fi
else
  skip "opencode not found"
fi

# ---------------------------------------------------------------------------
bold "Cloud agents (nothing to install here)"
todo "Jules: reads AGENTS.md. Add 'npm install -g @fission-ai/openspec' to its environment setup script."
todo "Superpowers isn't available in Jules; AGENTS.md tells it to follow the same discipline by hand."

bold "Done. Restart any running agent sessions so they pick up the new skills."
