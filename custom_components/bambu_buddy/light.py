"""The chamber light."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ColorMode, LightEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import PERMISSION_CONTROL
from .coordinator import BambuConfigEntry, BambuCoordinator
from .entity import BambuPrinterEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: BambuConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    if not coordinator.allowed(PERMISSION_CONTROL):
        return
    async_add_entities(
        BambuChamberLight(coordinator, printer_id)
        for printer_id, data in coordinator.data.items()
        if data.state.chamber_light is not None
    )


class BambuChamberLight(BambuPrinterEntity, LightEntity):
    _attr_translation_key = "chamber_light"
    _attr_color_mode = ColorMode.ONOFF
    _attr_supported_color_modes = {ColorMode.ONOFF}

    def __init__(self, coordinator: BambuCoordinator, printer_id: int) -> None:
        super().__init__(coordinator, printer_id, "chamber_light")

    @property
    def is_on(self) -> bool | None:
        return self.printer.state.chamber_light

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_command(self.coordinator.client.set_chamber_light(self._printer_id, True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_command(self.coordinator.client.set_chamber_light(self._printer_id, False))
