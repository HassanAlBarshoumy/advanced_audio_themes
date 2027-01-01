# -*- coding: UTF-8 -*-
"""Quick navigation to a heading plays that heading's own level sound.

The report: custom heading 1-6 sounds do not play. One of the two paths that
choose a heading sound is quick navigation: pressing "h" lands on a heading of
any level, and "1".."6" can still land on a different level. The sound used to
be the generic heading one, because the level never reached the sound key.
"""

import threading
import unittest

import nvda_runtime as rt


class FakeSelection:
    def __init__(self, obj):
        self.NVDAObjectAtStart = obj


class FakeTheme:
    def __init__(self, sounds):
        self.sounds = sounds
        self._lock = threading.Lock()


class FakeHandler:
    def __init__(self, sounds):
        self._cached_config = {"enable_audio_themes": True}
        self.active_theme = FakeTheme(sounds)
        self.last_quicknav_time = 0.0
        self.played = []

    def play(self, obj_info, sound_key):
        self.played.append((sound_key, obj_info))


class Owner:
    """The quick-nav interceptor without its NVDA plumbing."""

    def __init__(self, handler):
        self.handler = handler


class QuickNavHeadingCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        import importlib

        cls.quicknav = importlib.import_module("globalPlugins.audiothemes.quicknav")
        cls.handler_module = importlib.import_module("globalPlugins.audiothemes.handler")
        cls.special = cls.handler_module.SpecialProps
        # The fake controlTypes builds role members on first use, so the
        # add-on's name map is empty at import; NVDA's is complete.
        control = cls.h.runtime.modules["controlTypes"][0]
        cls.heading_role = control.Role.HEADING
        cls.handler_module.role_name_to_int.setdefault("heading", cls.heading_role.value)

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def generic_key(self):
        return self.handler_module.role_name_to_int["heading"]

    def key(self, level):
        return getattr(self.special, "heading%d" % level).value

    def play(self, item_type, obj):
        # A theme with every level sound, so a level key can be told apart from
        # the generic heading role sound.
        sounds = {self.key(level): "h%d" % level for level in range(1, 10)}
        sounds[self.generic_key()] = "generic"
        handler = FakeHandler(sounds)
        owner = Owner(handler)
        played = self.quicknav.BrowseModeQuickNavInterceptor._check_and_play_nav(
            owner, item_type, FakeSelection(obj)
        )
        self.assertTrue(played)
        tasks = [
            task for task in self.h.runtime.thread_tasks if task[0] == handler.play
        ]
        self.assertEqual(1, len(tasks))
        return tasks[0][1][1]


class TestLandedHeadingLevel(QuickNavHeadingCase):
    def test_the_level_comes_from_the_element(self):
        self.assertEqual(3, self.quicknav._landed_heading_level(FakeSelection(rt.FakeObject(value="3"))))

    def test_a_heading_level_property_is_used_first(self):
        obj = rt.FakeObject(value="1")
        obj.headingLevel = 4
        self.assertEqual(4, self.quicknav._landed_heading_level(FakeSelection(obj)))

    def test_no_selection_means_no_level(self):
        self.assertIsNone(self.quicknav._landed_heading_level(None))

    def test_a_non_numeric_value_is_ignored(self):
        self.assertIsNone(self.quicknav._landed_heading_level(FakeSelection(rt.FakeObject(value="Title"))))


class TestQuickNavPlaysTheLevelSound(QuickNavHeadingCase):
    def test_h_plays_the_level_of_the_heading_it_landed_on(self):
        self.assertEqual(self.key(4), self.play("heading", rt.FakeObject(value="4")))

    def test_a_level_key_uses_the_landed_level_when_it_differs(self):
        # "3" landed on a level 2 heading: the sound follows the page.
        self.assertEqual(self.key(2), self.play("heading3", rt.FakeObject(value="2")))

    def test_a_level_key_falls_back_to_its_own_level(self):
        self.assertEqual(self.key(3), self.play("heading3", rt.FakeObject(value="Title")))

    def test_an_unknown_level_falls_back_to_the_generic_heading_sound(self):
        sounds = {self.generic_key(): "generic"}
        handler = FakeHandler(sounds)
        owner = Owner(handler)
        self.quicknav.BrowseModeQuickNavInterceptor._check_and_play_nav(
            owner, "heading", FakeSelection(rt.FakeObject(value="Title"))
        )
        tasks = [t for t in self.h.runtime.thread_tasks if t[0] == handler.play]
        self.assertEqual(self.generic_key(), tasks[0][1][1])


if __name__ == "__main__":
    unittest.main()
