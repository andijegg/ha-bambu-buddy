"""Choices: print speed, airduct mode, active nozzle."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import BambuClient
from .api.models import AIRDUCT_MODES, EXTRUDER_LEFT, EXTRUDER_RIGHT, SPEED_LEVELS
from .const import DOMAIN, PERMISSION_CONTROL
from .coordinator import BambuConfigEntry, BambuCoordinator, PrinterData
from .entity import BambuPrinterEntity

PARALLEL_UPDATES = 1

_SPEED_BY_NAME = {name: level for level, name in SPEED_LEVELS.items()}
_NOZZLES = {"right": EXTRUDER_RIGHT, "left": EXTRUDER_LEFT}
_NOZZLE_BY_EXTRUDER = {extruder: name for name, extruder in _NOZZLES.items()}


@dataclass(frozen=True, kw_only=True)
class BambuSelectDescription(SelectEntityDescription):
    value_fn: Callable[[PrinterData], str | None]
    select_fn: Callable[[BambuClient, int, str], Awaitable[None]]
    exists_fn: Callable[[PrinterData], bool] = lambda data: True
    # Why it cannot change right now; None when it may.
    refuse_fn: Callable[[PrinterData], str | None] = lambda data: None


SELECTS: tuple[BambuSelectDescription, ...] = (
    BambuSelectDescription(
        key="print_speed",
        translation_key="print_speed",
        options=list(_SPEED_BY_NAME),
        value_fn=lambda data: SPEED_LEVELS.get(data.state.speed_level or 0),
        select_fn=lambda client, printer_id, option: client.set_speed(printer_id, _SPEED_BY_NAME[option]),
        # The printer takes a speed only during a job.
        refuse_fn=lambda data: None if data.snapshot.active else "no_job",
    ),
    BambuSelectDescription(
        key="airduct_mode",
        translation_key="airduct_mode",
        entity_category=EntityCategory.CONFIG,
        # The printer sets "laser" itself; it shows, but cannot be chosen.
        options=["cooling", "heating", "laser"],
        value_fn=lambda data: (
            AIRDUCT_MODES.get(data.state.airduct_mode) if data.state.airduct_mode is not None else None
        ),
        select_fn=lambda client, printer_id, option: client.set_airduct_mode(printer_id, option),
        exists_fn=lambda data: data.state.has_exhaust_fan or data.state.supports_chamber_heater,
        refuse_fn=lambda data: "job_running" if data.snapshot.active else None,
    ),
    BambuSelectDescription(
        key="active_nozzle",
        translation_key="active_nozzle",
        options=list(_NOZZLES),
        value_fn=lambda data: _NOZZLE_BY_EXTRUDER.get(data.state.active_extruder),
        select_fn=lambda client, printer_id, option: client.select_extruder(printer_id, _NOZZLES[option]),
        exists_fn=lambda data: data.state.two_nozzles,
        refuse_fn=lambda data: "job_running" if data.snapshot.active else None,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: BambuConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    if not coordinator.allowed(PERMISSION_CONTROL):
        return
    async_add_entities(
        BambuSelect(coordinator, printer_id, description)
        for printer_id, data in coordinator.data.items()
        for description in SELECTS
        if description.exists_fn(data)
    )


class BambuSelect(BambuPrinterEntity, SelectEntity):
    entity_description: BambuSelectDescription

    def __init__(self, coordinator: BambuCoordinator, printer_id: int, description: BambuSelectDescription) -> None:
        super().__init__(coordinator, printer_id, description.key)
        self.entity_description = description

    @property
    def current_option(self) -> str | None:
        return self.entity_description.value_fn(self.printer)

    async def async_select_option(self, option: str) -> None:
        if option == "laser":
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="laser_mode")
        reason = self.entity_description.refuse_fn(self.printer)
        if reason is not None:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key=reason)
        await self.coordinator.async_command(
            self.entity_description.select_fn(self.coordinator.client, self._printer_id, option)
        )
