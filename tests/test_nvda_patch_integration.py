# -*- coding: UTF-8 -*-
"""The add-on must never leave NVDA worse than it found it.

Every hook this add-on installs is a monkey patch on an NVDA function, and a
patch that is removed wrongly is worse than one that is never removed:

* writing ``None`` over ``InputManager.executeGesture`` kills every keystroke,
* writing ``None`` over ``speech.speakTextInfo`` kills all speech,
* removing a hook another add-on installed after ours silently disables it.

``initBrowserNav`` runs from a one second timer, and ``core.postNvdaStartup``
fires once per NVDA run, so a reload or a quick enable/disable reaches the
restore path with nothing captured.  These tests drive that path directly.
"""

import importlib
import os
import sys
import tempfile
import types
import unittest

import nvda_runtime as rt
import support


def nvda_execute_gesture(self_, gesture, *args, **kwargs):
    return "nvda-gesture"


def nvda_speak_text_info(info, *args, **kwargs):
    return "nvda-speech"


def nvda_set_selection(self_, info):
    return "nvda-cursor"


def nvda_speak(sequence, *args, **kwargs):
    return "nvda-speak"


def nvda_cancel():
    return "nvda-cancel"


def nvda_get_text_info_speech(info, *args, **kwargs):
    yield "nvda-text"


def nvda_get_properties_speech(reason=None, **kwargs):
    return ["nvda-properties"]


def nvda_get_control_field_speech(attrs, ancestorAttrs, fieldType, *args, **kwargs):
    return "nvda-field"


def nvda_get_indentation_speech(indentation, formatConfig):
    return ["nvda-indent"]


def nvda_selection_message(message, text):
    return ["nvda-selection", message, text]


def nvda_process_speech_symbol(locale, symbol):
    return "nvda-symbol"


def nvda_process_speech_symbols(locale, text, level):
    return "nvda-symbols"


class SpeechFake:
    """The handful of ``speech.speech`` attributes this add-on patches."""

    def __init__(self):
        self.speak = nvda_speak
        self.cancelSpeech = nvda_cancel
        self.getTextInfoSpeech = nvda_get_text_info_speech
        self.getPropertiesSpeech = nvda_get_properties_speech
        self.getControlFieldSpeech = nvda_get_control_field_speech
        self.getObjectPropertiesSpeech = nvda_get_control_field_speech
        self.getIndentationSpeech = nvda_get_indentation_speech
        self._getSelectionMessageSpeech = nvda_selection_message
        self._getTextInfoSpeech_considerSpelling = None
        self.processAndLabelStates = None


class PatchTestCase(unittest.TestCase):
    """Shared harness: a fake NVDA, the add-on imported, nothing running."""

    def setUp(self):
        self.h = rt.harness(build_plugin=False)
        self.h.__enter__()
        self.addCleanup(self.h.__exit__, None, None, None)
        self.speech = sys.modules["speech"]
        self.input_core = sys.modules["inputCore"]
        self.cursor = sys.modules["cursorManager"]
        self.api = sys.modules["api"]
        # Real objects where the add-on looks for NVDA's own functions, so the
        # identity checks in the restore path are exercised for real.
        self.input_core.InputManager = types.SimpleNamespace(
            executeGesture=nvda_execute_gesture
        )
        self.cursor.CursorManager = types.SimpleNamespace(
            _set_selection=nvda_set_selection,
            _caretMovementScriptHelper=lambda *a, **k: "nvda-caret",
        )
        self.speech.speakTextInfo = nvda_speak_text_info
        self.speech.speech = SpeechFake()
        self.say_all_handler = types.SimpleNamespace(
            _getTextInfoSpeech=nvda_get_text_info_speech,
            speechWithoutPausesInstance=types.SimpleNamespace(),
        )
        self.speech.sayAll = types.SimpleNamespace(SayAllHandler=self.say_all_handler)
        self.bne = importlib.import_module("globalPlugins.audiothemes.browserNavEngine")
        self.frenzy = importlib.import_module("globalPlugins.audiothemes.frenzy")
        self.pp = importlib.import_module("globalPlugins.audiothemes.phoneticPunctuation")
        # The imports above patch NVDA at import time; start each test from the
        # state a freshly loaded module would see.
        self.bne.originalExecuteGesture = None
        self.pp.originalSpeechSpeechSpeak = None
        self.pp.originalSpeechCancel = None
        self.pp.originalProcessSpeechSymbols = None
        self.pp.original_processSpeechSymbol = None
        self.pp.original_getIndentationSpeech = None
        self.pp.original_getSelectionMessageSpeech = None
        self.frenzy.original_getTextInfoSpeech = None
        self.frenzy.original_sayAll_getTextInfoSpeech = None

    def terminate(self):
        self.bne.BrowserNavMixin.terminateBrowserNav(types.SimpleNamespace())


