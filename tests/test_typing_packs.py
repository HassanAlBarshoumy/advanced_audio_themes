# -*- coding: UTF-8 -*-
"""Typing sound packs: where they are stored and which folder plays.

Two user-visible defects are covered here.  Packs used to be installed inside
the add-on folder, which NVDA replaces on every update, so every imported pack
was lost (issue #4).  And a theme that shipped its own typingSounds folder
silently overrode the pack the user picked.
"""

import os
import tempfile
import unittest

import support

STORAGE = "globalPlugins/audiothemes/typing_pack_storage.py"
HANDLER = "globalPlugins/audiothemes/handler.py"
SETTINGS = "globalPlugins/audiothemes/settings.py"


class StorageCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.storage = support.load_module(STORAGE, "typing_pack_storage")

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.root = self._dir.name
        self.addCleanup(self._dir.cleanup)
        self.user = os.path.join(self.root, "user")
        self.bundled = os.path.join(self.root, "bundled")
        os.makedirs(self.user)
        os.makedirs(self.bundled)

    def make_pack(self, parent, name, sounds=("a.wav",)):
        path = os.path.join(parent, name)
        os.makedirs(path)
        for sound in sounds:
            with open(os.path.join(path, sound), "wb") as handle:
                handle.write(b"RIFF")
        return path


class TestPackListing(StorageCase):
    def test_user_packs_come_first_and_names_are_unique(self):
        self.make_pack(self.bundled, "1blueSwitch")
        self.make_pack(self.user, "mine")
        packs = self.storage.list_packs([self.user, self.bundled])
        self.assertEqual(packs[0], "mine")
        self.assertEqual(sorted(packs), ["1blueSwitch", "mine"])

    def test_a_name_present_in_both_folders_is_listed_once(self):
        self.make_pack(self.bundled, "shared")
        self.make_pack(self.user, "shared")
        self.assertEqual(self.storage.list_packs([self.user, self.bundled]), ["shared"])

    def test_a_missing_root_is_skipped(self):
        self.make_pack(self.bundled, "only")
        packs = self.storage.list_packs([os.path.join(self.root, "absent"), self.bundled])
        self.assertEqual(packs, ["only"])

    def test_files_are_not_packs(self):
        self.make_pack(self.bundled, "real")
        with open(os.path.join(self.bundled, "notes.txt"), "w", encoding="utf-8") as handle:
            handle.write("x")
        self.assertEqual(self.storage.list_packs([self.bundled]), ["real"])

    def test_pack_path_prefers_the_user_folder(self):
        self.make_pack(self.bundled, "shared")
        user_pack = self.make_pack(self.user, "shared")
        self.assertEqual(
            self.storage.pack_path("shared", [self.user, self.bundled]), user_pack
        )
        self.assertEqual(
            self.storage.pack_path("1blueSwitch", [self.user, self.bundled]), None
        )


