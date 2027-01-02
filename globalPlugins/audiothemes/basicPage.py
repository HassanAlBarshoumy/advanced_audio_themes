# coding: utf-8

# This file is covered by the GNU General Public License.
"""The «Basic» page: eight controls, grouped by what the user will hear.

The add-on carries 143 settings in 13 tabs. That is the right size for someone
who wants to tune everything, and the wrong size for the daily case: pick a
theme, set the volume, turn a sound on or off. The basic page is the first tab
of the settings dialog and holds those eight controls only; the other tabs stay
exactly as they were, for whoever needs them.

The page is deliberately not a flat list of switches with the feature names of
the add-on on them. Three decisions shape it, and each one is here so the page
reads as this add-on rather than as a copy of another:

1. The controls are grouped by *what the user hears*, not by the name of the
   feature behind them. The three groups are the sound as a whole, the sounds
   that follow movement, and the sounds that follow reading and writing. A page
   grouped by feature names is a list of switches; this one is a description of
   a soundscape, and the group a control sits in already says when it is heard.
2. Every control carries one line saying what will actually be heard, written
   in the second person and in the vocabulary of sound, not of settings. The
   same line is the control's accessible name, so a screen reader user hears it
   on focus instead of having to go looking for a description that was never
   exposed.
3. Nothing here is a second implementation. Each control drives the existing
   control of the same setting on an advanced tab, so every option keeps the
   configuration key, the default and the runtime behaviour it already had.
   The advanced tab shows the value the basic page set, because it is the same
   value.

The simple setup guide (a first-run interview that asks one question per
control and sets it as the user answers) ships with the page. Its button sits
at the end of the page, and ``voice_guide_available()`` is the single switch
that turns it on.
"""

from __future__ import annotations

import builtins
import logging
from dataclasses import dataclass

import addonHandler

log = logging.getLogger(__name__)

# This module installs the add-on's catalogue itself, at the moment the settings
# panel imports it.  ``initTranslation`` puts the translation function in
# ``builtins``, and every add-on that calls it afterwards replaces that one name
# for the whole process: this page used to rely on whichever add-on had called
# it last, and the whole tab came out in English while the rest of the dialog was
# translated.  Installing it here, immediately before the strings are read,
# makes the answer ours again.
try:
	addonHandler.initTranslation()
	# ``initTranslation`` returns None; it installs the catalogue in
	# ``builtins``. Taking the function from there at once keeps this page on
	# this add-on's catalogue when another add-on replaces the builtin.
	_ = getattr(builtins, "_")
except (AttributeError, NameError):
	log.debug("AudioThemes: swallowed AttributeError in basicPage")

	def _identity(message: str) -> str:
		"""Say the string as it is written when there is no catalogue to ask."""
		return message

	_ = _identity

#: A checkbox: on or off.
CHECK = "check"
#: The active theme, chosen among the installed themes.
THEME = "theme"
#: A 0-100 slider.
VOLUME = "volume"

#: Whether the voice guide ships in this build. It does, so the button opens it.
VOICE_GUIDE_AVAILABLE = True


@dataclass(frozen=True)
class BasicOption:
    """One control of the basic page and the setting that is already behind it."""

    #: The attribute the settings panel stores this page's own control under.
    attribute: str
    #: The configuration key the control ends up writing.
    key: str
    #: CHECK, THEME or VOLUME.
    kind: str
    #: The attribute of the existing control on the advanced tabs.
    mirror: str
    #: The short visible label, shared with the advanced tab where possible.
    label: str
    #: One line, in the user's own terms, saying what will be heard.
    description: str

    @property
    def spoken_name(self) -> str:
        """What a screen reader says on focus: the label, then the line."""
        label = self.label.strip().rstrip(":.")
        return "%s. %s" % (label, self.description)


@dataclass(frozen=True)
class BasicGroup:
    """A run of controls that belong to the same thing the user hears."""

    title: str
    options: tuple[BasicOption, ...]


