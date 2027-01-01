# -*- coding: UTF-8 -*-
"""Measure what this add-on costs NVDA's main thread, and report it.

The user reported a dialog whose keys stopped arriving after the first Tab.
Nothing in the add-on swallowed a key (the hook passes NVDA's own verdict
through), so the remaining explanation is a main thread that is busy: a modal
dialog cannot take a keystroke while the thread that dispatches keys is inside
something else.  This module exists to say, with numbers, who was inside it.

Two measurements, both cheap:

* ``measure()`` wraps a named operation.  Anything at or over ``SLOW_MS`` is
  recorded and logged, and every operation keeps a count, a maximum and its
  last duration so the report shows the cost even when it is small.
* a heartbeat timer on the main loop.  A ``wx.Timer`` that fires every
  ``HEARTBEAT_MS`` can only be late if the thread was busy; the lateness is the
  stall, and the operation being measured at the time names it.

Nothing here may raise into the add-on, and nothing here may run on the hook
thread: a low-level keyboard hook that does work gets dropped by Windows.
"""

import os
import time
from collections import deque
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from logHandler import log

#: An operation at or over this many milliseconds is a stall worth reporting.
SLOW_MS = 50.0

#: How often the main-loop heartbeat fires.
HEARTBEAT_MS = 200

#: How many slow operations and stalls to keep for the report.
KEEP = 25

#: How many lines of NVDA's own log to copy into the report.
LOG_TAIL_LINES = 200

#: How many key events the optional key trace keeps.
KEY_TRACE_LIMIT = 200

#: How long the key trace runs before it stops itself, in seconds.
KEY_TRACE_SECONDS = 300

_slow: deque = deque(maxlen=KEEP)
_stalls: deque = deque(maxlen=KEEP)
_stats: dict[str, dict[str, float]] = {}
_phases: list[dict[str, Any]] = []
_current: list[Any] = [None]
_last_beat: list[Any] = [None]
_timer: list[Any] = [None]
_notes: dict[str, Any] = {}
# The key trace: off until the user starts it, and a ring of plain tuples so
# the keyboard hook only ever appends.
_key_trace: deque = deque(maxlen=KEY_TRACE_LIMIT)
_key_trace_active: list[bool] = [False]
_key_trace_until: list[float] = [0.0]
_key_trace_started_at: list[float] = [0.0]
_last_window: list[Any] = [None, None]
_last_finished: list[Any] = [None, None]
_winuser = [None]


def now_ms():
    """A monotonic clock in milliseconds, the one every measurement uses."""
    return time.monotonic() * 1000.0


def _wall():
    try:
        return datetime.now().strftime("%H:%M:%S")
    except Exception:
        log.debug("AudioThemes: could not read the clock", exc_info=True)
        return "?"


def record(name, elapsed_ms, warn=True):
    """Remember one measured operation, and log it when it is slow."""
    try:
        elapsed_ms = float(elapsed_ms)
    except Exception:
        return None
    entry = _stats.get(name)
    if entry is None:
        entry = _stats[name] = {"count": 0, "max": 0.0, "last": 0.0}
    entry["count"] += 1
    _last_finished[0] = name
    _last_finished[1] = elapsed_ms
    entry["last"] = elapsed_ms
    if elapsed_ms > entry["max"]:
        entry["max"] = elapsed_ms
    if elapsed_ms >= SLOW_MS:
        _slow.appendleft({"name": name, "ms": elapsed_ms, "at": _wall()})
        if warn:
            try:
                log.info(
                    "AUDIO_THEMES: slow main-thread operation: %s took %.0f ms"
                    % (name, elapsed_ms)
                )
            except Exception:
                log.debug("AudioThemes: could not log a slow operation", exc_info=True)
    return elapsed_ms


@contextmanager
def measure(name, warn=True):
    """Time the block, and name it while it runs so a stall can be attributed."""
    start = now_ms()
    previous = _current[0]
    _current[0] = name
    try:
        yield
    finally:
        elapsed = now_ms() - start
        _current[0] = previous
        record(name, elapsed, warn=warn)


def phase(name, elapsed_ms):
    """Record a startup phase: always kept, slow or not, because the sum is the cost."""
    try:
        elapsed_ms = float(elapsed_ms)
    except Exception:
        return None
    _phases.append({"name": name, "ms": elapsed_ms})
    return elapsed_ms


def _foreground_handle():
    """The foreground window, cheaply: one Win32 call, no COM, no text."""
    module = _winuser[0]
    if module is None:
        return None
    try:
        return int(module.getForegroundWindow())
    except Exception:
        return None


