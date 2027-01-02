# -*- coding: UTF-8 -*-
"""What the settings dialog says while it works, and when it refuses something.

Every case here failed before the fix it names: a download that froze the
dialog in silence, a refused JSON field announced as a schema, tabs that filled
in without a word, a theme added or removed in silence, a save with no
confirmation, and a master switch whose off state was never mentioned.
"""

import importlib
import threading
import time
import unittest

import nvda_runtime as rt
import support

PACKAGE = "globalPlugins.audiothemes"

ROLES = {1: "Button", 2: "Link", 3: "List item"}
ROLE_NAMES = {1: "button", 2: "link", 3: "listitem"}


def settings_module():
    module = importlib.import_module(PACKAGE + ".settings")
    module.theme_roles = dict(ROLES)
    module.role_int_to_name = dict(ROLE_NAMES)
    return module


class PanelCase(unittest.TestCase):
    def setUp(self):
        # No plugin: the first-run guide is scheduled by GlobalPlugin.__init__
        # and would speak in the middle of these cases when the call-afters run.
        self.h = rt.harness(build_plugin=False)
        self.h.__enter__()
        self.conf = self.h.conf["audiothemes"]
        self.unspoken = self.h.conf["unspoken"]
        self.module = settings_module()
        sentence_nav = importlib.import_module(PACKAGE + ".sentenceNavEngine")
        self._set_sn_config = sentence_nav.setSNConfig
        sentence_nav.setSNConfig = lambda *args, **kwargs: None

    def tearDown(self):
        importlib.import_module(PACKAGE + ".sentenceNavEngine").setSNConfig = self._set_sn_config
        self.h.__exit__(None, None, None)

    def panel(self):
        return self.module.AudioThemesSettingsPanel(None)

    def messages(self):
        return [m for m in self.h.runtime.messages if isinstance(m, str)]

    def clear(self):
        del self.h.runtime.messages[:]

    def said(self):
        self.h.runtime.flush_call_afters()
        return " ".join(self.messages())

    def wait_for(self, predicate, timeout=5.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.h.runtime.flush_call_afters()
            if predicate():
                return True
            time.sleep(0.01)
        self.h.runtime.flush_call_afters()
        return predicate()


class TestTheFFmpegDownload(PanelCase):
    def setUp(self):
        super().setUp()
        self.ffmpeg = importlib.import_module(PACKAGE + ".unspoken.ffmpeg_utils")
        self._download = self.ffmpeg.download_ffmpeg
        self._path = self.ffmpeg.get_ffmpeg_path
        self.ffmpeg.get_ffmpeg_path = lambda: None

    def tearDown(self):
        self.ffmpeg.download_ffmpeg = self._download
        self.ffmpeg.get_ffmpeg_path = self._path
        super().tearDown()

    def test_the_download_runs_off_the_ui_thread_and_says_where_it_is(self):
        seen = {}

        def fake_download(progress_callback=None):
            seen["thread"] = threading.current_thread()
            for percent in (0, 15, 40, 100):
                progress_callback(percent, "Downloading %d%%" % percent)
            return "C:/tools/ffmpeg.exe"

        self.ffmpeg.download_ffmpeg = fake_download
        self.ffmpeg.get_ffmpeg_path = lambda: "C:/tools/ffmpeg.exe"
        panel = self.panel()
        self.clear()
        panel.onDownloadFFmpeg(None)
        self.assertTrue(
            self.wait_for(lambda: not getattr(panel, "_ffmpeg_downloading", False)),
            "the download never finished",
        )
        said = self.said()
        self.assertIsNot(seen.get("thread"), threading.main_thread())
        self.assertIn("Downloading FFmpeg", said)
        self.assertIn("15%", said)
        self.assertIn("40%", said)
        self.assertIn("FFmpeg is installed", said)

    def test_a_failed_download_says_it_failed(self):
        def failing_download(progress_callback=None):
            progress_callback(-1, "the checksum could not be read")
            return None

        self.ffmpeg.download_ffmpeg = failing_download
        panel = self.panel()
        self.clear()
        panel.onDownloadFFmpeg(None)
        self.assertTrue(self.wait_for(lambda: not getattr(panel, "_ffmpeg_downloading", False)))
        said = self.said()
        self.assertIn("checksum could not be read", said)
        self.assertIn("failed", said)


class TestARefusedJSONField(PanelCase):
    def test_the_error_says_what_happened_and_what_to_do(self):
        panel = self.panel()
        self.clear()
        panel.appSoundOverridesEdit.SetValue("{not json")
        panel.saveSoundAppsEdit.SetValue("{also not json")
        panel.onSave()
        said = self.said()
        self.assertIn("not valid JSON", said)
        self.assertIn("previous value was kept", said)
        self.assertIn("rest of the settings were saved", said)
        self.assertIn("save again", said)
        # both refused fields are named, not just the first
        self.assertIn("Per-app sound overrides", said)
        self.assertIn("document-save", said)

    def test_a_valid_field_says_nothing(self):
        panel = self.panel()
        self.clear()
        panel.appSoundOverridesEdit.SetValue('{"notepad.exe": {}}')
        panel.onSave()
        self.assertNotIn("not valid JSON", self.said())


class TabEvent:
    def __init__(self, index):
        self.index = index

    def GetSelection(self):
        return self.index

    def Skip(self):
        return None


class TestALazilyLoadedTab(PanelCase):
    def page_index(self, panel, page):
        for index in range(panel.notebook.GetPageCount()):
            if panel.notebook.GetPage(index) is page:
                return index
        raise AssertionError("the page is not in the notebook")

    def test_switching_to_a_lazy_tab_says_it_is_loading(self):
        panel = self.panel()
        index = self.page_index(panel, panel.speechOrderPage)
        self.clear()
        panel._onLazyLoadTab(TabEvent(index))
        said = " ".join(self.messages())
        self.assertIn("Loading the Speech Order tab", said)

    def test_a_loaded_tab_says_it_is_ready(self):
        panel = self.panel()
        self.clear()
        panel._loadSpeechOrderPage()
        said = self.said()
        self.assertIn("The Speech Order tab is ready", said)
        self.assertTrue(panel._speechOrderLoaded)

    def test_a_second_visit_says_nothing(self):
        panel = self.panel()
        index = self.page_index(panel, panel.speechOrderPage)
        panel._onLazyLoadTab(TabEvent(index))
        self.h.runtime.flush_call_afters()
        self.clear()
        panel._onLazyLoadTab(TabEvent(index))
        self.h.runtime.flush_call_afters()
        self.assertEqual("", " ".join(self.messages()))


class TestTheDescriptionsMatchTheBehaviour(PanelCase):
    def basic_option(self, key):
        basic = importlib.import_module(PACKAGE + ".basicPage")
        for option in basic.basic_options():
            if option.key == key:
                return option
        raise AssertionError(key)

    def test_the_mouse_line_does_not_promise_that_nvda_stops_reading(self):
        option = self.basic_option("mouse_sounds_enabled")
        self.assertNotIn("instead of reading", option.description)
        self.assertIn("in addition", option.description)

    def test_the_say_all_label_names_both_halves_the_key_gates(self):
        option = self.basic_option("use_in_say_all")
        panel = self.panel()
        control = panel.useInSayAllCheckbox
        label = control.kwargs.get("label") or (control.args[2] if len(control.args) > 2 else "")
        self.assertEqual(option.label, label)
        self.assertIn("role", option.label.lower())
        self.assertIn("sound", option.label.lower())
        self.assertIn("role", option.description.lower())
        self.assertIn("sound", option.description.lower())


class FakeTheme:
    def __init__(self, folder, name=None):
        self.folder = folder
        self.name = name or folder
        self.directory = folder
        self.available_files = set()

    def __lt__(self, other):
        # the panel sorts the installed themes
        return self.name < other.name


class TestThemesAddedAndRemoved(PanelCase):
    def install_handler(self, themes, remove_ok=True, install_ok=True):
        themes = list(themes)

        class Handler:
            @staticmethod
            def get_installed_themes():
                return list(themes)

            @staticmethod
            def remove_audio_theme(theme):
                if remove_ok:
                    themes[:] = [t for t in themes if t.folder != theme.folder]
                return remove_ok

            @staticmethod
            def install_audio_themePackage(path):
                if install_ok:
                    themes.append(FakeTheme("New", "New"))
                return install_ok

            @staticmethod
            def install_audio_themeFolder(path):
                return install_ok

        self.module.AudioThemesHandler = Handler
        return themes

    def test_a_removed_theme_is_announced(self):
        self.install_handler([FakeTheme("Default", "Default"), FakeTheme("Soft", "Soft")])
        panel = self.panel()
        panel.installedThemesChoice.SetSelection(1)
        panel._maintain_state()
        self.h.runtime.message_box_result = self.h.runtime.modules["wx"][0].YES
        self.clear()
        panel.onRemove(None)
        self.assertIn("Audio theme Soft was removed", self.said())

    def test_removing_the_active_theme_says_what_is_active_now(self):
        self.install_handler([FakeTheme("Default", "Default"), FakeTheme("Soft", "Soft")])
        self.conf["active_theme"] = "Soft"
        panel = self.panel()
        panel.installedThemesChoice.SetSelection(1)
        panel._maintain_state()
        self.h.runtime.message_box_result = self.h.runtime.modules["wx"][0].YES
        self.clear()
        panel.onRemove(None)
        said = self.said()
        self.assertIn("Audio theme Soft was removed", said)
        self.assertIn("active theme is now Default", said)

    def test_an_added_theme_is_announced(self):
        self.install_handler([FakeTheme("Default", "Default")])
        panel = self.panel()
        wx = self.h.runtime.modules["wx"][0]
        real = wx.Dialog

        class AddDialog(real):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.result = ("zip", "C:/themes/Soft.atp")

            def ShowModal(self):
                return wx.ID_OK

        wx.Dialog = AddDialog
        try:
            self.clear()
            panel.onAdd(None)
        finally:
            wx.Dialog = real
        self.assertIn("Audio theme New was added", self.said())


class TestTheSaveAndTheMasterSwitch(PanelCase):
    def test_a_save_that_changed_something_says_it_was_saved(self):
        panel = self.panel()
        self.clear()
        self.conf["volume"] = 55
        panel.onSave()
        panel.postSave()
        self.assertIn("settings saved", self.said())

    def test_a_save_that_changed_nothing_says_nothing(self):
        panel = self.panel()
        # the first save writes the defaults the panel shows into the section
        panel.onSave()
        panel.postSave()
        self.clear()
        panel.onSave()
        panel.postSave()
        self.assertNotIn("settings saved", self.said())

    def test_turning_the_master_switch_off_says_the_rest_does_nothing(self):
        panel = self.panel()
        self.clear()
        panel._on_enable_themes_changed(self.module.DummyEvent(False))
        self.assertIn("have no effect until you turn them on", self.said())

    def test_opening_the_panel_with_the_sounds_off_says_nothing(self):
        self.conf["enable_audio_themes"] = False
        self.clear()
        self.panel()
        self.assertNotIn("have no effect", self.said())


class TestTheInstallWarning(PanelCase):
    def test_a_missing_default_theme_is_reported_on_the_next_start(self):
        import importlib.util
        import os
        import tempfile

        tmp = tempfile.mkdtemp()
        global_vars = self.h.runtime.modules["globalVars"][0]
        global_vars.appArgs.configPath = tmp
        spec = importlib.util.spec_from_file_location(
            "aat_install_tasks", str(support.ROOT / "installTasks.py")
        )
        install = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(install)
        # The Default theme cannot be copied: the add-on would have no sounds.
        install.shutil.copytree = lambda *a, **k: (_ for _ in ()).throw(OSError("denied"))
        install.onInstall()
        warning = os.path.join(tmp, "audio-themes", ".install_warning.json")
        self.assertTrue(os.path.isfile(warning), "no warning was left for the plugin")

        handler = importlib.import_module(PACKAGE + ".handler")
        handler.INSTALL_WARNING_FILE = warning
        self.clear()
        handler.showInstallWarning()
        said = " ".join(self.messages())
        self.assertIn("Default theme", said)
        self.assertFalse(os.path.isfile(warning), "the note was left behind")


class TestTheFFmpegStatusIsSpoken(PanelCase):
    def test_entering_the_audio_formats_tab_says_the_ffmpeg_state(self):
        panel = self.panel()
        panel.ffmpegStatusText.SetLabel("FFmpeg: not installed")
        index = None
        for position in range(panel.notebook.GetPageCount()):
            if panel.notebook.GetPage(position) is panel.audioFormatsPage:
                index = position
        self.assertIsNotNone(index)
        self.clear()
        panel._onLazyLoadTab(TabEvent(index))
        self.assertIn("FFmpeg: not installed", self.said())
