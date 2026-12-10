"""Une entité button par touche : appui via SUB-PRESS (down puis up)."""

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
    async_add_entities(CompanionKeyButton(entry, loc) for loc in entry.runtime_data.labels)


class CompanionKeyButton(CompanionKeyEntity, ButtonEntity):
    def __init__(self, entry: SatelliteConfigEntry, location: str) -> None:
        super().__init__(entry, location, "press")

    async def async_press(self) -> None:
        try:
            await self._sat.press(self._location)
        except ConnectionError as err:
            raise HomeAssistantError(f"Companion injoignable : {err}") from err
