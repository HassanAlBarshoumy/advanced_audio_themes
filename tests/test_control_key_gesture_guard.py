# -*- coding: UTF-8 -*-
"""Both ``fromName`` guards must survive NVDA's new error type.

Two places ask ``KeyboardInputGesture.fromName`` for a gesture and fall back when
the name cannot be resolved:

* ``browserNavEngine.getControlKeyGesture`` builds Ctrl+C, Ctrl+V and Ctrl+A and
  falls back to an explicit virtual key code when the current keyboard layout
  cannot resolve the letter.
* ``navLayer.NavLayer._sendNormalKey`` forwards a key pressed inside the
  navigation layer and falls back to an error tone.

Up to NVDA 2026.3 an unknown key name raised a ``LookupError`` (a ``KeyError``
from ``vkCodes.byName``), so ``except LookupError`` protected both fallbacks.

NVDA 2027.1 changed ``KeyboardInputGesture.fromName``: it now raises
``ValueError`` for an unknown key name, for more than one non modifier key and
for an empty name (user_docs/en/changes.md on the 2027.1 branch, "API Breaking
Changes"). A guard that only catches ``LookupError`` no longer protects the
fallback it exists for, so both sites catch both types.

Each site is exercised on its own below, with the other site's fake asserted
untouched, so neither guard can pass because the other one works.
"""

import __future__
import ast
import unittest

import support

BROWSER_NAV = "globalPlugins/audiothemes/browserNavEngine/__init__.py"
NAV_LAYER = "globalPlugins/audiothemes/navLayer.py"
VK_CONTROL = 0x11
# What the navigation layer plays when it cannot forward a key.
ERROR_TONE = (300, 100)


def load_method(relative, method_name, extra_globals):
    """Execute one class method of a module as a plain function.

    ``support.load_parts`` only takes module-level definitions, and importing
    ``navLayer`` for real would drag in ``wx`` and the whole NVDA surface.
    """
    path = support.ROOT / relative
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        for child in node.body:
            if isinstance(child, ast.FunctionDef) and child.name == method_name:
                module = ast.Module(body=[child], type_ignores=[])
                ast.fix_missing_locations(module)
                namespace = {
                    "__file__": str(path),
                    "__name__": "_extracted_%s" % path.stem,
                    "__builtins__": __builtins__,
                }
                namespace.update(extra_globals)
                exec(
                    compile(
                        module,
                        str(path),
                        "exec",
                        flags=__future__.annotations.compiler_flag,
                        dont_inherit=True,
                    ),
                    namespace,
                )
                return namespace[method_name]
    raise AssertionError("%s: could not find %s" % (relative, method_name))


def make_fake_gesture(state):
    """A ``KeyboardInputGesture`` stand-in that reports to ``state``."""

    class FakeGesture:
        def __init__(self, modifiers=None, vkCode=None, scanCode=None, isExtended=None):
            self.modifiers = modifiers
            self.vkCode = vkCode
            self.scanCode = scanCode
            self.isExtended = isExtended

        @classmethod
        def fromName(cls, name):
            """Return a gesture, or raise the error the test asked for."""
            state["requested"].append(name)
            if state["error"] is not None:
                raise state["error"]
            # ``vkCode`` carries the requested name here, which is how the test
            # tells fromName's own result from the fallback.
            return cls(modifiers=set(), vkCode=name, scanCode=0, isExtended=False)

    return FakeGesture


class TestControlKeyGestureGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Each site gets its own fake bound to its own state, so a call at one
        # site can never make the other site's assertions pass.
        gesture_state = {"error": None, "requested": []}
        browserNavHandler = type(
            "keyboardHandler", (), {"KeyboardInputGesture": make_fake_gesture(gesture_state)}
        )
        winUser = type("winUser", (), {"VK_CONTROL": VK_CONTROL})
        namespace = support.load_parts(
            BROWSER_NAV,
            functions=("getControlKeyGesture",),
            extra_globals={"keyboardHandler": browserNavHandler, "winUser": winUser},
        )
        cls.getControlKeyGesture = staticmethod(namespace["getControlKeyGesture"])
        cls.gesture_state = gesture_state

        # The navigation layer keeps its own copy of the same guard.
        nav_state = {"error": None, "requested": [], "tones": []}
        navLayerHandler = type(
            "keyboardHandler", (), {"KeyboardInputGesture": make_fake_gesture(nav_state)}
        )
        cls.sendNormalKey = staticmethod(
            load_method(
                NAV_LAYER,
                "_sendNormalKey",
                extra_globals={"keyboardHandler": navLayerHandler},
            )
        )
        cls.nav_state = nav_state

    def setUp(self):
        self._reset()

    def _reset(self):
        """Clear both sites' records, so each subtest starts from nothing."""
        self.gesture_state["error"] = None
        self.gesture_state["requested"] = []
        self.nav_state["error"] = None
        self.nav_state["requested"] = []
        self.nav_state["tones"] = []

    def test_a_control_letter_gesture_is_built_either_way(self):
        """A resolvable name comes back untouched; an unknown one falls back.

        Both call sites are exercised, each on its own and for both error types.
        """
        gesture = self.getControlKeyGesture("c", 67)
        self.assertEqual(["Control+c"], self.gesture_state["requested"])
        # fromName's own gesture, not the fallback: vkCode still holds the name.
        self.assertEqual("Control+c", gesture.vkCode)

        # 2026.3 and earlier raised a LookupError, 2027.1 raises a ValueError.
        for error in (KeyError("unknownkey"), ValueError("Unknown key name: 'c'")):
            label = type(error).__name__

            with self.subTest(site="browserNavEngine.getControlKeyGesture", error=label):
                self._reset()
                self.gesture_state["error"] = error
                gesture = self.getControlKeyGesture("c", 67)
                self.assertEqual(["Control+c"], self.gesture_state["requested"])
                self.assertEqual({(VK_CONTROL, False)}, gesture.modifiers)
                self.assertEqual(67, gesture.vkCode)
                self.assertEqual(0, gesture.scanCode)
                self.assertFalse(gesture.isExtended)
                # The other call site was not involved.
                self.assertEqual([], self.nav_state["requested"])
                self.assertEqual([], self.nav_state["tones"])

            with self.subTest(site="navLayer.NavLayer._sendNormalKey", error=label):
                self._reset()
                layer = FakeLayer(self.nav_state)
                self.nav_state["error"] = error
                self.sendNormalKey(layer, "unknownkey")
                self.assertEqual(["unknownkey"], self.nav_state["requested"])
                self.assertEqual([ERROR_TONE], self.nav_state["tones"])
                # It returned before leaving the navigation layer.
                self.assertTrue(layer.navLayerActive)
                # The other call site was not involved.
                self.assertEqual([], self.gesture_state["requested"])


class FakeLayer:
    """The only parts of ``NavLayer`` that ``_sendNormalKey`` touches."""

    def __init__(self, state):
        self.state = state
        self.navLayerActive = True

    def _playNavTone(self, frequency, length):
        self.state["tones"].append((frequency, length))


if __name__ == "__main__":
    unittest.main()
