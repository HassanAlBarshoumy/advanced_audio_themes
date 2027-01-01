# -*- coding: UTF-8 -*-
"""Install and uninstall tasks: keep user data, clean up after removal.

Two defects are covered here.  Typing sound packs used to be installed inside
the add-on folder, so an update deleted them; they must be copied into the
permanent user folder while the old add-on folder still exists.  And uninstall
left the themes folder, the typing packs, the pending conflict file and the
``[audiothemes]`` section of nvda.ini behind for good.
"""

import os
import shutil
import tempfile
import types
import unittest

import support


class FakeConf:
    """Minimal stand-in for NVDA's config manager (base profile only)."""

    def __init__(self):
        self.profiles = [{"audiothemes": {"active_theme": "Default"}, "speech": {"rate": 50}}]
        self.saves = 0

    def __getitem__(self, key):
        return self.profiles[0][key]

    def __setitem__(self, key, value):
        self.profiles[0][key] = value

    def get(self, key, default=None):
        return self.profiles[0].get(key, default)

    def save(self):
        self.saves += 1


_ROOT = tempfile.TemporaryDirectory()
CONFIG_PATH = os.path.join(_ROOT.name, "nvda")
os.makedirs(CONFIG_PATH)
LOG = support.StubLog()
CONF = FakeConf()
TASKS = support.load_module(
    "installTasks.py",
    "audiothemes_install_tasks",
    stubs={
        "globalVars": {"appArgs": types.SimpleNamespace(configPath=CONFIG_PATH)},
        "addonHandler": {
            "initTranslation": lambda: None,
            "getAvailableAddons": lambda: [],
        },
        "config": {"conf": CONF},
        "logHandler": {"log": LOG},
    },
    # The module reads its paths from the config folder at import time, so it
    # must be wired to the stubs above and not to whatever a previous test file
    # left in sys.modules.
    force_stubs=True,
)


def tearDownModule():
    _ROOT.cleanup()