class NeverWriteNoneCase(PatchTestCase):
    """``terminateBrowserNav`` with nothing captured (timer never fired)."""

    def test_core_functions_survive_a_restore_with_nothing_captured(self):
        self.terminate()
        self.assertIs(self.input_core.InputManager.executeGesture, nvda_execute_gesture)
        self.assertIs(self.speech.speakTextInfo, nvda_speak_text_info)
        self.assertIs(self.cursor.CursorManager._set_selection, nvda_set_selection)
        self.assertIsNotNone(self.speech.speakTextInfo)
        self.assertIsNotNone(self.input_core.InputManager.executeGesture)

    def test_restore_is_repeatable(self):
        for _ in range(5):
            self.terminate()
        self.assertIs(self.input_core.InputManager.executeGesture, nvda_execute_gesture)
        self.assertIs(self.speech.speakTextInfo, nvda_speak_text_info)


class ExecuteGestureHookCase(PatchTestCase):
    """The gesture hook is installed from a one-shot event and must be idempotent."""

    def test_installed_once_and_restored(self):
        self.bne._installExecuteGesturePatch()
        self.bne._installExecuteGesturePatch()
        self.assertIs(self.input_core.InputManager.executeGesture, self.bne.preExecuteGesture)
        self.assertIs(self.bne.originalExecuteGesture, nvda_execute_gesture)
        self.terminate()
        self.assertIs(self.input_core.InputManager.executeGesture, nvda_execute_gesture)

    def test_a_reload_cannot_capture_our_own_wrapper(self):
        self.bne._installExecuteGesturePatch()
        # What a re-executed module sees: the wrapper is installed, its global
        # original is gone.
        self.bne.originalExecuteGesture = None
        self.bne._installExecuteGesturePatch()
        self.assertIs(self.bne.originalExecuteGesture, nvda_execute_gesture)

    def test_a_foreign_wrapper_is_left_alone(self):
        foreign = lambda self_, gesture, *a, **k: "other-add-on"
        self.input_core.InputManager.executeGesture = foreign
        self.terminate()
        self.assertIs(self.input_core.InputManager.executeGesture, foreign)


class ApiHookCase(PatchTestCase):
    """The api hooks are shared with any other add-on that uses them."""

    def test_our_getCurrentURL_is_removed_again(self):
        self.assertIs(self.api.getCurrentURL, self.bne.getCurrentURL)
        self.terminate()
        self.assertIsNot(self.api.getCurrentURL, self.bne.getCurrentURL)
        self.assertEqual(self.api.getCurrentURL(), self.h.runtime.url)

    def test_a_foreign_url_action_is_not_deleted(self):
        foreign = types.SimpleNamespace(notify=lambda: None)
        self.api.postFocusOrURLChange = foreign
        self.terminate()
        self.assertIs(self.api.postFocusOrURLChange, foreign)

    def test_our_own_url_action_is_removed(self):
        # The stand-in ``api`` answers any attribute, so "this action did not
        # exist before" has to be stated explicitly instead of being read off it.
        self.bne._original_api_postFocusOrURLChange = None
        self.api.postFocusOrURLChange = self.bne._post_focus_action
        self.terminate()
        self.assertIsNot(getattr(self.api, "postFocusOrURLChange", None), self.bne._post_focus_action)


class SayAllHookCase(PatchTestCase):
    """Say All keeps its own reference; another add-on's is put back."""

    def test_a_foreign_say_all_hook_is_restored(self):
        foreign = lambda info, *a, **k: iter(())
        self.say_all_handler._getTextInfoSpeech = foreign
        self.frenzy.monkeyPatch()
        self.assertIs(self.say_all_handler._getTextInfoSpeech, self.frenzy.new_getTextInfoSpeech)
        self.frenzy.monkeyUnpatch()
        self.assertIs(self.say_all_handler._getTextInfoSpeech, foreign)

    def test_nvdas_own_hook_comes_back_when_there_was_no_other(self):
        self.frenzy.monkeyPatch()
        self.frenzy.monkeyUnpatch()
        self.assertIs(self.say_all_handler._getTextInfoSpeech, nvda_get_text_info_speech)

    def test_a_patch_installed_after_ours_is_not_overwritten(self):
        self.frenzy.monkeyPatch()
        foreign = lambda info, *a, **k: iter(())
        self.say_all_handler._getTextInfoSpeech = foreign
        self.frenzy.monkeyUnpatch()
        self.assertIs(self.say_all_handler._getTextInfoSpeech, foreign)


