#!/usr/bin/env bash
# One command for the mandatory pre-change step: make sure the index is current,
# then show what a symbol touches before you edit it.
#
#   bash scripts/gitnexus-lookup.sh --refresh
#       download or build the index only, then stop.
#
#   bash scripts/gitnexus-lookup.sh conf_bool --file globalPlugins/audiothemes/handler.py
#       who calls conf_bool, and which flows run through it.
#
#   bash scripts/gitnexus-lookup.sh play_theme_sound --file globalPlugins/audiothemes/handler.py
#       the same for a sound the whole add-on plays through.
#
#   bash scripts/gitnexus-lookup.sh --file globalPlugins/audiothemes/basicPage.py
#       every symbol in one file, which is the cheap way to start on a module.
#
# Output: risk, direct callers, affected flows, and a one-line record you can
# paste into the change description. Exit code 2 when risk is HIGH/CRITICAL or
# the answer is UNKNOWN, so a caller can treat it as "look before you type".
#
# A local index that was built on another commit is rebuilt before the question
# is answered: a stale index answers about code that no longer exists.
#
# Resolution of the CLI: $GITNEXUS_BIN, then `gitnexus` on PATH, then npx.

set -euo pipefail

VERSION="${GITNEXUS_VERSION:-1.6.12}"
ROOT="$(git rev-parse --show-toplevel 2>/dev/null || true)"
[ -n "$ROOT" ] || { echo "not inside a git checkout" >&2; exit 1; }
cd "$ROOT"

SYMBOL=""
FILE=""
REFRESH=0
while [ $# -gt 0 ]; do
  case "$1" in
    --refresh) REFRESH=1; shift ;;
    --file) FILE="$2"; shift 2 ;;
    -h|--help) sed -n '2,/^$/p' "$0"; exit 0 ;;
    *) SYMBOL="$1"; shift ;;
  esac
done

cli() {
  if [ -n "${GITNEXUS_BIN:-}" ]; then $GITNEXUS_BIN "$@"
  elif command -v gitnexus >/dev/null 2>&1; then gitnexus "$@"
  else npx --yes gitnexus@"$VERSION" "$@"; fi
}

refresh() {
  if [ -f scripts/gitnexus.sh ]; then
    bash scripts/gitnexus.sh index
  else
    echo "scripts/gitnexus.sh is missing: nothing here can build the index" >&2
    return 1
  fi
}

# The index this checkout carries, or "" when there is none.
local_index_commit() {
  [ -f .gitnexus/local-sha ] && head -n1 .gitnexus/local-sha || true
}

if [ "$REFRESH" = "1" ]; then
  refresh
  exit $?
fi

if [ -z "$SYMBOL" ] && [ -z "$FILE" ]; then
  echo "usage: bash scripts/gitnexus-lookup.sh <symbol> [--file path] | --file path | --refresh" >&2
  exit 2
fi

want="$(git rev-parse HEAD)"
have="$(local_index_commit)"
if [ ! -d .gitnexus ] || [ "$have" != "$want" ]; then
  if [ -n "$have" ]; then
    echo "index is on ${have:0:8}, HEAD is ${want:0:8}; refreshing it first" >&2
  else
    echo "no index for this checkout; getting one first" >&2
  fi
  refresh >&2 || { echo "could not get an index; do not edit blind" >&2; exit 3; }
  have="$(local_index_commit)"
  if [ "$have" != "$want" ]; then
    echo "the index is still on ${have:0:8} while HEAD is ${want:0:8}: refusing to answer about the wrong tree" >&2
    exit 3
  fi
fi

args=(impact)
[ -n "$SYMBOL" ] && args+=("$SYMBOL")
[ -n "$FILE" ] && args+=(--file "$FILE")
args+=(--direction upstream --summary-only)

out="$(cli "${args[@]}" 2>/dev/null | sed -n '/^{/,$p')"
if [ -z "$out" ]; then
  echo "no answer from the index (symbol not found, or the index is stale)." >&2
  echo "run: bash scripts/gitnexus-lookup.sh --refresh" >&2
  exit 3
fi

python3 - "$out" <<'PY'
import json, sys
d = json.loads(sys.argv[1])
t = d.get('target') or {}
if d.get('error'):
    print(f"NOT FOUND: {t.get('name')} — {d['error']}")
    print("Refresh the index, or check the name/file. Do not edit blind.")
    sys.exit(3)
print(f"symbol   : {t.get('name')} ({t.get('type')}) in {t.get('filePath')}")
print(f"risk     : {d.get('risk')}   epistemic: {d.get('epistemic')}")
s = d.get('summary') or {}
print(f"affected : {d.get('impactedCount')} symbols, {s.get('direct')} direct callers, {s.get('processes_affected')} flows")
for p in (d.get('affected_processes') or [])[:8]:
    print(f"  flow   : {p.get('name')} ({p.get('affected_process_count')} hits)")
for b in (d.get('boundaries') or [])[:3]:
    print(f"  caveat : {b}")
risk = (d.get('risk') or '').upper()
print()
print(f"record: impact({t.get('name')}) = {d.get('impactedCount')} affected, {s.get('direct')} direct, risk {d.get('risk')}")
sys.exit(2 if risk in ('HIGH', 'CRITICAL', 'UNKNOWN') else 0)
PY
