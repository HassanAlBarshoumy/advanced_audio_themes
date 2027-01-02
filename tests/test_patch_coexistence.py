# -*- coding: UTF-8 -*-
"""Two add-ons, one NVDA: what this one leaves behind for the next one.

Every hook in this add-on is a monkey patch on an NVDA function, and the
damage is asymmetric.  A patch that is never removed slows NVDA down or keeps
dead code in its speech path; a patch that is removed *wrongly* silently
switches another add-on's feature off, and nobody sees an error anywhere.

Each case here is a scenario the add-on got wrong before this work, driven
against a fake NVDA whose patched attributes are real functions, so an
identity check compares something real.  Bound methods are a fresh object on
every access, so nothing here compares them with ``is``.
"""

import importlib
import sys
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


def foreign_add_on(*args, **kwargs):
    """What another add-on's wrapper looks like: an ordinary function."""
    return "other-add-on"


class SpeechFake:
    """The ``speech.speech`` attributes this add-on patches."""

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


class CoexistenceCase(unittest.TestCase):
    """A fake NVDA, the add-on imported, and nothing running yet."""

    def setUp(self):
        self.h = rt.harness(build_plugin=False)
        self.h.__enter__()
        self.addCleanup(self.h.__exit__, None, None, None)
        self.speech = sys.modules["speech"]
        self.input_core = sys.modules["inputCore"]
        self.cursor = sys.modules["cursorManager"]
        self.browse = sys.modules["browseMode"]
        # Real objects where the add-on looks for NVDA's own functions: an
        # identity check against a stand-in would pass for the wrong reason.
        self.input_core.InputManager = types.SimpleNamespace(
            executeGesture=nvda_execute_gesture
        )
        self.cursor.CursorManager = types.SimpleNamespace(
            _set_selection=nvda_set_selection,
            _caretMovementScriptHelper=lambda *a, **k: "nvda-caret",
        )
        self.speech.speakTextInfo = nvda_speak_text_info
        self.speech.speech = SpeechFake()
        self.say_all_instance = types.SimpleNamespace()
        self.say_all_handler = types.SimpleNamespace(
            _getTextInfoSpeech=nvda_get_text_info_speech,
            speechWithoutPausesInstance=self.say_all_instance,
        )
        self.speech.sayAll = types.SimpleNamespace(SayAllHandler=self.say_all_handler)
        self.bne = importlib.import_module("globalPlugins.audiothemes.browserNavEngine")
        self.frenzy = importlib.import_module("globalPlugins.audiothemes.frenzy")
        self.pp = importlib.import_module("globalPlugins.audiothemes.phoneticPunctuation")
        # NVDA's own quick-nav script, before this add-on has touched anything.
        self.nvda_quick_nav = self.browse.BrowseModeTreeInterceptor.__dict__["_quickNavScript"]
        self._resetCaptures()

    def _resetCaptures(self):
        """Start each case from the state a freshly loaded module would see."""
        self.bne.originalExecuteGesture = None
        self.pp.originalSpeechSpeechSpeak = None
        self.pp.originalSpeechCancel = None
        self.pp.originalProcessSpeechSymbols = None
        self.pp.original_processSpeechSymbol = None
        self.pp.original_getIndentationSpeech = None
        self.pp.original_getSelectionMessageSpeech = None
        self.frenzy.original_getTextInfoSpeech = None
        self.frenzy.original_sayAll_getTextInfoSpeech = None

    def terminateBrowserNav(self):
        self.bne.BrowserNavMixin.terminateBrowserNav(types.SimpleNamespace())

    def buildPlugin(self):
        """The real GlobalPlugin, built by its own __init__ against the fakes."""
        plugin = self.h.addon.GlobalPlugin()
        self.addCleanup(self._quietTerminate, plugin)
        return plugin

    def _quietTerminate(self, plugin):
        try:
            plugin.terminate()
        except Exception:
            pass


