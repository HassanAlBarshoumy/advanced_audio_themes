# -*- coding: UTF-8 -*-
"""One arrow press, one sound: the outermost level the movement entered.

A movement is one utterance: the block of speech NVDA builds for one arrow
press, one caret move, one focus change.  NVDA calls the control-field hook
once for every level the movement enters, from the outer wrapper inwards, so
one press into a list can offer the list and the item together.

The user's rule is one sound per press, so only the first of them is played -
the outer one, the one that says where you have arrived.  The levels inside it
are not lost: they are entered by the next press, which is why the sequence
list, then item, then link comes out over three presses instead of one.  A
second sound in the same press is refused here.
"""

from __future__ import annotations

import itertools
import threading
import time
from typing import Any, Callable

from logHandler import log

#: One press, one sound.  A movement that enters three levels still speaks
#: once: the outer level is the one the press arrived at, and the levels inside
#: it belong to the presses that follow.
MAX_LEVELS = 1

_serial = itertools.count(1)
_lock = threading.Lock()
_current: "Movement | None" = None


class Movement:
    """One utterance's worth of level sounds."""

    def __init__(self) -> None:
        self.batch = "lvl%d" % next(_serial)
        self.started = time.monotonic()
        self.entries: list[tuple[Any, Callable[[Any], None]]] = []
        self.seen: set[Any] = set()
        self.closed = False

    # -- collecting --------------------------------------------------------
    def add(self, key: Any, play: Callable[[Any], None]) -> bool:
        """Record the sound of this movement. Returns False for a second one.

        The first level accepted in a movement is the sound of that press; the
        inner levels it also entered are refused, because a second sound in the
        same press is what the user does not want.
        """
        if self.closed or key in self.seen or len(self.entries) >= MAX_LEVELS:
            return False
        self.seen.add(key)
        self.entries.append((key, play))
        return True

    # -- releasing ---------------------------------------------------------
    def release(self) -> list[Callable[[Any], None]]:
        """Close the movement and return the one sound it kept."""
        self.closed = True
        return [play for _key, play in self.entries[:MAX_LEVELS]]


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


def add(key: Any, play: Callable[[Any], None]) -> bool:
    """Record a level sound in the open movement.

    Outside a movement the sound is not recorded: the caller plays it the way
    it always did, so a hook that runs without a speech frame (a test, another
    add-on calling it) keeps working.
    """
    movement = _current
    if movement is None:
        return False
    return movement.add(key, play)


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
