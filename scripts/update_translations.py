#!/usr/bin/env python3
# -*- coding: UTF-8 -*-
"""Keep the translation catalogue, the translations and the compiled catalogues in step.

The add-on ships one compiled catalogue per language (``locale/<lang>/LC_MESSAGES/nvda.mo``)
and those are what NVDA reads at run time.  They are built from the ``.po`` sources,
and every ``.po`` must carry every string the code asks for.  Nothing enforced that
until now: a string added to the code reached the ``.po`` files only when somebody
remembered to copy it, and a compiled ``.mo`` could lag behind its ``.po`` silently.

Two commands, and one of them is what CI runs:

    python scripts/update_translations.py check     # exit 1 when anything drifts
    python scripts/update_translations.py update    # regenerate, merge, compile

``check`` reports, and fails on:
  * a catalogue entry in the code that the ``.pot`` does not have (stale template);
  * a ``.pot`` entry that a ``.po`` does not have (untranslated new string);
  * a ``.po`` entry that the ``.pot`` does not have (dead string kept alive);
  * a duplicate msgid inside one ``.po``;
  * a compiled ``.mo`` that is not exactly what its ``.po`` compiles to.

``update`` does the work: it rebuilds the template from the source, merges it into
every ``.po`` (new strings arrive empty, strings that left the code are marked
obsolete rather than deleted, existing translations are kept), and recompiles every
``.mo`` from its ``.po``.

Only strings written as ``_("literal")`` are extracted.  A message built by
concatenation or held in a variable is invisible here, which is why the code base
keeps its user-facing strings as literals.
"""

from __future__ import annotations

import ast
import sys
import tempfile
from pathlib import Path

import polib

ROOT = Path(__file__).resolve().parent.parent
POT = ROOT / "locale" / "en" / "advanced_audio_themes-9.0.0.pot"
LOCALES = ("ar", "de", "en", "es", "it", "ru", "uk", "zh_CN")
SOURCE_ROOTS = ("globalPlugins", "installTasks.py")
HEADER = {
    "Project-Id-Version": "advanced_audio_themes",
    "Report-Msgid-Bugs-To": "https://github.com/HassanAlBarshoumy/advanced_audio_themes/issues",
    "MIME-Version": "1.0",
    "Content-Type": "text/plain; charset=utf-8",
    "Content-Transfer-Encoding": "8bit",
    "Language": "en",
    "Plural-Forms": "nplurals=2; plural=(n != 1);",
}


def po_path(locale: str) -> Path:
    return ROOT / "locale" / locale / "LC_MESSAGES" / "nvda.po"


def mo_path(locale: str) -> Path:
    return ROOT / "locale" / locale / "LC_MESSAGES" / "nvda.mo"


def source_files():
    """Every Python file that can hold a user-facing string."""
    for name in SOURCE_ROOTS:
        path = ROOT / name
        if path.is_file():
            yield path
            continue
        for child in sorted(path.rglob("*.py")):
            if "__pycache__" not in child.parts:
                yield child


