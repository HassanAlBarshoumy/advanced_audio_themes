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

POSITIONS = {
    "POSITION_FIRST": "first",
    "POSITION_LAST": "last",
    "POSITION_CARET": "caret",
    "POSITION_SELECTION": "selection",
}
