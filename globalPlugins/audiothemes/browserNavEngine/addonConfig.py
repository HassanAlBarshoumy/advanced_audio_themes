#A part of the BrowserNav addon for NVDA
#Copyright (C) 2017-2021 Tony Malykh
#This file is covered by the GNU General Public License.
#See the file LICENSE  for more details.

import config
from typing import Any

_bne_cached_config: dict[Any, Any] = {}
def refreshBNEConfigCache() -> None:
    global _bne_cached_config
    try:
        src = config.conf["browsernav"]
        _bne_cached_config = {k: src[k] for k in src}
    except Exception:
        _bne_cached_config = {}

def getConfig(key: str) -> Any:
    val = _bne_cached_config.get(key)
    if val is not None:
        return val
    val = config.conf["browsernav"][key]
    _bne_cached_config[key] = val
    return val

def setConfig(key: str, value: Any) -> None:
    # Write into the BASE config (nvda.ini) directly: [browsernav] is absent
    # from nvda.ini, so a plain aggregate write would be redirected into the
    # most recently activated configuration profile and lost on profile switch.
    from ..utils import write_config_to_base
    write_config_to_base("browsernav", key, value)
    _bne_cached_config[key] = value
