import os
import shutil
import globalVars
import addonHandler
import config
import json
from logHandler import log

try:
    addonHandler.initTranslation()
except AttributeError:
    log.debug("AudioThemes: initTranslation failed in installTasks", exc_info=True)


THEMES_DIR = os.path.join(globalVars.appArgs.configPath, "audio-themes")
# Typing sound packs live in the user configuration folder, never inside the
# add-on folder (NVDA replaces that on every update).
TYPING_SOUNDS_DIR = os.path.join(
	globalVars.appArgs.configPath, "audio-themes-typing-sounds"
)
CONFLICT_PENDING_FILE = os.path.join(THEMES_DIR, ".pending_conflict.json")


def _isPendingRemove(addon):
	"""Return True only when the add-on is definitely marked for removal.

	``addonHandler.Addon`` has no ``isPendingRemove`` attribute (only
	``isPendingInstall``); ``isPendingRemove`` lives on the Add-on Store models
	in ``addonStore``. Reading it unconditionally raises ``AttributeError``,
	which NVDA treats as an ``onInstall`` failure and rolls the add-on back.
	Probe both the real NVDA API and the store-style flag, defaulting to False.
	"""
	try:
		if getattr(addon, "isPendingInstall", False):
			return True
		return bool(getattr(addon, "isPendingRemove", False))
	except Exception:
		return False


def _writeConflictFile(found):
	"""Persist the conflicting add-on ids so the plugin can offer removal later.

	Best-effort: never raises, so a read-only config directory can never turn
	into an ``onInstall`` failure (which would make NVDA roll the add-on back).
	"""
	try:
		os.makedirs(os.path.dirname(CONFLICT_PENDING_FILE), exist_ok=True)
		with open(CONFLICT_PENDING_FILE, "w") as f:
			json.dump(found, f)
	except Exception:
		log.debug("AudioThemes: could not write the pending conflict file", exc_info=True)


def _bundledIds():
	"""The add-ons whose code this package carries, from the files it ships.

	installTasks runs before the package is imported, so bundled.py is loaded by
	path.  The evidence is the same one the plugin uses: the engine's own file is
	here and carries a line only that engine has.  An add-on this package does
	not carry is never named - not here, not in the dialog, not in the log.
	"""
	import importlib.util

	package_dir = os.path.join(os.path.dirname(__file__), "globalPlugins", "audiothemes")
	path = os.path.join(package_dir, "bundled.py")
	try:
		spec = importlib.util.spec_from_file_location("audiothemes_bundled", path)
		module = importlib.util.module_from_spec(spec)
		spec.loader.exec_module(module)
		return module.bundled_ids(package_dir)
	except Exception:
		log.debug("AudioThemes: could not check which add-ons are bundled", exc_info=True)
		return {}


def _checkConflictingAddons():
	try:
		conflicting_ids = _bundledIds()
		found = [
			addon.name for addon in addonHandler.getAvailableAddons()
			if addon.name in conflicting_ids and not _isPendingRemove(addon)
		]
	except Exception:
		# A failure while enumerating add-ons must never abort the install.
		return
	if not found:
		return
	_writeConflictFile(found)





def _loadTypingPackStorage():
	"""Load the pack-storage rules from this add-on, without importing NVDA.

	installTasks runs before the add-on package is loaded, and the module only
	needs the standard library, so it is loaded by path.
	"""
	import importlib.util

	path = os.path.join(
		os.path.dirname(__file__), "globalPlugins", "audiothemes", "typing_pack_storage.py"
	)
	spec = importlib.util.spec_from_file_location("audiothemes_typing_pack_storage", path)
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)
	return module


