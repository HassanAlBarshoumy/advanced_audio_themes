# -*- coding: UTF-8 -*-
"""Theme files named with a spelling of an official NVDA role or state.

A theme in the wild may ship ``halfpressed.ogg`` instead of
``half_pressed.ogg`` (or ``edit_text`` instead of ``editabletext``). Those
files used to be reported as "match no sound key (ignored)" and never played.
The alias table maps them onto the official name, without touching the theme
folder, and without ever letting an alias take a role away from a file that
carries the official spelling.
"""

import os
import tempfile
import unittest

import support

HANDLER = "globalPlugins/audiothemes/handler.py"

# The official keys this build knows, as they exist in NVDA's role.py/state.py.
BUTTON = 9
EDITABLETEXT = 8
TABLEROW = 31
TABLECOLUMNHEADER = 32
STATE_OFFSET = 10000
HALF_PRESSED = 45
INVALID_ENTRY = 17
INVISIBLE = 10
EXPANDED = 8

ROLES = {
    "button": BUTTON,
    "editabletext": EDITABLETEXT,
    "tablerow": TABLEROW,
    "tablecolumnheader": TABLECOLUMNHEADER,
}
STATES = {
    "half_pressed": HALF_PRESSED,
    "invalid_entry": INVALID_ENTRY,
    "invisible": INVISIBLE,
    "expanded": EXPANDED,
}
SUPPORTED = {"wav": "Wave", "ogg": "Ogg"}


def _identity(text):
    return text


class RecordingLog:
    def __init__(self):
        self.infos = []
        self.warnings = []

    def info(self, message, *args):
        self.infos.append(message % args if args else message)

    def warning(self, message, *args):
        self.warnings.append(message % args if args else message)

    def debug(self, message, *args):
        pass


class FakePlayer:
    def __init__(self, refuse=()):
        self.refuse = set(refuse)
        self.decoded = []

    def make_sound_object(self, path):
        name = os.path.basename(path)
        if name in self.refuse:
            raise ValueError("cannot decode %s" % name)
        self.decoded.append(name)
        return {"path": path}


class AliasCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.log = RecordingLog()
        cls.namespace = support.load_parts(
            HANDLER,
            functions=(
                "_theme_file_role_detail",
                "theme_file_role",
                "missing_staple_roles",
                "missing_core_roles",
                "scan_theme_sounds",
            ),
            constants=(
                "_THEME_FILE_ALIASES",
                "_reported_theme_aliases",
                "_UNMATCHED_FILE_ALLOWLIST",
            ),
            extra_globals={
                "os": os,
                "log": cls.log,
                "_": _identity,
                "SUPPORTED_FILE_TYPES": SUPPORTED,
                "STAPLE_ROLES": (BUTTON,),
                "CORE_ROLES": (BUTTON,),
                "role_name_to_int": dict(ROLES),
                "state_name_to_int": dict(STATES),
                "role_int_to_name": {v: k for k, v in ROLES.items()},
                "theme_roles": {v: k.title() for k, v in ROLES.items()},
                "STATE_OFFSET": STATE_OFFSET,
            },
        )
        cls.detail = staticmethod(cls.namespace["_theme_file_role_detail"])
        cls.role_of = staticmethod(cls.namespace["theme_file_role"])
        cls.scan = staticmethod(cls.namespace["scan_theme_sounds"])

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.theme = self._dir.name
        self.addCleanup(self._dir.cleanup)
        self.namespace["_reported_theme_aliases"].clear()
        self.log.infos.clear()
        self.log.warnings.clear()

    def write(self, name, data=b"RIFF0000WAVE"):
        path = os.path.join(self.theme, name)
        with open(path, "wb") as handle:
            handle.write(data)
        return path

    def scan_theme(self, player=None):
        return self.scan(self.theme, player or FakePlayer(), supported=SUPPORTED)


