## قاعدة إلزامية: كل تعديل كود يبدأ من فهرس GitNexus
## Mandatory rule: every code change starts from the GitNexus index

هذا ليس تفضيلًا. أي وكيل أو إنسان يعدّل رمزًا يمر بهذه الخطوات بالترتيب:
Every change to a symbol goes through these steps, in order:

1. حدّث الفهرس: `bash scripts/gitnexus.sh index` (يستخدم الفهرس المنشور على tag `codemap-index`، ويفهرس محليًا لو مفيش نت).
2. استعلم عن الرمز قبل أن تلمسه: `bash scripts/gitnexus-lookup.sh <symbol> --file <path>`.
3. اقرأ الناتج: عدد المتأثرين، النداءات المباشرة، التدفقات، و`risk`. لو `HIGH` أو `CRITICAL` أو `UNKNOWN`، راجع النداءات بنفسك وأكّد بـ`grep -rn` قبل التعديل.
4. سجّل سطر `record: ...` في وصف التغيير أو رسالة الكوميت.

ممنوع تعديل أو حذف أو إعادة تسمية رمز قبل تشغيل الخطوة 2.
ممنوع الاستنتاج من `impact` وحده أن رمزًا غير مستخدم: الفهرس يُسقط النداءات التي لا يعرف نوع مستقبِلها، والأداة تقول ذلك في `caveat`.
لو الفهرس أو الأداة غير متاحة، قل ذلك صراحة في وصف التغيير قبل أن تعدّل، ولا تعدّل على أساس تخمين.

Why this is a step and not advice: `handler.py` is 224 KB and `settings.py` 237 KB. `grep` finds the name; it does not find the flows that reach it. `impact` does, and the `record:` line is the proof it ran.

# Non-negotiable user rules

## Rule 1 - Never build the add-on locally, now or in the future (permanent)
User statement: «لا اريد اي بناء للاضافة يتم محليا البناء كله اريده على جيتهاب الآن ومستقبلا ولا اريدك ان تنسى ذلك ابدا».
Meaning: every build of this add-on happens on GitHub Actions only. Never build locally, never package a `.nvda-addon` on this machine, never treat a locally produced package as usable.

- `build_addon.py` enforces this itself: it refuses to run unless `GITHUB_ACTIONS=true` (the environment GitHub sets inside every workflow job) and exits with code 2 plus a clear message otherwise. No local override flag was added on purpose.
- To release: run it by hand — `Actions -> Build add-on -> Run workflow` on `master`, or `gh workflow run build.yml --ref master`. **A release is never produced automatically**: a push to `master` and a pull request start CI, which checks, tests and builds an artifact, and stops there (no release, no tag, no upload). This is deliberate (user rule).
- To download the built package: `gh run download <run-id> -n advanced_audio_themes-<version>`.
- There is NO build without a release: every manual run of `build.yml` on `master` builds and then creates the GitHub Release `v<version>`, attaching the `.nvda-addon` and its `.sha256` (same run). A published version is NEVER rebuilt: when the release already carries the package, the run stops unless the fresh build is byte-identical, because NVDA's add-on store pins the SHA-256 of the file it accepted and a rebuild under the same tag breaks every install with "checksum failed". A changed package needs a new version, cut by `release.yml`. A run from any branch other than `master` is skipped by the job's `if`, so a package can never be produced without a release.
- To release a NEW version: `gh workflow run release.yml` (bumps `manifest.ini` + `buildVars.py`, tags, builds, publishes) or push a `v<x.y>` tag. See `.github/workflows/release.yml`.
- Never commit a built package: `.nvda-addon`, `.sha256`, `dist/`, `build/` stay untracked (`.gitignore`).
- Do not write any new script whose purpose is to build locally.

## Automation (what runs by itself, and what never does)

