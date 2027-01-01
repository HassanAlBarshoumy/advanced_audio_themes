#!/usr/bin/env bash
# One entry point for the GitNexus code graph.
#
#   ./scripts/gitnexus.sh                  # get a ready index (download, else build locally)
#   ./scripts/gitnexus.sh fetch            # download the prebuilt index only
#   ./scripts/gitnexus.sh status           # is the index current with HEAD?
#   ./scripts/gitnexus.sh impact X --direction upstream
#   ./scripts/gitnexus.sh context X --file globalPlugins/audiothemes/handler.py
#   ./scripts/gitnexus.sh trace A B --from-file <path> --to-uid <uid>
#   ./scripts/gitnexus.sh detect-changes --scope unstaged
#
# A ready index is published by .github/workflows/gitnexus-index.yml as two
# assets on the rolling release tag `codemap-index` (the repo is public, so the
# download needs no token). If it matches HEAD it is used as is; otherwise the
# repo is indexed locally. No network: local indexing, as before.
#
# Resolution order for the CLI: $GITNEXUS_BIN, then `gitnexus` on PATH,
# then `npx gitnexus@<pinned>` (no global install, no package.json change).
# Env: GITNEXUS_BIN, GITNEXUS_VERSION (default below), GITNEXUS_ARGS (extra
# analyze flags, e.g. "--embeddings"), GITNEXUS_SKIP_IGNORE_CHECK=1,
# GITNEXUS_RELEASE_REPO (owner/name, default below), GITNEXUS_INDEX_TAG.

set -euo pipefail

VERSION="${GITNEXUS_VERSION:-1.6.12}"
REPO_SLUG="${GITNEXUS_RELEASE_REPO:-HassanAlBarshoumy/advanced_audio_themes}"
TAG="${GITNEXUS_INDEX_TAG:-codemap-index}"
ASSET_BASE="https://github.com/${REPO_SLUG}/releases/download/${TAG}"

ROOT="$(git rev-parse --show-toplevel 2>/dev/null || true)"
if [ -z "$ROOT" ]; then
  echo "gitnexus.sh: not inside a git repository" >&2
  exit 1
fi
cd "$ROOT"
STAMP=".gitnexus/local-sha"

say() { printf '%s\n' "$*" >&2; }

resolve_cli() {
  if [ -n "${GITNEXUS_BIN:-}" ]; then printf '%s\n' "$GITNEXUS_BIN"; return; fi
  if command -v gitnexus >/dev/null 2>&1; then printf '%s\n' "gitnexus"; return; fi
  if command -v npx >/dev/null 2>&1; then printf '%s\n' "npx --yes gitnexus@$VERSION"; return; fi
  if command -v bunx >/dev/null 2>&1; then printf '%s\n' "bunx gitnexus@$VERSION"; return; fi
  say "gitnexus.sh: no gitnexus CLI found; install Node 22.18+ (npx ships with it)"
  exit 1
}

check_ignored() {
  [ "${GITNEXUS_SKIP_IGNORE_CHECK:-0}" = "1" ] && return
  if [ -d .git ] && ! grep -qxF '.gitnexus/' .gitignore 2>/dev/null; then
    say "gitnexus.sh: .gitnexus/ is NOT in .gitignore; add this line before committing:"
    say "    .gitnexus/"
    exit 1
  fi
  if git ls-files --error-unmatch .gitnexus >/dev/null 2>&1; then
    say "gitnexus.sh: .gitnexus/ is tracked by git; run: git rm -r --cached .gitnexus"
    exit 1
  fi
}

head_sha() { git rev-parse HEAD; }
local_sha() { [ -f "$STAMP" ] && head -n1 "$STAMP" || true; }

remote_sha() {
  local meta
  meta="$(curl -fsSL --max-time 20 "$ASSET_BASE/gitnexus-index.json" 2>/dev/null)" || return 1
  printf '%s' "$meta" | sed -n 's/.*"commit"[[:space:]]*:[[:space:]]*"\([0-9a-f]\{7,40\}\)".*/\1/p' | head -n1
}

fetch_index() {
  local want have
  want="$(head_sha)"
  have="$(local_sha)"
  if [ "$have" = "$want" ] && [ -f .gitnexus/lbug ]; then
    say "gitnexus.sh: index for $want already present"
    return 0
  fi
  local rsha
  if ! rsha="$(remote_sha)" || [ -z "$rsha" ]; then
    say "gitnexus.sh: no published index reachable (offline or no release yet)"
    return 1
  fi
  case "$want" in
    "$rsha"*) : ;;
    *) say "gitnexus.sh: published index is for ${rsha:0:8}, HEAD is ${want:0:8}; not usable"
       return 1 ;;
  esac
  say "gitnexus.sh: downloading index for ${want:0:8}"
  local tmp
  tmp="$(mktemp -d)"
  if ! curl -fsSL --max-time 600 -o "$tmp/index.tgz" "$ASSET_BASE/gitnexus-index.tar.gz"; then
    say "gitnexus.sh: download failed"
    rm -rf "$tmp"
    return 1
  fi
  rm -rf .gitnexus
  tar -xzf "$tmp/index.tgz" -C "$ROOT"
  rm -rf "$tmp"
  [ -d .gitnexus ] || { say "gitnexus.sh: archive did not contain .gitnexus/"; return 1; }
  # The index records the absolute paths of the machine that built it (the CI
  # checkout). The CLI refuses an index whose paths are not this checkout, with
  # "Storage metadata identifies a different repository", so a downloaded index
  # was unusable everywhere except on the runner that produced it. Point the
  # recorded paths at where the index now lives.
  python3 "$ROOT/scripts/rewrite_index_paths.py" "$ROOT" >/dev/null || \
    say "gitnexus.sh: could not rewrite the index paths"
  mkdir -p .gitnexus
  printf '%s\n' "$want" > "$STAMP"
  say "gitnexus.sh: index ready at $want"
}

action="${1:-index}"
case "$action" in
  fetch)
    check_ignored
    fetch_index
    exit $?
    ;;
  index|update|analyze)
    check_ignored
    shift || true
    if [ "${1:-}" = "--no-fetch" ]; then
      shift
    elif fetch_index; then
      exit 0
    fi
    # --skip-agents-md keeps the hand-written GitNexus section of AGENTS.md intact.
    # --skip-skills avoids generating .claude/skills trees nobody reads.
    # shellcheck disable=SC2086
    exec $(resolve_cli) analyze --skip-agents-md --skip-skills ${GITNEXUS_ARGS:-} "$@" .
    ;;
  *)
    # A query: make sure the index describes this checkout first. A published
    # index for another commit is not an error to stop on -- it is a reason to
    # build one here, because refusing to answer is how the graph stops being
    # used at all. Either way the commit the index describes is printed.
    check_ignored
    if ! fetch_index; then
      say "gitnexus.sh: no published index for $(head_sha | cut -c1-8); building it here (a few minutes)"
      $(resolve_cli) analyze --skip-agents-md --skip-skills ${GITNEXUS_ARGS:-} . || {
        say "gitnexus.sh: could not build the index"
        exit 1
      }
      printf '%s\n' "$(head_sha)" > "$STAMP"
    fi
    say "gitnexus.sh: index on $(local_sha | cut -c1-8), HEAD is $(head_sha | cut -c1-8)"
    exec $(resolve_cli) "$@"
    ;;
esac
