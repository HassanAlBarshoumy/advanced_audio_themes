# coding: utf-8


# This file is covered by the GNU General Public License.

from __future__ import annotations
import builtins
import wx
import os
import json
import random
import threading
import zipfile
import logging
import time as _time
from typing import ClassVar, Any

import controlTypes
import config
import nvwave
import ui

from .handler import AudioThemesHandler, notify_theme_changed, THEMES_DIR, _get_blacklisted_roles, theme_roles, role_int_to_name, SpecialProps, SUPPORTED_FILE_TYPES, conf_str, validate_archive, safe_extract_archive, ARCHIVE_CONFIG_MAX_ENTRIES, ARCHIVE_CONFIG_MAX_TOTAL_BYTES, ARCHIVE_MAX_FILE_BYTES
from .handler import (
	BUNDLED_TYPING_SOUNDS_DIR,
	DEFAULT_TYPING_PACK,
	THEME_TYPING_PACK,
	TYPING_SOUNDS_DIR,
	TYPING_SOUND_SOURCE_LABELS,
	TYPING_SOUND_SOURCE_PACK,
	TYPING_SOUND_SOURCE_THEME,
	TYPING_SOUND_SOURCES,
	active_theme_after_removal,
	list_typing_sound_packs,
	normalize_typing_sound_source,
	resolve_typing_sound_dirs,
	apply_quality_level,
	QUALITY_UNSPOKEN_KEYS,
)
from .update_checker import check_for_updates
from .frenzy import _DEFAULT_DUCKING_CATEGORIES
from .utils import write_theme_choice_to_base as _theme_choice
log = logging.getLogger(__name__)

import addonHandler
try:
    addonHandler.initTranslation()
except AttributeError:
    log.debug("AudioThemes: swallowed AttributeError in settings")

# ``initTranslation`` installs the catalogue function in ``builtins``, not in this
# module, so a module-level ``_`` is bound here once.  The settings labels are
# built when the panel opens, but the same name must also resolve inside every
# method, and a later add-on replacing the builtin must not take them away.
if not hasattr(builtins, "_"):
    def _(message: str) -> str:
        return message
else:
    _ = getattr(builtins, "_")
from gui.settingsDialogs import SettingsPanel

# One label for "the theme's own typing sounds", shared by the global mode
# choice and the per-app override, so the same concept reads the same
# everywhere.  Only values are stored, never this translated label.
_THEME_TYPING_LABEL = TYPING_SOUND_SOURCE_LABELS[TYPING_SOUND_SOURCE_THEME]

# Theme preview: preferred stems and the order to prefer extensions when a
# theme ships several formats of the same sound (WAV is the lightest and plays
# through nvwave directly; FLAC/OGG/MP3/... go through the addon pipeline).
_PREVIEW_STEMS = ("button", "link", "checkbox")
_PREVIEW_EXT_PRIORITY = {ext: i for i, ext in enumerate(
    ("wav", "flac", "ogg", "mp3", "m4a", "aac", "opus", "wma", "mp2", "ac3")
)}


def _replace_rules_file_from_package(data: bytes, rules_path: str) -> None:
    """Put an imported rules file in place without risking the user's own.

    A package that carries a damaged rules file used to overwrite the working
    rules with it: the bytes went straight over the file, before anything had
    checked that they were a rules list at all. The content is validated
    first, the file that is there is kept as <name>.backup, and the new bytes
    are written beside it and swapped in, so a failed write leaves the
    original exactly as it was.

    Raises ValueError with a translatable message when the package's rules are
    not a rules list, and OSError when the file cannot be backed up or written.
    """
    try:
        parsed = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise ValueError(_("File does not contain a valid rules list")) from error
    if not isinstance(parsed, list):
        raise ValueError(_("File does not contain a valid rules list"))
    if os.path.exists(rules_path):
        with open(rules_path, "rb") as source, open(rules_path + ".backup", "wb") as target:
            target.write(source.read())
    temp_path = rules_path + ".tmp-import"
    try:
        with open(temp_path, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, rules_path)
    except OSError:
        try:
            os.remove(temp_path)
        except OSError:
            log.debug("AudioThemes: could not remove %s", temp_path, exc_info=True)
        raise


def _pick_preview_file(theme_dir: str) -> Any:
    """Pick the audio file to preview for a theme directory.

    Returns None when the directory is unreadable or contains no supported
    audio file. Prefers a recognizable control sound (button/link/checkbox),
    then WAV over other formats of the same sound, then any supported file.
    """
    try:
        files = [f for f in os.listdir(theme_dir)
                 if os.path.splitext(f)[1].lower().lstrip('.') in SUPPORTED_FILE_TYPES]
    except OSError:
        return None
    if not files:
        return None

    def _sort_key(name: str) -> tuple[int, str]:
        ext = os.path.splitext(name)[1].lower().lstrip('.')
        return (_PREVIEW_EXT_PRIORITY.get(ext, 99), name.lower())

    files.sort(key=_sort_key)
    for stem in _PREVIEW_STEMS:
        for f in files:
            if os.path.splitext(f)[0].lower() == stem:
                return os.path.join(theme_dir, f)
    return os.path.join(theme_dir, files[0])


def _play_preview_audio(path: str) -> None:
    """Play a preview audio file through the lightest available player.

    WAV goes through NVDA's own player (fast). FLAC/OGG/MP3/... go through the
    addon's native decode pipeline, because nvwave only understands WAV.
    """
    ext = os.path.splitext(path)[1].lower().lstrip('.')
    if ext == "wav":
        try:
            nvwave.playWaveFile(path, asynchronous=True)
            return
        except Exception as e:
            logging.getLogger("audiothemes").error(f"AudioThemes Error: {e}", exc_info=True)
    try:
        from . import GlobalPlugin as _at_plugin
        handler = getattr(_at_plugin, "_instance_handler", None)
        player = getattr(handler, "player", None) if handler is not None else None
        if player is None and handler is not None and hasattr(handler, "_ensure_player"):
            try:
                player = handler._ensure_player()
            except Exception:
                player = None
        if player is not None and hasattr(player, "play_file"):
            player.play_file(path)
    except Exception as e:
        logging.getLogger("audiothemes").error(f"AudioThemes Error: {e}", exc_info=True)


_AccessibleBase: Any = getattr(wx, "Accessible", None)

if _AccessibleBase is not None:

    class _FormattedSliderAccessible(_AccessibleBase):
        """Report a slider's real value instead of its raw 0-100 step.

        A screen reader announces the slider position (e.g. "20") from the
        accessible value. The value the user actually set lives in a separate
        StaticText that is never spoken while adjusting, so this override
        returns the same formatted text the label shows (e.g. "0.020" or
        "3 dB").
        """

        def __init__(self, window: Any, formatter: Any) -> None:
            super().__init__(window)
            self._formatter = formatter

        def GetValue(self, childId: int) -> Any:
            if childId != 0:
                return (wx.ACC_NOT_IMPLEMENTED, "")
            try:
                return (wx.ACC_OK, self._formatter())
            except Exception:
                log.debug("AudioThemes: could not format a slider value", exc_info=True)
                return (wx.ACC_NOT_IMPLEMENTED, "")

else:
    # wxWidgets built without USE_ACCESSIBILITY: keep the raw numeric value.
    _FormattedSliderAccessible = None  # type: ignore[misc,assignment]  # the class is defined only when wx has it


def _announce_slider_value(slider: Any, formatter: Any) -> None:
    """Make a slider speak its real value (units included) while adjusting."""
    if _FormattedSliderAccessible is None:
        return
    try:
        accessible = _FormattedSliderAccessible(slider, formatter)
        # SetAccessible hands the object to wxWidgets, which deletes it with
        # the window. The Python overrides (GetValue) live in the Python
        # object though, so it must stay referenced while the window lives;
        # otherwise a screen reader call would reach a freed Python object.
        slider._audiothemes_accessible = accessible
        slider.SetAccessible(accessible)
    except Exception:
        log.debug("AudioThemes: could not attach the slider value formatter", exc_info=True)


class DummyEvent:
    def __init__(self, is_checked: bool) -> None:
        self._is_checked = is_checked

    def IsChecked(self) -> bool:
        return self._is_checked

class RoleSelectionDialog(wx.Dialog):
    def __init__(self, parent: Any) -> None:
        super(RoleSelectionDialog, self).__init__(parent, title=_("Select Spoken Roles"))
        mainSizer = wx.BoxSizer(wx.VERTICAL)
        
        # Translators: label for the list of roles to select which ones are spoken
        label = wx.StaticText(self, label=_("Select the roles you want NVDA to speak (if the global speak roles setting is enabled):"))
        mainSizer.Add(label, 0, wx.ALL | wx.EXPAND, 10)
        
        self.rolesListBox = wx.ListView(self, style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.LC_NO_HEADER, name=_("Roles"))
        self.rolesListBox.EnableCheckBoxes(True)
        self.rolesListBox.InsertColumn(0, _("Roles"), width=360)
        mainSizer.Add(self.rolesListBox, 1, wx.ALL | wx.EXPAND, 10)
        
        self.role_ids = []
        blacklisted = getattr(parent, 'blacklisted_roles', _get_blacklisted_roles())
        
        idx = 0
        for role_id, role_label in controlTypes.roleLabels.items():
            if role_id >= 10000:  # Skip states (STATE_OFFSET in handler)
                continue
            self.role_ids.append(role_id)
            self.rolesListBox.InsertItem(idx, role_label)
            if role_id not in blacklisted:
                self.rolesListBox.CheckItem(idx, True)
            idx += 1
        # Add emoji role
        self.role_ids.append(SpecialProps.emoji)
        self.rolesListBox.InsertItem(idx, _("Emoji Sound"))
        if SpecialProps.emoji not in blacklisted:
            self.rolesListBox.CheckItem(idx, True)
                
        # Select All / Deselect All buttons
        btnSizer = wx.BoxSizer(wx.HORIZONTAL)
        selectAllBtn = wx.Button(self, label=_("Select All"))
        selectAllBtn.Bind(wx.EVT_BUTTON, lambda e: self.toggleAll(True))
        deselectAllBtn = wx.Button(self, label=_("Deselect All"))
        deselectAllBtn.Bind(wx.EVT_BUTTON, lambda e: self.toggleAll(False))
        btnSizer.Add(selectAllBtn, 0, wx.RIGHT, 5)
        btnSizer.Add(deselectAllBtn, 0)
        mainSizer.Add(btnSizer, 0, wx.ALL | wx.ALIGN_CENTER, 10)
        
        # Standard buttons
        stdBtns = self.CreateButtonSizer(wx.OK | wx.CANCEL)
        mainSizer.Add(stdBtns, 0, wx.ALL | wx.ALIGN_RIGHT, 10)
        
        self.SetSizer(mainSizer)
        self.SetMinSize((400, 500))
        self.Fit()
        
    def toggleAll(self, state: bool) -> None:
        for i in range(self.rolesListBox.GetItemCount()):
            self.rolesListBox.CheckItem(i, state)
            
    def getBlacklistedRoles(self) -> Any:
        blacklisted = []
        for i in range(self.rolesListBox.GetItemCount()):
            if not self.rolesListBox.IsItemChecked(i):
                blacklisted.append(self.role_ids[i])
        return blacklisted

