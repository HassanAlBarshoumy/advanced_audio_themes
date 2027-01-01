# -*- coding: utf-8 -*-
"""Regenerate nvda_wx_constants.py from the wxWidgets headers.

Every number the harness uses for a wx name has to come from wxWidgets itself.
Writing them from memory has produced wrong values before (wx.ICON_INFORMATION
as 1024, wx.PD_APP_MODAL as 1), so the table is generated rather than typed.

Usage:
    python tests/make_wx_constants.py <dir with wx headers>

Get the headers from the wxWidgets source tree (include/wx/*.h) or from
https://raw.githubusercontent.com/wxWidgets/wxWidgets/master/include/wx/<name>.h
The header set that produced the committed table is HEADERS below.
"""
import os
import re
import sys

HEADERS = [
    "access.h", "button.h", "checkbcmn.h", "checklst.h", "choice.h",
    "combobox.h", "defs.h", "dialog.h", "dirctrl.h", "dirdlg.h", "event.h",
    "filedlg.h", "frame.h", "gauge.h", "listbase.h", "listctrl.h", "msgdlg.h",
    "notebook.h", "panel.h", "progdlg.h", "progressdlg.h", "radiobox.h",
    "sizer.h", "slider.h", "spinctrl.h", "stattext.h", "textctrl.h",
    "timer.h", "window.h",
]

# The harness's own constants. They are not used by the add-on, but the tests
# still compare against them, so they come from the same place.
HARNESS_NAMES = [
    "YES", "NO", "OK", "CANCEL", "ICON_ERROR", "ICON_INFORMATION",
    "ICON_QUESTION", "YES_NO", "PD_APP_MODAL", "YES_DEFAULT", "NO_DEFAULT",
    "CANCEL_DEFAULT", "OK_DEFAULT", "ID_OK", "ID_CANCEL", "ID_YES", "ID_NO",
    "ID_ANY", "ID_ADD", "ID_EDIT", "ID_REMOVE", "ID_SAVE", "ID_SAVEAS",
]


def read_headers(directory):
    text = []
    for name in HEADERS:
        path = os.path.join(directory, name)
        if os.path.exists(path):
            text.append(open(path, encoding="utf-8", errors="replace").read())
    return "\n".join(text)


def strip_comments(text):
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    return re.sub(r"//[^\n]*", " ", text)


C_SUFFIX = re.compile(r"\b(0[xX][0-9a-fA-F]+|\d+)[uUlL]{1,3}\b")


def strip_casts(expression):
    """Drop C casts such as ``((int)0x80000000)`` so the number is left."""
    previous = None
    while previous != expression:
        previous = expression
        expression = re.sub(
            r"\(\s*(?:unsigned\s+|signed\s+)?(?:int|long|short|char|wxU?[A-Za-z0-9_]+)\s*\)",
            "",
            expression,
        )
    return expression


def definitions(text):
    """Every macro and enum constant in the headers, unevaluated."""
    text = strip_comments(text)
    raw = {}
    for match in re.finditer(r"^[ \t]*#define\s+(\w+)\s+([^\n]+)", text, re.M):
        raw.setdefault(match.group(1), match.group(2).strip())
    # enum members, walked in order so an entry with no value of its own
    # takes the previous one plus one, the way the compiler reads it
    for block in re.finditer(r"\benum\b[^{]*\{(.*?)\}", text, re.S):
        running = "0"
        first = True
        for entry in block.group(1).split(","):
            entry = entry.strip()  # noqa: PLW2901 - normalising the loop item is the point
            if not entry:
                continue
            match = re.match(r"(\w+)\s*(?:=\s*(.+))?$", entry, re.S)
            if not match:
                continue
            name, expression = match.group(1), match.group(2)
            if expression is None:
                running = running if first else "(%s) + 1" % running
            else:
                running = expression.strip()
            first = False
            raw.setdefault(name, running)
    return raw


def event_types(text):
    """wx event names: wx declares them as objects, so they have no number."""
    names = set()
    for match in re.finditer(r"wxDECLARE_(?:EXPORTED_)?EVENT\s*\([^;]*?\b(wxEVT_\w+)", text):
        names.add(match.group(1))
    return names