def start_key_trace(seconds=None):
    """Start recording key presses.  Off unless the user asks for it."""
    try:
        if _winuser[0] is None:
            import winUser as _wu

            _winuser[0] = _wu
    except Exception:
        log.debug("AudioThemes: winUser is not available for the key trace", exc_info=True)
        _winuser[0] = None
    length = KEY_TRACE_SECONDS if seconds is None else float(seconds)
    now = now_ms()
    _key_trace.clear()
    _key_trace_started_at[0] = now
    _key_trace_until[0] = now + (length * 1000.0)
    _key_trace_active[0] = True
    return True


def stop_key_trace():
    """Stop recording, keeping what was recorded for the report."""
    _key_trace_active[0] = False
    _key_trace_until[0] = 0.0
    return True


def key_trace_active():
    """Whether a key press should be recorded.  One comparison on the hot path."""
    if not _key_trace_active[0]:
        return False
    if now_ms() > _key_trace_until[0]:
        # It stops itself: a trace left running would keep recording every key
        # the user types, which is exactly what this must never do.
        _key_trace_active[0] = False
        return False
    return True


def record_key(vk_code, verdict, called_original, window=None):
    """Record one key press.  Cheap on purpose: this runs inside the hook."""
    if not key_trace_active():
        return None
    try:
        handle = window if window is not None else _foreground_handle()
        title = None
        if handle is not None:
            if _last_window[0] == handle:
                # Same window as the last key: no lookup at all.
                title = _last_window[1]
            else:
                title = _window_title(handle)
                _last_window[0] = handle
                _last_window[1] = title
        _key_trace.append(
            (
                now_ms(),
                int(vk_code) if vk_code is not None else -1,
                bool(verdict),
                bool(called_original),
                handle,
                title,
            )
        )
    except Exception:
        return None
    return True


def key_trace_entries():
    """What was recorded, oldest first."""
    return list(_key_trace)


def _window_title(handle):
    module = _winuser[0]
    if module is None or handle is None:
        return "?"
    try:
        return module.getWindowText(handle) or "?"
    except Exception:
        return "?"


def note(key, value):
    """Remember a fact about this run that the report should carry."""
    _notes[str(key)] = value


def current_operation():
    return _current[0]


def record_stall(late_ms, during=None):
    """Record a main-loop beat that arrived late: that is the thread being busy."""
    try:
        late_ms = float(late_ms)
    except Exception:
        return None
    _stalls.appendleft(
        {
            "ms": late_ms,
            "during": during or "unknown",
            "last": _last_finished[0],
            "last_ms": _last_finished[1],
            "at": _wall(),
        }
    )
    try:
        log.info(
            "AUDIO_THEMES: main loop stalled for %.0f ms (during %s)"
            % (late_ms, during or "unknown")
        )
    except Exception:
        log.debug("AudioThemes: could not log a stall", exc_info=True)
    return late_ms


def heartbeat_tick(now=None):
    """One beat of the main loop.  A late beat is a stall on the main thread."""
    moment = now_ms() if now is None else float(now)
    last = _last_beat[0]
    _last_beat[0] = moment
    if last is None:
        return None
    late = moment - last - HEARTBEAT_MS
    if late >= SLOW_MS:
        return record_stall(late, _current[0])
    return late


def start_heartbeat(interval_ms=None):
    """Start the main-loop heartbeat.  Best effort: never raises."""
    if _timer[0] is not None:
        return _timer[0]
    interval = HEARTBEAT_MS if interval_ms is None else int(interval_ms)
    try:
        import wx

        timer = wx.Timer()
        timer.Bind(wx.EVT_TIMER, lambda event: heartbeat_tick())
        timer.Start(interval)
        _timer[0] = timer
    except Exception:
        log.debug("AudioThemes: could not start the main-loop heartbeat", exc_info=True)
        _timer[0] = None
    return _timer[0]


def stop_heartbeat():
    """Stop the heartbeat and forget the last beat, so a restart starts clean."""
    timer = _timer[0]
    if timer is not None:
        try:
            timer.Stop()
        except Exception:
            log.debug("AudioThemes: could not stop the main-loop heartbeat", exc_info=True)
    _timer[0] = None
    _last_beat[0] = None


def reset():
    """Drop everything measured so far.  Used by the tests."""
    _slow.clear()
    _stalls.clear()
    _stats.clear()
    del _phases[:]
    _notes.clear()
    _current[0] = None
    _last_beat[0] = None
    _key_trace.clear()
    _last_window[0] = None
    _last_window[1] = None
    _last_finished[0] = None
    _last_finished[1] = None
    _key_trace_active[0] = False
    _key_trace_until[0] = 0.0


