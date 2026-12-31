# -*- coding: UTF-8 -*-
"""The twenty-eight scripts that live on the three navigation engines.

NavLayer (NVDA+Windows+N), SentenceNav (Alt+Arrow) and BrowserNav
(NVDA+Alt+Arrow and the QuickJump keys) are the parts of the add-on a blind
user drives without looking at the screen: if one of these keys does nothing,
there is no visual cue that it failed. Most of these scripts are thin: they
pick a direction, a unit and an error message and hand off to the engine. The
tests here pin the handoff, because a wrong direction or a wrong unit is
exactly the kind of mistake that survives review.

The deep engine behaviour (text-info walking, formatting comparison) needs a
live browser and a real text-info implementation; what is testable here is the
entry contract of every script, including its guards.
"""

import operator
import unittest

import nvda_runtime as rt

COVERS = [
    "globalPlugins.audiothemes.navLayer:NavLayerMixin.script_navigationLayer",
    "globalPlugins.audiothemes.navLayer:NavLayerMixin.script_navLayerMoveNext",
    "globalPlugins.audiothemes.navLayer:NavLayerMixin.script_navLayerMovePrevious",
    "globalPlugins.audiothemes.navLayer:NavLayerMixin.script_navLayerNextMode",
    "globalPlugins.audiothemes.navLayer:NavLayerMixin.script_navLayerPreviousMode",
    "globalPlugins.audiothemes.navLayer:NavLayerMixin.script_navLayerCopy",
    "globalPlugins.audiothemes.navLayer:NavLayerMixin.script_navLayerSpell",
    "globalPlugins.audiothemes.navLayer:NavLayerMixin.script_navLayerExit",
    "globalPlugins.audiothemes.sentenceNavEngine:SentenceNavMixin.script_nextSentence",
    "globalPlugins.audiothemes.sentenceNavEngine:SentenceNavMixin.script_previousSentence",
    "globalPlugins.audiothemes.sentenceNavEngine:SentenceNavMixin.script_currentSentence",
    "globalPlugins.audiothemes.sentenceNavEngine:SentenceNavMixin.script_nextPhrase",
    "globalPlugins.audiothemes.sentenceNavEngine:SentenceNavMixin.script_previousPhrase",
    "globalPlugins.audiothemes.sentenceNavEngine:SentenceNavMixin.script_currentPhrase",
    "globalPlugins.audiothemes.sentenceNavEngine:SentenceNavMixin.script_nextText",
    "globalPlugins.audiothemes.sentenceNavEngine:SentenceNavMixin.script_previousText",
    "globalPlugins.audiothemes.browserNavEngine:BrowserNavMixin.script_moveToChild",
    "globalPlugins.audiothemes.browserNavEngine:BrowserNavMixin.script_moveToPreviousChild",
    "globalPlugins.audiothemes.browserNavEngine:BrowserNavMixin.script_moveToParent",
    "globalPlugins.audiothemes.browserNavEngine:BrowserNavMixin.script_moveToNextParent",
    "globalPlugins.audiothemes.browserNavEngine:BrowserNavMixin.script_moveToNextSibling",
    "globalPlugins.audiothemes.browserNavEngine:BrowserNavMixin.script_moveToPreviousSibling",
    "globalPlugins.audiothemes.browserNavEngine:BrowserNavMixin.script_rotor",
    "globalPlugins.audiothemes.browserNavEngine:BrowserNavMixin.script_toggleOption",
    "globalPlugins.audiothemes.browserNavEngine:BrowserNavMixin.script_speakCurrentURL",
    "globalPlugins.audiothemes.browserNavEngine:BrowserNavMixin.script_goBack",
    "globalPlugins.audiothemes.browserNavEngine:BrowserNavMixin.script_copyJupyterText",
    "globalPlugins.audiothemes.browserNavEngine:BrowserNavMixin.script_editJupyter",
]