| Trigger | What runs | Where it stops |
| --- | --- | --- |
| push to `master`, any pull request | `ci.yml`: syntax (`compileall`), `ruff`, `mypy`, then the test suite, then the translation catalogue check, then a build | The package is uploaded as a workflow artifact for 14 days. No release, no tag, no upload anywhere else. |
| a release is published | `store-submit.yml` | In dry-run mode it only prints the submission document and keeps it as an artifact. A real submission needs `ADDON_DATASTORE_TOKEN` and a person watching the first run. |
| a release is published | `gitnexus-index.yml` (GitNexus) | Publishes the code index as an asset on a moving `codemap-index` release. That tag is an index, **not an add-on release**: it never carries a `.nvda-addon` and never changes `manifest.ini`. |
| monthly | Dependabot, `github-actions` only, grouped into one pull request | Nothing merges by itself. |

- Publishing stays manual: `build.yml` and `release.yml` are the only workflows that create a release, and both are started by hand.
- One command keeps the translations honest: `python scripts/update_translations.py check` (what CI runs) and `... update` (rebuilds the template, merges it into the eight catalogues, recompiles every `.mo`). A string in the code that is in no catalogue fails the build.
- The workflows are written but have never run: this machine has no GitHub credentials and no network access to Actions. Their YAML is validated, their scripts run locally, and that is the whole of the evidence until the first push.

# Summary

## Objective
Keep the add-on correct and stable: fix every reported defect, keep the hot paths fast and thread-safe, and never break existing functionality.

## Important Instructions
- "لا تكسر اي وظيفة" — do not break any existing functionality.
- The user is blind and uses a screen reader: reply in Arabic, use sequential lists, never tables.
- Never guess an API, a path or a config field name: verify against the official docs or the real installed source.

## Status
All known issues fixed (rounds 1-83). No known remaining bugs. The released version is the one written in `manifest.ini` (9.52 at the time of writing).

## Where the details live
- This file holds only the standing rules, the current state and the hard facts below, so it stays cheap to load in every session.
- The full round-by-round history (what broke, root cause, fix, proof) lives in `AGENTS-HISTORY.md` at the repository root.
- That file is development-only and is excluded from the shipped package by `build_addon.py` (`EXCLUDE_FILES`), exactly like this one.
- When a round is finished, append it to `AGENTS-HISTORY.md`; do not grow this file again.

## Standing facts that must not be forgotten
- The config spec in `handler.py` is the single source of truth for defaults; every runtime and GUI fallback must match it (Round 78).
- Theme sounds DO play during Say All unless the user clears the option (Round 65).
- Only the x64 native engines ship; `lib/x86` is deleted and explicitly excluded (Round 70).
- The package is compressed with LZMA, and a GitHub build publishes its release automatically; an already published package is never replaced (Round 73, Round 86).
- `manifest.ini` carries the user-visible `changelog`: NVDA's add-on store shows it as "Changes for <version>", and the store submission JSON must repeat it byte for byte or the submission fails validation (Round 86).
- `lastTestedNVDAVersion` must be a version that exists in the store's `nvdaAPIVersions.json`: the stable channel needs a non-experimental entry, the beta and dev channels may use an experimental one. Never declare a version that has not been released (Round 86).
- The package never ships development files: no `tests/`, no `ruff.toml`, no tool caches, no `.po` sources, no markdown manuals (Round 86).
- The say-all staleness window, the trimming-disabled effect players and the player self-repair are deliberate; do not "simplify" them (Round 60).

<!-- gitnexus:start -->
# GitNexus: the code graph (indexed; use it before you edit)

All commands below go through `scripts/gitnexus.sh`, which is the only entry point. It installs nothing globally, indexes on demand, and never touches this section.

## Use GitNexus when the question is "who touches this symbol?"

| Question | Command |
| --- | --- |
| What breaks if I change `X`? | `./scripts/gitnexus.sh impact X --direction upstream` |
| Who calls `X`, what does it call, which flows run through it? | `./scripts/gitnexus.sh context X --file <path>` |
| Is there a call path from `A` to `B`? | `./scripts/gitnexus.sh trace A B --from-file <path> --to-uid <uid>` |
| What does my working diff touch? (before a commit) | `./scripts/gitnexus.sh detect-changes --scope unstaged` |
| Is the index current with HEAD? | `./scripts/gitnexus.sh status` |

