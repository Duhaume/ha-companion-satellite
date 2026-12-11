"""Companion Satellite : Home Assistant comme surface Stream Deck de Bitfocus Companion."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .const import (
    CARD_URL,
    CONF_BITMAP_SIZE,
    CONF_COLUMNS,
    CONF_DEVICE_ID,
    CONF_NAME,
    CONF_ROWS,
    DEFAULT_BITMAP_SIZE,
    DOMAIN,
    signal_connection,
    signal_key,
)
from .satellite import SatelliteClient

PLATFORMS = [Platform.IMAGE, Platform.BUTTON]

SERVICE_PRESS = "press"
ATTR_SURFACE = "surface"
ATTR_ROW = "row"
ATTR_COLUMN = "column"
ATTR_PRESSED = "pressed"

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
_LOGGER = logging.getLogger(__name__)


@dataclass
class SatelliteData:
    client: SatelliteClient
    device_info: DeviceInfo


type SatelliteConfigEntry = ConfigEntry[SatelliteData]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Enregistre le service et sert la carte Lovelace companion-page-card."""
    _register_services(hass)
    if "http" not in hass.config.components or hass.http is None:
        return True
    try:
        from homeassistant.components.frontend import add_extra_js_url
        from homeassistant.components.http import StaticPathConfig

        version = (await async_get_integration(hass, DOMAIN)).version
        await hass.http.async_register_static_paths(
            [StaticPathConfig(CARD_URL, str(Path(__file__).parent / "www" / "companion-page-card.js"), False)]
        )
        if "frontend" in hass.config.components:
            add_extra_js_url(hass, f"{CARD_URL}?v={version}")
    except Exception:  # noqa: BLE001 - la carte est un bonus, l'intégration marche sans
        _LOGGER.exception("Impossible d'enregistrer la carte companion-page-card")
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """v1 (abonnements par emplacement) → v2 (surface Satellite)."""
    if entry.version == 1:
        import uuid

        from .const import DEFAULT_COLUMNS, DEFAULT_NAME, DEFAULT_ROWS

        data = {
            CONF_HOST: entry.data[CONF_HOST],
            CONF_PORT: entry.data[CONF_PORT],
            CONF_DEVICE_ID: "HA" + uuid.uuid4().hex[:10].upper(),
            CONF_NAME: DEFAULT_NAME,
            CONF_ROWS: DEFAULT_ROWS,
            CONF_COLUMNS: DEFAULT_COLUMNS,
            CONF_BITMAP_SIZE: entry.data.get(CONF_BITMAP_SIZE, DEFAULT_BITMAP_SIZE),
        }
        from homeassistant.helpers import entity_registry as er

        registry = er.async_get(hass)
        for ent in er.async_entries_for_config_entry(registry, entry.entry_id):
            registry.async_remove(ent.entity_id)  # anciennes entités par emplacement
        hass.config_entries.async_update_entry(
            entry, data=data, options={}, title=DEFAULT_NAME, version=2
        )
        _LOGGER.info("Entrée %s migrée en surface Satellite 4×8", entry.entry_id)
    return True


def _opt(entry: ConfigEntry, key: str, default=None):
    return entry.options.get(key, entry.data.get(key, default))


async def async_setup_entry(hass: HomeAssistant, entry: SatelliteConfigEntry) -> bool:
    host = entry.data[CONF_HOST]

    @callback
    def on_state(key: int) -> None:
        async_dispatcher_send(hass, signal_key(entry.entry_id, key))

    @callback
    def on_connection(_connected: bool) -> None:
        async_dispatcher_send(hass, signal_connection(entry.entry_id))

    client = SatelliteClient(
        host,
        entry.data[CONF_PORT],
        entry.data[CONF_DEVICE_ID],
        _opt(entry, CONF_NAME, entry.title),
        int(_opt(entry, CONF_ROWS)),
        int(_opt(entry, CONF_COLUMNS)),
        int(_opt(entry, CONF_BITMAP_SIZE, DEFAULT_BITMAP_SIZE)),
        on_state,
        on_connection,
    )
    entry.runtime_data = SatelliteData(
        client=client,
        device_info=DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=client.product_name,
            manufacturer="Bitfocus",
            model=f"Surface Satellite {client.rows}×{client.columns}",
            serial_number=client.device_id,
            configuration_url=f"http://{host}:8000/surfaces",
        ),
    )
    client.start(
        lambda coro: entry.async_create_background_task(hass, coro, f"{DOMAIN}_{entry.entry_id}")
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SatelliteConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        await entry.runtime_data.client.stop()
    return ok


async def _async_reload(hass: HomeAssistant, entry: SatelliteConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


def _register_services(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, SERVICE_PRESS):
        return

    async def handle_press(call: ServiceCall) -> None:
        """Appui sur une touche de la surface.

        Sans « pressed » : appui court. Avec pressed true/false : enfoncer / relâcher
        (utilisé par la carte pour que les actions « hold » de Companion marchent).
        """
        surface = call.data.get(ATTR_SURFACE)
        entries = [
            e for e in hass.config_entries.async_loaded_entries(DOMAIN)
            if not surface or surface in (e.runtime_data.client.device_id, e.runtime_data.client.product_name)
        ]
        if not entries:
            raise ServiceValidationError(f"Surface « {surface} » introuvable")
        if len(entries) > 1:
            raise ServiceValidationError("Plusieurs surfaces : précise « surface »")
        client = entries[0].runtime_data.client
        row, col = call.data[ATTR_ROW], call.data[ATTR_COLUMN]
        if not (0 <= row < client.rows and 0 <= col < client.columns):
            raise ServiceValidationError(f"Touche {row}/{col} hors de la surface {client.rows}×{client.columns}")
        if not client.connected:
            raise HomeAssistantError("Surface non connectée à Companion")
        key = row * client.columns + col
        if ATTR_PRESSED in call.data:
            await client.set_pressed(key, call.data[ATTR_PRESSED])
        else:
            await client.press(key)

    hass.services.async_register(
        DOMAIN,
        SERVICE_PRESS,
        handle_press,
        schema=vol.Schema(
            {
                vol.Optional(ATTR_SURFACE): cv.string,
                vol.Required(ATTR_ROW): vol.All(vol.Coerce(int), vol.Range(min=0)),
                vol.Required(ATTR_COLUMN): vol.All(vol.Coerce(int), vol.Range(min=0)),
                vol.Optional(ATTR_PRESSED): cv.boolean,
            }
        ),
    )
