"""Target temperatures of nozzle, bed and chamber."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberEntityDescription, NumberMode
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import BambuClient
from .api.models import EXTRUDER_LEFT, EXTRUDER_RIGHT
from .const import PERMISSION_CONTROL
from .coordinator import BambuConfigEntry, BambuCoordinator, PrinterData
from .entity import BambuPrinterEntity

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class BambuNumberDescription(NumberEntityDescription):
    value_fn: Callable[[PrinterData], float | None]
    set_fn: Callable[[BambuClient, int, int], Awaitable[None]]
    exists_fn: Callable[[PrinterData], bool] = lambda data: True


_two = lambda data: data.state.two_nozzles or data.info.nozzle_count > 1  # noqa: E731

NUMBERS: tuple[BambuNumberDescription, ...] = (
    BambuNumberDescription(
        key="nozzle_target_temperature",
        translation_key="nozzle_target_temperature",
        native_max_value=320,
        value_fn=lambda data: data.state.temperatures.nozzle_target,
        set_fn=lambda client, printer_id, value: client.set_nozzle_temperature(printer_id, value),
        exists_fn=lambda data: not _two(data),
    ),
    # Status: `nozzle` is the left one. Command: extruder 1 is the left one.
    BambuNumberDescription(
        key="left_nozzle_target_temperature",
        translation_key="left_nozzle_target_temperature",
        native_max_value=320,
        value_fn=lambda data: data.state.temperatures.nozzle_target,
        set_fn=lambda client, printer_id, value: client.set_nozzle_temperature(printer_id, value, EXTRUDER_LEFT),
        exists_fn=_two,
    ),
    BambuNumberDescription(
        key="right_nozzle_target_temperature",
        translation_key="right_nozzle_target_temperature",
        native_max_value=320,
        value_fn=lambda data: data.state.temperatures.nozzle_2_target,
        set_fn=lambda client, printer_id, value: client.set_nozzle_temperature(printer_id, value, EXTRUDER_RIGHT),
        exists_fn=_two,
    ),
    BambuNumberDescription(
        key="bed_target_temperature",
        translation_key="bed_target_temperature",
        native_max_value=120,
        value_fn=lambda data: data.state.temperatures.bed_target,
        set_fn=lambda client, printer_id, value: client.set_bed_temperature(printer_id, value),
    ),
    BambuNumberDescription(
        key="chamber_target_temperature",
        translation_key="chamber_target_temperature",
        native_max_value=65,
        value_fn=lambda data: data.state.temperatures.chamber_target,
        set_fn=lambda client, printer_id, value: client.set_chamber_temperature(printer_id, value),
        exists_fn=lambda data: data.state.supports_chamber_heater,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: BambuConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    if not coordinator.allowed(PERMISSION_CONTROL):
        return
    async_add_entities(
        BambuNumber(coordinator, printer_id, description)
        for printer_id, data in coordinator.data.items()
        for description in NUMBERS
        if description.exists_fn(data)
    )


class BambuNumber(BambuPrinterEntity, NumberEntity):
    """0 turns the heater off."""

    entity_description: BambuNumberDescription
    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_native_min_value = 0
    _attr_native_step = 1
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator: BambuCoordinator, printer_id: int, description: BambuNumberDescription) -> None:
        super().__init__(coordinator, printer_id, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float | None:
        return self.entity_description.value_fn(self.printer)

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_command(
            self.entity_description.set_fn(self.coordinator.client, self._printer_id, round(value))
        )