def basic_page_groups() -> tuple[BasicGroup, ...]:
    """The page as data: three groups, eight controls, in focus order.

    The order follows the sound, not the list of features: the whole sound
    first (the master switch, the theme, the volume), then what is heard while
    moving, then what is heard while reading and writing. A switch comes before
    the things it changes, and the volume closes its group because it changes
    the loudness of everything above it.

    The labels are the labels the advanced tabs already use, so one setting
    reads the same in both places; the descriptions are new, and are what this
    page adds.
    """
    return (
        BasicGroup(
            # Translators: title of the first group on the basic settings page.
            _("The sound as a whole"),
            (
                BasicOption(
                    attribute="basicEnableCheckbox",
                    key="enable_audio_themes",
                    kind=CHECK,
                    mirror="enableThemesCheckbox",
                    # Translators: label of the checkbox that turns the add-on on or off.
                    label=_("Enable audio themes"),
                    description=_(
                        "Unchecked, the add-on goes silent and NVDA speaks with its own voice alone."
                    ),
                ),
                BasicOption(
                    attribute="basicThemeChoice",
                    key="active_theme",
                    kind=THEME,
                    mirror="installedThemesChoice",
                    # Translators: label of the theme choice on the basic settings page.
                    label=_("Select theme:"),
                    description=_(
                        "The set of sounds that gives every element its own voice."
                    ),
                ),
                BasicOption(
                    attribute="basicVolumeSlider",
                    key="volume",
                    kind=VOLUME,
                    mirror="volumeSlider",
                    # Translators: label of the volume slider on the basic settings page.
                    label=_("Audio themes volume:"),
                    description=_(
                        "How loud the add-on's sounds are, apart from the speech; "
                        "it does nothing while the sounds follow the speech volume."
                    ),
                ),
            ),
        ),
        BasicGroup(
            # Translators: title of the second group on the basic settings page.
            _("What you hear while you move"),
            (
                BasicOption(
                    attribute="basicRoleSoundsCheckbox",
                    key="document_role_sounds",
                    kind=CHECK,
                    mirror="documentRoleSoundsCheckbox",
                    label=_("Play a sound for every role inside documents and web pages"),
                    description=_(
                        "A different sound for each element: button, link, check box, heading."
                    ),
                ),
                BasicOption(
                    attribute="basicArrowNavCheckbox",
                    key="arrow_nav_sounds",
                    kind=CHECK,
                    mirror="arrowNavSoundsCheckbox",
                    label=_("Play theme sounds during arrow navigation"),
                    description=_(
                        "A short tone with every line you move through with the arrow keys."
                    ),
                ),
                BasicOption(
                    attribute="basicMouseCheckbox",
                    key="mouse_sounds_enabled",
                    kind=CHECK,
                    mirror="mouseSoundsCheckbox",
                    label=_("Play theme sounds when hovering with the mouse"),
                    # The add-on only plays a sound here; it never stops NVDA
                    # from reading the element's name.  The old line promised
                    # exactly that ("instead of reading its name"), which the
                    # mouse handler at __init__.py:2306 never does.
                    description=_(
                        "A tone when the mouse rests on an element, in addition to "
                        "NVDA reading its name."
                    ),
                ),
            ),
        ),
        BasicGroup(
            # Translators: title of the third group on the basic settings page.
            _("What you hear while you read and write"),
            (
                BasicOption(
                    attribute="basicSayAllCheckbox",
                    key="use_in_say_all",
                    kind=CHECK,
                    mirror="useInSayAllCheckbox",
                    # The setting is one key (use_in_say_all) and it gates both
                    # halves: role names and theme sounds.  The label named one
                    # and the line named the other, so neither described it.
                    label=_("Keep roles and theme sounds during say all"),
                    description=_(
                        "Role names and element sounds both keep going while NVDA "
                        "reads a page straight through."
                    ),
                ),
                BasicOption(
                    attribute="basicTypingCheckbox",
                    key="typing_sounds",
                    kind=CHECK,
                    mirror="typingSoundsCheckbox",
                    label=_("Enable typing sounds"),
                    description=_(
                        "A soft click with every letter, and a different tone for Space and Enter."
                    ),
                ),
            ),
        ),
    )


def basic_options() -> tuple[BasicOption, ...]:
    """Every control of the page, flattened, in focus order."""
    return tuple(option for group in basic_page_groups() for option in group.options)


def voice_guide_available() -> bool:
    """Whether the simple setup guide is part of this build.

    It is: the button at the end of the page opens ``wizard.open_wizard()``.
    The switch stays because the panel reads it rather than the button label,
    so a build without the guide leaves the button visible and unavailable
    instead of dead.
    """
    return VOICE_GUIDE_AVAILABLE