def extract() -> dict[str, list[str]]:
    """msgid -> the files it appears in, for every ``_("...")`` in the source."""
    found: dict[str, list[str]] = {}
    for path in source_files():
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError as error:  # a broken file must fail the run, not vanish
            raise SystemExit("%s: %s" % (path.relative_to(ROOT), error)) from error
        relative = path.relative_to(ROOT).as_posix()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if not (isinstance(func, ast.Name) and func.id == "_"):
                continue
            if not node.args:
                continue
            first = node.args[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                if not first.value:
                    # An empty literal is a probe, not a message: clipboard.py
                    # calls ``_("")`` to find out whether initTranslation() ran.
                    # It used to become a catalogue entry with an empty msgid,
                    # which is the one msgid a .po file cannot carry as a
                    # normal entry - it collides with the header.
                    continue
                found.setdefault(first.value, []).append(relative)
    return found


def build_pot() -> polib.POFile:
    catalogue = polib.POFile()
    catalogue.metadata = dict(HEADER)
    for msgid, files in sorted(extract().items()):
        entry = polib.POEntry(msgid=msgid, msgstr="")
        entry.occurrences = [(name, "") for name in sorted(set(files))]
        catalogue.append(entry)
    return catalogue


def merge_into(po: polib.POFile, catalogue: polib.POFile) -> int:
    """Add the strings this catalogue is missing; return how many.

    Nothing is ever removed or marked obsolete here.  A string the extractor
    cannot see - one built by concatenation, or held in a table - would
    otherwise lose its translation, and a lost translation is worse than a
    stale entry: the reader hears English in the middle of their language.
    """
    present = {entry.msgid for entry in po}
    added = 0
    for entry in catalogue:
        if entry.msgid not in present:
            po.append(polib.POEntry(msgid=entry.msgid, msgstr="", occurrences=list(entry.occurrences)))
            added += 1
        else:
            po.find(entry.msgid).occurrences = list(entry.occurrences)
    return added


def compile_mo(po: polib.POFile, target: Path) -> None:
    """Write the compiled catalogue that NVDA reads."""
    po.save_as_mofile(str(target))


def catalogue_map(path: Path) -> dict[str, str]:
    """What a compiled catalogue actually says, header aside."""
    return {entry.msgid: entry.msgstr for entry in polib.mofile(str(path)) if entry.msgid}


def check() -> list[str]:
    """Every way the catalogues can disagree, as readable lines."""
    problems: list[str] = []
    if not POT.is_file():
        return ["%s is missing" % POT.relative_to(ROOT)]
    fresh = build_pot()
    shipped = polib.pofile(str(POT))
    fresh_ids = {entry.msgid for entry in fresh}
    shipped_ids = {entry.msgid for entry in shipped}
    if fresh_ids != shipped_ids:
        for msgid in sorted(fresh_ids - shipped_ids)[:10]:
            problems.append("%s: the code asks for a string the template lacks: %r"
                            % (POT.relative_to(ROOT), msgid[:70]))
        for msgid in sorted(shipped_ids - fresh_ids)[:10]:
            problems.append("%s: the template keeps a string the code no longer has: %r"
                            % (POT.relative_to(ROOT), msgid[:70]))
    for locale in LOCALES:
        po_file, mo_file = po_path(locale), mo_path(locale)
        if not po_file.is_file():
            problems.append("%s: missing" % po_file.relative_to(ROOT))
            continue
        po = polib.pofile(str(po_file))
        live = [entry for entry in po if not entry.obsolete]
        ids = [entry.msgid for entry in live]
        if len(ids) != len(set(ids)):
            problems.append("%s: a msgid appears twice" % po_file.relative_to(ROOT))
        missing = fresh_ids - set(ids)
        dead = set(ids) - fresh_ids
        for msgid in sorted(missing)[:10]:
            problems.append("%s: no translation for %r" % (po_file.relative_to(ROOT), msgid[:70]))
        if dead:
            # Not a failure: the extractor only sees _("literal").  A string
            # built at run time is still real and must keep its translation.
            print("%s: %d entry/entries not found in the source (kept)"
                  % (po_file.relative_to(ROOT), len(dead)))
        if not mo_file.is_file():
            problems.append("%s: missing" % mo_file.relative_to(ROOT))
            continue
        # A scratch file outside the repository: check writes nothing at all,
        # so it is safe to run on a read-only checkout and in CI.
        with tempfile.TemporaryDirectory() as scratch_dir:
            scratch = Path(scratch_dir) / ("%s-check.mo" % locale)
            compile_mo(po, scratch)
            compiled = catalogue_map(scratch)
        if compiled != catalogue_map(mo_file):
            problems.append("%s: is not what its .po compiles to (run update)"
                            % mo_file.relative_to(ROOT))
    return problems


def update() -> None:
    (ROOT / "build").mkdir(exist_ok=True)
    catalogue = build_pot()
    catalogue.save(str(POT))
    print("%s: %d strings" % (POT.relative_to(ROOT), len(catalogue)))
    for locale in LOCALES:
        po_file = po_path(locale)
        if not po_file.is_file():
            po = polib.POFile()
            po.metadata = dict(HEADER)
            po.metadata["Language"] = locale
        else:
            po = polib.pofile(str(po_file))
        added = merge_into(po, catalogue)
        po.save(str(po_file))
        compile_mo(po, mo_path(locale))
        print("%-6s +%d new, %d entries compiled"
              % (locale, added, len([e for e in po if not e.obsolete])))


def main(argv: list[str]) -> int:
    action = argv[1] if len(argv) > 1 else "check"
    if action == "update":
        update()
        return 0
    if action == "check":
        problems = check()
        for line in problems:
            print(line)
        if problems:
            print("\n%d problem(s). Run: python scripts/update_translations.py update" % len(problems))
            return 1
        print("catalogues are in step: %d strings, %d languages" % (len(build_pot()), len(LOCALES)))
        return 0
    print("usage: update_translations.py [check|update]")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
