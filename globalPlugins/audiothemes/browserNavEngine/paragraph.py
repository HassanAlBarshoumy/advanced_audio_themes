#A part of the BrowserNav addon for NVDA
#Copyright (C) 2017-2022 Tony Malykh
#This file is covered by the GNU General Public License.
#See the file LICENSE  for more details.

from __future__ import annotations

import baseObject
import re
import textInfos
import controlTypes
import api
from typing import Any, Iterator

# This module installs the add-on's own catalogue: ``initTranslation`` puts the
# translation function in ``builtins``, where every add-on that calls it later
# replaces that one name for the whole process.  A module that only reads ``_``
# gets whichever add-on installed it last, and its strings come out in English.
import addonHandler
import logging

try:
	addonHandler.initTranslation()
except AttributeError:
	logging.getLogger(__name__).debug("AudioThemes: swallowed AttributeError in paragraph.py")


class ScriptError(RuntimeError):
    pass


class NotFoundError(ScriptError):
    pass

def textInfoRange(info1: Any, info2: Any) -> Any:
    if isinstance(info1, Paragraph):
        info1 = info1.textInfo
    if isinstance(info2, Paragraph):
        info2 = info2.textInfo
    result = info1.copy()
    result.setEndPoint(info2, which='endToEnd')
    return result

def pump() -> None:
    api.processPendingEvents()


def retry(func: Any, count: int = 5, delay: int = 200) -> Iterator[int]:
    i = 0
    lastError = None
    while True:
        i += 1
        try:
            func()
            return
        except ScriptError as e:
            lastError = e
        if i >= count:
            if lastError is not None:
                raise lastError
            else:
                return
        yield delay

def getFocusTextInfo() -> Any:
    focus  = api.getFocusObject()
    if focus is None or focus.treeInterceptor is None:
        raise ScriptError("Failed to find focused object; please retry.")
    return focus.treeInterceptor.makeTextInfo(textInfos.POSITION_SELECTION)

def getFocusParagraph() -> Paragraph:
    return Paragraph(getFocusTextInfo())

