#!/usr/bin/env bash
# Install (or with --uninstall, remove) the proof-verification behaviour for Claude Code in
# the user's Claude directory (CLAUDE_CONFIG_DIR, or ~/.claude). See global/README.md.
#
#   global/install.sh [--uninstall] [--dry-run]
#
# It installs:
#   hooks/proof-gate.sh            the Stop hook
#   proof-gate/check_proofs.py     the checker the hook runs (a copy of scripts/check_proofs.py)
#   skills/prove/SKILL.md          the prove skill
#   CLAUDE.md                      the section between the proof-verification markers
#   settings.json                  one Stop hook entry running the hook, merged with jq
#
# It is idempotent: a second run changes nothing and writes no backup. Before it first
# changes a file that exists, it copies it to <file>.pre-proof-verification (once: a later
# run never overwrites that copy). Every check runs before anything is written: without jq,
# with a settings.json that isn't a JSON object, or with broken markers in CLAUDE.md it
# stops and changes nothing. --uninstall removes the Stop entry and the marked section and
# nothing else from settings.json and CLAUDE.md, and removes the three installed files (or
# puts back the copy it saved before installing over them); a file it finds changed since
# it installed it is left where it is, and named. JQ names the jq to use (default: jq).
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
claude=${CLAUDE_CONFIG_DIR:-"$HOME/.claude"}
BAK=.pre-proof-verification
START='<!-- proof-verification:start -->'
END='<!-- proof-verification:end -->'
jq=${JQ:-jq}
mode=install
dry=0
for arg in "$@"; do
  case "$arg" in
    --uninstall) mode=uninstall ;;
    --dry-run) dry=1 ;;
    -h|--help) sed -n '2,21p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "install.sh: unknown argument $arg (use --uninstall, --dry-run)" >&2; exit 64 ;;
  esac
done

hook_src="$here/hooks/proof-gate.sh"
checker_src="$here/../scripts/check_proofs.py"
skill_src="$here/skills/prove/SKILL.md"
section_src="$here/CLAUDE.md.section"
hook_dst="$claude/hooks/proof-gate.sh"
checker_dst="$claude/proof-gate/check_proofs.py"
skill_dst="$claude/skills/prove/SKILL.md"
claude_md="$claude/CLAUDE.md"
settings="$claude/settings.json"
cmd="bash \"$hook_dst\""
timeout_s=3600

