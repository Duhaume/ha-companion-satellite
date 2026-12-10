"""Base commune des entités liées à une touche Companion."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from . import SatelliteConfigEntry
from .const import signal_connection, signal_key


class CompanionKeyEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: SatelliteConfigEntry, location: str, suffix: str) -> None:
        self._entry = entry
        self._sat = entry.runtime_data.client
        self._location = location
        self._attr_name = entry.runtime_data.labels[location]
        self._attr_unique_id = f"{entry.entry_id}_{location.replace('/', '_')}_{suffix}"
        self._attr_device_info = entry.runtime_data.device_info

    @property
    def available(self) -> bool:
        return self._sat.connected

    @property
    def extra_state_attributes(self) -> dict:
        st = self._sat.states[self._location]
        page, row, column = (int(p) for p in self._location.split("/"))
        return {
            "location": self._location,
            "page": page,
            "row": row,
            "column": column,
            "companion_host": self._sat.host,
            "text": st.text,
            "color": st.color,
            "text_color": st.text_color,
            "pressed": st.pressed,
        }

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, signal_key(self._entry.entry_id, self._location), self._on_key
            )
        )
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, signal_connection(self._entry.entry_id), self._on_connection
            )
        )

    @callback
    def _on_key(self) -> None:
        self.async_write_ha_state()

    @callback
    def _on_connection(self) -> None:
        self.async_write_ha_state()
