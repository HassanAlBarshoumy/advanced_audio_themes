# -*- coding: utf-8 -*-
"""NVDA's own constants, copied from its source.

The harness used to write these by hand. Four of them were numbers where NVDA
uses strings, so a test that read "which text position did the code ask for"
was reading a value NVDA never uses.

Source: nvaccess/nvda, source/textInfos/__init__.py
    POSITION_FIRST = "first"
    POSITION_LAST = "last"
    POSITION_CARET = "caret"
    POSITION_SELECTION = "selection"
"""

#: The pitch every indent tone is derived from. NVDA's value, not a round
#: number: source/speech/speech.py in nvaccess/nvda has
#:     IDT_BASE_FREQUENCY = 220  # One octave below middle A.
#: The harness had 440, so every beep frequency a test checked was an octave
#: off from what NVDA actually plays.
IDT_BASE_FREQUENCY = 220

#: NVDA's text units, from source/textInfos/__init__.py. The harness wrote
#: them by hand, which was right by luck; ``UNIT_ALL`` was not an NVDA name at
#: all and nothing read it, so it is gone.
UNITS = {
    "UNIT_CHARACTER": "character",
    "UNIT_WORD": "word",
    "UNIT_LINE": "line",
    "UNIT_SENTENCE": "sentence",
    "UNIT_PARAGRAPH": "paragraph",
}

POSITIONS = {
    "POSITION_FIRST": "first",
    "POSITION_LAST": "last",
    "POSITION_CARET": "caret",
    "POSITION_SELECTION": "selection",
}