class SayAllObjectCase(CoexistenceCase):
    """``SayAllHandler.speechWithoutPausesInstance.speak`` has two writers."""

    def test_another_add_ons_say_all_patch_survives_our_restore(self):
        self.pp.injectMonkeyPatches()
        self.assertIs(self.say_all_instance.speak, self.pp.preSpeak)
        self.say_all_instance.speak = foreign_add_on
        self.pp.restoreMonkeyPatches()
        self.assertIs(
            self.say_all_instance.speak,
            foreign_add_on,
            "the restore wrote our original over another add-on's Say All wrapper",
        )

    def test_our_own_say_all_patch_is_still_removed(self):
        self.pp.injectMonkeyPatches()
        self.pp.restoreMonkeyPatches()
        self.assertIs(self.say_all_instance.speak, nvda_speak)

    def test_a_restore_with_nothing_installed_writes_nothing(self):
        before = getattr(self.say_all_instance, "speak", None)
        self.pp.originalSpeechSpeechSpeak = nvda_speak
        self.pp.restoreMonkeyPatches()
        self.assertIs(getattr(self.say_all_instance, "speak", None), before)


class AudioDuckingSpeakCase(CoexistenceCase):
    """The ducking fallback owns ``speech.speech.speak`` only while it is there."""

    def _fallBackToPatchingSpeak(self):
        """Make the extension point refuse, so frenzy patches ``speak`` instead."""

        class Refuses:
            def register(self, handler):
                raise RuntimeError("no pre_synthSpeak on this NVDA")

        self.speech.manager = types.SimpleNamespace(pre_synthSpeak=Refuses())

    def test_a_later_speak_patch_is_not_overwritten(self):
        self._fallBackToPatchingSpeak()
        self.frenzy.monkeyPatch()
        self.assertIs(self.speech.speech.speak, self.frenzy._tracking_speak)
        self.speech.speech.speak = foreign_add_on
        self.frenzy.monkeyUnpatch()
        self.assertIs(
            self.speech.speech.speak,
            foreign_add_on,
            "the ducking restore wrote our original over another add-on's wrapper",
        )

    def test_our_own_ducking_patch_is_still_removed(self):
        self._fallBackToPatchingSpeak()
        self.frenzy.monkeyPatch()
        self.frenzy.monkeyUnpatch()
        self.assertIs(self.speech.speech.speak, nvda_speak)


class InitBrowserNavCase(CoexistenceCase):
    """``initBrowserNav`` runs from a timer and must be safe to run twice."""

    def _nvdaOriginals(self):
        return {
            "caret": self.cursor.CursorManager._caretMovementScriptHelper,
            "speakTextInfo": self.speech.speakTextInfo,
            "selection": self.cursor.CursorManager._set_selection,
            "table": sys.modules["documentBase"].DocumentWithTableNavigation._tableMovementScriptHelper,
        }

    def test_a_second_run_keeps_nvdas_own_functions_captured(self):
        plugin = self.buildPlugin()
        nvda = self._nvdaOriginals()
        plugin.initBrowserNav()
        plugin.initBrowserNav()
        self.assertIs(self.bne.originalCaretMovementScriptHelper, nvda["caret"])
        self.assertIs(self.bne.originalSpeakTextInfo, nvda["speakTextInfo"])
        self.assertIs(self.bne.original_set_selection, nvda["selection"])
        self.assertIs(self.bne.originalTableScriptHelper, nvda["table"])

    def test_a_second_run_still_restores_every_function(self):
        plugin = self.buildPlugin()
        nvda = self._nvdaOriginals()
        plugin.initBrowserNav()
        plugin.initBrowserNav()
        plugin.terminateBrowserNav()
        self.assertIs(
            self.cursor.CursorManager._caretMovementScriptHelper,
            nvda["caret"],
            "a second initBrowserNav left our caret wrapper on NVDA for good",
        )
        self.assertIs(self.speech.speakTextInfo, nvda["speakTextInfo"])
        self.assertIs(self.cursor.CursorManager._set_selection, nvda["selection"])
        self.assertIs(
            sys.modules["documentBase"].DocumentWithTableNavigation._tableMovementScriptHelper,
            nvda["table"],
        )

    def test_a_failure_rolls_back_instead_of_leaving_half_a_patch(self):
        plugin = self.buildPlugin()
        nvda = self._nvdaOriginals()

        class Refuses:
            def __setattr__(self, name, value):
                raise RuntimeError("this NVDA moved the function")

        document_base = sys.modules["documentBase"]
        document_base.DocumentWithTableNavigation = Refuses()
        plugin.initBrowserNav()
        self.assertIs(
            self.cursor.CursorManager._caretMovementScriptHelper,
            nvda["caret"],
            "a failure halfway through left the earlier patches installed",
        )