def evaluate(raw):
    """Evaluate as many macro bodies as possible, using the ones already known."""
    known = {}
    for _ in range(12):
        progressed = False
        for name, body in raw.items():
            if name in known:
                continue
            expression = body
            for other, value in sorted(known.items(), key=lambda kv: -len(kv[0])):
                expression = re.sub(r"\b%s\b" % re.escape(other), str(value), expression)
            expression = C_SUFFIX.sub(r"\1", strip_casts(expression))
            if re.search(r"[A-Za-z_]", expression.replace("0x", "").replace("X", "")):
                continue
            try:
                known[name] = int(eval(expression, {"__builtins__": {}}, {}))
                progressed = True
            except Exception:
                continue
        if not progressed:
            break
    return known


def wx_names(root):
    """Every wx.<NAME> the add-on reads."""
    names = set(HARNESS_NAMES)
    for directory, _, filenames in os.walk(root):
        for filename in filenames:
            if not filename.endswith(".py"):
                continue
            path = os.path.join(directory, filename)
            for line in open(path, encoding="utf-8").read().splitlines():
                names |= set(re.findall(r"\bwx\.([A-Z][A-Z0-9_]*)", line.split("#", 1)[0]))
    return names


# names wx uses for something the add-on spells differently
ALIASES = {"EVT_CLOSE": ["wxEVT_CLOSE_WINDOW"]}


def macros_for(name):
    if name in ALIASES:
        return ALIASES[name] + [name]
    if name.startswith("EVT_"):
        return ["wxEVT_" + name[4:], name]
    if name.startswith("WXK_"):
        return [name]
    return ["wx" + name]


def build(header_dir, source_root):
    text = read_headers(header_dir)
    raw = definitions(text)
    # a few window-style flags are platform-specific and the headers spell them
    # out only inside a comment (wx/dirdlg.h documents the m_windowStyle bits);
    # seed them so the composite styles over them can be evaluated too
    for match in re.finditer(r"#define\s+(\w+)\s+(0[xX][0-9a-fA-F]+|\d+)", text):
        raw.setdefault(match.group(1), match.group(2))
    known = evaluate(raw)
    declared_events = event_types(text)

    def from_comment(macro):
        match = re.search(r"#define\s+%s\s+(0[xX][0-9a-fA-F]+|\d+)" % re.escape(macro), text)
        return int(match.group(1), 0) if match else None

    table, events, unknown = {}, set(), []
    for name in sorted(wx_names(source_root)):
        if len(name) < 2:
            continue  # a stray capital in a docstring, not a wx name
        macros = macros_for(name)
        if any(macro in declared_events for macro in macros):
            events.add(name)
            continue
        for macro in macros:
            if macro in known:
                table[name] = known[macro]
                break
        else:
            for macro in macros:
                value = from_comment(macro)
                if value is not None:
                    table[name] = value
                    break
            else:
                unknown.append(name)
    return table, events, unknown


def render(table, events):
    lines = [
        "# -*- coding: utf-8 -*-",
        '"""wxWidgets constants used by the test harness.',
        "",
        "Generated by tests/make_wx_constants.py from the wxWidgets headers;",
        "do not edit by hand. A number written by hand here would be a number",
        "no test can check, and two of them were wrong before this table",
        "existed.",
        '"""',
        "",
        "CONSTANTS = {",
    ]
    for name in sorted(table):
        lines.append('    %-34s %d,' % ('"%s":' % name, table[name]))
    lines.append("}")
    lines += [
        "",
        "# wx declares its event types as objects, so there is no number to copy.",
        "# The harness gives each of these a unique token, which is all a Bind",
        "# needs, and this list says the name is really wx's.",
        "EVENT_TYPES = (",
    ]
    for name in sorted(events):
        lines.append('    "%s",' % name)
    lines.append(")")
    return "\n".join(lines) + "\n"


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    header_dir = sys.argv[1]
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "globalPlugins")
    table, events, unknown = build(header_dir, root)
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nvda_wx_constants.py")
    open(out, "w", encoding="utf-8").write(render(table, events))
    print("wrote %d constants to %s" % (len(table), out))
    print("%d event names, declared in the headers without a number: %s"
          % (len(events), ", ".join(sorted(events))))
    if unknown:
        print("no value found in the headers for: %s" % ", ".join(unknown))
        print("add the header that defines them to HEADERS, or do not use the name")


if __name__ == "__main__":
    main()
