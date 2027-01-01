# coding: utf-8


# This file is covered by the GNU General Public License.

from __future__ import annotations
from dataclasses import dataclass, field
from contextlib import suppress
import os
import shutil
import wx
import gui
from ..unspoken import UnspokenPlayer
from ..handler import AudioTheme, AudioThemesHandler, theme_roles, get_active_file_types, role_int_to_name, role_name_to_int, state_name_to_int, STATE_OFFSET

import addonHandler
from logHandler import log
try:
    addonHandler.initTranslation()
except AttributeError:
    log.debug("AudioThemes: swallowed AttributeError in studio.themes_blender")

class AudioDropTarget(wx.FileDropTarget):
    def __init__(self, dialog: "AudioSelectorDialog") -> None:
        super().__init__()
        self.dialog = dialog

    def OnDropFiles(self, x: int, y: int, filenames: list[str]) -> bool:
        if filenames:
            self.dialog.set_audio_file(filenames[0])
            return True
        return False



def _show_audio_file_dialog(parent: wx.Window) -> str | None:
    active_types = get_active_file_types()
    all_exts = ";".join(f"*.{ext}" for ext in active_types)
    wildcards = [_("All Supported Audio Formats") + f" ({', '.join(active_types)})|{all_exts}"]
    for ext, desc in active_types.items():
        wildcards.append(_(desc) + f" (*.{ext})|*.{ext}")
    openFileDlg = wx.FileDialog(
        parent,
        # Translators: the title of a file dialog to browse to an audio file
        message=_("Choose an audio file"),
        # Translators: theme file type description
        wildcard="|".join(wildcards),
        style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
    )
    try:
        if openFileDlg.ShowModal() == wx.ID_OK:
            filename = openFileDlg.GetPath().strip()
            if filename.strip():
                return filename
    finally:
        openFileDlg.Destroy()
    return None


@dataclass(order=True, eq=True)
class SoundFileInfo:
    role: int
    src: str
    dst: str

    @property
    def role_label(self) -> str:
        return theme_roles.get(self.role, str(self.role))

    def reconcile(self) -> bool:
        src_ext = os.path.splitext(self.src)[-1]
        role_name = role_int_to_name.get(self.role, self.role)
        dst_file = os.path.join(os.path.dirname(self.dst), f"{role_name}{src_ext}")
        with suppress(shutil.Error):
            shutil.copy(self.src, dst_file)
            return True
        return False


@dataclass
class ThemeState:
    theme: AudioTheme
    initial_state: tuple[SoundFileInfo, ...] = ()
    state: list[SoundFileInfo] = field(default_factory=list)

    def __post_init__(self) -> None:
        _init_state: list[SoundFileInfo] = []
        basedir = self.theme.directory
        try:
            files = os.listdir(basedir)
        except OSError:
            files = []
        for file in files:
            filepath = os.path.join(basedir, file)
            role = AudioTheme.is_valid_audio_file(filepath)
            if role:
                _init_state.append(
                    SoundFileInfo(
                        role=role, src=filepath, dst=filepath
                    )
                )
        self.initial_state = tuple(sorted(_init_state))
        self.state = list(self.initial_state)

    def apply_diff(self) -> None:
        # Handle additions and modifications
        for fileinfo in self.state:
            if fileinfo.src != fileinfo.dst:
                result = fileinfo.reconcile()
                if not result:
                    wx.MessageBox(
                        # Translators: message indicating failure in copying files
                        _(
                            "Could not copy file {src} to directory {dst}."
                        ).format(src=fileinfo.src, dst=fileinfo.dst),
                        # Translators: title for a message indicating an error
                        _("Error"),
                        style=wx.ICON_ERROR,
                    )
        # Handle deletions
        initial_roles = {f.role for f in self.initial_state}
        current_roles = {f.role for f in self.state}
        roles_to_delete = initial_roles - current_roles
        files_to_delete = [f for f in self.initial_state if f.role in roles_to_delete]
        for fileinfo in files_to_delete:
            with suppress(OSError):
                if os.path.exists(fileinfo.dst):
                    os.remove(fileinfo.dst)