class Paragraph(baseObject.AutoPropertyObject):
    def __init__(self, textInfo: Any, _normalize: bool = True, _end: Any = None) -> None:
        info = textInfo.copy()
        if _normalize:
            info.collapse()
            info.expand(textInfos.UNIT_PARAGRAPH)
        self.textInfo = info
        # _end can be True, False, or None
        self._end = _end
        
    def move(self, offset: int, errorMsg: str | None = None) -> Paragraph:
        info = self.textInfo.copy()
        if self._end is False:
            # Special handling if we're at home position
            # offset must be positive, and to get to the first paragraph we don't have to move anywhere, so adjusting offset
            if offset < 0:
                raise NotFoundError()
            elif offset > 0:
                offset -= 1
        result = info.move(textInfos.UNIT_PARAGRAPH, offset)
        if result != offset:
            raise NotFoundError(errorMsg)
        return Paragraph(info)

    def _get_next(self) -> Paragraph:
        return self.move(1, errorMsg=_("Next paragraph not found: current position is at the end of the document."))

    def _get_previous(self) -> Paragraph:
        return self.move(-1, errorMsg=_("Previous paragraph not found: current position is at the beginning of the document."))

    def _get_textInfo(self) -> Any:
        return self.textInfo.copy()

    def _get_text(self) -> str:
        return self.textInfo.text

    def _get_textWithFields(self) -> Any:
        return self.textInfo.getTextWithFields()

    def _get_attributes(self) -> dict[Any, list[Any]]:
        from . import quickJump
        result: dict[Any, list[Any]] = {}
        for attr in quickJump.extractAttributesSet(self.textInfo):
            try:
                l = result[attr.attribute]
            except KeyError:
                l = []
                result[attr.attribute] = l
            l.append(attr.value)
        return result

    def _get_roles(self) -> list[Any]:
        from . import quickJump
        return self.attributes.get(quickJump.ParagraphAttribute.ROLE, [])

    def get_headingLevel(self) -> int | None:
        from . import quickJump
        try:
            return max([
                attr.value
                for attr in self.attributes
                if attr.attribute == quickJump.ParagraphAttribute.HEADING
            ])
        except ValueError:
            return None

    def _homeOrEnd(self, end: bool = False) -> Paragraph:
        info = self.textInfo.copy()
        info.expand(textInfos.UNIT_STORY)
        info.collapse(end)
        return Paragraph(info, _normalize=False, _end=end)

    def _get_home(self) -> Paragraph:
        return self._homeOrEnd(end=False)

    def _get_end(self) -> Paragraph:
        return self._homeOrEnd(end=True)

    def find(self, text: str, caseSensitive: bool = False, reverse: bool = False) -> Any:
        info = self.textInfo.copy()
        info.collapse(end=not reverse)
        if info.find(text, caseSensitive=caseSensitive, reverse=reverse):
            info.move(textInfos.UNIT_CHARACTER, len(text), endPoint='end')
            return info
        else:
            raise NotFoundError(
                _("Plain text not found: tried to search for '{text}' {direction}.").format(
                    text=text,
                    direction=_("backward") if reverse else _("forward")
                )
            )
            
    def findRegexp(self, regexp: str | re.Pattern[str], caseSensitive: bool = False, reverse: bool = False) -> Paragraph:
        if isinstance(regexp, str):
            regexp = re.compile(regexp, flags=0 if caseSensitive else re.IGNORECASE)
        direction = -1 if reverse else 1
        p = self
        while True:
            try:
                p = p.move(direction)
            except NotFoundError:
                raise NotFoundError(
                    _("Regexp text not found: tried to search for '{text}' {direction}.").format(
                        text=regexp,
                        direction=_("backward") if reverse else _("forward")
                    )
                ) from None
            if regexp.search(p.text) is not None:
                return p
            
    def quickNavGenerator(self, itemType: str, reverse: bool = False) -> Any:
        info = self.textInfo.copy()
        info.collapse(end=not reverse)
        vBuf = info.obj
        direction = "previous" if reverse else "next"
        iterFactory = vBuf._iterNodesByType(itemType,direction=direction,pos=info)
        return iterFactory

    def findQuickNav(self, itemType: str, reverse: bool = False) -> Any:
        gen = self.quickNavGenerator(itemType, reverse)
        try:
            return next(gen)
        except StopIteration:
            raise NotFoundError(
                _("QuickNav item not found: tried to search for '{text}' {direction}.").format(
                    text=itemType,
                    direction=_("backward") if reverse else _("forward")
                )
            ) from None
            
    def _get_previousHeading(self) -> Any:
        return self.findQuickNav(itemType="heading", reverse=True)
    def _get_nextHeading(self) -> Any:
        return self.findQuickNav(itemType="heading", reverse=False)
    def _get_previousHeading1(self) -> Any:
        return self.findQuickNav(itemType="heading1", reverse=True)
    def _get_nextHeading1(self) -> Any:
        return self.findQuickNav(itemType="heading1", reverse=False)
    def _get_previousHeading2(self) -> Any:
        return self.findQuickNav(itemType="heading2", reverse=True)
    def _get_nextHeading2(self) -> Any:
        return self.findQuickNav(itemType="heading2", reverse=False)
    def _get_previousHeading3(self) -> Any:
        return self.findQuickNav(itemType="heading3", reverse=True)
    def _get_nextHeading3(self) -> Any:
        return self.findQuickNav(itemType="heading3", reverse=False)
    def _get_previousHeading4(self) -> Any:
        return self.findQuickNav(itemType="heading4", reverse=True)
    def _get_nextHeading4(self) -> Any:
        return self.findQuickNav(itemType="heading4", reverse=False)
    def _get_previousHeading5(self) -> Any:
        return self.findQuickNav(itemType="heading5", reverse=True)
    def _get_nextHeading5(self) -> Any:
        return self.findQuickNav(itemType="heading5", reverse=False)
    def _get_previousHeading6(self) -> Any:
        return self.findQuickNav(itemType="heading6", reverse=True)
    def _get_nextHeading6(self) -> Any:
        return self.findQuickNav(itemType="heading6", reverse=False)
    def _get_previousTable(self) -> Any:
        return self.findQuickNav(itemType="table", reverse=True)
    def _get_nextTable(self) -> Any:
        return self.findQuickNav(itemType="table", reverse=False)
    def _get_previousLink(self) -> Any:
        return self.findQuickNav(itemType="link", reverse=True)
    def _get_nextLink(self) -> Any:
        return self.findQuickNav(itemType="link", reverse=False)
    def _get_previousVisitedLink(self) -> Any:
        return self.findQuickNav(itemType="visitedLink", reverse=True)
    def _get_nextVisitedLink(self) -> Any:
        return self.findQuickNav(itemType="visitedLink", reverse=False)
    def _get_previousUnvisitedLink(self) -> Any:
        return self.findQuickNav(itemType="unvisitedLink", reverse=True)
    def _get_nextUnvisitedLink(self) -> Any:
        return self.findQuickNav(itemType="unvisitedLink", reverse=False)
    def _get_previousFormField(self) -> Any:
        return self.findQuickNav(itemType="formField", reverse=True)
    def _get_nextFormField(self) -> Any:
        return self.findQuickNav(itemType="formField", reverse=False)
    def _get_previousList(self) -> Any:
        return self.findQuickNav(itemType="list", reverse=True)
    def _get_nextList(self) -> Any:
        return self.findQuickNav(itemType="list", reverse=False)
    def _get_previousListItem(self) -> Any:
        return self.findQuickNav(itemType="listItem", reverse=True)
    def _get_nextListItem(self) -> Any:
        return self.findQuickNav(itemType="listItem", reverse=False)
    def _get_previousButton(self) -> Any:
        return self.findQuickNav(itemType="button", reverse=True)
    def _get_nextButton(self) -> Any:
        return self.findQuickNav(itemType="button", reverse=False)
    def _get_previousEdit(self) -> Any:
        return self.findQuickNav(itemType="edit", reverse=True)
    def _get_nextEdit(self) -> Any:
        return self.findQuickNav(itemType="edit", reverse=False)
    def _get_previousFrame(self) -> Any:
        return self.findQuickNav(itemType="frame", reverse=True)
    def _get_nextFrame(self) -> Any:
        return self.findQuickNav(itemType="frame", reverse=False)
    def _get_previousSeparator(self) -> Any:
        return self.findQuickNav(itemType="separator", reverse=True)
    def _get_nextSeparator(self) -> Any:
        return self.findQuickNav(itemType="separator", reverse=False)
    def _get_previousRadioButton(self) -> Any:
        return self.findQuickNav(itemType="radioButton", reverse=True)
    def _get_nextRadioButton(self) -> Any:
        return self.findQuickNav(itemType="radioButton", reverse=False)
    def _get_previousComboBox(self) -> Any:
        return self.findQuickNav(itemType="comboBox", reverse=True)
    def _get_nextComboBox(self) -> Any:
        return self.findQuickNav(itemType="comboBox", reverse=False)
    def _get_previousCheckBox(self) -> Any:
        return self.findQuickNav(itemType="checkBox", reverse=True)
    def _get_nextCheckBox(self) -> Any:
        return self.findQuickNav(itemType="checkBox", reverse=False)
    def _get_previousGraphic(self) -> Any:
        return self.findQuickNav(itemType="graphic", reverse=True)
    def _get_nextGraphic(self) -> Any:
        return self.findQuickNav(itemType="graphic", reverse=False)
    def _get_previousBlockQuote(self) -> Any:
        return self.findQuickNav(itemType="blockQuote", reverse=True)
    def _get_nextBlockQuote(self) -> Any:
        return self.findQuickNav(itemType="blockQuote", reverse=False)
    def _get_previousLandmark(self) -> Any:
        return self.findQuickNav(itemType="landmark", reverse=True)
    def _get_nextLandmark(self) -> Any:
        return self.findQuickNav(itemType="landmark", reverse=False)
    def _get_previousEmbeddedObject(self) -> Any:
        return self.findQuickNav(itemType="embeddedObject", reverse=True)
    def _get_nextEmbeddedObject(self) -> Any:
        return self.findQuickNav(itemType="embeddedObject", reverse=False)
    def _get_previousAnnotation(self) -> Any:
        return self.findQuickNav(itemType="annotation", reverse=True)
    def _get_nextAnnotation(self) -> Any:
        return self.findQuickNav(itemType="annotation", reverse=False)
    def _get_previousError(self) -> Any:
        return self.findQuickNav(itemType="error", reverse=True)
    def _get_nextError(self) -> Any:
        return self.findQuickNav(itemType="error", reverse=False)
    def _get_previousArticle(self) -> Any:
        return self.findQuickNav(itemType="article", reverse=True)
    def _get_nextArticle(self) -> Any:
        return self.findQuickNav(itemType="article", reverse=False)
    def _get_previousGrouping(self) -> Any:
        return self.findQuickNav(itemType="grouping", reverse=True)
    def _get_nextGrouping(self) -> Any:
        return self.findQuickNav(itemType="grouping", reverse=False)
        
    def _get_document(self) -> Any:
        obj = self.textInfo.NVDAObjectAtStart
        Role = controlTypes.Role
        documentRoles = {Role.DOCUMENT, Role.DIALOG}
        while obj is not None:
            if obj.role in documentRoles:
                return obj
            obj = obj.parent
        raise ScriptError("Unable to find document object among parent objects.")
        
        
