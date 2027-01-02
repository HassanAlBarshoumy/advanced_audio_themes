# -*- coding: UTF-8 -*-
"""Reading a theme folder: report gaps, never write a replacement sound.

Two defects are covered here.  ``load()`` used to copy the first sound it found
onto every missing staple role, so a theme with 3 sounds left with 42 files in
it and the user heard the wrong sound for 39 roles.  A file whose format this
build cannot decode was treated as usable, which ended in the same wrong sound
and no message at all.
"""

import os
import tempfile
import unittest

import support

HANDLER = "globalPlugins/audiothemes/handler.py"

BUTTON = 10
LINK = 11
CHECKBOX = 12
STAPLE = (BUTTON, LINK, CHECKBOX)
# LINK is a core role, CHECKBOX is optional here, so the two reports differ.
CORE = (BUTTON, LINK)
SUPPORTED = {"wav": "Wave", "ogg": "Ogg", "mp3": "MPEG", "flac": "FLAC",
             "wma": "WMA", "m4a": "AAC/M4A"}


def _identity(text):
    return text


class FakePlayer:
    """Stands in for the audio player: records what it decoded, can refuse."""

    def __init__(self, refuse=()):
        self.refuse = set(refuse)
        self.decoded = []

    def make_sound_object(self, path):
        name = os.path.basename(path)
        if name in self.refuse:
            raise ValueError("cannot decode %s" % name)
        self.decoded.append(name)
        return {"path": path}


class ThemeScanCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.log = support.StubLog()
        cls.namespace = support.load_parts(
            HANDLER,
            functions=(
                "theme_file_role",
                "_theme_file_role_detail",
                "missing_staple_roles",
                "missing_core_roles",
                "scan_theme_sounds",
                "missing_roles_message",
                "unsupported_formats_message",
                "role_display_name",
                "_join_names",
            ),
            constants=("_THEME_FILE_ALIASES", "_reported_theme_aliases", "_UNMATCHED_FILE_ALLOWLIST"),
            extra_globals={
                "os": os,
                "log": cls.log,
                "_": _identity,
                "SUPPORTED_FILE_TYPES": SUPPORTED,
                "STAPLE_ROLES": STAPLE,
                "CORE_ROLES": CORE,
                "role_name_to_int": {"button": BUTTON, "link": LINK, "checkbox": CHECKBOX},
                "state_name_to_int": {"checked": 1},
                "STATE_OFFSET": 1000,
                "theme_roles": {BUTTON: "Button", LINK: "Link", CHECKBOX: "Checkbox"},
                "role_int_to_name": {BUTTON: "button", LINK: "link", CHECKBOX: "checkbox"},
            },
        )
        cls.scan = staticmethod(cls.namespace["scan_theme_sounds"])
        cls.missing_message = staticmethod(cls.namespace["missing_roles_message"])
        cls.unsupported_message = staticmethod(cls.namespace["unsupported_formats_message"])

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.theme = self._dir.name
        self.addCleanup(self._dir.cleanup)

    def write(self, name, data=b"RIFF0000WAVE"):
        path = os.path.join(self.theme, name)
        with open(path, "wb") as handle:
            handle.write(data)
        return path

    def listing(self):
        return sorted(os.listdir(self.theme))

    def scan_theme(self, player=None, supported=None):
        return self.scan(
            self.theme,
            player or FakePlayer(),
            supported=SUPPORTED if supported is None else supported,
        )


class TestNoFilesAreWritten(ThemeScanCase):
    def test_a_theme_is_never_filled_with_copies_of_one_sound(self):
        self.write("button.wav")
        before = self.listing()
        self.scan_theme()
        self.assertEqual(self.listing(), before)

    def test_missing_roles_are_reported_not_filled(self):
        self.write("button.wav")
        result = self.scan_theme()
        self.assertEqual(list(result["sounds"]), [BUTTON])
        self.assertEqual(result["missing"], [LINK, CHECKBOX])
        self.assertEqual(self.listing(), ["button.wav"])

    def test_an_empty_theme_reports_every_role_and_writes_nothing(self):
        result = self.scan_theme()
        self.assertEqual(result["sounds"], {})
        self.assertEqual(result["missing"], list(STAPLE))
        self.assertEqual(self.listing(), [])