def _oldTypingPackDirs():
	"""typingSounds folders of the add-on versions still on disk.

	Packs used to be installed inside the add-on folder, so during an update
	the previous version's folder (not removed yet while onInstall runs) is
	where the user's packs are.
	"""
	roots = []
	addonsDir = os.path.join(globalVars.appArgs.configPath, "addons")
	try:
		names = sorted(os.listdir(addonsDir))
	except OSError:
		return roots
	for name in names:
		if name.endswith((".pendingInstall", ".delete")):
			continue
		roots.append(
			os.path.join(addonsDir, name, "globalPlugins", "audiothemes", "typingSounds")
		)
	return roots


def _migrateTypingSoundPacks():
	"""Copy typing packs out of the old add-on folder into the user folder."""
	storage = _loadTypingPackStorage()
	bundled = os.path.join(
		os.path.dirname(__file__), "globalPlugins", "audiothemes", "typingSounds"
	)
	copied = storage.migrate_packs(_oldTypingPackDirs(), TYPING_SOUNDS_DIR, bundled)
	if copied:
		log.info(
			"AudioThemes: moved %d typing sound pack(s) into the user folder: %s",
			len(copied),
			", ".join(copied),
		)
	return copied


def _removeTree(path, label):
	"""Delete a folder the add-on owns, without ever raising."""
	try:
		if os.path.isdir(path):
			shutil.rmtree(path, ignore_errors=True)
			log.info("AudioThemes: removed the %s folder %s", label, path)
	except OSError:
		log.debug("AudioThemes: could not remove %s", path, exc_info=True)


def _removeConfigSection():
	"""Delete the add-on's [audiothemes] section from nvda.ini."""
	try:
		base = config.conf.profiles[0]
	except (AttributeError, IndexError):
		log.debug("AudioThemes: no base configuration to clean", exc_info=True)
		return
	if "audiothemes" not in base:
		return
	try:
		del base["audiothemes"]
	except (KeyError, TypeError):
		log.debug("AudioThemes: could not delete the audiothemes section", exc_info=True)
		return
	try:
		config.conf.save()
	except Exception:
		log.debug("AudioThemes: could not save the configuration after cleanup", exc_info=True)


# Audio files a theme can use for typing sounds (the extensions the add-on
# can play; kept here so installTasks does not need to import the add-on).
_AUDIO_EXTENSIONS = frozenset(
	{".wav", ".ogg", ".mp3", ".flac", ".m4a", ".aac", ".opus", ".wma", ".mp2", ".ac3"}
)


def _themeHasTypingSounds(theme_folder):
	"""True when the installed theme ships playable typing sounds."""
	if not theme_folder:
		return False
	typing_dir = os.path.join(THEMES_DIR, theme_folder, "typingSounds")
	try:
		names = os.listdir(typing_dir)
	except OSError:
		return False
	return any(
		os.path.splitext(name)[1].lower() in _AUDIO_EXTENSIONS for name in names
	)


def _migrateTypingSoundSource():
	"""Keep an existing theme's typing sounds playing after the update.

	Before this version a theme that shipped its own typingSounds folder always
	overrode the selected pack.  The new "typing_sound_source" setting defaults
	to the pack, so a user who never chose would silently lose those sounds on
	update.  When the setting has never been stored and the active theme has
	typing sounds, store "mix" (theme sounds first, the pack fills the rest):
	that keeps what the user hears today and is still a visible, changeable
	choice.
	"""
	try:
		section = config.conf["audiothemes"]
	except (KeyError, TypeError):
		section = None
	if section is not None and "typing_sound_source" in section:
		# The user (or a later version) already stored a choice.
		return None
	active = "Default"
	if section is not None:
		try:
			active = section.get("active_theme", "Default") or "Default"
		except (KeyError, TypeError):
			active = "Default"
	if not _themeHasTypingSounds(active):
		return None
	try:
		if section is None:
			config.conf["audiothemes"] = {}
			section = config.conf["audiothemes"]
		section["typing_sound_source"] = "mix"
	except (KeyError, TypeError):
		log.debug("AudioThemes: could not store the typing sound source", exc_info=True)
		return None
	log.info(
		"AudioThemes: theme %s has its own typing sounds; keeping them with "
		"typing_sound_source=mix",
		active,
	)
	try:
		config.conf.save()
	except Exception:
		log.debug("AudioThemes: could not save the migrated setting", exc_info=True)
	return "mix"


