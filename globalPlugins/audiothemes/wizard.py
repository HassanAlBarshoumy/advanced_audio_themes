# coding: utf-8

# This file is covered by the GNU General Public License.

"""The simple setup guide of Advanced Audio Themes.

The add-on carries more than a hundred and forty settings in thirteen tabs. A
user who installs it needs eight of them, and needs to be asked about them in
his own words, one at a time: what he hears, not what the key is called.

This module is that guide. It walks the eight controls of the Basic tab in the
order the tab shows them, asks one question per control, applies the answer at
once and plays the sound that answer produces, so the choice is heard instead
of described. It ends with a summary of what was set and a button that opens
the settings dialog.

Four properties are deliberate and each one is pinned by a test:

1. One question at a time, in the user's words. The question is the label of
   the choice group, so NVDA reads it when the focus lands on the group, and
   the answer is a radio button with a name of its own.
2. The answer is applied immediately and heard immediately: the value is
   written, the add-on is told to reconfigure, and the sound that value
   controls is played.
3. Nothing survives a cancel. The guide copies the eight values when it opens;
   Escape, Cancel and closing the window put them all back and say so. Only
   ``commit()`` saves, and only the Done button calls it.
4. It never opens on its own again. ``show_first_run_wizard`` stores the flag
   before the dialog is built; the settings panel has a button that opens it
   whenever the user wants it.

The eight questions are generated from ``basicPage.basic_options()``, which is
the same data the Basic tab builds its controls from, so a control added to the
tab and a question asked by the guide cannot drift apart.
"""

from __future__ import annotations

import builtins
import os
import random
from typing import Any

import config
import ui
import wx

import addonHandler
from logHandler import log

# The translation function is bound here, in this module, and not left in
# ``builtins``: ``initTranslation`` puts ``_`` there for the whole process, and
# the next add-on that calls it - NVDAExtensionGlobalPlugin does, while it loads
# - replaces it. Strings built at import time would still be ours; the ones this
# guide builds while it runs (the welcome, the summary, "Question 1 of 7", the
# cancel and the failed-save messages) would come out in English beside a
# translated dialog. Binding the function here keeps every ``_()`` in this file
# on this add-on's catalogue.
try:
    addonHandler.initTranslation()
    # ``initTranslation`` returns None: it installs the catalogue in
    # ``builtins`` and stops there. Taking the function from there, at once, is
    # what keeps this module on this add-on's catalogue - the next add-on that
    # calls it replaces the builtin, and NVDAExtensionGlobalPlugin does.
    _ = getattr(builtins, "_")
except (AttributeError, NameError):
    log.debug("AudioThemes: swallowed AttributeError in the setup guide")

    def _identity(message: str) -> str:
        """Say the string as it is written when there is no catalogue to ask."""
        return message

    _ = _identity

from .basicPage import basic_options
from .handler import (
    audiothemes_config_defaults,
    notify_theme_changed,
    conf_bool,
    conf_int,
    conf_str,
    resolve_theme_sound_name,
    spec_default_value,
)


# The configuration key that remembers the guide has already opened once. It
# lives in the base configuration, not in a profile: a profile switch must not
# bring the guide back, and a profile the user deletes must not forget it.
SHOWN_KEY = "wizard_shown"

# Keys the add-on writes by itself on any start, so they say nothing about
# whether the user has used it before.
SELF_WRITTEN_KEYS = frozenset(
    (
        "config_version",
        "migrated_to_named_files",
        "default_theme_deleted",
        "typing_sound_source",
        SHOWN_KEY,
    )
)

# The two steps that are not a question.
WELCOME = "welcome"
SUMMARY = "summary"

# The keys that carry the whole guide: the master switch decides whether the
# rest is worth asking, and the theme is skipped when there is only one.
ENABLE_KEY = "enable_audio_themes"
THEME_KEY = "active_theme"
VOLUME_KEY = "volume"
DEFAULT_THEME = "Default"

#: The four loudness degrees, as words and as the number the add-on stores.
VOLUME_DEGREES = (
    (_("Very quiet"), 10),
    (_("Quiet"), 20),
    (_("Medium"), 40),
    (_("Loud"), 60),
)

#: One question per control of the Basic tab, in the order the tab shows them.
QUESTIONS = {
    ENABLE_KEY: _("Do you want the add-on to make sounds alongside NVDA?"),
    THEME_KEY: _(
        "Which set of sounds do you want? Each set gives every element its own voice."
    ),
    VOLUME_KEY: _("How loud should the add-on's sounds be?"),
    "document_role_sounds": _(
        "When you move between elements on a page, do you want a different sound "
        "for each one: a button, a link, a heading?"
    ),
    "arrow_nav_sounds": _(
        "When you move between lines with the arrow keys, do you want a short tone "
        "with every line?"
    ),
    "mouse_sounds_enabled": _(
        "When the mouse pointer rests on an element, do you want a tone that points "
        "to it?"
    ),
    "use_in_say_all": _(
        "When NVDA reads a whole page straight through, do you want the element "
        "sounds to keep playing while it reads?"
    ),
    "typing_sounds": _(
        "When you type, do you want a soft click with every letter, and a different "
        "tone for Space and Enter?"
    ),
}

