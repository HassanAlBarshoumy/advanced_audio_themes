# -*- coding: UTF-8 -*-
"""The catalogues must agree with the code, and the .mo files with their .po.

``scripts/update_translations.py`` is the one command that keeps the template,
the translations and the compiled catalogues in step.  This test runs its
``check`` so a string added to the code cannot reach a release without reaching
the eight catalogues first, and so a compiled ``.mo`` cannot lag behind the
``.po`` it was built from.
"""

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "update_translations.py"


class TestTranslationCatalog(unittest.TestCase):
    def test_the_catalogues_are_in_step_with_the_code(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "check"],
            capture_output=True, text=True, cwd=str(ROOT),
        )
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("catalogues are in step", result.stdout)

    def test_every_language_ships_a_compiled_catalogue(self):
        for locale in ("ar", "de", "en", "es", "it", "ru", "uk", "zh_CN"):
            mo = ROOT / "locale" / locale / "LC_MESSAGES" / "nvda.mo"
            self.assertTrue(mo.is_file(), "%s is missing" % mo.relative_to(ROOT))
            self.assertGreater(mo.stat().st_size, 0, "%s is empty" % mo.relative_to(ROOT))


if __name__ == "__main__":
    unittest.main()
