# -*- coding: UTF-8 -*-
"""Themes and files: the ten defects found in the themes/files audit.

Each test here fails on 059aaa2 and passes on this change:

1. NVDA+Alt+T stored the theme's display name in ``active_theme``, which holds
   a folder name, so the shortcut announced a theme it never activated.
2. Downloading an optional pack deleted an existing folder of the same name
   without a question.
3. The "the active theme cannot be removed" guard read ``activeTheme`` and the
   add-on stores ``active_theme``, so it never fired.
5. Listing the themes wrote ``info.json`` into any folder that lacked one.
6. A name in Arabic (or any non-ASCII script) collapsed to "Theme", so the
   second such theme replaced the first.
7. A package with no usable name was installed in a hex folder, or under the
   temporary download file's name.
8. Deleting a theme whose folder is read-only raised out of the dialog.
9. ``info.json`` with a number or a list where a string belongs broke the
   settings panel and the About dialog.
10. A package whose entries sit under one folder had its sub folders flattened.
11. A folder import followed a symlink and had no cap at all.
"""

import __future__
import ast
import json
import os
import stat
import tempfile
import types
import unittest
import zipfile
from typing import ClassVar

import nvda_runtime as rt
import support

HANDLER = "globalPlugins/audiothemes/handler.py"
SETTINGS = "globalPlugins/audiothemes/settings.py"
PACKS = "globalPlugins/audiothemes/optional_packs.py"
PACKS_GUI = "globalPlugins/audiothemes/optional_packs_gui.py"
AUDIO = b"OggS\x00\x02" + b"\x00" * 32


def write_zip(path, entries):
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in entries:
            archive.writestr(name, data)
    return path


class ScopeCase(unittest.TestCase):
    """Real handler module against a temporary themes folder."""

    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        import importlib

        cls.handler = importlib.import_module("globalPlugins.audiothemes.handler")
        cls.wx = cls.h.runtime.modules["wx"][0]

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.themes = os.path.join(self.root, "themes")
        os.makedirs(self.themes)
        self.saved_themes = self.handler.THEMES_DIR
        self.handler.THEMES_DIR = self.themes
        self.h.runtime.message_boxes = []
        self.h.runtime.message_box_result = self.wx.YES
        # The fixtures here are text standing in for audio; the drop step has
        # its own test, so it is neutralised for this one.
        self.handler.drop_unreadable_audio = lambda *a, **k: []

    def tearDown(self):
        self.handler.THEMES_DIR = self.saved_themes
        self.tmp.cleanup()

    # -- helpers ---------------------------------------------------------
    def theme_folder(self, folder, info=None, sounds=True):
        path = os.path.join(self.themes, folder)
        os.makedirs(path, exist_ok=True)
        if info is not None:
            with open(os.path.join(path, "info.json"), "w", encoding="utf-8") as handle:
                json.dump(info, handle, ensure_ascii=False)
        if sounds:
            with open(os.path.join(path, "button.ogg"), "wb") as handle:
                handle.write(AUDIO)
        return path

    def package(self, name, entries):
        return write_zip(os.path.join(self.root, name), entries)

    def install(self, path, display_name=None):
        return self.handler.AudioThemesHandler.install_audio_themePackage(path, display_name)

    def themes_now(self):
        self.handler.AudioThemesHandler._invalidate_themes_cache()
        return {t.folder: t.name for t in self.handler.AudioThemesHandler.get_installed_themes()}


