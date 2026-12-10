"""Constantes et parsing de la liste des boutons."""

from __future__ import annotations

import re

DOMAIN = "companion_satellite"

CONF_LOCATIONS = "locations"
CONF_BITMAP_SIZE = "bitmap_size"

DEFAULT_PORT = 16622
DEFAULT_BITMAP_SIZE = 144
DEFAULT_PAGE_ROWS = 4
DEFAULT_PAGE_COLUMNS = 8
MAX_PAGE_KEYS = 256

CARD_URL = "/companion_satellite/companion-page-card.js"

_LOC_RE = re.compile(r"^(\d+)\s*/\s*(\d+)\s*/\s*(\d+)\s*(?:[:=]\s*(.*?))?$")
# « 56 », « 56/* », « 56: 4x8 », « 56/*: 3x5 »
_PAGE_RE = re.compile(r"^(\d+)\s*(?:/\s*\*)?\s*(?:[:=]\s*(\d+)\s*[x×]\s*(\d+))?$", re.I)


def parse_locations(text: str) -> dict[str, str]:
    """Parse la liste des touches suivies, une entrée par ligne.

    - « 56/0/1 » ou « 56/0/1: Libellé » : une touche
    - « 56 » ou « 56/* » : toute la page 56 (4 lignes × 8 colonnes par défaut)
    - « 56: 3x5 » : toute la page 56 en 3 lignes × 5 colonnes

    Les lignes vides et celles qui commencent par # sont ignorées. Une touche
    listée seule garde son libellé même si sa page entière est aussi listée.
    Renvoie {"56/0/1": "Libellé"} en gardant l'ordre.
    """
    pages: dict[str, str] = {}
    keys: dict[str, str] = {}
    for raw in re.split(r"[\n,;]", text or ""):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if m := _LOC_RE.match(line):
            loc = f"{int(m.group(1))}/{int(m.group(2))}/{int(m.group(3))}"
            keys[loc] = m.group(4) or f"Touche {loc}"
            continue
        if m := _PAGE_RE.match(line):
            page = int(m.group(1))
            rows = int(m.group(2) or DEFAULT_PAGE_ROWS)
            cols = int(m.group(3) or DEFAULT_PAGE_COLUMNS)
            if not (0 < rows * cols <= MAX_PAGE_KEYS):
                raise ValueError(line)
            for r in range(rows):
                for c in range(cols):
                    pages[f"{page}/{r}/{c}"] = f"Page {page} {r}/{c}"
            continue
        raise ValueError(line)
    return {**pages, **keys}


def signal_key(entry_id: str, location: str) -> str:
    return f"{DOMAIN}_{entry_id}_key_{location}"


def signal_connection(entry_id: str) -> str:
    return f"{DOMAIN}_{entry_id}_connection"