class TestWhatIsSpoken(ThemeScanCase):
    """Only core roles and unplayable files are worth speaking."""

    def test_core_and_optional_gaps_are_reported_separately(self):
        self.write("button.wav")
        result = self.scan_theme()
        self.assertEqual(result["missing"], [LINK, CHECKBOX])
        self.assertEqual(result["missing_core"], [LINK])

    def test_a_theme_with_every_core_role_has_nothing_to_say(self):
        for name in ("button.wav", "link.wav"):
            self.write(name)
        result = self.scan_theme()
        self.assertEqual(result["missing"], [CHECKBOX])
        self.assertEqual(result["missing_core"], [])
        self.assertEqual(self.missing_message("Forest", result["missing_core"]), "")

    def test_an_unplayable_file_is_always_reported(self):
        self.write("button.wav")
        self.write("link.wav")
        self.write("checkbox.wma")
        native = {"wav": "Wave", "ogg": "Ogg", "mp3": "MPEG", "flac": "FLAC"}
        result = self.scan_theme(supported=native)
        self.assertEqual(result["missing_core"], [])
        message = self.unsupported_message("Forest", result["unsupported"])
        self.assertIn("checkbox.wma", message)


class TestUnsupportedFormats(ThemeScanCase):
    def test_a_format_needing_ffmpeg_is_reported_as_unsupported(self):
        self.write("button.wav")
        self.write("link.wma")
        native = {"wav": "Wave", "ogg": "Ogg", "mp3": "MPEG", "flac": "FLAC"}
        result = self.scan_theme(supported=native)
        self.assertEqual(result["unsupported"], [("link.wma", "wma")])
        self.assertNotIn(LINK, result["sounds"])
        self.assertIn(LINK, result["missing"])
        self.assertEqual(self.listing(), ["button.wav", "link.wma"])

    def test_the_same_file_is_accepted_when_ffmpeg_is_enabled(self):
        self.write("link.wma")
        result = self.scan_theme()
        self.assertEqual(result["unsupported"], [])
        self.assertEqual(list(result["sounds"]), [LINK])

    def test_an_extension_is_matched_regardless_of_case(self):
        self.write("BUTTON.WAV")
        result = self.scan_theme()
        self.assertEqual(list(result["sounds"]), [BUTTON])

    def test_an_undecodable_file_is_reported_and_left_alone(self):
        self.write("button.wav")
        result = self.scan_theme(FakePlayer(refuse={"button.wav"}))
        self.assertEqual(result["unreadable"], ["button.wav"])
        self.assertIn(BUTTON, result["missing"])
        self.assertEqual(self.listing(), ["button.wav"])

    def test_a_playable_file_with_no_role_is_reported_as_unmatched(self):
        self.write("mystery.wav")
        result = self.scan_theme()
        self.assertEqual(result["unmatched"], ["mystery.wav"])
        self.assertIn("mystery.wav", result["available"])

    def test_a_name_that_matches_no_role_is_not_a_sound(self):
        self.write("unrelated.txt")
        result = self.scan_theme()
        self.assertEqual(result["sounds"], {})
        self.assertEqual(result["unmatched"], [])
        self.assertEqual(result["unsupported"], [])


class TestReuseAndReporting(ThemeScanCase):
    def test_an_unchanged_file_keeps_its_decoded_sound(self):
        self.write("button.wav")
        first = self.scan_theme()
        player = FakePlayer()
        second = self.scan(self.theme, player, supported=SUPPORTED, previous=first["loaded"])
        self.assertEqual(player.decoded, [])
        self.assertIs(second["sounds"][BUTTON], first["sounds"][BUTTON])

    def test_a_changed_file_is_decoded_again(self):
        path = self.write("button.wav")
        first = self.scan_theme()
        with open(path, "wb") as handle:
            handle.write(b"RIFF0000WAVE" + b"more")
        os.utime(path, (1, 1))
        player = FakePlayer()
        dropped = []
        self.scan(
            self.theme,
            player,
            supported=SUPPORTED,
            previous=first["loaded"],
            drop_cache=dropped.append,
        )
        self.assertEqual(player.decoded, ["button.wav"])
        self.assertEqual(dropped, [path])

    def test_the_message_names_the_missing_roles_and_counts_them(self):
        message = self.missing_message("Forest", [LINK, CHECKBOX])
        self.assertIn("Forest", message)
        self.assertIn("2", message)
        self.assertIn("Link", message)
        self.assertIn("Checkbox", message)

    def test_a_long_list_is_shortened_but_counted(self):
        message = self.missing_message("Forest", [LINK, CHECKBOX], limit=1)
        self.assertIn("Link", message)
        self.assertIn("1 more", message)

    def test_no_gap_means_no_message(self):
        self.assertEqual(self.missing_message("Forest", []), "")
        self.assertEqual(self.unsupported_message("Forest", []), "")

    def test_the_format_message_names_the_files(self):
        message = self.unsupported_message("Forest", [("link.wma", "wma")])
        self.assertIn("Forest", message)
        self.assertIn("link.wma", message)
        self.assertIn("FFmpeg", message)


