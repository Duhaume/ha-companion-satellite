"""Companion Satellite : rendu des touches Bitfocus Companion dans Home Assistant."""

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
    CONF_LOCATIONS,
    DEFAULT_BITMAP_SIZE,
    DOMAIN,
    parse_locations,
    signal_connection,
    signal_key,
)
from .satellite import SatelliteClient

PLATFORMS = [Platform.IMAGE, Platform.BUTTON]

SERVICE_PRESS = "press"
ATTR_LOCATION = "location"
ATTR_HOST = "host"

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
_LOGGER = logging.getLogger(__name__)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Sert la carte Lovelace companion-page-card et la charge dans le frontend."""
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


@dataclass
class SatelliteData:
    client: SatelliteClient
    labels: dict[str, str]
    device_info: DeviceInfo


type SatelliteConfigEntry = ConfigEntry[SatelliteData]


def _opt(entry: ConfigEntry, key: str, default=None):
    return entry.options.get(key, entry.data.get(key, default))


async def async_setup_entry(hass: HomeAssistant, entry: SatelliteConfigEntry) -> bool:
    host = entry.data[CONF_HOST]
    port = entry.data[CONF_PORT]
    labels = parse_locations(_opt(entry, CONF_LOCATIONS, ""))

    @callback
    def on_state(location: str) -> None:
        async_dispatcher_send(hass, signal_key(entry.entry_id, location))

    @callback
    def on_connection(_connected: bool) -> None:
        async_dispatcher_send(hass, signal_connection(entry.entry_id))

    client = SatelliteClient(
        host,
        port,
        list(labels),
        int(_opt(entry, CONF_BITMAP_SIZE, DEFAULT_BITMAP_SIZE)),
        on_state,
        on_connection,
    )
    entry.runtime_data = SatelliteData(
        client=client,
        labels=labels,
        device_info=DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Bitfocus",
            model="Companion Satellite (abonnements)",
            configuration_url=f"http://{host}:8000",
        ),
    )
    client.start(
        lambda coro: entry.async_create_background_task(
            hass, coro, f"{DOMAIN}_{entry.entry_id}"
        )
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
        """Presse un emplacement suivi, sans passer par une entité."""
        location = call.data[ATTR_LOCATION].strip()
        host = call.data.get(ATTR_HOST)
        for entry in hass.config_entries.async_loaded_entries(DOMAIN):
            client = entry.runtime_data.client
            if host and client.host != host:
                continue
            if location in client.states:
                if not client.connected:
                    raise HomeAssistantError("Companion n'est pas connecté")
                await client.press(location)
                return
        raise ServiceValidationError(f"Emplacement {location} non suivi")

    hass.services.async_register(
        DOMAIN,
        SERVICE_PRESS,
        handle_press,
        schema=vol.Schema(
            {vol.Required(ATTR_LOCATION): cv.string, vol.Optional(ATTR_HOST): cv.string}
        ),
    )