#: What the user will hear on this step, said before he chooses.
BODIES = {
    ENABLE_KEY: _(
        "Answer yes and the add-on's sounds play; answer no and it stays silent and "
        "NVDA speaks on its own."
    ),
    THEME_KEY: _("Choose a set and you hear one of its sounds straight away."),
    VOLUME_KEY: _("Choose a degree and you hear one of the sounds at that loudness."),
    "document_role_sounds": _(
        "Answer yes and you hear three sounds in a row: a button, a link, then a heading."
    ),
    "arrow_nav_sounds": _(
        "Answer yes and you hear the tone the add-on plays when you move to a line."
    ),
    "mouse_sounds_enabled": _(
        "Answer yes and you hear the tone the add-on plays for the element under the "
        "pointer."
    ),
    "use_in_say_all": _(
        "Answer yes and the element sounds keep playing while NVDA reads the page "
        "straight through."
    ),
    "typing_sounds": _(
        "Answer yes and you hear a click, then the tones for Space and Enter."
    ),
}

#: The two answers of every yes-or-no question, said in the user's words.
YES_NO = {
    ENABLE_KEY: (_("Yes, I want the sounds"), _("No, NVDA on its own")),
    "document_role_sounds": (
        _("Yes, a sound for every element"),
        _("No, without element sounds"),
    ),
    "arrow_nav_sounds": (
        _("Yes, a tone with every line"),
        _("No, without line sounds"),
    ),
    "mouse_sounds_enabled": (
        _("Yes, a tone for the element under the pointer"),
        _("No, without a pointer sound"),
    ),
    "use_in_say_all": (
        _("Yes, keep the sounds while it reads"),
        _("No, silence during say all"),
    ),
    "typing_sounds": (
        _("Yes, a click with every letter"),
        _("No, without typing sounds"),
    ),
}

#: Said when the answer turns a sound off, because then there is nothing to hear.
OFF_NOTES = {
    ENABLE_KEY: _(
        "The add-on's sounds are off, and there is nothing left to set up. The "
        "summary shows every option as it is."
    ),
    "document_role_sounds": _(
        "Element sounds are off: you will not hear a sound when you move between "
        "elements."
    ),
    "arrow_nav_sounds": _(
        "Line sounds are off: you will not hear a tone when you move between lines."
    ),
    "mouse_sounds_enabled": _("The pointer sound is off."),
    "use_in_say_all": _(
        "The element sounds will stop while NVDA reads a page straight through."
    ),
    "typing_sounds": _("Typing sounds are off: you will not hear a click while you type."),
}

#: The short name of each control, used in the summary.
TOPICS = {
    ENABLE_KEY: _("Add-on sounds"),
    THEME_KEY: _("Sound set"),
    VOLUME_KEY: _("Volume"),
    "document_role_sounds": _("Element sounds"),
    "arrow_nav_sounds": _("Arrow navigation"),
    "mouse_sounds_enabled": _("Mouse pointer"),
    "use_in_say_all": _("Say all"),
    "typing_sounds": _("Typing sounds"),
}

#: The sounds played as the answer is applied. Every name is a file the theme
#: ships, played through the add-on's own player, at the add-on's own volume.
PREVIEW_SOUNDS = {
    ENABLE_KEY: ("button",),
    THEME_KEY: ("button",),
    VOLUME_KEY: ("button",),
    "document_role_sounds": ("button", "link", "heading"),
    "arrow_nav_sounds": ("filler",),
    "mouse_sounds_enabled": ("button",),
    "use_in_say_all": ("heading",),
}

#: The keys the guide asks a yes-or-no question about.
BOOLEAN_KEYS = frozenset(YES_NO)

#: Extensions a typing sound may carry.
TYPING_EXTENSIONS = (".wav", ".ogg", ".flac", ".mp3", ".opus", ".m4a")

#: How far apart the preview sounds of one answer are played. The add-on's
#: player drops a sound that arrives within 40 ms of the one before it (its
#: typing gate) and stops the previous sound when the next one starts, so a
#: sequence fired in one loop is heard as one sound. A third of a second lets
#: each short sound finish and be heard on its own.
PREVIEW_GAP_MS = 350


def spec_kind(key: str) -> str:
    """The declared type of one configuration key ("boolean", "integer", ...)."""
    spec = audiothemes_config_defaults.get(key, "")
    return spec.split("(", 1)[0].strip().lower()


def _section(conf: Any = None) -> Any:
    """The add-on's configuration section, or an empty mapping."""
    if conf is not None:
        return conf
    try:
        return config.conf["audiothemes"]
    except Exception:
        log.debug("AudioThemes: the setup guide found no configuration section", exc_info=True)
        return {}


def _handler() -> Any:
    """The running add-on handler, or None when the guide runs alone."""
    try:
        from . import utils

        return getattr(utils, "_handler_ref", None)
    except Exception:
        log.debug("AudioThemes: the setup guide found no handler", exc_info=True)
        return None


