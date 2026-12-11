"""Fans: part cooling, auxiliary, chamber."""

from __future__ import annotations

from typing import Any

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import PERMISSION_CONTROL
from .coordinator import BambuConfigEntry, BambuCoordinator
from .entity import BambuPrinterEntity

PARALLEL_UPDATES = 1

# our name -> (translation key, the name Bambuddy's command takes)
FANS = {
    "part": ("part_fan", "part"),
    "aux": ("aux_fan", "aux"),
    "chamber": ("chamber_fan", "chamber"),
    "aux2": ("second_aux_fan", "aux2"),
}
# Bambu's apps set fans in steps of ten.
_STEP = 10


async def async_setup_entry(
    hass: HomeAssistant, entry: BambuConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    if not coordinator.allowed(PERMISSION_CONTROL):
        return
    async_add_entities(
        BambuFan(coordinator, printer_id, name)
        for printer_id, data in coordinator.data.items()
        for name in FANS
        if name in data.state.fans
    )


class BambuFan(BambuPrinterEntity, FanEntity):
    _attr_supported_features = FanEntityFeature.SET_SPEED | FanEntityFeature.TURN_ON | FanEntityFeature.TURN_OFF
    _attr_speed_count = 100 // _STEP

    def __init__(self, coordinator: BambuCoordinator, printer_id: int, name: str) -> None:
        super().__init__(coordinator, printer_id, f"{name}_fan")
        self._fan = name
        self._attr_translation_key, self._command = FANS[name]

    @property
    def percentage(self) -> int | None:
        return self.printer.state.fans.get(self._fan)

    @property
    def is_on(self) -> bool | None:
        percent = self.percentage
        return percent > 0 if percent is not None else None

    async def async_set_percentage(self, percentage: int) -> None:
        percent = min(100, max(0, round(percentage / _STEP) * _STEP))
        await self.coordinator.async_command(self.coordinator.client.set_fan(self._printer_id, self._command, percent))

    async def async_turn_on(self, percentage: int | None = None, preset_mode: str | None = None, **kwargs: Any) -> None:
        await self.async_set_percentage(percentage if percentage is not None else 100)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.async_set_percentage(0)
