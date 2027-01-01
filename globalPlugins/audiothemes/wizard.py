# coding: utf-8

# This file is covered by the GNU General Public License.

"""The first-time setup guide of Advanced Audio Themes.

The add-on has a long list of options and, until now, no guidance: a user who
installed it got every sound it makes and no way to learn that it can be
calmer. This module is the spoken guide that opens once, on the first start
after installation, and lets the user pick one of three prepared levels or
choose the six main groups himself.

Four properties are deliberate and every one of them is pinned by the tests:

1. It is spoken and the keyboard is enough. Each step says its title, its
   choices, the current choice and how to move on, both with ``ui.message``
   and through controls a screen reader reads. Tab, the arrow keys, Enter and
   Escape drive the whole guide; nothing needs a mouse or the visual layout.
2. Escape closes it at any point and changes nothing.
3. Nothing is written before the user confirms. The choices live in
   ``SetupWizard``, a plain object with no wx and no configuration access;
   only ``apply()`` writes, and the dialog calls it when the user presses Done.
4. It never opens on its own again. ``show_first_run_wizard`` stores the flag
   before the dialog is built, so a user who closes it with Escape does not
   see it again; the settings panel has a button that opens it again.

The levels are numbers taken from the add-on's own configuration keys, never
labels without content: see ``LEVELS`` below, and the test that holds every
key and value against ``audiothemes_config_defaults``.
"""

from __future__ import annotations

from typing import Any

import config
import ui
import wx

import addonHandler
from logHandler import log

try:
    addonHandler.initTranslation()
except AttributeError:
    log.debug("AudioThemes: swallowed AttributeError in the setup wizard")

from .handler import (
    audiothemes_config_defaults,
    audiotheme_changed,
    conf_bool,
    conf_int,
    conf_str,
    spec_default_value,
)


# The configuration key that remembers the guide has already opened once. It
# lives in the base configuration, not in a profile: a profile switch must not
# bring the guide back, and a profile the user deletes must not forget it.
SHOWN_KEY = "wizard_shown"

# Keys the add-on writes by itself on any start, so they say nothing about
# whether the user has used it before. Everything else in the section was put
# there by a user, and a user who already has settings must not be shown a
# first-time guide.
SELF_WRITTEN_KEYS = frozenset(
    (
        "config_version",
        "migrated_to_named_files",
        "default_theme_deleted",
        "typing_sound_source",
        SHOWN_KEY,
    )
)

# The value of ``SetupWizard.level`` that means "the user picks the groups".
CUSTOM_ID = "custom"

# The four choices of the level step, in the order they are offered.
LEVEL_IDS = ("calm", "balanced", "full", CUSTOM_ID)

