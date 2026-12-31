# -*- coding: UTF-8 -*-
"""The bundled sound packs ship OGG, and every stored path still resolves.

The packs were converted from WAV to OGG to shrink the download, so three
things have to stay true or a blind user hears silence and gets no message:

* no pack ships a WAV file any more, so nothing can quietly depend on one;
* a stored path written before the conversion (``classic\\news.wav``, in a
  saved rule or in the shipped defaults) still resolves to the OGG file with
  the same name stem;
* every player that used to open a bundled file with the ``wave`` module now
  decodes by format, because ``wave`` cannot read OGG at all.

The shipped default rules are covered too: two of them used to carry a path on
the developer's own machine, and the rest named ``.wav`` files.
"""

import json
import os
import sys
import unittest

import nvda_stubs
import support

sys.path.insert(0, str(support.ROOT))
nvda_stubs.install()

from globalPlugins.audiothemes import utils  # noqa: E402

SOUND_ROOTS = (
    "sounds",
    "globalPlugins/audiothemes/Themes",
    "globalPlugins/audiothemes/typingSounds",
)
RULES = "globalPlugins/audiothemes/defaultEarconsAndSpeechRules.json"
BEEPER = "globalPlugins/audiothemes/browserNavEngine/beeper.py"
QUICKJUMP = "globalPlugins/audiothemes/browserNavEngine/quickJump.py"
COMMANDS = "globalPlugins/audiothemes/commands.py"
PP_GUI = "globalPlugins/audiothemes/phoneticPunctuationGui.py"


def bundled_sound_files():
    """Every audio file shipped in a bundled pack, as a relative path."""
    found = []
    for root in SOUND_ROOTS:
        for folder, _sub, files in os.walk(support.ROOT / root):
            for name in files:
                if name.lower().endswith(utils.BUNDLED_SOUND_EXTENSIONS):
                    found.append(os.path.join(folder, name))
    return found


def default_rules():
    return json.loads(support.read_text(RULES))


class TestBundledFormats(unittest.TestCase):
    def test_packs_ship_no_wav_files(self):
        wavs = [p for p in bundled_sound_files() if p.lower().endswith(".wav")]
        self.assertEqual(wavs, [], "a bundled pack still ships WAV: %r" % (wavs[:3],))

    def test_every_bundled_sound_uses_a_decodable_format(self):
        files = bundled_sound_files()
        self.assertGreater(len(files), 300, "the bundled packs are missing")
        for path in files:
            self.assertIn(
                os.path.splitext(path)[1].lower(),
                utils.BUNDLED_SOUND_EXTENSIONS,
                path,
            )

    def test_supported_extensions_cover_what_the_packs_ship(self):
        # handler.NATIVE_FORMATS is what the theme scanner accepts; the two
        # lists must not drift, or a converted theme sound becomes invisible.
        handler = support.read_text("globalPlugins/audiothemes/handler.py")
        native = handler.split("NATIVE_FORMATS = {", 1)[1].split("}", 1)[0]
        for ext in utils.BUNDLED_SOUND_EXTENSIONS:
            self.assertIn('"%s"' % ext.strip("."), native)


class TestStoredPathsKeepWorking(unittest.TestCase):
    def test_a_stored_wav_name_resolves_to_the_ogg_file(self):
        resolved = utils.resolveSoundsRelPath("classic/news.wav")
        self.assertIsNotNone(resolved, "a saved rule naming news.wav went silent")
        self.assertTrue(resolved.lower().endswith(".ogg"), resolved)
        self.assertTrue(os.path.isfile(resolved))

    def test_a_stored_backslash_name_resolves(self):
        self.assertIsNotNone(utils.resolveSoundsRelPath("classic\\news.wav"))

    def test_the_current_extension_still_resolves(self):
        resolved = utils.resolveSoundsRelPath("classic/news.ogg")
        self.assertIsNotNone(resolved)
        self.assertTrue(os.path.isfile(resolved))

    def test_an_unknown_name_is_still_none(self):
        self.assertIsNone(utils.resolveSoundsRelPath("classic/no-such-sound.wav"))
        self.assertIsNone(utils.resolveSoundsRelPath(""))

    def test_a_category_holding_only_ogg_is_still_found(self):
        path = utils.resolveSoundsCategoryPath("classic")
        self.assertIsNotNone(path)
        entries = [
            name
            for name in os.listdir(path)
            if name.lower().endswith(utils.BUNDLED_SOUND_EXTENSIONS)
        ]
        self.assertTrue(entries, "the category folder has no playable sound")


class TestShippedDefaultRules(unittest.TestCase):
    def test_no_rule_carries_an_absolute_path(self):
        for rule in default_rules():
            for field in ("wavFile", "builtInWavFile"):
                value = rule.get(field) or ""
                self.assertNotIn(":\\", value, "absolute path in %s: %r" % (field, value))
                self.assertFalse(value.startswith("\\\\"), value)

    def test_every_built_in_sound_exists(self):
        missing = []
        for rule in default_rules():
            stored = rule.get("builtInWavFile")
            if not stored:
                continue
            if utils.resolveSoundsRelPath(stored) is None:
                missing.append(stored)
        self.assertEqual(missing, [], "default rules point at missing sounds")

    def test_the_bracket_rules_no_longer_carry_a_local_path(self):
        brackets = [r for r in default_rules() if r.get("comment") in ("[", "]")]
        self.assertEqual(len(brackets), 2, "the bracket rules are gone")
        for rule in brackets:
            self.assertEqual(rule.get("wavFile"), "")
            self.assertTrue(rule.get("builtInWavFile", "").lower().endswith(".ogg"))

    def test_a_built_in_wave_rule_never_names_a_wav_file(self):
        for rule in default_rules():
            if rule.get("ruleType") != "builtInWave":
                continue
            self.assertFalse(
                (rule.get("builtInWavFile") or "").lower().endswith(".wav"),
                "rule still names a WAV file: %r" % (rule.get("builtInWavFile"),),
            )


class TestPlayersDecodeByFormat(unittest.TestCase):
    def test_beeper_does_not_open_the_chime_with_the_wave_module(self):
        source = support.read_text(BEEPER)
        self.assertNotIn("wave.open(", source)
        self.assertNotIn("\nimport wave\n", source)
        self.assertIn("decodeSoundToFloat", source)
        self.assertIn('resolveSoundsRelPath("classic/on.wav")', source)

    def test_browser_nav_bookmark_earcons_use_the_shared_decoder(self):
        source = support.read_text(QUICKJUMP)
        self.assertIn("utils.decodeSoundToFloat(absPath)", source)
        self.assertIn("utils.resolveSoundsRelPath(storedPath)", source)

    def test_the_phonetic_punctuation_player_dispatches_by_extension(self):
        source = support.read_text(COMMANDS)
        self.assertIn("elif ext == '.ogg':", source)
        # The WAV decoder must not be tried first for every format any more.
        first_try = source.split("decoded = None", 1)[1].split("if self.buf is None", 1)[0]
        self.assertNotIn("wav_decode.decode_wav_to_float", first_try.split("if ext ==", 1)[0])

    def test_the_sound_pickers_list_every_bundled_format(self):
        source = support.read_text(PP_GUI)
        self.assertIn("BUNDLED_SOUND_EXTENSIONS", source)
        self.assertNotIn('ext = ".wav"', source)


if __name__ == "__main__":
    unittest.main()