def installed_themes() -> tuple:
    """(folder, the name the user sees) of every installed theme, in its order.

    The folder is what ``active_theme`` stores; the name is what the settings
    dialog shows in its theme list. The guide asks the question with the name,
    because a folder is an internal string (``calm_blue``) and the user picked
    the theme by the name he was shown.
    """
    themes = []
    handler = _handler()
    lister = getattr(handler, "get_installed_themes", None)
    if lister is None:
        try:
            from .handler import AudioThemesHandler

            lister = AudioThemesHandler.get_installed_themes
        except Exception:
            log.debug("AudioThemes: the setup guide could not find the theme list", exc_info=True)
            lister = None
    if lister is not None:
        try:
            themes = [
                (theme.folder, str(getattr(theme, "name", "") or theme.folder))
                for theme in lister()
            ]
        except Exception:
            log.debug("AudioThemes: the setup guide could not list the themes", exc_info=True)
            themes = []
    return tuple(themes) or ((DEFAULT_THEME, DEFAULT_THEME),)


def installed_theme_folders() -> tuple:
    """The folder name of every installed theme, in the add-on's own order."""
    return tuple(folder for folder, _name in installed_themes())


def _play_preview_file(path: str) -> bool:
    """Play one preview file through the player the settings dialog uses.

    False when the player refused or raised: the guide promised a sound, and
    an answer that is applied in silence has to be reported.
    """
    try:
        from .settings import _play_preview_audio

        _play_preview_audio(path)
    except Exception:
        log.debug("AudioThemes: the setup guide could not play %s", path, exc_info=True)
        return False
    return True


def _typing_folders() -> list:
    """Every folder a typing sound may live in: the theme's, then the bundled set.

    A theme keeps its own sounds under ``typingSounds``; the bundled set is a
    folder of packs, so one level below it counts too.
    """
    folders = []
    handler = _handler()
    theme = getattr(handler, "active_theme", None)
    directory = getattr(theme, "directory", None)
    if directory:
        folders.append(os.path.join(directory, "typingSounds"))
    try:
        from .handler import BUNDLED_TYPING_SOUNDS_DIR

        folders.append(BUNDLED_TYPING_SOUNDS_DIR)
        try:
            folders.extend(
                os.path.join(BUNDLED_TYPING_SOUNDS_DIR, name)
                for name in sorted(os.listdir(BUNDLED_TYPING_SOUNDS_DIR))
            )
        except OSError:
            log.debug("AudioThemes: the bundled typing sounds folder is unreadable", exc_info=True)
    except Exception:
        log.debug("AudioThemes: no bundled typing sounds for the preview", exc_info=True)
    return folders


def _typing_sound_file() -> Any:
    """One typing sound of the active theme, or of the bundled set."""
    for folder in _typing_folders():
        try:
            names = [
                name
                for name in os.listdir(folder)
                if os.path.splitext(name)[1].lower() in TYPING_EXTENSIONS
            ]
        except OSError:
            continue
        if names:
            return os.path.join(folder, random.choice(names))
    return None


def _sound_in(folder: str, stem: str) -> Any:
    """A file in ``folder`` named ``stem`` with a sound extension, or None."""
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return None
    for name in names:
        base, extension = os.path.splitext(name)
        if base.lower() == stem and extension.lower() in TYPING_EXTENSIONS:
            return os.path.join(folder, name)
    return None


def _typing_preview_files() -> list:
    """The sounds the typing answer promises: a letter, Space, then Enter.

    The question says "a soft click with every letter, and a different tone for
    Space and Enter", and the answer says the user will hear all three. One
    random file from the pack is not that: the bundled pack also carries
    ``alt``, ``shift``, ``backspace`` and ``win``, so a single pick could play
    a sound that is not a typing sound at all.
    """
    wanted = ("letter", "space", "enter")
    found = {}
    for folder in _typing_folders():
        for stem in wanted:
            if stem in found:
                continue
            path = _sound_in(folder, stem)
            if path:
                found[stem] = path
        if len(found) == len(wanted):
            break
    if not found:
        path = _typing_sound_file()
        return [path] if path else []
    return [found[stem] for stem in wanted if stem in found]


def _play_soon(delay_ms: int, play: Any) -> None:
    """Play one preview sound now, or after ``delay_ms`` without blocking."""

    def run() -> None:
        try:
            play()
        except Exception:
            log.debug("AudioThemes: the setup guide could not play a preview", exc_info=True)

    if delay_ms <= 0:
        run()
        return
    try:
        wx.CallLater(delay_ms, run)
    except Exception:
        log.debug("AudioThemes: the setup guide could not schedule a preview", exc_info=True)