class BrowseModeKeystrokeCase(CoexistenceCase):
    """The browse-mode scripts and keystrokes this add-on adds must come off."""

    def _snapshot(self):
        cls = self.browse.BrowseModeTreeInterceptor
        return (
            set(name for name in cls.__dict__ if name.startswith("script_")),
            dict(cls._BrowseModeTreeInterceptor__gestures),
        )

    def test_the_keystrokes_are_gone_after_terminate(self):
        plugin = self.buildPlugin()
        scripts_before, gestures_before = self._snapshot()
        plugin.initBrowserNav()
        scripts_added, gestures_added = self._snapshot()
        added_scripts = scripts_added - scripts_before
        added_gestures = {k: v for k, v in gestures_added.items() if k not in gestures_before}
        self.assertEqual(43, len(added_scripts), "the add-on added a different number of scripts")
        self.assertEqual(41, len(added_gestures), "the add-on added a different number of keystrokes")
        plugin.terminate()
        scripts_after, gestures_after = self._snapshot()
        self.assertEqual(
            scripts_before,
            scripts_after,
            "browse-mode scripts stayed on NVDA's class after the add-on was disabled",
        )
        self.assertEqual(
            gestures_before,
            gestures_after,
            "browse-mode keystrokes stayed bound after the add-on was disabled",
        )

    def test_a_keystroke_another_add_on_took_is_left_alone(self):
        plugin = self.buildPlugin()
        plugin.initBrowserNav()
        cls = self.browse.BrowseModeTreeInterceptor
        gestures = cls._BrowseModeTreeInterceptor__gestures
        gestures["kb:J"] = "someOtherAddOnScript"
        plugin.terminate()
        self.assertEqual(
            "someOtherAddOnScript",
            cls._BrowseModeTreeInterceptor__gestures.get("kb:J"),
            "the cleanup took back a keystroke another add-on had remapped",
        )

    def test_two_runs_do_not_stack_the_scripts(self):
        plugin = self.buildPlugin()
        scripts_before, _ = self._snapshot()
        plugin.initBrowserNav()
        first, _ = self._snapshot()
        plugin.initBrowserNav()
        second, _ = self._snapshot()
        self.assertEqual(first - scripts_before, second - scripts_before)
        plugin.terminate()
        after, _ = self._snapshot()
        self.assertEqual(scripts_before, after)


class QuickNavScriptCase(CoexistenceCase):
    """``_quickNavScript`` has two wrappers of ours and must end at NVDA's own."""

    def nvdaQuickNav(self):
        return self.nvda_quick_nav

    def current(self):
        return self.browse.BrowseModeTreeInterceptor.__dict__.get("_quickNavScript")

    def test_the_wrapper_is_gone_after_a_full_terminate(self):
        nvda = self.nvdaQuickNav()
        plugin = self.buildPlugin()
        plugin.initBrowserNav()
        self.assertIsNot(self.current(), nvda)
        plugin.terminate()
        self.assertIs(
            self.current(),
            nvda,
            "the add-on left its quick-nav wrapper on NVDA's browse mode",
        )

    def test_the_wrapper_is_gone_even_when_the_timer_never_fired(self):
        plugin = self.buildPlugin()
        nvda = self.nvdaQuickNav()
        plugin.terminate()
        self.assertIs(self.current(), nvda)

    def test_a_reload_does_not_stack_another_wrapper(self):
        nvda = self.nvdaQuickNav()
        for cycle in (1, 2, 3):
            self.h._purge_addon_modules()
            addon = self.h._import_addon()
            self.h.addon = addon
            self.h._wire()
            plugin = addon.GlobalPlugin()
            importlib.import_module("globalPlugins.audiothemes.browserNavEngine")
            plugin.initBrowserNav()
            plugin.terminate()
            self.assertIs(
                self.current(),
                nvda,
                "cycle %d left a wrapper on NVDA's browse mode" % cycle,
            )


