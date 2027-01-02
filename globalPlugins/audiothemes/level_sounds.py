# -*- coding: UTF-8 -*-
"""The sounds of one document movement, played in order, each to its end.

A movement is one utterance: the block of speech NVDA builds for one arrow
press, one caret move, one focus change.  NVDA calls the control-field hook
once for every field the movement enters, from the outermost wrapper inwards,
so a movement that steps into a list announces the list, then the list item,
then the link inside it.

Those sounds are collected here and released together when the utterance is
finished, all under one batch id, so the player queues them instead of playing
one over the other.  Nothing waits on a timer: the frame that builds the
speech knows exactly where the movement ends.

The cap is on the movement, not on one request: at most ``MAX_LEVELS`` sounds
or ``MAX_MILLISECONDS`` of sound, whichever comes first, keeping the innermost
(the one the cursor actually landed on) when the list is longer.
"""

from __future__ import annotations

import itertools
import threading
import time
from typing import Any, Callable

from logHandler import log

#: A movement is a handful of levels: a table cell inside a row inside a
#: table, or a link inside a list item inside a list.
MAX_LEVELS = 6

#: The theme's own sounds are short (the bundled theme's mean is 0.32 s), so
#: six of them can pass half a second.  Past that the movement stops being a
#: cue and becomes a delay.
MAX_MILLISECONDS = 500.0

#: What one level sound is assumed to last when the movement's budget is
#: counted.  The real length is only known once the player has decoded the
#: sound, which is far too late to decide whether to keep it; 0.2 s is the
#: length of the level sounds in the bundled theme (list 0.135, link 0.111,
#: button 0.097, statictext 0.147, tablecell 0.128, heading 0.210).
ASSUMED_SECONDS = 0.2

_serial = itertools.count(1)
_lock = threading.Lock()
_current: "Movement | None" = None


class Movement:
    """One utterance's worth of level sounds."""

    def __init__(self) -> None:
        self.batch = "lvl%d" % next(_serial)
        self.started = time.monotonic()
        self.entries: list[tuple[Any, Callable[[Any], None], float]] = []
        self.seen: set[Any] = set()
        self.closed = False

    # -- collecting --------------------------------------------------------
    def add(self, key: Any, duration: float, play: Callable[[Any], None]) -> bool:
        """Record one level sound. Returns False when it is a repeat.

        A sound beyond the cap is still recorded: the innermost level is the
        one the cursor landed on, so the trim happens when the movement is
        released, not when the sound arrives.
        """
        if self.closed or key in self.seen:
            return False
        self.seen.add(key)
        self.entries.append((key, play, max(0.0, float(duration or 0.0))))
        return True

    # -- releasing ---------------------------------------------------------
    def release(self) -> list[Callable[[Any], None]]:
        """Close the movement and return the sounds to play, in order.

        The innermost sounds are kept when the cap is exceeded: they are what
        the cursor landed on, and the outer wrappers are the context.
        """
        self.closed = True
        entries = self.entries
        if len(entries) > MAX_LEVELS:
            entries = entries[-MAX_LEVELS:]
        kept: list[tuple[Any, Callable[[Any], None], float]] = []
        total = 0.0
        for entry in reversed(entries):
            total += entry[2]
            if kept and total > (MAX_MILLISECONDS / 1000.0):
                break
            kept.append(entry)
        kept.reverse()
        return [play for _key, play, _duration in kept]


def begin() -> Movement:
    """Open the movement for the utterance that is starting now.

    A movement left open by an utterance that never finished is released
    first, so its sounds are heard rather than dropped.
    """
    global _current
    with _lock:
        previous = _current
        movement = Movement()
        _current = movement
    if previous is not None and not previous.closed:
        close(previous)
    return movement


def current() -> "Movement | None":
    """The movement collecting sounds right now, if any."""
    return _current


def add(key: Any, duration: float, play: Callable[[Any], None]) -> bool:
    """Record a level sound in the open movement.

    Outside a movement the sound is not recorded: the caller plays it the way
    it always did, so a hook that runs without a speech frame (a test, another
    add-on calling it) keeps working.
    """
    movement = _current
    if movement is None:
        return False
    return movement.add(key, duration, play)


def close(movement: "Movement | None" = None) -> None:
    """Close the movement and play what it collected, in order."""
    global _current
    movement = movement or _current
    if movement is None:
        return
    with _lock:
        if _current is movement:
            _current = None
    for play in movement.release():
        try:
            play(movement.batch)
        except Exception:
            log.debug("AudioThemes: a level sound could not be played", exc_info=True)