#: The prepared levels, as real configuration keys and real values.
#:
#: "calm" is built to be the quietest usable setup: half the shipped volume,
#: no arrow or mouse navigation sounds, no caret sounds, no typing sounds, no
#: system or clipboard alerts, no save sound and no 3D, with audio ducking on
#: so the add-on steps back whenever NVDA speaks. "balanced" is the add-on's
#: own shipped configuration, so choosing it changes nothing at all. "full"
#: turns on every sound the add-on can make, including role sounds inside
#: documents, typing sounds everywhere, the system status monitor and 3D.
#:
#: The emoji feature is deliberately in no level: switching it on downloads
#: the CLDR data and writes a cache, which is a decision for the settings
#: dialog, not something a level should do behind the user's back.
LEVELS = {
    "calm": {
        "label": _("Calm"),
        "description": _(
            "The quietest level: half the volume, no arrow or mouse sounds, "
            "no typing or alert sounds, and no 3D."
        ),
        "values": {
            "volume": 10,
            "speak_roles": False,
            "speak_states": False,
            "use_in_say_all": False,
            "document_role_sounds": False,
            "arrow_nav_sounds": False,
            "mouse_sounds_enabled": False,
            "caret_nav_sounds": "off",
            "universal_fl_enabled": False,
            "typing_sounds": False,
            "sys_status_enabled": False,
            "clipboard_enabled": False,
            "save_sound_enabled": False,
            "audio3d": False,
            "audio_ducking_enabled": True,
            "beacon_gesture": "none",
        },
    },
    "balanced": {
        "label": _("Balanced"),
        "description": _(
            "The add-on's own defaults: role sounds, arrow and mouse sounds, "
            "clipboard and save sounds, and no 3D."
        ),
        "values": {
            "volume": 20,
            "speak_roles": True,
            "speak_states": True,
            "use_in_say_all": True,
            "document_role_sounds": False,
            "arrow_nav_sounds": True,
            "mouse_sounds_enabled": True,
            "caret_nav_sounds": "off",
            "universal_fl_enabled": True,
            "typing_sounds": False,
            "typing_sounds_edit_only": True,
            "typing_sounds_spatial": False,
            "typing_sounds_spatial_smart": False,
            "sys_status_enabled": False,
            "clipboard_enabled": True,
            "save_sound_enabled": True,
            "audio3d": False,
            "audio_ducking_enabled": False,
            "beacon_gesture": "nvda+alt+b",
        },
    },
    "full": {
        "label": _("Full"),
        "description": _(
            "Everything on: role sounds inside documents, typing sounds "
            "everywhere, system alerts, and 3D audio."
        ),
        "values": {
            "volume": 20,
            "speak_roles": True,
            "speak_states": True,
            "use_in_say_all": True,
            "document_role_sounds": True,
            "arrow_nav_sounds": True,
            "mouse_sounds_enabled": True,
            "caret_nav_sounds": "field_line",
            "universal_fl_enabled": True,
            "typing_sounds": True,
            "typing_sounds_edit_only": False,
            "typing_sounds_spatial": True,
            "typing_sounds_spatial_smart": True,
            "sys_status_enabled": True,
            "clipboard_enabled": True,
            "save_sound_enabled": True,
            "audio3d": True,
            "audio_ducking_enabled": False,
            "beacon_gesture": "nvda+alt+b",
        },
    },
    CUSTOM_ID: {
        "label": _("Custom"),
        "description": _("Choose the six main groups yourself, one group at a time."),
        "values": {},
    },
}


#: How one configuration value is read back for the confirmation screen.
VALUE_LABELS = {
    "caret_nav_sounds": {
        "off": _("off"),
        "field": _("per field"),
        "field_line": _("per field and line"),
    },
    "beacon_gesture": {
        "none": _("no shortcut"),
        "nvda+alt+b": "NVDA+Alt+B",
        "nvda+shift+b": "NVDA+Shift+B",
    },
}

#: The name of every key a level or a group can change, as the user reads it.
SETTING_LABELS = {
    "volume": _("Volume"),
    "speak_roles": _("Speak role names"),
    "speak_states": _("Speak states"),
    "use_in_say_all": _("Role sounds during say all"),
    "document_role_sounds": _("Role sounds inside documents"),
    "arrow_nav_sounds": _("Arrow navigation sounds"),
    "mouse_sounds_enabled": _("Mouse hover sounds"),
    "caret_nav_sounds": _("Caret sounds in text fields"),
    "universal_fl_enabled": _("First and last item sounds"),
    "typing_sounds": _("Typing sounds"),
    "typing_sounds_edit_only": _("Typing sounds in edit boxes only"),
    "typing_sounds_spatial": _("Spatial typing sounds"),
    "typing_sounds_spatial_smart": _("Smart spatial typing"),
    "sys_status_enabled": _("System status sounds"),
    "clipboard_enabled": _("Clipboard announcements"),
    "save_sound_enabled": _("Save sound"),
    "audio3d": _("3D audio"),
    "audio_ducking_enabled": _("Audio ducking"),
    "beacon_gesture": _("Beacon shortcut"),
}