class EngineTestCase(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        self.plugin = self.h.plugin
        self.runtime = self.h.runtime
        self.handler = self.h.handler
        self.addon = self.h.addon
        self.addon.scriptHandler.set_repeat_count(0)

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def press(self, name, *args):
        return getattr(self.plugin, "script_" + name)(rt.Gesture(), *args)

    def message(self):
        return self.runtime.last_message()


class TestNavigationLayer(EngineTestCase):
    def setUp(self):
        super().setUp()
        self.calls = []
        self.exits = []
        self.plugin._performNavAction = lambda direction: self.calls.append(direction)
        self.plugin._doNavLayerExit = lambda: self.exits.append(True)
        self.plugin._getCurrentUnitText = lambda: "some text"

    def test_entering_the_layer_loads_the_modes_and_announces_the_line_mode(self):
        self.press("navigationLayer")
        self.assertTrue(self.plugin._navLayerActive)
        self.assertEqual("line", self.plugin._activeModes[self.plugin._navLayerModeIndex]["id"])
        self.assertIn("Lines", self.message())

    def test_entering_the_layer_binds_its_keys(self):
        self.press("navigationLayer")
        for identifier in ("kb:leftarrow", "kb:rightarrow", "kb:uparrow", "kb:downarrow",
                           "kb:escape", "kb:c", "kb:s"):
            self.assertIn(identifier, self.plugin._gesture_map)

    def test_pressing_the_layer_key_again_leaves(self):
        self.press("navigationLayer")
        self.press("navigationLayer")
        self.assertEqual([True], self.exits)

    def test_the_arrow_scripts_pass_the_direction_through(self):
        self.plugin._activeModes = self.plugin._ALL_MODES[:5]
        self.press("navLayerMoveNext")
        self.press("navLayerMovePrevious")
        self.assertEqual([1, -1], self.calls)

    def test_next_mode_cycles_forward_and_announces(self):
        self.press("navigationLayer")
        self.press("navLayerNextMode")
        self.assertEqual(
            "sentence", self.plugin._activeModes[self.plugin._navLayerModeIndex]["id"]
        )
        self.assertIn("Sentence", self.message())

    def test_previous_mode_cycles_backward(self):
        self.press("navigationLayer")
        self.press("navLayerPreviousMode")
        self.assertEqual(
            "word", self.plugin._activeModes[self.plugin._navLayerModeIndex]["id"]
        )

    def test_mode_cycling_without_modes_does_nothing(self):
        self.plugin._activeModes = []
        self.press("navLayerNextMode")
        self.press("navLayerPreviousMode")
        self.assertIsNone(self.message())

    def test_copy_puts_the_unit_text_on_the_clipboard(self):
        self.press("navLayerCopy")
        self.assertEqual("some text", self.runtime.clipboard.data.text)
        self.assertIn("Copied", self.message())

    def test_copy_without_text_says_nothing(self):
        self.plugin._getCurrentUnitText = lambda: ""
        self.press("navLayerCopy")
        self.assertIsNone(self.message())
        self.assertIsNone(self.runtime.clipboard.data)

    def test_spell_speaks_and_spells_the_unit(self):
        self.press("navLayerSpell")
        self.assertEqual(["some text", "some text"], self.runtime.spoken)

    def test_spell_without_text_does_nothing(self):
        self.plugin._getCurrentUnitText = lambda: ""
        self.press("navLayerSpell")
        self.assertEqual([], self.runtime.spoken)

    def test_exit_leaves_the_layer(self):
        self.press("navLayerExit")
        self.assertEqual([True], self.exits)


class TestSentenceNav(EngineTestCase):
    def setUp(self):
        super().setUp()
        self.moves = []
        self.passes = []
        self.plugin._sn_move = lambda gesture, regex, increment, message: self.moves.append(
            ("move", regex, increment, message)
        )
        self.plugin._sn_moveToText = lambda gesture, increment, message: self.moves.append(
            ("text", None, increment, message)
        )
        self.plugin._sn_maybePassThrough = lambda gesture: bool(self.passes)

    def test_every_sentence_script_moves_in_its_own_direction(self):
        cases = {
            "nextSentence": 1,
            "previousSentence": -1,
            "currentSentence": 0,
            "nextPhrase": 1,
            "previousPhrase": -1,
            "currentPhrase": 0,
        }
        for script, increment in cases.items():
            with self.subTest(script=script):
                self.moves.clear()
                self.press(script)
                self.assertEqual(1, len(self.moves), script)
                self.assertEqual(increment, self.moves[0][2], script)

    def test_the_sentence_scripts_pass_a_real_regex(self):
        self.press("nextSentence")
        self.assertIsNotNone(self.moves[0][1])

    def test_text_navigation_moves_by_paragraph(self):
        self.press("nextText")
        self.press("previousText")
        self.assertEqual([1, -1], [call[2] for call in self.moves])
        self.assertEqual("text", self.moves[0][0])

    def test_a_blacklisted_app_gets_the_key_back(self):
        self.passes.append(True)
        self.press("nextSentence")
        self.press("previousPhrase")
        self.press("nextText")
        self.assertEqual([], self.moves)

    def test_the_python_console_uses_its_own_result_navigation(self):
        calls = []

        class NvdaPythonConsoleUIOutputCtrl:
            def script_moveToNextResult(self, gesture):
                calls.append("next")

            def script_moveToPrevResult(self, gesture):
                calls.append("prev")

        self.runtime.focused = NvdaPythonConsoleUIOutputCtrl()
        self.press("nextSentence")
        self.press("previousSentence")
        self.assertEqual(["next", "prev"], calls)
        self.assertEqual([], self.moves, "the engine must not also move the caret")

    def test_a_repeat_of_the_console_script_still_uses_the_console(self):
        calls = []

        class NvdaPythonConsoleUIOutputCtrl:
            def script_moveToNextResult(self, gesture):
                calls.append("next")

            def script_moveToPrevResult(self, gesture):
                calls.append("prev")

        self.runtime.focused = NvdaPythonConsoleUIOutputCtrl()
        self.addon.scriptHandler.set_repeat_count(2)
        self.press("nextSentence")
        self.assertEqual(["next"], calls)


class TestBrowserNavMovement(EngineTestCase):
    def setUp(self):
        super().setUp()
        self.module = self.h.addon.browserNavEngine
        self.moves = []
        self.plugin.moveInBrowser = (
            lambda increment, message, op, selfself: self.moves.append((increment, message, op))
        )
        self.selfself = rt.FakeObject(name="document")

    def test_child_and_parent_scripts_move_in_the_right_direction(self):
        cases = {
            "moveToChild": 1,
            "moveToPreviousChild": -1,
            "moveToParent": -1,
            "moveToNextParent": 1,
        }
        for script, increment in cases.items():
            with self.subTest(script=script):
                self.moves.clear()
                self.press(script, self.selfself)
                self.assertEqual(1, len(self.moves))
                self.assertEqual(increment, self.moves[0][0])

    def test_sibling_scripts_compare_equality(self):
        self.module.setConfig("browserMode", 1)
        self.press("moveToNextSibling", self.selfself)
        self.press("moveToPreviousSibling", self.selfself)
        self.assertEqual([1, -1], [move[0] for move in self.moves])
        self.assertEqual(operator.eq, self.moves[0][2])

    def test_every_script_supplies_an_error_message(self):
        for script in (
            "moveToChild",
            "moveToPreviousChild",
            "moveToParent",
            "moveToNextParent",
            "moveToNextSibling",
            "moveToPreviousSibling",
        ):
            with self.subTest(script=script):
                self.moves.clear()
                self.press(script, self.selfself)
                self.assertTrue(self.moves[0][1], "an empty message leaves the user with silence")

    def test_the_operator_depends_on_the_browse_mode(self):
        self.module.setConfig("browserMode", 0)
        self.press("moveToChild", self.selfself)
        strict_op = self.moves[-1][2]
        self.module.setConfig("browserMode", 1)
        self.press("moveToChild", self.selfself)
        self.assertIsNot(strict_op, self.moves[-1][2])

    def test_the_rotor_cycles_the_browse_modes(self):
        self.module.setConfig("browserMode", 0)
        self.press("rotor", self.selfself)
        self.assertEqual(1, self.module.getConfig("browserMode"))
        self.assertIn(self.module.BROWSE_MODES[1], self.message())
        self.press("rotor", self.selfself)
        self.press("rotor", self.selfself)
        self.assertEqual(0, self.module.getConfig("browserMode"), "the modes must wrap")

    def test_a_toggle_option_flips_the_config_and_speaks_the_matching_message(self):
        self.module.setConfig("tableNavigateToCell", True)
        self.press("toggleOption", self.selfself, "tableNavigateToCell", ["off", "on"])
        self.assertFalse(self.module.getConfig("tableNavigateToCell"))
        self.assertEqual("off", self.message())


class TestSpeakCurrentURL(EngineTestCase):
    def test_no_url_is_reported(self):
        self.runtime.url = None
        self.press("speakCurrentURL")
        self.assertEqual("No URL", self.message())

    def test_the_url_is_spoken(self):
        self.runtime.url = "https://example.com/page"
        self.press("speakCurrentURL")
        self.assertEqual("https://example.com/page", self.message())

    def test_a_repeat_press_copies_the_url(self):
        self.runtime.url = "https://example.com/page"
        self.addon.scriptHandler.set_repeat_count(1)
        self.press("speakCurrentURL")
        self.assertEqual(["https://example.com/page"], self.runtime.copied)
        self.assertIn("Copied to clipboard", self.message())


class TestGoBack(EngineTestCase):
    def setUp(self):
        super().setUp()
        self.module = self.h.addon.browserNavEngine
        self.end_of_document = []
        self.module.endOfDocument = self.end_of_document.append
        self.selections = []
        self.module.original_set_selection = lambda obj, info: self.selections.append(info)

    def test_an_object_without_history_says_so(self):
        self.press("goBack", rt.FakeObject())
        self.assertEqual(["No cursor history available"], self.end_of_document)

    def test_the_start_of_the_history_is_reported(self):
        class History:
            def goBack(self, selection):
                raise IndexError("no more")

        obj = rt.FakeObject()
        obj.selectionHistory = History()
        obj.selection = rt.FakeTextInfo("text")
        self.press("goBack", obj)
        self.assertEqual(["Cannot go back any more"], self.end_of_document)

    def test_going_back_restores_the_previous_selection(self):
        class History:
            def goBack(self, selection):
                return rt.FakeTextInfo("previous")

        obj = rt.FakeObject()
        obj.selectionHistory = History()
        obj.selection = rt.FakeTextInfo("text")
        self.press("goBack", obj)
        self.assertEqual(1, len(self.selections))
        self.assertEqual("previous", self.selections[0].text)
        self.assertTrue(self.runtime.spoken, "the restored paragraph must be spoken")


class TestJupyter(EngineTestCase):
    def test_copying_without_saved_text_is_reported(self):
        self.plugin.lastJupyterText = ""
        self.press("copyJupyterText", self.plugin)
        self.assertIn("No last Jupyter text", self.message())

    def test_copying_puts_the_saved_text_on_the_clipboard(self):
        copied = []
        self.plugin.lastJupyterText = "print(1)"
        self.plugin.copyToClip = copied.append
        self.press("copyJupyterText", self.plugin)
        self.assertEqual(["print(1)"], copied)
        self.assertIn("copied to clipboard", self.message())

    def test_editing_is_refused_while_an_update_is_running(self):
        module = self.h.addon.browserNavEngine
        module.jupyterUpdateInProgress = True
        try:
            self.press("editJupyter", self.plugin)
        finally:
            module.jupyterUpdateInProgress = False
        self.assertIn("update in progress", self.message())

    def test_editing_without_a_focused_application_is_refused(self):
        self.runtime.focused = None
        self.press("editJupyter", self.plugin)
        self.assertIn("No focused application", self.message())

    def test_editing_inside_nvda_itself_is_refused(self):
        self.runtime.focused = rt.FakeObject(app="nvda")
        self.press("editJupyter", self.plugin)
        self.assertIn("Cannot edit in this window", self.message())
