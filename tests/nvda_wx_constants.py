# -*- coding: UTF-8 -*-
"""The wx names the add-on reads, checked against wxWidgets' headers.

The harness used to invent an integer for any ALL_CAPS attribute it was
asked for, so a misspelt style constant was a working constant with a
made-up value, and a constant wx does not have could never fail a test.

Every name here appears in the wxWidgets headers: defs.h, sizer.h, event.h,
listbase.h, dialog.h, textctrl.h, filedlg.h, dirctrl.h, dirdlg.h, msgdlg.h,
progdlg.h, progressdlg.h, gauge.h, radiobox.h, listctrl.h, checklst.h,
notebook.h, stattext.h, button.h, slider.h, spinctrl.h, choice.h,
combobox.h, panel.h, frame.h, window.h, timer.h, checkbcmn.h, access.h.
wxPython drops the wx prefix from #define wxNAME and takes events from
wxEVT_NAME, and key codes keep their WXK_ name.

A #define that is a plain number contributes its real value. The rest are
expressions over other macros (or declared events), and the harness gives
each a number of its own: distinct and stable, which is all a bit test
needs. A name that is not in this table does not exist, and reading it
raises the way wx does.
"""

# name: value
CONSTANTS = {
    "ACC_NOT_IMPLEMENTED":             32769,
    "ACC_OK":                          32770,
    "ALIGN_CENTER":                    32771,
    "ALIGN_CENTER_VERTICAL":           32772,
    "ALIGN_RIGHT":                     32773,
    "ALL":                             32774,
    "BORDER_SIMPLE":                   32775,
    "BOTTOM":                          32776,
    "CANCEL":                          16,
    "CENTER":                          32777,
    "DD_DEFAULT_STYLE":                32778,
    "DEFAULT_DIALOG_STYLE":            32779,
    "EVT_BUTTON":                      32780,
    "EVT_CHAR":                        32781,
    "EVT_CHAR_HOOK":                   32782,
    "EVT_CHECKBOX":                    32783,
    "EVT_CHOICE":                      32784,
    "EVT_CLOSE":                       32785,
    "EVT_LISTBOX":                     32786,
    "EVT_LIST_ITEM_ACTIVATED":         32787,
    "EVT_LIST_ITEM_FOCUSED":           32788,
    "EVT_LIST_ITEM_SELECTED":          32789,
    "EVT_MENU":                        32790,
    "EVT_MENU_CLOSE":                  32791,
    "EVT_NOTEBOOK_PAGE_CHANGED":       32792,
    "EVT_RADIOBOX":                    32793,
    "EVT_RADIOBUTTON":                 32794,
    "EVT_SLIDER":                      32795,
    "EVT_SPINCTRL":                    32796,
    "EVT_TEXT":                        32797,
    "EVT_TEXT_PASTE":                  32798,
    "EVT_TIMER":                       32799,
    "EXPAND":                          32800,
    "FD_FILE_MUST_EXIST":              32801,
    "FD_OPEN":                         32802,
    "FD_OVERWRITE_PROMPT":             32803,
    "FD_SAVE":                         32804,
    "GA_HORIZONTAL":                   32805,
    "HORIZONTAL":                      32806,
    "ICON_ERROR":                      512,
    "ICON_INFORMATION":                2048,
    "ICON_QUESTION":                   1024,
    "ICON_WARNING":                    256,
    "ID_ADD":                          32807,
    "ID_ANY":                          32808,
    "ID_CANCEL":                       32809,
    "ID_EDIT":                         32810,
    "ID_OK":                           32811,
    "ID_REMOVE":                       32812,
    "ID_SAVE":                         32813,
    "ID_SAVEAS":                       32814,
    "ID_YES":                          32815,
    "LC_NO_HEADER":                    2048,
    "LC_REPORT":                       32,
    "LC_SINGLE_SEL":                   8192,
    "LC_VIRTUAL":                      512,
    "LEFT":                            32816,
    "NO":                              8,
    "NOT_FOUND":                       -1,
    "NO_DEFAULT":                      128,
    "OK":                              4,
    "PD_APP_MODAL":                    2,
    "PD_AUTO_HIDE":                    4,
    "PD_ESTIMATED_TIME":               16,
    "RA_SPECIFY_COLS":                 32817,
    "RB_GROUP":                        4,
    "RESIZE_BORDER":                   32818,
    "RIGHT":                           32819,
    "S":                               32820,
    "T":                               32821,
    "TAB_TRAVERSAL":                   524288,
    "TE_DONTWRAP":                     32822,
    "TE_MULTILINE":                    32,
    "TE_PROCESS_ENTER":                1024,
    "TE_READONLY":                     16,
    "TOP":                             32823,
    "VERTICAL":                        32824,
    "VSCROLL":                         32825,
    "WXK_ESCAPE":                      32826,
    "WXK_HOME":                        32827,
    "WXK_TAB":                         32828,
    "YES":                             2,
    "YES_NO":                          32829,
}
