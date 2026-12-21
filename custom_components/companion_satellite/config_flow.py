"""Configuration via l'UI : serveur Companion et taille de la surface virtuelle."""

from __future__ import annotations

import uuid
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
)

from .const import (
    CONF_BITMAP_SIZE,
    CONF_COLUMNS,
    CONF_DEVICE_ID,
    CONF_NAME,
    CONF_ROWS,
    DEFAULT_BITMAP_SIZE,
    DEFAULT_COLUMNS,
    DEFAULT_NAME,
    DEFAULT_PORT,
    DEFAULT_ROWS,
    DOMAIN,
    LEGACY_MAX_COLUMNS,
    LEGACY_MAX_KEYS,
    MAX_KEYS,
)
from .satellite import parse_version, probe


def _num(min_: int, max_: int, step: int = 1, unit: str | None = None) -> NumberSelector:
    cfg = NumberSelectorConfig(min=min_, max=max_, step=step, mode=NumberSelectorMode.BOX)
    if unit:
        cfg["unit_of_measurement"] = unit
    return NumberSelector(cfg)


def _surface_schema(d: dict[str, Any]) -> dict:
    return {
        vol.Required(CONF_NAME, default=d.get(CONF_NAME, DEFAULT_NAME)): str,
        vol.Required(CONF_ROWS, default=d.get(CONF_ROWS, DEFAULT_ROWS)): _num(1, 16),
        vol.Required(CONF_COLUMNS, default=d.get(CONF_COLUMNS, DEFAULT_COLUMNS)): _num(1, 16),
        vol.Required(CONF_BITMAP_SIZE, default=d.get(CONF_BITMAP_SIZE, DEFAULT_BITMAP_SIZE)): _num(72, 400, 8, "px"),
    }


def _check_size(user_input: dict[str, Any], api: tuple[int, ...] | None, errors: dict[str, str]) -> None:
    rows, cols = int(user_input[CONF_ROWS]), int(user_input[CONF_COLUMNS])
    if rows * cols > MAX_KEYS:
        errors["base"] = "too_many_keys"
    elif api is not None and api < (1, 5, 1) and (rows * cols > LEGACY_MAX_KEYS or cols > LEGACY_MAX_COLUMNS):
        errors["base"] = "legacy_size"


class CompanionSatelliteConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 2

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = int(user_input[CONF_PORT])
            api = None
            try:
                _, api_raw = await probe(host, port)
                api = parse_version(api_raw)
            except (OSError, TimeoutError, ValueError):
                errors["base"] = "cannot_connect"
            if not errors:
                _check_size(user_input, api, errors)
            if not errors:
                device_id = "HA" + uuid.uuid4().hex[:10].upper()
                await self.async_set_unique_id(f"{host}:{port}:{device_id}")
                return self.async_create_entry(
                    title=user_input[CONF_NAME],
                    data={
                        CONF_HOST: host,
                        CONF_PORT: port,
                        CONF_DEVICE_ID: device_id,
                        CONF_NAME: user_input[CONF_NAME],
                        CONF_ROWS: int(user_input[CONF_ROWS]),
                        CONF_COLUMNS: int(user_input[CONF_COLUMNS]),
                        CONF_BITMAP_SIZE: int(user_input[CONF_BITMAP_SIZE]),
                    },
                )

        d = user_input or {}
        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=d.get(CONF_HOST, "")): str,
                vol.Required(CONF_PORT, default=d.get(CONF_PORT, DEFAULT_PORT)): int,
                **_surface_schema(d),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Changer l'hôte / le port de Companion sans recréer la surface."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = int(user_input[CONF_PORT])
            try:
                _, api_raw = await probe(host, port)
            except (OSError, TimeoutError, ValueError):
                errors["base"] = "cannot_connect"
            else:
                current = {**entry.data, **entry.options}
                _check_size(current, parse_version(api_raw), errors)
            if not errors:
                return self.async_update_reload_and_abort(
                    entry,
                    unique_id=f"{host}:{port}:{entry.data[CONF_DEVICE_ID]}",
                    data_updates={CONF_HOST: host, CONF_PORT: port},
                )
        d = user_input or entry.data
        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=d.get(CONF_HOST, "")): str,
                vol.Required(CONF_PORT, default=d.get(CONF_PORT, DEFAULT_PORT)): int,
            }
        )
        return self.async_show_form(step_id="reconfigure", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return CompanionSatelliteOptionsFlow()


class CompanionSatelliteOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            _check_size(user_input, None, errors)
            if not errors:
                return self.async_create_entry(
                    data={
                        CONF_NAME: user_input[CONF_NAME],
                        CONF_ROWS: int(user_input[CONF_ROWS]),
                        CONF_COLUMNS: int(user_input[CONF_COLUMNS]),
                        CONF_BITMAP_SIZE: int(user_input[CONF_BITMAP_SIZE]),
                    }
                )
        entry = self.config_entry
        current = {**entry.data, **entry.options, **(user_input or {})}
        return self.async_show_form(
            step_id="init", data_schema=vol.Schema(_surface_schema(current)), errors=errors
        )
