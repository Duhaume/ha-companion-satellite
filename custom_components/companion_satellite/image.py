"""Une entité image par touche : le rendu exact de Companion (feedbacks compris)."""

from __future__ import annotations

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import SatelliteConfigEntry
from .entity import CompanionKeyEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: SatelliteConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities(
        CompanionKeyImage(hass, entry, loc) for loc in entry.runtime_data.labels
    )


class CompanionKeyImage(CompanionKeyEntity, ImageEntity):
    _attr_content_type = "image/png"

    def __init__(self, hass: HomeAssistant, entry: SatelliteConfigEntry, location: str) -> None:
        CompanionKeyEntity.__init__(self, entry, location, "image")
        ImageEntity.__init__(self, hass)

    @callback
    def _on_key(self) -> None:
        # L'état d'une entité image = date de mise à jour : le frontend recharge l'image.
        self._attr_image_last_updated = self._sat.states[self._location].updated
        self.async_write_ha_state()

    async def async_image(self) -> bytes | None:
        state = self._sat.states[self._location]
        if state.bitmap_format == "png":
            return state.png()
        return await self.hass.async_add_executor_job(state.png)