class SpeechPatchCycleCase(PatchTestCase):
    """Repeated inject/restore must end exactly where it started."""

    def test_five_cycles_leave_nvda_untouched(self):
        for _ in range(5):
            self.pp.injectMonkeyPatches()
            self.assertIs(self.speech.speech.speak, self.pp.preSpeak)
            self.pp.restoreMonkeyPatches()
            self.assertIs(self.speech.speech.speak, nvda_speak)
            self.assertIs(self.speech.speech.cancelSpeech, nvda_cancel)
            self.assertIs(self.speech.speech.getIndentationSpeech, nvda_get_indentation_speech)
            self.assertIs(self.speech.speech._getSelectionMessageSpeech, nvda_selection_message)
        self.assertIs(self.pp.originalSpeechSpeechSpeak, nvda_speak)

    def test_a_leftover_wrapper_is_unwrapped_not_stacked(self):
        stale = self.pp.preSpeak
        stale._aat_replaced = nvda_speak
        self.speech.speech.speak = stale
        self.pp.injectMonkeyPatches()
        self.assertIs(self.pp.originalSpeechSpeechSpeak, nvda_speak)
        self.pp.restoreMonkeyPatches()
        self.assertIs(self.speech.speech.speak, nvda_speak)

    def test_a_failing_frenzy_restore_does_not_skip_the_rest(self):
        self.pp.injectMonkeyPatches()

        def boom():
            raise RuntimeError("restore failed")

        self.frenzy.monkeyUnpatch = boom
        self.pp.restoreMonkeyPatches()
        self.assertIs(self.speech.speech.speak, nvda_speak)
        self.assertIs(self.speech.speech.cancelSpeech, nvda_cancel)


class SymbolAndSelectionCase(PatchTestCase):
    """The two hot-path hooks must never raise into NVDA's speech pipeline."""

    def test_a_symbol_hook_failure_falls_back_to_nvda(self):
        self.pp.original_processSpeechSymbol = nvda_process_speech_symbol
        self.pp.isPhoneticPunctuationEnabled = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
        self.assertEqual(self.pp.new_processSpeechSymbol("en", ","), "nvda-symbol")

    def test_a_selection_sequence_is_left_to_nvda(self):
        self.pp.original_getSelectionMessageSpeech = nvda_selection_message
        self.pp.isPhoneticPunctuationEnabled = lambda: True
        sequence = ["one", "two"]
        self.assertEqual(
            self.pp.new_getSelectionMessageSpeech("%s selected", sequence),
            ["nvda-selection", "%s selected", sequence],
        )

    def test_a_bare_command_is_still_handled(self):
        self.pp.original_getSelectionMessageSpeech = nvda_selection_message
        self.pp.isPhoneticPunctuationEnabled = lambda: True
        command = object()
        self.assertEqual(
            self.pp.new_getSelectionMessageSpeech("%s selected", command),
            [" selected", command],
        )

    def test_a_selection_hook_failure_falls_back_to_nvda(self):
        self.pp.original_getSelectionMessageSpeech = nvda_selection_message
        self.pp.isPhoneticPunctuationEnabled = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
        self.assertEqual(
            self.pp.new_getSelectionMessageSpeech("%s selected", "text"),
            ["nvda-selection", "%s selected", "text"],
        )


class StartupWorkCase(PatchTestCase):
    """postNvdaStartup fires once per NVDA run; a late enable must still load."""

    def test_the_work_does_not_run_twice(self):
        calls = []
        self.pp.reloadRules = lambda: calls.append(1)
        self.pp._rules_loaded_once = True
        self.pp._ensure_startup_work(False)
        self.assertEqual(calls, [])

    def test_a_late_enable_loads_the_rules_when_the_file_exists(self):
        calls = []
        self.pp.reloadRules = lambda: calls.append(1)
        self.pp._rules_loaded_once = False
        handle, path = tempfile.mkstemp(suffix=".json")
        os.close(handle)
        try:
            self.pp.rulesFileName = path
            self.pp._ensure_startup_work(False)
        finally:
            os.unlink(path)
        self.assertEqual(calls, [1])
        self.assertTrue(self.pp._rules_loaded_once)

    def test_a_late_enable_never_writes_the_rules_file(self):
        calls = []
        self.pp.reloadRules = lambda: calls.append(1)
        self.pp._rules_loaded_once = False
        self.pp.rulesFileName = os.path.join(tempfile.gettempdir(), "aat-no-such-rules.json")
        self.pp._ensure_startup_work(False)
        self.assertEqual(calls, [])
        self.assertFalse(os.path.exists(self.pp.rulesFileName))


