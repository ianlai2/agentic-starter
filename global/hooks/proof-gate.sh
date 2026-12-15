#!/usr/bin/env bash
# proof-gate: a Claude Code Stop hook (see global/README.md).
#
# When the repository Claude is working in has proofs (a proofs/ folder, a Lean lakefile,
# a *.tla with a .cfg beside it, or a *.dfy), it runs the proof checker installed beside this
# hook: check_proofs.py on the repository (with proofs/PROPERTIES.md, the full rules 1 to 4;
# without, --any-layout: every checker on what it finds, and the escape-hatch scan). Unless
# that passes, it exits 2 and prints the checker's last lines on stderr, which Claude Code
# hands back to Claude, so the turn goes on until the proofs pass.
#
# A repository with no proofs passes at once. A checker that is needed and not installed is
# reported, never passed: the first stop is blocked with the report; when Claude is stopping
# again after this hook (stop_hook_active) and a missing tool is the only problem, Claude can't
# fix it, so the hook lets the turn end and shows the user that nothing was checked. Claude
# Code itself ends a turn its stop hooks have continued 8 times in a row.
#
# Settings (environment): PROOF_GATE_CHECKER (the checker; default ../proof-gate/
# check_proofs.py beside this hook), PROOF_GATE_CHECKER_TIMEOUT (seconds per checker, 900),
# PROOF_GATE_TLC_TIMEOUT (seconds per TLC run, 600), PROOF_GATE_TAIL (lines shown, 25),
# PROOF_GATE_PYTHON (the Python to run it with; default python3, then python).
# Rule 5, the owner's review of changed statements, belongs to the PR and is not run here.
set -u

input=$(cat 2>/dev/null || true)
here=$(cd "$(dirname "$0")" && pwd)
checker=${PROOF_GATE_CHECKER:-"$here/../proof-gate/check_proofs.py"}
tail_n=${PROOF_GATE_TAIL:-25}

py=""
if [ -n "${PROOF_GATE_PYTHON:-}" ]; then candidates=("$PROOF_GATE_PYTHON"); else candidates=(python3 python); fi
for c in "${candidates[@]}"; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
    py=$(command -v "$c")
    break
  fi
done

# One field of the hook's JSON input, or nothing.
field() {
  if [ -n "$py" ]; then
    printf '%s' "$input" | "$py" -I -c '
import json, sys
try:
    v = json.load(sys.stdin).get(sys.argv[1])
except Exception:
    v = None
sys.stdout.write("" if v is None else (str(v).lower() if isinstance(v, bool) else str(v)))' "$1" 2>/dev/null
  elif command -v jq >/dev/null 2>&1; then
    printf '%s' "$input" | jq -r --arg k "$1" '.[$k] // empty' 2>/dev/null | tr -d '\r'
  fi
}

cwd=$(field cwd)
[ -n "$cwd" ] && [ -d "$cwd" ] || cwd=${CLAUDE_PROJECT_DIR:-$PWD}
again=$(field stop_hook_active)
root=$(git -C "$cwd" rev-parse --show-toplevel 2>/dev/null || (cd "$cwd" && pwd))

has_proofs() {
  [ -d "$root/proofs" ] && return 0
  local f
  while IFS= read -r f; do
    case "$f" in
      *.tla) [ -f "${f%.tla}.cfg" ] && return 0 ;;
      *) return 0 ;;
    esac
  done < <(find "$root" \( -name .git -o -name .lake -o -name lake-packages -o -name node_modules \
      -o -name .venv -o -name venv -o -name .worktrees -o -name .tox \) -prune -o \
      \( -name lakefile.lean -o -name lakefile.toml -o -name '*.dfy' -o -name '*.tla' \) \
      -type f -print 2>/dev/null)
  return 1
}

has_proofs || exit 0

# Let the turn end, telling the user (not Claude) that nothing was checked.
give_up() {
  local msg="proof-gate: $1 The proofs in $root were NOT checked: this work is not verified."
  if [ -n "$py" ]; then
    "$py" -I -c 'import json, sys; print(json.dumps({"systemMessage": sys.argv[1]}))' "$msg"
  else
    printf '{"systemMessage": "%s"}\n' "$(printf '%s' "$msg" | sed 's/["\\]/\\&/g')"
  fi
  exit 0
}

block() {
  printf '%s\n' "$1" >&2
  exit 2
}

if [ -z "$py" ]; then
  [ "$again" = "true" ] && give_up "python 3.10 or later is not installed, so the checker can't run."
  block "proof-gate: this repository has proofs, and python 3.10 or later (python3) is not installed, so they can't be checked. Missing tool: python3. Ask the human to install it; don't call the work done or verified."
fi
if [ ! -f "$checker" ]; then
  [ "$again" = "true" ] && give_up "the checker $checker is missing (reinstall with global/install.sh)."
  block "proof-gate: the proof checker $checker is missing, so the proofs can't be checked. Reinstall it with global/install.sh; don't call the work done or verified."
fi

args=(--root "$root" --checker-timeout "${PROOF_GATE_CHECKER_TIMEOUT:-900}" --tlc-timeout "${PROOF_GATE_TLC_TIMEOUT:-600}")
[ -f "$root/proofs/PROPERTIES.md" ] || args+=(--any-layout)
out=$(cd "$root" && "$py" -I "$checker" "${args[@]}" 2>&1)
code=$?
out=${out//$'\r'/}  # Python on Windows ends its lines with CRLF
[ "$code" -eq 0 ] && exit 0

problems=$(printf '%s\n' "$out" | grep -E '^    \[rule ' || true)
if [ "$again" = "true" ] && [ -n "$problems" ] && ! printf '%s\n' "$problems" | grep -vq '^    \[rule missing tool\]'; then
  give_up "a checker is not installed ($(printf '%s\n' "$problems" | sed 's/^ *\[rule missing tool\] //' | paste -sd ';' - | sed 's/;/; /g'))."
fi
block "proof-gate: the proofs in $root don't pass (check_proofs exited $code). Fix the proofs or the code, never the statements, and don't call the work done until this passes. Its last lines:
$(printf '%s\n' "$out" | tail -n "$tail_n")"