class SetupGuide:
    """The guide's state: the steps, the answers, and the only code that writes.

    No wx. The dialog asks this object for a step's question and answers, and
    calls ``apply()`` when the user picks one. ``restore()`` puts the eight
    values back, ``commit()`` is the only save.
    """

    def __init__(self, conf: Any = None) -> None:
        self._conf = conf
        self._index = 0
        #: The eight values as they were when the guide opened.
        self.snapshot = {key: self.current(key) for key in self.keys()}
        #: The eight values as the user has answered them so far.
        self.answers = dict(self.snapshot)
        #: True only after the user pressed Done and the configuration saved.
        self.saved = False

    # -- the configuration -------------------------------------------------
    def section(self) -> Any:
        return _section(self._conf)

    def keys(self) -> tuple:
        """The eight configuration keys of the Basic tab, in its own order."""
        return tuple(option.key for option in basic_options())

    def current(self, key: str) -> Any:
        """The value one key has now, read the way the add-on reads it."""
        section = self.section()
        default = spec_default_value(audiothemes_config_defaults.get(key), None)
        kind = spec_kind(key)
        if kind == "boolean":
            return conf_bool(section, key, bool(default))
        if kind == "integer":
            return conf_int(section, key, int(default) if default is not None else 0)
        return conf_str(section, key, str(default) if default is not None else "")

    def themes(self) -> tuple:
        """(folder, name) of every installed theme, in the add-on's own order."""
        return installed_themes()

    # -- the steps ---------------------------------------------------------
    def steps(self) -> tuple:
        """Every step, in order, for the answers given so far."""
        steps = [WELCOME]
        for key in self.keys():
            if key == THEME_KEY and len(self.themes()) <= 1:
                continue
            steps.append(key)
            if key == ENABLE_KEY and not self.answers.get(ENABLE_KEY, True):
                break
        steps.append(SUMMARY)
        return tuple(steps)

    @property
    def index(self) -> int:
        return min(self._index, len(self.steps()) - 1)

    def current_step(self) -> str:
        return self.steps()[self.index]

    def question_steps(self) -> tuple:
        return tuple(step for step in self.steps() if step not in (WELCOME, SUMMARY))

    def position(self, step: str) -> tuple:
        """(number, total) of a question step, counted among the questions."""
        questions = self.question_steps()
        try:
            return questions.index(step) + 1, len(questions)
        except ValueError:
            return 0, len(questions)

    def advance(self) -> bool:
        if self.index >= len(self.steps()) - 1:
            return False
        self._index = self.index + 1
        return True

    def go_back(self) -> bool:
        if self.index <= 0:
            return False
        self._index = self.index - 1
        return True

    def show_summary(self) -> None:
        """Put the user on the summary, whatever the answers are now.

        ``restore()`` puts the answers back, and the step list grows or shrinks
        with them: a guide that had shrunk to three steps (the sounds were off)
        is seven again once they are on. Keeping the old index across that left
        a user whose save failed on question 2 of 7 instead of on the summary he
        pressed Done on.
        """
        self._index = len(self.steps()) - 1

    # -- the question of a step --------------------------------------------
    def question(self, step: str) -> str:
        return QUESTIONS.get(step, "")

    def body(self, step: str) -> str:
        if step == VOLUME_KEY:
            return self.volume_body()
        return BODIES.get(step, "")

    def volume_body(self) -> str:
        """The volume question's line, plus the number when it is not a degree.

        The four degrees are 10, 20, 40 and 60; the slider is 0-100. At 35 the
        group shows the nearest degree selected, and a user who took that for
        the value in effect was reading a number the guide never said. Saying
        it is cheaper than a fifth answer that is not a degree.
        """
        text = BODIES[VOLUME_KEY]
        value = self.current(VOLUME_KEY)
        degrees = [degree for _label, degree in VOLUME_DEGREES]
        if value in degrees:
            return text
        return text + " " + _(
            "It is at {value} of 100 now, so none of the four degrees below is the "
            "value in effect."
        ).format(value=value)

    def answers_for(self, step: str) -> tuple:
        """((label, value), ...) for the step, in the order they are offered."""
        if step == THEME_KEY:
            return tuple((name, folder) for folder, name in self.themes())
        if step == VOLUME_KEY:
            return tuple(VOLUME_DEGREES)
        if step in YES_NO:
            yes, no = YES_NO[step]
            return ((yes, True), (no, False))
        return ()

    def selected_index(self, step: str) -> int:
        """The answer the current value corresponds to, or 0."""
        options = self.answers_for(step)
        value = self.current(step)
        for index, (_label, candidate) in enumerate(options):
            if candidate == value:
                return index
        if step == VOLUME_KEY and options:
            # A volume set by hand between two degrees: point at the nearest one
            # rather than at an answer the user never gave.
            try:
                number = int(value)
            except (TypeError, ValueError):
                return 0
            return min(
                range(len(options)),
                key=lambda index: abs(int(options[index][1]) - number),
            )
        return 0

    # -- the answer --------------------------------------------------------
    def apply(self, step: str, value: Any) -> bool:
        """Write one answer into the configuration and reconfigure the add-on."""
        self.answers[step] = value
        section = self.section()
        try:
            section[step] = value
        except Exception:
            log.debug("AudioThemes: the setup guide could not set %s", step, exc_info=True)
            return False
        try:
            notify_theme_changed("guide: values applied")
        except Exception:
            log.debug("AudioThemes: the setup guide could not reconfigure", exc_info=True)
        return True

    def off_note(self, step: str) -> str:
        """What to say when the answer is the one that makes no sound."""
        return OFF_NOTES.get(step, "")

    def preview_note(self, step: str, value: Any) -> str:
        """What to say after a preview that cannot show itself.

        The say-all answer plays an element sound, and nothing in that sound
        says "this is what keeps playing while NVDA reads the page straight
        through". The sentence after it makes the answer and the preview agree.
        """
        if step == "use_in_say_all" and value:
            return _(
                "That is an element sound: it is the kind you will hear while NVDA "
                "reads a page straight through."
            )
        return ""

    def missing_preview_sounds(self, step: str) -> tuple:
        """The preview sounds the theme in use does not carry.

        A theme is a folder of files and a user may have built one with a sound
        missing. ``play_theme_sound`` returns False for it and says nothing, so
        the answer was applied in silence while the guide promised a sound the
        user then never heard. An empty tuple means the theme has them all, or
        that the theme cannot be inspected, and then nothing is said.
        """
        handler = _handler()
        theme = getattr(handler, "active_theme", None)
        available = getattr(theme, "available_files", None)
        if not available:
            return ()
        missing = []
        for name in PREVIEW_SOUNDS.get(step, ()):
            if resolve_theme_sound_name(available, name) is None:
                missing.append(name)
        return tuple(missing)

    def preview(self, step: str, value: Any) -> bool:
        """Play the sound the answer produces, one sound after another.

        The sounds of a step are spaced by PREVIEW_GAP_MS rather than fired in
        one loop: the player drops a sound that arrives within 40 ms of the one
        before it and stops the sound it is playing when the next one starts,
        so three calls in a row were heard as one sound while the guide
        promised three.

        Returns False when the first sound of the step could not be played at
        all, so the caller can say so; True when the step plays nothing on
        purpose (the sounds are off, or the answer is the one that turns a
        sound off and its note does the talking).
        """
        if step != ENABLE_KEY and not self.answers.get(ENABLE_KEY, True):
            return True
        if step in BOOLEAN_KEYS and not value:
            return True
        players = []
        if step == "typing_sounds":
            for path in _typing_preview_files():
                players.append(lambda path=path: _play_preview_file(path))
        else:
            handler = _handler()
            if handler is None:
                return False
            for name in PREVIEW_SOUNDS.get(step, ()):
                players.append(lambda name=name: handler.play_theme_sound(name))
        played = True
        for position, play in enumerate(players):
            if position == 0:
                played = play() is not False
            else:
                _play_soon(position * PREVIEW_GAP_MS, play)
        return played

    def restore(self) -> tuple:
        """Put every value back to what it was when the guide opened."""
        section = self.section()
        changed = []
        for key, value in self.snapshot.items():
            if self.current(key) == value:
                continue
            try:
                section[key] = value
            except Exception:
                log.debug("AudioThemes: the setup guide could not restore %s", key, exc_info=True)
                continue
            changed.append(key)
        self.answers = dict(self.snapshot)
        if changed:
            try:
                notify_theme_changed("guide: values applied")
            except Exception:
                log.debug("AudioThemes: the setup guide could not reconfigure", exc_info=True)
        return tuple(changed)

    def commit(self) -> bool:
        """Save the configuration. False, with everything put back, on failure."""
        try:
            config.conf.save()
        except Exception:
            log.debug("AudioThemes: the setup guide could not save", exc_info=True)
            self.restore()
            return False
        self.saved = True
        return True

    # -- what the user hears -----------------------------------------------
    def value_word(self, key: str) -> str:
        """How the current value of one key is said in the summary."""
        value = self.current(key)
        if key == THEME_KEY:
            folder = str(value)
            for known, name in self.themes():
                if known == folder:
                    return name
            return folder
        if key == VOLUME_KEY:
            for label, degree in VOLUME_DEGREES:
                if degree == value:
                    return label
            return _("{value} of 100").format(value=value)
        if key in BOOLEAN_KEYS:
            return _("on") if value else _("off")
        return str(value)

    def summary_lines(self) -> tuple:
        """One line per control: the short name and the value in effect.

        The control's own label is not repeated here. It was, in brackets, and
        it read as an instruction ("Sound set: Default (Select theme)") rather
        than as a place: the line after the list says where the eight controls
        live, once, which is what the brackets were trying to do eight times.
        """
        return tuple(
            _("{topic}: {value}").format(
                topic=TOPICS.get(option.key, option.key),
                value=self.value_word(option.key),
            )
            for option in basic_options()
        )

    def step_title(self, step: Any = None) -> str:
        step = self.current_step() if step is None else step
        if step == WELCOME:
            return _("Welcome")
        if step == SUMMARY:
            return _("Summary")
        number, total = self.position(step)
        return _("Question {number} of {total}").format(number=number, total=total)

    def step_body(self, step: Any = None) -> str:
        step = self.current_step() if step is None else step
        if step == WELCOME:
            # The first thing a new user hears has to say what this window is
            # and that the add-on is installed: it opened by itself after a
            # restart, and the welcome used to start at "this guide asks", so
            # nothing connected the dialog to the add-on he had just installed.
            if self.current(ENABLE_KEY):
                opening = _(
                    "Advanced Audio Themes is installed and its sounds are on."
                )
            else:
                opening = _(
                    "Advanced Audio Themes is installed and its sounds are off."
                )
            return opening + " " + _(
                "This guide asks {number} short questions about the sounds you will "
                "hear. Use the arrow keys to choose an answer: the answer is "
                "applied at once and you hear the result straight away. Press "
                "Enter to move on to the next question. You can go back to any "
                "question with the Back button, and you can press Escape at any "
                "time to cancel the guide and put every setting back as it was."
            ).format(number=len(self.question_steps()))
        if step == SUMMARY:
            return "\n".join(
                self.summary_lines()
                + (
                    _(
                        "These are the eight controls of the Basic tab in NVDA's settings, "
                        "and you can change any of them there."
                    ),
                )
            )
        return self.body(step)

    def step_text(self, step: Any = None) -> str:
        """The whole step as one spoken string."""
        step = self.current_step() if step is None else step
        parts = [self.step_title(step)]
        question = self.question(step)
        if question:
            parts.append(question)
        body = self.step_body(step)
        if body:
            parts.append(body)
        return "\n".join(parts)