Rules that follow from how it behaves:

- Run `impact` before editing a function that other code calls. `risk: HIGH` or `CRITICAL` means read the listed callers first.
- `risk: UNKNOWN`, an empty caller list, or `epistemic: lower-bound` is **not** "nothing uses it". GitNexus drops call sites whose receiver type it cannot resolve, and says so in `boundaries`. Follow up with `grep -rn` before deleting or renaming anything.
- Ambiguous names are normal here (`play`, `play_theme_sound`, `on_toggle_item_clicked`). `context`/`impact`/`trace` will list candidates and refuse; add `--file` or `--uid` and rerun. This is not an error.
- Re-run `./scripts/gitnexus.sh` after pulling or switching branches; a stale index answers about code that no longer exists.

## Do not use GitNexus for these (it has no model for them)

- **Config keys** (`conf_bool`, `conf_int`, the `handler.py` config spec, `enable_audio_themes`, `use_in_say_all`): config access is a dict lookup, invisible to the graph. Read `handler.py` (the spec is the single source of truth) and `grep -rn '"key_name"'`.
- **NVDA hooks** (`event_gainFocus`, `script_*`, `event_*`, speech/braille hooks): the graph stops where NVDA calls into the add-on. `trace event_gainFocus play` returns `no_path` on the real path (verified at 9a7a1e7). Never read `no_path` as "no path exists".
- **Threads, worker dispatch, timers, disk writes**: not modelled. `grep` plus `AGENTS-HISTORY.md`.
- **Strings, messages, log lines, literal lookups**: `grep`.
- **Anything spanning the add-on and NVDA itself**: the graph only sees this repo.

There is no `doc/codemap` in this tree. Until one exists, the fallback for every item above is targeted `grep` on the two big files (`globalPlugins/audiothemes/handler.py`, `settings.py`, `__init__.py`) plus `AGENTS-HISTORY.md`. Do not cite a map that is not there.

## Where it actually earns its keep

The three files that matter are 150-240 KB each (`handler.py` 224 KB, `settings.py` 237 KB, `__init__.py` 152 KB). `grep` answers "where is this name"; it cannot answer "which of the 12 execution flows reaching `conf_bool` do I break", and that is exactly what `impact` and `detect-changes` answer, with the flow names. That is the one job worth the setup: blast radius on the shared helpers (`conf_bool`, `play`, `play_theme_sound`, `_ensure_player`) before a change, and a diff-to-flow check before a commit.

## Facts about the index

- It lives in `.gitnexus/` in the checkout root (~80 MB) and is **never committed** (`.gitignore`).
- A ready index is built on GitHub (`.github/workflows/gitnexus-index.yml`) and published as two assets on the rolling release tag `codemap-index`: `gitnexus-index.tar.gz` and `gitnexus-index.json` (commit, date, sha256). The repo is public, so downloading needs no token.
- `./scripts/gitnexus.sh` downloads that index when it matches `HEAD` and only indexes locally when it does not or when there is no network. To force a local build: `./scripts/gitnexus.sh --no-fetch`.
- The published index is rebuilt on every push to `main` that touches `globalPlugins/`, `scripts/`, `tests/`, or the workflow, on manual dispatch, and weekly. It lags `main` by the workflow run time; `status` shows the indexed commit, and a mismatch just means run the script again.
- First run on a machine downloads the CLI once (npx, ~1 min) and then indexes in under a minute at 9a7a1e7: 7,080 nodes, 15,650 edges, 607 flows.
- The index is per checkout, not per clone: a fresh clone has none until `./scripts/gitnexus.sh` runs.
- Keyword search (`query`) needs the LadybugDB `fts` extension. When it is missing, `query` returns empty results and says so; use `context`/`impact`/`grep` instead. The script prints the warning once.
- Do not let `gitnexus analyze` rewrite this block: `scripts/gitnexus.sh` always passes `--skip-agents-md --skip-skills`.
<!-- gitnexus:end -->