class TestWhichFolderPlays(StorageCase):
    """The user's choice wins over a theme's own typing sounds (defect 4)."""

    def setUp(self):
        super().setUp()
        self.pack = self.make_pack(self.bundled, "1blueSwitch")
        self.other = self.make_pack(self.bundled, "packA")
        self.theme = os.path.join(self.root, "theme")
        os.makedirs(os.path.join(self.theme, "typingSounds"))

    def resolve(self, selected, theme_dir=None, source="pack"):
        return self.storage.resolve_typing_dirs(
            selected, [self.user, self.bundled], theme_dir, source=source
        )

    def theme_sounds(self):
        return os.path.join(self.theme, "typingSounds")

    def test_mode_pack_the_selected_pack_wins(self):
        directories, reason = self.resolve("packA", self.theme_sounds(), "pack")
        self.assertEqual(directories, [self.other])
        self.assertEqual(reason, self.storage.PACK)

    def test_mode_pack_is_the_default_mode(self):
        directories, reason = self.resolve("packA", self.theme_sounds())
        self.assertEqual(directories, [self.other])
        self.assertEqual(reason, self.storage.PACK)

    def test_mode_theme_the_theme_folder_wins(self):
        directories, reason = self.resolve("packA", self.theme_sounds(), "theme")
        self.assertEqual(directories, [self.theme_sounds()])
        self.assertEqual(reason, self.storage.THEME)

    def test_mode_mix_puts_the_theme_first_and_the_pack_after_it(self):
        directories, reason = self.resolve("packA", self.theme_sounds(), "mix")
        self.assertEqual(directories, [self.theme_sounds(), self.other])
        self.assertEqual(reason, self.storage.MIX)

    def test_mode_mix_without_theme_sounds_uses_the_pack(self):
        directories, reason = self.resolve("packA", None, "mix")
        self.assertEqual(directories, [self.other])
        self.assertEqual(reason, self.storage.PACK)

    def test_mode_theme_without_theme_sounds_falls_back_to_the_selected_pack(self):
        directories, reason = self.resolve("packA", None, "theme")
        self.assertEqual(directories, [self.other])
        self.assertEqual(reason, self.storage.THEME_MISSING)
        # Nothing selected at all: the bundled default still plays.
        directories, reason = self.resolve("", None, "theme")
        self.assertEqual(directories, [self.pack])
        self.assertEqual(reason, self.storage.THEME_MISSING)

    def test_an_uninstalled_pack_falls_back_to_the_theme_then_the_default(self):
        directories, reason = self.resolve("gone", self.theme_sounds(), "pack")
        self.assertEqual(directories, [self.theme_sounds()])
        self.assertEqual(reason, self.storage.FALLBACK_THEME)
        directories, reason = self.resolve("gone", None, "pack")
        self.assertEqual(directories, [self.pack])
        self.assertEqual(reason, self.storage.FALLBACK_DEFAULT)

    def test_no_pack_at_all_is_reported_as_none(self):
        empty = os.path.join(self.root, "empty")
        os.makedirs(empty)
        directories, reason = self.storage.resolve_typing_dirs("gone", [empty], None)
        self.assertEqual(directories, [])
        self.assertEqual(reason, self.storage.NONE)

    def test_an_empty_selection_is_not_the_theme(self):
        # "" means "nothing stored yet"; it must not be read as the sentinel.
        directories, reason = self.resolve("", self.theme_sounds(), "pack")
        self.assertEqual(reason, self.storage.FALLBACK_THEME)
        self.assertEqual(directories, [self.theme_sounds()])

    def test_the_per_app_sentinel_forces_the_theme(self):
        directories, reason = self.resolve(
            self.storage.THEME_SENTINEL, self.theme_sounds(), "pack"
        )
        self.assertEqual(directories, [self.theme_sounds()])
        self.assertEqual(reason, self.storage.THEME)


class TestWhichFilePlays(unittest.TestCase):
    """Play-time picker: the mode decides which folder a key plays from."""

    @classmethod
    def setUpClass(cls):
        cls.namespace = support.load_parts(
            HANDLER,
            functions=("pick_typing_sound",),
            extra_globals={
                "os": os,
                "random": __import__("random"),
                "_SPECIAL_VK_FILE_MAP": {13: "enter", 8: "backspace"},
            },
        )
        cls.pick = staticmethod(cls.namespace["pick_typing_sound"])

    @staticmethod
    def cache(files):
        return {
            "files": list(files),
            "valid_choices": [
                name for name in files
                if os.path.splitext(name)[0].lower() not in ("enter", "backspace")
            ],
        }

    def test_a_normal_key_uses_the_first_folder(self):
        sources = [("theme", self.cache(["a.wav"])), ("pack", self.cache(["b.wav"]))]
        self.assertEqual(self.pick(sources, 65), os.path.join("theme", "a.wav"))

    def test_a_special_key_takes_the_first_folder_that_has_it(self):
        sources = [
            ("theme", self.cache(["a.wav"])),
            ("pack", self.cache(["enter.wav", "b.wav"])),
        ]
        self.assertEqual(self.pick(sources, 13), os.path.join("pack", "enter.wav"))

    def test_the_theme_keeps_its_own_special_key(self):
        sources = [
            ("theme", self.cache(["enter.wav", "a.wav"])),
            ("pack", self.cache(["enter.wav"])),
        ]
        self.assertEqual(self.pick(sources, 13), os.path.join("theme", "enter.wav"))

    def test_a_normal_key_never_plays_a_special_sound(self):
        sources = [("theme", self.cache(["enter.wav", "a.wav"]))]
        for _ in range(5):
            self.assertEqual(self.pick(sources, 65), os.path.join("theme", "a.wav"))

    def test_no_folder_with_sounds_returns_none(self):
        self.assertIsNone(self.pick([("theme", self.cache([]))], 65))
        self.assertIsNone(self.pick([], 65))

    def test_only_special_files_still_play_for_a_normal_key(self):
        sources = [("theme", self.cache(["enter.wav"]))]
        self.assertEqual(self.pick(sources, 65), os.path.join("theme", "enter.wav"))