class TestListingWritesNothing(ScopeCase):
    """Defect 5: listing the themes wrote info.json into the user's folder."""

    def test_a_folder_without_info_json_is_listed_and_left_alone(self):
        folder = self.theme_folder("my_backup", info=None)
        with open(os.path.join(folder, "notes.txt"), "w", encoding="utf-8") as handle:
            handle.write("mine")
        themes = self.themes_now()
        self.assertEqual(["button.ogg", "notes.txt"], sorted(os.listdir(folder)))
        self.assertIn("my_backup", themes)

    def test_the_folder_name_is_the_display_name(self):
        self.theme_folder("my_backup", info=None)
        self.assertEqual("my_backup", self.themes_now()["my_backup"])

    def test_listing_a_whole_folder_writes_nothing_anywhere(self):
        self.theme_folder("one", info=None)
        self.theme_folder("two", info=None)
        before = {}
        for base, _dirs, names in os.walk(self.themes):
            for name in names:
                before[os.path.join(base, name)] = os.path.getsize(os.path.join(base, name))
        self.themes_now()
        after = {}
        for base, _dirs, names in os.walk(self.themes):
            for name in names:
                after[os.path.join(base, name)] = os.path.getsize(os.path.join(base, name))
        self.assertEqual(before, after)


class TestInfoTypes(ScopeCase):
    """Defect 9: a non-string field in info.json broke the settings panel."""

    def test_a_number_name_becomes_text(self):
        self.theme_folder("Bad", info={"name": 123})
        self.assertEqual("123", self.themes_now()["Bad"])

    def test_a_list_author_falls_back_to_unknown(self):
        folder = self.theme_folder("Bad", info={"name": "Bad", "author": ["x"]})
        theme = self.handler.AudioThemesHandler.get_theme_from_folder("Bad")
        self.assertEqual("Unknown", theme.author)
        self.assertEqual(os.path.join(self.themes, "Bad"), folder)

    def test_sorting_the_themes_no_longer_raises(self):
        self.theme_folder("Bad", info={"name": 123})
        self.theme_folder("Good", info={"name": "Good"})
        self.handler.AudioThemesHandler._invalidate_themes_cache()
        themes = self.handler.AudioThemesHandler.get_installed_themes()
        self.assertEqual(2, len(sorted(themes)))

    def test_the_about_line_reads_a_string(self):
        self.theme_folder("Bad", info={"name": 123, "author": ["x"]})
        theme = self.handler.AudioThemesHandler.get_theme_from_folder("Bad")
        # settings.py:3630 used to raise AttributeError here.
        self.assertEqual("Unknown", theme.todict().get("author", "").strip())


class TestFolderNames(ScopeCase):
    """Defect 6: every non-ASCII name became "Theme"."""

    def test_two_arabic_names_get_two_folders(self):
        for index, name in enumerate(("\u0623\u0635\u0648\u0627\u062a \u0647\u0627\u062f\u0626\u0629",
                                      "\u0623\u0635\u0648\u0627\u062a \u062d\u0627\u062f\u0629")):
            path = self.package("ar%d.zip" % index, [
                ("info.json", json.dumps({"name": name}, ensure_ascii=False).encode("utf-8")),
                ("button.ogg", AUDIO),
            ])
            self.assertTrue(self.install(path))
        folders = sorted(os.listdir(self.themes))
        self.assertEqual(2, len(folders))
        self.assertNotIn("Theme", folders)
        self.assertIn("\u0623\u0635\u0648\u0627\u062a_\u0647\u0627\u062f\u0626\u0629", folders)

    def test_a_name_with_only_emoji_still_gets_a_folder(self):
        path = self.package("emoji.zip", [
            ("info.json", json.dumps({"name": "\U0001F3B5\U0001F3B5"}).encode("utf-8")),
            ("button.ogg", AUDIO),
        ])
        self.assertTrue(self.install(path))
        self.assertEqual(["Theme"], os.listdir(self.themes))

    def test_a_reserved_windows_name_is_made_safe(self):
        sanitize = self.handler.AudioThemesHandler._sanitize_folder_name
        for reserved in ("CON", "nul", "COM1", "LPT9"):
            self.assertNotIn(
                sanitize(reserved).split(".")[0].upper(),
                {"CON", "NUL", "COM1", "LPT9"},
            )

    def test_a_very_long_name_is_shortened(self):
        sanitize = self.handler.AudioThemesHandler._sanitize_folder_name
        self.assertLessEqual(len(sanitize("a" * 300)), 64)
        self.assertTrue(sanitize("a" * 300))

    def test_a_traversal_name_still_cannot_escape(self):
        sanitize = self.handler.AudioThemesHandler._sanitize_folder_name
        self.assertEqual("etc", sanitize("../../etc"))
        self.assertNotIn("..", sanitize(".."))
        self.assertNotIn("/", sanitize("/abs/path"))