say() { printf 'install.sh: %s\n' "$*"; }
die() { printf 'install.sh: %s; nothing was changed\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------- checks before any write
command -v "$jq" >/dev/null 2>&1 || die "jq is needed to merge the hook into $settings (install jq first)"
for f in "$hook_src" "$checker_src" "$skill_src" "$section_src"; do
  [ -f "$f" ] || die "$f is missing: run install.sh from a checkout of agentic-starter"
done
if [ -e "$settings" ]; then
  "$jq" -e 'type == "object" and ((.hooks // {}) | type == "object")
    and ((.hooks.Stop // []) | type == "array")' "$settings" >/dev/null 2>&1 \
    || die "$settings is not a JSON object with an object .hooks and an array .hooks.Stop"
fi
# Lines are compared without a trailing CR, so a CLAUDE.md with Windows line endings works.
# Text is only ever copied byte for byte (head, tail, cat), never through awk: Git for
# Windows's awk reads in text mode and would drop the CRs it copies.
lines() { tr -d '\r' < "$1"; }
marker_line() { lines "$1" | grep -nxF "$2" | head -n 1 | cut -d: -f1; }
# The first $1 lines of $2, byte for byte; none when $1 is 0 (an older BSD head refuses -n 0).
first_lines() { [ "$1" -gt 0 ] || return 0; head -n "$1" "$2"; }
if [ -e "$claude_md" ]; then
  starts=$(lines "$claude_md" | grep -cxF "$START" || true)
  ends=$(lines "$claude_md" | grep -cxF "$END" || true)
  if [ "$starts" != "$ends" ] || [ "$starts" -gt 1 ]; then
    die "$claude_md has $starts start and $ends end proof-verification markers (want both once or neither)"
  fi
  if [ "$starts" = 1 ] && [ "$(lines "$claude_md" | grep -nxF "$START" | cut -d: -f1)" -gt "$(lines "$claude_md" | grep -nxF "$END" | cut -d: -f1)" ]; then
    die "$claude_md has the end marker before the start marker"
  fi
fi

# ---------------------------------------------------------------- helpers
backup_once() {  # copy a file that exists, before its first change
  if [ -e "$1" ] && [ ! -e "$1$BAK" ]; then
    [ "$dry" = 1 ] || cp -p "$1" "$1$BAK"
    say "saved $1 as $1$BAK"
  fi
}

write_file() {  # write_file <content file> <destination> [mode]: only when it differs
  local src=$1 dst=$2 perm=${3:-644}
  if [ -f "$dst" ] && cmp -s "$src" "$dst"; then
    say "unchanged $dst"
    return
  fi
  backup_once "$dst"
  if [ "$dry" = 0 ]; then
    mkdir -p "$(dirname "$dst")"
    cp "$src" "$dst.tmp.$$"
    chmod "$perm" "$dst.tmp.$$"
    mv -f "$dst.tmp.$$" "$dst"
  fi
  say "wrote $dst"
}

remove_file() {  # remove_file <installed copy> <our source>
  local dst=$1 src=$2
  if [ -e "$dst$BAK" ]; then
    [ "$dry" = 1 ] || mv -f "$dst$BAK" "$dst"
    say "put back $dst from $dst$BAK"
  elif [ ! -e "$dst" ]; then
    say "absent $dst"
  elif cmp -s "$src" "$dst"; then
    [ "$dry" = 1 ] || rm -f "$dst"
    say "removed $dst"
  else
    say "left $dst: it changed since install.sh wrote it"
  fi
}

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

has_entry() {
  [ -e "$settings" ] && "$jq" -e --arg cmd "$cmd" \
    'any((.hooks.Stop // [])[]; any((.hooks // [])[]; .command == $cmd))' "$settings" >/dev/null
}

# ---------------------------------------------------------------- install
if [ "$mode" = install ]; then
  write_file "$hook_src" "$hook_dst" 755
  write_file "$checker_src" "$checker_dst" 644
  write_file "$skill_src" "$skill_dst" 644

  if [ ! -e "$claude_md" ]; then
    cp "$section_src" "$tmp/claude.md"
  elif lines "$claude_md" | grep -qxF "$START"; then
    s=$(marker_line "$claude_md" "$START"); e=$(marker_line "$claude_md" "$END")
    { first_lines "$((s - 1))" "$claude_md"; cat "$section_src"; tail -n "+$((e + 1))" "$claude_md"; } \
      > "$tmp/claude.md"
  else
    { cat "$claude_md"; [ -z "$(tail -c1 "$claude_md")" ] || echo; echo; cat "$section_src"; } > "$tmp/claude.md"
  fi
  write_file "$tmp/claude.md" "$claude_md" 644

  if has_entry; then
    say "unchanged $settings (the Stop hook is there)"
  else
    if [ -e "$settings" ]; then cp "$settings" "$tmp/in.json"; else echo '{}' > "$tmp/in.json"; fi
    "$jq" --arg cmd "$cmd" --argjson t "$timeout_s" \
      '.hooks = (.hooks // {}) | .hooks.Stop = ((.hooks.Stop // []) +
        [{"hooks": [{"type": "command", "command": $cmd, "timeout": $t}]}])' \
      "$tmp/in.json" > "$tmp/settings.json"
    write_file "$tmp/settings.json" "$settings" 644
  fi
  say "done: the proof-gate Stop hook runs in every repository with proofs (restart Claude Code to load it)"
  exit 0
fi

# ---------------------------------------------------------------- uninstall
remove_file "$hook_dst" "$hook_src"
remove_file "$checker_dst" "$checker_src"
remove_file "$skill_dst" "$skill_src"
for d in "$claude/skills/prove" "$claude/proof-gate"; do
  [ "$dry" = 1 ] || rmdir "$d" 2>/dev/null || true
done

if [ -e "$claude_md" ] && lines "$claude_md" | grep -qxF "$START"; then
  # Drop the block, and the one blank line install.sh put before it.
  s=$(marker_line "$claude_md" "$START"); e=$(marker_line "$claude_md" "$END")
  from=$s
  if [ "$s" -gt 1 ] && [ -z "$(lines "$claude_md" | sed -n "$((s - 1))p")" ]; then
    from=$((s - 1))
  fi
  { first_lines "$((from - 1))" "$claude_md"; tail -n "+$((e + 1))" "$claude_md"; } > "$tmp/claude.md"
  if [ -z "$(tr -d '[:space:]' < "$tmp/claude.md")" ] && [ ! -e "$claude_md$BAK" ]; then
    [ "$dry" = 1 ] || rm -f "$claude_md"
    say "removed $claude_md (it held only the section)"
  else
    [ "$dry" = 1 ] || { cp "$tmp/claude.md" "$claude_md.tmp.$$"; mv -f "$claude_md.tmp.$$" "$claude_md"; }
    say "removed the proof-verification section from $claude_md"
  fi
else
  say "no proof-verification section in $claude_md"
fi

if has_entry; then
  "$jq" --arg cmd "$cmd" '
    .hooks.Stop |= (map(.hooks |= map(select(.command != $cmd))) | map(select((.hooks | length) > 0)))
    | if .hooks.Stop == [] then del(.hooks.Stop) else . end
    | if .hooks == {} then del(.hooks) else . end' "$settings" > "$tmp/settings.json"
  [ "$dry" = 1 ] || { cp "$tmp/settings.json" "$settings.tmp.$$"; mv -f "$settings.tmp.$$" "$settings"; }
  say "removed the proof-gate Stop hook from $settings"
else
  say "no proof-gate Stop hook in $settings"
fi
say "done"