class BaseDialog(wx.Dialog):
    """Base dialog for all other dialogs."""

    def __init__(self, title: str, parent: wx.Window = gui.mainFrame) -> None:
        super().__init__(parent=parent, title=title)
        
        panel = wx.Panel(self, -1)
        sizer = wx.BoxSizer(wx.VERTICAL)
        self.addControls(sizer, panel)
        buttons = self.getButtons(panel)
        if buttons is not None:
            #sizer.Add(
                #line, 0, wx.GROW | wx.ALIGN_CENTER_VERTICAL | wx.RIGHT | wx.TOP, 10
            #)
            sizer.Add(buttons, 0, wx.EXPAND | wx.ALL, 10)


        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(panel, 1, wx.EXPAND | wx.ALL, 15)
        self.SetSizer(sizer)
        self.Fit()
        self.CenterOnScreen()

    def addControls(self, sizer: wx.Sizer, parent: wx.Window) -> None:
        """Add dialog controls here."""

    def getButtons(self, parent: wx.Window) -> wx.Sizer | None:
        btnsizer = wx.StdDialogButtonSizer()
        # Translators: the label of the close button in a dialog
        okBtn = wx.Button(parent, wx.ID_OK, _("OK"))
        okBtn.SetDefault()
        # Translators: the label of the close button in a dialog
        cancelBtn = wx.Button(parent, wx.ID_CANCEL, _("Cancel"))
        btnsizer.AddButton(okBtn)
        btnsizer.AddButton(cancelBtn)
        btnsizer.Realize()
        self.Bind(wx.EVT_BUTTON, self.onOkClicked, okBtn)
        return btnsizer

    def onOkClicked(self, event: wx.CommandEvent) -> None:
        if self.should_return_id_ok():
            self.EndModal(wx.ID_OK)

    def should_return_id_ok(self) -> bool:
        """Override to indicate if this dialog was not cancelled."""
        return True


