"""Configuration via l'UI : hôte, port, taille des bitmaps et liste des touches."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
)

from .const import (
    CONF_BITMAP_SIZE,
    CONF_LOCATIONS,
    DEFAULT_BITMAP_SIZE,
    DEFAULT_PORT,
    DOMAIN,
    parse_locations,
)
from .satellite import MIN_API, parse_version, probe

LOCATIONS_SELECTOR = TextSelector(TextSelectorConfig(multiline=True))
SIZE_SELECTOR = NumberSelector(
    NumberSelectorConfig(min=72, max=400, step=8, mode=NumberSelectorMode.BOX, unit_of_measurement="px")
)


def _validate_locations(text: str, errors: dict[str, str]) -> None:
    try:
        if not parse_locations(text):
            errors[CONF_LOCATIONS] = "no_locations"
    except ValueError:
        errors[CONF_LOCATIONS] = "invalid_location"


class CompanionSatelliteConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = int(user_input[CONF_PORT])
            _validate_locations(user_input[CONF_LOCATIONS], errors)
            if not errors:
                try:
                    version, api = await probe(host, port)
                except (OSError, TimeoutError, ValueError):
                    errors["base"] = "cannot_connect"
                else:
                    if parse_version(api) < MIN_API:
                        errors["base"] = "api_too_old"
            if not errors:
                await self.async_set_unique_id(f"{host}:{port}")
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Companion Satellite ({host})",
                    data={
                        CONF_HOST: host,
                        CONF_PORT: port,
                        CONF_BITMAP_SIZE: int(user_input[CONF_BITMAP_SIZE]),
                        CONF_LOCATIONS: user_input[CONF_LOCATIONS],
                    },
                )

        defaults = user_input or {}
        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, "")): str,
                vol.Required(CONF_PORT, default=defaults.get(CONF_PORT, DEFAULT_PORT)): int,
                vol.Required(
                    CONF_BITMAP_SIZE, default=defaults.get(CONF_BITMAP_SIZE, DEFAULT_BITMAP_SIZE)
                ): SIZE_SELECTOR,
                vol.Required(
                    CONF_LOCATIONS, default=defaults.get(CONF_LOCATIONS, "")
                ): LOCATIONS_SELECTOR,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return CompanionSatelliteOptionsFlow()


class CompanionSatelliteOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            _validate_locations(user_input[CONF_LOCATIONS], errors)
            if not errors:
                return self.async_create_entry(
                    data={
                        CONF_LOCATIONS: user_input[CONF_LOCATIONS],
                        CONF_BITMAP_SIZE: int(user_input[CONF_BITMAP_SIZE]),
                    }
                )

        entry = self.config_entry
        current = lambda key, default: entry.options.get(key, entry.data.get(key, default))  # noqa: E731
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_BITMAP_SIZE, default=current(CONF_BITMAP_SIZE, DEFAULT_BITMAP_SIZE)
                ): SIZE_SELECTOR,
                vol.Required(
                    CONF_LOCATIONS, default=current(CONF_LOCATIONS, "")
                ): LOCATIONS_SELECTOR,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