class TestTheWriteIsGone(unittest.TestCase):
    def test_the_auto_create_helper_no_longer_exists(self):
        text = support.read_text(HANDLER)
        self.assertNotIn("_auto_create_missing_sounds", text)
        self.assertNotIn("_STAPLE_ROLES", text)

    def test_the_spoken_report_uses_the_core_roles(self):
        text = support.read_text(HANDLER)
        report = text.split("    def report_theme_sound_gaps", 1)[1].split(
            "    def unload(self):", 1
        )[0]
        self.assertIn('result["missing_core"]', report)
        self.assertNotIn(
            'result["missing"]',
            report,
            "a role the theme has no sound for must not be reported at all",
        )

    def test_load_reports_gaps_instead_of_copying(self):
        text = support.read_text(HANDLER)
        load = text.split("    def load(self, player", 1)[1].split(
            "    def unload(self) -> None:", 1
        )[0]
        self.assertNotIn("shutil.copy", load)
        self.assertIn("scan_theme_sounds(", load)
        self.assertIn("missing_roles", load)


class TestNoGapWarnings(unittest.TestCase):
    """The log says nothing about a theme's missing sounds or stray files.

    A theme with no sound for a role, or a file that matches no sound key, is
    normal: the user trimmed the theme, or dropped a file in with another name.
    The warnings were written on every load of the same folder, so the log
    filled with the same two lines and neither said anything a user could act
    on.  The spoken report in the theme dialog stays; the log lines are gone.
    """

    GONE = (
        "has no sound for",
        "match no sound key",
    )

    def source(self):
        text = support.read_text(HANDLER)
        return text.split("    def report_theme_sound_gaps", 1)[1].split(
            "    def unload(self):", 1
        )[0]

    def test_the_two_warnings_are_not_in_the_code_at_all(self):
        report = self.source()
        for phrase in self.GONE:
            self.assertNotIn(phrase, report, "%r is still reported" % phrase)

    def test_they_are_not_written_at_any_other_log_level(self):
        report = self.source()
        for line in report.splitlines():
            for phrase in self.GONE:
                self.assertNotIn(phrase, line, "still reported: %s" % line.strip())

    def test_the_spoken_sentence_is_still_built(self):
        report = self.source()
        self.assertIn("gap_message", report)
        self.assertIn("missing_roles_message(", report)


class TestTheGapReportRunsOnce(unittest.TestCase):
    """load() runs several times per theme; the log must not repeat itself."""

    def setUp(self):
        import nvda_runtime as rt

        self.h = rt.harness(build_plugin=False)
        self.h.__enter__()
        self.handler_module = __import__(
            "globalPlugins.audiothemes.handler", fromlist=["handler"]
        )
        self.theme = self.handler_module.AudioTheme(
            name="Forest", directory="/tmp/Forest", author="", summary=""
        )
        self.theme._gap_report_key = None
        self.log = support.StubLog()
        self.saved_log = self.handler_module.log
        self.handler_module.log = self.log

    def tearDown(self):
        self.handler_module.log = self.saved_log
        self.h.__exit__(None, None, None)

    def result(self, **overrides):
        base = {
            "unreadable": [],
            "shadowed": [],
            "unsupported": [],
            "missing": [],
            "missing_core": [],
            "unmatched": [],
            "loaded": {},
            "sounds": {},
            "available": set(),
        }
        base.update(overrides)
        return base

    def warnings(self):
        return [text for level, text in self.log.messages if level == "warning"]

    def test_a_missing_role_and_a_stray_file_log_nothing(self):
        self.theme.report_theme_sound_gaps(
            self.result(missing=[1, 2, 3], unmatched=["stray.ogg"])
        )
        self.assertEqual([], self.warnings())

    def test_the_same_result_is_not_logged_twice(self):
        result = self.result(unreadable=["broken.ogg"])
        self.theme.report_theme_sound_gaps(result)
        self.theme.report_theme_sound_gaps(result)
        self.assertEqual(1, len(self.warnings()), self.warnings())

    def test_a_changed_result_is_logged_again(self):
        self.theme.report_theme_sound_gaps(self.result(unreadable=["a.ogg"]))
        self.theme.report_theme_sound_gaps(self.result(unreadable=["b.ogg"]))
        self.assertEqual(2, len(self.warnings()), self.warnings())


if __name__ == "__main__":
    unittest.main()