def onUninstall():
	"""Remove what the add-on left in the user configuration folder.

	NVDA deletes only the add-on folder itself, so without this the themes
	folder, the typing sound packs, the pending conflict file and the
	[audiothemes] section of nvda.ini stayed behind for good.
	"""
	_removeTree(THEMES_DIR, "audio themes")
	_removeTree(TYPING_SOUNDS_DIR, "typing sound packs")
	try:
		if os.path.isfile(CONFLICT_PENDING_FILE):
			os.remove(CONFLICT_PENDING_FILE)
	except OSError:
		log.debug("AudioThemes: could not remove the pending conflict file", exc_info=True)
	_removeConfigSection()


def onInstall():
	# NVDA treats ANY exception raised here as a failed installation and
	# rolls the add-on back (addonHandler.installAddonBundle calls
	# completeRemove on failure). Migrating themes is best-effort, so every
	# filesystem operation is guarded and the conflict check always runs.
	try:
		old_paths = [
			os.path.join(globalVars.appArgs.configPath, "addons", "audiothemes", "globalPlugins", "audiothemes", "Themes"),
			os.path.join(globalVars.appArgs.configPath, "addons", "audio_themes_NG", "globalPlugins", "audiothemes", "Themes")
		]
		new_path = os.path.join(globalVars.appArgs.configPath, "audio-themes")

		if not os.path.exists(new_path):
			os.makedirs(new_path)

		for path in old_paths:
			if os.path.exists(path):
				try:
					theme_names = os.listdir(path)
				except OSError:
					continue
				for theme in theme_names:
					src_theme_path = os.path.join(path, theme)
					dest_theme_path = os.path.join(new_path, theme)
					try:
						if os.path.isdir(src_theme_path):
							if not os.path.exists(dest_theme_path):
								shutil.copytree(src_theme_path, dest_theme_path)
							else:
								for item in os.listdir(src_theme_path):
									# removed skip of .ogg
									s_item = os.path.join(src_theme_path, item)
									d_item = os.path.join(dest_theme_path, item)
									if os.path.isdir(s_item):
										if not os.path.exists(d_item):
											shutil.copytree(s_item, d_item)
									else:
										shutil.copy2(s_item, d_item)
					except (OSError, shutil.Error):
						# A single unreadable theme must not abort the migration.
						continue

		# Copy Default theme from addon to the new location.
		addon_themes_path = os.path.join(os.path.dirname(__file__), "globalPlugins", "audiothemes", "Themes")
		addon_default_theme_path = os.path.join(addon_themes_path, "Default")
		dest_default_theme_path = os.path.join(new_path, "Default")
		if os.path.exists(addon_default_theme_path):
			if not os.path.exists(dest_default_theme_path):
				try:
					shutil.copytree(addon_default_theme_path, dest_default_theme_path)
				except (OSError, shutil.Error):
					log.debug("AudioThemes: could not copy the Default theme", exc_info=True)

		# If the active theme in config doesn't exist, reset to Default
		active = config.conf.get("audiothemes", {}).get("active_theme", "Default")
		if active and not os.path.exists(os.path.join(new_path, active)):
			config.conf["audiothemes"]["active_theme"] = "Default"
	except Exception:
		log.debug("AudioThemes: install-time theme migration failed", exc_info=True)

	try:
		_migrateTypingSoundPacks()
	except Exception:
		log.debug("AudioThemes: typing sound pack migration failed", exc_info=True)

	try:
		_migrateTypingSoundSource()
	except Exception:
		log.debug("AudioThemes: typing sound source migration failed", exc_info=True)

	try:
		_checkConflictingAddons()
	except Exception:
		log.debug("AudioThemes: conflict check failed in installTasks", exc_info=True)
