"""Which installed add-ons have their code inside this package.

A user's instruction after 10.23: the conflict dialog may name another add-on
only when that add-on's code is really part of this package.  Every other
installed add-on is not mentioned at all - no dialog, no warning, no log line.

So this is not a list of names to trust.  Each entry names the file this package
would carry if that engine were merged into it, and a symbol only that engine
has; the entry counts only while the file is here and carries the symbol.  An
engine that leaves the package takes its announcement with it, and a package
that never had it never mentions that add-on.

``installTasks.py`` uses the same table through ``bundled_ids(package_dir)``:
it runs before the package is imported, so it passes the folder the files are
in rather than relying on ``__file__``.
"""

from __future__ import annotations

import os

#: add-on id NVDA reports, the name the dialog shows, the file in this package
#: that engine lives in, and a line only that engine has.
BUNDLED = (
    ("browserNav", "BrowserNav", os.path.join("browserNavEngine", "__init__.py"), "class BrowserNavMixin"),
    ("SentenceNav", "SentenceNav", "sentenceNavEngine.py", "class SentenceNavMixin"),
    ("phoneticPunctuation", "Earcons and Speech Rules", "phoneticPunctuation.py", "class AudioRule"),
)


def carries(relative_path: str, symbol: str, package_dir: str | None = None) -> bool:
    """Whether this package really carries that engine's code."""
    base = package_dir or os.path.dirname(os.path.abspath(__file__))
    try:
        with open(os.path.join(base, relative_path), "r", encoding="utf-8", errors="replace") as handle:
            source = handle.read()
    except OSError:
        return False
    return symbol in source


def bundled_ids(package_dir: str | None = None) -> dict[str, str]:
    """{add-on id: the name to show} for the bundled engines that are here."""
    found: dict[str, str] = {}
    for addon_id, display, relative_path, symbol in BUNDLED:
        if carries(relative_path, symbol, package_dir):
            found[addon_id] = display
    return found
