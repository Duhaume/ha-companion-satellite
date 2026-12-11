"""Constantes."""

from __future__ import annotations

DOMAIN = "companion_satellite"

CONF_NAME = "name"
CONF_DEVICE_ID = "device_id"
CONF_ROWS = "rows"
CONF_COLUMNS = "columns"
CONF_BITMAP_SIZE = "bitmap_size"

DEFAULT_PORT = 16622
DEFAULT_NAME = "Home Assistant"
DEFAULT_ROWS = 4
DEFAULT_COLUMNS = 8
DEFAULT_BITMAP_SIZE = 144
MAX_KEYS = 128
# Avant l'API Satellite 1.5.1 (Companion < 3.0) : 32 touches max, 8 par ligne
LEGACY_MAX_KEYS = 32
LEGACY_MAX_COLUMNS = 8

CARD_URL = "/companion_satellite/companion-page-card.js"


def signal_key(entry_id: str, key: int) -> str:
    return f"{DOMAIN}_{entry_id}_key_{key}"


def signal_connection(entry_id: str) -> str:
    return f"{DOMAIN}_{entry_id}_connection"
