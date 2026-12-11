"""Switches: the printer's own detections, and the AMS filament backup."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import PERMISSION_CONTROL
from .coordinator import BambuConfigEntry, BambuCoordinator
from .entity import BambuPrinterEntity

PARALLEL_UPDATES = 1

# The name in the status -> (our key, the name Bambuddy's command takes).
# Only what the command accepts; the status knows a few more.
PRINT_OPTIONS = {
    "printing_monitor": ("ai_monitoring", "printing_monitor"),
    "spaghetti_detector": ("spaghetti_detection", "spaghetti_detector"),
    "first_layer_inspector": ("first_layer_inspection", "first_layer_inspector"),
    "buildplate_marker_detector": ("build_plate_detection", "buildplate_marker_detector"),
    "pileup_detector": ("pileup_detection", "pileup_detector"),
    "nozzle_clumping_detector": ("clumping_detection", "clump_detector"),
    "airprint_detector": ("air_printing_detection", "airprint_detector"),
    "auto_recovery_step_loss": ("step_loss_recovery", "auto_recovery_step_loss"),
    "allow_skip_parts": ("allow_skip_objects", "allow_skip_parts"),
}


async def async_setup_entry(
    hass: HomeAssistant, entry: BambuConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    if not coordinator.allowed(PERMISSION_CONTROL):
        return
    entities: list[SwitchEntity] = []
    for printer_id, data in coordinator.data.items():
        entities.extend(
            BambuPrintOption(coordinator, printer_id, name)
            for name in PRINT_OPTIONS
            if name in data.state.print_options
        )
        if data.state.ams and data.state.ams_filament_backup is not None:
            entities.append(BambuAmsBackup(coordinator, printer_id))
    async_add_entities(entities)


class BambuPrintOption(BambuPrinterEntity, SwitchEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: BambuCoordinator, printer_id: int, name: str) -> None:
        key, self._command = PRINT_OPTIONS[name]
        super().__init__(coordinator, printer_id, key)
        self._name = name
        self._attr_translation_key = key

    @property
    def is_on(self) -> bool | None:
        return self.printer.state.print_options.get(self._name)

    async def _async_set(self, enabled: bool) -> None:
        await self.coordinator.async_command(
            self.coordinator.client.set_print_option(self._printer_id, self._command, enabled)
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_set(False)


class BambuAmsBackup(BambuPrinterEntity, SwitchEntity):
    """With a spool out, the printer goes on with a matching one."""

    _attr_translation_key = "ams_filament_backup"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: BambuCoordinator, printer_id: int) -> None:
        super().__init__(coordinator, printer_id, "ams_filament_backup")

    @property
    def is_on(self) -> bool | None:
        return self.printer.state.ams_filament_backup

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_command(self.coordinator.client.set_ams_backup(self._printer_id, True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_command(self.coordinator.client.set_ams_backup(self._printer_id, False))