def _log_tail(lines=LOG_TAIL_LINES):
    """The last few lines of NVDA's own log, or an explanation of why not."""
    path = None
    try:
        import logHandler

        handle = getattr(logHandler, "logFile", None)
        path = getattr(handle, "name", None)
    except Exception:
        log.debug("AudioThemes: could not read the NVDA log handle", exc_info=True)
        path = None
    if not path:
        try:
            import globalVars

            path = getattr(globalVars.appArgs, "logFileName", None)
        except Exception:
            log.debug("AudioThemes: could not read the NVDA log path", exc_info=True)
            path = None
    if not path:
        return "NVDA log: not available (no log file is open)"
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as handle:
            if size > 262144:
                handle.seek(size - 262144)
            raw = handle.read()
        text = raw.decode("utf-8", "replace")
    except Exception as error:
        return "NVDA log: could not be read (%s)" % error
    tail = text.splitlines()[-lines:]
    return "\n".join(tail)


def _trace_clock(moment, started):
    try:
        offset = max(0.0, (moment - started) / 1000.0)
        return "+%07.3f" % offset
    except Exception:
        return "?"


def _version():
    try:
        import addonHandler

        return str(addonHandler.getCodeAddon().manifest.get("version", "?"))
    except Exception:
        log.debug("AudioThemes: could not read the add-on version", exc_info=True)
        return "?"


def _environment():
    parts = []
    try:
        import versionInfo

        parts.append("NVDA %s" % getattr(versionInfo, "version", "?"))
    except Exception:
        log.debug("AudioThemes: could not read the NVDA version", exc_info=True)
    try:
        import sys

        parts.append("Python %s" % sys.version.split()[0])
    except Exception:
        log.debug("AudioThemes: could not read the Python version", exc_info=True)
    try:
        import platform

        parts.append(platform.platform())
    except Exception:
        log.debug("AudioThemes: could not read the platform", exc_info=True)
    return " | ".join(parts) or "environment unknown"


def build_report(extra=None, log_lines=LOG_TAIL_LINES):
    """The whole report as text: what was slow, what stalled, and the log tail."""
    lines = []
    lines.append("Advanced Audio Themes %s - diagnostic report" % _version())
    lines.append("Generated: %s" % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    lines.append("Environment: %s" % _environment())
    if extra:
        for key in sorted(extra):
            lines.append("%s: %s" % (key, extra[key]))
    for key in sorted(_notes):
        lines.append("%s: %s" % (key, _notes[key]))
    lines.append("")
    lines.append("Startup phases (ms):")
    if _phases:
        for entry in _phases:
            lines.append("  %8.0f  %s" % (entry["ms"], entry["name"]))
    else:
        lines.append("  (none recorded)")
    lines.append("")
    lines.append("Measured operations (count / max ms / last ms):")
    if _stats:
        ordered = sorted(_stats.items(), key=lambda item: -item[1]["max"])
        for name, entry in ordered:
            lines.append(
                "  %6d / %8.0f / %8.0f  %s"
                % (entry["count"], entry["max"], entry["last"], name)
            )
    else:
        lines.append("  (none recorded)")
    lines.append("")
    lines.append("Slow main-thread operations (>= %.0f ms), newest first:" % SLOW_MS)
    if _slow:
        for entry in _slow:
            lines.append("  %s  %8.0f ms  %s" % (entry["at"], entry["ms"], entry["name"]))
    else:
        lines.append("  (none)")
    lines.append("")
    lines.append("Main-loop stalls (>= %.0f ms late on a %d ms beat), newest first:" % (SLOW_MS, HEARTBEAT_MS))
    if _stalls:
        for entry in _stalls:
            lines.append(
                "  %s  %8.0f ms late  during %s  (last finished: %s%s)"
                % (
                    entry["at"],
                    entry["ms"],
                    entry["during"],
                    entry.get("last") or "nothing measured",
                    ", %.0f ms" % entry["last_ms"]
                    if entry.get("last_ms") is not None
                    else "",
                )
            )
    else:
        lines.append("  (none)")
    trace = key_trace_entries()
    if trace:
        lines.append("")
        lines.append("Key trace (last %d):" % KEY_TRACE_LIMIT)
        lines.append("  time        vk   verdict  original  window")
        started = _key_trace_started_at[0]
        titles = {}
        for moment, vk_code, verdict, called_original, window, stored_title in trace:
            title = stored_title
            if title is None:
                key = window if window is not None else -1
                if key not in titles:
                    titles[key] = _window_title(window)
                title = titles[key]
            lines.append(
                "  %s  %4d  %-7s  %-8s  %s"
                % (
                    _trace_clock(moment, started),
                    vk_code,
                    "pass" if verdict else "BLOCK",
                    "yes" if called_original else "no",
                    title,
                )
            )
    lines.append("")
    lines.append("NVDA log tail (last %d lines):" % log_lines)
    lines.append(_log_tail(log_lines))
    return "\n".join(lines)