class AudioThemesSettingsPanel(SettingsPanel):
    # Translators: Title for the settings panel in NVDA's multi-category settings
    title = _("Advanced Audio Themes")

    def makeSettings(self, settingsSizer: Any) -> None:
        # The values the dialog opened with: postSave compares against these.
        self._settings_signature = None
        self.notebook = wx.Notebook(self)

        # Tab 0: Basic — the eight controls most days need, and the page the
        # dialog opens on.  The page itself is filled in last (setupBasicPage),
        # because each of its controls drives the control of the same setting
        # on an advanced tab, so those have to exist first.
        self.basicPage = wx.ScrolledWindow(
            self.notebook, style=wx.VSCROLL | wx.TAB_TRAVERSAL
        )
        self.basicPage.SetScrollRate(0, 20)
        # Translators: title of the first tab, the one with the basic controls.
        self.notebook.AddPage(self.basicPage, _("Basic"))

        # Tab 1: General Settings
        self.generalPage = wx.Panel(self.notebook)
        self.setupGeneralPage(self.generalPage)
        self.notebook.AddPage(self.generalPage, _("General"))

        # Tab 1.5: Audio Engine Settings
        # Scrolled, because this is the longest tab: with a large font or a
        # small screen the last group would otherwise be cut off with no way
        # to reach it.
        self.audioEnginePage = wx.ScrolledWindow(
            self.notebook, style=wx.VSCROLL | wx.TAB_TRAVERSAL
        )
        self.audioEnginePage.SetScrollRate(0, 20)
        self.setupAudioEnginePage(self.audioEnginePage)
        self.notebook.AddPage(self.audioEnginePage, _("Audio Engine"))

        # Tab 2: Reverb Settings
        self.reverbPage = wx.Panel(self.notebook)
        self.setupReverbPage(self.reverbPage)
        self.notebook.AddPage(self.reverbPage, _("Reverb"))

        # Tab 3: Audio Formats and FFmpeg
        self.audioFormatsPage = wx.Panel(self.notebook)
        self.setupAudioFormatsPage(self.audioFormatsPage)
        self.notebook.AddPage(self.audioFormatsPage, _("Audio Formats"))

        # Tab 4: Earcons and Speech Rules (lazy loaded)
        self._rulesPage: Any = None
        self._rulesLoaded = False
        self.rulesPage = wx.Panel(self.notebook)
        self.notebook.AddPage(self.rulesPage, _("Earcons & Speech Rules"))

        # Tab 5: Miscellaneous
        self.miscPage = wx.Panel(self.notebook)
        self.setupMiscPage(self.miscPage)
        self.notebook.AddPage(self.miscPage, _("Miscellaneous"))

        # Tab 5: Speech Order (Control Type Before Label) — per-role grid lazy loaded
        self._speechOrderLoaded = False
        self.speechOrderPage = wx.Panel(self.notebook)
        self.setupSpeechOrderPage(self.speechOrderPage)
        self.notebook.AddPage(self.speechOrderPage, _("Speech Order"))

        # Tab 6: App Profiles
        self.appProfilesPage = wx.Panel(self.notebook)
        self.setupAppProfilesPage(self.appProfilesPage)
        self.notebook.AddPage(self.appProfilesPage, _("App Profiles"))

        # Tab 7: QuickSearch Websites & Bookmarks (lazy loaded)
        self._quickJumpPage: Any = None
        self._quickJumpLoaded = False
        self.quickJumpPage = wx.Panel(self.notebook)
        self.notebook.AddPage(self.quickJumpPage, _("QuickSearch & Bookmarks"))

        # Tab 8: First/Last item detection
        self.firstLastPage = wx.Panel(self.notebook)
        self.setupFirstLastPage(self.firstLastPage)
        self.notebook.AddPage(self.firstLastPage, _("First/Last Item"))

        # Tab 9: System Status Sounds
        self.sysStatusPage = wx.Panel(self.notebook)
        self.setupSystemStatusPage(self.sysStatusPage)
        self.notebook.AddPage(self.sysStatusPage, _("System Status"))

        # Tab 10: Clipboard Announcements
        self.clipboardPage = wx.Panel(self.notebook)
        self.setupClipboardPage(self.clipboardPage)
        self.notebook.AddPage(self.clipboardPage, _("Clipboard"))

        # Tab 11: Emoji Settings
        self.emojiPage = wx.Panel(self.notebook)
        self.setupEmojiPage(self.emojiPage)
        self.notebook.AddPage(self.emojiPage, _("Emoji"))

        self.setupBasicPage(self.basicPage)

        settingsSizer.Add(self.notebook, 1, wx.EXPAND | wx.ALL, 5)

        self.notebook.Bind(wx.EVT_NOTEBOOK_PAGE_CHANGED, self._onLazyLoadTab)

        self._initialize_at_state()
        self._maintain_state()
        # The values the dialog opened with, taken after every page is built:
        # postSave compares against these and does nothing when they are the
        # same, so opening and confirming the dialog no longer re-applies the
        # whole configuration.
        self._settings_signature = self._settings_signature_now()

    # ── Basic tab ────────────────────────────────────────────────────────
    #
    # The page is a view over settings that already exist: every control here
    # moves the control of the same setting on an advanced tab, and the
    # advanced tabs stay the single source of truth.  See basicPage.py for why
    # the page is grouped by what the user hears.

    def setupBasicPage(self, page: Any) -> None:
        """Tab 0: the eight controls most days need, grouped by what is heard."""
        from .basicPage import basic_page_groups, voice_guide_available

        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(
            # Translators: the first line of the basic settings page.
            wx.StaticText(page, -1, _(
                "Eight controls, one line each on what you will hear. "
                "Everything else is in the tabs that follow."
            )),
            0, wx.ALL, 10,
        )
        for group in basic_page_groups():
            groupBox = wx.StaticBox(page, -1, group.title)
            groupSizer = wx.StaticBoxSizer(groupBox, wx.VERTICAL)
            for option in group.options:
                self._build_basic_option(page, groupSizer, option)
            sizer.Add(groupSizer, 0, wx.EXPAND | wx.ALL, 10)

        # The guide is a modal dialog of its own (wizard.py).  Its button ends
        # the page, and voice_guide_available() decides whether it can be
        # pressed, so a build without the guide keeps the button visible and
        # unavailable, which a screen reader announces.
        guideSizer = wx.BoxSizer(wx.HORIZONTAL)
        # Translators: label of the button that starts the simple setup guide.
        self.voiceGuideButton = wx.Button(
            page, -1, _("Simple setup guide"), name=_("Simple setup guide")
        )
        self.voiceGuideButton.Enable(voice_guide_available())
        self.voiceGuideButton.Bind(wx.EVT_BUTTON, self.onVoiceGuide)
        guideSizer.Add(self.voiceGuideButton, 0, wx.ALL, 5)
        sizer.Add(guideSizer, 0, wx.LEFT | wx.RIGHT | wx.TOP, 10)
        sizer.Add(
            # Translators: what the simple setup guide will do, under its button.
            wx.StaticText(page, -1, _(
                "The simple setup guide asks one question about each of these eight "
                "controls, and sets them as you answer."
            )),
            0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10,
        )
        page.SetSizer(sizer)

    def _build_basic_option(self, page: Any, sizer: Any, option: Any) -> None:
        """Build one control of the basic page, plus the line about its sound."""
        from .basicPage import CHECK, THEME

        # The label and the line together are the control's name, so a screen
        # reader says what the option will sound like when it lands on it; the
        # line is also added below as visible text, so a sighted reader sees
        # the same thing a screen reader user hears.
        spoken = option.spoken_name
        if option.kind == CHECK:
            control = wx.CheckBox(page, -1, option.label, name=spoken)
            control.Bind(
                wx.EVT_CHECKBOX,
                lambda event, o=option: self._on_basic_check_changed(o, event),
            )
            sizer.Add(control, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 5)
        elif option.kind == THEME:
            row = wx.BoxSizer(wx.HORIZONTAL)
            row.Add(
                wx.StaticText(page, -1, option.label),
                0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10,
            )
            control = wx.Choice(page, -1, name=spoken)
            control.Bind(
                wx.EVT_CHOICE,
                lambda event, o=option: self._on_basic_theme_changed(o, event),
            )
            row.Add(control, 1, wx.EXPAND)
            sizer.Add(row, 0, wx.EXPAND | wx.ALL, 5)
        else:
            row = wx.BoxSizer(wx.HORIZONTAL)
            row.Add(
                wx.StaticText(page, -1, option.label),
                0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10,
            )
            control = wx.Slider(page, -1, minValue=0, maxValue=100, name=spoken)
            control.Bind(
                wx.EVT_SLIDER,
                lambda event, o=option: self._on_basic_volume_changed(o, event),
            )
            # The slider speaks its own value as a percentage while it moves.
            _announce_slider_value(control, lambda slider=control: "%d%%" % slider.GetValue())
            row.Add(control, 1, wx.EXPAND)
            sizer.Add(row, 0, wx.EXPAND | wx.ALL, 5)
        setattr(self, option.attribute, control)
        sizer.Add(
            wx.StaticText(page, -1, option.description),
            0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 5,
        )

    def _on_basic_check_changed(self, option: Any, event: Any) -> None:
        """A switch on the basic page: move the advanced control, then act."""
        source = getattr(self, option.mirror)
        source.SetValue(event.IsChecked())
        self._run_basic_side_effect(option)

    def _on_basic_theme_changed(self, option: Any, event: Any) -> None:
        """A theme chosen on the basic page: the advanced choice follows it."""
        self.installedThemesChoice.SetSelection(self.basicThemeChoice.GetSelection())
        # The advanced control's own handler enables About/Remove and plays the
        # theme's preview sound, so a theme picked here is heard at once.
        self.onThemeSelectionChanged(None)

    def _on_basic_volume_changed(self, option: Any, event: Any) -> None:
        self.volumeSlider.SetValue(self.basicVolumeSlider.GetValue())

    def _run_basic_side_effect(self, option: Any) -> None:
        """Run what the advanced control's own handler would have run.

        Setting the advanced control's value does not fire its event, so the
        few handlers that keep the dialog's other controls in step are called
        here, exactly as that control would have called them.
        """
        if option.mirror == "enableThemesCheckbox":
            self._on_enable_themes_changed(
                DummyEvent(self.enableThemesCheckbox.IsChecked())
            )
        elif option.mirror == "typingSoundsCheckbox":
            self._update_typing_controls()
        elif option.mirror == "mouseSoundsCheckbox":
            self._update_mouse_controls()

    def _sync_basic_from_general(self) -> None:
        """Show on the basic page what the advanced controls hold now."""
        from .basicPage import THEME, basic_options

        self._refresh_basic_theme_choice()
        for option in basic_options():
            if option.kind == THEME:
                # Handled by _refresh_basic_theme_choice: the theme list itself
                # has to be rebuilt, not only its selection.
                continue
            control = getattr(self, option.attribute, None)
            source = getattr(self, option.mirror, None)
            if control is None or source is None:
                continue
            control.SetValue(source.GetValue())
        self._update_volume_enabled()

    def _refresh_basic_theme_choice(self) -> None:
        """Rebuild the basic theme choice from the list the advanced tab holds."""
        choice = getattr(self, "basicThemeChoice", None)
        if choice is None:
            return
        choice.Clear()
        for theme in self.audio_themes:
            choice.Append(theme.name)
        index = self.installedThemesChoice.GetSelection()
        if index != wx.NOT_FOUND and 0 <= index < len(self.audio_themes):
            choice.SetSelection(index)

    def _update_volume_enabled(self) -> None:
        """One switch decides whether either volume slider can be moved."""
        enabled = not self.useSynthVolumeCheckbox.IsChecked()
        self.volumeSlider.Enable(enabled)
        basic = getattr(self, "basicVolumeSlider", None)
        if basic is not None:
            basic.Enable(enabled)

    def onVoiceGuide(self, event: Any) -> None:
        """Open the first-time setup guide.

        The guide writes the same configuration keys this panel edits, so the
        page's own controls are re-read afterwards and show what it changed.
        """
        from .wizard import open_wizard

        open_wizard(self)
        try:
            self._sync_basic_from_general()
        except Exception:
            log.debug("AudioThemes: could not refresh the basic page after the guide", exc_info=True)

    def setupGeneralPage(self, page: Any) -> None:
        # Translators: label for the checkbox to enable or disable audio themes
        self.enableThemesCheckbox = wx.CheckBox(page, -1, _("Enable audio themes"))
        self.innerPanel = innerPanel = wx.Panel(page)
        self.themePanel = themePanel = wx.Panel(innerPanel)
        # Translators: label for a combobox containing a list of installed audio themes
        installedThemesLabel = wx.StaticText(themePanel, -1, _("Select theme:"))
        self.installedThemesChoice = wx.Choice(themePanel, -1, name=_("Select theme"))
        # Translators: label for a button to show info about an audio theme
        self.aboutThemeButton = wx.Button(themePanel, -1, _("&About"))
        # Translators: label for a button to remove an audio theme
        self.removeThemeButton = wx.Button(themePanel, -1, _("&Remove"))
        # Translators: label for a button to add a new audio theme
        self.addThemeButton = wx.Button(themePanel, -1, _("Add &New..."))
        # Translators: label for a button to open the themes store
        self.storeThemeButton = wx.Button(themePanel, -1, _("Themes Store"))
        # Translators: label for a button to open the Theme Studio
        self.blenderThemeButton = wx.Button(themePanel, -1, _("Theme Studio"))
        # Translators: label for a button that opens the optional sounds downloader
        self.optionalPacksButton = wx.Button(themePanel, -1, _("Optional &sounds"))
        # Translators: label for a button to preview the selected theme
        self.previewThemeButton = wx.Button(themePanel, -1, _("P&review"))
        # Translators: label for a checkbox to toggle the 3D mode
        self.play3dCheckbox = wx.CheckBox(themePanel, -1, _("Play sounds in 3D mode"))
        # Translators: label for the combo box that chooses the audio beacon shortcut
        beaconGestureLabel = wx.StaticText(themePanel, -1, _("Audio beacon shortcut:"))
        self.beaconGestureChoice = wx.Choice(themePanel, -1, choices=[
            _("NVDA+Alt+B (keeps NVDA+Shift+B for the battery report)"),
            _("NVDA+Shift+B (replaces NVDA's battery report)"),
            _("No shortcut (use the command layer, NVDA+Shift+A then a)"),
        ], name=_("Audio beacon shortcut"))
        # Translators: label for a checkbox to toggle the speaking of object role
        self.speakRoleCheckbox = wx.CheckBox(
            themePanel, -1, _("Speak roles such as button, edit box, link, etc.")
        )
        # Translators: label for a checkbox that keeps role names and theme sounds going during say all
        # Same wording as the Basic tab: the key gates role names and theme
        # sounds together (handler.py:2574, unspoken/__init__.py:1287), so a
        # label naming only one of them was wrong in both places.
        self.useInSayAllCheckbox = wx.CheckBox(
            themePanel, -1, _("Keep roles and theme sounds during say all")
        )
        # Translators: label for a checkbox to toggle whether the volume of this add-on should follow the synthesizer volume
        self.useSynthVolumeCheckbox = wx.CheckBox(
            themePanel, -1, _("Use speech synthesizer volume")
        )
        # Translators: label for a slider to set the volume of this add-on
        volumeLabel = wx.StaticText(themePanel, -1, _("Audio themes volume:"))
        self.volumeSlider = wx.Slider(
            themePanel, -1, minValue=0, maxValue=100, name=_("Audio themes volume")
        )
        themeSizer = wx.BoxSizer(wx.VERTICAL)
        themesListSizer = wx.BoxSizer(wx.HORIZONTAL)
        themesListSizer.AddMany(
            [
                (installedThemesLabel, 1, wx.LEFT | wx.TOP | wx.BOTTOM, 10),
                (self.installedThemesChoice, 2, wx.EXPAND | wx.ALL, 10),
            ]
        )
        actionSizer = wx.BoxSizer(wx.HORIZONTAL)
        actionSizer.AddMany(
            [
                (self.aboutThemeButton, 1, wx.ALL, 5),
                (self.removeThemeButton, 1, wx.ALL, 5),
                (self.addThemeButton, 1, wx.ALL, 5),
                (self.previewThemeButton, 1, wx.ALL, 5),
                (self.storeThemeButton, 1, wx.ALL, 5),
                (self.optionalPacksButton, 1, wx.ALL, 5),
                (self.blenderThemeButton, 1, wx.ALL, 5),
            ]
        )
        themeSizer.AddMany(
            [(themesListSizer, 1, wx.EXPAND, 10), (actionSizer, 1, wx.ALIGN_CENTER, 10)]
        )
        themeSizer.AddSpacer(10)
        # Audio Ducking
        self.audioDuckingCheckbox = wx.CheckBox(themePanel, -1, _("Audio Ducking (lower volume when NVDA speaks)"))
        self.duckingCategoriesBtn = wx.Button(themePanel, -1, _("Ducking categories..."))
        self.duckingCategoriesBtn.Bind(wx.EVT_BUTTON, self.onDuckingCategories)
        self.duckingVolLabel = wx.StaticText(themePanel, -1, _("Ducked Volume (%):"))
        self.audioDuckingVolumeSlider = wx.Slider(themePanel, -1, minValue=1, maxValue=100, name=_("Ducked Volume"))
        
        # Speak Roles Checkbox (alone)
        # Say All Roles Sizer
        sayAllRolesSizer = wx.BoxSizer(wx.HORIZONTAL)
        sayAllRolesSizer.Add(self.useInSayAllCheckbox, 0, wx.ALIGN_CENTER_VERTICAL)
        self.selectRolesButton = wx.Button(themePanel, -1, _("Select Roles..."))
        self.selectRolesButton.Bind(wx.EVT_BUTTON, self.onSelectRoles)
        sayAllRolesSizer.Add(self.selectRolesButton, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 10)
        
        themeSizer.AddMany(
            [
                (self.play3dCheckbox, 0, wx.ALL, 5),
                (beaconGestureLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 10),
                (self.beaconGestureChoice, 0, wx.EXPAND | wx.BOTTOM | wx.LEFT | wx.RIGHT, 5),
                (self.speakRoleCheckbox, 0, wx.ALL, 5),
                (sayAllRolesSizer, 0, wx.ALL, 5),
                (self.useSynthVolumeCheckbox, 0, wx.ALL, 5),
                (volumeLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 10),
                (self.volumeSlider, 0, wx.BOTTOM | wx.LEFT | wx.RIGHT, 5),
                (self.audioDuckingCheckbox, 0, wx.ALL, 5),
                (self.duckingCategoriesBtn, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 5),
                (self.duckingVolLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 10),
                (self.audioDuckingVolumeSlider, 0, wx.BOTTOM | wx.LEFT | wx.RIGHT, 5),
            ]
        )
        
        # First/Last item fallback controls
        # Build role list for custom selectors (exclude first/last to avoid circular refs)
        self.fl_choices = []
        self.fl_names = []
        for r_int, r_label in theme_roles.items():
            if r_int in (SpecialProps.first, SpecialProps.last):
                continue
            r_name = role_int_to_name.get(r_int)
            if r_name:
                self.fl_choices.append(r_label)
                self.fl_names.append(r_name)
        # Translators: label for a combobox to choose first/last item fallback behavior
        flLabel = wx.StaticText(themePanel, -1, _("When no sound for first/last item:"))
        self.firstlastFallbackChoice = wx.Choice(themePanel, -1, choices=[
            _("Play the item's role sound"),
            _("Don't play any sound"),
            _("Play the first available sound"),
            _("Use custom role sounds"),
        ], name=_("First/Last item fallback"))
        themeSizer.Add(flLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 10)
        themeSizer.Add(self.firstlastFallbackChoice, 0, wx.EXPAND | wx.BOTTOM | wx.LEFT | wx.RIGHT, 5)
        # Custom role selectors for first and last
        self.firstRoleLabel = wx.StaticText(themePanel, -1, _("First item sound:"))
        self.firstRoleChoice = wx.Choice(themePanel, -1, choices=self.fl_choices, name=_("First item fallback role"))
        self.lastRoleLabel = wx.StaticText(themePanel, -1, _("Last item sound:"))
        self.lastRoleChoice = wx.Choice(themePanel, -1, choices=self.fl_choices, name=_("Last item fallback role"))
        themeSizer.Add(self.firstRoleLabel, 0, wx.LEFT | wx.RIGHT, 10)
        themeSizer.Add(self.firstRoleChoice, 0, wx.EXPAND | wx.BOTTOM | wx.LEFT | wx.RIGHT, 5)
        themeSizer.Add(self.lastRoleLabel, 0, wx.LEFT | wx.RIGHT, 10)
        themeSizer.Add(self.lastRoleChoice, 0, wx.EXPAND | wx.BOTTOM | wx.LEFT | wx.RIGHT, 5)
        self.Bind(wx.EVT_CHOICE, self._on_fl_fallback_changed, self.firstlastFallbackChoice)

        # General fallback controls
        # Translators: label for a combobox to choose fallback behavior when no sound is found for any role
        gfLabel = wx.StaticText(themePanel, -1, _("When no sound is found for a role or state:"))
        self.generalFallbackChoice = wx.Choice(themePanel, -1, choices=[
            _("Play the object's role sound"),
            _("Don't play any sound"),
            _("Play the first available sound"),
            _("Use custom role sound"),
        ], name=_("General fallback"))
        themeSizer.Add(gfLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 10)
        themeSizer.Add(self.generalFallbackChoice, 0, wx.EXPAND | wx.BOTTOM | wx.LEFT | wx.RIGHT, 5)
        self.generalRoleLabel = wx.StaticText(themePanel, -1, _("Fallback sound:"))
        self.generalRoleChoice = wx.Choice(themePanel, -1, choices=self.fl_choices, name=_("General fallback role"))
        themeSizer.Add(self.generalRoleLabel, 0, wx.LEFT | wx.RIGHT, 10)
        themeSizer.Add(self.generalRoleChoice, 0, wx.EXPAND | wx.BOTTOM | wx.LEFT | wx.RIGHT, 5)
        self.Bind(wx.EVT_CHOICE, self._on_general_fallback_changed, self.generalFallbackChoice)

        # State sounds toggle
        # Translators: checkbox for whether state sounds suppress the role sound
        self.stateSoundsSuppressCheckbox = wx.CheckBox(themePanel, -1, _("State sounds suppress the role sound"))
        themeSizer.Add(self.stateSoundsSuppressCheckbox, 0, wx.TOP | wx.LEFT | wx.RIGHT, 10)

        # Speak states toggle (borrowed from NavigationSounds' "say states").
        # Translators: label for a checkbox to toggle the speaking of object states
        self.speakStatesCheckbox = wx.CheckBox(
            themePanel, -1, _("Speak states such as checked, expanded, selected etc.")
        )
        themeSizer.Add(self.speakStatesCheckbox, 0, wx.TOP | wx.LEFT | wx.RIGHT, 10)

        # Mouse hover + arrow navigation switches (borrowed from NavigationSounds)
        # Translators: checkbox to toggle playing theme sounds when hovering with the mouse
        self.mouseSoundsCheckbox = wx.CheckBox(themePanel, -1, _("Play theme sounds when hovering with the mouse"))
        mouseDelaySizer = wx.BoxSizer(wx.HORIZONTAL)
        # Translators: label for the mouse hover delay spinner
        mouseDelayLabel = wx.StaticText(themePanel, -1, _("Mouse hover delay (ms):"))
        self.mouseHoverDelaySpin = wx.SpinCtrl(themePanel, -1, min=0, max=2000, initial=0, name=_("Mouse hover delay"))
        mouseDelaySizer.Add(mouseDelayLabel, 0, wx.ALIGN_CENTER_VERTICAL)
        mouseDelaySizer.Add(self.mouseHoverDelaySpin, 0, wx.LEFT, 10)
        # Translators: checkbox to toggle playing theme sounds while navigating with the arrow keys
        self.arrowNavSoundsCheckbox = wx.CheckBox(themePanel, -1, _("Play theme sounds during arrow navigation"))
        # Event-driven navigation engine (browse mode) + optional physical-caret
        # sounds inside text fields.
        browseEngineSizer = wx.BoxSizer(wx.HORIZONTAL)
        # Translators: label for the browser navigation engine choice
        browseEngineLabel = wx.StaticText(themePanel, -1, _("Browser navigation engine:"))
        # Translators: choices for the browser navigation engine
        self.browseNavEngineChoice = wx.Choice(
            themePanel, -1,
            choices=[_("Event-driven (recommended)"), _("Polling timer (legacy)")],
            name=_("Browser navigation engine"),
        )
        browseEngineSizer.Add(browseEngineLabel, 0, wx.ALIGN_CENTER_VERTICAL)
        browseEngineSizer.Add(self.browseNavEngineChoice, 0, wx.LEFT, 10)
        # Translators: label for the text-field caret sound choice
        caretSizer = wx.BoxSizer(wx.HORIZONTAL)
        caretLabel = wx.StaticText(themePanel, -1, _("Sounds when the caret moves in text fields:"))
        # Translators: choices for the text-field caret sounds
        self.caretNavSoundsChoice = wx.Choice(
            themePanel, -1,
            choices=[_("Off"), _("Per field"), _("Per field and line")],
            name=_("Caret move sounds"),
        )
        caretSizer.Add(caretLabel, 0, wx.ALIGN_CENTER_VERTICAL)
        caretSizer.Add(self.caretNavSoundsChoice, 0, wx.LEFT, 10)
        # Same-object dedup + navigation-noise filters (borrowed from NavigationSounds)
        # Translators: label for the duplicate-event suppression spinner
        dedupSizer = wx.BoxSizer(wx.HORIZONTAL)
        dedupLabel = wx.StaticText(themePanel, -1, _("Suppress repeated sounds for the same element (ms, 0 = off):"))
        self.sameObjectDedupSpin = wx.SpinCtrl(themePanel, -1, min=0, max=2000, initial=250, name=_("Same-element sound suppression"))
        dedupSizer.Add(dedupLabel, 0, wx.ALIGN_CENTER_VERTICAL)
        dedupSizer.Add(self.sameObjectDedupSpin, 0, wx.LEFT, 10)
        # Translators: checkbox to silence theme sounds while extending a selection
        self.suppressSelectingCheckbox = wx.CheckBox(themePanel, -1, _("Silence theme sounds while selecting text (Shift + arrow keys)"))
        # Translators: checkbox to silence theme sounds for container elements
        self.suppressContainerCheckbox = wx.CheckBox(themePanel, -1, _("Silence theme sounds for container elements (documents, panes, windows)"))
        # Translators: checkbox to reload a theme sound when its file changes on disk
        self.themeWatchCheckbox = wx.CheckBox(themePanel, -1, _("Reload a theme sound when its file changes on disk"))
        # Translators: checkbox to decode a theme's sounds in the background after it loads
        self.themePrefetchCheckbox = wx.CheckBox(themePanel, -1, _("Prepare theme sounds in the background after a theme is loaded"))
        # Translators: checkbox to play a sound for every role inside documents and web pages
        self.documentRoleSoundsCheckbox = wx.CheckBox(themePanel, -1, _("Play a sound for every role inside documents and web pages"))
        # Translators: checkbox to convert theme sounds that need FFmpeg into WAV or FLAC files on disk
        self.autoConvertCheckbox = wx.CheckBox(themePanel, -1, _("Convert theme sounds that need FFmpeg into WAV or FLAC files on disk"))
        # Translators: label for the audio quality level choice
        qualityLabel = wx.StaticText(themePanel, -1, _("Audio quality:"))
        self.qualityLevelChoice = wx.Choice(
            themePanel,
            -1,
            # Translators: the lightest audio quality level
            choices=[_("Light"), _("Medium"), _("Full")],
            name=_("Audio quality"),
        )
        qualitySizer = wx.BoxSizer(wx.HORIZONTAL)
        qualitySizer.Add(qualityLabel, 0, wx.ALIGN_CENTER_VERTICAL)
        qualitySizer.Add(self.qualityLevelChoice, 0, wx.LEFT, 10)
        themeSizer.AddMany([
            (qualitySizer, 0, wx.TOP | wx.LEFT | wx.RIGHT, 10),
            (self.mouseSoundsCheckbox, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10),
            (mouseDelaySizer, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10),
            (self.arrowNavSoundsCheckbox, 0, wx.ALL, 10),
            (browseEngineSizer, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10),
            (caretSizer, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10),
            (dedupSizer, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10),
            (self.suppressSelectingCheckbox, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10),
            (self.suppressContainerCheckbox, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10),
            (self.themeWatchCheckbox, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10),
            (self.themePrefetchCheckbox, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10),
            (self.documentRoleSoundsCheckbox, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10),
            (self.autoConvertCheckbox, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10),
        ])

        themeSizer.Fit(themePanel)
        
        # Application Blacklist
        disabledAppsLabel = wx.StaticText(themePanel, -1, _("Disable Audio Themes in these applications (comma separated):"))
        self.disabledAppsEdit = wx.TextCtrl(themePanel, -1, value="", name=_("Disable in applications"))
        self.suppressCategoriesBtn = wx.Button(themePanel, -1, _("Categories to suppress in disabled apps..."))
        self.suppressCategoriesBtn.Bind(wx.EVT_BUTTON, self.onSuppressCategories)
        themeSizer.AddMany([
            (disabledAppsLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 10),
            (self.disabledAppsEdit, 0, wx.EXPAND | wx.BOTTOM | wx.LEFT | wx.RIGHT, 5),
            (self.suppressCategoriesBtn, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 5)
        ])
        
        themePanel.SetSizer(themeSizer)
        
        # Typing Sounds Group
        self.typingSoundsCheckbox = wx.CheckBox(innerPanel, -1, _("Enable typing sounds"))
        self.typingSoundsEditOnlyCheckbox = wx.CheckBox(innerPanel, -1, _("Play typing sounds only in edit boxes"))
        typingVolumeLabel = wx.StaticText(innerPanel, -1, _("Typing sounds volume:"))
        self.typingSoundsVolumeSlider = wx.Slider(innerPanel, -1, minValue=0, maxValue=100, name=_("Typing sounds volume"))
        
        # Which sounds play: the selected pack (default), the theme's own
        # typing sounds, or the theme first and the pack for the rest.  The
        # stored value is the stable mode string, never the translated label.
        typingSourceLabel = wx.StaticText(innerPanel, -1, _("Typing sound source:"))
        self.typingSourceValues = list(TYPING_SOUND_SOURCES)
        self.typingSourceChoices = [
            TYPING_SOUND_SOURCE_LABELS[value] for value in self.typingSourceValues
        ]
        self.typingSourceCombobox = wx.Choice(
            innerPanel,
            -1,
            choices=self.typingSourceChoices,
            name=_("Typing sound source"),
        )
        typingSourceSizer = wx.BoxSizer(wx.HORIZONTAL)
        typingSourceSizer.Add(self.typingSourceCombobox, 1, wx.EXPAND)

        typingPackLabel = wx.StaticText(innerPanel, -1, _("Typing sound pack:"))
        # The pack list holds real packs only; the mode above decides whether
        # the theme's own sounds play instead.
        self.typingPackValues = list_typing_sound_packs()
        self.typingPackChoices = list(self.typingPackValues)

        typingPackSizer = wx.BoxSizer(wx.HORIZONTAL)
        self.typingPackCombobox = wx.Choice(innerPanel, -1, choices=self.typingPackChoices, name=_("Typing sound pack"))
        self.aboutTypingSoundsButton = wx.Button(innerPanel, -1, _("&About"))
        typingPackSizer.Add(self.typingPackCombobox, 1, wx.EXPAND | wx.RIGHT, 5)
        typingPackSizer.Add(self.aboutTypingSoundsButton, 0, wx.ALL, 0)
        self.typingSoundsSpatialCheckbox = wx.CheckBox(innerPanel, -1, _("Enable spatial typing sounds (simulates a physical keyboard)"))
        self.typingSoundsSmartSpatialCheckbox = wx.CheckBox(innerPanel, -1, _("Smart spatial positioning (maps characters to their exact physical keys)"))

        typingSizer = wx.StaticBoxSizer(wx.VERTICAL, innerPanel, _("Typing Sounds"))
        typingSizer.AddMany([
            (self.typingSoundsCheckbox, 1, wx.ALL, 5),
            (self.typingSoundsEditOnlyCheckbox, 1, wx.ALL, 5),
            (self.typingSoundsSpatialCheckbox, 1, wx.ALL, 5),
            (self.typingSoundsSmartSpatialCheckbox, 1, wx.ALL, 5),
            (typingSourceLabel, 1, wx.TOP | wx.LEFT | wx.RIGHT, 10),
            (typingSourceSizer, 0, wx.EXPAND | wx.BOTTOM | wx.LEFT | wx.RIGHT, 5),
            (typingPackLabel, 1, wx.TOP | wx.LEFT | wx.RIGHT, 10),
            (typingPackSizer, 0, wx.EXPAND | wx.BOTTOM | wx.LEFT | wx.RIGHT, 5),
            (typingVolumeLabel, 1, wx.TOP | wx.LEFT | wx.RIGHT, 10),
            (self.typingSoundsVolumeSlider, 1, wx.BOTTOM | wx.LEFT | wx.RIGHT, 5),
        ])
        
        configActionSizer = wx.BoxSizer(wx.HORIZONTAL)
        # Translators: label for a checkbox to enable automatic update checking
        self.autoUpdateCheckbox = wx.CheckBox(innerPanel, -1, _("Check for updates &automatically"))
        # Translators: label for a checkbox to include pre-release versions in updates
        self.prereleaseUpdateCheckbox = wx.CheckBox(innerPanel, -1, _("Include &pre-release (beta) versions"))
        
        updateSizer = wx.BoxSizer(wx.VERTICAL)
        updateSizer.Add(self.autoUpdateCheckbox, 0, wx.LEFT | wx.RIGHT | wx.TOP, 5)
        updateSizer.Add(self.prereleaseUpdateCheckbox, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 5)
        
        self.exportConfigButton = wx.Button(innerPanel, -1, _("E&xport Configuration..."))
        self.importConfigButton = wx.Button(innerPanel, -1, _("I&mport Configuration..."))
        self.checkUpdatesButton = wx.Button(innerPanel, -1, _("Check for &Updates..."))
        # Translators: label for a button to contact the author on Telegram
        self.telegramButton = wx.Button(innerPanel, -1, _("Contact on Telegram"))
        configActionSizer.AddMany(
            [
                (self.exportConfigButton, 1, wx.ALL, 5),
                (self.importConfigButton, 1, wx.ALL, 5),
                (self.checkUpdatesButton, 1, wx.ALL, 5),
                (self.telegramButton, 1, wx.ALL, 5),
            ]
        )
        
        innerSizer = wx.BoxSizer(wx.VERTICAL)
        innerSizer.Add(themePanel, 1, wx.EXPAND | wx.ALL, 0)
        innerSizer.Add(typingSizer, 0, wx.EXPAND | wx.ALL, 10)
        innerSizer.Add(updateSizer, 0, wx.LEFT | wx.RIGHT | wx.TOP, 10)
        innerSizer.Add(configActionSizer, 0, wx.ALIGN_CENTER | wx.ALL, 10)
        innerPanel.SetSizer(innerSizer)
        innerSizer.Fit(innerPanel)
        
        mainSizer = wx.BoxSizer(wx.VERTICAL)
        mainSizer.Add(self.enableThemesCheckbox, 0, wx.ALL, 10)
        mainSizer.Add(innerPanel, 1, wx.EXPAND | wx.ALL, 10)
        page.SetSizer(mainSizer)

        # Bind events
        self.Bind(wx.EVT_BUTTON, self.onAbout, self.aboutThemeButton)
        self.Bind(wx.EVT_BUTTON, self.onRemove, self.removeThemeButton)
        self.Bind(wx.EVT_BUTTON, self.onAdd, self.addThemeButton)
        self.Bind(wx.EVT_BUTTON, self.onStoreClicked, self.storeThemeButton)
        self.Bind(wx.EVT_BUTTON, self.onOptionalPacksClicked, self.optionalPacksButton)
        self.Bind(wx.EVT_BUTTON, self.onBlenderTheme, self.blenderThemeButton)
        self.Bind(wx.EVT_BUTTON, self.onPreviewTheme, self.previewThemeButton)
        self.Bind(wx.EVT_BUTTON, self.onTelegram, self.telegramButton)
        self.Bind(wx.EVT_BUTTON, self.onAboutTypingSounds, self.aboutTypingSoundsButton)
        self.Bind(
            wx.EVT_CHECKBOX,
            self._on_enable_themes_changed,
            self.enableThemesCheckbox,
        )
        self.Bind(
            wx.EVT_CHECKBOX,
            lambda e: self._update_volume_enabled(),
            self.useSynthVolumeCheckbox,
        )
        self.Bind(
            wx.EVT_CHECKBOX,
            self._on_ducking_changed,
            self.audioDuckingCheckbox,
        )
        self.Bind(
            wx.EVT_CHOICE, self.onThemeSelectionChanged, self.installedThemesChoice
        )
        self.Bind(
            wx.EVT_CHOICE, self.onTypingPackSelectionChanged, self.typingPackCombobox
        )
        self.Bind(
            wx.EVT_CHECKBOX,
            lambda e: self._update_typing_controls(),
            self.typingSoundsCheckbox,
        )
        self.Bind(
            wx.EVT_CHECKBOX,
            lambda e: self._update_mouse_controls(),
            self.mouseSoundsCheckbox,
        )
        self.Bind(wx.EVT_BUTTON, self.onExportConfig, self.exportConfigButton)
        self.Bind(wx.EVT_BUTTON, self.onImportConfig, self.importConfigButton)
        self.Bind(wx.EVT_BUTTON, self.onCheckUpdates, self.checkUpdatesButton)

    def selectedTypingPack(self) -> str:
        """Stored value of the typing pack choice (a pack name or the theme)."""
        index = self.typingPackCombobox.GetSelection()
        if index == wx.NOT_FOUND or index >= len(self.typingPackValues):
            return ""
        return self.typingPackValues[index]

    def selectedTypingSource(self) -> str:
        """Stored mode of the typing sound source choice."""
        index = self.typingSourceCombobox.GetSelection()
        if index == wx.NOT_FOUND or index >= len(self.typingSourceValues):
            return TYPING_SOUND_SOURCE_PACK
        return self.typingSourceValues[index]

    def selectedTypingPackDir(self) -> Any:
        """First folder the current choice plays from, or None."""
        theme = self.selected_theme
        theme_dir = (
            os.path.join(theme.directory, "typingSounds") if theme is not None else None
        )
        directories, _reason = resolve_typing_sound_dirs(
            self.selectedTypingPack(), theme_dir, source=self.selectedTypingSource()
        )
        return directories[0] if directories else None

    def onTypingPackSelectionChanged(self, event: Any) -> None:
        typingSoundsDir = self.selectedTypingPackDir()
        if not typingSoundsDir: return
        try:
            files = [f for f in os.listdir(typingSoundsDir) if os.path.splitext(f)[1].lower().lstrip('.') in SUPPORTED_FILE_TYPES]
        except OSError:
            return
        if not files: return

        # Play a sequence of 3 rapid random keystrokes to simulate typing
        def play_preview() -> None:
            try:
                for _ in range(3):
                    f = random.choice(files)
                    _play_preview_audio(os.path.join(typingSoundsDir, f))
                    _time.sleep(0.12)
            except Exception:
                log.debug("Preview playback interrupted")
        threading.Thread(target=play_preview, daemon=True).start()

    def onTelegram(self, event: Any) -> None:
        import webbrowser
        webbrowser.open("https://t.me/HassanAlBarshoumy")

    def onAboutTypingSounds(self, event: Any) -> None:
        pack = self.selectedTypingPack()
        if not pack:
            return
        typingSoundsDir = self.selectedTypingPackDir()
        if not typingSoundsDir:
            wx.MessageBox(
                _("This typing sound pack is not installed."),
                _("About Typing Sound Pack"),
                style=wx.ICON_WARNING,
            )
            return
        
        # Count sounds
        try:
            files = [f for f in os.listdir(typingSoundsDir) if os.path.splitext(f)[1].lower().lstrip('.') in SUPPORTED_FILE_TYPES]
            count = len(files)
        except Exception:
            count = 0

        # Read info.json
        author = _("Unknown")
        description = ""
        info_path = os.path.join(typingSoundsDir, "info.json")
        if os.path.isfile(info_path):
            try:
                import json
                with open(info_path, "r", encoding="utf-8") as f:
                    info = json.load(f)
                author_val = info.get("author", "Unknown")
                # Translate Unknown if it's the literal string "Unknown"
                author = _("Unknown") if author_val == "Unknown" else author_val
                description = info.get("description", "")
            except Exception as e:
                import logging
                logging.getLogger("audiothemes").error(f"AudioThemes Error: {e}", exc_info=True)
        display_name = pack
        if (
            pack == THEME_TYPING_PACK
            or self.selectedTypingSource() != TYPING_SOUND_SOURCE_PACK
        ):
            display_name = os.path.basename(typingSoundsDir)
        msg = _("Name: {name}\nAuthor: {author}\nNumber of sounds: {count}\nLocation: {path}").format(
            name=display_name, author=author, count=count, path=typingSoundsDir
        )
        if description:
            msg += f"\n\n{description}"
            
        wx.MessageBox(
            msg,
            _("About Typing Sound Pack"),
            style=wx.ICON_INFORMATION
        )

    def onReportMissingSounds(self, event: wx.CommandEvent) -> None:
        try:
            from .handler import AudioThemesHandler, role_int_to_name, theme_roles, SpecialProps, STATE_OFFSET
            from .handler import state_int_to_name
            handler = None
            try:
                # ``from . import __init__`` يعيد خاصية الحزمة (method-wrapper)
                # وليس الموديول، فكان المعالج دائمًا None.
                import sys as _sys
                _gp = _sys.modules[__package__]
                handler = getattr(_gp.GlobalPlugin, "_instance_handler", None)
            except Exception:
                handler = None
            themes = AudioThemesHandler.get_installed_themes()
            # Pick the active theme if possible, else the first installed one.
            theme = None
            try:
                active_folder = config.conf["audiothemes"].get("active_theme", "Default")
                for t in themes:
                    if t.folder == active_folder:
                        theme = t
                        break
            except Exception:
                log.debug("AudioThemes: could not locate the active theme", exc_info=True)
            if theme is None and themes:
                theme = themes[0]
            if theme is None:
                wx.MessageBox(_("No theme found."), _("Report"), wx.OK | wx.ICON_INFORMATION)
                return
            if not theme.exists():
                wx.MessageBox(_("Theme folder missing."), _("Report"), wx.OK | wx.ICON_INFORMATION)
                return
            # Ensure sounds are loaded.
            try:
                player = getattr(handler, "player", None) if handler is not None else None
                if player is None and handler is not None:
                    try:
                        player = handler._ensure_player()
                    except Exception:
                        player = None
                if player is not None:
                    # The report lists which roles have a sound, and the scan
                    # already knows that without decoding one: an eager load
                    # here decoded all 83 files (127-165 ms) on the main thread
                    # to answer a question about file names.
                    theme.load(player, lazy=True)
            except Exception:
                log.debug("AudioThemes: could not load the theme for preview", exc_info=True)
            sounds = getattr(theme, "sounds", {}) or {}
            # Build the full set of candidate keys.
            candidates = set()
            for k in role_int_to_name.keys():
                candidates.add(k)
            for st in state_int_to_name:
                candidates.add(st + STATE_OFFSET)
            for member in SpecialProps:
                candidates.add(member.value)
            # Quick-nav pseudo roles.
            try:
                from .handler import QUICKNAV_PSEUDO_ROLES
                for q in QUICKNAV_PSEUDO_ROLES:
                    candidates.add(q)
            except Exception:
                log.debug("AudioThemes: could not load quick-nav pseudo roles", exc_info=True)
            missing = []
            for key in sorted(candidates):
                if key in sounds:
                    continue
                label = theme_roles.get(key) or role_int_to_name.get(key) or str(key)
                missing.append(f"{key}: {label}")
            if not missing:
                wx.MessageBox(_("All roles/states have a sound."), _("Report"), wx.OK | wx.ICON_INFORMATION)
                return
            text = _("The following roles/states have no sound in theme '{name}':").format(name=theme.name) + "\n\n" + "\n".join(missing[:200])
            if len(missing) > 200:
                text += "\n..." + _(" (and {n} more)").format(n=len(missing) - 200)
            dlg = wx.Dialog(self, title=_("Missing sounds"), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
            txt = wx.TextCtrl(dlg, value=text, style=wx.TE_MULTILINE | wx.TE_READONLY)
            s = wx.BoxSizer(wx.VERTICAL)
            s.Add(txt, 1, wx.EXPAND | wx.ALL, 10)
            btn = wx.Button(dlg, wx.ID_OK, _("OK"))
            s.Add(btn, 0, wx.ALIGN_CENTER | wx.ALL, 10)
            dlg.SetSizer(s)
            dlg.SetSize((500, 400))
            dlg.ShowModal()
            dlg.Destroy()
        except Exception as e:
            # The report itself must never escape: an exception here used to
            # reach the user as nothing at all, because the handler reused the
            # translation name and failed a second time.
            log.error("AudioThemes: the missing-sounds report failed", exc_info=True)
            try:
                title = _("Error")
            except Exception:
                title = "Error"
            try:
                wx.MessageBox(str(e), title, wx.OK | wx.ICON_ERROR)
            except Exception:
                log.debug("AudioThemes: could not show the missing-sounds error", exc_info=True)

    def onBlenderTheme(self, event: Any) -> None:
        from .studio.themes_blender import ThemeBlenderDialog
        themes = list(AudioThemesHandler.get_installed_themes())
        if not themes: return
        dlg = wx.SingleChoiceDialog(self, _("Select a theme to edit or remix:"), _("Theme Studio"), [t.name for t in themes])
        if dlg.ShowModal() == wx.ID_OK:
            sel = dlg.GetSelection()
            theme = themes[sel]
            blender_dlg = ThemeBlenderDialog(_("Theme Studio - ") + theme.name, theme)
            blender_dlg.ShowModal()
            blender_dlg.Destroy()
        dlg.Destroy()

    def _update_typing_controls(self, event: Any = None) -> None:
        enabled = self.typingSoundsCheckbox.GetValue()
        self.typingSoundsEditOnlyCheckbox.Enable(enabled)
        self.typingSoundsSpatialCheckbox.Enable(enabled)
        spatial_enabled = self.typingSoundsSpatialCheckbox.GetValue()
        self.typingSoundsSmartSpatialCheckbox.Enable(enabled and spatial_enabled)
        self.typingSourceCombobox.Enable(enabled)
        self.typingPackCombobox.Enable(enabled)
        self.aboutTypingSoundsButton.Enable(enabled)
        self.typingSoundsVolumeSlider.Enable(enabled)

    def _update_mouse_controls(self, event: Any = None) -> None:
        enabled = self.mouseSoundsCheckbox.GetValue()
        self.mouseHoverDelaySpin.Enable(enabled)

    def setupAudioEnginePage(self, page: Any) -> None:
        """Tab 1.5: Audio Engine Advanced Configuration"""
        engineSizer = wx.BoxSizer(wx.VERTICAL)

        # Smart Volume Normalization
        self.smartVolumeCheckbox = wx.CheckBox(page, -1, _("Smart Volume Normalization"))
        engineSizer.Add(self.smartVolumeCheckbox, 0, wx.ALL, 5)

        # Smooth Envelope
        self.smoothEnvelopeCheckbox = wx.CheckBox(page, -1, _("Smooth Envelope (Fade In/Out to prevent popping)"))
        engineSizer.Add(self.smoothEnvelopeCheckbox, 0, wx.ALL, 5)

        # Smooth Panning
        self.smoothPanningCheckbox = wx.CheckBox(page, -1, _("Smooth 3D Panning (Glide effect for moving objects)"))
        engineSizer.Add(self.smoothPanningCheckbox, 0, wx.ALL, 5)

        # RAM Caching
        self.audioCacheCheckbox = wx.CheckBox(page, -1, _("Enable RAM Caching (Improves performance and latency)"))
        engineSizer.Add(self.audioCacheCheckbox, 0, wx.ALL, 5)

        # Trim Silence
        self.trimSilenceCheckbox = wx.CheckBox(page, -1, _("Trim silence from beginning and end of sounds"))
        engineSizer.Add(self.trimSilenceCheckbox, 0, wx.ALL, 5)

        trimSizer = wx.BoxSizer(wx.HORIZONTAL)
        trimThresholdLabel = wx.StaticText(page, -1, _("Threshold:"))
        self.trimThresholdSlider = wx.Slider(page, -1, minValue=0, maxValue=100, name=_("Trim silence threshold"))
        self.trimThresholdValueLabel = wx.StaticText(page, -1, "")
        trimSizer.Add(trimThresholdLabel, 0, wx.ALL | wx.ALIGN_CENTER_VERTICAL, 5)
        trimSizer.Add(self.trimThresholdSlider, 1, wx.EXPAND | wx.ALL, 5)
        trimSizer.Add(self.trimThresholdValueLabel, 0, wx.ALL | wx.ALIGN_CENTER_VERTICAL, 5)
        engineSizer.Add(trimSizer, 0, wx.EXPAND)
        self.trimSilenceCheckbox.Bind(wx.EVT_CHECKBOX, self._on_trim_silence_changed)
        self.trimThresholdSlider.Bind(wx.EVT_SLIDER, self._onTrimThresholdChanged)
        _announce_slider_value(
            self.trimThresholdSlider,
            lambda: self._format_trim_threshold(self.trimThresholdSlider.GetValue()),
        )

        # Noise Gate
        noiseBox = wx.StaticBox(page, -1, _("Noise Gate"))
        noiseSizer = wx.StaticBoxSizer(noiseBox, wx.VERTICAL)

        self.noiseGateCheckbox = wx.CheckBox(page, -1, _("Enable Noise Gate (remove quiet background noise)"))
        noiseSizer.Add(self.noiseGateCheckbox, 0, wx.ALL, 5)

        ngThreshSizer = wx.BoxSizer(wx.HORIZONTAL)
        ngThreshLabel = wx.StaticText(page, -1, _("Threshold:"))
        self.noiseThresholdSlider = wx.Slider(page, -1, minValue=1, maxValue=100, name=_("Noise gate threshold"))
        self.noiseThresholdValueLabel = wx.StaticText(page, -1, "")
        ngThreshSizer.Add(ngThreshLabel, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 5)
        ngThreshSizer.Add(self.noiseThresholdSlider, 1, wx.EXPAND | wx.ALL, 5)
        ngThreshSizer.Add(self.noiseThresholdValueLabel, 0, wx.ALIGN_CENTER_VERTICAL, 5)
        noiseSizer.Add(ngThreshSizer, 0, wx.EXPAND)

        ngAttackSizer = wx.BoxSizer(wx.HORIZONTAL)
        ngAttackLabel = wx.StaticText(page, -1, _("Attack (ms):"))
        # The config spec allows 0 ms, so the slider must not start at 1.
        self.noiseAttackSlider = wx.Slider(page, -1, minValue=0, maxValue=100, name=_("Noise gate attack"))
        self.noiseAttackValueLabel = wx.StaticText(page, -1, "")
        ngAttackSizer.Add(ngAttackLabel, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 5)
        ngAttackSizer.Add(self.noiseAttackSlider, 1, wx.EXPAND | wx.ALL, 5)
        ngAttackSizer.Add(self.noiseAttackValueLabel, 0, wx.ALIGN_CENTER_VERTICAL, 5)
        noiseSizer.Add(ngAttackSizer, 0, wx.EXPAND)

        ngReleaseSizer = wx.BoxSizer(wx.HORIZONTAL)
        ngReleaseLabel = wx.StaticText(page, -1, _("Release (ms):"))
        self.noiseReleaseSlider = wx.Slider(page, -1, minValue=0, maxValue=500, name=_("Noise gate release"))
        self.noiseReleaseValueLabel = wx.StaticText(page, -1, "")
        ngReleaseSizer.Add(ngReleaseLabel, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 5)
        ngReleaseSizer.Add(self.noiseReleaseSlider, 1, wx.EXPAND | wx.ALL, 5)
        ngReleaseSizer.Add(self.noiseReleaseValueLabel, 0, wx.ALIGN_CENTER_VERTICAL, 5)
        noiseSizer.Add(ngReleaseSizer, 0, wx.EXPAND)

        self.noiseGateCheckbox.Bind(wx.EVT_CHECKBOX, self._on_noise_gate_changed)
        self.noiseThresholdSlider.Bind(wx.EVT_SLIDER, self._on_noise_threshold_changed)
        self.noiseAttackSlider.Bind(wx.EVT_SLIDER, self._on_noise_attack_changed)
        self.noiseReleaseSlider.Bind(wx.EVT_SLIDER, self._on_noise_release_changed)
        _announce_slider_value(
            self.noiseThresholdSlider,
            lambda: self._format_noise_threshold(self.noiseThresholdSlider.GetValue()),
        )
        _announce_slider_value(
            self.noiseAttackSlider,
            lambda: self._format_milliseconds(self.noiseAttackSlider.GetValue()),
        )
        _announce_slider_value(
            self.noiseReleaseSlider,
            lambda: self._format_milliseconds(self.noiseReleaseSlider.GetValue()),
        )

        engineSizer.Add(noiseSizer, 0, wx.EXPAND | wx.ALL, 5)

        # Bass Boost
        bassBox = wx.StaticBox(page, -1, _("Bass Boost"))
        bassSizer = wx.StaticBoxSizer(bassBox, wx.VERTICAL)

        self.bassBoostCheckbox = wx.CheckBox(page, -1, _("Enable Bass Boost (enhance low frequencies)"))
        bassSizer.Add(self.bassBoostCheckbox, 0, wx.ALL, 5)

        bassGainSizer = wx.BoxSizer(wx.HORIZONTAL)
        bassGainLabel = wx.StaticText(page, -1, _("Gain (dB):"))
        self.bassGainSlider = wx.Slider(page, -1, minValue=0, maxValue=12, name=_("Bass boost gain"))
        self.bassGainValueLabel = wx.StaticText(page, -1, "")
        bassGainSizer.Add(bassGainLabel, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 5)
        bassGainSizer.Add(self.bassGainSlider, 1, wx.EXPAND | wx.ALL, 5)
        bassGainSizer.Add(self.bassGainValueLabel, 0, wx.ALIGN_CENTER_VERTICAL, 5)
        bassSizer.Add(bassGainSizer, 0, wx.EXPAND)

        bassCutSizer = wx.BoxSizer(wx.HORIZONTAL)
        bassCutLabel = wx.StaticText(page, -1, _("Cutoff (Hz):"))
        self.bassCutoffSlider = wx.Slider(page, -1, minValue=50, maxValue=500, name=_("Bass boost cutoff"))
        self.bassCutoffValueLabel = wx.StaticText(page, -1, "")
        bassCutSizer.Add(bassCutLabel, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 5)
        bassCutSizer.Add(self.bassCutoffSlider, 1, wx.EXPAND | wx.ALL, 5)
        bassCutSizer.Add(self.bassCutoffValueLabel, 0, wx.ALIGN_CENTER_VERTICAL, 5)
        bassSizer.Add(bassCutSizer, 0, wx.EXPAND)

        self.bassBoostCheckbox.Bind(wx.EVT_CHECKBOX, self._on_bass_boost_changed)
        self.bassGainSlider.Bind(wx.EVT_SLIDER, self._on_bass_gain_changed)
        self.bassCutoffSlider.Bind(wx.EVT_SLIDER, self._on_bass_cutoff_changed)
        _announce_slider_value(
            self.bassGainSlider,
            lambda: self._format_decibels(self.bassGainSlider.GetValue()),
        )
        _announce_slider_value(
            self.bassCutoffSlider,
            lambda: self._format_hertz(self.bassCutoffSlider.GetValue()),
        )

        engineSizer.Add(bassSizer, 0, wx.EXPAND | wx.ALL, 5)

        # Output Mode
        modeSizer = wx.BoxSizer(wx.HORIZONTAL)
        modeLabel = wx.StaticText(page, -1, _("Audio Output Mode:"))
        self.outputModeChoice = wx.Choice(page, -1, choices=[_("3D Spatial (Stereo)"), _("Centered (Mono)")], name=_("Audio Output Mode"))
        modeSizer.Add(modeLabel, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 5)
        modeSizer.Add(self.outputModeChoice, 1, wx.EXPAND | wx.ALL, 0)
        engineSizer.Add(modeSizer, 0, wx.EXPAND | wx.ALL, 5)

        # Progress Bar Spatial Audio
        progressBox = wx.StaticBox(page, -1, _("Progress Bar Spatial Audio"))
        progressSizer = wx.StaticBoxSizer(progressBox, wx.VERTICAL)

        panModeSizer = wx.BoxSizer(wx.HORIZONTAL)
        panModeLabel = wx.StaticText(page, -1, _("Pan Mode:"))
        self.progressPanModeChoice = wx.Choice(page, -1, choices=[_("Progress-based (left to right)"), _("Screen position (bar location on screen)")], name=_("Progress Pan Mode"))
        panModeSizer.Add(panModeLabel, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 5)
        panModeSizer.Add(self.progressPanModeChoice, 1, wx.EXPAND | wx.ALL, 0)
        progressSizer.Add(panModeSizer, 0, wx.EXPAND | wx.ALL, 5)

        rangeSizer = wx.BoxSizer(wx.HORIZONTAL)
        rangeLabel = wx.StaticText(page, -1, _("Pan Range:"))
        self.progressPanRangeSlider = wx.Slider(page, -1, minValue=45, maxValue=180, name=_("Progress pan range"))
        self.progressPanRangeValueLabel = wx.StaticText(page, -1, "")
        rangeSizer.Add(rangeLabel, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 5)
        rangeSizer.Add(self.progressPanRangeSlider, 1, wx.EXPAND | wx.ALL, 5)
        rangeSizer.Add(self.progressPanRangeValueLabel, 0, wx.ALIGN_CENTER_VERTICAL, 5)
        progressSizer.Add(rangeSizer, 0, wx.EXPAND)
        self.progressPanRangeSlider.Bind(wx.EVT_SLIDER, self._onProgressRangeChanged)
        _announce_slider_value(
            self.progressPanRangeSlider,
            lambda: self._format_degrees(self.progressPanRangeSlider.GetValue()),
        )

        self.progressPitchShiftCheckbox = wx.CheckBox(page, -1, _("Pitch shift with progress (higher pitch = more progress)"))
        progressSizer.Add(self.progressPitchShiftCheckbox, 0, wx.ALL, 5)

        engineSizer.Add(progressSizer, 0, wx.EXPAND | wx.ALL, 5)

        page.SetSizer(engineSizer)
        self._refresh_audio_engine_values()
        if isinstance(page, wx.ScrolledWindow):
            # A scrolled window takes its best height from this minimum size
            # (wxWidgets ignores the huge content height on purpose), so
            # without it the whole settings dialog could collapse to a strip.
            page.SetMinSize((400, 300))
            page.FitInside()

    def setupAudioFormatsPage(self, page: Any) -> None:
        """Tab: Audio Formats and FFmpeg configuration."""
        sizer = wx.BoxSizer(wx.VERTICAL)

        self.ffmpegEnableCheckbox = wx.CheckBox(page, -1, _("Use FFmpeg to play additional audio formats (M4A, AAC, OPUS, WMA, MP2, AC3)"))
        sizer.Add(self.ffmpegEnableCheckbox, 0, wx.ALL, 5)

        self.ffmpegStatusText = wx.StaticText(page, -1, _("FFmpeg status: checking..."))
        sizer.Add(self.ffmpegStatusText, 0, wx.ALL, 5)

        self.downloadFFmpegButton = wx.Button(page, -1, _("&Download and Install FFmpeg"))
        sizer.Add(self.downloadFFmpegButton, 0, wx.ALL, 5)
        self.Bind(wx.EVT_BUTTON, self.onDownloadFFmpeg, self.downloadFFmpegButton)

        sizer.Add(wx.StaticLine(page), 0, wx.EXPAND | wx.ALL, 5)

        convertTitle = wx.StaticText(page, -1, _("Convert theme sounds:"))
        sizer.Add(convertTitle, 0, wx.ALL, 5)

        targetSizer = wx.BoxSizer(wx.HORIZONTAL)
        targetLabel = wx.StaticText(page, -1, _("Target format:"))
        self.convertTargetChoice = wx.Choice(
            page, -1,
            choices=[
                _("WAV (compatible with everything)"),
                _("FLAC (lossless, smaller)"),
            ],
            name=_("Target format:"),
        )
        self.convertTargetChoice.SetSelection(0)
        targetSizer.Add(targetLabel, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 5)
        targetSizer.Add(self.convertTargetChoice, 0, wx.EXPAND, 0)
        sizer.Add(targetSizer, 0, wx.EXPAND | wx.ALL, 5)

        self.convertButton = wx.Button(page, -1, _("&Convert all theme sounds now"))
        sizer.Add(self.convertButton, 0, wx.ALL, 5)
        self.Bind(wx.EVT_BUTTON, self.onConvertThemeSounds, self.convertButton)

        self.convertStatusText = wx.StaticText(page, -1, "")
        sizer.Add(self.convertStatusText, 0, wx.ALL, 5)

        sizer.AddStretchSpacer()
        infoText = wx.StaticText(page, -1, _(
            "WAV, OGG, MP3, and FLAC are supported natively.\n"
            "M4A, AAC, OPUS, WMA, MP2, and AC3 require FFmpeg to play.\n"
            "Conversion permanently rewrites such files to WAV or FLAC inside\n"
            "their theme folder, so FFmpeg is no longer needed for them.\n"
            "FFmpeg is still required to decode the source during conversion.\n"
            "Download size: ~110 MB; only ffmpeg.exe is kept."
        ))
        sizer.Add(infoText, 0, wx.ALL, 5)

        page.SetSizer(sizer)

    def setupReverbPage(self, page: Any) -> None:
        reverbSizer = wx.BoxSizer(wx.VERTICAL)

        self.enableReverbCheckbox = wx.CheckBox(page, -1, _("Enable Reverb"))
        reverbSizer.Add(self.enableReverbCheckbox, 0, wx.ALL, 5)

        self.roomSizeLabel = wx.StaticText(page, -1, _("Room Size:"))
        self.roomSizeSlider = wx.Slider(page, -1, minValue=0, maxValue=100, name=_("Room Size"))
        reverbSizer.AddMany([
            (self.roomSizeLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5),
            (self.roomSizeSlider, 0, wx.EXPAND | wx.BOTTOM | wx.LEFT | wx.RIGHT, 5)
        ])

        self.dampingLabel = wx.StaticText(page, -1, _("Damping:"))
        self.dampingSlider = wx.Slider(page, -1, minValue=0, maxValue=100, name=_("Damping"))
        reverbSizer.AddMany([
            (self.dampingLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5),
            (self.dampingSlider, 0, wx.EXPAND | wx.BOTTOM | wx.LEFT | wx.RIGHT, 5)
        ])

        self.wetLevelLabel = wx.StaticText(page, -1, _("Wet Level:"))
        self.wetLevelSlider = wx.Slider(page, -1, minValue=0, maxValue=100, name=_("Wet Level"))
        reverbSizer.AddMany([
            (self.wetLevelLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5),
            (self.wetLevelSlider, 0, wx.EXPAND | wx.BOTTOM | wx.LEFT | wx.RIGHT, 5)
        ])

        self.dryLevelLabel = wx.StaticText(page, -1, _("Dry Level:"))
        self.dryLevelSlider = wx.Slider(page, -1, minValue=0, maxValue=100, name=_("Dry Level"))
        reverbSizer.AddMany([
            (self.dryLevelLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5),
            (self.dryLevelSlider, 0, wx.EXPAND | wx.BOTTOM | wx.LEFT | wx.RIGHT, 5)
        ])

        self.widthLabel = wx.StaticText(page, -1, _("Width:"))
        self.widthSlider = wx.Slider(page, -1, minValue=0, maxValue=100, name=_("Width"))
        reverbSizer.AddMany([
            (self.widthLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5),
            (self.widthSlider, 0, wx.EXPAND | wx.BOTTOM | wx.LEFT | wx.RIGHT, 5)
        ])

        page.SetSizer(reverbSizer)

        self.Bind(
            wx.EVT_CHECKBOX,
            self.onEnableReverbCheckboxChanged,
            self.enableReverbCheckbox,
        )

    def onEnableReverbCheckboxChanged(self, event: Any) -> None:
        enabled = self.enableReverbCheckbox.GetValue()
        
        self.roomSizeSlider.Enable(enabled)
        self.wetLevelSlider.Enable(enabled)
        self.dampingSlider.Enable(enabled)
        self.dryLevelSlider.Enable(enabled)
        self.widthSlider.Enable(enabled)

    def _slider_to_threshold(self, val: float) -> float:
        return val / 100.0 * 0.5

    def _threshold_to_slider(self, val: float) -> int:
        return int(round(val / 0.5 * 100))

    # ── slider value text (the label and the screen reader say the same) ─

    def _format_trim_threshold(self, slider_value: Any) -> str:
        threshold = self._slider_to_threshold(slider_value)
        if threshold == 0:
            return _("0 (off)")
        return f"{threshold:.3f}"

    def _format_noise_threshold(self, slider_value: Any) -> str:
        return "%.3f" % self._slider_to_noise_threshold(slider_value)

    def _format_milliseconds(self, value: Any) -> str:
        return "%d ms" % value

    def _format_decibels(self, value: Any) -> str:
        return _("%d dB") % value

    def _format_hertz(self, value: Any) -> str:
        return _("%d Hz") % value

    def _format_degrees(self, value: Any) -> str:
        return "%d\u00b0" % value

    def _refresh_audio_engine_values(self) -> None:
        """Fill every value label from its slider; used before the first paint."""
        self._onTrimThresholdChanged(None)
        self._on_noise_threshold_changed(None)
        self._on_noise_attack_changed(None)
        self._on_noise_release_changed(None)
        self._on_bass_gain_changed(None)
        self._on_bass_cutoff_changed(None)
        self._onProgressRangeChanged(None)

    def _on_trim_silence_changed(self, event: Any) -> None:
        enabled = self.trimSilenceCheckbox.GetValue()
        self.trimThresholdSlider.Enable(enabled)
        self.trimThresholdValueLabel.Enable(enabled)

    def _onTrimThresholdChanged(self, event: Any) -> None:
        self.trimThresholdValueLabel.SetLabel(
            self._format_trim_threshold(self.trimThresholdSlider.GetValue())
        )

    def _onProgressRangeChanged(self, event: Any) -> None:
        self.progressPanRangeValueLabel.SetLabel(
            self._format_degrees(self.progressPanRangeSlider.GetValue())
        )

    # ── Noise Gate event handlers ──────────────────────────────────────

    def _noise_threshold_to_slider(self, value: float) -> int:
        return max(1, min(100, int(float(value) * 1000)))

    def _slider_to_noise_threshold(self, value: float) -> float:
        return max(0.001, min(0.1, value / 1000.0))

    def _on_noise_gate_changed(self, event: Any) -> None:
        enabled = self.noiseGateCheckbox.GetValue()
        for control in (
            self.noiseThresholdSlider,
            self.noiseThresholdValueLabel,
            self.noiseAttackSlider,
            self.noiseAttackValueLabel,
            self.noiseReleaseSlider,
            self.noiseReleaseValueLabel,
        ):
            control.Enable(enabled)

    def _on_noise_threshold_changed(self, event: Any) -> None:
        self.noiseThresholdValueLabel.SetLabel(
            self._format_noise_threshold(self.noiseThresholdSlider.GetValue())
        )

    def _on_noise_attack_changed(self, event: Any) -> None:
        self.noiseAttackValueLabel.SetLabel(
            self._format_milliseconds(self.noiseAttackSlider.GetValue())
        )

    def _on_noise_release_changed(self, event: Any) -> None:
        self.noiseReleaseValueLabel.SetLabel(
            self._format_milliseconds(self.noiseReleaseSlider.GetValue())
        )

    # ── Bass Boost event handlers ──────────────────────────────────────

    def _on_bass_boost_changed(self, event: Any) -> None:
        enabled = self.bassBoostCheckbox.GetValue()
        for control in (
            self.bassGainSlider,
            self.bassGainValueLabel,
            self.bassCutoffSlider,
            self.bassCutoffValueLabel,
        ):
            control.Enable(enabled)

    def _on_bass_gain_changed(self, event: Any) -> None:
        self.bassGainValueLabel.SetLabel(
            self._format_decibels(self.bassGainSlider.GetValue())
        )

    def _on_bass_cutoff_changed(self, event: Any) -> None:
        self.bassCutoffValueLabel.SetLabel(
            self._format_hertz(self.bassCutoffSlider.GetValue())
        )

    # ── keep stored values the user never edited ───────────────────────

    def _trim_threshold_for_save(self) -> float:
        """Return the trim threshold to store, without silently rewriting it.

        The slider only spans 0..0.5, so a larger stored value appears at the
        slider's end. Writing the clamped number back would change a setting
        the user never touched, so the original value is kept as long as the
        slider still sits exactly where it was loaded.
        """
        slider_value = self.trimThresholdSlider.GetValue()
        loaded_slider = getattr(self, "_trim_threshold_slider_at_load", None)
        if loaded_slider is not None and slider_value == loaded_slider:
            return getattr(
                self,
                "_trim_threshold_loaded",
                self._slider_to_threshold(slider_value),
            )
        return self._slider_to_threshold(slider_value)

    def _noise_threshold_for_save(self) -> float:
        """Same protection for the noise gate threshold (slider spans 0.001..0.1)."""
        slider_value = self.noiseThresholdSlider.GetValue()
        loaded_slider = getattr(self, "_noise_threshold_slider_at_load", None)
        if loaded_slider is not None and slider_value == loaded_slider:
            return getattr(
                self,
                "_noise_threshold_loaded",
                self._slider_to_noise_threshold(slider_value),
            )
        return self._slider_to_noise_threshold(slider_value)

    def setupSpeechOrderPage(self, page: Any) -> None:
        sizer = wx.BoxSizer(wx.VERTICAL)
        
        # Translators: label for global announcement format
        helpLabel = wx.StaticText(page, -1, _("Global announcement format for all elements:"))
        sizer.Add(helpLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        
        self.ANNOUNCE_FORMATS = (
            ("0", _("Default (name, role then state)")),
            ("rsc", _("Role and state, then name (Role State Label)")),
            ("sc", _("State, then name (State Label)")),
        )
        
        announceFormatChoices = [name for fmt_code, name in self.ANNOUNCE_FORMATS]
        self.announceFormatChoice = wx.Choice(page, -1, choices=announceFormatChoices, name=_("Announcement format"))
        sizer.Add(self.announceFormatChoice, 0, wx.EXPAND | wx.ALL, 5)
        
        # --- Per-role customization ---
        separator = wx.StaticLine(page)
        sizer.Add(separator, 0, wx.EXPAND | wx.TOP | wx.BOTTOM, 8)
        
        # Translators: label for per-role customization
        perRoleLabel = wx.StaticText(page, -1, _("Customize announcement format per role:"))
        sizer.Add(perRoleLabel, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 5)
        
        # Build role list (fast — just iterates enum)
        self._role_list = []
        try:
            for role in controlTypes.Role:
                try:
                    label = role.displayString
                except Exception:
                    try:
                        label = controlTypes.role._roleLabels.get(role, None)
                    except Exception:
                        label = None
                if label:
                    self._role_list.append((role, label))
        except Exception as e:
            log.error(f"Error building role list: {e}")
        self._role_list.append((SpecialProps.emoji, _("Emoji Sound")))
        self._role_list.sort(key=lambda x: x[1])
        
        # Per-role format choices
        self._PER_ROLE_FORMATS = (
            ("global", _("Use global setting")),
            ("0", _("Default (name, role then state)")),
            ("rsc", _("Role and state, then name")),
            ("sc", _("State, then name")),
        )
        
        # Search box for filtering roles
        searchSizer = wx.BoxSizer(wx.HORIZONTAL)
        searchLabel = wx.StaticText(page, -1, _("Search for a role:"))
        self.roleSearchEdit = wx.TextCtrl(page, -1, value="", name=_("Search for a role"))
        searchSizer.Add(searchLabel, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 5)
        searchSizer.Add(self.roleSearchEdit, 1, wx.EXPAND | wx.ALL, 5)
        sizer.Add(searchSizer, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 5)
        
        page.SetSizer(sizer)
        
        self.roleSearchEdit.Bind(wx.EVT_TEXT, self.onRoleSearch)

    def onRoleSearch(self, event: Any) -> None:
        if not hasattr(self, 'roleListCtrl'):
            return
        self._populateRoleList(self.roleSearchEdit.GetValue().lower())

    def _createRoleGrid(self) -> None:
        self._gridFormatNames = [name for code, name in self._PER_ROLE_FORMATS]
        self._roleFormats: dict[Any, Any] = {}
        self._roleListData: dict[Any, Any] = {}
        
        self.roleListCtrl = wx.ListCtrl(self.speechOrderPage, style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.BORDER_SIMPLE, name=_("Roles"))
        self.roleListCtrl.AppendColumn(_("Role"), width=200)
        self.roleListCtrl.AppendColumn(_("Format"), width=200)
        self.roleListCtrl.SetMinSize((-1, 200))
        
        sizer = self.speechOrderPage.GetSizer()
        sizer.Add(self.roleListCtrl, 1, wx.EXPAND | wx.ALL, 5)
        
        self.roleFormatChoice = wx.Choice(self.speechOrderPage, -1, choices=self._gridFormatNames, name=_("Format"))
        self.roleFormatChoice.Enable(False)
        sizer.Add(self.roleFormatChoice, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 5)
        sizer.Layout()
        
        self._populateRoleList()
        self.roleListCtrl.Bind(wx.EVT_LIST_ITEM_SELECTED, self._onRoleSelected)
        self.roleFormatChoice.Bind(wx.EVT_CHOICE, self._onRoleFormatChanged)
        
        self._initSpeechOrderFormats()
        self._speechOrderLoaded = True

    def _populateRoleList(self, filterText: str = "") -> None:
        self.roleListCtrl.DeleteAllItems()
        self._roleListData = {}
        for role, label in self._role_list:
            if filterText and filterText not in label.lower():
                continue
            code = self._roleFormats.get(role, "global")
            fmtName = self._gridFormatNames[0]
            for i, (c, _n) in enumerate(self._PER_ROLE_FORMATS):
                if c == code:
                    fmtName = self._gridFormatNames[i]
                    break
            idx = self.roleListCtrl.Append([label, fmtName])
            self._roleListData[idx] = role

    def _onRoleSelected(self, event: Any) -> None:
        idx = event.GetIndex()
        role = self._roleListData.get(idx)
        if role is None:
            return
        code = self._roleFormats.get(role, "global")
        for i, (c, _n) in enumerate(self._PER_ROLE_FORMATS):
            if c == code:
                self.roleFormatChoice.SetSelection(i)
                break
        self.roleFormatChoice.Enable(True)

    def _onRoleFormatChanged(self, event: Any) -> None:
        idx = self.roleListCtrl.GetFirstSelected()
        if idx == -1:
            return
        role = self._roleListData.get(idx)
        if role is None:
            return
        sel = self.roleFormatChoice.GetSelection()
        if sel == wx.NOT_FOUND:
            return
        code = self._PER_ROLE_FORMATS[sel][0]
        self._roleFormats[role] = code
        self.roleListCtrl.SetItem(idx, 1, self._gridFormatNames[sel])

    @property
    def selected_theme(self) -> Any:
        selection = self.installedThemesChoice.GetSelection()
        if selection != wx.NOT_FOUND:
            return self.installedThemesChoice.GetClientData(selection)

    def setupAppProfilesPage(self, page: Any) -> None:
        sizer = wx.BoxSizer(wx.VERTICAL)
        
        # Translators: Help text for app profiles
        helpText = wx.StaticText(page, -1, _("Configure specific audio themes to automatically activate when certain applications are focused."))
        sizer.Add(helpText, 0, wx.TOP | wx.LEFT | wx.RIGHT, 10)
        
        # List of mappings
        self.appProfilesList = wx.ListCtrl(page, style=wx.LC_REPORT | wx.LC_SINGLE_SEL, name=_("Application Profiles"))
        self.appProfilesList.InsertColumn(0, _("Application (e.g. chrome.exe)"), width=200)
        self.appProfilesList.InsertColumn(1, _("Audio Theme"), width=150)
        self.appProfilesList.InsertColumn(2, _("Typing Sound Pack"), width=150)
        sizer.Add(self.appProfilesList, 1, wx.EXPAND | wx.ALL, 10)
        overridesLabel = wx.StaticText(page, label=_("Per-app sound overrides (JSON: {app: {sound_key: target_key_or_name}})"))
        sizer.Add(overridesLabel, 0, wx.LEFT | wx.RIGHT | wx.TOP, 10)
        self.appSoundOverridesEdit = wx.TextCtrl(
            page,
            style=wx.TE_MULTILINE,
            size=(-1, 80),
            name=_("Per-app sound overrides (JSON: {app: {sound_key: target_key_or_name}})"),
        )
        sizer.Add(self.appSoundOverridesEdit, 0, wx.EXPAND | wx.ALL, 10)
        saveAppsLabel = wx.StaticText(page, label=_("Apps that play the document-save (Ctrl+S) sound (JSON: {app: true/false})"))
        sizer.Add(saveAppsLabel, 0, wx.LEFT | wx.RIGHT | wx.TOP, 10)
        self.saveSoundAppsEdit = wx.TextCtrl(
            page,
            style=wx.TE_MULTILINE,
            size=(-1, 60),
            name=_("Apps that play the document-save (Ctrl+S) sound (JSON: {app: true/false})"),
        )
        sizer.Add(self.saveSoundAppsEdit, 0, wx.EXPAND | wx.ALL, 10)
        reportBtn = wx.Button(page, label=_("Report roles/states without a sound"))
        sizer.Add(reportBtn, 0, wx.ALL, 10)
        reportBtn.Bind(wx.EVT_BUTTON, self.onReportMissingSounds)
        
        # Add/Remove buttons
        btnSizer = wx.BoxSizer(wx.HORIZONTAL)
        self.addAppProfileBtn = wx.Button(page, -1, _("&Add Profile"))
        self.removeAppProfileBtn = wx.Button(page, -1, _("&Remove Profile"))
        btnSizer.Add(self.addAppProfileBtn, 0, wx.RIGHT, 5)
        btnSizer.Add(self.removeAppProfileBtn, 0, wx.LEFT, 5)
        sizer.Add(btnSizer, 0, wx.ALIGN_CENTER | wx.BOTTOM, 10)
        
        page.SetSizer(sizer)
        
        self.addAppProfileBtn.Bind(wx.EVT_BUTTON, self.onAddAppProfile)
        self.removeAppProfileBtn.Bind(wx.EVT_BUTTON, self.onRemoveAppProfile)

    def onAddAppProfile(self, event: Any) -> None:
        # Dialog to add profile
        dlg = wx.Dialog(self, title=_("Add App Profile"))
        dlgSizer = wx.BoxSizer(wx.VERTICAL)
        
        appLabel = wx.StaticText(dlg, -1, _("Application executable name (e.g. notepad.exe):"))
        dlgSizer.Add(appLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 10)
        appEdit = wx.TextCtrl(dlg, -1)
        dlgSizer.Add(appEdit, 0, wx.EXPAND | wx.ALL, 10)
        
        themeLabel = wx.StaticText(dlg, -1, _("Audio Theme:"))
        dlgSizer.Add(themeLabel, 0, wx.LEFT | wx.RIGHT, 10)
        themes = AudioThemesHandler.get_installed_themes()
        themeChoices = [t.name for t in themes]
        themeChoice = wx.Choice(dlg, -1, choices=themeChoices)
        if themeChoices:
            themeChoice.SetSelection(0)
        dlgSizer.Add(themeChoice, 0, wx.EXPAND | wx.ALL, 10)
        
        typingPackLabel = wx.StaticText(dlg, -1, _("Typing Sound Pack (optional):"))
        dlgSizer.Add(typingPackLabel, 0, wx.LEFT | wx.RIGHT, 10)
        # Per app: no override, the theme's own sounds, or a specific pack.
        typingPackChoices = [""] + [_THEME_TYPING_LABEL] + self.typingPackChoices
        typingPackValues = [""] + [THEME_TYPING_PACK] + self.typingPackValues
        typingPackChoice = wx.Choice(dlg, -1, choices=typingPackChoices)
        typingPackChoice.SetSelection(0)
        dlgSizer.Add(typingPackChoice, 0, wx.EXPAND | wx.ALL, 10)
        
        btnSizer = dlg.CreateButtonSizer(wx.OK | wx.CANCEL)
        dlgSizer.Add(btnSizer, 0, wx.ALIGN_CENTER | wx.BOTTOM, 10)
        dlg.SetSizerAndFit(dlgSizer)
        
        if dlg.ShowModal() == wx.ID_OK:
            app_name = appEdit.GetValue().strip().lower()
            if app_name and themeChoice.GetSelection() != wx.NOT_FOUND:
                selected_theme = themes[themeChoice.GetSelection()].folder
                index = typingPackChoice.GetSelection()
                selected_typing_pack = (
                    typingPackValues[index]
                    if 0 <= index < len(typingPackValues)
                    else ""
                )
                self._app_profiles_cache[app_name] = {"theme": selected_theme, "typing_pack": selected_typing_pack}
                self._updateAppProfilesList()
        dlg.Destroy()

    def onRemoveAppProfile(self, event: Any) -> None:
        idx = self.appProfilesList.GetFirstSelected()
        if idx != -1:
            app_name = self.appProfilesList.GetItemText(idx)
            if app_name in self._app_profiles_cache:
                del self._app_profiles_cache[app_name]
                self._updateAppProfilesList()

    def _updateAppProfilesList(self) -> None:
        self.appProfilesList.DeleteAllItems()
        themes = AudioThemesHandler.get_installed_themes()
        folder_to_name = {t.folder: t.name for t in themes}
        for app, profile in self._app_profiles_cache.items():
            if isinstance(profile, str):
                theme_folder = profile
                typing_pack = ""
            else:
                theme_folder = profile.get("theme", "")
                typing_pack = profile.get("typing_pack", "")
            idx = self.appProfilesList.InsertItem(self.appProfilesList.GetItemCount(), app)
            theme_name = folder_to_name.get(theme_folder, theme_folder)
            self.appProfilesList.SetItem(idx, 1, theme_name)
            if typing_pack == THEME_TYPING_PACK:
                typing_pack = _THEME_TYPING_LABEL
            self.appProfilesList.SetItem(idx, 2, typing_pack)

    def setupMiscPage(self, page: Any) -> None:
        """Tab 4: Miscellaneous — SentenceNav sentence/phrase navigation settings."""
        sizer = wx.BoxSizer(wx.VERTICAL)

        # --- Sentence navigation group ---
        sentBox = wx.StaticBoxSizer(wx.VERTICAL, page, _("Sentence Navigation (Alt+Arrows)"))

        # Paragraph chime volume
        pChimeLabel = wx.StaticText(page, -1, _("Paragraph boundary chime volume:"))
        self.paragraphChimeVolumeSlider = wx.Slider(page, -1, minValue=0, maxValue=100, name=_("Paragraph boundary chime volume"))
        sentBox.Add(pChimeLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        sentBox.Add(self.paragraphChimeVolumeSlider, 0, wx.EXPAND | wx.ALL, 5)

        # No next sentence chime
        nChimeLabel = wx.StaticText(page, -1, _("No more sentences chime volume:"))
        self.noNextSentenceChimeSlider = wx.Slider(page, -1, minValue=0, maxValue=100, name=_("No more sentences chime volume"))
        sentBox.Add(nChimeLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        sentBox.Add(self.noNextSentenceChimeSlider, 0, wx.EXPAND | wx.ALL, 5)

        # Speak formatted text
        self.speakFormattedCheckbox = wx.CheckBox(page, -1, _("Speak formatted text"))
        sentBox.Add(self.speakFormattedCheckbox, 0, wx.ALL, 5)

        # Enable in Word
        self.enableInWordCheckbox = wx.CheckBox(page, -1, _("Enable experimental support for Word and WordPad"))
        sentBox.Add(self.enableInWordCheckbox, 0, wx.ALL, 5)

        # Break on Wiki References
        self.breakOnWikiReferencesCheckbox = wx.CheckBox(page, -1, _("Skip Wikipedia references in sentence endings"))
        sentBox.Add(self.breakOnWikiReferencesCheckbox, 0, wx.ALL, 5)

        # Break at element boundaries (links, etc.)
        self.breakAtElementBoundariesCheckbox = wx.CheckBox(page, -1, _("Break sentences at element boundaries (links, separators, etc.)"))
        sentBox.Add(self.breakAtElementBoundariesCheckbox, 0, wx.ALL, 5)

        # Reconstruct mode
        self.reconstructOptions = ["always", "sameIndent", "never"]
        self.reconstructOptionsText = [_("Always"), _("Same indent and style"), _("Never")]
        reconLabel = wx.StaticText(page, -1, _("Reconstruct sentences across paragraphs:"))
        self.reconstructModeCombobox = wx.Choice(page, -1, choices=self.reconstructOptionsText, name=_("Reconstruct sentences across paragraphs"))
        sentBox.Add(reconLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        sentBox.Add(self.reconstructModeCombobox, 0, wx.EXPAND | wx.ALL, 5)

        # Sentence breakers
        breakLabel = wx.StaticText(page, -1, _("Sentence breakers:"))
        self.sentenceBreakersEdit = wx.TextCtrl(page, -1, name=_("Sentence breakers"))
        sentBox.Add(breakLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        sentBox.Add(self.sentenceBreakersEdit, 0, wx.EXPAND | wx.ALL, 5)

        # Full width sentence breakers
        fwSentenceBreakLabel = wx.StaticText(page, -1, _("Full width sentence breakers:"))
        self.fullWidthSentenceBreakersEdit = wx.TextCtrl(page, -1, name=_("Full width sentence breakers"))
        sentBox.Add(fwSentenceBreakLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        sentBox.Add(self.fullWidthSentenceBreakersEdit, 0, wx.EXPAND | wx.ALL, 5)

        # Phrase breakers
        phraseBreakLabel = wx.StaticText(page, -1, _("Phrase breakers:"))
        self.phraseBreakersEdit = wx.TextCtrl(page, -1, name=_("Phrase breakers"))
        sentBox.Add(phraseBreakLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        sentBox.Add(self.phraseBreakersEdit, 0, wx.EXPAND | wx.ALL, 5)

        # Full width phrase breakers
        fwPhraseBreakLabel = wx.StaticText(page, -1, _("Full width phrase breakers:"))
        self.fullWidthPhraseBreakersEdit = wx.TextCtrl(page, -1, name=_("Full width phrase breakers"))
        sentBox.Add(fwPhraseBreakLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        sentBox.Add(self.fullWidthPhraseBreakersEdit, 0, wx.EXPAND | wx.ALL, 5)

        # Skippable punctuation
        skipLabel = wx.StaticText(page, -1, _("Skippable punctuation:"))
        self.skippableEdit = wx.TextCtrl(page, -1, name=_("Skippable punctuation"))
        sentBox.Add(skipLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        sentBox.Add(self.skippableEdit, 0, wx.EXPAND | wx.ALL, 5)

        # Capital letters
        capsLabel = wx.StaticText(page, -1, _("Capital letters (no spaces):"))
        self.capitalLettersEdit = wx.TextCtrl(page, -1, name=_("Capital letters"))
        sentBox.Add(capsLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        sentBox.Add(self.capitalLettersEdit, 0, wx.EXPAND | wx.ALL, 5)

        # Lower case letters
        lowerLabel = wx.StaticText(page, -1, _("Lower case letters (no spaces):"))
        self.lowerCaseLettersEdit = wx.TextCtrl(page, -1, name=_("Lower case letters"))
        sentBox.Add(lowerLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        sentBox.Add(self.lowerCaseLettersEdit, 0, wx.EXPAND | wx.ALL, 5)

        # Exceptional abbreviations
        abbrLabel = wx.StaticText(page, -1, _("Exceptional abbreviations (space separated):"))
        self.exceptionalAbbreviationsEdit = wx.TextCtrl(page, -1, name=_("Exceptional abbreviations"))
        sentBox.Add(abbrLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        sentBox.Add(self.exceptionalAbbreviationsEdit, 0, wx.EXPAND | wx.ALL, 5)

        # Blacklist
        blLabel = wx.StaticText(page, -1, _("Blacklist applications for sentence navigation (comma separated):"))
        self.snAppsBlacklistEdit = wx.TextCtrl(page, -1, name=_("Blacklist applications"))
        sentBox.Add(blLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        sentBox.Add(self.snAppsBlacklistEdit, 0, wx.EXPAND | wx.ALL, 5)

        sizer.Add(sentBox, 0, wx.EXPAND | wx.ALL, 10)

        # --- Text navigation group ---
        textBox = wx.StaticBoxSizer(wx.VERTICAL, page, _("Text Navigation (Alt+Shift+Arrows)"))

        # Crackling Volume
        crackleTextLabel = wx.StaticText(page, -1, _("Paragraph crackle volume:"))
        self.textCrackleVolumeSlider = wx.Slider(page, -1, minValue=0, maxValue=100, name=_("Paragraph crackle volume"))
        textBox.Add(crackleTextLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        textBox.Add(self.textCrackleVolumeSlider, 0, wx.EXPAND | wx.ALL, 5)

        # No next text chime
        noTextChimeLabel = wx.StaticText(page, -1, _("No more text units chime volume:"))
        self.noNextTextChimeSlider = wx.Slider(page, -1, minValue=0, maxValue=100, name=_("No more text units chime volume"))
        textBox.Add(noTextChimeLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        textBox.Add(self.noNextTextChimeSlider, 0, wx.EXPAND | wx.ALL, 5)
        
        # Speak error message
        self.noNextTextMessageCheckbox = wx.CheckBox(page, -1, _("Speak message when no more text units found"))
        textBox.Add(self.noNextTextMessageCheckbox, 0, wx.ALL, 5)
        
        sizer.Add(textBox, 0, wx.EXPAND | wx.ALL, 10)


        # --- BrowserNav navigation group ---
        bnBox = wx.StaticBoxSizer(wx.VERTICAL, page, _("Advanced Browser Navigation (BrowserNav)"))

        # Crackling volume
        crackleLabel = wx.StaticText(page, -1, _("Crackling sound volume (during navigation):"))
        self.crackleVolumeSlider = wx.Slider(page, -1, minValue=0, maxValue=100, name=_("Crackling sound volume"))
        bnBox.Add(crackleLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        bnBox.Add(self.crackleVolumeSlider, 0, wx.EXPAND | wx.ALL, 5)

        # Beep volume
        beepLabel = wx.StaticText(page, -1, _("Beeping sound volume:"))
        self.beepVolumeSlider = wx.Slider(page, -1, minValue=0, maxValue=100, name=_("Beeping sound volume"))
        bnBox.Add(beepLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        bnBox.Add(self.beepVolumeSlider, 0, wx.EXPAND | wx.ALL, 5)

        # Skip Clutter volume
        skipLabel = wx.StaticText(page, -1, _("Skip Clutter chime volume:"))
        self.skipChimeVolumeSlider = wx.Slider(page, -1, minValue=0, maxValue=100, name=_("Skip Clutter chime volume"))
        bnBox.Add(skipLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        bnBox.Add(self.skipChimeVolumeSlider, 0, wx.EXPAND | wx.ALL, 5)

        sizer.Add(bnBox, 0, wx.EXPAND | wx.ALL, 10)

        # --- Navigation Layer group ---
        navLayerBox = wx.StaticBoxSizer(wx.VERTICAL, page, _("Navigation Layer (NVDA+Windows+N)"))

        # Pass-through Unknown Keys
        self.navLayerPassThroughCheckbox = wx.CheckBox(page, -1, _("Pass-through unknown keys (Auto-exit on typing)"))
        navLayerBox.Add(self.navLayerPassThroughCheckbox, 0, wx.ALL, 5)

        # Auto-Exit Timeout
        self.navLayerTimeoutCheckbox = wx.CheckBox(page, -1, _("Auto-exit layer after 10 seconds of inactivity"))
        navLayerBox.Add(self.navLayerTimeoutCheckbox, 0, wx.ALL, 5)

        # Play Sounds
        self.navLayerPlaySoundsCheckbox = wx.CheckBox(page, -1, _("Play sounds for layer actions"))
        navLayerBox.Add(self.navLayerPlaySoundsCheckbox, 0, wx.ALL, 5)

        # Available Modes
        modeLabel = wx.StaticText(page, -1, _("Active Navigation Modes:"))
        navLayerBox.Add(modeLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        
        from .navLayer import NavLayerMixin
        self.navLayerAllModes = NavLayerMixin._ALL_MODES
        self.navLayerModeNames = [m["name"] for m in self.navLayerAllModes]
        from gui.nvdaControls import CustomCheckListBox
        self.navLayerModesList = CustomCheckListBox(page, -1, choices=self.navLayerModeNames)
        self.navLayerModesList.SetMinSize((-1, 150))
        navLayerBox.Add(self.navLayerModesList, 0, wx.EXPAND | wx.ALL, 5)

        sizer.Add(navLayerBox, 0, wx.EXPAND | wx.ALL, 10)

        noteLabel = wx.StaticText(page, -1, _("Note: These settings adjust the audio feedback for SentenceNav, TextNav, and BrowserNav integrations."))
        sizer.Add(noteLabel, 0, wx.ALL, 10)

        page.SetSizer(sizer)

    # ── First/Last Item tab ──────────────────────────────────────────────

    def setupFirstLastPage(self, page: Any) -> None:
        """Tab: First/Last Item universal detection settings."""
        sizer = wx.BoxSizer(wx.VERTICAL)

        # Global toggle
        self.flEnableCheckbox = wx.CheckBox(page, -1, _("Enable first/last item detection"))
        sizer.Add(self.flEnableCheckbox, 0, wx.ALL, 10)

        # Detection Mode
        modeBox = wx.StaticBoxSizer(wx.VERTICAL, page, _("Detection mode"))
        modeHelp = wx.StaticText(page, -1, _(
            "Controls how first/last items are identified."
        ))
        modeBox.Add(modeHelp, 0, wx.ALL, 5)
        self.flModeChoice = wx.Choice(page, -1, choices=[
            _("Smart (Recommended) – ignore separators, fall back to any adjacent item"),
            _("Strict – same role only"),
            _("Any adjacent item – standard"),
        ], name=_("Detection mode"))
        modeBox.Add(self.flModeChoice, 0, wx.EXPAND | wx.ALL, 5)
        sizer.Add(modeBox, 0, wx.EXPAND | wx.ALL, 10)

        # Detection scope
        scopeBox = wx.StaticBoxSizer(wx.VERTICAL, page, _("Detection scope"))
        self.flScopeAll = wx.RadioButton(page, -1, _("Apply to all roles"), style=wx.RB_GROUP)
        self.flScopeSelected = wx.RadioButton(page, -1, _("Apply to selected roles only"))
        self.flSelectRolesBtn = wx.Button(page, -1, _("Select roles..."))
        self.flSelectRolesBtn.Enable(False)
        scopeBox.Add(self.flScopeAll, 0, wx.ALL, 5)
        scopeBox.Add(self.flScopeSelected, 0, wx.ALL, 5)
        scopeBox.Add(self.flSelectRolesBtn, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        self.Bind(wx.EVT_RADIOBUTTON, self._on_fl_scope_changed, self.flScopeAll)
        self.Bind(wx.EVT_RADIOBUTTON, self._on_fl_scope_changed, self.flScopeSelected)
        self.Bind(wx.EVT_BUTTON, self._on_fl_select_roles, self.flSelectRolesBtn)
        sizer.Add(scopeBox, 0, wx.EXPAND | wx.ALL, 10)

        # Solo items behavior
        soloBox = wx.StaticBoxSizer(wx.VERTICAL, page, _("Solo items"))
        soloHelp = wx.StaticText(page, -1, _(
            "Solo items are items that have no siblings of the same type."
        ))
        soloBox.Add(soloHelp, 0, wx.ALL, 5)
        soloLabel = wx.StaticText(page, -1, _("Behavior:"))
        self.flSoloChoice = wx.Choice(page, -1, choices=[
            _("Detect as first item"),
            _("Detect as last item"),
            _("Don't detect solo items"),
        ], name=_("Solo item behavior"))
        soloBox.Add(soloLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        soloBox.Add(self.flSoloChoice, 0, wx.EXPAND | wx.ALL, 5)
        sizer.Add(soloBox, 0, wx.EXPAND | wx.ALL, 10)

        # Note about fallback
        noteLabel = wx.StaticText(page, -1, _(
            "Note: Fallback behavior when no first/last sound exists can be configured in the General tab under \"When no sound for first/last item\"."
        ))
        sizer.Add(noteLabel, 0, wx.ALL, 10)

        sizer.AddStretchSpacer()
        page.SetSizer(sizer)

    def setupSystemStatusPage(self, page: Any) -> None:
        sizer = wx.BoxSizer(wx.VERTICAL)

        # Master enable
        self.sysStatusEnableCheckbox = wx.CheckBox(page, -1, _("Enable system status sounds"))
        sizer.Add(self.sysStatusEnableCheckbox, 0, wx.ALL, 10)

        # Volume slider
        volLabel = wx.StaticText(page, -1, _("System status sounds volume:"))
        self.sysStatusVolumeSlider = wx.Slider(page, -1, minValue=0, maxValue=100, name=_("System status sounds volume"))
        sizer.Add(volLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 10)
        sizer.Add(self.sysStatusVolumeSlider, 0, wx.EXPAND | wx.BOTTOM | wx.LEFT | wx.RIGHT, 5)

        # USB monitoring mode
        usbBox = wx.StaticBoxSizer(wx.VERTICAL, page, _("USB Monitoring"))
        self.sysAllUsbCheckbox = wx.CheckBox(page, -1, _("Monitor all USB devices (keyboard, mouse, storage, etc.)"))
        usbBox.Add(self.sysAllUsbCheckbox, 0, wx.ALL, 5)
        sizer.Add(usbBox, 0, wx.EXPAND | wx.ALL, 10)

        # Per-event toggles
        eventsBox = wx.StaticBoxSizer(wx.VERTICAL, page, _("Events"))

        self.sysAcEnableCheckbox = wx.CheckBox(page, -1, _("AC power connected/disconnected"))
        eventsBox.Add(self.sysAcEnableCheckbox, 0, wx.ALL, 5)
        self.sysBatteryEnableCheckbox = wx.CheckBox(page, -1, _("Battery level changes (low, critical, full)"))
        eventsBox.Add(self.sysBatteryEnableCheckbox, 0, wx.ALL, 5)
        self.sysUsbEnableCheckbox = wx.CheckBox(page, -1, _("USB device plug/unplug"))
        eventsBox.Add(self.sysUsbEnableCheckbox, 0, wx.ALL, 5)
        self.sysVolumeEnableCheckbox = wx.CheckBox(page, -1, _("Storage volume mount/unmount"))
        eventsBox.Add(self.sysVolumeEnableCheckbox, 0, wx.ALL, 5)
        self.sysNetworkEnableCheckbox = wx.CheckBox(page, -1, _("Network connect/disconnect"))
        eventsBox.Add(self.sysNetworkEnableCheckbox, 0, wx.ALL, 5)
        self.sysWakeEnableCheckbox = wx.CheckBox(page, -1, _("System wake/sleep"))
        eventsBox.Add(self.sysWakeEnableCheckbox, 0, wx.ALL, 5)

        sizer.Add(eventsBox, 0, wx.EXPAND | wx.ALL, 10)

        # Battery thresholds
        thresholdBox = wx.StaticBoxSizer(wx.VERTICAL, page, _("Battery Thresholds"))

        lowLabel = wx.StaticText(page, -1, _("Low battery threshold (%):"))
        self.sysBatteryLowSpin = wx.SpinCtrl(page, -1, min=0, max=100, initial=20, name=_("Low battery threshold"))
        thresholdBox.Add(lowLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        thresholdBox.Add(self.sysBatteryLowSpin, 0, wx.EXPAND | wx.ALL, 5)

        critLabel = wx.StaticText(page, -1, _("Critical battery threshold (%):"))
        self.sysBatteryCriticalSpin = wx.SpinCtrl(page, -1, min=0, max=100, initial=10, name=_("Critical battery threshold"))
        thresholdBox.Add(critLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        thresholdBox.Add(self.sysBatteryCriticalSpin, 0, wx.EXPAND | wx.ALL, 5)

        sizer.Add(thresholdBox, 0, wx.EXPAND | wx.ALL, 10)

        # Check intervals
        intervalBox = wx.StaticBoxSizer(wx.VERTICAL, page, _("Check Intervals"))

        netLabel = wx.StaticText(page, -1, _("Network check interval (seconds):"))
        self.sysNetworkIntervalSpin = wx.SpinCtrl(page, -1, min=5, max=300, initial=15, name=_("Network check interval"))
        intervalBox.Add(netLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        intervalBox.Add(self.sysNetworkIntervalSpin, 0, wx.EXPAND | wx.ALL, 5)

        batLabel = wx.StaticText(page, -1, _("Battery check interval (seconds):"))
        self.sysBatteryIntervalSpin = wx.SpinCtrl(page, -1, min=5, max=300, initial=30, name=_("Battery check interval"))
        intervalBox.Add(batLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        intervalBox.Add(self.sysBatteryIntervalSpin, 0, wx.EXPAND | wx.ALL, 5)

        sizer.Add(intervalBox, 0, wx.EXPAND | wx.ALL, 10)

        # Sound file naming note
        noteBox = wx.StaticBoxSizer(wx.VERTICAL, page, _("Custom Sound Files"))
        note = wx.StaticText(page, -1, _(
            "Place .wav files in your theme folder with these names:\n"
            "sys_ac_plug.wav, sys_ac_unplug.wav, sys_battery_low.wav,\n"
            "sys_battery_critical.wav, sys_battery_full.wav, sys_usb_plug.wav,\n"
            "sys_usb_unplug.wav, sys_volume_plug.wav, sys_volume_unplug.wav,\n"
            "sys_network_connect.wav, sys_network_disconnect.wav,\n"
            "sys_wake.wav, sys_sleep.wav"
        ))
        noteBox.Add(note, 0, wx.ALL, 10)
        sizer.Add(noteBox, 0, wx.EXPAND | wx.ALL, 10)

        sizer.AddStretchSpacer()
        page.SetSizer(sizer)

    def setupEmojiPage(self, page: Any) -> None:
        sizer = wx.BoxSizer(wx.VERTICAL)

        # Master enable
        self.emojiEnableCheckbox = wx.CheckBox(page, -1, _("Enable emoji sounds and speech prefix"))
        sizer.Add(self.emojiEnableCheckbox, 0, wx.ALL, 10)

        # ── Sound Settings ──
        soundBox = wx.StaticBoxSizer(wx.VERTICAL, page, _("Sound Settings"))
        self.emojiSoundCheckbox = wx.CheckBox(page, -1, _("Play sound when emoji is encountered"))
        soundBox.Add(self.emojiSoundCheckbox, 0, wx.ALL, 5)

        # Sound position
        sndPosGrid = wx.FlexGridSizer(2, 2, 5, 10)
        sndPosLabel = wx.StaticText(page, -1, _("Sound position:"))
        self.emojiSoundPositionChoice = wx.Choice(page, -1, choices=[
            _("Before emoji"),
            _("After emoji"),
            _("Before and after"),
            _("No sound"),
        ], name=_("Emoji sound position"))
        sndPosGrid.Add(sndPosLabel, 0, wx.ALIGN_CENTER_VERTICAL)
        sndPosGrid.Add(self.emojiSoundPositionChoice, 1, wx.EXPAND)
        # Sound repeat
        sndRepeatLabel = wx.StaticText(page, -1, _("Sound repeat:"))
        self.emojiSoundRepeatChoice = wx.Choice(page, -1, choices=[
            _("Once per emoji character"),
            _("Once per text block"),
        ], name=_("Emoji sound repeat"))
        sndPosGrid.Add(sndRepeatLabel, 0, wx.ALIGN_CENTER_VERTICAL)
        sndPosGrid.Add(self.emojiSoundRepeatChoice, 1, wx.EXPAND)
        soundBox.Add(sndPosGrid, 0, wx.EXPAND | wx.ALL, 5)

        # Volume
        volGrid = wx.BoxSizer(wx.HORIZONTAL)
        volLabel = wx.StaticText(page, -1, _("Volume:"))
        self.emojiVolumeSlider = wx.Slider(page, -1, minValue=0, maxValue=100, name=_("Emoji sound volume"))
        self.emojiVolumeValueLabel = wx.StaticText(page, -1, "20%")
        volGrid.Add(volLabel, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 5)
        volGrid.Add(self.emojiVolumeSlider, 1, wx.EXPAND | wx.RIGHT, 5)
        volGrid.Add(self.emojiVolumeValueLabel, 0, wx.ALIGN_CENTER_VERTICAL)
        soundBox.Add(volGrid, 0, wx.EXPAND | wx.ALL, 5)
        self.emojiVolumeSlider.Bind(wx.EVT_SLIDER, self._onEmojiVolumeChanged)

        # Delay
        delayGrid = wx.FlexGridSizer(2, 2, 5, 10)
        delayBeforeLabel = wx.StaticText(page, -1, _("Delay before sound (ms):"))
        self.emojiDelayBeforeSpin = wx.SpinCtrl(page, -1, min=0, max=5000, initial=0, name=_("Delay before emoji sound"))
        delayGrid.Add(delayBeforeLabel, 0, wx.ALIGN_CENTER_VERTICAL)
        delayGrid.Add(self.emojiDelayBeforeSpin, 0, wx.EXPAND)
        delayAfterLabel = wx.StaticText(page, -1, _("Delay after sound (ms):"))
        self.emojiDelayAfterSpin = wx.SpinCtrl(page, -1, min=0, max=5000, initial=0, name=_("Delay after emoji sound"))
        delayGrid.Add(delayAfterLabel, 0, wx.ALIGN_CENTER_VERTICAL)
        delayGrid.Add(self.emojiDelayAfterSpin, 0, wx.EXPAND)
        soundBox.Add(delayGrid, 0, wx.EXPAND | wx.ALL, 5)

        sizer.Add(soundBox, 0, wx.EXPAND | wx.ALL, 5)

        # ── Prefix Settings ──
        prefixBox = wx.StaticBoxSizer(wx.VERTICAL, page, _("Speech Prefix Settings"))
        self.emojiPrefixCheckbox = wx.CheckBox(page, -1, _("Speak prefix text before emoji descriptions"))
        prefixBox.Add(self.emojiPrefixCheckbox, 0, wx.ALL, 5)

        prefGrid = wx.FlexGridSizer(4, 2, 5, 10)
        # Prefix position
        posLabel = wx.StaticText(page, -1, _("Prefix position:"))
        self.emojiPositionChoice = wx.Choice(page, -1, choices=[
            _("Before emoji"),
            _("After emoji"),
            _("Before and after"),
            _("No prefix"),
        ], name=_("Prefix position"))
        prefGrid.Add(posLabel, 0, wx.ALIGN_CENTER_VERTICAL)
        prefGrid.Add(self.emojiPositionChoice, 1, wx.EXPAND)
        # Prefix repeat
        prefRepeatLabel = wx.StaticText(page, -1, _("Prefix repeat:"))
        self.emojiPrefixRepeatChoice = wx.Choice(page, -1, choices=[
            _("Once per emoji character"),
            _("Once per text block"),
        ], name=_("Emoji prefix repeat"))
        prefGrid.Add(prefRepeatLabel, 0, wx.ALIGN_CENTER_VERTICAL)
        prefGrid.Add(self.emojiPrefixRepeatChoice, 1, wx.EXPAND)
        # Prefix text
        prefixLabel = wx.StaticText(page, -1, _("Prefix text:"))
        self.emojiPrefixTextCtrl = wx.TextCtrl(page, -1, name=_("Emoji prefix text"))
        prefGrid.Add(prefixLabel, 0, wx.ALIGN_CENTER_VERTICAL)
        prefGrid.Add(self.emojiPrefixTextCtrl, 1, wx.EXPAND)
        # Suffix text
        suffixLabel = wx.StaticText(page, -1, _("Suffix text:"))
        self.emojiSuffixTextCtrl = wx.TextCtrl(page, -1, name=_("Emoji suffix text"))
        prefGrid.Add(suffixLabel, 0, wx.ALIGN_CENTER_VERTICAL)
        prefGrid.Add(self.emojiSuffixTextCtrl, 1, wx.EXPAND)
        prefixBox.Add(prefGrid, 0, wx.EXPAND | wx.ALL, 5)

        # Suppress role sound
        self.emojiSuppressRoleCheckbox = wx.CheckBox(page, -1, _("Suppress role sound (e.g. \"list item\") when emoji is present"))
        prefixBox.Add(self.emojiSuppressRoleCheckbox, 0, wx.ALL, 5)

        sizer.Add(prefixBox, 0, wx.EXPAND | wx.ALL, 5)

        # ── Category Settings ──
        catBox = wx.StaticBoxSizer(wx.VERTICAL, page, _("Emoji Categories"))
        self.emojiCatCheckboxes = {}
        self.emojiSoundCatCheckboxes: dict[Any, Any] = {}
        self.emojiCatPrefixTextCtrls: dict[Any, Any] = {}
        self.emojiCatSuffixTextCtrls: dict[Any, Any] = {}
        cats = [
            ("emoji_cat_smileys", _("Smileys & Emotion"), "smileys"),
            ("emoji_cat_people", _("People & Body"), "people"),
            ("emoji_cat_animals", _("Animals & Nature"), "animals"),
            ("emoji_cat_food", _("Food & Drink"), "food"),
            ("emoji_cat_travel", _("Travel & Places"), "travel"),
            ("emoji_cat_activities", _("Activities"), "activities"),
            ("emoji_cat_objects", _("Objects"), "objects"),
            ("emoji_cat_symbols", _("Symbols"), "symbols"),
            ("emoji_cat_flags", _("Flags"), "flags"),
        ]
        for key, label, _cat_name in cats:
            cb = wx.CheckBox(page, -1, label)
            self.emojiCatCheckboxes[key] = cb
            catBox.Add(cb, 0, wx.ALL, 5)
        sizer.Add(catBox, 0, wx.EXPAND | wx.ALL, 5)

        # ── Advanced Settings ──
        advBox = wx.StaticBoxSizer(wx.VERTICAL, page, _("Advanced Settings"))
        self.advPerCategoryBtn = wx.Button(page, -1, _("Per-category prefix text, sound position, and volume..."))
        advBox.Add(self.advPerCategoryBtn, 0, wx.ALL, 5)
        self.Bind(wx.EVT_BUTTON, self.onEmojiPerCategory, self.advPerCategoryBtn)

        # Blacklist
        blLabel = wx.StaticText(page, -1, _("Emoji blacklist (type or paste emoji characters to exclude):"))
        advBox.Add(blLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        self.emojiBlacklistCtrl = wx.TextCtrl(page, -1, name=_("Emoji blacklist"))
        advBox.Add(self.emojiBlacklistCtrl, 0, wx.EXPAND | wx.ALL, 5)

        # Custom descriptions
        descLabel = wx.StaticText(page, -1, _("Custom descriptions (JSON format, e.g. {\"😊\": \"face smile\"}):"))
        advBox.Add(descLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        self.emojiCustomDescCtrl = wx.TextCtrl(page, -1, name=_("Custom emoji descriptions"))
        advBox.Add(self.emojiCustomDescCtrl, 0, wx.EXPAND | wx.ALL, 5)

        sizer.Add(advBox, 0, wx.EXPAND | wx.ALL, 5)

        # ── Test Area ──
        testBox = wx.StaticBoxSizer(wx.VERTICAL, page, _("Test Emoji Processing"))
        testLabel = wx.StaticText(page, -1, _("Type text with emoji to preview:"))
        testBox.Add(testLabel, 0, wx.TOP | wx.LEFT | wx.RIGHT, 5)
        testInputSizer = wx.BoxSizer(wx.HORIZONTAL)
        self.emojiTestInput = wx.TextCtrl(page, -1, value=_("Hello 😊 world 🌍!"), name=_("Test emoji text"))
        testInputSizer.Add(self.emojiTestInput, 1, wx.EXPAND | wx.ALL, 5)
        self.emojiTestBtn = wx.Button(page, -1, _("&Test"))
        testInputSizer.Add(self.emojiTestBtn, 0, wx.ALL, 5)
        testBox.Add(testInputSizer, 0, wx.EXPAND)
        self.Bind(wx.EVT_BUTTON, self.onEmojiTest, self.emojiTestBtn)
        sizer.Add(testBox, 0, wx.EXPAND | wx.ALL, 5)

        # ── Export/Import ──
        ioBox = wx.BoxSizer(wx.HORIZONTAL)
        self.emojiExportBtn = wx.Button(page, -1, _("&Export emoji settings..."))
        self.emojiImportBtn = wx.Button(page, -1, _("&Import emoji settings..."))
        ioBox.Add(self.emojiExportBtn, 0, wx.ALL, 5)
        ioBox.Add(self.emojiImportBtn, 0, wx.ALL, 5)
        self.Bind(wx.EVT_BUTTON, self.onEmojiExport, self.emojiExportBtn)
        self.Bind(wx.EVT_BUTTON, self.onEmojiImport, self.emojiImportBtn)
        sizer.Add(ioBox, 0, wx.ALIGN_CENTER | wx.ALL, 5)

        # Note about role assignment
        noteBox = wx.StaticBoxSizer(wx.VERTICAL, page, _("Note"))
        note = wx.StaticText(page, -1, _(
            "Emoji sounds can be assigned in your theme by creating sound files\n"
            "named emoji.wav, emoji_smileys.wav, emoji_people.wav, etc.\n"
            "Per-category files take priority over the general emoji.wav."
        ))
        noteBox.Add(note, 0, wx.ALL, 10)
        sizer.Add(noteBox, 0, wx.EXPAND | wx.ALL, 5)

        sizer.AddStretchSpacer()
        page.SetSizer(sizer)

    def setupClipboardPage(self, page: Any) -> None:
        sizer = wx.BoxSizer(wx.VERTICAL)

        # Master toggle
        self.clipboardEnableCheckbox = wx.CheckBox(page, -1, _("Enable clipboard announcements"))
        sizer.Add(self.clipboardEnableCheckbox, 0, wx.ALL, 10)

        self.clipboardInnerPanel = wx.Panel(page)
        innerPanel = self.clipboardInnerPanel
        innerSizer = wx.BoxSizer(wx.VERTICAL)

        # Announce mode
        modeBox = wx.StaticBoxSizer(wx.VERTICAL, innerPanel, _("Announcement Mode"))
        self.clipboardModeChoice = wx.Choice(innerPanel, -1, choices=[
            _("Speech and Sound"),
            _("Speech only"),
            _("Sound only"),
        ], name=_("Clipboard announcement mode"))
        modeBox.Add(self.clipboardModeChoice, 0, wx.EXPAND | wx.ALL, 5)
        innerSizer.Add(modeBox, 0, wx.EXPAND | wx.ALL, 5)

        # Volume and delay
        volDelayGrid = wx.FlexGridSizer(2, 2, 5, 10)
        volLabel = wx.StaticText(innerPanel, -1, _("Sound volume:"))
        self.clipboardVolumeSlider = wx.Slider(innerPanel, -1, minValue=0, maxValue=100, name=_("Clipboard sound volume"))
        volDelayGrid.Add(volLabel, 0, wx.ALIGN_CENTER_VERTICAL)
        volDelayGrid.Add(self.clipboardVolumeSlider, 1, wx.EXPAND)
        delayLabel = wx.StaticText(innerPanel, -1, _("Announcement delay (ms):"))
        self.clipboardDelaySpin = wx.SpinCtrl(innerPanel, -1, min=0, max=500, initial=50, name=_("Clipboard announcement delay"))
        volDelayGrid.Add(delayLabel, 0, wx.ALIGN_CENTER_VERTICAL)
        volDelayGrid.Add(self.clipboardDelaySpin, 0, wx.EXPAND)
        innerSizer.Add(volDelayGrid, 0, wx.EXPAND | wx.ALL, 5)

        # Per-action controls in a list
        actionsBox = wx.StaticBoxSizer(wx.VERTICAL, innerPanel, _("Per-Action Settings"))
        self.clipboardActionList = wx.ListCtrl(innerPanel, style=wx.LC_REPORT | wx.LC_SINGLE_SEL, name=_("Clipboard actions"))
        self.clipboardActionList.AppendColumn(_("Action"), width=120)
        self.clipboardActionList.AppendColumn(_("Enabled"), width=70)
        self.clipboardActionList.AppendColumn(_("Sound"), width=60)
        self.clipboardActionList.AppendColumn(_("Speech"), width=60)
        self.clipboardActionList.SetMinSize((-1, 180))
        actionsBox.Add(self.clipboardActionList, 1, wx.EXPAND | wx.ALL, 5)

        btnSizer = wx.BoxSizer(wx.HORIZONTAL)
        self.clipboardPerActionBtn = wx.Button(innerPanel, -1, _("Edit per-action settings..."))
        self.clipboardCustomTextBtn = wx.Button(innerPanel, -1, _("Customize speech text..."))
        btnSizer.Add(self.clipboardPerActionBtn, 0, wx.ALL, 5)
        btnSizer.Add(self.clipboardCustomTextBtn, 0, wx.ALL, 5)
        actionsBox.Add(btnSizer, 0, wx.ALIGN_CENTER, 5)
        innerSizer.Add(actionsBox, 1, wx.EXPAND | wx.ALL, 5)

        # Note about Studio
        noteBox = wx.StaticBoxSizer(wx.VERTICAL, innerPanel, _("Custom Sounds"))
        note = wx.StaticText(innerPanel, -1, _(
            "Assign sounds for clipboard actions in the Audio Themes Studio.\n"
            "Place sound files named clipboard_copy.wav, clipboard_cut.wav, etc.\n"
            "in your theme folder, or use the Studio to assign any audio file."
        ))
        noteBox.Add(note, 0, wx.ALL, 10)
        innerSizer.Add(noteBox, 0, wx.EXPAND | wx.ALL, 5)

        innerPanel.SetSizer(innerSizer)

        # Binding for master toggle
        self.Bind(wx.EVT_CHECKBOX, self._on_clipboard_enabled_changed, self.clipboardEnableCheckbox)
        self.Bind(wx.EVT_BUTTON, self._on_clipboard_per_action, self.clipboardPerActionBtn)
        self.Bind(wx.EVT_BUTTON, self._on_clipboard_custom_text, self.clipboardCustomTextBtn)
        self.Bind(wx.EVT_LIST_ITEM_ACTIVATED, self._on_clipboard_per_action, self.clipboardActionList)

        # Populate action list
        self._clipboard_actions = [
            ("clipboard_copy", _("Copy"), "clipboard_copy"),
            ("clipboard_cut", _("Cut"), "clipboard_cut"),
            ("clipboard_paste", _("Paste"), "clipboard_paste"),
            ("clipboard_selectall", _("Select All"), "clipboard_selectall"),
            ("clipboard_undo", _("Undo"), "clipboard_undo"),
            ("clipboard_redo", _("Redo"), "clipboard_redo"),
            ("clipboard_pasteplain", _("Paste Plain"), "clipboard_pasteplain"),
            ("clipboard_redo2", _("Redo (Alt)"), "clipboard_redo2"),
        ]
        for idx, (_config_key, label, _action_id) in enumerate(self._clipboard_actions):
            idx2 = self.clipboardActionList.InsertItem(self.clipboardActionList.GetItemCount(), label)
            self.clipboardActionList.SetItemData(idx2, idx)

        sizer.Add(innerPanel, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        page.SetSizer(sizer)
        self.clipboardInnerPanel.Show(self.clipboardEnableCheckbox.IsChecked())

    def _on_clipboard_enabled_changed(self, event: Any) -> None:
        self.clipboardInnerPanel.Show(event.IsChecked())
        self.clipboardInnerPanel.GetParent().Layout()

    def _on_clipboard_per_action(self, event: Any) -> None:
        # The dialog only stages the choices: writing the configuration here
        # would survive the settings dialog's Cancel button.  onSave writes
        # them, like every other option.
        dlg = wx.Dialog(self, title=_("Per-Action Clipboard Settings"))
        mainSizer = wx.BoxSizer(wx.VERTICAL)
        helpText = wx.StaticText(dlg, -1, _("Configure each clipboard action individually:"))
        mainSizer.Add(helpText, 0, wx.ALL, 10)
        grid = wx.FlexGridSizer(len(self._clipboard_actions) + 1, 4, 5, 10)
        grid.Add(wx.StaticText(dlg, -1, _("Action")), 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(wx.StaticText(dlg, -1, _("Enabled")), 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(wx.StaticText(dlg, -1, _("Play Sound")), 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(wx.StaticText(dlg, -1, _("Speak Message")), 0, wx.ALIGN_CENTER_VERTICAL)
        self._clipboard_action_cbs = {}
        for config_key, label, _action_id in self._clipboard_actions:
            action_label = wx.StaticText(dlg, -1, label)
            # The column headers are separate text, so a box with no label of
            # its own is announced as nothing but "checkbox".  Each box names
            # the action and the column it belongs to.
            enabled_cb = wx.CheckBox(dlg, -1, "", name="%s: %s" % (label, _("Enabled")))
            enabled_cb.SetValue(self._clipboard_action_setting(config_key, True))
            sound_cb = wx.CheckBox(dlg, -1, "", name="%s: %s" % (label, _("Play Sound")))
            sound_cb.SetValue(self._clipboard_action_setting(config_key + "_sound", True))
            speech_cb = wx.CheckBox(dlg, -1, "", name="%s: %s" % (label, _("Speak Message")))
            speech_cb.SetValue(self._clipboard_action_setting(config_key + "_speech", True))
            self._clipboard_action_cbs[config_key] = (enabled_cb, sound_cb, speech_cb)
            grid.Add(action_label, 0, wx.ALIGN_CENTER_VERTICAL)
            grid.Add(enabled_cb, 0, wx.ALIGN_CENTER)
            grid.Add(sound_cb, 0, wx.ALIGN_CENTER)
            grid.Add(speech_cb, 0, wx.ALIGN_CENTER)
        mainSizer.Add(grid, 0, wx.EXPAND | wx.ALL, 10)
        btnSizer = dlg.CreateButtonSizer(wx.OK | wx.CANCEL)
        mainSizer.Add(btnSizer, 0, wx.ALIGN_CENTER | wx.ALL, 10)
        dlg.SetSizer(mainSizer)
        dlg.Fit()
        if dlg.ShowModal() == wx.ID_OK:
            pending = dict(getattr(self, "_pending_clipboard_actions", {}))
            for config_key, (enabled_cb, sound_cb, speech_cb) in self._clipboard_action_cbs.items():
                pending[config_key] = enabled_cb.IsChecked()
                pending[config_key + "_sound"] = sound_cb.IsChecked()
                pending[config_key + "_speech"] = speech_cb.IsChecked()
            self._pending_clipboard_actions = pending
            self._init_clipboard_action_list()
        dlg.Destroy()

    def _clipboard_action_setting(self, key: str, default: bool = True) -> Any:
        """The staged value for one clipboard option, else the saved one."""
        pending = getattr(self, "_pending_clipboard_actions", None)
        if pending is not None and key in pending:
            return pending[key]
        return config.conf["audiothemes"].get(key, default)

    def _on_clipboard_custom_text(self, event: Any) -> None:
        conf = config.conf["audiothemes"]
        import json
        try:
            raw = getattr(self, "_pending_clipboard_texts", None)
            if raw is None:
                raw = conf.get("clipboard_custom_texts", "{}")
            custom_texts = json.loads(raw) if isinstance(raw, str) else raw
        except Exception:
            custom_texts = {}
        dlg = wx.Dialog(self, title=_("Custom Clipboard Speech Text"))
        mainSizer = wx.BoxSizer(wx.VERTICAL)
        helpText = wx.StaticText(dlg, -1, _("Customize what NVDA speaks for each clipboard action.\nLeave empty to use defaults."))
        mainSizer.Add(helpText, 0, wx.ALL, 10)
        from .clipboard import ACTION_MAP
        self._clipboard_text_ctrls = {}
        grid = wx.FlexGridSizer(len(ACTION_MAP), 2, 5, 10)
        for action_id, (_action_prop, _action_cfg_key, _default_text) in ACTION_MAP.items():
            label = wx.StaticText(dlg, -1, action_id.capitalize())
            ctrl = wx.TextCtrl(dlg, -1, value=custom_texts.get(action_id, ""), name=_("Custom text for %s") % action_id)
            self._clipboard_text_ctrls[action_id] = ctrl
            grid.Add(label, 0, wx.ALIGN_CENTER_VERTICAL)
            grid.Add(ctrl, 1, wx.EXPAND)
        mainSizer.Add(grid, 0, wx.EXPAND | wx.ALL, 10)
        btnSizer = dlg.CreateButtonSizer(wx.OK | wx.CANCEL)
        mainSizer.Add(btnSizer, 0, wx.ALIGN_CENTER | wx.ALL, 10)
        dlg.SetSizer(mainSizer)
        dlg.SetMinSize((400, 350))
        dlg.Fit()
        if dlg.ShowModal() == wx.ID_OK:
            new_texts = {}
            for action_id, ctrl in self._clipboard_text_ctrls.items():
                val = ctrl.GetValue().strip()
                if val:
                    new_texts[action_id] = val
            self._pending_clipboard_texts: Any = json.dumps(new_texts)
        dlg.Destroy()

    def _init_clipboard_action_list(self) -> None:
        for i, (config_key, _label, _action_id) in enumerate(self._clipboard_actions):
            enabled = self._clipboard_action_setting(config_key, True)
            has_sound = self._clipboard_action_setting(config_key + "_sound", True)
            has_speech = self._clipboard_action_setting(config_key + "_speech", True)
            self.clipboardActionList.SetItem(i, 1, _("Yes") if enabled else _("No"))
            self.clipboardActionList.SetItem(i, 2, _("Yes") if has_sound else _("No"))
            self.clipboardActionList.SetItem(i, 3, _("Yes") if has_speech else _("No"))

    def onSelectRoles(self, event: Any) -> None:
        dlg = RoleSelectionDialog(self)
        if dlg.ShowModal() == wx.ID_OK:
            self.blacklisted_roles = dlg.getBlacklistedRoles()
        dlg.Destroy()

    def onDuckingCategories(self, event: Any) -> None:
        dlg = DuckingCategoriesDialog(self)
        if dlg.ShowModal() == wx.ID_OK:
            self._ducking_categories = dlg.getCategories()
        dlg.Destroy()

    def onSuppressCategories(self, event: Any) -> None:
        dlg = SuppressCategoriesDialog(self)
        if dlg.ShowModal() == wx.ID_OK:
            self._suppress_categories = dlg.getCategories()
        dlg.Destroy()

    def _onEmojiVolumeChanged(self, event: Any) -> None:
        val = self.emojiVolumeSlider.GetValue()
        self.emojiVolumeValueLabel.SetLabel(_("%d%%") % val)

    def _onEmojiCatVolumeTouched(self, cat_id: Any) -> None:
        """Remember that the user set this category's volume."""
        self._emojiCatVolTouched.add(cat_id)

    def onEmojiPerCategory(self, event: Any) -> None:
        """Dialog for per-category prefix text, sound position, and volume."""
        from .emoji_handler import CATEGORY_NAMES
        dlg = wx.Dialog(self, title=_("Per-Category Emoji Settings"))
        panel = dlg
        mainSizer = wx.BoxSizer(wx.VERTICAL)
        helpText = wx.StaticText(panel, -1, _(
            "Configure per-category prefix text, sound position, and volume.\n"
            "Leave a field empty to use the global setting."
        ))
        mainSizer.Add(helpText, 0, wx.ALL, 10)

        # Load current JSON configs
        import json
        try:
            pfx_raw = config.conf["audiothemes"].get("emoji_prefix_text_per_category", "{}")
            pfx_per_cat = json.loads(pfx_raw) if isinstance(pfx_raw, str) else pfx_raw
        except Exception:
            pfx_per_cat = {}
        try:
            sfx_raw = config.conf["audiothemes"].get("emoji_suffix_text_per_category", "{}")
            sfx_per_cat = json.loads(sfx_raw) if isinstance(sfx_raw, str) else sfx_raw
        except Exception:
            sfx_per_cat = {}
        try:
            snd_pos_raw = config.conf["audiothemes"].get("emoji_sound_position_per_category", "{}")
            snd_pos_per_cat = json.loads(snd_pos_raw) if isinstance(snd_pos_raw, str) else snd_pos_raw
        except Exception:
            snd_pos_per_cat = {}
        try:
            vol_raw = config.conf["audiothemes"].get("emoji_volume_per_category", "{}")
            vol_per_cat = json.loads(vol_raw) if isinstance(vol_raw, str) else vol_raw
        except Exception:
            vol_per_cat = {}

        # Grid of controls
        grid = wx.FlexGridSizer(len(CATEGORY_NAMES) + 1, 5, 5, 10)
        grid.Add(wx.StaticText(panel, -1, _("Category")), 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(wx.StaticText(panel, -1, _("Prefix Text")), 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(wx.StaticText(panel, -1, _("Suffix Text")), 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(wx.StaticText(panel, -1, _("Sound Position")), 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(wx.StaticText(panel, -1, _("Volume (0-100)")), 0, wx.ALIGN_CENTER_VERTICAL)

        self._emojiCatPrefixCtrls = {}
        self._emojiCatSuffixCtrls = {}
        self._emojiCatSoundPosCtrls = {}
        self._emojiCatVolCtrls = {}
        # A row nobody touches keeps whatever it had; a row the user changes
        # stores its number, and 0 is a real number (mute).
        self._emojiCatVolTouched: set[int] = set()
        try:
            global_volume = int(config.conf["audiothemes"].get("emoji_volume", 20))
        except (TypeError, ValueError):
            global_volume = 20
        pos_choices = ["", _("Before"), _("After"), _("Before and after"), _("No sound")]
        pos_values = ["", "before", "after", "both", "none"]

        for cat_id in sorted(CATEGORY_NAMES.keys()):
            cat_name = CATEGORY_NAMES[cat_id]
            catLabel = wx.StaticText(panel, -1, cat_name.capitalize())
            grid.Add(catLabel, 0, wx.ALIGN_CENTER_VERTICAL)

            pfxCtrl = wx.TextCtrl(panel, -1, value=pfx_per_cat.get(cat_name, ""), name=_("Prefix text for %s") % cat_name)
            self._emojiCatPrefixCtrls[cat_id] = pfxCtrl
            grid.Add(pfxCtrl, 1, wx.EXPAND)

            sfxCtrl = wx.TextCtrl(panel, -1, value=sfx_per_cat.get(cat_name, ""), name=_("Suffix text for %s") % cat_name)
            self._emojiCatSuffixCtrls[cat_id] = sfxCtrl
            grid.Add(sfxCtrl, 1, wx.EXPAND)

            cur_pos = snd_pos_per_cat.get(cat_name, "")
            posChoice = wx.Choice(panel, -1, choices=pos_choices, name=_("Sound position for %s") % cat_name)
            if cur_pos in pos_values:
                posChoice.SetSelection(pos_values.index(cur_pos))
            self._emojiCatSoundPosCtrls[cat_id] = posChoice
            grid.Add(posChoice, 1, wx.EXPAND)

            cur_vol = vol_per_cat.get(cat_name, "")
            try:
                shown_vol = int(cur_vol)
            except (TypeError, ValueError):
                # Nothing stored: show the volume this category follows now.
                shown_vol = global_volume
            volCtrl = wx.SpinCtrl(panel, -1, min=0, max=100, initial=shown_vol, name=_("Volume for %s") % cat_name)
            volCtrl.Bind(wx.EVT_SPINCTRL, lambda e, c=cat_id: self._onEmojiCatVolumeTouched(c))
            volCtrl.Bind(wx.EVT_TEXT, lambda e, c=cat_id: self._onEmojiCatVolumeTouched(c))
            self._emojiCatVolCtrls[cat_id] = volCtrl
            grid.Add(volCtrl, 0, wx.EXPAND)

        mainSizer.Add(grid, 0, wx.EXPAND | wx.ALL, 10)

        btnSizer = dlg.CreateButtonSizer(wx.OK | wx.CANCEL)
        mainSizer.Add(btnSizer, 0, wx.ALIGN_CENTER | wx.ALL, 10)

        dlg.SetSizer(mainSizer)
        dlg.SetMinSize((600, 400))
        dlg.Fit()
        dlg.CenterOnParent()

        if dlg.ShowModal() == wx.ID_OK:
            new_pfx = {}
            new_sfx = {}
            new_snd = {}
            new_vol = {}
            touched: set[int] = getattr(self, "_emojiCatVolTouched", set())
            for cat_id in CATEGORY_NAMES:
                cat_name = CATEGORY_NAMES[cat_id]
                pfx_val = self._emojiCatPrefixCtrls[cat_id].GetValue().strip()
                sfx_val = self._emojiCatSuffixCtrls[cat_id].GetValue().strip()
                pos_sel = self._emojiCatSoundPosCtrls[cat_id].GetSelection()
                snd_val = pos_values[pos_sel] if pos_sel != wx.NOT_FOUND and pos_sel > 0 else ""
                if pfx_val:
                    new_pfx[cat_name] = pfx_val
                if sfx_val:
                    new_sfx[cat_name] = sfx_val
                if snd_val:
                    new_snd[cat_name] = snd_val
                if cat_id in touched:
                    vol_val = int(self._emojiCatVolCtrls[cat_id].GetValue())
                    # The number the global volume has means "follow it", so a
                    # category can be given back to the global setting.  Any
                    # other number, including 0 (mute), is this category's own.
                    if vol_val != global_volume:
                        new_vol[cat_name] = vol_val
                else:
                    stored = vol_per_cat.get(cat_name)
                    if stored not in (None, ""):
                        try:
                            new_vol[cat_name] = int(stored)
                        except (TypeError, ValueError):
                            log.debug("AudioThemes: could not read a stored per-category volume", exc_info=True)
            # Staged, not saved: Cancel in the settings dialog has to undo this
            # too.  The volume is stored as a number because the player
            # divides it by 100.
            self._pending_emoji_per_category = {
                "emoji_prefix_text_per_category": json.dumps(new_pfx),
                "emoji_suffix_text_per_category": json.dumps(new_sfx),
                "emoji_sound_position_per_category": json.dumps(new_snd),
                "emoji_volume_per_category": json.dumps(new_vol),
            }
        dlg.Destroy()

    def onEmojiTest(self, event: Any) -> None:
        """Test emoji processing with user-provided text."""
        import speech
        text = self.emojiTestInput.GetValue()
        if not text.strip():
            text = _("Hello 😊 world 🌍!")
            self.emojiTestInput.SetValue(text)
        from .phoneticPunctuation import _processEmojiSequence
        processed = _processEmojiSequence([text])
        speech.speech.speak(processed)

    def onEmojiExport(self, event: Any) -> None:
        """Export emoji settings to a JSON file."""
        import json
        conf = config.conf["audiothemes"]
        emoji_keys = [k for k in conf if k.startswith("emoji_")]
        data = {k: conf[k] for k in emoji_keys}
        fd = wx.FileDialog(
            self,
            _("Export Emoji Settings"),
            wildcard="JSON files (*.json)|*.json",
            defaultFile="emoji_settings.json",
            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT
        )
        if fd.ShowModal() == wx.ID_OK:
            path = fd.GetPath()
            try:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=4, ensure_ascii=False)
                wx.MessageBox(_("Emoji settings exported successfully."), _("Success"), style=wx.ICON_INFORMATION)
            except Exception as e:
                wx.MessageBox(_("Error exporting emoji settings:\n%s") % str(e), _("Error"), style=wx.ICON_ERROR)
        fd.Destroy()

    def onEmojiImport(self, event: Any) -> None:
        """Import emoji settings from a JSON file."""
        import json
        fd = wx.FileDialog(
            self,
            _("Import Emoji Settings"),
            wildcard="JSON files (*.json)|*.json",
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST
        )
        if fd.ShowModal() == wx.ID_OK:
            path = fd.GetPath()
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                conf = config.conf["audiothemes"]
                for k, v in data.items():
                    if k.startswith("emoji_"):
                        conf[k] = v
                wx.MessageBox(_("Emoji settings imported successfully.\nClose and reopen settings to see changes."), _("Success"), style=wx.ICON_INFORMATION)
            except Exception as e:
                wx.MessageBox(_("Error importing emoji settings:\n%s") % str(e), _("Error"), style=wx.ICON_ERROR)
        fd.Destroy()

    def _initialize_at_state(self) -> None:
        def _b(v: Any) -> bool:
            if isinstance(v, str): return v.lower() == 'true'
            return bool(v)
        def _i(v: Any, d: int = 100) -> int:
            try: return int(v)
            except (ValueError, TypeError): return d

        conf = config.conf["audiothemes"]
        self.enableThemesCheckbox.SetValue(_b(conf.get("enable_audio_themes", True)))
        self.play3dCheckbox.SetValue(_b(conf.get("audio3d", False)))
        _beacon = str(conf.get("beacon_gesture", "nvda+alt+b")).strip().lower()
        self.beaconGestureChoice.SetSelection(
            {"nvda+shift+b": 1, "none": 2}.get(_beacon, 0)
        )
        self.speakRoleCheckbox.SetValue(_b(conf.get("speak_roles", True)))
        self.useInSayAllCheckbox.SetValue(_b(conf.get("use_in_say_all", True)))
        self.useSynthVolumeCheckbox.SetValue(_b(conf.get("use_synth_volume", False)))
        self.volumeSlider.SetValue(_i(conf.get("volume", 20)))
        self.disabledAppsEdit.SetValue(conf.get("disabled_apps", ""))
        self.blacklisted_roles = _get_blacklisted_roles()
        self.autoUpdateCheckbox.SetValue(_b(conf.get("check_for_updates_auto", True)))
        self.prereleaseUpdateCheckbox.SetValue(_b(conf.get("check_for_updates_prerelease", False)))
        
        duck_val = conf.get("audio_ducking_enabled", False)
        if isinstance(duck_val, str):
            duck_val = duck_val.lower() == 'true'
        self.audioDuckingCheckbox.SetValue(_b(bool(duck_val)))
        
        duck_cat_str = conf.get("ducking_categories", '{"theme_sounds":true,"typing_sounds":true,"earcons":true,"browsernav":true,"sentencenav":true,"textnav":true,"ui_beeps":true}')
        if duck_cat_str:
            try:
                self._ducking_categories = json.loads(duck_cat_str)
            except Exception:
                self._ducking_categories = dict(_DEFAULT_DUCKING_CATEGORIES)
        else:
            self._ducking_categories = dict(_DEFAULT_DUCKING_CATEGORIES)

        suppress_cat_str = conf.get("disabled_apps_suppress_categories", '{"theme_sounds":true,"typing_sounds":true,"earcons":true,"browsernav":true,"sentencenav":true,"textnav":true,"ui_beeps":true}')
        if suppress_cat_str:
            try:
                self._suppress_categories = json.loads(suppress_cat_str)
            except Exception:
                self._suppress_categories = dict(_DEFAULT_DUCKING_CATEGORIES)
        else:
            self._suppress_categories = dict(_DEFAULT_DUCKING_CATEGORIES)

        duck_vol = conf.get("audio_ducking_volume", 30)
        if isinstance(duck_vol, str):
            try:
                duck_vol = int(duck_vol)
            except ValueError:
                duck_vol = 30
        self.audioDuckingVolumeSlider.SetValue(_i(duck_vol))
        self._set_ducking_controls_visibility(bool(duck_val))
        
        unspoken_conf = config.conf["unspoken"]
        self.audioCacheCheckbox.SetValue(_b(unspoken_conf.get("AudioCache", True)))
        self.smartVolumeCheckbox.SetValue(_b(unspoken_conf.get("SmartVolume", False)))
        self.smoothEnvelopeCheckbox.SetValue(_b(unspoken_conf.get("SmoothEnvelope", False)))
        self.smoothPanningCheckbox.SetValue(_b(unspoken_conf.get("SmoothPanning", False)))
        trim_sil = unspoken_conf.get("TrimSilence", False)
        if isinstance(trim_sil, str):
            trim_sil = trim_sil.lower() == "true"
        self.trimSilenceCheckbox.SetValue(_b(bool(trim_sil)))
        trim_threshold = unspoken_conf.get("TrimSilenceThreshold", 0.01)
        if isinstance(trim_threshold, str):
            try:
                trim_threshold = float(trim_threshold)
            except ValueError:
                trim_threshold = 0.01
        self._trim_threshold_loaded = float(trim_threshold)
        slider_val = self._threshold_to_slider(self._trim_threshold_loaded)
        self.trimThresholdSlider.SetValue(slider_val)
        # Remembered so saving never writes back a clamped (changed) value.
        self._trim_threshold_slider_at_load = self.trimThresholdSlider.GetValue()
        self._onTrimThresholdChanged(None)
        self._on_trim_silence_changed(None)
        self.noiseGateCheckbox.SetValue(_b(unspoken_conf.get("NoiseGate", False)))
        try:
            ng_threshold = float(unspoken_conf.get("NoiseGateThreshold", 0.02))
        except (ValueError, TypeError):
            ng_threshold = 0.02
        self._noise_threshold_loaded = ng_threshold
        self.noiseThresholdSlider.SetValue(self._noise_threshold_to_slider(ng_threshold))
        self._noise_threshold_slider_at_load = self.noiseThresholdSlider.GetValue()
        self._on_noise_threshold_changed(None)
        try:
            ng_attack = int(unspoken_conf.get("NoiseGateAttack", 5))
        except (ValueError, TypeError):
            ng_attack = 5
        self.noiseAttackSlider.SetValue(ng_attack)
        self._on_noise_attack_changed(None)
        try:
            ng_release = int(unspoken_conf.get("NoiseGateRelease", 50))
        except (ValueError, TypeError):
            ng_release = 50
        self.noiseReleaseSlider.SetValue(ng_release)
        self._on_noise_release_changed(None)
        self._on_noise_gate_changed(None)

        self.bassBoostCheckbox.SetValue(_b(unspoken_conf.get("BassBoost", False)))
        try:
            bb_gain = int(unspoken_conf.get("BassBoostGain", 3))
        except (ValueError, TypeError):
            bb_gain = 3
        self.bassGainSlider.SetValue(bb_gain)
        self._on_bass_gain_changed(None)
        try:
            bb_cutoff = int(unspoken_conf.get("BassBoostCutoff", 200))
        except (ValueError, TypeError):
            bb_cutoff = 200
        self.bassCutoffSlider.SetValue(bb_cutoff)
        self._on_bass_cutoff_changed(None)
        self._on_bass_boost_changed(None)
        
        mode = conf.get("output_mode", "stereo")
        if mode == "mono":
            self.outputModeChoice.SetSelection(1)
        else:
            self.outputModeChoice.SetSelection(0)

        # Progress bar spatial audio
        pan_mode = conf.get("progress_pan_mode", "progress")
        self.progressPanModeChoice.SetSelection(0 if pan_mode == "progress" else 1)
        pan_range = _i(conf.get("progress_pan_range", 180))
        self.progressPanRangeSlider.SetValue(pan_range)
        self._onProgressRangeChanged(None)
        self.progressPitchShiftCheckbox.SetValue(_b(conf.get("progress_pitch_shift", True)))

        self.typingSoundsCheckbox.SetValue(_b(conf.get("typing_sounds", False)))
        self.typingSoundsEditOnlyCheckbox.SetValue(_b(conf.get("typing_sounds_edit_only", True)))
        self.typingSoundsSpatialCheckbox.SetValue(_b(conf.get("typing_sounds_spatial", False)))
        self.typingSoundsSmartSpatialCheckbox.SetValue(_b(conf.get("typing_sounds_spatial_smart", False)))
        
        self.typingSoundsCheckbox.Bind(wx.EVT_CHECKBOX, self._update_typing_controls)
        self.typingSoundsSpatialCheckbox.Bind(wx.EVT_CHECKBOX, self._update_typing_controls)
        
        source = normalize_typing_sound_source(
            conf_str(conf, "typing_sound_source", TYPING_SOUND_SOURCE_PACK)
        )
        if source in self.typingSourceValues:
            self.typingSourceCombobox.SetSelection(self.typingSourceValues.index(source))
        pack = conf_str(conf, "typing_sound_pack", DEFAULT_TYPING_PACK)
        if pack in self.typingPackValues:
            self.typingPackCombobox.SetSelection(self.typingPackValues.index(pack))
        elif DEFAULT_TYPING_PACK in self.typingPackValues:
            self.typingPackCombobox.SetSelection(
                self.typingPackValues.index(DEFAULT_TYPING_PACK)
            )
        else:
            self.typingPackCombobox.SetSelection(0)
        self.typingSoundsVolumeSlider.SetValue(_i(conf.get("typing_sounds_volume", 10)))
        self._update_typing_controls()

        # First/Last item fallback
        fl_map = {"role": 0, "silence": 1, "first_available": 2, "custom_role": 3}
        fl_val = conf.get("firstlast_fallback", "role")
        fl_idx = fl_map.get(fl_val, 0)
        self.firstlastFallbackChoice.SetSelection(fl_idx)
        # Set custom role selectors
        f_name = conf.get("first_fallback_role_name", "listitem")
        l_name = conf.get("last_fallback_role_name", "listitem")
        f_idx = self.fl_names.index(f_name) if f_name in self.fl_names else 0
        l_idx = self.fl_names.index(l_name) if l_name in self.fl_names else 0
        self.firstRoleChoice.SetSelection(f_idx)
        self.lastRoleChoice.SetSelection(l_idx)
        # Show/hide custom role selectors
        show_custom = fl_idx == 3
        self.firstRoleLabel.Show(show_custom)
        self.firstRoleChoice.Show(show_custom)
        self.lastRoleLabel.Show(show_custom)
        self.lastRoleChoice.Show(show_custom)

        # General fallback
        gf_map = {"role": 0, "silence": 1, "first_available": 2, "custom_role": 3}
        gf_val = conf.get("general_fallback", "silence")
        gf_idx = gf_map.get(gf_val, 0)
        self.generalFallbackChoice.SetSelection(gf_idx)
        g_name = conf.get("general_fallback_role_name", "listitem")
        g_idx = self.fl_names.index(g_name) if g_name in self.fl_names else 0
        self.generalRoleChoice.SetSelection(g_idx)
        show_gf_custom = gf_idx == 3
        self.generalRoleLabel.Show(show_gf_custom)
        self.generalRoleChoice.Show(show_gf_custom)

        # State sounds toggle
        self.stateSoundsSuppressCheckbox.SetValue(conf.get("state_sounds_suppress_role", True))
        self.speakStatesCheckbox.SetValue(_b(conf.get("speak_states", True)))

        # Mouse hover + arrow navigation switches
        _quality_map = {"light": 0, "medium": 1, "full": 2}
        self.qualityLevelChoice.SetSelection(
            _quality_map.get(str(conf.get("quality_level", "light")).strip().lower(), 0)
        )
        self.mouseSoundsCheckbox.SetValue(_b(conf.get("mouse_sounds_enabled", True)))
        self.mouseHoverDelaySpin.SetValue(_i(conf.get("mouse_hover_delay", 0), 0))
        self.arrowNavSoundsCheckbox.SetValue(_b(conf.get("arrow_nav_sounds", True)))
        _engine_map = {"auto": 0, "timer": 1}
        self.browseNavEngineChoice.SetSelection(_engine_map.get(conf.get("browse_nav_engine", "auto"), 0))
        _caret_map = {"off": 0, "field": 1, "field_line": 2}
        self.caretNavSoundsChoice.SetSelection(_caret_map.get(conf.get("caret_nav_sounds", "off"), 0))
        dedup_ms = _i(conf.get("dedupe_same_object_ms", 250), 250)
        dedup_ms = max(0, min(2000, dedup_ms))
        self.sameObjectDedupSpin.SetValue(dedup_ms)
        self.suppressSelectingCheckbox.SetValue(_b(conf.get("suppress_sounds_while_selecting", True)))
        self.suppressContainerCheckbox.SetValue(_b(conf.get("suppress_container_role_sounds", True)))
        self.themeWatchCheckbox.SetValue(_b(conf.get("theme_folder_watch", True)))
        self.themePrefetchCheckbox.SetValue(_b(conf.get("theme_prefetch", True)))
        self.documentRoleSoundsCheckbox.SetValue(_b(conf.get("document_role_sounds", False)))
        self.autoConvertCheckbox.SetValue(_b(conf.get("auto_convert_non_native", False)))
        self._update_mouse_controls()

        # First/Last Item tab
        self.flEnableCheckbox.SetValue(_b(conf.get("universal_fl_enabled", True)))
        fl_mode_map = {"smart": 0, "strict": 1, "any_sibling": 2}
        fl_mode_val = conf.get("fl_detection_mode", "strict")
        self.flModeChoice.SetSelection(fl_mode_map.get(fl_mode_val, 0))
        fl_roles_raw = conf.get(
            "fl_enabled_roles", '["listitem","treeviewitem","menuitem","tab"]'
        )
        if fl_roles_raw == "all":
            self.flScopeAll.SetValue(True)
            self.flSelectRolesBtn.Enable(False)
        else:
            self.flScopeSelected.SetValue(True)
            self.flSelectRolesBtn.Enable(True)
            try:
                self._fl_enabled_roles_list = json.loads(fl_roles_raw)
            except Exception:
                self._fl_enabled_roles_list = []
        solo_map = {"first": 0, "last": 1, "none": 2}
        solo_val = conf.get("fl_solo_behavior", "none")
        self.flSoloChoice.SetSelection(solo_map.get(solo_val, 0))

        # System Status tab
        self.sysStatusEnableCheckbox.SetValue(_b(conf.get("sys_status_enabled", False)))
        self.sysStatusVolumeSlider.SetValue(_i(conf.get("sys_status_volume", 20)))
        self.sysAllUsbCheckbox.SetValue(_b(conf.get("sys_all_usb", True)))
        self.sysAcEnableCheckbox.SetValue(_b(conf.get("sys_ac_enabled", True)))
        self.sysBatteryEnableCheckbox.SetValue(_b(conf.get("sys_battery_enabled", True)))
        self.sysUsbEnableCheckbox.SetValue(_b(conf.get("sys_usb_enabled", True)))
        self.sysVolumeEnableCheckbox.SetValue(_b(conf.get("sys_volume_enabled", True)))
        self.sysNetworkEnableCheckbox.SetValue(_b(conf.get("sys_network_enabled", True)))
        self.sysWakeEnableCheckbox.SetValue(_b(conf.get("sys_wake_enabled", True)))
        self.sysBatteryLowSpin.SetValue(_i(conf.get("sys_battery_low_threshold", 20)))
        self.sysBatteryCriticalSpin.SetValue(_i(conf.get("sys_battery_critical_threshold", 10)))
        self.sysNetworkIntervalSpin.SetValue(_i(conf.get("sys_network_check_interval", 15), 15))
        self.sysBatteryIntervalSpin.SetValue(_i(conf.get("sys_battery_check_interval", 30), 30))

        # Clipboard tab
        self.clipboardEnableCheckbox.SetValue(_b(conf.get("clipboard_enabled", True)))
        mode_map = {"both": 0, "speech": 1, "sound": 2}
        mode_val = conf.get("clipboard_announce_mode", "both")
        self.clipboardModeChoice.SetSelection(mode_map.get(mode_val, 0))
        self.clipboardVolumeSlider.SetValue(_i(conf.get("clipboard_volume", 20)))
        self.clipboardDelaySpin.SetValue(_i(conf.get("clipboard_delay", 50)))
        self._init_clipboard_action_list()
        self._on_clipboard_enabled_changed(DummyEvent(self.clipboardEnableCheckbox.IsChecked()))

        # Emoji tab
        self.emojiEnableCheckbox.SetValue(_b(conf.get("emoji_enabled", False)))
        self.emojiSoundCheckbox.SetValue(_b(conf.get("emoji_sound", True)))
        snd_pos_map = {"before": 0, "after": 1, "both": 2, "none": 3}
        snd_pos_val = conf.get("emoji_sound_position", "before")
        self.emojiSoundPositionChoice.SetSelection(snd_pos_map.get(snd_pos_val, 0))
        rep_map = {"per_emoji": 0, "per_block": 1}
        snd_rep_val = conf.get("emoji_sound_repeat", "per_emoji")
        self.emojiSoundRepeatChoice.SetSelection(rep_map.get(snd_rep_val, 0))
        self.emojiVolumeSlider.SetValue(_i(conf.get("emoji_volume", 20)))
        self._onEmojiVolumeChanged(None)
        self.emojiDelayBeforeSpin.SetValue(_i(conf.get("emoji_delay_before", 0)))
        self.emojiDelayAfterSpin.SetValue(_i(conf.get("emoji_delay_after", 0)))
        self.emojiPrefixCheckbox.SetValue(_b(conf.get("emoji_prefix", True)))
        self.emojiPrefixTextCtrl.SetValue(conf.get("emoji_prefix_text", "emoji"))
        self.emojiSuffixTextCtrl.SetValue(conf.get("emoji_suffix_text", "emoji"))
        pos_map = {"before": 0, "after": 1, "both": 2, "none": 3}
        pos_val = conf.get("emoji_position", "before")
        self.emojiPositionChoice.SetSelection(pos_map.get(pos_val, 0))
        pref_rep_val = conf.get("emoji_prefix_repeat", "per_emoji")
        self.emojiPrefixRepeatChoice.SetSelection(rep_map.get(pref_rep_val, 0))
        self.emojiSuppressRoleCheckbox.SetValue(_b(conf.get("emoji_suppress_role_sound", False)))
        for key in self.emojiCatCheckboxes:
            self.emojiCatCheckboxes[key].SetValue(_b(conf.get(key, True)))
        self.emojiBlacklistCtrl.SetValue(conf.get("emoji_blacklist", ""))
        self.emojiCustomDescCtrl.SetValue(conf.get("emoji_custom_descriptions", "{}"))

        # Speech Order
        fmt = conf.get("announceFormat", "0")
        for i, (f, _n) in enumerate(self.ANNOUNCE_FORMATS):
            if f == fmt:
                self.announceFormatChoice.SetSelection(i)
                break
        
        # Per-role formats
        try:
            roleFormatsJson = conf.get("roleAnnounceFormats", "{}")
            roleFormatsDict = json.loads(roleFormatsJson)
        except Exception as e:
            log.debug(f"Could not load role formats: {e}")
            roleFormatsDict = {}

        # App Profiles
        try:
            appProfilesJson = conf.get("app_profiles", "{}")
            raw_profiles = json.loads(appProfilesJson)
            self._app_profiles_cache = {}
            for k, v in raw_profiles.items():
                if isinstance(v, str):
                    self._app_profiles_cache[k] = {"theme": v, "typing_pack": ""}
                else:
                    self._app_profiles_cache[k] = v
        except Exception:
            self._app_profiles_cache = {}

        try:
            self.appSoundOverridesEdit.SetValue(conf.get("app_sound_overrides", "{}"))
        except Exception:
            try:
                self.appSoundOverridesEdit.SetValue("{}")
            except Exception:
                log.debug("AudioThemes: could not reset the app sound overrides field", exc_info=True)

        try:
            self.saveSoundAppsEdit.SetValue(conf.get("save_sound_apps", "{}"))
        except Exception:
            try:
                self.saveSoundAppsEdit.SetValue("{}")
            except Exception:
                log.debug("AudioThemes: could not reset the save sound apps field", exc_info=True)

        if hasattr(self, '_roleFormats'):
            for role, _label in self._role_list:
                role_key = str(role.value) if hasattr(role, 'value') else str(role)
                self._roleFormats[role] = roleFormatsDict.get(role_key, "global")
            self._populateRoleList()
        
        unspoken_conf = config.conf["unspoken"]
        self.enableReverbCheckbox.SetValue(_b(unspoken_conf.get("Reverb", False)))
        self.roomSizeSlider.SetValue(_i(unspoken_conf.get("RoomSize", 100)))
        self.dampingSlider.SetValue(_i(unspoken_conf.get("Damping", 0)))
        self.wetLevelSlider.SetValue(_i(unspoken_conf.get("WetLevel", 0)))
        self.dryLevelSlider.SetValue(_i(unspoken_conf.get("DryLevel", 30)))
        self.widthSlider.SetValue(_i(unspoken_conf.get("Width", 100)))
        self.onEnableReverbCheckboxChanged(DummyEvent(unspoken_conf.get("Reverb", False)))
        # Miscellaneous tab — SentenceNav settings
        from .sentenceNavEngine import getSNConfig, getCurrentLanguage
        self.snLang = getCurrentLanguage()
        snConf = config.conf["sentencenav"]
        self.paragraphChimeVolumeSlider.SetValue(_i(snConf.get("paragraphChimeVolume", 100)))
        self.noNextSentenceChimeSlider.SetValue(_i(snConf.get("noNextSentenceChimeVolume", 100)))
        self.speakFormattedCheckbox.SetValue(_b(snConf.get("speakFormatted", True)))
        self.enableInWordCheckbox.SetValue(_b(snConf.get("enableInWord", False)))
        self.breakOnWikiReferencesCheckbox.SetValue(_b(snConf.get("breakOnWikiReferences", True)))
        self.breakAtElementBoundariesCheckbox.SetValue(_b(snConf.get("breakAtElementBoundaries", True)))
        
        self.textCrackleVolumeSlider.SetValue(_i(snConf.get("textCrackleVolume", 25)))
        self.noNextTextChimeSlider.SetValue(_i(snConf.get("noNextTextChimeVolume", 50)))
        self.noNextTextMessageCheckbox.SetValue(_b(snConf.get("noNextTextMessage", False)))
        try:
            reconIndex = self.reconstructOptions.index(str(snConf["reconstructMode"]))
        except (ValueError, KeyError):
            reconIndex = 0
        self.reconstructModeCombobox.SetSelection(reconIndex)
        
        self.sentenceBreakersEdit.SetValue(snConf.get("sentenceBreakers", ""))
        self.fullWidthSentenceBreakersEdit.SetValue(snConf.get("fullWidthSentenceBreakers", "。！？"))
        self.phraseBreakersEdit.SetValue(snConf.get("phraseBreakers", ".!?,;:-\u2013()"))
        self.fullWidthPhraseBreakersEdit.SetValue(snConf.get("fullWidthPhraseBreakers", "\u3002\uff01\uff1f\uff0c\uff1b\uff1a\uff08\uff09"))
        self.skippableEdit.SetValue(snConf.get("skippable", "\"\\u201d\\u00bb)"))
        
        # Language-specific config strings must use getSNConfig to parse JSON correctly
        try:
            self.capitalLettersEdit.SetValue(getSNConfig("capitalLetters", self.snLang))
        except Exception:
            self.capitalLettersEdit.SetValue("A-Z")
        
        try:
            self.lowerCaseLettersEdit.SetValue(getSNConfig("lowerCaseLetters", self.snLang))
        except Exception:
            self.lowerCaseLettersEdit.SetValue("a-z")
            
        try:
            self.exceptionalAbbreviationsEdit.SetValue(getSNConfig("exceptionalAbbreviations", self.snLang))
        except Exception:
            self.exceptionalAbbreviationsEdit.SetValue("Mr Ms Mrs Dr St e.g")
        
        self.snAppsBlacklistEdit.SetValue(snConf.get("applicationsBlacklist", ""))

        # Miscellaneous tab — BrowserNav settings
        bnConf = config.conf["browsernav"]
        self.crackleVolumeSlider.SetValue(_i(bnConf.get("crackleVolume", 50)))
        self.beepVolumeSlider.SetValue(_i(bnConf.get("beepVolume", 50)))
        self.skipChimeVolumeSlider.SetValue(_i(bnConf.get("skipChimeVolume", 50)))

        # Miscellaneous tab — Navigation Layer settings
        nlConf = config.conf.get("audiothemes", {})
        self.navLayerPassThroughCheckbox.SetValue(_b(nlConf.get("navLayerPassThrough", False)))
        self.navLayerTimeoutCheckbox.SetValue(_b(nlConf.get("navLayerTimeout", False)))
        self.navLayerPlaySoundsCheckbox.SetValue(_b(nlConf.get("navLayerPlaySounds", False)))

        try:
            enabled_ids = json.loads(nlConf.get("navLayerEnabledModes", '["character","word","line","sentence","paragraph"]'))
        except Exception:
            enabled_ids = []
        if not enabled_ids:
            enabled_ids = [m["id"] for m in self.navLayerAllModes]
        checked_indices = []
        for i, m in enumerate(self.navLayerAllModes):
            if m["id"] in enabled_ids:
                checked_indices.append(i)
        self.navLayerModesList.SetCheckedItems(checked_indices)

        # Audio Formats tab — FFmpeg
        audioConf = config.conf["audiothemes"]
        self.ffmpegEnableCheckbox.SetValue(audioConf.get("enable_ffmpeg", False))
        self._updateFFmpegStatus()
        target = audioConf.get("convert_target", "wav")
        self.convertTargetChoice.SetSelection(1 if target == "flac" else 0)
        self.convertStatusText.SetLabel("")

    def _updateFFmpegStatus(self) -> None:
        try:
            from .unspoken import ffmpeg_utils
            path = ffmpeg_utils.get_ffmpeg_path()
            if path:
                self.ffmpegStatusText.SetLabel(_("FFmpeg: available at {path}").format(path=path))
                self.downloadFFmpegButton.Enable(False)
            else:
                self.ffmpegStatusText.SetLabel(_("FFmpeg: not installed"))
                self.downloadFFmpegButton.Enable(True)
        except Exception:
            self.ffmpegStatusText.SetLabel(_("FFmpeg: not available"))
            self.downloadFFmpegButton.Enable(True)

    def onDownloadFFmpeg(self, event: Any) -> None:
        """Download FFmpeg off the UI thread, saying where it is.

        The download is ~110 MB over urllib and used to run on the UI thread:
        the dialog stopped responding for the whole download, and the only
        feedback was a static text and a button label, neither of which a
        screen reader announces when they change.  A blind user pressed the
        button and heard nothing at all until it was over.
        """
        if getattr(self, "_ffmpeg_downloading", False):
            return
        self._ffmpeg_downloading = True
        self.downloadFFmpegButton.Enable(False)
        self.downloadFFmpegButton.SetLabel(_("Downloading..."))
        from .unspoken import ffmpeg_utils

        ui.message(_("Downloading FFmpeg. This can take a few minutes."))
        announced = {"percent": 0}

        def say(message: str) -> None:
            # ui.message is not thread-safe: the worker posts it to the main
            # thread, the same way the status text is posted.
            wx.CallAfter(ui.message, message)

        def cb(progress: Any, msg: Any) -> None:
            def update() -> None:
                try:
                    self.ffmpegStatusText.SetLabel(msg)
                    if progress >= 0:
                        self.downloadFFmpegButton.SetLabel(
                            _("Downloading... {percent}%").format(percent=progress)
                        )
                except Exception:
                    log.debug("AudioThemes: could not update the FFmpeg status")

            wx.CallAfter(update)
            if progress < 0:
                # The failure text from the downloader, said once.
                say(msg)
                return
            if progress >= announced["percent"] + 10:
                announced["percent"] = progress
                say(_("FFmpeg download: {percent}%").format(percent=progress))

        def worker() -> None:
            try:
                result = ffmpeg_utils.download_ffmpeg(progress_callback=cb)
            except Exception:
                log.debug("AudioThemes: the FFmpeg download raised", exc_info=True)
                result = None
            wx.CallAfter(self._onFFmpegDownloadDone, bool(result))

        threading.Thread(target=worker, daemon=True).start()

    def _onFFmpegDownloadDone(self, ok: bool) -> None:
        """Put the button back and say how the download ended."""
        self._ffmpeg_downloading = False
        try:
            self.downloadFFmpegButton.SetLabel(_("&Download and Install FFmpeg"))
            self.downloadFFmpegButton.Enable(not ok)
        except Exception:
            log.debug("AudioThemes: could not restore the FFmpeg button")
        if ok:
            self._updateFFmpegStatus()
            ui.message(_("FFmpeg is installed."))
            return
        try:
            self.ffmpegStatusText.SetLabel(_("FFmpeg download failed."))
            self.downloadFFmpegButton.Enable(True)
        except Exception:
            log.debug("AudioThemes: could not report the failed FFmpeg download")
        ui.message(_("The FFmpeg download failed. Check the internet connection and try again."))

    def _selected_convert_target(self) -> str:
        """Return the selected target format as a plain extension string."""
        try:
            sel = self.convertTargetChoice.GetSelection()
        except Exception:
            sel = 0
        return ("wav", "flac")[sel] if 0 <= sel <= 1 else "wav"

    def _count_convert_candidates(self, roots: Any, candidate_exts: Any) -> int:
        """Return the number of candidate files under the given roots, for the
        progress dialog's maximum value."""
        total = 0
        for root in roots:
            if not os.path.isdir(root):
                continue
            try:
                for _dirpath, _dirs, files in os.walk(root):
                    for name in files:
                        if os.path.splitext(name)[1].lower() in candidate_exts:
                            total += 1
            except OSError:
                continue
        return total

    def onConvertThemeSounds(self, event: Any) -> None:
        if getattr(self, "_converting", False):
            return
        self._converting = True
        self.convertButton.Enable(False)
        self.convertStatusText.SetLabel(_("Converting theme sounds..."))
        target = self._selected_convert_target()
        try:
            config.conf["audiothemes"]["convert_target"] = target
        except Exception:
            log.debug("AudioThemes: swallowed Exception in settings.onConvertThemeSounds")
        import threading
        from .unspoken import audio_converter, ffmpeg_utils
        roots = [THEMES_DIR] if os.path.isdir(THEMES_DIR) else []
        total = self._count_convert_candidates(roots, audio_converter.ALL_AUDIO_EXTS)
        # Show a modal progress dialog while the worker runs on a background
        # thread so the user always sees that the conversion is in progress.
        self._convert_progress_dlg = None
        if total > 0:
            try:
                self._convert_progress_dlg = wx.ProgressDialog(
                    _("Audio Theme Conversion"),
                    _("Converting theme sounds to {target}...").format(target=target.upper()),
                    maximum=total, parent=self,
                    style=wx.PD_APP_MODAL | wx.PD_ESTIMATED_TIME | wx.PD_AUTO_HIDE
                )
            except Exception:
                self._convert_progress_dlg = None
        state = {"done": 0}

        def report(src: Any, ok: Any, msg: Any) -> None:
            state["done"] += 1
            try:
                wx.CallAfter(self._update_convert_progress, state["done"], total, os.path.basename(src))
            except Exception:
                log.debug("AudioThemes: swallowed Exception in settings.report")

        def worker() -> None:
            converted = 0
            skipped = 0
            failed = 0
            errors: list[Any] = []
            try:
                allow_ffmpeg = ffmpeg_utils.get_ffmpeg_path() is not None
                converted, skipped, failed, errors = audio_converter.convert_all(
                    roots, target_ext=target, allow_ffmpeg=allow_ffmpeg,
                    candidate_exts=audio_converter.ALL_AUDIO_EXTS,
                    # Never delete a theme file the user owns: the converted
                    # file is newer, so it plays, and the original stays.
                    delete_original=False,
                    report=report
                )
            except Exception as e:
                errors = [(THEMES_DIR, str(e))]
            wx.CallAfter(self._onConvertDone, converted, skipped, failed, errors, target, total)
        threading.Thread(target=worker, daemon=True).start()

    def _update_convert_progress(self, done: int, total: int, current_name: str) -> None:
        dlg = getattr(self, "_convert_progress_dlg", None)
        if dlg is None:
            return
        try:
            if total > 0:
                dlg.Update(min(done, total), current_name)
        except Exception:
            try:
                dlg.Destroy()
            except Exception:
                log.debug("AudioThemes: swallowed Exception in settings._update_convert_progress")
            self._convert_progress_dlg = None

    def _onConvertDone(
        self, converted: Any, skipped: Any, failed: Any, errors: Any, target: Any, total: Any
    ) -> None:
        self._converting = False
        dlg = getattr(self, "_convert_progress_dlg", None)
        if dlg is not None:
            try:
                dlg.Destroy()
            except Exception:
                log.debug("AudioThemes: swallowed Exception in settings._onConvertDone")
            self._convert_progress_dlg = None
        try:
            self.convertButton.Enable(True)
        except Exception:
            log.debug("AudioThemes: swallowed Exception in settings._onConvertDone")
        # Show an explicit success/failure summary dialog.
        summary = _(
            "Conversion finished: {converted} converted, {skipped} skipped, "
            "{failed} failed."
        ).format(converted=converted, skipped=skipped, failed=failed)
        try:
            if errors:
                detail = "; ".join(f"{a}: {b}" for a, b in errors[:5])
                if len(errors) > 5:
                    detail += _(" (and {n} more; see the NVDA log)").format(n=len(errors) - 5)
                wx.MessageBox(
                    _("{summary}\n\n{detail}").format(summary=summary, detail=detail),
                    _("Audio Theme Conversion"), wx.OK | wx.ICON_WARNING, self
                )
            else:
                wx.MessageBox(
                    summary, _("Audio Theme Conversion"), wx.OK | wx.ICON_INFORMATION, self
                )
        except Exception:
            log.debug("AudioThemes: swallowed Exception in settings._onConvertDone")
        # Keep the status text as an accessible fallback.
        if errors:
            try:
                self.convertStatusText.SetLabel(_(
                    "Conversion done: {converted} converted, {skipped} skipped, "
                    "{failed} failed. Details in the NVDA log."
                ).format(converted=converted, skipped=skipped, failed=failed))
            except Exception:
                log.debug("AudioThemes: swallowed Exception in settings._onConvertDone")
        else:
            try:
                self.convertStatusText.SetLabel(_(
                    "Conversion done: {converted} converted, {skipped} skipped, "
                    "{failed} failed."
                ).format(converted=converted, skipped=skipped, failed=failed))
            except Exception:
                log.debug("AudioThemes: swallowed Exception in settings._onConvertDone")
        # Ensure the handler's cached config reflects the selected target so the
        # background auto-convert and the active theme reload use the same value,
        # even if the user closes the dialog without pressing Save.
        try:
            from . import handler as _handler
            if target in ("wav", "flac"):
                _handler_config = None
                try:
                    from . import GlobalPlugin as _at_plugin
                    _handler_config = getattr(_at_plugin, "_instance_handler", None)
                except Exception:
                    _handler_config = None
                if _handler_config is not None:
                    try:
                        _handler_config._cached_config["convert_target"] = target
                    except Exception:
                        log.debug("AudioThemes: swallowed Exception in settings._onConvertDone")
            _handler.notify_theme_changed("settings: conversion finished")
        except Exception:
            log.debug("AudioThemes: swallowed Exception in settings._onConvertDone")

    def _on_enable_themes_changed(self, event: Any) -> None:
        show = event.IsChecked()
        self.themePanel.Show(show)
        self.innerPanel.GetSizer().Layout()
        # Every other control stays operable while the master switch is off
        # (only the theme panel is hidden), so a user could spend a while on
        # switches that do nothing and never be told why.
        if not show and not getattr(self, "_suppress_state_speech", False):
            ui.message(_(
                "Audio themes are off. The other settings have no effect until you "
                "turn them on."
            ))

    def _on_ducking_changed(self, event: Any) -> None:
        self._set_ducking_controls_visibility(event.IsChecked())
        self.innerPanel.GetSizer().Layout()

    def _set_ducking_controls_visibility(self, show: bool) -> None:
        self.duckingCategoriesBtn.Show(show)
        self.duckingVolLabel.Show(show)
        self.audioDuckingVolumeSlider.Show(show)

    def _on_fl_fallback_changed(self, event: Any) -> None:
        show = self.firstlastFallbackChoice.GetSelection() == 3
        self.firstRoleLabel.Show(show)
        self.firstRoleChoice.Show(show)
        self.lastRoleLabel.Show(show)
        self.lastRoleChoice.Show(show)
        self.themePanel.GetSizer().Layout()

    def _on_general_fallback_changed(self, event: Any) -> None:
        show = self.generalFallbackChoice.GetSelection() == 3
        self.generalRoleLabel.Show(show)
        self.generalRoleChoice.Show(show)
        self.themePanel.GetSizer().Layout()

    # ── First/Last tab event handlers ────────────────────────────────────

    def _on_fl_scope_changed(self, event: Any) -> None:
        self.flSelectRolesBtn.Enable(self.flScopeSelected.GetValue())
        if self.flScopeSelected.GetValue() and not hasattr(self, '_fl_enabled_roles_list'):
            import json
            conf = config.conf["audiothemes"]
            raw = conf.get(
                "fl_enabled_roles", '["listitem","treeviewitem","menuitem","tab"]'
            )
            if raw == "all":
                self._fl_enabled_roles_list = ["listitem", "treeviewitem", "menuitem", "tab"]
            else:
                try:
                    self._fl_enabled_roles_list = json.loads(raw)
                except Exception:
                    self._fl_enabled_roles_list = ["listitem", "treeviewitem", "menuitem", "tab"]

    def _on_fl_select_roles(self, event: Any) -> None:
        """Show dialog to pick which roles get first/last detection."""
        current = getattr(self, '_fl_enabled_roles_list', [])
        dlg = wx.Dialog(self, title=_("Select roles for first/last detection"))
        mainSizer = wx.BoxSizer(wx.VERTICAL)
        label = wx.StaticText(dlg, -1, _("Select the roles that should have first/last item detection:"))
        mainSizer.Add(label, 0, wx.ALL | wx.EXPAND, 10)
        lst = wx.ListView(dlg, style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.LC_NO_HEADER, name=_("Roles"))
        lst.EnableCheckBoxes(True)
        lst.InsertColumn(0, _("Role"), width=360)
        mainSizer.Add(lst, 1, wx.ALL | wx.EXPAND, 10)
        # Populate – include all SpecialProps and controlTypes roles
        items = []  # (int_val, name, label)
        for r_int, r_label in theme_roles.items():
            r_name = role_int_to_name.get(r_int)
            if r_name:
                items.append((r_int, r_name, r_label))
        items.sort(key=lambda x: x[2].lower())
        for i, (_r_int, r_name, r_label) in enumerate(items):
            lst.InsertItem(i, r_label)
            if r_name in current:
                lst.CheckItem(i, True)
        def _toggle_all(state: bool) -> None:
            for j in range(lst.GetItemCount()):
                lst.CheckItem(j, state)
        btnSizer = wx.BoxSizer(wx.HORIZONTAL)
        selectAllBtn = wx.Button(dlg, -1, _("Select All"))
        deselectAllBtn = wx.Button(dlg, -1, _("Deselect All"))
        selectAllBtn.Bind(wx.EVT_BUTTON, lambda e: _toggle_all(True))
        deselectAllBtn.Bind(wx.EVT_BUTTON, lambda e: _toggle_all(False))
        btnSizer.Add(selectAllBtn, 0, wx.RIGHT, 5)
        btnSizer.Add(deselectAllBtn, 0)
        mainSizer.Add(btnSizer, 0, wx.ALL | wx.ALIGN_CENTER, 10)
        stdBtns = dlg.CreateButtonSizer(wx.OK | wx.CANCEL)
        mainSizer.Add(stdBtns, 0, wx.ALL | wx.ALIGN_RIGHT, 10)
        dlg.SetSizer(mainSizer)
        dlg.SetMinSize((400, 500))
        dlg.Fit()
        if dlg.ShowModal() == wx.ID_OK:
            self._fl_enabled_roles_list = []
            for j in range(lst.GetItemCount()):
                if lst.IsItemChecked(j):
                    r_name = items[j][1]
                    self._fl_enabled_roles_list.append(r_name)
        dlg.Destroy()

    def _maintain_state(self) -> None:
        self.audio_themes = sorted(AudioThemesHandler.get_installed_themes())
        self.installedThemesChoice.Clear()
        for theme in self.audio_themes:
            self.installedThemesChoice.Append(theme.name, theme)
        for theme in self.audio_themes:
            if theme.folder == conf_str(config.conf["audiothemes"], "active_theme", "Default"):
                self.installedThemesChoice.SetStringSelection(theme.name)
        self._suppress_state_speech = True
        try:
            self._on_enable_themes_changed(DummyEvent(self.enableThemesCheckbox.IsChecked()))
        finally:
            self._suppress_state_speech = False
        self._suppressPreview = True
        self.onThemeSelectionChanged(None)
        self._suppressPreview = False
        if hasattr(self, "appProfilesList"):
            self._updateAppProfilesList()
        # The basic page mirrors these controls, so it is refreshed after the
        # theme list and the volume switch above have settled.
        self._sync_basic_from_general()

    def _announce_lazy_tab(self, message: str) -> None:
        """Say what a tab that builds itself is doing.

        Three tabs replace their empty page after the notebook has already
        switched to it, so a user landed on a page with nothing on it and the
        content appeared later in silence.
        """
        try:
            ui.message(message)
        except Exception:
            log.debug("AudioThemes: could not announce a lazy tab", exc_info=True)

    def _loading_message(self, title: str) -> str:
        return _("Loading the {tab} tab. It opens in a moment.").format(tab=title)

    def _ready_message(self, title: str) -> str:
        return _("The {tab} tab is ready.").format(tab=title)

    def _onLazyLoadTab(self, event: Any) -> None:
        event.Skip()
        idx = event.GetSelection()
        page = self.notebook.GetPage(idx)
        if page is self.basicPage:
            # The advanced tabs own the values; show their current state
            # whenever the basic page comes into view.
            self._sync_basic_from_general()
        elif page is self.rulesPage and not self._rulesLoaded:
            self._announce_lazy_tab(self._loading_message(_("Earcons & Speech Rules")))
            wx.CallAfter(self._loadRulesPage)
        elif page is self.quickJumpPage and not self._quickJumpLoaded:
            self._announce_lazy_tab(self._loading_message(_("QuickSearch & Bookmarks")))
            wx.CallAfter(self._loadQuickJumpPage)
        elif page is self.speechOrderPage and not self._speechOrderLoaded:
            self._announce_lazy_tab(self._loading_message(_("Speech Order")))
            wx.CallAfter(self._loadSpeechOrderPage)
        elif page is self.audioFormatsPage:
            self._announce_ffmpeg_status()

    def _announce_ffmpeg_status(self) -> None:
        """Say whether FFmpeg is installed when the Audio Formats tab opens.

        The state lives in a static text, which Tab never lands on, and the
        only other signal is a disabled button: a blind user could not tell
        'FFmpeg is installed' from 'this button is broken'.
        """
        try:
            text = self.ffmpegStatusText.GetLabel()
        except Exception:
            return
        if text:
            ui.message(text)

    def _loadRulesPage(self) -> None:
        if self._rulesLoaded:
            return
        from .phoneticPunctuationGui import RulesDialog
        real = RulesDialog(self.notebook)
        idx = self._getPageIndex(self.rulesPage)
        if idx < 0:
            real.Destroy()
            return
        self.notebook.DeletePage(idx)
        self.notebook.InsertPage(idx, real, _("Earcons & Speech Rules"))
        self._rulesPage = real
        self._rulesLoaded = True
        if self.notebook.GetSelection() != idx:
            self.notebook.SetSelection(idx)
        self._announce_lazy_tab(self._ready_message(_("Earcons & Speech Rules")))

    def _loadQuickJumpPage(self) -> None:
        if self._quickJumpLoaded:
            return
        from .browserNavEngine.quickJump import SettingsDialog as QuickJumpSettingsDialog
        real = QuickJumpSettingsDialog(self.notebook)
        idx = self._getPageIndex(self.quickJumpPage)
        if idx < 0:
            real.Destroy()
            return
        self.notebook.DeletePage(idx)
        self.notebook.InsertPage(idx, real, _("QuickSearch & Bookmarks"))
        self._quickJumpPage = real
        self._quickJumpLoaded = True
        if self.notebook.GetSelection() != idx:
            self.notebook.SetSelection(idx)
        self._announce_lazy_tab(self._ready_message(_("QuickSearch & Bookmarks")))

    def _loadSpeechOrderPage(self) -> None:
        if self._speechOrderLoaded:
            return
        self._createRoleGrid()
        self._announce_lazy_tab(self._ready_message(_("Speech Order")))

    def _initSpeechOrderFormats(self) -> None:
        conf = config.conf.get("audiothemes", {})
        try:
            roleFormatsJson = conf.get("roleAnnounceFormats", "{}")
            roleFormatsDict = json.loads(roleFormatsJson)
        except Exception as e:
            log.debug(f"Could not load role formats: {e}")
            roleFormatsDict = {}
        for role, _label in self._role_list:
            role_key = str(role.value) if hasattr(role, 'value') else str(role)
            saved_fmt = roleFormatsDict.get(role_key, "global")
            self._roleFormats[role] = saved_fmt
        self._populateRoleList()

    def _getPageIndex(self, page: Any) -> int:
        for i in range(self.notebook.GetPageCount()):
            if self.notebook.GetPage(i) is page:
                return i
        return -1

    def onSave(self) -> None:
        import json
        conf = config.conf["audiothemes"]
        # The enable flag and the chosen theme belong to the base profile, not
        # to whichever configuration profile is active: NVDA writes into the
        # most recently activated profile that has the section, so a triggered
        # app profile took both keys and every profile switch handed back its
        # own copy (see utils.write_theme_choice_to_base).
        _theme_choice("enable_audio_themes", self.enableThemesCheckbox.IsChecked())
        if self.selected_theme is not None:
            _theme_choice("active_theme", self.selected_theme.folder)
        conf["audio3d"] = self.play3dCheckbox.IsChecked()
        conf["beacon_gesture"] = ("nvda+alt+b", "nvda+shift+b", "none")[
            max(0, min(2, self.beaconGestureChoice.GetSelection()))
        ]
        conf["speak_roles"] = self.speakRoleCheckbox.IsChecked()
        conf["use_in_say_all"] = self.useInSayAllCheckbox.IsChecked()
        conf["use_synth_volume"] = self.useSynthVolumeCheckbox.IsChecked()
        conf["volume"] = self.volumeSlider.GetValue()
        conf["disabled_apps"] = self.disabledAppsEdit.GetValue()
        conf["check_for_updates_auto"] = self.autoUpdateCheckbox.IsChecked()
        conf["check_for_updates_prerelease"] = self.prereleaseUpdateCheckbox.IsChecked()
        if hasattr(self, 'blacklisted_roles') and isinstance(self.blacklisted_roles, list) and all(isinstance(r, int) for r in self.blacklisted_roles):
            conf["blacklisted_roles"] = json.dumps(self.blacklisted_roles)
        else:
            conf["blacklisted_roles"] = json.dumps([19])
        conf["audio_ducking_enabled"] = self.audioDuckingCheckbox.IsChecked()
        conf["audio_ducking_volume"] = self.audioDuckingVolumeSlider.GetValue()
        conf["ducking_categories"] = json.dumps(self._ducking_categories)
        if hasattr(self, '_suppress_categories'):
            conf["disabled_apps_suppress_categories"] = json.dumps(self._suppress_categories)

        if self.outputModeChoice.GetSelection() == 1:
            conf["output_mode"] = "mono"
        else:
            conf["output_mode"] = "stereo"

        # Progress bar spatial audio
        conf["progress_pan_mode"] = "screen" if self.progressPanModeChoice.GetSelection() == 1 else "progress"
        conf["progress_pan_range"] = self.progressPanRangeSlider.GetValue()
        conf["progress_pitch_shift"] = self.progressPitchShiftCheckbox.GetValue()

        conf["typing_sounds"] = self.typingSoundsCheckbox.GetValue()
        conf["typing_sounds_edit_only"] = self.typingSoundsEditOnlyCheckbox.GetValue()
        conf["typing_sounds_spatial"] = self.typingSoundsSpatialCheckbox.GetValue()
        conf["typing_sounds_spatial_smart"] = self.typingSoundsSmartSpatialCheckbox.GetValue()
        selected_pack = self.selectedTypingPack()
        if selected_pack:
            conf["typing_sound_pack"] = selected_pack
        selected_source = self.selectedTypingSource()
        if selected_source:
            conf["typing_sound_source"] = selected_source
        conf["typing_sounds_volume"] = self.typingSoundsVolumeSlider.GetValue()

        # First/Last item fallback
        fl_map = {0: "role", 1: "silence", 2: "first_available", 3: "custom_role"}
        sel = self.firstlastFallbackChoice.GetSelection()
        if sel != wx.NOT_FOUND:
            conf["firstlast_fallback"] = fl_map.get(sel, "role")
        if self.firstRoleChoice.GetSelection() != wx.NOT_FOUND:
            conf["first_fallback_role_name"] = self.fl_names[self.firstRoleChoice.GetSelection()]
        if self.lastRoleChoice.GetSelection() != wx.NOT_FOUND:
            conf["last_fallback_role_name"] = self.fl_names[self.lastRoleChoice.GetSelection()]

        # General fallback
        gf_map = {0: "role", 1: "silence", 2: "first_available", 3: "custom_role"}
        sel = self.generalFallbackChoice.GetSelection()
        if sel != wx.NOT_FOUND:
            conf["general_fallback"] = gf_map.get(sel, "silence")
        if self.generalRoleChoice.GetSelection() != wx.NOT_FOUND:
            conf["general_fallback_role_name"] = self.fl_names[self.generalRoleChoice.GetSelection()]

        # State sounds toggle
        conf["state_sounds_suppress_role"] = self.stateSoundsSuppressCheckbox.GetValue()
        conf["speak_states"] = self.speakStatesCheckbox.GetValue()

        # Mouse hover + arrow navigation switches
        conf["mouse_sounds_enabled"] = self.mouseSoundsCheckbox.GetValue()
        conf["mouse_hover_delay"] = self.mouseHoverDelaySpin.GetValue()
        conf["arrow_nav_sounds"] = self.arrowNavSoundsCheckbox.GetValue()
        conf["browse_nav_engine"] = ("auto", "timer")[max(0, min(1, self.browseNavEngineChoice.GetSelection()))]
        conf["caret_nav_sounds"] = ("off", "field", "field_line")[max(0, min(2, self.caretNavSoundsChoice.GetSelection()))]
        conf["dedupe_same_object_ms"] = self.sameObjectDedupSpin.GetValue()
        conf["suppress_sounds_while_selecting"] = self.suppressSelectingCheckbox.GetValue()
        conf["suppress_container_role_sounds"] = self.suppressContainerCheckbox.GetValue()
        conf["theme_folder_watch"] = self.themeWatchCheckbox.GetValue()
        conf["theme_prefetch"] = self.themePrefetchCheckbox.GetValue()
        conf["document_role_sounds"] = self.documentRoleSoundsCheckbox.GetValue()
        conf["auto_convert_non_native"] = self.autoConvertCheckbox.GetValue()

        # First/Last Item tab
        conf["universal_fl_enabled"] = self.flEnableCheckbox.GetValue()
        fl_mode_map = {0: "smart", 1: "strict", 2: "any_sibling"}
        sel = self.flModeChoice.GetSelection()
        conf["fl_detection_mode"] = fl_mode_map.get(sel, "strict")
        if self.flScopeAll.GetValue():
            conf["fl_enabled_roles"] = "all"
        else:
            # Only a panel that never loaded the list falls back to the
            # defaults; a user who unchecked every role keeps it empty.
            enabled_list = getattr(self, '_fl_enabled_roles_list', None)
            if enabled_list is None:
                enabled_list = ["listitem", "treeviewitem", "menuitem", "tab"]
            conf["fl_enabled_roles"] = json.dumps(enabled_list)
        solo_map = {0: "first", 1: "last", 2: "none"}
        sel = self.flSoloChoice.GetSelection()
        conf["fl_solo_behavior"] = solo_map.get(sel, "none")

        # System Status tab
        conf["sys_status_enabled"] = self.sysStatusEnableCheckbox.GetValue()
        conf["sys_status_volume"] = self.sysStatusVolumeSlider.GetValue()
        conf["sys_all_usb"] = self.sysAllUsbCheckbox.GetValue()
        conf["sys_ac_enabled"] = self.sysAcEnableCheckbox.GetValue()
        conf["sys_battery_enabled"] = self.sysBatteryEnableCheckbox.GetValue()
        conf["sys_usb_enabled"] = self.sysUsbEnableCheckbox.GetValue()
        conf["sys_volume_enabled"] = self.sysVolumeEnableCheckbox.GetValue()
        conf["sys_network_enabled"] = self.sysNetworkEnableCheckbox.GetValue()
        conf["sys_wake_enabled"] = self.sysWakeEnableCheckbox.GetValue()
        _low = self.sysBatteryLowSpin.GetValue()
        _critical = self.sysBatteryCriticalSpin.GetValue()
        if _critical >= _low and _low > 0:
            # The critical alert has to come after the low one; otherwise the
            # two alerts fire in the wrong order.  Lower the critical value and
            # say the pair instead of changing a number silently.
            _critical = _low - 1
            self.sysBatteryCriticalSpin.SetValue(_critical)
            ui.message("%s %d, %s %d" % (
                _("Low battery threshold (%):"), _low,
                _("Critical battery threshold (%):"), _critical,
            ))
        conf["sys_battery_low_threshold"] = _low
        conf["sys_battery_critical_threshold"] = _critical
        conf["sys_network_check_interval"] = self.sysNetworkIntervalSpin.GetValue()
        conf["sys_battery_check_interval"] = self.sysBatteryIntervalSpin.GetValue()

        # Clipboard tab
        conf["clipboard_enabled"] = self.clipboardEnableCheckbox.IsChecked()
        mode_map_rev = {0: "both", 1: "speech", 2: "sound"}
        sel = self.clipboardModeChoice.GetSelection()
        conf["clipboard_announce_mode"] = mode_map_rev.get(sel, "both")
        conf["clipboard_volume"] = self.clipboardVolumeSlider.GetValue()
        conf["clipboard_delay"] = self.clipboardDelaySpin.GetValue()

        # Staged by the per-action and custom-text dialogs, so that Cancel in
        # this dialog leaves them untouched.
        pending_texts = getattr(self, "_pending_clipboard_texts", None)
        if pending_texts is not None:
            conf["clipboard_custom_texts"] = pending_texts
            self._pending_clipboard_texts = None
        pending_actions = getattr(self, "_pending_clipboard_actions", None)
        if pending_actions:
            for _key, _value in pending_actions.items():
                conf[_key] = _value
            self._pending_clipboard_actions = {}
        # Per-action settings are saved via the edit dialog

        # Emoji tab
        conf["emoji_enabled"] = self.emojiEnableCheckbox.GetValue()
        conf["emoji_sound"] = self.emojiSoundCheckbox.GetValue()
        snd_pos_map_rev = {0: "before", 1: "after", 2: "both", 3: "none"}
        snd_sel = self.emojiSoundPositionChoice.GetSelection()
        conf["emoji_sound_position"] = snd_pos_map_rev.get(snd_sel, "before")
        rep_map_rev = {0: "per_emoji", 1: "per_block"}
        snd_rep_sel = self.emojiSoundRepeatChoice.GetSelection()
        conf["emoji_sound_repeat"] = rep_map_rev.get(snd_rep_sel, "per_emoji")
        conf["emoji_volume"] = self.emojiVolumeSlider.GetValue()
        conf["emoji_delay_before"] = self.emojiDelayBeforeSpin.GetValue()
        conf["emoji_delay_after"] = self.emojiDelayAfterSpin.GetValue()
        conf["emoji_prefix"] = self.emojiPrefixCheckbox.GetValue()
        conf["emoji_prefix_text"] = self.emojiPrefixTextCtrl.GetValue()
        conf["emoji_suffix_text"] = self.emojiSuffixTextCtrl.GetValue()
        pos_map_rev = {0: "before", 1: "after", 2: "both", 3: "none"}
        sel = self.emojiPositionChoice.GetSelection()
        conf["emoji_position"] = pos_map_rev.get(sel, "before")
        pref_rep_sel = self.emojiPrefixRepeatChoice.GetSelection()
        conf["emoji_prefix_repeat"] = rep_map_rev.get(pref_rep_sel, "per_emoji")
        conf["emoji_suppress_role_sound"] = self.emojiSuppressRoleCheckbox.GetValue()
        for key, cb in self.emojiCatCheckboxes.items():
            conf[key] = cb.GetValue()
        conf["emoji_blacklist"] = self.emojiBlacklistCtrl.GetValue()
        conf["emoji_custom_descriptions"] = self.emojiCustomDescCtrl.GetValue()

        # Staged by the optional sounds dialog, so Cancel here drops it.
        pending_quality = getattr(self, "_pending_optional_quality", None)
        if pending_quality:
            from .optional_packs import set_global_quality
            try:
                set_global_quality(pending_quality)
            except ValueError:
                log.debug("AudioThemes: ignored an unknown optional pack quality")
            self._pending_optional_quality = None
        pending_categories = getattr(self, "_pending_emoji_per_category", None)
        if pending_categories:
            for _key, _value in pending_categories.items():
                conf[_key] = _value
            self._pending_emoji_per_category = {}

        # Speech Order
        if self.announceFormatChoice.GetSelection() != wx.NOT_FOUND:
            conf["announceFormat"] = self.ANNOUNCE_FORMATS[self.announceFormatChoice.GetSelection()][0]
        
        # Per-role formats (only if tab was loaded)
        if hasattr(self, '_roleFormats'):
            roleFormatsDict = {}
            for role, code in self._roleFormats.items():
                if code != "global":
                    role_key = str(role.value) if hasattr(role, 'value') else str(role)
                    roleFormatsDict[role_key] = code
            conf["roleAnnounceFormats"] = json.dumps(roleFormatsDict)
        
        # App Profiles
        if hasattr(self, "_app_profiles_cache"):
            conf["app_profiles"] = json.dumps(self._app_profiles_cache)
        bad_json_fields = []
        try:
            # Validate JSON before saving; keep previous value on parse error.
            json.loads(self.appSoundOverridesEdit.GetValue())
            conf["app_sound_overrides"] = self.appSoundOverridesEdit.GetValue()
        except Exception:
            log.debug("AudioThemes: app_sound_overrides is not valid JSON; keeping the previous value", exc_info=True)
            # The field's own label, so the user hears which one was refused.
            bad_json_fields.append(_("Per-app sound overrides (JSON: {app: {sound_key: target_key_or_name}})"))
        try:
            json.loads(self.saveSoundAppsEdit.GetValue())
            conf["save_sound_apps"] = self.saveSoundAppsEdit.GetValue()
        except Exception:
            log.debug("AudioThemes: save_sound_apps is not valid JSON; keeping the previous value", exc_info=True)
            bad_json_fields.append(_("Apps that play the document-save (Ctrl+S) sound (JSON: {app: true/false})"))
        if bad_json_fields:
            # Kept instead of dropped silently: the previous value stays and the
            # user is told which field was refused, what happened to the rest of
            # the settings, and what to do about it.  NVDA closes this dialog as
            # soon as onSave returns, so the sentence has to carry the whole
            # outcome; the field label alone said nothing about either.
            ui.message(_(
                "Error: {fields}. That value is not valid JSON, so the previous "
                "value was kept and the rest of the settings were saved. Correct "
                "the field and save again."
            ).format(fields=", ".join(bad_json_fields)))
        
        # Write audio-engine options into the BASE config (nvda.ini) directly.
        # NVDA redirects writes for a section missing from nvda.ini into the
        # most recently activated configuration profile (AggregatedSection.
        # _getUpdateSection), silently dropping the option when that profile
        # deactivates.  [unspoken] is absent from nvda.ini, so every write is
        # routed through write_config_to_base().
        from .utils import write_config_to_base as _wcfg
        _wcfg("unspoken", "AudioCache", self.audioCacheCheckbox.GetValue())
        _wcfg("unspoken", "SmartVolume", self.smartVolumeCheckbox.GetValue())
        _wcfg("unspoken", "SmoothEnvelope", self.smoothEnvelopeCheckbox.GetValue())
        _wcfg("unspoken", "SmoothPanning", self.smoothPanningCheckbox.GetValue())
        _wcfg("unspoken", "TrimSilence", self.trimSilenceCheckbox.GetValue())
        _wcfg("unspoken", "TrimSilenceThreshold", self._trim_threshold_for_save())
        _wcfg("unspoken", "NoiseGate", self.noiseGateCheckbox.GetValue())
        _wcfg("unspoken", "NoiseGateThreshold", self._noise_threshold_for_save())
        _wcfg("unspoken", "NoiseGateAttack", self.noiseAttackSlider.GetValue())
        _wcfg("unspoken", "NoiseGateRelease", self.noiseReleaseSlider.GetValue())
        _wcfg("unspoken", "BassBoost", self.bassBoostCheckbox.GetValue())
        _wcfg("unspoken", "BassBoostGain", self.bassGainSlider.GetValue())
        _wcfg("unspoken", "BassBoostCutoff", self.bassCutoffSlider.GetValue())
        _wcfg("unspoken", "Reverb", self.enableReverbCheckbox.IsChecked())
        _wcfg("unspoken", "RoomSize", self.roomSizeSlider.GetValue())
        _wcfg("unspoken", "Damping", self.dampingSlider.GetValue())
        _wcfg("unspoken", "WetLevel", self.wetLevelSlider.GetValue())
        _wcfg("unspoken", "DryLevel", self.dryLevelSlider.GetValue())
        _wcfg("unspoken", "Width", self.widthSlider.GetValue())

        # The quality level runs after every individual switch above, so
        # choosing a level wins for this save.  The preset writes the same
        # [unspoken] keys the switches wrote, so they go through
        # write_config_to_base() too or a profile switch would lose them.
        _level = ("light", "medium", "full")[
            max(0, min(2, self.qualityLevelChoice.GetSelection()))
        ]
        _previous_level = str(conf.get("quality_level", "light")).strip().lower()
        conf["quality_level"] = _level
        if _level != _previous_level:
            try:
                from config import conf as _nvda_conf
                _unspoken_preset = _nvda_conf["unspoken"]
            except Exception:
                _unspoken_preset = None
            _preset_changed = apply_quality_level(_level, conf, _unspoken_preset)
            if _unspoken_preset is not None:
                for _key in _preset_changed:
                    if _key in QUALITY_UNSPOKEN_KEYS:
                        _wcfg("unspoken", _key, _unspoken_preset.get(_key))
            if _preset_changed:
                # The switches on the Audio Engine tab show the preset the
                # next time the panel opens; say it now so the change is
                # not silent.
                ui.message("%s %s" % (
                    _("Audio quality:"), self.qualityLevelChoice.GetStringSelection(),
                ))
        if self._rulesLoaded and hasattr(self._rulesPage, 'onSave'):
            self._rulesPage.onSave()
        if self._quickJumpLoaded and hasattr(self._quickJumpPage, 'onSave'):
            self._quickJumpPage.onSave()
        # Miscellaneous tab — SentenceNav settings
        from .sentenceNavEngine import setSNConfig, regexCache
        snConf = config.conf["sentencenav"]
        snConf["paragraphChimeVolume"] = self.paragraphChimeVolumeSlider.GetValue()
        snConf["noNextSentenceChimeVolume"] = self.noNextSentenceChimeSlider.GetValue()
        snConf["speakFormatted"] = self.speakFormattedCheckbox.GetValue()
        snConf["enableInWord"] = self.enableInWordCheckbox.GetValue()
        snConf["breakOnWikiReferences"] = self.breakOnWikiReferencesCheckbox.GetValue()
        snConf["breakAtElementBoundaries"] = self.breakAtElementBoundariesCheckbox.GetValue()
        
        snConf["textCrackleVolume"] = self.textCrackleVolumeSlider.GetValue()
        snConf["noNextTextChimeVolume"] = self.noNextTextChimeSlider.GetValue()
        snConf["noNextTextMessage"] = self.noNextTextMessageCheckbox.GetValue()
        snConf["reconstructMode"] = self.reconstructOptions[max(0, self.reconstructModeCombobox.GetSelection())]
        
        snConf["sentenceBreakers"] = self.sentenceBreakersEdit.GetValue()
        snConf["fullWidthSentenceBreakers"] = self.fullWidthSentenceBreakersEdit.GetValue()
        snConf["phraseBreakers"] = self.phraseBreakersEdit.GetValue()
        snConf["fullWidthPhraseBreakers"] = self.fullWidthPhraseBreakersEdit.GetValue()
        snConf["skippable"] = self.skippableEdit.GetValue()
        
        # Save language specific variables cleanly
        try:
            setSNConfig("capitalLetters", self.capitalLettersEdit.GetValue(), getattr(self, "snLang", "en"))
        except Exception as e:
            import logging
            logging.getLogger("audiothemes").error(f"AudioThemes Error: {e}", exc_info=True)
        try:
            setSNConfig("lowerCaseLetters", self.lowerCaseLettersEdit.GetValue(), getattr(self, "snLang", "en"))
        except Exception as e:
            import logging
            logging.getLogger("audiothemes").error(f"AudioThemes Error: {e}", exc_info=True)
        try:
            setSNConfig("exceptionalAbbreviations", self.exceptionalAbbreviationsEdit.GetValue(), getattr(self, "snLang", "en"))
        except Exception as e:
            import logging
            logging.getLogger("audiothemes").error(f"AudioThemes Error: {e}", exc_info=True)
        snConf["applicationsBlacklist"] = self.snAppsBlacklistEdit.GetValue()
        
        # Clear the regex cache to force recompilation with new rules
        regexCache.clear()
        # Clear phraseRegex if it's imported from the module
        
        # Audio caches are invalidated by AudioThemesHandler.configure() (run from
        # postSave -> audiotheme_changed) and only when the audio-processing
        # settings really changed.  Do not build a throw-away handler here: it
        # used to create a full UnspokenPlayer (Steam Audio DLL + 6 WavePlayers)
        # on every OK and never close it, which made repeated saves slower.
        
        # Miscellaneous tab — BrowserNav settings
        # Same base-config treatment as the audio-engine block above:
        # [browsernav] is absent from nvda.ini, so a plain aggregate write
        # would land in the active configuration profile and be lost again on
        # profile switch.
        _wcfg("browsernav", "crackleVolume", self.crackleVolumeSlider.GetValue())
        _wcfg("browsernav", "beepVolume", self.beepVolumeSlider.GetValue())
        _wcfg("browsernav", "skipChimeVolume", self.skipChimeVolumeSlider.GetValue())

        # Miscellaneous tab — Navigation Layer settings
        conf["navLayerPassThrough"] = self.navLayerPassThroughCheckbox.GetValue()
        conf["navLayerTimeout"] = self.navLayerTimeoutCheckbox.GetValue()
        conf["navLayerPlaySounds"] = self.navLayerPlaySoundsCheckbox.GetValue()
        
        checked_indices = self.navLayerModesList.GetCheckedItems()
        enabled_ids = [self.navLayerAllModes[i]["id"] for i in checked_indices]
        conf["navLayerEnabledModes"] = json.dumps(enabled_ids)

        # Audio Formats tab — FFmpeg
        conf["enable_ffmpeg"] = self.ffmpegEnableCheckbox.IsChecked()
        conf["convert_target"] = self._selected_convert_target()

    def postSave(self) -> None:
        """Re-apply the settings, but only when something actually changed.

        NVDA calls this every time the settings dialog is confirmed, and a real
        user's report showed the configuration being re-applied eight times in
        three seconds, alternating between "enabled" and "disabled" - each
        re-application rebuilding what the panel had just written.  Comparing
        the stored values against the ones the panel opened with makes a save
        that changed nothing cost nothing.
        """
        current = self._settings_signature_now()
        if current is None:
            # The section could not be read, so there is nothing to compare:
            # re-applying on every confirmation (and saying "settings saved")
            # would be a guess, and it is what made the sentence repeat every
            # time any panel of NVDA's settings dialog was confirmed.
            log.debug("AudioThemes: could not read the settings signature; not re-applying")
            return
        if current == getattr(self, "_settings_signature", None):
            log.debug("AudioThemes: the panel saved nothing new; not re-applying")
            return
        self._settings_signature = current
        notify_theme_changed("settings: panel saved")
        # Only when this panel really changed something: postSave runs for
        # every panel of NVDA's settings dialog, so a sentence about audio
        # themes after a keyboard-layout change would be a lie.
        ui.message(_("Advanced Audio Themes settings saved."))

    @staticmethod
    def _settings_signature_now() -> Any:
        """Every stored value this panel owns, as a comparable snapshot."""
        try:
            section = config.conf["audiothemes"]
            return tuple(sorted((str(key), repr(value)) for key, value in dict(section).items()))
        except Exception:
            log.debug("AudioThemes: could not read the settings signature", exc_info=True)
            return None

    def onDiscard(self) -> None:
        if self._rulesLoaded and hasattr(self._rulesPage, "onDiscard"):
            self._rulesPage.onDiscard()
        if self._quickJumpLoaded and hasattr(self._quickJumpPage, "onDiscard"):
            self._quickJumpPage.onDiscard()

    def onPreviewTheme(self, event: Any) -> None:
        theme = self.selected_theme
        if not theme:
            return
        theme_path = os.path.join(THEMES_DIR, theme.folder)
        # Try to find common sound files to play
        sounds_to_try = [
            "focus.wav", "focus.ogg", "focus.mp3", "focus.flac",
            "select.wav", "select.ogg", "select.mp3", "select.flac",
            "button.wav", "button.ogg", "button.mp3", "button.flac",
            "link.wav", "link.ogg", "link.mp3", "link.flac"
        ]
        
        def play_preview() -> None:
            try:
                for snd in sounds_to_try:
                    p = os.path.join(theme_path, snd)
                    if os.path.exists(p):
                        _play_preview_audio(p)
                        _time.sleep(0.3)
                        break
            except Exception as e:
                import logging
                logging.getLogger("audiothemes").error(f"AudioThemes Error: {e}", exc_info=True)
        threading.Thread(target=play_preview, daemon=True).start()

    def onAbout(self, event: Any) -> None:
        if self.selected_theme is None:
            wx.MessageBox(_("No theme selected"), _("About Audio Theme"), style=wx.ICON_WARNING)
            return
        theme_dict = self.selected_theme.todict()
        author_val = theme_dict.get("author", "").strip()
        if not author_val or author_val.lower() == "unknown":
            theme_dict["author"] = _("Unknown")
            
        try:
            import os
            files = [f for f in os.listdir(self.selected_theme.directory) if os.path.splitext(f)[1].lower().lstrip('.') in SUPPORTED_FILE_TYPES]
            theme_dict["count"] = len(files)
        except Exception:
            theme_dict["count"] = 0

        wx.MessageBox(
            # Translators: content of a message box containing theme information
            _("Name: {name}\nAuthor: {author}\nNumber of sounds: {count}\n\n{summary}").format(
                **theme_dict
            ),
            # Translators: title for a message containing theme information
            _("About Audio Theme"),
            style=wx.ICON_INFORMATION,
        )

    def onOptionalPacksClicked(self, event: Any) -> None:
        from .optional_packs_gui import OptionalPacksDialog
        # The quality chosen there is staged, not written: this dialog has a
        # Cancel button and that one has none, so writing it straight away would
        # leave Cancel unable to undo it.  onSave writes it.
        dlg = OptionalPacksDialog(self, defer_quality_save=True)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()
        chosen = getattr(dlg, "chosen_quality", None)
        if chosen:
            self._pending_optional_quality = chosen

    def onStoreClicked(self, event: Any) -> None:
        from .studio.themes_store import ThemesStoreDialog
        dlg = ThemesStoreDialog(self)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def onRemove(self, event: wx.CommandEvent) -> None:
        theme = self.selected_theme
        if theme is None:
            wx.MessageBox(_("No theme selected"), _("Remove Audio Theme"), style=wx.ICON_WARNING)
            return
        confirm = wx.MessageBox(
            # Translators: message asking the user to confirm the removal of an audio theme
            _(
                "This can not be undone.\nAre you sure you want to remove audio theme {name}?"
            ).format(name=theme.name),
            # Translators: title of a message asking the user to confirm the removal of an audio theme
            _("Remove Audio Theme"),
            style=wx.YES_NO | wx.ICON_WARNING,
        )
        if confirm == wx.YES:
            removed_folder = theme.folder
            removed = AudioThemesHandler.remove_audio_theme(theme)
            if not removed:
                # A read-only or locked file stopped the delete.  Said once, not
                # once per file, and the list is refreshed so it shows what is
                # really still there instead of claiming a removal that did not
                # happen.
                log.warning("AudioThemes: the theme folder could not be deleted: %s", theme.directory)
                ui.message(
                    _(
                        "Audio theme {name}: the folder could not be deleted. "
                        "Its files may be in use, or you may not have permission to delete them."
                    ).format(name=theme.name)
                )
            remaining = [t.folder for t in AudioThemesHandler.get_installed_themes()]
            active = conf_str(config.conf["audiothemes"], "active_theme", "Default")
            new_active = active_theme_after_removal(active, removed_folder, remaining)
            # Deleting a theme that is not the active one must not switch the
            # active theme: only a vanished active theme is replaced.
            if new_active and new_active != active:
                _theme_choice("active_theme", new_active)
                notify_theme_changed("settings: theme removed")
            self._maintain_state()
            if removed:
                # A successful removal said nothing: only the failure had a
                # sentence, so the user confirmed a permanent delete and heard
                # the list refresh in silence.
                message = _("Audio theme {name} was removed.").format(name=theme.name)
                if new_active and new_active != active:
                    message += " " + _("The active theme is now {name}.").format(
                        name=new_active
                    )
                ui.message(message)

    def onAdd(self, event: wx.CommandEvent) -> None:
        dlg = wx.Dialog(self, title=_("Add Audio Theme"))
        outer = wx.BoxSizer(wx.VERTICAL)
        
        # Translators: label for ZIP/.atp import button
        zipBtn = wx.Button(dlg, -1, _("Import &ZIP or .atp file..."))
        # Translators: label for folder import button
        folderBtn = wx.Button(dlg, -1, _("Import &folder..."))
        # Translators: label for cancel button
        cancelBtn = wx.Button(dlg, wx.ID_CANCEL, _("&Cancel"))
        
        btnSizer = wx.BoxSizer(wx.VERTICAL)
        btnSizer.Add(zipBtn, 0, wx.EXPAND | wx.ALL, 5)
        btnSizer.Add(folderBtn, 0, wx.EXPAND | wx.ALL, 5)
        btnSizer.Add(cancelBtn, 0, wx.ALIGN_CENTER | wx.ALL, 5)
        outer.Add(btnSizer, 1, wx.EXPAND | wx.ALL, 15)
        dlg.SetSizer(outer)
        dlg.Fit()
        dlg.CentreOnParent()
        
        def onZip(evt: wx.CommandEvent) -> None:
            fd = wx.FileDialog(
                self,
                # Translators: the title of a file dialog to browse to an audio theme package
                message=_("Choose an audio theme package"),
                # Translators: theme file type description
                wildcard=_("Audio Theme Packages") + " (*.atp;*.zip)|*.atp;*.zip",
                style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
            )
            if fd.ShowModal() == wx.ID_OK:
                dlg.result = ("zip", fd.GetPath().strip())
            fd.Destroy()
            dlg.EndModal(wx.ID_OK)
        
        def onFolder(evt: wx.CommandEvent) -> None:
            dd = wx.DirDialog(
                self,
                # Translators: the title of a folder dialog to browse to an audio theme folder
                message=_("Choose a folder containing audio theme files"),
            )
            if dd.ShowModal() == wx.ID_OK:
                dlg.result = ("folder", dd.GetPath().strip())
            dd.Destroy()
            dlg.EndModal(wx.ID_OK)
        
        zipBtn.Bind(wx.EVT_BUTTON, onZip)
        folderBtn.Bind(wx.EVT_BUTTON, onFolder)
        cancelBtn.Bind(wx.EVT_BUTTON, lambda evt: dlg.EndModal(wx.ID_CANCEL))
        
        if dlg.ShowModal() == wx.ID_OK and hasattr(dlg, 'result') and dlg.result:
            action, path = dlg.result
            before = {theme.folder for theme in self.audio_themes}
            if action == "zip":
                ok = AudioThemesHandler.install_audio_themePackage(path)
            else:
                ok = AudioThemesHandler.install_audio_themeFolder(path)
            if not ok:
                wx.MessageBox(
                    _("The selected file could not be installed as an audio theme.\nIt may be corrupted, unsafe, or not a valid theme package."),
                    _("Error"), style=wx.ICON_ERROR
                )
            else:
                skipped = getattr(AudioThemesHandler, "last_dropped_files", ())
                if skipped:
                    ui.message(
                        _(
                            "Skipped {count} unreadable sound file(s); they are in {folder}."
                        ).format(
                            count=len(skipped),
                            folder=getattr(AudioThemesHandler, "last_dropped_folder", ""),
                        )
                    )
            self._maintain_state()
            if ok:
                # The failure had a message box; the success had none, so a
                # blind user could not tell an installed theme from a cancelled
                # one without walking back to the list.
                added = [
                    theme.name for theme in self.audio_themes
                    if theme.folder not in before
                ]
                if added:
                    ui.message(_("Audio theme {name} was added.").format(name=", ".join(added)))
                else:
                    ui.message(_("The theme was installed."))
        dlg.Destroy()

    def onThemeSelectionChanged(self, event: Any) -> None:
        flag = self.selected_theme is not None
        for btn in (self.aboutThemeButton, self.removeThemeButton):
            btn.Enable(flag)
        # Play a preview sound from the selected theme
        if self.selected_theme is not None:
            self._playThemePreview(self.selected_theme)

    def _playThemePreview(self, theme: Any) -> None:
        if getattr(self, '_suppressPreview', False):
            return
        try:
            theme_dir = os.path.join(THEMES_DIR, theme.folder)
            if not os.path.isdir(theme_dir):
                return
        except Exception:
            return
        candidate = _pick_preview_file(theme_dir)
        if candidate is None:
            return
        _play_preview_audio(candidate)

    def _add_directory_to_zip(self, zipf: Any, source_dir: str, archive_prefix: str) -> None:
        """Recursively add all files from source_dir into zipf under archive_prefix."""
        if not os.path.isdir(source_dir):
            return
        try:
            for root, _dirs, files in os.walk(source_dir):
                for fname in files:
                    full_path = os.path.join(root, fname)
                    arc_name = os.path.join(archive_prefix, os.path.relpath(full_path, source_dir))
                    zipf.write(full_path, arc_name)
        except OSError:
            log.debug("AudioThemes: could not add %s to the archive", source_dir, exc_info=True)

    def _extract_directory_from_zip(
        self, zipf: Any, archive_prefix: str, dest_dir: str, skip_existing: bool = False
    ) -> int:
        """Extract all files matching archive_prefix/* from zipf into dest_dir.

        Delegates to the handler archive helpers so path traversal is rejected
        and every file is size-capped (imported archives are not trusted).
        Returns the number of files written."""
        try:
            return safe_extract_archive(zipf, dest_dir, allowed_prefix=archive_prefix,
                                        skip_existing=skip_existing)
        except Exception as e:
            log.error(f"AudioThemes: unsafe or unreadable archive ({archive_prefix}): {e}")
            return 0

    def onExportConfig(self, event: Any) -> None:
        from .phoneticPunctuation import rulesFileName
        from .utils import getSoundsPath
        saveFileDlg = wx.FileDialog(
            self,
            _("Export Audio Themes Configuration"),
            wildcard=_("Audio Themes Configuration (*.atcfg)|*.atcfg"),
            defaultFile=_time.strftime("AudioThemes_Config_%Y%m%d.atcfg"),
            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT
        )
        if saveFileDlg.ShowModal() == wx.ID_OK:
            filename = saveFileDlg.GetPath().strip()
            if filename:
                try:
                    with zipfile.ZipFile(filename, "w", zipfile.ZIP_DEFLATED) as zipf:
                        # 1. Rules JSON
                        if os.path.exists(rulesFileName):
                            zipf.write(rulesFileName, "earconsAndSpeechRules.json")
                        # 2. All settings
                        from .utils import phoneticPunctuationConfigKey
                        settings_data = {
                            "audiothemes": {k: config.conf["audiothemes"][k] for k in config.conf["audiothemes"]},
                            "unspoken": {k: config.conf["unspoken"][k] for k in config.conf["unspoken"]},
                            "phoneticpunctuation": {k: config.conf[phoneticPunctuationConfigKey][k] for k in config.conf[phoneticPunctuationConfigKey]},
                        }
                        zipf.writestr("audiothemes_settings.json", json.dumps(settings_data, indent=4))
                        # 3. Audio theme sound files (all installed themes)
                        self._add_directory_to_zip(zipf, THEMES_DIR, "audio-themes")
                        # 4. Typing sound packs: the bundled ones and the
                        # user's own (which are written last so they win).
                        self._add_directory_to_zip(
                            zipf, BUNDLED_TYPING_SOUNDS_DIR, "typingSounds")
                        self._add_directory_to_zip(
                            zipf, TYPING_SOUNDS_DIR, "typingSounds")
                        # 5. Built-in earcon sounds
                        sounds_dir = getSoundsPath()
                        self._add_directory_to_zip(zipf, sounds_dir, "sounds")
                    wx.MessageBox(_("Comprehensive export completed successfully!\nIncludes: settings, rules, themes, typing sounds, and earcon sounds."), _("Success"), style=wx.ICON_INFORMATION)
                except Exception as e:
                    wx.MessageBox(_("Error exporting configuration:\n{}").format(str(e)), _("Error"), style=wx.ICON_ERROR)

    def onImportConfig(self, event: Any) -> None:
        from .phoneticPunctuation import rulesFileName, reloadRules
        from .utils import getSoundsPath
        openFileDlg = wx.FileDialog(
            self,
            _("Import Audio Themes Configuration"),
            wildcard=_("Audio Themes Configuration (*.atcfg)|*.atcfg"),
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST
        )
        if openFileDlg.ShowModal() == wx.ID_OK:
            filename = openFileDlg.GetPath().strip()
            if filename:
                try:
                    with zipfile.ZipFile(filename, "r") as zipf:
                        # Reject zip bombs and traversal before touching the disk.
                        validate_archive(zipf,
                                         max_entries=ARCHIVE_CONFIG_MAX_ENTRIES,
                                         max_total_bytes=ARCHIVE_CONFIG_MAX_TOTAL_BYTES,
                                         max_file_bytes=ARCHIVE_MAX_FILE_BYTES)
                        files = zipf.namelist()
                        # 1. Rules
                        if "earconsAndSpeechRules.json" in files:
                            # Validate, back up and write atomically: a damaged
                            # rules file inside a package must never replace
                            # the rules that work.
                            _rules_dest = os.path.join(os.path.dirname(rulesFileName), "earconsAndSpeechRules.json")
                            _replace_rules_file_from_package(
                                zipf.read("earconsAndSpeechRules.json"), _rules_dest
                            )
                        # 2. Settings
                        if "audiothemes_settings.json" in files:
                            settings_data = json.loads(zipf.read("audiothemes_settings.json"))
                            if "audiothemes" in settings_data:
                                for k, v in settings_data["audiothemes"].items():
                                    try:
                                        config.conf["audiothemes"][k] = v
                                    except Exception as e:
                                        import logging
                                        logging.getLogger("audiothemes").error(f"AudioThemes Error: {e}", exc_info=True)
                            if "unspoken" in settings_data:
                                from .utils import write_config_to_base as _wcfg
                                for k, v in settings_data["unspoken"].items():
                                    try:
                                        _wcfg("unspoken", k, v)
                                    except Exception as e:
                                        import logging
                                        logging.getLogger("audiothemes").error(f"AudioThemes Error: {e}", exc_info=True)
                            if "phoneticpunctuation" in settings_data:
                                from .utils import phoneticPunctuationConfigKey
                                for k, v in settings_data["phoneticpunctuation"].items():
                                    try:
                                        config.conf[phoneticPunctuationConfigKey][k] = v
                                    except Exception as e:
                                        import logging
                                        logging.getLogger("audiothemes").error(f"AudioThemes Error: {e}", exc_info=True)
                        # 3. Audio themes
                        has_themes = any(n.startswith("audio-themes/") for n in files)
                        if has_themes:
                            overwrite = wx.MessageBox(
                                _("This package contains audio themes.\nDo you want to overwrite existing themes with the same name?"),
                                _("Import Themes"),
                                style=wx.YES_NO | wx.ICON_QUESTION
                            )
                            if overwrite == wx.YES:
                                self._extract_directory_from_zip(zipf, "audio-themes", THEMES_DIR)
                            else:
                                # Only extract themes that don't already exist
                                self._extract_directory_from_zip(
                                    zipf, "audio-themes", THEMES_DIR, skip_existing=True)
                        # 4. Typing sounds (user folder: never the add-on folder)
                        has_typing = any(n.startswith("typingSounds/") for n in files)
                        if has_typing:
                            os.makedirs(TYPING_SOUNDS_DIR, exist_ok=True)
                            self._extract_directory_from_zip(
                                zipf, "typingSounds", TYPING_SOUNDS_DIR)
                        # 5. Earcon sounds
                        has_sounds = any(n.startswith("sounds/") for n in files)
                        if has_sounds:
                            sounds_dir = getSoundsPath()
                            self._extract_directory_from_zip(zipf, "sounds", sounds_dir)
                    # Reload everything
                    reloadRules()
                    self._initialize_at_state()
                    self._maintain_state()
                    notify_theme_changed("settings: configuration imported")
                    wx.MessageBox(_("Comprehensive import completed successfully!"), _("Success"), style=wx.ICON_INFORMATION)
                except Exception as e:
                    wx.MessageBox(_("Error importing configuration:\n{}").format(str(e)), _("Error"), style=wx.ICON_ERROR)

    def onCheckUpdates(self, event: Any) -> None:
        prerelease = self.prereleaseUpdateCheckbox.IsChecked()
        check_for_updates(self, prerelease=prerelease)


class DuckingCategoriesDialog(wx.Dialog):
    CATEGORIES: ClassVar[list] = [
        ("theme_sounds", _("Theme sounds (roles, states, focus)")),
        ("typing_sounds", _("Typing sounds")),
        ("earcons", _("Phonetic punctuation earcons (Alt+P)")),
        ("browsernav", _("BrowserNav sounds (indentation, navigation)")),
        ("sentencenav", _("SentenceNav sounds (Alt+Up/Down)")),
        ("textnav", _("TextNav sounds (Alt+Shift+Up/Down)")),
        ("ui_beeps", _("UI feedback beeps (layer, error, beacon)")),
    ]

    def __init__(self, parent: Any) -> None:
        title = _("Audio Ducking Categories")
        super().__init__(parent, title=title, style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        panel = wx.Panel(self)
        sizer = wx.BoxSizer(wx.VERTICAL)
        label = wx.StaticText(panel, -1, _("Select which sound categories should be ducked when NVDA speaks:"))
        sizer.Add(label, 0, wx.ALL, 10)

        self._checkboxes = {}
        conf = config.conf.get("audiothemes", {})
        cat_str = conf.get("ducking_categories", '{"theme_sounds":true,"typing_sounds":true,"earcons":true,"browsernav":true,"sentencenav":true,"textnav":true,"ui_beeps":true}')
        if cat_str:
            try:
                categories = json.loads(cat_str)
            except Exception:
                categories = dict(_DEFAULT_DUCKING_CATEGORIES)
        else:
            categories = dict(_DEFAULT_DUCKING_CATEGORIES)

        for key, label_text in self.CATEGORIES:
            cb = wx.CheckBox(panel, -1, label_text)
            cb.SetValue(categories.get(key, True))
            self._checkboxes[key] = cb
            sizer.Add(cb, 0, wx.ALL, 5)

        btn_sizer = wx.BoxSizer(wx.HORIZONTAL)
        ok_btn = wx.Button(panel, wx.ID_OK)
        cancel_btn = wx.Button(panel, wx.ID_CANCEL)
        btn_sizer.Add(ok_btn, 0, wx.ALL, 5)
        btn_sizer.Add(cancel_btn, 0, wx.ALL, 5)
        sizer.Add(btn_sizer, 0, wx.ALL | wx.ALIGN_RIGHT, 10)
        panel.SetSizer(sizer)
        self.SetClientSize(panel.GetBestSize())

    def getCategories(self) -> dict[Any, Any]:
        return {key: cb.IsChecked() for key, cb in self._checkboxes.items()}


class SuppressCategoriesDialog(wx.Dialog):
    CATEGORIES: ClassVar[list] = [
        ("theme_sounds", _("Theme sounds (roles, states, focus)")),
        ("typing_sounds", _("Typing sounds")),
        ("earcons", _("Phonetic punctuation earcons (Alt+P)")),
        ("browsernav", _("BrowserNav sounds (indentation, navigation)")),
        ("sentencenav", _("SentenceNav sounds (Alt+Up/Down)")),
        ("textnav", _("TextNav sounds (Alt+Shift+Up/Down)")),
        ("ui_beeps", _("UI feedback beeps (layer, error, beacon)")),
    ]

    def __init__(self, parent: Any) -> None:
        title = _("Categories to Suppress in Disabled Apps")
        super().__init__(parent, title=title, style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        panel = wx.Panel(self)
        sizer = wx.BoxSizer(wx.VERTICAL)
        label = wx.StaticText(panel, -1, _("Select which sound categories to suppress when the foreground app is in the disabled list:"))
        sizer.Add(label, 0, wx.ALL, 10)

        self._checkboxes = {}
        conf = config.conf.get("audiothemes", {})
        cat_str = conf.get("disabled_apps_suppress_categories", '{"theme_sounds":true,"typing_sounds":true,"earcons":true,"browsernav":true,"sentencenav":true,"textnav":true,"ui_beeps":true}')
        if cat_str:
            try:
                categories = json.loads(cat_str)
            except Exception:
                categories = dict(_DEFAULT_DUCKING_CATEGORIES)
        else:
            categories = dict(_DEFAULT_DUCKING_CATEGORIES)

        for key, label_text in self.CATEGORIES:
            cb = wx.CheckBox(panel, -1, label_text)
            cb.SetValue(categories.get(key, True))
            self._checkboxes[key] = cb
            sizer.Add(cb, 0, wx.ALL, 5)

        btn_sizer = wx.BoxSizer(wx.HORIZONTAL)
        ok_btn = wx.Button(panel, wx.ID_OK)
        cancel_btn = wx.Button(panel, wx.ID_CANCEL)
        btn_sizer.Add(ok_btn, 0, wx.ALL, 5)
        btn_sizer.Add(cancel_btn, 0, wx.ALL, 5)
        sizer.Add(btn_sizer, 0, wx.ALL | wx.ALIGN_RIGHT, 10)
        panel.SetSizer(sizer)
        self.SetClientSize(panel.GetBestSize())

    def getCategories(self) -> dict[Any, Any]:
        return {key: cb.IsChecked() for key, cb in self._checkboxes.items()}