class InstallTasksCase(unittest.TestCase):
    """Runs against one loaded copy of installTasks.py and one config folder.

    The module reads its paths at import time, so it can only be loaded once:
    every test therefore clears the shared configuration folder in setUp().
    """

    tasks = TASKS
    conf = CONF
    log = LOG

    def setUp(self):
        # Each test starts from an empty configuration folder.
        for name in os.listdir(CONFIG_PATH):
            path = os.path.join(CONFIG_PATH, name)
            if os.path.isdir(path):
                shutil.rmtree(path)
            else:
                os.remove(path)
        self.conf.profiles = [
            {"audiothemes": {"active_theme": "Default"}, "speech": {"rate": 50}}
        ]
        self.conf.saves = 0

    def path(self, *parts):
        return os.path.join(CONFIG_PATH, *parts)

    def write(self, relative, data=b"RIFF"):
        path = self.path(*relative.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(data)
        return path

    def old_addon_pack(self, addon, pack, name="a.wav"):
        return self.write(
            "addons/%s/globalPlugins/audiothemes/typingSounds/%s/%s" % (addon, pack, name)
        )


class TestTypingPackMigration(InstallTasksCase):
    def test_a_pack_inside_the_old_addon_folder_survives_the_update(self):
        old = self.old_addon_pack("advanced_audio_themes", "MyPack")
        self.tasks.onInstall()
        moved = self.path("audio-themes-typing-sounds", "MyPack", "a.wav")
        self.assertTrue(os.path.isfile(moved))
        self.assertTrue(os.path.isfile(old))

    def test_packs_of_an_older_addon_name_are_migrated_too(self):
        self.old_addon_pack("audiothemes", "Legacy")
        self.tasks.onInstall()
        self.assertTrue(
            os.path.isfile(self.path("audio-themes-typing-sounds", "Legacy", "a.wav"))
        )

    def test_a_shipped_pack_is_not_copied_over_the_bundled_one(self):
        self.old_addon_pack("advanced_audio_themes", "1blueSwitch")
        self.tasks.onInstall()
        self.assertFalse(
            os.path.exists(self.path("audio-themes-typing-sounds", "1blueSwitch"))
        )

    def test_pending_and_half_deleted_folders_are_ignored(self):
        self.old_addon_pack("advanced_audio_themes.pendingInstall", "Fresh")
        self.old_addon_pack("advanced_audio_themes.delete", "Gone")
        self.tasks.onInstall()
        self.assertFalse(os.path.exists(self.path("audio-themes-typing-sounds", "Fresh")))
        self.assertFalse(os.path.exists(self.path("audio-themes-typing-sounds", "Gone")))

    def test_an_existing_user_pack_is_never_overwritten(self):
        self.old_addon_pack("advanced_audio_themes", "MyPack", "a.wav")
        user_copy = self.write("audio-themes-typing-sounds/MyPack/a.wav", b"user")
        self.tasks.onInstall()
        with open(user_copy, "rb") as handle:
            self.assertEqual(handle.read(), b"user")

    def test_a_fresh_install_needs_no_migration(self):
        self.tasks.onInstall()
        self.assertFalse(os.path.isdir(self.path("audio-themes-typing-sounds")))


class TestTypingSoundSourceMigration(InstallTasksCase):
    """An update must not silence a theme that ships its own typing sounds."""

    def theme_with_typing_sounds(self, folder="Forest", name="a.wav"):
        return self.write("audio-themes/%s/typingSounds/%s" % (folder, name))

    def test_a_theme_with_typing_sounds_keeps_them_with_mix(self):
        self.theme_with_typing_sounds()
        self.conf.profiles[0]["audiothemes"]["active_theme"] = "Forest"
        self.tasks.onInstall()
        self.assertEqual(self.conf.profiles[0]["audiothemes"]["typing_sound_source"], "mix")
        self.assertEqual(self.conf.saves, 1)

    def test_a_theme_without_typing_sounds_stores_nothing(self):
        self.write("audio-themes/Plain/button.wav")
        self.conf.profiles[0]["audiothemes"]["active_theme"] = "Plain"
        self.tasks.onInstall()
        self.assertNotIn("typing_sound_source", self.conf.profiles[0]["audiothemes"])
        self.assertEqual(self.conf.saves, 0)

    def test_a_folder_without_audio_files_does_not_count(self):
        self.write("audio-themes/Forest/typingSounds/info.json", b"{}")
        self.conf.profiles[0]["audiothemes"]["active_theme"] = "Forest"
        self.tasks.onInstall()
        self.assertNotIn("typing_sound_source", self.conf.profiles[0]["audiothemes"])

    def test_an_existing_choice_is_never_overwritten(self):
        self.theme_with_typing_sounds()
        self.conf.profiles[0]["audiothemes"]["active_theme"] = "Forest"
        self.conf.profiles[0]["audiothemes"]["typing_sound_source"] = "pack"
        self.tasks.onInstall()
        self.assertEqual(self.conf.profiles[0]["audiothemes"]["typing_sound_source"], "pack")
        self.assertEqual(self.conf.saves, 0)

    def test_a_vanished_active_theme_falls_back_to_default_and_keeps_its_sounds(self):
        # The theme block resets a vanished active theme to Default first, and
        # the shipped Default theme does ship typing sounds, so the mode is
        # migrated for it like any other theme with typing sounds.
        self.conf.profiles[0]["audiothemes"]["active_theme"] = "Absent"
        self.tasks.onInstall()
        self.assertEqual(self.conf.profiles[0]["audiothemes"]["active_theme"], "Default")
        self.assertEqual(self.conf.profiles[0]["audiothemes"]["typing_sound_source"], "mix")

    def test_a_missing_config_section_is_created(self):
        self.theme_with_typing_sounds()
        del self.conf.profiles[0]["audiothemes"]
        self.tasks.onInstall()
        self.assertEqual(self.conf.profiles[0]["audiothemes"]["typing_sound_source"], "mix")


class TestUninstall(InstallTasksCase):
    """An uninstall keeps the user's data, because an upgrade runs it too.

    NVDA runs onUninstall on an upgrade as well: the upgrade marks the installed
    copy for removal, and the removal runs onUninstall at the next start. The
    add-on used to delete the whole audio-themes folder here, so every theme the
    user had built or downloaded, and every pack they had imported, went on
    every update.
    """

    def test_the_themes_the_user_made_are_kept(self):
        self.write("audio-themes/Default/info.json", b"{}")
        self.write("audio-themes/MyTheme/button.ogg")
        self.tasks.onUninstall()
        self.assertTrue(os.path.isfile(self.path("audio-themes/MyTheme/button.ogg")))
        self.assertTrue(os.path.isfile(self.path("audio-themes/Default/info.json")))

    def test_the_typing_packs_the_user_imported_are_kept(self):
        self.write("audio-themes-typing-sounds/MyPack/a.wav")
        self.tasks.onUninstall()
        self.assertTrue(os.path.isfile(self.path("audio-themes-typing-sounds/MyPack/a.wav")))

    def test_the_settings_are_kept(self):
        self.tasks.onUninstall()
        self.assertIn("audiothemes", self.conf.profiles[0])
        self.assertEqual(self.conf.saves, 0)

    def test_the_pending_conflict_file_is_removed(self):
        conflict = self.write("audio-themes/.pending_conflict.json", b"[]")
        self.tasks.onUninstall()
        self.assertFalse(os.path.isfile(conflict))

    def test_nothing_raises_with_an_empty_configuration_folder(self):
        self.tasks.onUninstall()
        self.assertEqual(os.listdir(CONFIG_PATH), [])

    def test_a_missing_section_is_not_an_error(self):
        del self.conf.profiles[0]["audiothemes"]
        self.tasks.onUninstall()
        self.assertEqual(self.conf.saves, 0)

    def test_other_sections_are_left_alone(self):
        self.tasks.onUninstall()
        self.assertEqual(self.conf.profiles[0]["speech"], {"rate": 50})


class TestTheInstallWorkIsMeasured(unittest.TestCase):
    """Install tasks run on NVDA's main thread while the user is in the
    installer, so their cost has to be readable from the log afterwards."""

    def setUp(self):
        LOG.messages.clear()

    def lines(self, needle):
        return [text for level, text in LOG.messages if needle in text]

    def test_on_install_reports_its_total_and_every_phase(self):
        TASKS.onInstall()
        lines = self.lines("AUDIO_THEMES: onInstall took")
        self.assertEqual(1, len(lines), LOG.messages)
        for phase in ("themes", "typing packs", "typing source", "conflict check"):
            self.assertIn(phase, lines[0])

    def test_on_uninstall_reports_its_cost(self):
        TASKS.onUninstall()
        self.assertEqual(1, len(self.lines("AUDIO_THEMES: onUninstall took")))


if __name__ == "__main__":
    unittest.main()
