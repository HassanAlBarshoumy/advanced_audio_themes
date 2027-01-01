#!/usr/bin/env bash
# One command for the mandatory pre-change step: make sure the index is current,
# then show what a symbol touches before you edit it.
#
#   bash scripts/gitnexus-lookup.sh --refresh            # download/update the index only
#   bash scripts/gitnexus-lookup.sh review --file fsrs_scheduler.py
#   bash scripts/gitnexus-lookup.sh HaseelaScheduler.review
#   bash scripts/gitnexus-lookup.sh --file book_reader.py   # every symbol in one file
#
# Output: risk, direct callers, affected flows, and a one-line record you can
# paste into the change description. Exit code 2 when risk is HIGH/CRITICAL or
# the answer is UNKNOWN, so a caller can treat it as "look before you type".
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
    -h|--help) sed -n '2,16p' "$0"; exit 0 ;;
    *) SYMBOL="$1"; shift ;;
  esac
done

cli() {
  if [ -n "${GITNEXUS_BIN:-}" ]; then $GITNEXUS_BIN "$@"
  elif command -v gitnexus >/dev/null 2>&1; then gitnexus "$@"
  else npx --yes gitnexus@"$VERSION" "$@"; fi
}

refresh() {
  if [ -f scripts/gitnexus-index.sh ]; then
    bash scripts/gitnexus-index.sh
  elif [ -f scripts/gitnexus.sh ]; then
    bash scripts/gitnexus.sh index
  else
    echo "no index script found (scripts/gitnexus-index.sh or scripts/gitnexus.sh)" >&2
    return 1
  fi
}

if [ "$REFRESH" = "1" ]; then
  refresh
  exit $?
fi

if [ -z "$SYMBOL" ] && [ -z "$FILE" ]; then
  echo "usage: bash scripts/gitnexus-lookup.sh <symbol> [--file path] | --file path | --refresh" >&2
  exit 2
fi

if [ ! -d .gitnexus ]; then
  echo "index missing locally; running the download step first" >&2
  refresh >&2 || { echo "could not get an index; do not edit blind" >&2; exit 3; }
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