#: The six groups the custom path asks about, and nothing else.
GROUPS = (
    {
        "id": "roles",
        "label": _("Role sounds"),
        "options": (
            {
                "label": _("Outside documents only"),
                "values": {"speak_roles": True, "document_role_sounds": False},
            },
            {
                "label": _("Inside documents too"),
                "values": {"speak_roles": True, "document_role_sounds": True},
            },
            {
                "label": _("Without the spoken role names"),
                "values": {"speak_roles": False, "document_role_sounds": False},
            },
        ),
    },
    {
        "id": "typing",
        "label": _("Typing sounds"),
        "options": (
            {"label": _("Off"), "values": {"typing_sounds": False}},
            {
                "label": _("In edit boxes only"),
                "values": {"typing_sounds": True, "typing_sounds_edit_only": True},
            },
            {
                "label": _("Everywhere"),
                "values": {"typing_sounds": True, "typing_sounds_edit_only": False},
            },
        ),
    },
    {
        "id": "navigation",
        "label": _("Navigation sounds"),
        "options": (
            {
                "label": _("Off"),
                "values": {
                    "arrow_nav_sounds": False,
                    "mouse_sounds_enabled": False,
                    "caret_nav_sounds": "off",
                    "universal_fl_enabled": False,
                },
            },
            {
                "label": _("Standard"),
                "values": {
                    "arrow_nav_sounds": True,
                    "mouse_sounds_enabled": True,
                    "caret_nav_sounds": "off",
                    "universal_fl_enabled": True,
                },
            },
            {
                "label": _("Everything"),
                "values": {
                    "arrow_nav_sounds": True,
                    "mouse_sounds_enabled": True,
                    "caret_nav_sounds": "field_line",
                    "universal_fl_enabled": True,
                },
            },
        ),
    },
    {
        "id": "alerts",
        "label": _("Audible alerts"),
        "options": (
            {
                "label": _("Off"),
                "values": {
                    "sys_status_enabled": False,
                    "clipboard_enabled": False,
                    "save_sound_enabled": False,
                },
            },
            {
                "label": _("Clipboard and save only"),
                "values": {
                    "sys_status_enabled": False,
                    "clipboard_enabled": True,
                    "save_sound_enabled": True,
                },
            },
            {
                "label": _("Everything"),
                "values": {
                    "sys_status_enabled": True,
                    "clipboard_enabled": True,
                    "save_sound_enabled": True,
                },
            },
        ),
    },
    {
        "id": "beacon",
        "label": _("Beacon and sonar"),
        "options": (
            {"label": _("No shortcut"), "values": {"beacon_gesture": "none"}},
            {"label": "NVDA+Alt+B", "values": {"beacon_gesture": "nvda+alt+b"}},
            {"label": "NVDA+Shift+B", "values": {"beacon_gesture": "nvda+shift+b"}},
        ),
    },
    {
        "id": "spatial",
        "label": _("3D effects"),
        "options": (
            {
                "label": _("Off"),
                "values": {
                    "audio3d": False,
                    "typing_sounds_spatial": False,
                    "typing_sounds_spatial_smart": False,
                },
            },
            {
                "label": _("3D sound"),
                "values": {
                    "audio3d": True,
                    "typing_sounds_spatial": False,
                    "typing_sounds_spatial_smart": False,
                },
            },
            {
                "label": _("3D with spatial typing"),
                "values": {
                    "audio3d": True,
                    "typing_sounds_spatial": True,
                    "typing_sounds_spatial_smart": True,
                },
            },
        ),
    },
)


def spec_kind(key: str) -> str:
    """The declared type of one configuration key ("boolean", "integer", ...)."""
    spec = audiothemes_config_defaults.get(key, "")
    return spec.split("(", 1)[0].strip().lower()


def value_label(key: str, value: Any) -> str:
    """How one configuration value is said out loud."""
    if isinstance(value, bool):
        return _("on") if value else _("off")
    named = VALUE_LABELS.get(key, {}).get(str(value))
    if named is not None:
        return named
    return str(value)


def _section(conf: Any = None) -> Any:
    """The add-on's configuration section, or an empty mapping."""
    if conf is not None:
        return conf
    try:
        return config.conf["audiothemes"]
    except Exception:
        log.debug("AudioThemes: the setup guide found no configuration section", exc_info=True)
        return {}