class SetupGuideDialog(wx.Dialog):
    """The guide's window: one question at a time, spoken, keyboard only.

    The question is the label of the choice group, so NVDA reads it when the
    focus lands on the group; each answer is a radio button with its own name.
    The Next button is the default button, so Enter moves on from anywhere;
    Escape, Cancel and closing the window put every value back.
    """

    def __init__(self, parent: Any = None, guide: Any = None) -> None:
        # The window title is the first thing NVDA announces when the guide
        # opens by itself, so it carries the add-on's name; the button that
        # reopens the guide keeps its own, shorter label.
        super().__init__(parent, title=_("Advanced Audio Themes setup guide"))
        self.guide = guide if guide is not None else SetupGuide()
        #: None while the guide is open, "cancel", "done" or "settings" once closed.
        self.outcome: Any = None
        #: True only after the user pressed Done and the configuration saved.
        self.saved = False
        #: The choice group of the current step, rebuilt on every step.
        self.choices: Any = None

        # The words of the step live in a scrolled area and the buttons live
        # outside it: the summary is nine lines, and on a small screen or at a
        # large text scale a dialog fitted to its content pushes Done off the
        # bottom of the screen, where a mouse cannot reach it.
        self.scroller = wx.ScrolledWindow(self, -1)
        try:
            self.scroller.SetScrollRate(0, 10)
            # The whole step is spoken whether or not it fits, so the pane is
            # not a tab stop: a screen reader user would meet one nameless
            # "pane" between the answers and the buttons on every step. A
            # sighted user scrolls it with the wheel.
            self.scroller.DisableFocusFromKeyboard()
        except Exception:
            log.debug("AudioThemes: the setup guide could not set its scroll rate", exc_info=True)
        self.scrollerSizer = wx.BoxSizer(wx.VERTICAL)
        # Translators: the heading of one step of the simple setup guide
        self.heading = wx.StaticText(self.scroller, -1, "", name=_("Step title"))
        # Translators: the text of one step of the simple setup guide
        self.body = wx.StaticText(self.scroller, -1, "", name=_("Step text"))
        self.scrollerSizer.Add(self.heading, 0, wx.ALL, 10)
        self.scrollerSizer.Add(self.body, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        self.scroller.SetSizer(self.scrollerSizer)
        self.choiceSizer = wx.BoxSizer(wx.VERTICAL)

        self.backButton = wx.Button(self, -1, _("&Back"), name=_("Back"))
        self.nextButton = wx.Button(self, -1, _("&Next"), name=_("Next"))
        # The words of a step live in a pane that is kept out of the tab order
        # (see the scroller above), so a user who missed a word had no way to
        # hear it again: this button says the whole step once more.
        self.repeatButton = wx.Button(
            self, -1, _("&Repeat question"), name=_("Repeat question")
        )
        self.doneButton = wx.Button(self, -1, _("&Done"), name=_("Done"))
        self.settingsButton = wx.Button(self, -1, _("&Open settings"), name=_("Open settings"))
        self.cancelButton = wx.Button(self, -1, _("&Cancel"), name=_("Cancel"))

        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.scroller, 1, wx.EXPAND)
        sizer.Add(self.choiceSizer, 0, wx.EXPAND)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        for button in (
            self.backButton,
            self.nextButton,
            self.repeatButton,
            self.doneButton,
            self.settingsButton,
            self.cancelButton,
        ):
            buttons.Add(button, 0, wx.ALL, 5)
        sizer.Add(buttons, 0, wx.ALIGN_CENTER | wx.ALL, 5)
        self.SetSizerAndFit(sizer)

        self.Bind(wx.EVT_BUTTON, self.onBack, self.backButton)
        self.Bind(wx.EVT_BUTTON, self.onNext, self.nextButton)
        self.Bind(wx.EVT_BUTTON, self.onRepeat, self.repeatButton)
        self.Bind(wx.EVT_BUTTON, self.onDone, self.doneButton)
        self.Bind(wx.EVT_BUTTON, self.onOpenSettings, self.settingsButton)
        self.Bind(wx.EVT_BUTTON, self.onCancel, self.cancelButton)
        self.Bind(wx.EVT_CHAR_HOOK, self.onCharHook)
        self.Bind(wx.EVT_CLOSE, self.onClose)
        self.render()

    # -- drawing and speaking ---------------------------------------------
    def _drop_choices(self) -> None:
        if self.choices is None:
            return
        try:
            self.choiceSizer.Detach(self.choices)
        except Exception:
            log.debug("AudioThemes: the setup guide could not detach its choices", exc_info=True)
        try:
            self.choices.Destroy()
        except Exception:
            log.debug("AudioThemes: the setup guide could not destroy its choices", exc_info=True)
        self.choices = None

    def _build_choices(self, step: str) -> None:
        """A fresh group for this step: a radio box is built with its items."""
        options = self.guide.answers_for(step)
        if not options:
            return
        question = self.guide.question(step)
        # One answer per line, so Up and Down move between them: the answers are
        # a short list, a screen reader user expects to walk it with the arrow
        # keys, and a single row put them side by side where Up and Down do
        # nothing and the second answer is easy to miss.
        self.choices = wx.RadioBox(
            self,
            -1,
            label=question,
            choices=[label for label, _value in options],
            majorDimension=1,
            style=wx.RA_SPECIFY_COLS,
            name=question,
        )
        selected = self.guide.selected_index(step)
        if 0 <= selected < len(options):
            self.choices.SetSelection(selected)
        self.choices.Bind(wx.EVT_RADIOBOX, self.onChoice)
        self.choiceSizer.Add(self.choices, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

    def render(self, note: str = "") -> None:
        """Show the current step, put the focus on the answer, then say it.

        The order matters: ``ui.message`` cancels the speech it interrupts
        (NVDA's "interrupt for messages" is on by default) and so does the
        focus announcement of the control that receives the focus. Speaking
        before the focus moved meant the focus announcement cut the step text
        off after its first line, and the user never heard the rest of it.
        """
        step = self.guide.current_step()
        self._drop_choices()
        self._build_choices(step)
        self.heading.SetLabel(self.guide.step_title(step))
        self.body.SetLabel(self.guide.step_body(step))
        self.backButton.Show(step != WELCOME)
        self.nextButton.Show(step != SUMMARY)
        self.nextButton.SetLabel(_("&Start") if step == WELCOME else _("&Next"))
        self.doneButton.Show(step == SUMMARY)
        self.settingsButton.Show(step == SUMMARY)
        self.cancelButton.Show(step != SUMMARY)
        self.fit_to_the_screen()
        if step == SUMMARY:
            self.doneButton.SetDefault()
            self.doneButton.SetFocus()
        else:
            self.nextButton.SetDefault()
            if self.choices is not None:
                self.choices.SetFocus()
            else:
                self.nextButton.SetFocus()
        spoken = self.guide.step_text(step)
        if note:
            spoken = note + "\n" + spoken
        self._announce(spoken)

    def fit_to_the_screen(self) -> None:
        """Lay the step out, and never taller than the screen it is on.

        The words scroll inside ``self.scroller``; the buttons stay below it, so
        a cap on the height takes nothing away from the user. Nine lines of
        summary at a large text scale are taller than a small screen, and a
        window fitted to them put Done where neither the mouse nor the eye
        could reach it.
        """
        try:
            self.Layout()
            self.Fit()
        except Exception:
            log.debug("AudioThemes: the setup guide could not lay out its step", exc_info=True)
            return
        try:
            width, height = self.GetSize()
            _screen_width, screen_height = wx.DisplaySize()
            limit = int(screen_height * 0.9)
            if height > limit:
                self.SetSize((width, limit))
            self.scroller.FitInside()
        except Exception:
            log.debug("AudioThemes: the setup guide could not size itself to the screen", exc_info=True)

    def _announce(self, text: str) -> None:
        """Say the step after the focus has moved and the window is shown."""
        try:
            wx.CallAfter(self._say, text)
        except Exception:
            log.debug("AudioThemes: the setup guide could not schedule its speech", exc_info=True)
            self._say(text)

    def _say(self, text: str) -> None:
        """Speak one step, unless the guide was closed before it was spoken."""
        if self.outcome is not None:
            return
        try:
            ui.message(text)
        except Exception:
            log.debug("AudioThemes: the setup guide could not speak its step", exc_info=True)

    # -- the user's keys ---------------------------------------------------
    def onChoice(self, event: Any) -> None:
        step = self.guide.current_step()
        options = self.guide.answers_for(step)
        try:
            index = self.choices.GetSelection()
        except Exception:
            log.debug("AudioThemes: the setup guide could not read the answer", exc_info=True)
            return
        if not 0 <= index < len(options):
            return
        _label, value = options[index]
        if not self.guide.apply(step, value):
            # The write itself failed.  The answer is not in effect, and a
            # preview would have told the user it was: say the failure and play
            # nothing.
            ui.message(_("That answer could not be applied, so nothing was changed."))
            return
        note = self.guide.off_note(step) if step in BOOLEAN_KEYS and not value else ""
        if note:
            ui.message(note)
        missing = self.guide.missing_preview_sounds(step)
        if missing:
            ui.message(
                _(
                    "This theme has no sound for this preview, so you will hear "
                    "nothing. The answer is applied all the same."
                )
            )
        if step == VOLUME_KEY:
            # The four degrees are heard, not read: without the word the user
            # cannot tell "Quiet" from "Medium" when the preview is the only
            # difference, and the group only shows a selection.
            ui.message(_("Volume: {degree}").format(degree=_label))
        played = self.guide.preview(step, value)
        if not played and not missing:
            ui.message(_("The answer is applied, but the sound could not be played here."))
        after = self.guide.preview_note(step, value)
        if after:
            try:
                wx.CallLater(PREVIEW_GAP_MS + 250, self._say, after)
            except Exception:
                log.debug("AudioThemes: the setup guide could not schedule its note", exc_info=True)

    def onNext(self, event: Any = None) -> None:
        if self.guide.advance():
            self.render()

    def onRepeat(self, event: Any = None) -> None:
        """Say the current step again, in full."""
        self._announce(self.guide.step_text())

    def onBack(self, event: Any = None) -> None:
        if self.guide.go_back():
            self.render()

    def onDone(self, event: Any = None) -> None:
        """Save what the user answered and close, in one press."""
        if self.outcome is not None:
            return
        if not self.guide.commit():
            # commit() put every value back, so the step list is the full one
            # again: stay on the summary the user pressed Done on.
            self.guide.show_summary()
            self.render(note=_("The settings could not be saved, and nothing was changed."))
            return
        self.saved = True
        self.outcome = "done"
        # Said before EndModal, because the window is gone on the next line and
        # a blind user had no way to tell a saved guide from a cancelled one:
        # Cancel spoke and Done closed in silence.  The speech queue outlives
        # the dialog, so the sentence is still heard.
        ui.message(_(
            "The settings are saved. You will find the eight controls on the "
            "Basic tab of NVDA's settings."
        ))
        self.EndModal(wx.ID_OK)

    def onOpenSettings(self, event: Any = None) -> None:
        """Save, close, and let the caller open the settings dialog."""
        if self.outcome is not None:
            return
        if not self.guide.commit():
            self.guide.show_summary()
            self.render(note=_("The settings could not be saved, and nothing was changed."))
            return
        self.saved = True
        self.outcome = "settings"
        self.EndModal(wx.ID_OK)

    def onCancel(self, event: Any = None) -> None:
        """Put every value back and close."""
        if self.outcome is not None:
            return
        self.guide.restore()
        self.outcome = "cancel"
        ui.message(_(
            "The guide is cancelled and every setting is back as it was. You can "
            "open it again from the Basic tab of NVDA's settings, with the Simple "
            "setup guide button."
        ))
        self.EndModal(wx.ID_CANCEL)

    def onClose(self, event: Any = None) -> None:
        self.onCancel(event)

    def onCharHook(self, event: Any) -> None:
        """Escape cancels from any step, whatever holds the focus."""
        try:
            code = event.GetKeyCode()
        except Exception:
            code = None
        if code == wx.WXK_ESCAPE:
            self.onCancel(event)
            return
        event.Skip()


def open_settings_panel() -> bool:
    """Open the add-on's settings dialog. False when it could not be opened."""
    try:
        import gui

        from .settings import AudioThemesSettingsPanel

        frame = gui.mainFrame
        if hasattr(frame, "popupSettingsDialog"):
            frame.popupSettingsDialog(AudioThemesSettingsPanel)
        else:
            frame._popupSettingsDialog(AudioThemesSettingsPanel)
        return True
    except Exception:
        log.debug("AudioThemes: could not open the settings dialog", exc_info=True)
        return False


def build_wizard(parent: Any = None) -> Any:
    """Build the guide's window, or None when it cannot be built."""
    if parent is None:
        try:
            import gui

            parent = gui.mainFrame
        except Exception:
            log.debug("AudioThemes: no main window for the setup guide", exc_info=True)
            parent = None
    try:
        return SetupGuideDialog(parent)
    except Exception:
        log.debug("AudioThemes: could not build the setup guide", exc_info=True)
        return None


def run_wizard(dialog: Any, standalone: bool) -> Any:
    """Show a guide that was already built, then close it."""
    try:
        dialog.ShowModal()
    except Exception:
        log.debug("AudioThemes: the setup guide failed while it was open", exc_info=True)
    finally:
        try:
            dialog.Destroy()
        except Exception:
            log.debug("AudioThemes: could not destroy the setup guide", exc_info=True)
    if dialog.outcome == "settings" and standalone:
        # The guide opened on its own (the first start), so nothing else is
        # going to bring the settings dialog up: do it here.
        open_settings_panel()
    return dialog


def open_wizard(parent: Any = None) -> Any:
    """Open the guide and return its dialog, or None when it could not open."""
    standalone = parent is None
    dialog = build_wizard(parent)
    if dialog is None:
        return None
    return run_wizard(dialog, standalone)


def has_used_the_addon_before(conf: Any = None) -> bool:
    """Whether this machine already carries settings from an earlier version."""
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

    The "already shown" flag is written after the window exists, never before:
    it used to be written first, so a single failure to build the dialog marked
    the guide as shown and lost the first run for good, without a word.
    """
    try:
        if not should_open():
            return None
    except Exception:
        log.debug("AudioThemes: could not read the setup guide flag", exc_info=True)
        return None
    dialog = build_wizard(parent)
    if dialog is None:
        log.warning(
            "AudioThemes: the setup guide could not be built; it will open on the next start"
        )
        return None
    mark_shown()
    return run_wizard(dialog, True)
