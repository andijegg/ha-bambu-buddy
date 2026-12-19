"""Yes/no: printing, online, door, plate, messages, AMS drying."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import BambuConfigEntry, BambuCoordinator, PrinterData
from .entity import BambuAmsEntity, BambuPrinterEntity, BambuServerEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class BambuBinarySensorDescription(BinarySensorEntityDescription):
    is_on_fn: Callable[[PrinterData], bool | None]
    exists_fn: Callable[[PrinterData], bool] = lambda data: True
    attributes_fn: Callable[[PrinterData], dict[str, Any] | None] | None = None
    available_offline: bool = False


BINARY_SENSORS: tuple[BambuBinarySensorDescription, ...] = (
    # On while a job is prepared, printed or paused: never for a job that
    # was cancelled or has failed.
    BambuBinarySensorDescription(
        key="printing",
        translation_key="printing",
        device_class=BinarySensorDeviceClass.RUNNING,
        is_on_fn=lambda data: data.snapshot.active,
        available_offline=True,
    ),
    BambuBinarySensorDescription(
        key="online",
        translation_key="online",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda data: data.state.connected,
        available_offline=True,
    ),
    BambuBinarySensorDescription(
        key="door",
        translation_key="door",
        device_class=BinarySensorDeviceClass.DOOR,
        is_on_fn=lambda data: data.state.door_open,
        exists_fn=lambda data: data.state.door_open is not None,
    ),
    BambuBinarySensorDescription(
        key="plate_clear_needed",
        translation_key="plate_clear_needed",
        device_class=BinarySensorDeviceClass.PROBLEM,
        is_on_fn=lambda data: data.state.awaiting_plate_clear,
    ),
    BambuBinarySensorDescription(
        key="hms_errors",
        translation_key="hms_errors",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda data: bool(data.state.hms_errors),
    ),
    BambuBinarySensorDescription(
        key="timelapse",
        translation_key="timelapse",
        entity_registry_enabled_default=False,
        is_on_fn=lambda data: data.state.timelapse,
        exists_fn=lambda data: data.state.timelapse is not None,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: BambuConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    entities: list[BinarySensorEntity] = []
    for printer_id, data in coordinator.data.items():
        entities.extend(
            BambuBinarySensor(coordinator, printer_id, description)
            for description in BINARY_SENSORS
            if description.exists_fn(data)
        )
        for unit in data.state.ams:
            entities.append(BambuAmsActive(coordinator, printer_id, unit.id))
            if (data.state.supports_drying or data.state.drying_screen_only) and unit.ams_type in (3, 4):
                entities.append(BambuAmsDrying(coordinator, printer_id, unit.id))
    if coordinator.server.data.cloud is not None:
        entities.append(BambuCloudConnected(coordinator))
    async_add_entities(entities)


class BambuBinarySensor(BambuPrinterEntity, BinarySensorEntity):
    entity_description: BambuBinarySensorDescription

    def __init__(
        self, coordinator: BambuCoordinator, printer_id: int, description: BambuBinarySensorDescription
    ) -> None:
        super().__init__(coordinator, printer_id, description.key)
        self.entity_description = description
        self._available_offline = description.available_offline

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.is_on_fn(self.printer)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.key == "hms_errors":
            # `text` and `code` are the first message's, for automations that say or send one line.
            errors = self.coordinator.hms_errors(self._printer_id)
            first = errors[0] if errors else {}
            return {"count": len(errors), "text": first.get("text"), "code": first.get("code"), "errors": errors}
        if self.entity_description.attributes_fn is None:
            return None
        return self.entity_description.attributes_fn(self.printer)


class BambuAmsActive(BambuAmsEntity, BinarySensorEntity):
    """On while the printer feeds from this unit."""

    _attr_translation_key = "ams_active"

    def __init__(self, coordinator: BambuCoordinator, printer_id: int, ams_id: int) -> None:
        super().__init__(coordinator, printer_id, ams_id, "active")

    @property
    def is_on(self) -> bool | None:
        unit = self.unit
        return unit.holds(self.printer.state.active_tray) if unit is not None else None


class BambuAmsDrying(BambuAmsEntity, BinarySensorEntity):
    _attr_translation_key = "ams_drying"
    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(self, coordinator: BambuCoordinator, printer_id: int, ams_id: int) -> None:
        super().__init__(coordinator, printer_id, ams_id, "drying")

    @property
    def is_on(self) -> bool | None:
        unit = self.unit
        return unit.drying if unit is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """What the card's drying dialog needs: the unit's limit and whether
        this printer takes the start from afar at all."""
        state = self.printer.state
        unit = self.unit
        return {
            "max_temperature": 85 if unit is not None and unit.ams_type == 4 else 65,
            "remote_start": state.supports_drying,
            "while_printing": state.drying_while_printing,
        }


class BambuCloudConnected(BambuServerEntity, BinarySensorEntity):
    """Whether Bambuddy holds a working Bambu account for the key's owner:
    MakerWorld needs it."""

    _attr_translation_key = "cloud_connected"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: BambuCoordinator) -> None:
        super().__init__(coordinator, "cloud_connected")

    @property
    def is_on(self) -> bool | None:
        cloud = self.server.cloud
        return (cloud.connected and not cloud.expired) if cloud is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        cloud = self.server.cloud
        if cloud is None:
            return None
        return {"sign_in_expired": cloud.expired, "makerworld_download": cloud.can_download}
