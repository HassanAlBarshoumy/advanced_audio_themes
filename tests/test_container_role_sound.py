# -*- coding: UTF-8 -*-
"""Container roles stay silent on the normal focus path too.

The option was honoured on the arrow-navigation path, on the state sounds and
in the role-sound hook, but not on a plain focus change: standing on a document
or a pane played document.ogg with the option on.  A window and an application
are the exception: their sound is how a user hears that the focus moved to
another application, so they keep it on this path.
"""

import importlib
import unittest

import nvda_runtime as rt


class FakeTheme:
    def __init__(self, sounds):
        self.sounds = sounds
        self.folder = "theme"
        self.name = "Theme"


class ContainerFocusCase(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        self.plugin = self.h.plugin
        self.handler = self.h.handler
        self.control = self.h.runtime.modules["controlTypes"][0]
        self.addon = importlib.import_module("globalPlugins.audiothemes")
        self.played = []
        self.handler.play = lambda obj_info, sound, _pre_resolved_theme=None: self.played.append(sound)
        roles = {
            "DOCUMENT": self.control.Role.DOCUMENT.value,
            "PARAGRAPH": self.control.Role.PARAGRAPH.value,
            "SECTION": self.control.Role.SECTION.value,
            "TEXTFRAME": self.control.Role.TEXTFRAME.value,
            "PANE": self.control.Role.PANE.value,
            "UNKNOWN": self.control.Role.UNKNOWN.value,
            "WINDOW": self.control.Role.WINDOW.value,
            "APPLICATION": self.control.Role.APPLICATION.value,
            "BUTTON": self.control.Role.BUTTON.value,
        }
        self.roles = roles
        self.handler.get_theme_for_app = lambda app: FakeTheme(
            {value: name.lower() for name, value in roles.items()}
        )

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def focus(self, name, suppress=True):
        self.handler._cached_config["suppress_container_role_sounds"] = suppress
        self.played.clear()
        self.plugin.playObject(
            {
                "role": self.roles[name],
                "states": frozenset(),
                "foreground_app": "app",
                "name": name.lower(),
            }
        )
        return list(self.played)


class TestTheFilterOnTheFocusPath(ContainerFocusCase):
    def test_every_inner_container_is_silent_with_the_option_on(self):
        for name in ("DOCUMENT", "PARAGRAPH", "SECTION", "TEXTFRAME", "PANE", "UNKNOWN"):
            self.assertEqual([], self.focus(name, suppress=True), "%s made a sound" % name)

    def test_they_play_again_when_the_option_is_off(self):
        for name in ("DOCUMENT", "PARAGRAPH", "SECTION", "TEXTFRAME", "PANE", "UNKNOWN"):
            self.assertEqual(
                [self.roles[name]],
                self.focus(name, suppress=False),
                "%s stayed silent with the option off" % name,
            )

    def test_a_window_and_an_application_keep_their_sound_either_way(self):
        for name in ("WINDOW", "APPLICATION"):
            self.assertEqual(
                [self.roles[name]],
                self.focus(name, suppress=True),
                "%s was silenced: the cue for moving to another application is gone" % name,
            )
            self.assertEqual([self.roles[name]], self.focus(name, suppress=False))

    def test_an_ordinary_role_is_untouched(self):
        for suppress in (True, False):
            self.assertEqual([self.roles["BUTTON"]], self.focus("BUTTON", suppress=suppress))


class TestTheSubsetIsDerived(ContainerFocusCase):
    def test_the_focus_set_is_the_shared_list_without_window_and_application(self):
        kept = {
            self.control.Role.DOCUMENT,
            self.control.Role.PARAGRAPH,
            self.control.Role.SECTION,
            self.control.Role.TEXTFRAME,
            self.control.Role.PANE,
            self.control.Role.UNKNOWN,
        }
        focus = self.addon._FOCUS_SILENT_CONTAINER_ROLES
        for role in kept:
            self.assertIn(role, focus, "%s is no longer silenced" % role)
            self.assertIn(role.value, focus, "%s is not matched by its number" % role)
        for role in (self.control.Role.WINDOW, self.control.Role.APPLICATION):
            self.assertNotIn(role, focus, "%s must keep its sound" % role)
            self.assertNotIn(role.value, focus, "%s must keep its sound" % role)

    def test_no_role_is_typed_out_again(self):
        # The names live in one place; the focus set is built from the shared
        # list, so a role added there is picked up without a second edit.
        self.assertTrue(self.addon._FOCUS_SILENT_CONTAINER_ROLE_NAMES)
        for name in self.addon._FOCUS_SILENT_CONTAINER_ROLE_NAMES:
            self.assertNotIn(name, ("WINDOW", "APPLICATION"))
            self.assertTrue(hasattr(self.control.Role, name), name)

    def test_a_role_added_to_the_shared_list_joins_the_focus_set(self):
        extra = self.control.Role.STATICTEXT
        saved = self.addon._CONTAINER_ROLES
        try:
            self.addon._CONTAINER_ROLES = frozenset(saved) | {extra}
            rebuilt = {
                getattr(role, "name", None)
                for role in self.addon._CONTAINER_ROLES
                if getattr(role, "name", None) in self.addon._FOCUS_SILENT_CONTAINER_ROLE_NAMES
            }
            self.assertEqual(
                set(self.addon._FOCUS_SILENT_CONTAINER_ROLE_NAMES),
                rebuilt,
                "the focus set and the shared list no longer agree",
            )
        finally:
            self.addon._CONTAINER_ROLES = saved


if __name__ == "__main__":
    unittest.main()
