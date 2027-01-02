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
# The published index is built on the default branch, and a feature branch is a
# descendant of it: the branch is answered against that older tree, with a note
# saying so, because the branch's own changes are not in it. An index that is
# not an ancestor of HEAD is refused rather than answered from. A missing index
# is only built locally on the default branch: an interrupted build leaves
# .gitnexus unusable, which is worse than no answer.
#
# Resolution of the CLI: $GITNEXUS_BIN, then `gitnexus` on PATH, then the
# repository's own node_modules, then npx without reaching the network, then
# npx with the pinned version.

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
  elif [ -x node_modules/.bin/gitnexus ]; then node_modules/.bin/gitnexus "$@"
  elif npx --no-install gitnexus --version >/dev/null 2>&1; then npx --no-install gitnexus "$@"
  else npx --yes gitnexus@"$VERSION" "$@"; fi
}

default_branch() {
  local name
  name="$(git symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null || true)"
  if [ -z "$name" ]; then
    for candidate in master main; do
      if git rev-parse --verify --quiet "$candidate" >/dev/null 2>&1; then
        printf '%s\n' "$candidate"
        return 0
      fi
    done
  fi
  printf '%s\n' "${name#origin/}"
}

# True when commit $1 is $2 or an ancestor of it.
index_covers() {
  local have="$1" want="$2"
  [ -n "$have" ] || return 1
  [ "$have" = "$want" ] && return 0
  git cat-file -e "$have^{commit}" 2>/dev/null || return 1
  git merge-base --is-ancestor "$have" "$want" 2>/dev/null
}

# True when the two commits share any history: the index describes another
# tree of the same repository, which is what a branch cut earlier is.
shares_history() {
  local have="$1" want="$2"
  [ -n "$have" ] || return 1
  git cat-file -e "$have^{commit}" 2>/dev/null || return 1
  [ -n "$(git merge-base "$have" "$want" 2>/dev/null || true)" ]
}

refresh() {
  local branch default
  branch="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || true)"
  default="$(default_branch)"
  if [ -n "$default" ] && [ "$branch" != "$default" ]; then
    echo "refusing to build a local index on $branch: a build that is interrupted leaves" >&2
    echo ".gitnexus unusable, and the published index is the base this branch is answered" >&2
    echo "against anyway. Set GITNEXUS_INDEX_BASE=<commit>, or run this on $default." >&2
    return 3
  fi
  if [ -f scripts/gitnexus.sh ]; then
    bash scripts/gitnexus.sh index
  else
    echo "scripts/gitnexus.sh is missing: nothing here can build the index" >&2
    return 1
  fi
}

# The commit the index this checkout carries was built on, or "" when there is
# none. The stamp is written by scripts/gitnexus.sh; an index unpacked by hand
# has none, so the commit recorded inside the index is read instead.
local_index_commit() {
  local sha=""
  if [ -f .gitnexus/local-sha ]; then
    sha="$(head -n1 .gitnexus/local-sha 2>/dev/null || true)"
  fi
  if [ -z "$sha" ] && [ -f .gitnexus/meta.json ]; then
    sha="$(sed -n 's/.*"lastCommit"[[:space:]]*:[[:space:]]*"\([0-9a-f]\{7,40\}\)".*/\1/p' .gitnexus/meta.json | head -n1)"
  fi
  printf '%s\n' "$sha"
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
if [ ! -d .gitnexus ] || [ -z "$have" ]; then
  if [ -n "$have" ]; then
    echo "index is on ${have:0:8}, HEAD is ${want:0:8}; refreshing it first" >&2
  else
    echo "no index for this checkout; getting one first" >&2
  fi
  refresh >&2 || { echo "could not get an index; do not edit blind" >&2; exit 3; }
  have="$(local_index_commit)"
  if [ -z "$have" ] || ! index_covers "$have" "$want"; then
    echo "the index is still on ${have:0:8} while HEAD is ${want:0:8}: refusing to answer about the wrong tree" >&2
    exit 3
  fi
elif [ "$have" != "$want" ]; then
  if ! shares_history "$have" "$want"; then
    echo "the index is on ${have:0:8} and shares no history with HEAD ${want:0:8}: refusing to answer about the wrong tree" >&2
    echo "set GITNEXUS_INDEX_BASE=<commit> to the base this branch was cut from, then retry" >&2
    exit 3
  fi
  cut="$(git merge-base "$have" "$want" 2>/dev/null || true)"
  if index_covers "$have" "$want"; then
    echo "index is on ${have:0:8}, HEAD is ${want:0:8} (this branch is ahead of it): answering against ${have:0:8}" >&2
  elif index_covers "$want" "$have"; then
    echo "index is on ${have:0:8}, HEAD is ${want:0:8} (this checkout is behind it): answering against ${have:0:8}" >&2
  else
    echo "index is on ${have:0:8}, HEAD is ${want:0:8}; they parted at ${cut:0:8}: answering against ${have:0:8}" >&2
  fi
  echo "this checkout's own changes are not in the index. For a branch review the base is" >&2
  echo "${cut:0:8}: git diff ${cut:0:8}..HEAD" >&2
fi

args=(impact)
[ -n "$SYMBOL" ] && args+=("$SYMBOL")
[ -n "$FILE" ] && args+=(--file "$FILE")
args+=(--direction upstream --summary-only)

err_file="$(mktemp)"
set +e
out="$(cli "${args[@]}" 2>"$err_file" | sed -n '/^{/,$p')"
set -e
if [ -z "$out" ]; then
  echo "no answer from the index (symbol not found, or the index is stale)." >&2
  if [ -s "$err_file" ]; then
    echo "the CLI said:" >&2
    sed -n '1,6p' "$err_file" >&2
  fi
  rm -f "$err_file"
  echo "run: bash scripts/gitnexus-lookup.sh --refresh" >&2
  exit 3
fi
rm -f "$err_file"

python3 - "$out" <<'PY'
import json, sys
d = json.loads(sys.argv[1])
t = d.get('target') or {}
if d.get('error'):
    print(f"NOT FOUND: {t.get('name')} — {d['error']}")
    print("Refresh the index, or check the name/file. Do not edit blind.")
    sys.exit(3)
if d.get('status') == 'ambiguous':
    # Several symbols share the name: their blast radii differ, so no single
    # number describes the change. Say so, and name the candidates.
    print(f"AMBIGUOUS: {t.get('name')} matches {d.get('totalCandidates')} symbols; "
          "the blast radius differs per candidate.")
    for candidate in (d.get('candidates') or [])[:8]:
        print("  candidate: %s %s in %s:%s — risk %s, %s affected" % (
            candidate.get('kind'), candidate.get('name'), candidate.get('filePath'),
            candidate.get('line'), candidate.get('risk'), candidate.get('impactedCount')))
    print("Re-run with --file <path> (or --uid <uid>) for one authoritative answer.")
    sys.exit(2)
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