class TestPackageNaming(ScopeCase):
    """Defect 7: a package with no usable name landed in a hex folder."""

    def test_a_package_without_info_json_uses_its_file_name(self):
        path = self.package("My Theme.zip", [("button.ogg", AUDIO)])
        self.assertTrue(self.install(path))
        self.assertEqual(["My_Theme"], os.listdir(self.themes))

    def test_a_package_without_a_name_uses_the_callers_name(self):
        path = self.package("tmpab12cd.zip", [
            ("info.json", json.dumps({"author": "Someone"}).encode("utf-8")),
            ("button.ogg", AUDIO),
        ])
        self.assertTrue(self.install(path, "Store Theme"))
        self.assertEqual(["Store_Theme"], os.listdir(self.themes))
        self.assertEqual({"Store_Theme": "Store Theme"}, self.themes_now())

    def test_no_hex_folder_is_left_behind(self):
        path = self.package("tmpab12cd.zip", [("button.ogg", AUDIO)])
        self.assertTrue(self.install(path))
        self.assertEqual(["tmpab12cd"], os.listdir(self.themes))

    def test_the_chosen_name_is_written_so_the_list_keeps_it(self):
        path = self.package("pkg.zip", [
            ("info.json", json.dumps({"summary": "x"}).encode("utf-8")),
            ("button.ogg", AUDIO),
        ])
        self.assertTrue(self.install(path, "Store Name"))
        info_path = os.path.join(self.themes, "Store_Name", "info.json")
        with open(info_path, encoding="utf-8") as handle:
            info = json.load(handle)
        self.assertEqual("Store Name", info["name"])


class TestLegacyStructure(ScopeCase):
    """Defect 10: a package built from a folder had its sub folders flattened."""

    def test_sub_folders_keep_their_paths_and_nothing_is_overwritten(self):
        path = os.path.join(self.root, "legacy.zip")
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("MyTheme/", b"")
            archive.writestr("MyTheme/info.json", json.dumps({"name": "MyTheme"}))
            archive.writestr("MyTheme/button.ogg", b"ROOT")
            archive.writestr("MyTheme/sub/button.ogg", b"SUB")
            archive.writestr("MyTheme/typingSounds/enter.ogg", b"ENTER")
        self.assertTrue(self.install(path))
        folder = os.path.join(self.themes, "MyTheme")
        self.assertEqual(
            ["button.ogg", "info.json", "sub", "typingSounds"], sorted(os.listdir(folder))
        )
        with open(os.path.join(folder, "button.ogg"), "rb") as handle:
            self.assertEqual(b"ROOT", handle.read())
        with open(os.path.join(folder, "typingSounds", "enter.ogg"), "rb") as handle:
            self.assertEqual(b"ENTER", handle.read())