class SetupWizard:
    """The guide's state: which step, what is chosen, what would change.

    No wx and no writes. The dialog asks this object for the text of a step and
    for the choices of that step; ``apply()`` is the only method that touches
    the configuration, and only the dialog calls it, when the user presses Done.
    """

    def __init__(self, conf: Any = None) -> None:
        self._conf = conf
        self._index = 0
        self.level: Any = None
        self.custom: dict = {}

    # -- the configuration -------------------------------------------------
    def section(self) -> Any:
        return _section(self._conf)

    def current(self, key: str) -> Any:
        """The value one key has now, read the way the add-on reads it.

        A key that is not in nvda.ini yet reads as the default its spec
        declares, not as False: "Balanced" is the shipped configuration, and a
        key that was never stored must not look like a change to it.
        """
        section = self.section()
        default = spec_default_value(audiothemes_config_defaults.get(key), None)
        kind = spec_kind(key)
        if kind == "boolean":
            return conf_bool(section, key, bool(default))
        if kind == "integer":
            return conf_int(section, key, int(default) if default is not None else 0)
        return conf_str(section, key, str(default) if default is not None else "")

    # -- the steps ---------------------------------------------------------
    def steps(self) -> tuple:
        steps = ["welcome", "level"]
        if self.level == CUSTOM_ID:
            steps.extend("custom:" + group["id"] for group in GROUPS)
        steps.extend(("confirm", "done"))
        return tuple(steps)

    @property
    def index(self) -> int:
        return min(self._index, len(self.steps()) - 1)

    def current_step(self) -> str:
        return self.steps()[self.index]

    def advance(self) -> bool:
        """Move one step on. False when the guide is already at its last step."""
        if self.index >= len(self.steps()) - 1:
            return False
        self._index = self.index + 1
        return True

    def go_back(self) -> bool:
        """Move one step back. False on the first step."""
        if self.index <= 0:
            return False
        self._index = self.index - 1
        return True

    def jump_to_end(self) -> None:
        self._index = len(self.steps()) - 1

    def _group(self) -> Any:
        """The group the current step asks about, or None."""
        step = self.current_step()
        if not step.startswith("custom:"):
            return None
        wanted = step.split(":", 1)[1]
        for group in GROUPS:
            if group["id"] == wanted:
                return group
        return None

    # -- the choices -------------------------------------------------------
    def options(self) -> tuple:
        """The labels of the current step's choices, in order."""
        step = self.current_step()
        if step == "level":
            return tuple(LEVELS[level]["label"] for level in LEVEL_IDS)
        group = self._group()
        if group is not None:
            return tuple(option["label"] for option in group["options"])
        return ()

    def selected(self) -> int:
        """The index of the choice that is current now, or -1 for none."""
        step = self.current_step()
        if step == "level":
            if self.level in LEVEL_IDS:
                return LEVEL_IDS.index(self.level)
            return -1
        group = self._group()
        if group is not None:
            return self.custom.get(group["id"], 0)
        return -1

    def choose(self, index: int) -> None:
        """Record the user's choice on the current step. Writes nothing."""
        step = self.current_step()
        if step == "level":
            if 0 <= index < len(LEVEL_IDS):
                self.level = LEVEL_IDS[index]
                self.custom = self._initial_custom()
            return
        group = self._group()
        if group is not None and 0 <= index < len(group["options"]):
            self.custom[group["id"]] = index

    def _initial_custom(self) -> dict:
        """The choice in every group that matches the configuration as it is."""
        chosen = {}
        for group in GROUPS:
            chosen[group["id"]] = 0
            for index, option in enumerate(group["options"]):
                if all(self.current(key) == value for key, value in option["values"].items()):
                    chosen[group["id"]] = index
                    break
        return chosen

    def _chosen(self) -> dict:
        """{key: value} for what the current choice would write."""
        if self.level in LEVELS and self.level != CUSTOM_ID:
            return dict(LEVELS[self.level]["values"])
        if self.level == CUSTOM_ID:
            values = {}
            for group in GROUPS:
                index = self.custom.get(group["id"], 0)
                options = group["options"]
                if 0 <= index < len(options):
                    values.update(options[index]["values"])
            return values
        return {}

    def pending(self) -> tuple:
        """(key, old value, new value) for every key the choice would change."""
        changes = []
        for key, new in self._chosen().items():
            old = self.current(key)
            if old != new:
                changes.append((key, old, new))
        return tuple(changes)

    def apply(self) -> tuple:
        """Write the chosen values into the configuration.

        This is the only write in the module and it never saves: the caller
        decides when the configuration goes to disk. Returns the keys it set.
        """
        changed = []
        section = self.section()
        for key, _old, new in self.pending():
            try:
                section[key] = new
            except Exception:
                log.debug("AudioThemes: the setup guide could not set %s", key, exc_info=True)
                continue
            changed.append(key)
        return tuple(changed)

    # -- what the user hears -----------------------------------------------
    def step_title(self) -> str:
        step = self.current_step()
        if step == "welcome":
            return _("Welcome")
        if step == "level":
            return _("How much sound do you want")
        if step == "confirm":
            return _("Confirm the change")
        if step == "done":
            return _("Done")
        group = self._group()
        return group["label"] if group is not None else _("Custom")

    def choice_text(self) -> str:
        """The current choice said on its own, with what it means."""
        step = self.current_step()
        index = self.selected()
        if step == "level":
            if self.level not in LEVELS:
                return _("Nothing chosen yet")
            entry = LEVELS[self.level]
            return "%s. %s" % (entry["label"], entry["description"])
        group = self._group()
        if group is not None and 0 <= index < len(group["options"]):
            return group["options"][index]["label"]
        return ""

    def changes_text(self) -> str:
        """Exactly what the guide would change, one line per setting."""
        changes = self.pending()
        if not changes:
            return _("Nothing will change: the add-on is already set this way.")
        lines = [_("These settings will change:")]
        for key, old, new in changes:
            lines.append(
                _("{setting}: from {old} to {new}").format(
                    setting=SETTING_LABELS.get(key, key),
                    old=value_label(key, old),
                    new=value_label(key, new),
                )
            )
        return "\n".join(lines)

    def step_body(self) -> str:
        step = self.current_step()
        if step == "welcome":
            return "\n".join(
                (
                    _(
                        "This guide sets up Advanced Audio Themes in a few steps. "
                        "Every step is spoken, and the keyboard is enough: Tab moves "
                        "between the choices, the arrow keys pick one, and Enter goes on."
                    ),
                    _("Press Escape at any time to close the guide without changing any setting."),
                )
            )
        if step == "level":
            return "\n".join(
                (
                    _("Choose a level. Use the arrow keys to hear each level, then press Enter to accept it."),
                    self._options_text(),
                    self._current_text(),
                )
            )
        if step == "confirm":
            return "\n".join(
                (
                    _("Nothing is saved until you press Done."),
                    self.changes_text(),
                    _("Press Done to save, Back to change something, or Escape to close without changing any setting."),
                )
            )
        if step == "done":
            return "\n".join(
                (
                    _(
                        "Setup is complete, and the add-on now uses the level you chose. "
                        "You can change any option later in NVDA's settings, Advanced Audio Themes."
                    ),
                    _(
                        "This guide will not open on its own again. To open it again, press the "
                        "button Run the voice guide on the Basic tab of those settings."
                    ),
                )
            )
        group = self._group()
        if group is None:
            return ""
        number = [entry["id"] for entry in GROUPS].index(group["id"]) + 1
        return "\n".join(
            (
                _("Group {number} of {total}: {name}.").format(
                    number=number, total=len(GROUPS), name=group["label"]
                ),
                _("Use the arrow keys to hear the choices, then press Enter to go on."),
                self._options_text(),
                self._current_text(),
            )
        )

    def _options_text(self) -> str:
        return "\n".join(self.options())

    def _current_text(self) -> str:
        choice = self.choice_text()
        if not choice:
            return _("Nothing chosen yet")
        return _("Current: {choice}").format(choice=choice)

    def step_text(self) -> str:
        """The whole step as one spoken string."""
        header = _("Step {number} of {total}: {title}").format(
            number=self.index + 1, total=len(self.steps()), title=self.step_title()
        )
        return "\n".join((header, self.step_body()))