class ThemeBlenderDialog(BaseDialog):
    """Dialog for editing and creating audio themes."""

    def __init__(self, title: str, theme: AudioTheme, editing: bool = True) -> None:
        self.theme_state = ThemeState(theme)
        self.editing = editing
        self.player: UnspokenPlayer | None = None
        try:
            # ``from .. import __init__`` يعيد خاصية الحزمة وليس الموديول.
            import sys as _sys
            main_init = _sys.modules[__package__.rpartition('.')[0]]
            self.player = main_init.GlobalPlugin._instance_handler.player
        except Exception:
            self.player = None
        if self.player is None:
            try:
                self.player = UnspokenPlayer()
            except Exception:
                log.debug("AudioThemes: swallowed Exception in studio.themes_blender.__init__")
        super().__init__(title)

    def addControls(self, sizer: wx.Sizer, parent: wx.Window) -> None:
        # Translators: label for a list containing theme's audio files
        themeEntriesLabel = wx.StaticText(parent, -1, _("Theme Sounds"))
        self.themeEntriesList = wx.ListBox(parent, -1, name=_("Theme Sounds"))
        # Translators: label for a button to change the audio file
        self.editButton = wx.Button(parent, wx.ID_EDIT, _("&Change..."))
        # Translators: label for a button to remove the audio file
        self.removeButton = wx.Button(parent, wx.ID_REMOVE, _("&Remove"))
        # Translators: label for a button to add a new audio file
        self.addButton = wx.Button(parent, wx.ID_ADD, _("&Add..."))
        # Translators: label for a button to import an entire folder
        self.importFolderButton = wx.Button(parent, -1, _("Import &Folder..."))
        mainSizer = wx.BoxSizer(wx.HORIZONTAL)
        listSizer = wx.BoxSizer(wx.VERTICAL)
        actionButtonSizer = wx.BoxSizer(wx.VERTICAL)
        listSizer.AddMany(
            [
                (themeEntriesLabel, 0, wx.ALL, 5),
                (self.themeEntriesList, 1, wx.ALL | wx.EXPAND, 5),
            ]
        )
        actionButtonSizer.AddMany(
            [
                (self.editButton, 0, wx.ALL, 5),
                (self.removeButton, 0, wx.ALL, 5),
                (self.addButton, 0, wx.ALL, 5),
                (self.importFolderButton, 0, wx.ALL, 5),
            ]
        )
        mainSizer.Add(listSizer, 1, wx.EXPAND | wx.ALL, 10)
        mainSizer.Add(actionButtonSizer, 0, wx.ALL, 10)
        sizer.Add(mainSizer, 1, wx.EXPAND)
        parent.SetSizerAndFit(sizer)
        self._bind_events()
        self._maintain_state()

    def getButtons(self, parent: wx.Window) -> wx.Sizer:
        mainBtnSizer = wx.BoxSizer(wx.HORIZONTAL)
        exportBtn = wx.Button(parent, wx.ID_SAVEAS, _("E&xport as .atp..."))
        mainBtnSizer.Add(exportBtn)
        mainBtnSizer.AddStretchSpacer()
        
        stdBtnSizer = wx.StdDialogButtonSizer()
        saveBtn = wx.Button(parent, wx.ID_SAVE, _("&Save"))
        saveBtn.SetDefault()
        cancelBtn = wx.Button(parent, wx.ID_CANCEL, _("Cancel"))
        stdBtnSizer.AddButton(saveBtn)
        stdBtnSizer.AddButton(cancelBtn)
        stdBtnSizer.Realize()
        mainBtnSizer.Add(stdBtnSizer)
        return mainBtnSizer

    def _bind_events(self) -> None:
        self.Bind(wx.EVT_BUTTON, self.onClose, id=wx.ID_CANCEL)
        self.Bind(wx.EVT_BUTTON, self.onSave, id=wx.ID_SAVE)
        self.Bind(wx.EVT_BUTTON, self.onExportAsATP, id=wx.ID_SAVEAS)
        self.Bind(wx.EVT_BUTTON, self.onEdit, self.editButton)
        self.Bind(wx.EVT_BUTTON, self.onAdd, self.addButton)
        self.Bind(wx.EVT_BUTTON, self.onImportFolder, self.importFolderButton)
        self.Bind(wx.EVT_BUTTON, self.onRemove, self.removeButton)
        self.Bind(
            wx.EVT_LISTBOX, self.onEntriesListSelectionChanged, self.themeEntriesList
        )

    def _maintain_state(self) -> None:
        self.themeEntriesList.Clear()
        for entry in self.theme_state.state:
            self.themeEntriesList.Append(entry.role_label, entry)
        has_items = self.themeEntriesList.Count
        if has_items:
            self.themeEntriesList.SetSelection(0)
        self.editButton.Enable(has_items)
        self.removeButton.Enable(has_items)

    @property
    def selected_sound(self) -> SoundFileInfo | None:
        selection = self.themeEntriesList.GetSelection()
        if selection != wx.NOT_FOUND:
            return self.themeEntriesList.GetClientData(selection)
        return None

    def is_dirty(self) -> bool:
        return tuple(self.theme_state.state) != self.theme_state.initial_state

    def onSave(self, event: wx.CommandEvent) -> None:
        self.theme_state.apply_diff()
        if not self.editing:
            saveFileDlg = wx.FileDialog(
                self,
                # Translators: title for a dialog to save an audio theme package
                _("Save Audio Theme Package"),
                # Translators: filetype description for audio theme packages
                wildcard=_("Audio Theme Package (*.atp)|*.atp"),
                defaultFile=f"{self.theme_state.theme.name}.atp",
                style=wx.FD_SAVE,
            )
            if saveFileDlg.ShowModal() == wx.ID_OK:
                filename = saveFileDlg.GetPath().strip()
                if filename:
                    self.save_theme_package(filename)
            saveFileDlg.Destroy()
        self.theme_state.initial_state = tuple(self.theme_state.state)
        self._release_preview_hold()
        self.EndModal(wx.ID_OK)

    def onExportAsATP(self, event: wx.CommandEvent) -> None:
        saveFileDlg = wx.FileDialog(
            self,
            # Translators: title for a dialog to save an audio theme package
            _("Save Audio Theme Package"),
            # Translators: filetype description for audio theme packages
            wildcard=_("Audio Theme Package (*.atp)|*.atp"),
            defaultFile=f"{self.theme_state.theme.name}.atp",
            style=wx.FD_SAVE,
        )
        if saveFileDlg.ShowModal() == wx.ID_OK:
            filename = saveFileDlg.GetPath().strip()
            if filename:
                self.save_theme_package(filename)
        saveFileDlg.Destroy()

    def onClose(self, event: wx.CommandEvent) -> None:
        if self.is_dirty():
            result = wx.MessageBox(
                # Translators: message asking the user if he/she really want to discard changes
                _(
                    "You will lose all of the changes you have made.\nAre you sure you want to quit this dialog?"
                ),
                # Translators: title for a message asking the user if he/she really want to discard changes
                _("Confirm Quit"),
                style=wx.YES_NO | wx.ICON_WARNING,
            )
            if result == wx.NO:
                return
        self._release_preview_hold()
        self.EndModal(wx.ID_CANCEL)

    def onEdit(self, event: wx.CommandEvent) -> None:
        selected_sound = self.selected_sound
        if selected_sound:
            filepath = _show_audio_file_dialog(self)
            if filepath is not None:
                selected_sound.src = filepath

    def onAdd(self, event: wx.CommandEvent) -> None:
        # Translators: title for a dialog to add a new sound to the audio theme
        dlg = AudioSelectorDialog(parent=self, title=_("Add Sound"))
        with dlg:
            if dlg.ShowModal() == wx.ID_OK:
                self.theme_state.state.append(dlg.get_sound())
                self._maintain_state()

    def onImportFolder(self, event: wx.CommandEvent) -> None:
        dirDlg = wx.DirDialog(
            self,
            # Translators: title for a dialog to choose a folder to import
            _("Choose a folder containing audio files to import"),
            style=wx.DD_DEFAULT_STYLE,
        )
        if dirDlg.ShowModal() != wx.ID_OK:
            dirDlg.Destroy()
            return
        folder = dirDlg.GetPath().strip()
        dirDlg.Destroy()
        if not folder:
            return

        extensions = {".wav", ".ogg", ".mp3", ".flac"}
        existing_roles = {f.role for f in self.theme_state.state}
        matched = []
        for root, _dirs, files in os.walk(folder):
            for fname in files:
                name, ext = os.path.splitext(fname)
                if ext.lower() not in extensions:
                    continue
                role_val = role_name_to_int.get(name.lower())
                if role_val is not None and role_val not in existing_roles:
                    matched.append(SoundFileInfo(
                        role=role_val,
                        src=os.path.join(root, fname),
                        dst=os.path.join(self.theme_state.theme.directory, fname),
                    ))
                    existing_roles.add(role_val)
                else:
                    state_val = state_name_to_int.get(name.lower())
                    if state_val is not None:
                        state_role = state_val + STATE_OFFSET
                        if state_role not in existing_roles:
                            matched.append(SoundFileInfo(
                                role=state_role,
                                src=os.path.join(root, fname),
                                dst=os.path.join(self.theme_state.theme.directory, fname),
                            ))
                            existing_roles.add(state_role)

        if not matched:
            wx.MessageBox(
                # Translators: message when no matching audio files were found
                _("No matching audio files found in the selected folder."),
                # Translators: title for an information message
                _("Import Folder"),
                style=wx.OK | wx.ICON_INFORMATION,
            )
            return

        # Translators: title for a dialog showing imported files
        msg = _("Found {count} matching file(s):\n\n").format(count=len(matched))
        for m in matched:
            msg += f"  {m.role_label} \u2190 {os.path.basename(m.src)}\n"
        result = wx.MessageBox(
            msg + _("\nDo you want to import them?"),
            _("Import Folder"),
            style=wx.YES_NO | wx.ICON_QUESTION,
        )
        if result == wx.YES:
            self.theme_state.state.extend(matched)
            self._maintain_state()

    def onRemove(self, event: wx.CommandEvent) -> None:
        if self.selected_sound is not None:
            self.theme_state.state.pop(self.themeEntriesList.GetSelection())
            self._maintain_state()

    def onEntriesListSelectionChanged(self, event: wx.CommandEvent) -> None:
        selected_sound = self.selected_sound
        if selected_sound is not None and self.player is not None:
            # ``preview=True`` keeps the list item's own navigation sound from
            # stopping this preview: both play through the same wave player.
            self.player.play_file(selected_sound.src, preview=True)
        self.editButton.Enable(selected_sound is not None)
        self.removeButton.Enable(selected_sound is not None)

    def _release_preview_hold(self) -> None:
        """Navigation sounds come back as soon as the preview is left."""
        release = getattr(self.player, "release_preview_hold", None)
        if release is not None:
            release()

    def save_theme_package(self, dst_dir: str) -> None:
        theme = self.theme_state.theme
        AudioThemesHandler.write_info_file(theme.info_file_path, theme.todict())
        AudioThemesHandler.make_zip_file(dst_dir, theme.directory)


