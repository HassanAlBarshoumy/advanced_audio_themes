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

# The commit the local index describes. The stamp is what this script writes
# after a download; an index unpacked by hand (download + untar at the repo
# root, as the release notes say) has no stamp but does carry the commit it was
# built on in .gitnexus/meta.json, so that is read too.
local_sha() {
  local sha=""
  if [ -f "$STAMP" ]; then
    sha="$(head -n1 "$STAMP" 2>/dev/null || true)"
  fi
  if [ -z "$sha" ] && [ -f .gitnexus/meta.json ]; then
    sha="$(sed -n 's/.*"lastCommit"[[:space:]]*:[[:space:]]*"\([0-9a-f]\{7,40\}\)".*/\1/p' .gitnexus/meta.json | head -n1)"
  fi
  printf '%s\n' "$sha"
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

on_default_branch() {
  local name current
  name="$(default_branch)"
  current="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || true)"
  [ -n "$name" ] && [ "$current" = "$name" ]
}

# True when commit $1 is $2 or an ancestor of it.
index_covers() {
  local have="$1" want="$2"
  [ -n "$have" ] || return 1
  [ "$have" = "$want" ] && return 0
  git cat-file -e "$have^{commit}" 2>/dev/null || return 1
  git merge-base --is-ancestor "$have" "$want" 2>/dev/null
}

# True when the two commits share any history. A feature branch is often cut
# from an older default branch and is then neither an ancestor nor a
# descendant of the published index, while still describing the same
# repository: that is the case the published index exists to answer.
shares_history() {
  local have="$1" want="$2"
  [ -n "$have" ] || return 1
  git cat-file -e "$have^{commit}" 2>/dev/null || return 1
  [ -n "$(git merge-base "$have" "$want" 2>/dev/null || true)" ]
}

remote_sha() {
  local meta
  meta="$(curl -fsSL --max-time 20 "$ASSET_BASE/gitnexus-index.json" 2>/dev/null)" || return 1
  printf '%s' "$meta" | sed -n 's/.*"commit"[[:space:]]*:[[:space:]]*"\([0-9a-f]\{7,40\}\)".*/\1/p' | head -n1
}

fetch_index() {
  local want have
  want="$(head_sha)"
  have="$(local_sha)"
  if [ -f .gitnexus/lbug ] && index_covers "$have" "$want"; then
    say "gitnexus.sh: index for ${have:0:8} already present (HEAD is ${want:0:8})"
    return 0
  fi
  local rsha
  if ! rsha="$(remote_sha)" || [ -z "$rsha" ]; then
    say "gitnexus.sh: no published index reachable (offline or no release yet)"
    return 1
  fi
  # The published index is built on the default branch. A feature branch is a
  # descendant of it, and that older tree is the right base for comparing the
  # branch against. GITNEXUS_INDEX_BASE names the commit to use instead, for a
  # branch that is not a descendant of the published index.
  local base="${GITNEXUS_INDEX_BASE:-$rsha}"
  if [ -n "${GITNEXUS_INDEX_BASE:-}" ]; then
    case "$rsha" in
      "$base"*) : ;;
      *) say "gitnexus.sh: published index is for ${rsha:0:8}, GITNEXUS_INDEX_BASE asks for ${base:0:8}; not usable"
         return 1 ;;
    esac
  elif ! shares_history "$base" "$want"; then
    say "gitnexus.sh: published index is for ${rsha:0:8}, HEAD is ${want:0:8}; not usable"
    return 1
  fi
  say "gitnexus.sh: downloading index for ${base:0:8} (HEAD is ${want:0:8})"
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
  printf '%s\n' "$base" > "$STAMP"
  # Register the index so the query commands find it: unpacking the archive
  # alone leaves the CLI saying "No indexed repositories found".
  $(resolve_cli) index . >/dev/null 2>&1 || say "gitnexus.sh: could not register the index"
  say "gitnexus.sh: index ready at $base"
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
    elif ! on_default_branch; then
      say "gitnexus.sh: no published index covers $(head_sha | cut -c1-8) and this is not $(default_branch)."
      say "  Refusing to build one here: an interrupted build leaves .gitnexus unusable, which is"
      say "  worse than no answer. Set GITNEXUS_INDEX_BASE=<commit> to name the base to use."
      exit 3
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
      if ! on_default_branch; then
        say "gitnexus.sh: no published index covers $(head_sha | cut -c1-8) and this is not $(default_branch)."
        say "  Refusing to build one here: an interrupted build leaves .gitnexus unusable, which is"
        say "  worse than no answer, and a branch is answered against the published index anyway."
        say "  Set GITNEXUS_INDEX_BASE=<commit> to name the base to use, or run this on $(default_branch)."
        exit 3
      fi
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