class SetupWizardDialog(wx.Dialog):
    """The guide's window: one step at a time, spoken, keyboard only.

    Every control carries a name, the step's text is spoken as it appears, and
    Escape closes the window from any step without writing anything.
    """

    def __init__(self, parent: Any = None, wizard: Any = None) -> None:
        super().__init__(parent, title=_("First-time setup guide"))
        self.wizard = wizard if wizard is not None else SetupWizard()
        #: None while the guide is open, "cancel" or "done" once it closed.
        self.outcome: Any = None
        #: True only after the user pressed Done and the values were written.
        self.saved = False

        # Translators: the heading of one step of the first-time setup guide
        self.heading = wx.StaticText(self, -1, "", name=_("Step title"))
        # Translators: the text of one step of the first-time setup guide
        self.body = wx.StaticText(self, -1, "", name=_("Step text"))
        # Translators: the name of the control that holds the choices of a step
        self.choices = wx.RadioBox(
            self,
            -1,
            label=_("Choices"),
            choices=[_("No choice on this step")],
            majorDimension=1,
            style=wx.RA_SPECIFY_ROWS,
            name=_("Choices"),
        )
        self.backButton = wx.Button(self, -1, _("&Back"), name=_("Back"))
        self.nextButton = wx.Button(self, -1, _("&Next"), name=_("Next"))
        self.doneButton = wx.Button(self, -1, _("&Done"), name=_("Done"))
        self.cancelButton = wx.Button(self, wx.ID_CANCEL, _("&Cancel"), name=_("Cancel"))

        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.heading, 0, wx.ALL, 10)
        sizer.Add(self.body, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        sizer.Add(self.choices, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        buttons.Add(self.backButton, 0, wx.ALL, 5)
        buttons.Add(self.nextButton, 0, wx.ALL, 5)
        buttons.Add(self.doneButton, 0, wx.ALL, 5)
        buttons.Add(self.cancelButton, 0, wx.ALL, 5)
        sizer.Add(buttons, 0, wx.ALIGN_CENTER | wx.ALL, 5)
        self.SetSizerAndFit(sizer)

        self.Bind(wx.EVT_BUTTON, self.onBack, self.backButton)
        self.Bind(wx.EVT_BUTTON, self.onNext, self.nextButton)
        self.Bind(wx.EVT_BUTTON, self.onDone, self.doneButton)
        self.Bind(wx.EVT_BUTTON, self.onCancel, self.cancelButton)
        self.Bind(wx.EVT_RADIOBOX, self.onChoice, self.choices)
        self.Bind(wx.EVT_CHAR_HOOK, self.onCharHook)
        self.render()

    # -- drawing and speaking ---------------------------------------------
    def render(self) -> None:
        """Show the current step, then say it."""
        step = self.wizard.current_step()
        self.heading.SetLabel(self.wizard.step_title())
        self.body.SetLabel(self.wizard.step_body())
        options = self.wizard.options()
        if options:
            self.choices.Set(list(options))
            selected = self.wizard.selected()
            if selected >= 0:
                self.choices.SetSelection(selected)
        self.choices.Show(bool(options))
        self.choices.Enable(bool(options))
        self.backButton.Show(step != "welcome")
        self.nextButton.Show(step not in ("confirm", "done"))
        self.doneButton.Show(step in ("confirm", "done"))
        self.speak()
        try:
            self.Layout()
        except Exception:
            log.debug("AudioThemes: the setup guide could not lay out its step", exc_info=True)
        try:
            if options:
                self.choices.SetFocus()
            else:
                self.doneButton.SetFocus()
        except Exception:
            log.debug("AudioThemes: the setup guide could not move the focus", exc_info=True)

    def speak(self) -> None:
        ui.message(self.wizard.step_text())

    def speak_choice(self) -> None:
        choice = self.wizard.choice_text()
        if choice:
            ui.message(choice)

    # -- the user's keys ---------------------------------------------------
    def onChoice(self, event: Any) -> None:
        try:
            index = self.choices.GetSelection()
        except Exception:
            log.debug("AudioThemes: the setup guide could not read the choice", exc_info=True)
            return
        if index >= 0:
            self.wizard.choose(index)
            self.speak_choice()

    def onNext(self, event: Any = None) -> None:
        if self.wizard.advance():
            self.render()

    def onBack(self, event: Any = None) -> None:
        if self.wizard.go_back():
            self.render()

    def onDone(self, event: Any = None) -> None:
        """Save on the first press, close on the next one."""
        if self.saved:
            self.outcome = "done"
            self.EndModal(wx.ID_OK)
            return
        try:
            changed = self.wizard.apply()
        except Exception:
            log.debug("AudioThemes: the setup guide could not write its values", exc_info=True)
            ui.message(_("The settings could not be saved, and nothing was changed."))
            return
        if changed:
            try:
                config.conf.save()
                audiotheme_changed.notify()
            except Exception:
                log.debug("AudioThemes: the setup guide could not save the configuration", exc_info=True)
                ui.message(_("The settings could not be saved, and nothing was changed."))
                return
        self.saved = True
        self.wizard.jump_to_end()
        self.render()

    def onCancel(self, event: Any = None) -> None:
        self.outcome = "cancel"
        self.EndModal(wx.ID_CANCEL)

    def onCharHook(self, event: Any) -> None:
        """Escape closes the guide from any step, whatever holds the focus."""
        try:
            code = event.GetKeyCode()
        except Exception:
            code = None
        if code == wx.WXK_ESCAPE:
            self.onCancel(event)
            return
        event.Skip()


def open_wizard(parent: Any = None) -> Any:
    """Open the guide and return its dialog, or None when it could not open."""
    if parent is None:
        try:
            import gui

            parent = gui.mainFrame
        except Exception:
            log.debug("AudioThemes: no main window for the setup guide", exc_info=True)
            parent = None
    try:
        dialog = SetupWizardDialog(parent)
    except Exception:
        log.debug("AudioThemes: could not build the setup guide", exc_info=True)
        return None
    try:
        dialog.ShowModal()
    except Exception:
        log.debug("AudioThemes: the setup guide failed while it was open", exc_info=True)
    finally:
        try:
            dialog.Destroy()
        except Exception:
            log.debug("AudioThemes: could not destroy the setup guide", exc_info=True)
    return dialog


def has_used_the_addon_before(conf: Any = None) -> bool:
    """Whether this machine already carries settings from an earlier version.

    A user who has used the add-on before is not a first-time user: an update
    must not open the guide, and neither must an installation over settings
    that were already there. Only keys the add-on writes by itself are
    ignored; anything else was written because somebody used it.
    """
    section = _section(conf)
    try:
        stored = set(section.keys())
    except Exception:
        log.debug("AudioThemes: the setup guide could not read the stored keys", exc_info=True)
        return True
    return bool(stored - SELF_WRITTEN_KEYS)


def _flag(conf: Any = None) -> bool:
    """The stored "the guide already opened" flag, from the base configuration."""
    if conf is not None:
        return conf_bool(conf, SHOWN_KEY, False)
    from .utils import read_config_from_base

    stored = read_config_from_base("audiothemes", SHOWN_KEY, False)
    return conf_bool({SHOWN_KEY: stored}, SHOWN_KEY, False)


def should_open(conf: Any = None) -> bool:
    """True only on a first installation, while the guide never opened."""
    if _flag(conf):
        return False
    return not has_used_the_addon_before(conf)


def mark_shown(conf: Any = None) -> None:
    """Remember that the guide opened, so it never opens on its own again."""
    if conf is not None:
        try:
            conf[SHOWN_KEY] = True
        except Exception:
            log.debug("AudioThemes: could not store the setup guide flag", exc_info=True)
        return
    try:
        from .utils import write_config_to_base

        write_config_to_base("audiothemes", SHOWN_KEY, True)
    except Exception:
        log.debug("AudioThemes: could not store the setup guide flag", exc_info=True)


def show_first_run_wizard(parent: Any = None) -> Any:
    """Open the guide once, on the first start after the add-on was installed.

    The flag is stored before the dialog is built: a user who closes the guide
    with Escape, or whose guide fails to build, must not be asked again on the
    next start. The settings panel's button opens it whenever the user wants.
    """
    try:
        if not should_open():
            return None
        mark_shown()
    except Exception:
        log.debug("AudioThemes: could not read the setup guide flag", exc_info=True)
        return None
    return open_wizard(parent)
