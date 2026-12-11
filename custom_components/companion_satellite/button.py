"""Une entité button par touche : appui court (KEY-PRESS down puis up)."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import SatelliteConfigEntry
from .entity import CompanionKeyEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: SatelliteConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    client = entry.runtime_data.client
    async_add_entities(CompanionKeyButton(entry, k) for k in range(client.key_count))


class CompanionKeyButton(CompanionKeyEntity, ButtonEntity):
    def __init__(self, entry: SatelliteConfigEntry, key: int) -> None:
        super().__init__(entry, key, "press")

    async def async_press(self) -> None:
        try:
            await self._sat.press(self._key)
        except ConnectionError as err:
            raise HomeAssistantError(f"Companion injoignable : {err}") from err