class TestSourceNormalization(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.namespace = support.load_parts(
            HANDLER,
            functions=("normalize_typing_sound_source",),
            extra_globals={
                "TYPING_SOUND_SOURCES": ("pack", "theme", "mix"),
                "TYPING_SOUND_SOURCE_PACK": "pack",
            },
        )
        cls.normalize = staticmethod(cls.namespace["normalize_typing_sound_source"])

    def test_the_three_modes_are_kept(self):
        for mode in ("pack", "theme", "mix"):
            self.assertEqual(self.normalize(mode), mode)

    def test_anything_unknown_is_the_default_mode(self):
        for value in ("", None, "THEME", "theme ", 3):
            self.assertEqual(self.normalize(value), "pack")


class TestRuntimeWiring(unittest.TestCase):
    """The runtime must use the user folder and the shared resolver."""

    def test_handler_stores_packs_in_the_user_folder(self):
        text = support.read_text(HANDLER)
        self.assertIn(
            'TYPING_SOUNDS_DIR = os.path.join(globalVars.appArgs.configPath, "audio-themes-typing-sounds")',
            text,
        )
        # The install target is the user folder, not the add-on folder.
        install = text.split("def install_typing_soundPackage", 1)[1]
        self.assertIn("typing_root = os.path.abspath(TYPING_SOUNDS_DIR)", install)

    def test_play_path_goes_through_the_resolver(self):
        text = support.read_text(HANDLER)
        self.assertIn("resolve_typing_sound_dirs(", text)
        self.assertIn("pick_typing_sound(", text)
        self.assertNotIn(
            'os.path.join(os.path.dirname(__file__), "typingSounds", typing_pack)',
            text,
        )

    def test_the_source_setting_is_a_stable_value_with_a_pack_default(self):
        spec = support.load_parts(
            HANDLER, constants=("audiothemes_config_defaults",)
        )["audiothemes_config_defaults"]
        self.assertIn("typing_sound_source", spec)
        self.assertIn("default='pack'", spec["typing_sound_source"])

    def test_the_new_mode_is_announced_once_when_it_changes(self):
        text = support.read_text(HANDLER)
        self.assertIn("self._note_typing_sound_source()", text)
        note = text.split("    def _note_typing_sound_source", 1)[1].split(
            "    def _refresh_dependent_caches", 1
        )[0]
        self.assertIn("ui.message", note)
        self.assertIn('_("Typing sound source: {source}")', note)
        self.assertIn("if previous is None or previous == source", note)

    def test_settings_store_the_value_not_the_label(self):
        text = support.read_text(SETTINGS)
        # One label for one concept: the per-app option reuses the global
        # mode label instead of a second wording of the same idea.
        self.assertIn(
            "_THEME_TYPING_LABEL = TYPING_SOUND_SOURCE_LABELS[TYPING_SOUND_SOURCE_THEME]",
            text,
        )
        self.assertNotIn('"Use the theme\'s own typing sounds"', text)
        self.assertIn('conf["typing_sound_pack"] = selected_pack', text)
        self.assertIn('conf["typing_sound_source"] = selected_source', text)
        self.assertNotIn(
            'conf["typing_sound_pack"] = self.typingPackCombobox.GetStringSelection()',
            text,
        )
        self.assertNotIn(
            'conf["typing_sound_source"] = self.typingSourceCombobox.GetStringSelection()',
            text,
        )
        # Per app, the theme option is still offered (it forces the theme mode
        # for that app), and it is stored as the sentinel.
        self.assertIn('[_THEME_TYPING_LABEL] + self.typingPackChoices', text)
        self.assertIn('[THEME_TYPING_PACK] + self.typingPackValues', text)


if __name__ == "__main__":
    unittest.main()