class DuplicateHookCase(CoexistenceCase):
    """A second load must not register a second copy of the same hook."""

    class RecordingPoint:
        def __init__(self):
            self.handlers = []

        def register(self, handler):
            self.handlers.append(handler)

            class Token:
                def unregister(self_):
                    if handler in self.handlers:
                        self.handlers.remove(handler)

            return Token()

    def test_the_ducking_handler_is_registered_once(self):
        point = self.RecordingPoint()
        self.speech.manager = types.SimpleNamespace(pre_synthSpeak=point)
        for _ in range(3):
            self.frenzy.monkeyPatch()
        self.assertEqual(
            1,
            len(point.handlers),
            "each monkeyPatch registered another ducking handler on NVDA's speech",
        )

    def test_one_unpatch_unregisters_the_ducking_handler(self):
        point = self.RecordingPoint()
        self.speech.manager = types.SimpleNamespace(pre_synthSpeak=point)
        for _ in range(3):
            self.frenzy.monkeyPatch()
        self.frenzy.monkeyUnpatch()
        self.assertEqual(
            [],
            point.handlers,
            "a ducking handler stayed registered on NVDA's speech after unload",
        )

    @staticmethod
    def reloadHandlers(point):
        """The handlers registered to reload the rules, whatever module they came from."""
        return [h for h in point.handlers if getattr(h, "__name__", "") == "reloadRules"]

    def test_the_rules_reload_again_after_a_re_enable(self):
        point = sys.modules["config"].post_configProfileSwitch
        plugin = self.buildPlugin()
        self.assertEqual(1, len(self.reloadHandlers(point)))
        plugin.terminate()
        self.assertEqual(0, len(self.reloadHandlers(point)))
        self.h._purge_addon_modules()
        addon = self.h._import_addon()
        self.h.addon = addon
        self.h._wire()
        second = addon.GlobalPlugin()
        self.addCleanup(self._quietTerminate, second)
        self.assertEqual(
            1,
            len(self.reloadHandlers(point)),
            "after one disable and re-enable the rules no longer reload on a profile switch",
        )


class DiagnosticSilenceCase(CoexistenceCase):
    """A restore that fails has to reach the user's log, not just a debug one."""

    def warnings(self):
        return [
            text
            for level, text in sys.modules["logHandler"].log.messages
            if level in ("warning", "error")
        ]

    def test_a_failed_restore_is_reported_as_a_warning(self):
        patched = object()

        class Refuses:
            # The value is ours, so the restore gets as far as writing, and the
            # write is what fails - the shape of a function NVDA moved.
            something = patched

            def __setattr__(self, name, value):
                raise RuntimeError("NVDA moved this function")

        owner = Refuses()
        self.bne._restore_patch(owner, "something", original=object(), patched=patched)
        self.assertTrue(
            any("could not restore" in text for text in self.warnings()),
            "a failed restore was recorded at a level the user never sees: %r" % (self.warnings(),),
        )

    def test_a_failed_shutdown_step_is_reported(self):
        plugin = self.buildPlugin()

        class Explodes:
            def terminate(self):
                raise RuntimeError("the browserNav cleanup failed")

        plugin.quicknav_interceptor = Explodes()
        plugin.terminate()
        self.assertTrue(
            any("shutdown step failed" in text for text in self.warnings()),
            "a cleanup that failed during terminate left nothing in the log: %r"
            % (self.warnings(),),
        )

    def test_a_repeat_restore_is_not_reported_as_a_conflict(self):
        plugin = self.buildPlugin()
        plugin.initBrowserNav()
        plugin.terminateBrowserNav()
        plugin.terminateBrowserNav()
        self.assertFalse(
            [text for text in self.warnings() if "wrapped by another add-on" in text],
            "restoring twice was reported as another add-on's wrapper",
        )