class TestFolderImport(ScopeCase):
    """Defect 11: a folder import followed a symlink and had no cap."""

    def source(self, name="Linked"):
        path = os.path.join(self.root, "source", name)
        os.makedirs(path)
        with open(os.path.join(path, "button.ogg"), "wb") as handle:
            handle.write(AUDIO)
        return path

    def test_a_symlinked_folder_is_not_followed(self):
        outside = os.path.join(self.root, "elsewhere")
        os.makedirs(outside)
        for index in range(5):
            with open(os.path.join(outside, "f%d.ogg" % index), "wb") as handle:
                handle.write(AUDIO)
        source = self.source()
        try:
            os.symlink(outside, os.path.join(source, "link"))
        except (OSError, NotImplementedError):
            self.skipTest("this platform does not allow creating a symlink")
        self.assertTrue(self.handler.AudioThemesHandler.install_audio_themeFolder(source))
        copied = []
        for base, _dirs, names in os.walk(os.path.join(self.themes, "Linked")):
            copied.extend(names)
        # button.ogg plus the info.json the install writes; nothing from the
        # folder the symlink pointed at.
        self.assertEqual(["button.ogg", "info.json"], sorted(copied))

    def test_a_folder_over_the_file_cap_is_refused_and_leaves_nothing(self):
        source = self.source()
        for index in range(6):
            with open(os.path.join(source, "extra%d.ogg" % index), "wb") as handle:
                handle.write(AUDIO)
        saved = self.handler.ARCHIVE_MAX_ENTRIES
        self.handler.ARCHIVE_MAX_ENTRIES = 5
        try:
            self.assertFalse(self.handler.AudioThemesHandler.install_audio_themeFolder(source))
        finally:
            self.handler.ARCHIVE_MAX_ENTRIES = saved
        self.assertFalse(os.path.exists(os.path.join(self.themes, "Linked")))

    def test_a_folder_over_the_byte_cap_is_refused_and_leaves_nothing(self):
        source = self.source()
        saved = self.handler.ARCHIVE_MAX_TOTAL_BYTES
        self.handler.ARCHIVE_MAX_TOTAL_BYTES = 8
        try:
            self.assertFalse(self.handler.AudioThemesHandler.install_audio_themeFolder(source))
        finally:
            self.handler.ARCHIVE_MAX_TOTAL_BYTES = saved
        self.assertFalse(os.path.exists(os.path.join(self.themes, "Linked")))

    def test_the_caps_are_the_ones_an_archive_import_uses(self):
        self.assertEqual(2000, self.handler.ARCHIVE_MAX_ENTRIES)
        self.assertEqual(64 * 1024 * 1024, self.handler.ARCHIVE_MAX_TOTAL_BYTES)


class TestRemoval(ScopeCase):
    """Defect 8: deleting a read-only theme raised out of the dialog."""

    def test_a_folder_that_cannot_be_deleted_is_reported_not_raised(self):
        folder = self.theme_folder("ReadOnly", info={"name": "ReadOnly"})
        theme = self.handler.AudioThemesHandler.get_theme_from_folder("ReadOnly")
        saved = self.handler.shutil.rmtree
        self.handler.shutil.rmtree = _refuse
        try:
            removed = self.handler.AudioThemesHandler.remove_audio_theme(theme)
        finally:
            self.handler.shutil.rmtree = saved
        self.assertFalse(removed)
        self.assertTrue(os.path.isdir(folder))

    def test_a_read_only_folder_on_disk_does_not_raise_either(self):
        if os.name != "posix":
            self.skipTest("a read-only folder is a POSIX check")
        folder = self.theme_folder("ReadOnly", info={"name": "ReadOnly"})
        theme = self.handler.AudioThemesHandler.get_theme_from_folder("ReadOnly")
        os.chmod(folder, stat.S_IRUSR | stat.S_IXUSR)
        try:
            self.assertFalse(self.handler.AudioThemesHandler.remove_audio_theme(theme))
        finally:
            os.chmod(folder, 0o755)
        self.assertTrue(os.path.isdir(folder))

    def test_a_removable_theme_is_still_removed(self):
        self.theme_folder("Gone", info={"name": "Gone"})
        theme = self.handler.AudioThemesHandler.get_theme_from_folder("Gone")
        self.assertTrue(self.handler.AudioThemesHandler.remove_audio_theme(theme))
        self.assertFalse(os.path.isdir(os.path.join(self.themes, "Gone")))


def _refuse(*args, **kwargs):
    raise OSError(13, "permission denied")