class TestEachAliasResolves(AliasCase):
    """Every entry of the table maps a file onto the official sound key."""

    def test_the_table_has_exactly_the_seven_agreed_entries(self):
        self.assertEqual(
            self.namespace["_THEME_FILE_ALIASES"],
            {
                "halfpressed": "half_pressed",
                "invalidentry": "invalid_entry",
                "invisibled": "invisible",
                "expended": "expanded",
                "tablecoulmnheader": "tablecolumnheader",
                "tableraw": "tablerow",
                "edit_text": "editabletext",
            },
        )

    def test_each_alias_resolves_to_its_official_role(self):
        expected = {
            "halfpressed": HALF_PRESSED + STATE_OFFSET,
            "invalidentry": INVALID_ENTRY + STATE_OFFSET,
            "invisibled": INVISIBLE + STATE_OFFSET,
            "expended": EXPANDED + STATE_OFFSET,
            "tablecoulmnheader": TABLECOLUMNHEADER,
            "tableraw": TABLEROW,
            "edit_text": EDITABLETEXT,
        }
        for name, role in expected.items():
            with self.subTest(name=name):
                path = self.write(name + ".ogg")
                self.assertEqual(self.role_of(path, supported=SUPPORTED), role)

    def test_each_official_name_still_resolves_on_its_own(self):
        for name, role in ROLES.items():
            with self.subTest(name=name):
                path = self.write(name + ".wav")
                self.assertEqual(self.role_of(path, supported=SUPPORTED), role)
        for name, state in STATES.items():
            with self.subTest(name=name):
                path = self.write(name + ".wav")
                self.assertEqual(
                    self.role_of(path, supported=SUPPORTED), state + STATE_OFFSET
                )

    def test_an_alias_file_alone_supplies_its_role(self):
        self.write("button.wav")
        self.write("halfpressed.wav")
        result = self.scan_theme()
        self.assertIn(HALF_PRESSED + STATE_OFFSET, result["sounds"])
        self.assertEqual(result["unmatched"], [])


class TestOfficialSpellingWins(AliasCase):
    """An alias never takes a role away from the official file name."""

    def test_official_file_wins_when_both_are_in_the_folder(self):
        player = FakePlayer()
        self.write("editabletext.wav")
        self.write("edit_text.ogg")
        result = self.scan_theme(player)
        sound = result["sounds"][EDITABLETEXT]
        self.assertEqual(os.path.basename(sound["path"]), "editabletext.wav")
        self.assertNotIn("edit_text.ogg", player.decoded)

    def test_official_state_file_wins_too(self):
        player = FakePlayer()
        self.write("half_pressed.wav")
        self.write("halfpressed.ogg")
        result = self.scan_theme(player)
        sound = result["sounds"][HALF_PRESSED + STATE_OFFSET]
        self.assertEqual(os.path.basename(sound["path"]), "half_pressed.wav")
        self.assertNotIn("halfpressed.ogg", player.decoded)

    def test_the_official_name_is_tried_before_the_alias_table(self):
        # If a name is both an official role name and an alias entry, the
        # official table must answer first (alias stays None).
        roles = dict(self.namespace["role_name_to_int"])
        roles["halfpressed"] = BUTTON
        self.namespace["role_name_to_int"].clear()
        self.namespace["role_name_to_int"].update(roles)
        try:
            path = self.write("halfpressed.wav")
            role, alias = self.detail(path, supported=SUPPORTED)
            self.assertEqual(role, BUTTON)
            self.assertIsNone(alias)
        finally:
            self.namespace["role_name_to_int"].clear()
            self.namespace["role_name_to_int"].update(ROLES)


class TestNothingElseChanges(AliasCase):
    def test_an_unknown_name_is_still_ignored(self):
        path = self.write("not_a_role.wav")
        self.assertEqual(self.role_of(path, supported=SUPPORTED), None)
        result = self.scan_theme()
        self.assertEqual(result["sounds"], {})
        self.assertEqual(result["unmatched"], ["not_a_role.wav"])

    def test_the_names_without_an_official_counterpart_stay_unmatched(self):
        for name in ("activity", "complete", "empty", "item", "off", "silence"):
            self.write(name + ".ogg")
        result = self.scan_theme()
        self.assertEqual(result["sounds"], {})
        # "activity" ships with the theme and is deliberately not a role sound,
        # so it is kept and excluded from the report (it used to be listed here
        # on every scan); every other unknown name is still reported.
        self.assertEqual(
            sorted(result["unmatched"]),
            ["complete.ogg", "empty.ogg", "item.ogg", "off.ogg", "silence.ogg"],
        )
        self.assertIn("activity.ogg", sorted(os.listdir(self.theme)))

    def test_a_numeric_file_name_still_wins_over_every_table(self):
        path = self.write("31.wav")
        self.assertEqual(self.role_of(path, supported=SUPPORTED), 31)

    def test_the_theme_folder_is_never_modified(self):
        self.write("button.wav")
        self.write("halfpressed.wav")
        before = sorted(os.listdir(self.theme))
        self.scan_theme()
        self.assertEqual(sorted(os.listdir(self.theme)), before)


class TestTheAliasIsReportedOnce(AliasCase):
    def test_a_resolved_alias_is_logged_once_per_name(self):
        self.write("halfpressed.wav")
        self.scan_theme()
        self.scan_theme()
        messages = [m for m in self.log.infos if "alias table" in m]
        self.assertEqual(len(messages), 1)
        self.assertIn("halfpressed", messages[0])
        self.assertIn("half_pressed", messages[0])

    def test_an_official_name_is_not_reported_as_an_alias(self):
        self.write("half_pressed.wav")
        self.scan_theme()
        self.assertEqual([m for m in self.log.infos if "alias table" in m], [])


if __name__ == "__main__":
    unittest.main()