class URLResolutionCase(CoexistenceCase):
    """One stance: this add-on reads the page address itself."""

    def utils(self):
        return importlib.import_module("globalPlugins.audiothemes.utils")

    def test_the_answer_follows_what_is_installed(self):
        utils = self.utils()
        api = sys.modules["api"]
        api.getCurrentURL = lambda: "https://example.invalid/"
        self.assertTrue(utils.isURLResolutionAvailable())
        # The fake ``api`` answers any attribute, so "nothing installed" has to
        # be stated: an attribute that is not callable is not URL detection.
        api.getCurrentURL = None
        self.assertFalse(
            utils.isURLResolutionAvailable(),
            "the check reported URL detection available with nothing installed",
        )

    def test_a_non_callable_is_not_url_detection(self):
        utils = self.utils()
        sys.modules["api"].getCurrentURL = "https://example.invalid/"
        self.assertFalse(utils.isURLResolutionAvailable())

    def test_no_message_tells_the_user_to_install_browsernav(self):
        for name in ("phoneticPunctuation.py", "phoneticPunctuationGui.py"):
            text = support.read_text("globalPlugins/audiothemes/" + name)
            self.assertFalse(
                "install the latest BrowserNav" in text,
                "%s still tells the user to install an add-on this one conflicts with" % name,
            )


class SpeechPatchNoticeCase(CoexistenceCase):
    """A foreign wrapper is chained and announced, never silently dropped."""

    def setUp(self):
        super().setUp()
        self.spoken = []
        self.ui = sys.modules["ui"]
        self.ui.message = lambda text, *a, **k: self.spoken.append(text)

    def foreignGetTextInfoSpeech(self):
        def wrapper(info, *args, **kwargs):
            yield "other-add-on"

        wrapper.__module__ = "globalPlugins.OtherAddon.speechEx"
        return wrapper

    def warnings(self):
        return [t for level, t in sys.modules["logHandler"].log.messages if level in ("warning", "error")]

    def test_a_foreign_wrapper_at_load_is_announced_once(self):
        self.speech.speech.getTextInfoSpeech = self.foreignGetTextInfoSpeech()
        self.frenzy.monkeyPatch()
        self.frenzy.monkeyPatch()
        named = [text for text in self.warnings() if "OtherAddon" in text]
        self.assertTrue(named, "the add-on that had already wrapped getTextInfoSpeech was not named")
        self.assertEqual(
            1, len(self.spoken), "the user was told more than once: %r" % (self.spoken,)
        )
        self.assertIn("OtherAddon", self.spoken[0])

    def test_the_foreign_wrapper_is_still_chained_not_dropped(self):
        foreign = self.foreignGetTextInfoSpeech()
        self.speech.speech.getTextInfoSpeech = foreign
        self.frenzy.monkeyPatch()
        self.assertIs(self.speech.speech.getTextInfoSpeech, self.frenzy.new_getTextInfoSpeech)
        self.assertIs(self.frenzy.original_getTextInfoSpeech, foreign)

    def test_a_wrapper_put_on_top_later_is_announced(self):
        self.frenzy.monkeyPatch()
        self.speech.speech.getTextInfoSpeech = self.foreignGetTextInfoSpeech()
        self.frenzy.notice_if_wrapped_on_top()
        self.assertTrue(
            [text for text in self.warnings() if "OtherAddon" in text],
            "a wrapper put over ours later in the session was not reported",
        )
        self.assertEqual(1, len(self.spoken))
        self.frenzy.notice_if_wrapped_on_top()
        self.assertEqual(1, len(self.spoken), "the same finding was spoken twice")

    def test_nothing_is_said_when_the_function_is_nvdas_own(self):
        self.frenzy.monkeyPatch()
        self.assertEqual([], self.spoken)
        self.assertFalse([t for t in self.warnings() if "wrapped by" in t])


