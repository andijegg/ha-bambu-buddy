"""Buttons: pause, resume, stop, plate cleared, messages, refresh, drying."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import BambuClient
from .const import DOMAIN, PERMISSION_CONTROL
from .coordinator import BambuConfigEntry, BambuCoordinator, PrinterData
from .entity import BambuAmsEntity, BambuPrinterEntity

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class BambuButtonDescription(ButtonEntityDescription):
    press_fn: Callable[[BambuClient, int], Awaitable[None]]
    # Why the button does nothing right now; None when it may act.
    refuse_fn: Callable[[PrinterData], str | None] = lambda data: None


def _needs(state: str, reason: str) -> Callable[[PrinterData], str | None]:
    return lambda data: None if data.state.gcode_state == state else reason


BUTTONS: tuple[BambuButtonDescription, ...] = (
    BambuButtonDescription(
        key="pause",
        translation_key="pause",
        press_fn=lambda client, printer_id: client.pause(printer_id),
        refuse_fn=_needs("RUNNING", "not_printing"),
    ),
    BambuButtonDescription(
        key="resume",
        translation_key="resume",
        press_fn=lambda client, printer_id: client.resume(printer_id),
        refuse_fn=_needs("PAUSE", "not_paused"),
    ),
    BambuButtonDescription(
        key="stop",
        translation_key="stop",
        press_fn=lambda client, printer_id: client.stop(printer_id),
        refuse_fn=lambda data: None if data.snapshot.active else "no_job",
    ),
    BambuButtonDescription(
        key="clear_hms",
        translation_key="clear_hms",
        entity_category=EntityCategory.DIAGNOSTIC,
        press_fn=lambda client, printer_id: client.clear_hms(printer_id),
    ),
    BambuButtonDescription(
        key="refresh",
        translation_key="refresh",
        entity_category=EntityCategory.DIAGNOSTIC,
        press_fn=lambda client, printer_id: client.refresh_status(printer_id),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: BambuConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    if not coordinator.allowed(PERMISSION_CONTROL):
        return
    entities: list[ButtonEntity] = []
    for printer_id, data in coordinator.data.items():
        entities.extend(BambuButton(coordinator, printer_id, description) for description in BUTTONS)
        entities.append(BambuPlateCleared(coordinator, printer_id))
        if coordinator.plate_ai:
            entities.append(BambuCheckPlate(coordinator, printer_id))
        entities.extend(
            BambuStopDrying(coordinator, printer_id, unit.id)
            for unit in data.state.ams
            if data.state.supports_drying and unit.ams_type in (3, 4)
        )
    async_add_entities(entities)


class BambuButton(BambuPrinterEntity, ButtonEntity):
    entity_description: BambuButtonDescription

    def __init__(self, coordinator: BambuCoordinator, printer_id: int, description: BambuButtonDescription) -> None:
        super().__init__(coordinator, printer_id, description.key)
        self.entity_description = description

    async def async_press(self) -> None:
        reason = self.entity_description.refuse_fn(self.printer)
        if reason is not None:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key=reason)
        await self.coordinator.async_command(
            self.entity_description.press_fn(self.coordinator.client, self._printer_id)
        )


class BambuPlateCleared(BambuPrinterEntity, ButtonEntity):
    """The plate is empty: the finished, cancelled or failed job is put
    away, and Bambuddy's queue may start the next one."""

    _attr_translation_key = "plate_cleared"

    def __init__(self, coordinator: BambuCoordinator, printer_id: int) -> None:
        super().__init__(coordinator, printer_id, "plate_cleared")

    async def async_press(self) -> None:
        if self.printer.snapshot.active:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="job_running")
        if self.printer.state.awaiting_plate_clear:
            await self.coordinator.async_command(self.coordinator.client.clear_plate(self._printer_id))
        await self.coordinator.async_acknowledge(self._printer_id)


class BambuCheckPlate(BambuPrinterEntity, ButtonEntity):
    """Looks at the plate now, whatever the printer is doing."""

    _attr_translation_key = "check_plate"

    def __init__(self, coordinator: BambuCoordinator, printer_id: int) -> None:
        super().__init__(coordinator, printer_id, "check_plate")

    async def async_press(self) -> None:
        if await self.coordinator.async_check_plate(self._printer_id) is None:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_plate_view")


class BambuStopDrying(BambuAmsEntity, ButtonEntity):
    _attr_translation_key = "stop_drying"

    def __init__(self, coordinator: BambuCoordinator, printer_id: int, ams_id: int) -> None:
        super().__init__(coordinator, printer_id, ams_id, "stop_drying")

    async def async_press(self) -> None:
        await self.coordinator.async_command(self.coordinator.client.stop_drying(self._printer_id, self._ams_id))
