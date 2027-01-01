#!/usr/bin/python

import os
import json

disablePatterns  =[
    f'\\{c}'
    for c in '(()[]{}'
]
escapePatterns = [
    rf'\{c}'
    for c in '.,!?'
]
unescapePatterns = [
    rf'{c}'
    for c in '.,!?'
]

_RULES_PATH = os.path.join(os.environ.get("USERPROFILE", ""), "AppData", "Roaming", "nvda", "phoneticPunctuationRules.json")
# This module is shipped inside the package and can be imported on a machine
# that has no rules file yet (a fresh NVDA, or a test runner). It used to raise
# FileNotFoundError at import time; an empty rule list is the honest answer
# there, and the file is read again by whoever runs the script for real.
try:
    with open(_RULES_PATH, 'r', encoding='utf-8') as _rules_file:
        j = json.loads(_rules_file.read())
except (OSError, ValueError):
    print("prepareDefaultConfig: no readable rules file at %s; nothing to prepare" % _RULES_PATH)
    j = []
d = []
for rule in j:
    if (
        rule['frenzyType'] != 'TEXT'
        or rule["comment"] in [
            "ALL_CAPITAL",
            "...",
            '.',
            '!',
            '?',
            ',',
        ]
        or rule["pattern"] in disablePatterns + escapePatterns + unescapePatterns
    ):
        if rule["pattern"] in disablePatterns:
            rule['enabled'] = False
        d.append(rule)

f = open("defaultEarconsAndSpeechRules.json", 'w', encoding='utf-8')
print(json.dumps(d, indent=4, sort_keys=True), file=f)
f.close()