class OurOwnHookOnTopCase(SpeechPatchNoticeCase):
    """Our own speech hook is not "another add-on", and a finding is logged once.

    In the real boot order frenzy.monkeyPatch() runs first and the plugin's
    deferred configure() then puts its own hook over getPropertiesSpeech, so the
    attribute the health check reads is a method of this package.  A user's log
    carried "wrapped by another add-on" for it on every five-second health
    check, for the whole session, about an add-on that was never there.
    """

    def setUp(self):
        super().setUp()
        self.frenzy._announced.clear()
        self.frenzy._reported_on_top.clear()

    def ownHook(self):
        class Handler:
            def hook(self, *args, **kwargs):
                return []

        Handler.hook.__module__ = "globalPlugins.audiothemes.handler"
        return Handler().hook

    def test_our_own_hook_on_top_is_not_another_add_on(self):
        self.frenzy.monkeyPatch()
        self.speech.speech.getPropertiesSpeech = self.ownHook()
        for _check in range(5):
            self.frenzy.notice_if_wrapped_on_top()
        self.assertEqual([], self.spoken, "our own hook was announced as another add-on")
        self.assertFalse(
            [text for text in self.warnings() if "wrapped by" in text],
            "our own hook filled the log with a wrapper warning",
        )

    def test_the_plugins_own_speech_hook_is_recognised(self):
        # The real class, not a stand-in: this is the method configure() puts
        # over speech.speech.getPropertiesSpeech in the real boot order.
        handler = importlib.import_module("globalPlugins.audiothemes.handler")
        hook = handler.AudioThemesHandler._hook_getSpeechTextForProperties
        self.assertEqual("globalPlugins.audiothemes.handler", hook.__module__)
        self.assertTrue(self.frenzy._is_ours(hook))
        self.assertEqual("", self.frenzy._foreign_add_on(hook))

    def test_a_foreign_wrapper_that_stays_is_logged_once(self):
        self.frenzy.monkeyPatch()
        self.speech.speech.getTextInfoSpeech = self.foreignGetTextInfoSpeech()
        for _check in range(5):
            self.frenzy.notice_if_wrapped_on_top()
        # One finding writes the function-level line once and speaks once; the
        # point is that five health checks do not multiply either.
        named = [text for text in self.warnings() if "was wrapped by OtherAddon" in text]
        self.assertEqual(
            1,
            len(named),
            "the health check logged the same wrapper on every tick: %r" % (named,),
        )
        self.assertEqual(1, len(self.spoken), "the user was told more than once")


if __name__ == "__main__":
    unittest.main()


class TestOurOwnWrapperIsNotAnotherAddOn(unittest.TestCase):
    """The add-on must never report itself as a competing add-on.

    A report from a real machine carried both lines: "getPropertiesSpeech was
    already wrapped by audiothemes" and "Another add-on works on the same speech
    functions as Advanced Audio Themes: audiothemes".  This package *is*
    globalPlugins.audiothemes.
    """

    def setUp(self):
        import importlib
        import nvda_runtime as rt

        self.h = rt.harness(build_plugin=False)
        self.h.__enter__()
        self.addCleanup(self.h.__exit__, None, None, None)
        self.frenzy = importlib.import_module("globalPlugins.audiothemes.frenzy")

    def wrapper_from(self, module):
        def wrapped():
            return None

        wrapped.__module__ = module
        return wrapped

    def test_a_module_of_this_package_is_not_a_foreign_add_on(self):
        for module in (
            "globalPlugins.audiothemes.frenzy",
            "globalPlugins.audiothemes.unspoken",
            "globalPlugins.audiothemes.browserNavEngine.quickJump",
        ):
            self.assertEqual("", self.frenzy._foreign_add_on(self.wrapper_from(module)), module)

    def test_another_add_on_is_still_named(self):
        self.assertEqual(
            "instantTranslate", self.frenzy._foreign_add_on(self.wrapper_from("globalPlugins.instantTranslate.something"))
        )
        self.assertEqual(
            "audio_themes_NG", self.frenzy._foreign_add_on(self.wrapper_from("globalPlugins.audio_themes_NG"))
        )

    def test_a_module_that_merely_mentions_our_name_is_still_foreign(self):
        # A different add-on with "audiothemes" further down its path is not us.
        self.assertEqual(
            "something", self.frenzy._foreign_add_on(self.wrapper_from("globalPlugins.something.audiothemes"))
        )

    def test_a_builtin_or_nvda_module_is_never_named(self):
        self.assertEqual("", self.frenzy._foreign_add_on(self.wrapper_from("speech.speech")))
        self.assertEqual("", self.frenzy._foreign_add_on(self.wrapper_from("builtins")))
