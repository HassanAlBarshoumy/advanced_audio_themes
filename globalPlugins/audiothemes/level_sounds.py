# -*- coding: UTF-8 -*-
"""One arrow press, one sound: the level the cursor landed on.

A movement is one utterance: the block of speech NVDA builds for one arrow
press, one caret move, one focus change.  NVDA calls the control-field hook
once for every level the movement enters, from the outer wrapper inwards, so
one press into a list can offer the list and the item together.

The user's rule is one sound per press, so only one of them is played: the
innermost, the level the cursor landed on.  A link inside a list item is one
element with two roles, and the user hears the link - the same answer
NavigationSounds gives, where the focused object's own role is the only role
considered.

Wrappers (document, paragraph, section, pane, text frame, unknown) never win:
they are not elements the cursor stops on, so the next level out that is a real
element takes the sound.  If there is none, the press is silent.
"""

from __future__ import annotations

import itertools
import threading
import time
from typing import Any, Callable

from logHandler import log

#: One press, one sound.  The movement records what it enters, and the
#: innermost real element takes the sound; the rest are context.
MAX_LEVELS = 1

_serial = itertools.count(1)
_lock = threading.Lock()
_current: "Movement | None" = None

#: Two paths reach the player for one press: the speech levels collected here,
#: and the arrow-navigation dispatch, which has no movement of its own.  Both
#: sound the element the press landed on, so the element is claimed once per
#: press and whichever path arrives second stays silent.  The claim outlives
#: the movement by a moment, because the navigation dispatch usually arrives
#: just after the speech that the movement was built for.
_CLAIM_AFTER_CLOSE_S = 0.5
_last_press: "tuple[Any, float] | None" = None
_claim: "tuple[Any, Any] | None" = None


def element_key(role: Any, name: Any) -> tuple:
    """What makes two sounds the same element: its role and its name."""
    return (getattr(role, "value", role), name if isinstance(name, str) else "")


def press() -> Any:
    """The press a sound belongs to: the open movement, or the one just closed."""
    movement = _current
    if movement is not None:
        return movement.batch
    last = _last_press
    if last is None or (time.monotonic() - last[1]) > _CLAIM_AFTER_CLOSE_S:
        return None
    return last[0]


def claim(key: tuple) -> bool:
    """Take this press's one sound for one element.

    False means the same element already sounded in this press - from the other
    path, or from a duplicate call - and this one must stay silent.
    """
    global _claim
    owner = press()
    if owner is None:
        return True
    with _lock:
        taken = _claim
        if taken is not None and taken[0] == owner and taken[1] == key:
            return False
        _claim = (owner, key)
    return True


def reset() -> None:
    """Forget the open movement and the last claim (tests, and a reload)."""
    global _current, _last_press, _claim
    with _lock:
        _current = None
        _last_press = None
        _claim = None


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
        """Record a level the movement entered; the last one kept wins.

        Every level is recorded because the innermost is only known once the
        movement has finished building its speech.  Returns False only when the
        level is already recorded or the movement is over.
        """
        if self.closed or key in self.seen:
            return False
        self.seen.add(key)
        self.entries.append((key, play))
        return True

    # -- releasing ---------------------------------------------------------
    def release(self) -> list[Callable[[Any], None]]:
        """Close the movement and return the one sound it kept: the innermost."""
        self.closed = True
        if not self.entries:
            return []
        return [self.entries[-1][1]]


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
    global _last_press
    with _lock:
        _last_press = (movement.batch, time.monotonic())
    for play in movement.release():
        try:
            play(movement.batch)
        except Exception:
            log.debug("AudioThemes: a level sound could not be played", exc_info=True)