class AudioSelectorDialog(BaseDialog):
    def __init__(self, title: str, parent: wx.Window = gui.mainFrame) -> None:
        self.selected_audio: str | None = None
        super().__init__(title, parent)

    def addControls(self, sizer: wx.Sizer, parent: wx.Window) -> None:
        # Translators: label for a choice containing theme roles
        roleChoiceLabel = wx.StaticText(parent, -1, _("Sound For:"))
        self.roleChoice = wx.Choice(parent, -1, name=_("Sound For"))
        # Translators: label for a button to browse to a an audio file
        self.browseButton = wx.Button(parent, -1, _("&Browse"))
        # Translators: label for a button to preview the selected sound
        self.previewButton = wx.Button(parent, -1, _("&Preview"))
        
        choiceSizer = wx.BoxSizer(wx.HORIZONTAL)
        choiceSizer.AddMany(
            [
                (roleChoiceLabel, 1, wx.LEFT | wx.BOTTOM | wx.TOP, 5),
                (self.roleChoice, 2, wx.ALL | wx.EXPAND, 5),
            ]
        )
        btnSizer = wx.BoxSizer(wx.HORIZONTAL)
        btnSizer.AddMany(
            [(self.browseButton, 1, wx.ALL, 5), (self.previewButton, 1, wx.ALL, 5)]
        )
        sizer.AddMany([(choiceSizer, 1, wx.ALL, 10), (btnSizer, 1, wx.ALL, 10)])
        self.Bind(wx.EVT_BUTTON, self.onBrowseClicked, self.browseButton)
        self.Bind(wx.EVT_BUTTON, self.onPreviewClicked, self.previewButton)
        self.Bind(wx.EVT_BUTTON, self.onOkClicked, id=wx.ID_OK)
        
        self.SetDropTarget(AudioDropTarget(self))
        existing_roles = [finf.role for finf in self.Parent.theme_state.state]
        nonexisting_roles = [
            (r, l) for r, l in theme_roles.items() if r not in existing_roles
        ]
        for role, label in nonexisting_roles:
            self.roleChoice.Append(label, role)
        if nonexisting_roles:
            self.roleChoice.SetSelection(0)
        self.previewButton.Enable(False)

    @property
    def selected_role(self) -> int | None:
        selection = self.roleChoice.GetSelection()
        if selection != wx.NOT_FOUND:
            return self.roleChoice.GetClientData(selection)
        return None

    def set_audio_file(self, filepath: str) -> None:
        self.selected_audio = filepath
        self.previewButton.Enable(self.selected_audio is not None)

    def onBrowseClicked(self, event: wx.CommandEvent) -> None:
        filepath = _show_audio_file_dialog(self)
        if filepath is not None:
            self.set_audio_file(filepath)

    def onPreviewClicked(self, event: wx.CommandEvent) -> None:
        if self.selected_audio is not None and self.Parent.player is not None:
            self.Parent.player.play_file(self.selected_audio)

    def should_return_id_ok(self) -> bool:
        return self.selected_audio is not None

    def get_sound(self) -> SoundFileInfo:
        assert self.selected_audio is not None
        assert self.selected_role is not None
        ext = os.path.splitext(self.selected_audio)[-1]
        role_name = role_int_to_name.get(self.selected_role, self.selected_role)
        return SoundFileInfo(
            role=self.selected_role,
            src=self.selected_audio,
            dst=os.path.join(
                self.Parent.theme_state.theme.directory, f"{role_name}{ext}"
            ),
        )