class NavLayerDispatchCase(PatchTestCase):
    """The navigation layer forwards keys through NVDA, never through None."""

    def setUp(self):
        super().setUp()
        self.layer = importlib.import_module("globalPlugins.audiothemes.navLayer")
        self.sent = []

    def test_the_live_entry_point_is_used_when_nothing_is_hooked(self):
        self.bne.originalExecuteGesture = None
        # The layer dispatches through the live InputManager instance.
        self.input_core.manager = types.SimpleNamespace(
            executeGesture=lambda gest: self.sent.append(gest)
        )
        self.layer.NavLayerMixin._dispatchGesture(types.SimpleNamespace(), "gesture")
        self.assertEqual(self.sent, ["gesture"])

    def test_the_pre_patch_function_is_used_when_it_is_hooked(self):
        seen = []

        def pre_patch(self_, gest):
            seen.append(gest)

        self.bne.originalExecuteGesture = pre_patch
        self.layer.NavLayerMixin._dispatchGesture(types.SimpleNamespace(), "gesture")
        self.assertEqual(seen, ["gesture"])


class FullPluginCase(unittest.TestCase):
    """The whole plugin, built and torn down the way NVDA does it."""

    def test_two_build_and_terminate_cycles_leave_nvda_intact(self):
        for cycle in range(2):
            with rt.harness() as h:
                pp = sys.modules["globalPlugins.audiothemes.phoneticPunctuation"]
                speech = sys.modules["speech"]
                input_core = sys.modules["inputCore"]
                self.assertIs(
                    speech.speech.speak,
                    pp.preSpeak,
                    "cycle %d: the plugin did not install its speech hook" % cycle,
                )
                h.plugin.terminate()
                self.assertIsNot(
                    speech.speech.speak,
                    pp.preSpeak,
                    "cycle %d: the speech hook survived terminate()" % cycle,
                )
                self.assertTrue(callable(speech.speech.speak))
                self.assertIsNotNone(
                    getattr(input_core.InputManager, "executeGesture", None),
                    "cycle %d: terminate() left executeGesture as None" % cycle,
                )


class FrenzyRestoreCase(PatchTestCase):
    """frenzy must not take another add-on's patch down with its own."""

    def test_a_later_patch_on_properties_speech_survives(self):
        self.frenzy.monkeyPatch()
        foreign = lambda reason=None, **kwargs: ["other-add-on"]
        self.speech.speech.getPropertiesSpeech = foreign
        self.frenzy.monkeyUnpatch()
        self.assertIs(self.speech.speech.getPropertiesSpeech, foreign)

    def test_a_later_patch_on_states_survives(self):
        control = sys.modules["controlTypes"]
        self.frenzy.monkeyPatch()
        foreign = lambda *a, **k: ["other-add-on"]
        control.processAndLabelStates = foreign
        self.frenzy.monkeyUnpatch()
        self.assertIs(control.processAndLabelStates, foreign)

    def test_our_own_patch_is_still_removed(self):
        self.frenzy.monkeyPatch()
        self.assertIs(self.speech.speech.getPropertiesSpeech, self.frenzy.new_getPropertiesSpeech)
        self.frenzy.monkeyUnpatch()
        self.assertIs(self.speech.speech.getPropertiesSpeech, nvda_get_properties_speech)


class QuietAfterUnloadCase(PatchTestCase):
    """A wrapper another add-on kept must not run our rules after unload."""

    def test_the_captured_function_passes_through_once_unloaded(self):
        heard = []
        self.speech.speech.speak = lambda seq, *a, **k: heard.append(list(seq))
        self.pp.injectMonkeyPatches()
        ours = self.speech.speech.speak
        self.pp.isPhoneticPunctuationEnabled = lambda: True
        self.pp.rulesByFrenzy = {}
        heard.clear()
        ours(["x"])
        active = list(heard)
        self.pp.restoreMonkeyPatches()
        heard.clear()
        ours(["x"])
        self.assertEqual(heard, [["x"]], "the unloaded hook still rewrote the utterance")
        self.assertNotEqual(active, heard, "the hook does nothing even while loaded")

    def test_cancel_passes_through_once_unloaded(self):
        calls = []
        self.speech.speech.cancelSpeech = lambda *a, **k: calls.append(1)
        self.pp.injectMonkeyPatches()
        ours = self.speech.speech.cancelSpeech
        self.pp.restoreMonkeyPatches()
        ours()
        self.assertEqual(calls, [1])


class InitOrderCase(unittest.TestCase):
    """The speech hooks are the last thing __init__ does."""

    def test_inject_is_the_last_statement_of_init(self):
        import ast
        source = (support.ROOT / "globalPlugins" / "audiothemes" / "__init__.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        init = None
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "GlobalPlugin":
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == "__init__":
                        init = item
        self.assertIsNotNone(init, "GlobalPlugin.__init__ not found")
        last = init.body[-1]
        self.assertTrue(
            any(
                isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute)
                and n.func.attr == "injectMonkeyPatches"
                for n in ast.walk(last)
            ),
            "injectMonkeyPatches must be the last statement of GlobalPlugin.__init__",
        )


if __name__ == "__main__":
    unittest.main()
