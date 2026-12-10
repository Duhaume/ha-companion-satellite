"""Constantes et parsing de la liste des boutons."""

from __future__ import annotations

import re

DOMAIN = "companion_satellite"

CONF_LOCATIONS = "locations"
CONF_BITMAP_SIZE = "bitmap_size"

DEFAULT_PORT = 16622
DEFAULT_BITMAP_SIZE = 144

_LOC_RE = re.compile(r"^\s*(\d+)\s*/\s*(\d+)\s*/\s*(\d+)\s*(?:[:=]\s*(.*?))?\s*$")


def parse_locations(text: str) -> dict[str, str]:
    """Parse une ligne par bouton : « page/ligne/colonne » ou « 56/0/1: Libellé ».

    Les lignes vides et celles qui commencent par # sont ignorées.
    Renvoie {"56/0/1": "Libellé"} en gardant l'ordre.
    """
    result: dict[str, str] = {}
    for raw in re.split(r"[\n,;]", text or ""):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = _LOC_RE.match(line)
        if not m:
            raise ValueError(line)
        loc = f"{int(m.group(1))}/{int(m.group(2))}/{int(m.group(3))}"
        result[loc] = m.group(4) or f"Touche {loc}"
    return result


def signal_key(entry_id: str, location: str) -> str:
    return f"{DOMAIN}_{entry_id}_key_{location}"


def signal_connection(entry_id: str) -> str:
    return f"{DOMAIN}_{entry_id}_connection"