class TestRemovalMessage(unittest.TestCase):
    """Defect 8: a failed delete is now said once, not silently swallowed."""

    MESSAGE = (
        "Audio theme {name}: the folder could not be deleted. "
        "Its files may be in use, or you may not have permission to delete them."
    )

    def run_on_remove(self, removed):
        self.spoken = []
        self.boxes = []
        self.written = {}
        case = self
        theme = types.SimpleNamespace(
            folder="Broken", name="Broken", directory="/tmp/Broken"
        )

        class Handler:
            @staticmethod
            def remove_audio_theme(theme):
                return removed

            @staticmethod
            def get_installed_themes():
                return [theme]

        class Changed:
            @staticmethod
            def notify():
                return None

        namespace = {
            "__builtins__": __builtins__,
            "wx": _PanelWx(self),
            "_": lambda text: text,
            "log": support.StubLog(),
            "ui": _PanelUi(self),
            "config": types.SimpleNamespace(
                conf={"audiothemes": {"active_theme": "Broken"}}
            ),
            "conf_str": lambda conf, key, default: conf.get(key, default),
            "AudioThemesHandler": Handler,
            "active_theme_after_removal": lambda active, removed_folder, left: "Default",
            "notify_theme_changed": lambda reason: Changed.notify(),
            # The theme choice goes into the base profile, not into whichever
            # profile is active; the sandbox records it instead.
            "_theme_choice": lambda key, value: case.written.__setitem__(key, value),
            "Any": object,
        }
        tree = ast.parse((support.ROOT / SETTINGS).read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name == "AudioThemesSettingsPanel":
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == "onRemove":
                        module = ast.Module(body=[item], type_ignores=[])
                        ast.fix_missing_locations(module)
                        exec(
                            compile(
                                module,
                                SETTINGS,
                                "exec",
                                flags=__future__.annotations.compiler_flag,
                                dont_inherit=True,
                            ),
                            namespace,
                        )
        panel = _Panel(theme)
        panel.onRemove = namespace["onRemove"].__get__(panel, _Panel)
        panel.onRemove(None)
        return case.spoken

    def test_a_failed_delete_is_said_once(self):
        self.assertEqual([self.MESSAGE.format(name="Broken")], self.run_on_remove(False))

    def test_a_successful_delete_is_said_too(self):
        # It used to say nothing: the user confirmed a permanent delete and
        # only the list refreshed.  The removal and the theme that is active
        # now are both spoken.
        self.assertEqual(
            [
                "Audio theme Broken was removed. "
                "The active theme is now Default."
            ],
            self.run_on_remove(True),
        )
        self.assertEqual({"active_theme": "Default"}, self.written)


class _PanelWx:
    YES = 2
    NO = 8
    YES_NO = 10
    ICON_WARNING = 48

    def __init__(self, case):
        self.case = case

    def MessageBox(self, message, caption="", style=0):
        self.case.boxes.append((message, caption))
        return self.YES


class _PanelUi:
    def __init__(self, case):
        self.case = case

    def message(self, text):
        self.case.spoken.append(text)


class _Panel:
    def __init__(self, theme):
        self.selected_theme = theme
        self.refreshed = 0

    def _maintain_state(self):
        self.refreshed += 1


class PacksCase(ScopeCase):
    """Optional packs: the replace question and the active-theme guard."""

    def setUp(self):
        super().setUp()
        import importlib

        self.packs = importlib.import_module("globalPlugins.audiothemes.optional_packs")
        self.saved = (
            self.packs.THEMES_DIR,
            self.packs.PACKS_SOUNDS_DIR,
            self.packs.TYPING_SOUNDS_DIR,
        )
        self.packs.THEMES_DIR = self.themes
        self.packs.PACKS_SOUNDS_DIR = os.path.join(self.root, "sounds")
        self.packs.TYPING_SOUNDS_DIR = os.path.join(self.root, "typing")
        self.config = self.h.runtime.modules["config"][0].conf

    def tearDown(self):
        (
            self.packs.THEMES_DIR,
            self.packs.PACKS_SOUNDS_DIR,
            self.packs.TYPING_SOUNDS_DIR,
        ) = self.saved
        super().tearDown()

    def theme_pack_zip(self, content=b"STORE"):
        folder = "HAS_Future_sound_for_audiothemes"
        return write_zip(os.path.join(self.root, "pack.zip"), [
            ("%s/info.json" % folder, json.dumps({"name": folder})),
            ("%s/button.ogg" % folder, content),
        ])


class TestPackReplace(PacksCase):
    """Defect 2: a download deleted an existing theme folder silently."""

    def test_an_unmanaged_folder_is_not_replaced_without_permission(self):
        user_folder = self.theme_folder("HAS_Future_sound_for_audiothemes",
                                        info={"name": "mine"}, sounds=False)
        with open(os.path.join(user_folder, "button.ogg"), "wb") as handle:
            handle.write(b"MY OWN")
        archive = self.theme_pack_zip()
        with self.assertRaises(self.packs.PackError) as caught:
            self.packs.install_from_zip(archive, "theme-has-future", "small")
        self.assertEqual("exists", caught.exception.code)
        with open(os.path.join(user_folder, "button.ogg"), "rb") as handle:
            self.assertEqual(b"MY OWN", handle.read())

    def test_a_permitted_replace_still_replaces(self):
        user_folder = self.theme_folder("HAS_Future_sound_for_audiothemes",
                                        info={"name": "mine"}, sounds=False)
        self.packs.install_from_zip(
            self.theme_pack_zip(), "theme-has-future", "small", allow_replace=True
        )
        with open(os.path.join(user_folder, "button.ogg"), "rb") as handle:
            self.assertEqual(b"STORE", handle.read())

    def test_a_first_install_needs_no_permission(self):
        final = self.packs.install_from_zip(self.theme_pack_zip(), "theme-has-future", "small")
        self.assertTrue(os.path.isfile(os.path.join(final, "button.ogg")))


class TestPackRemove(PacksCase):
    """Defect 3: the active-theme guard read a key nothing writes."""

    def install_theme_pack(self):
        return self.packs.install_from_zip(self.theme_pack_zip(), "theme-has-future", "small")

    def test_the_active_theme_cannot_be_removed(self):
        final = self.install_theme_pack()
        self.config["audiothemes"]["active_theme"] = os.path.basename(final)
        with self.assertRaises(self.packs.PackError) as caught:
            self.packs.remove("theme-has-future")
        self.assertEqual("busy", caught.exception.code)
        self.assertTrue(os.path.isdir(final))

    def test_a_theme_that_is_not_active_is_removed(self):
        final = self.install_theme_pack()
        self.config["audiothemes"]["active_theme"] = "Default"
        self.packs.remove("theme-has-future")
        self.assertFalse(os.path.isdir(final))


class TestPackDialogQuestion(PacksCase):
    """Defect 2, at the dialog: the question is asked before the download."""

    def setUp(self):
        super().setUp()
        self.asked = []
        self.wx_answer = self.wx.NO
        _Threading.started = []

    def build_dialog(self):
        namespace = {
            "__builtins__": __builtins__,
            "os": os,
            "packs": self.packs,
            "ui": _UI(),
            "threading": _Threading(),
            "wx": _Wx(self),
            "_": lambda text: text,
            "log": support.StubLog(),
            "Any": object,
        }
        tree = ast.parse((support.ROOT / PACKS_GUI).read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name == "OptionalPacksDialog":
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == "onDownload":
                        module = ast.Module(body=[item], type_ignores=[])
                        ast.fix_missing_locations(module)
                        exec(
                            compile(
                                module,
                                PACKS_GUI,
                                "exec",
                                flags=__future__.annotations.compiler_flag,
                                dont_inherit=True,
                            ),
                            namespace,
                        )
        dialog = _Dialog(self)
        dialog.onDownload = namespace["onDownload"].__get__(dialog, _Dialog)
        return dialog

    def test_the_dialog_asks_before_replacing_a_folder_it_did_not_install(self):
        os.makedirs(self.packs.install_path("pack-pan-chimes"))
        self.wx_answer = self.wx.NO
        dialog = self.build_dialog()
        dialog.onDownload(None)
        self.assertEqual(1, len(self.asked))
        self.assertIn("already installed", self.asked[0][0])
        self.assertEqual([], _Threading.started)

    def test_the_dialog_starts_the_download_once_the_user_agrees(self):
        os.makedirs(self.packs.install_path("pack-pan-chimes"))
        self.wx_answer = self.wx.YES
        dialog = self.build_dialog()
        dialog.onDownload(None)
        self.assertEqual(1, len(self.asked))
        self.assertEqual(1, len(_Threading.started))
        self.assertTrue(_Threading.started[0][1][2], "allow_replace must be passed on")

    def test_the_dialog_does_not_ask_for_its_own_install(self):
        final = self.packs.install_from_zip(
            write_zip(os.path.join(self.root, "p.zip"), [
                ("browsernav/pan-chimes/button.ogg", b"x"),
            ]),
            "pack-pan-chimes",
            "small",
        )
        self.assertTrue(os.path.isdir(final))
        dialog = self.build_dialog()
        dialog.onDownload(None)
        self.assertEqual([], self.asked)
        self.assertEqual(1, len(_Threading.started))
        self.assertTrue(_Threading.started[0][1][2])


class _UI:
    def __init__(self):
        self.messages = []

    def message(self, text):
        self.messages.append(text)


class _Threading:
    started: ClassVar[list] = []

    class Thread:
        def __init__(self, target=None, args=(), name=None, daemon=None, **kwargs):
            self.target = target
            self.args = args

        def start(self):
            _Threading.started.append((self.target, self.args))


class _Wx:
    YES = 2
    NO = 8
    YES_NO = 10
    ICON_QUESTION = 32
    ICON_WARNING = 48
    NO_DEFAULT = 4

    def __init__(self, case):
        self.case = case

    def MessageBox(self, message, caption="", style=0, parent=None):
        self.case.asked.append((message, caption))
        return self.case.wx_answer


class _Dialog:
    _busy = False
    _closed = False
    _cancelled = False

    def __init__(self, case):
        self.case = case
        self.progressBar = _Widget()
        self.statusText = _Widget()

    def _selected_pack_id(self):
        return "pack-pan-chimes"

    def _selected_quality(self):
        return "small"

    def _set_busy(self, busy):
        self._busy = busy

    def _download_worker(self, *args, **kwargs):
        return None

    def onCancelDownload(self, event):
        return None


class _Widget:
    def SetValue(self, value):
        return None

    def SetLabel(self, label):
        return None


class TestCycleShortcut(unittest.TestCase):
    """Defect 1: NVDA+Alt+T stored the display name, not the folder."""

    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        self.plugin = self.h.plugin
        self.h.handler.themes = [
            rt.FakeTheme("Default", "Default"),
            rt.FakeTheme("HAS_Future_sound_for_audiothemes",
                         "HAS Future sound for audiothemes"),
        ]
        self.h.section("audiothemes")["active_theme"] = "Default"

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def press(self):
        self.plugin.script_cycleAudioThemes(rt.Gesture())
        return self.h.section("audiothemes")["active_theme"]

    def test_the_shortcut_stores_the_folder(self):
        self.assertEqual("HAS_Future_sound_for_audiothemes", self.press())

    def test_the_shortcut_still_announces_the_display_name(self):
        self.press()
        self.assertIn("HAS Future sound for audiothemes", self.h.runtime.last_message())

    def test_the_stored_value_is_the_one_the_loader_opens(self):
        stored = self.press()
        module = self.h.addon.handler
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "HAS_Future_sound_for_audiothemes"))
            saved = module.THEMES_DIR
            module.THEMES_DIR = tmp
            try:
                self.assertIsNotNone(
                    module.AudioThemesHandler.get_theme_from_folder(stored)
                )
            finally:
                module.THEMES_DIR = saved

    def test_the_second_press_moves_on_instead_of_starting_over(self):
        self.press()
        self.assertEqual("Default", self.press())


if __name__ == "__main__":
    unittest.main()
