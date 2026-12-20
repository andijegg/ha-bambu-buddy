"""Sensors: the job, temperatures, filament, AMS units, maintenance, totals."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfLength,
    UnitOfMass,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import AmsUnit, JobResult, PrintStatus, RackNozzle, Tray
from .api.models import EXTRUDER_LEFT, TRAY_EXTERNAL
from .api.plate import PLATE_STATES, PLATE_TYPES
from .api.stages import STAGE_KEYS, stage_key
from .coordinator import BambuConfigEntry, BambuCoordinator, PrinterData, ServerData
from .entity import BambuAmsEntity, BambuPrinterEntity, BambuServerEntity

PARALLEL_UPDATES = 0

type Value = str | int | float | datetime | None


@dataclass(frozen=True, kw_only=True)
class BambuSensorDescription(SensorEntityDescription):
    value_fn: Callable[[PrinterData], Value]
    # Only for printers that have it. Asked once, when the entry is set up.
    exists_fn: Callable[[PrinterData], bool] = lambda data: True
    attributes_fn: Callable[[PrinterData], dict[str, Any] | None] | None = None
    available_offline: bool = False


def _while_active(value: Callable[[PrinterData], Value]) -> Callable[[PrinterData], Value]:
    """A value of the running job: unknown once no job runs."""
    return lambda data: value(data) if data.snapshot.active else None


def _job_values(data: PrinterData) -> bool:
    """Progress and layers also stay readable right after the job."""
    return data.snapshot.active or data.snapshot.status in (
        PrintStatus.FINISHED,
        PrintStatus.CANCELLED,
        PrintStatus.FAILED,
    )


def _result_attributes(data: PrinterData) -> dict[str, Any] | None:
    result = data.snapshot.last_result
    if result is None:
        return None
    return {
        "source": result.source.value,
        "reason": result.reason,
        "job": result.name,
        "started": result.started_at,
        "ended": result.ended_at,
        "duration_seconds": result.duration_seconds,
        "filament_grams": result.filament_grams,
    }


def tray_attributes(tray: Tray | None) -> dict[str, Any] | None:
    """What a slot or spool holder carries, the same for every kind."""
    if tray is None:
        return None
    return {
        "material": tray.material,
        "brand": tray.sub_brand,
        "color": tray.color,
        "remaining": tray.remain,
        "empty": not tray.exists,
        "filament_id": tray.filament_id,
        "nozzle_temp_min": tray.nozzle_temp_min,
        "nozzle_temp_max": tray.nozzle_temp_max,
        "tray_id": tray.global_id,
        "has_chip": tray.tag_uid is not None,
    }


def _nozzle(index: int, field: str) -> Callable[[PrinterData], Value]:
    """Type or diameter of the nozzle Bambuddy lists at `index`."""

    def value(data: PrinterData) -> Value:
        nozzles = data.state.nozzles
        return getattr(nozzles[index], field) if index < len(nozzles) else None

    return value


def _external(tray_id: int) -> Callable[[PrinterData], Tray | None]:
    return lambda data: next((tray for tray in data.state.external_spools if tray.slot == tray_id), None)


def _tray_state(tray: Tray | None) -> str | None:
    if tray is None:
        return None
    return tray.name if tray.exists else "empty"


_TEMPERATURE = {
    "device_class": SensorDeviceClass.TEMPERATURE,
    "native_unit_of_measurement": UnitOfTemperature.CELSIUS,
    "state_class": SensorStateClass.MEASUREMENT,
    "suggested_display_precision": 0,
}
_two = lambda data: data.state.two_nozzles or data.info.nozzle_count > 1  # noqa: E731
_one = lambda data: not _two(data)  # noqa: E731

PRINTER_SENSORS: tuple[BambuSensorDescription, ...] = (
    BambuSensorDescription(
        key="print_status",
        translation_key="print_status",
        device_class=SensorDeviceClass.ENUM,
        options=[status.value for status in PrintStatus],
        value_fn=lambda data: data.snapshot.status.value,
        attributes_fn=lambda data: {"gcode_state": data.snapshot.gcode_state},
        available_offline=True,
    ),
    BambuSensorDescription(
        key="last_result",
        translation_key="last_result",
        device_class=SensorDeviceClass.ENUM,
        options=[result.value for result in JobResult],
        value_fn=lambda data: data.snapshot.last_result.result.value if data.snapshot.last_result else None,
        attributes_fn=_result_attributes,
        available_offline=True,
    ),
    BambuSensorDescription(
        key="stage",
        translation_key="stage",
        device_class=SensorDeviceClass.ENUM,
        options=list(STAGE_KEYS),
        # What the printer is doing, as a fixed word: "paused_user", "changing_filament". Idle outside a job.
        value_fn=lambda data: stage_key(data.state.stage, data.snapshot.active),
        attributes_fn=lambda data: {"number": data.state.stage, "text": data.state.stage_name},
    ),
    BambuSensorDescription(
        key="progress",
        translation_key="progress",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda data: data.state.progress if _job_values(data) else None,
    ),
    BambuSensorDescription(
        key="remaining_time",
        translation_key="remaining_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        value_fn=_while_active(lambda data: data.state.remaining_minutes),
    ),
    BambuSensorDescription(
        key="end_time",
        translation_key="end_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda data: data.end_time,
    ),
    BambuSensorDescription(
        key="current_layer",
        translation_key="current_layer",
        value_fn=lambda data: data.state.layer if _job_values(data) else None,
    ),
    BambuSensorDescription(
        key="total_layers",
        translation_key="total_layers",
        value_fn=lambda data: data.state.total_layers if _job_values(data) else None,
    ),
    BambuSensorDescription(
        key="job_name",
        translation_key="job_name",
        value_fn=lambda data: data.state.job_name if _job_values(data) else None,
    ),
    BambuSensorDescription(
        key="printable_objects",
        translation_key="printable_objects",
        entity_registry_enabled_default=False,
        value_fn=_while_active(lambda data: data.state.printable_objects),
    ),
    # --- temperatures ---------------------------------------------------
    BambuSensorDescription(
        key="nozzle_temperature",
        translation_key="nozzle_temperature",
        value_fn=lambda data: data.state.temperatures.nozzle,
        exists_fn=_one,
        **_TEMPERATURE,
    ),
    # Two nozzles: Bambuddy's `nozzle` is the left one, `nozzle_2` the right.
    BambuSensorDescription(
        key="left_nozzle_temperature",
        translation_key="left_nozzle_temperature",
        value_fn=lambda data: data.state.temperatures.nozzle,
        exists_fn=_two,
        **_TEMPERATURE,
    ),
    BambuSensorDescription(
        key="right_nozzle_temperature",
        translation_key="right_nozzle_temperature",
        value_fn=lambda data: data.state.temperatures.nozzle_2,
        exists_fn=_two,
        **_TEMPERATURE,
    ),
    BambuSensorDescription(
        key="bed_temperature",
        translation_key="bed_temperature",
        value_fn=lambda data: data.state.temperatures.bed,
        **_TEMPERATURE,
    ),
    BambuSensorDescription(
        key="chamber_temperature",
        translation_key="chamber_temperature",
        value_fn=lambda data: data.state.temperatures.chamber,
        exists_fn=lambda data: data.state.temperatures.chamber is not None,
        **_TEMPERATURE,
    ),
    # --- nozzles --------------------------------------------------------
    BambuSensorDescription(
        key="nozzle_type",
        translation_key="nozzle_type",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_nozzle(0, "type"),
        exists_fn=_one,
    ),
    BambuSensorDescription(
        key="nozzle_diameter",
        translation_key="nozzle_diameter",
        entity_category=EntityCategory.DIAGNOSTIC,
        native_unit_of_measurement=UnitOfLength.MILLIMETERS,
        value_fn=_nozzle(0, "diameter"),
        exists_fn=_one,
    ),
    # Bambuddy lists the right nozzle first (extruder 0), then the left.
    BambuSensorDescription(
        key="right_nozzle_type",
        translation_key="right_nozzle_type",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_nozzle(0, "type"),
        exists_fn=_two,
    ),
    BambuSensorDescription(
        key="right_nozzle_diameter",
        translation_key="right_nozzle_diameter",
        entity_category=EntityCategory.DIAGNOSTIC,
        native_unit_of_measurement=UnitOfLength.MILLIMETERS,
        value_fn=_nozzle(0, "diameter"),
        exists_fn=_two,
    ),
    BambuSensorDescription(
        key="left_nozzle_type",
        translation_key="left_nozzle_type",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_nozzle(1, "type"),
        exists_fn=_two,
    ),
    BambuSensorDescription(
        key="left_nozzle_diameter",
        translation_key="left_nozzle_diameter",
        entity_category=EntityCategory.DIAGNOSTIC,
        native_unit_of_measurement=UnitOfLength.MILLIMETERS,
        value_fn=_nozzle(1, "diameter"),
        exists_fn=_two,
    ),
    # --- filament -------------------------------------------------------
    BambuSensorDescription(
        key="active_filament",
        translation_key="active_filament",
        value_fn=lambda data: (
            _tray_state(data.state.tray(data.state.active_tray)) if data.state.active_tray is not None else "none"
        ),
        attributes_fn=lambda data: tray_attributes(data.state.tray(data.state.active_tray)),
    ),
    BambuSensorDescription(
        key="external_spool",
        translation_key="external_spool",
        value_fn=lambda data: _tray_state(_external(TRAY_EXTERNAL)(data)),
        attributes_fn=lambda data: tray_attributes(_external(TRAY_EXTERNAL)(data)),
        exists_fn=lambda data: len(data.state.external_spools) == 1,
    ),
    # Two holders: 254 feeds the left nozzle, 255 the right one.
    BambuSensorDescription(
        key="left_external_spool",
        translation_key="left_external_spool",
        value_fn=lambda data: _tray_state(_external(254)(data)),
        attributes_fn=lambda data: tray_attributes(_external(254)(data)),
        exists_fn=lambda data: len(data.state.external_spools) > 1,
    ),
    BambuSensorDescription(
        key="right_external_spool",
        translation_key="right_external_spool",
        value_fn=lambda data: _tray_state(_external(255)(data)),
        attributes_fn=lambda data: tray_attributes(_external(255)(data)),
        exists_fn=lambda data: len(data.state.external_spools) > 1,
    ),
    # --- the rest -------------------------------------------------------
    BambuSensorDescription(
        key="hotend_fan",
        translation_key="hotend_fan",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.state.fans.get("hotend"),
        exists_fn=lambda data: "hotend" in data.state.fans,
    ),
    BambuSensorDescription(
        key="wifi_signal",
        translation_key="wifi_signal",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.state.wifi_signal,
        exists_fn=lambda data: not data.state.wired_network,
    ),
    BambuSensorDescription(
        key="hms_count",
        translation_key="hms_count",
        entity_category=EntityCategory.DIAGNOSTIC,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: len(data.state.hms_errors),
    ),
)


@dataclass(frozen=True, kw_only=True)
class BambuAmsSensorDescription(SensorEntityDescription):
    value_fn: Callable[[AmsUnit], Value]
    exists_fn: Callable[[AmsUnit, PrinterData], bool] = lambda unit, data: True
    attributes_fn: Callable[[AmsUnit], dict[str, Any] | None] | None = None


def _tray(slot: int) -> Callable[[AmsUnit], Tray | None]:
    return lambda unit: next((tray for tray in unit.trays if tray.slot == slot), None)


AMS_SENSORS: tuple[BambuAmsSensorDescription, ...] = (
    BambuAmsSensorDescription(
        key="humidity",
        translation_key="ams_humidity",
        device_class=SensorDeviceClass.HUMIDITY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda unit: unit.humidity,
        # The AMS Lite has no sensor and reports 0.
        exists_fn=lambda unit, data: not unit.is_lite,
    ),
    BambuAmsSensorDescription(
        key="temperature",
        translation_key="ams_temperature",
        value_fn=lambda unit: unit.temperature,
        exists_fn=lambda unit, data: not unit.is_lite,
        **{**_TEMPERATURE, "suggested_display_precision": 1},
    ),
    BambuAmsSensorDescription(
        key="drying_remaining_time",
        translation_key="drying_remaining_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        value_fn=lambda unit: unit.drying_minutes_left,
        attributes_fn=lambda unit: {"filament": unit.drying_filament},
        exists_fn=lambda unit, data: (
            (data.state.supports_drying or data.state.drying_screen_only) and unit.ams_type in (3, 4)
        ),
    ),
    BambuAmsSensorDescription(
        key="drying_temperature",
        translation_key="drying_temperature",
        value_fn=lambda unit: unit.drying_target_temperature,
        exists_fn=lambda unit, data: (
            (data.state.supports_drying or data.state.drying_screen_only) and unit.ams_type in (3, 4)
        ),
        **_TEMPERATURE,
    ),
    BambuAmsSensorDescription(
        key="connected_nozzle",
        translation_key="connected_nozzle",
        device_class=SensorDeviceClass.ENUM,
        options=["left", "right"],
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda unit: None if unit.extruder is None else "left" if unit.extruder == EXTRUDER_LEFT else "right",
        exists_fn=lambda unit, data: unit.extruder is not None,
    ),
    *(
        BambuAmsSensorDescription(
            key=f"tray_{slot + 1}",
            translation_key=f"tray_{slot + 1}",
            value_fn=lambda unit, slot=slot: _tray_state(_tray(slot)(unit)),
            attributes_fn=lambda unit, slot=slot: tray_attributes(_tray(slot)(unit)),
            exists_fn=lambda unit, data, slot=slot: _tray(slot)(unit) is not None,
        )
        for slot in range(4)
    ),
)


@dataclass(frozen=True, kw_only=True)
class BambuServerSensorDescription(SensorEntityDescription):
    value_fn: Callable[[ServerData], Value]
    exists_fn: Callable[[ServerData], bool] = lambda data: True
    attributes_fn: Callable[[ServerData], dict[str, Any] | None] | None = None


def _stat(field: str) -> Callable[[ServerData], Value]:
    return lambda data: getattr(data.statistics, field) if data.statistics else None


_has_stats = lambda data: data.statistics is not None  # noqa: E731

SERVER_SENSORS: tuple[BambuServerSensorDescription, ...] = (
    BambuServerSensorDescription(
        key="total_prints",
        translation_key="total_prints",
        state_class=SensorStateClass.TOTAL,
        value_fn=_stat("total_prints"),
        exists_fn=_has_stats,
    ),
    BambuServerSensorDescription(
        key="successful_prints",
        translation_key="successful_prints",
        state_class=SensorStateClass.TOTAL,
        value_fn=_stat("successful_prints"),
        exists_fn=_has_stats,
    ),
    BambuServerSensorDescription(
        key="failed_prints",
        translation_key="failed_prints",
        state_class=SensorStateClass.TOTAL,
        value_fn=_stat("failed_prints"),
        exists_fn=_has_stats,
    ),
    BambuServerSensorDescription(
        key="cancelled_prints",
        translation_key="cancelled_prints",
        state_class=SensorStateClass.TOTAL,
        value_fn=_stat("cancelled_prints"),
        exists_fn=_has_stats,
    ),
    BambuServerSensorDescription(
        key="print_hours_total",
        translation_key="print_hours_total",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL,
        value_fn=_stat("print_hours"),
        exists_fn=_has_stats,
    ),
    BambuServerSensorDescription(
        key="filament_used",
        translation_key="filament_used",
        device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.GRAMS,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=0,
        value_fn=_stat("filament_grams"),
        exists_fn=_has_stats,
    ),
    BambuServerSensorDescription(
        key="queue",
        translation_key="queue",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: len(data.waiting()) if data.queue is not None else None,
        attributes_fn=lambda data: {"items": [_queue_item(item) for item in data.waiting()]},
        exists_fn=lambda data: data.queue is not None,
    ),
)


def _queue_item(item: Any) -> dict[str, Any]:
    return {
        "id": item.id,
        "printer_id": item.printer_id,
        "name": item.name,
        "status": item.status,
        "position": item.position,
        "print_seconds": item.print_seconds,
        "scheduled": item.scheduled,
        "waiting_reason": item.waiting_reason,
        "manual_start": item.manual_start,
        "plate": item.plate,
    }


async def async_setup_entry(
    hass: HomeAssistant, entry: BambuConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    server = coordinator.server.data
    entities: list[SensorEntity] = []
    for printer_id, data in coordinator.data.items():
        # A printer that is off at setup shows nothing to decide by: it gets
        # the sensors every printer has, the rest after a reload.
        entities.extend(
            BambuSensor(coordinator, printer_id, description)
            for description in PRINTER_SENSORS
            if description.exists_fn(data)
        )
        for unit in data.state.ams:
            entities.extend(
                BambuAmsSensor(coordinator, printer_id, unit.id, description)
                for description in AMS_SENSORS
                if description.exists_fn(unit, data)
            )
        entities.extend(
            BambuRackSensor(coordinator, printer_id, nozzle.id) for nozzle in data.state.nozzle_rack if nozzle.in_rack
        )
        if coordinator.plate_ai:
            entities.append(BambuPlateSensor(coordinator, printer_id))
            entities.append(BambuPlateTypeSensor(coordinator, printer_id))
        if printer_id in server.maintenance:
            entities.append(BambuMaintenanceSensor(coordinator, printer_id))
            entities.append(BambuPrintHoursSensor(coordinator, printer_id))
        if server.queue is not None:
            entities.append(BambuPrinterQueueSensor(coordinator, printer_id))
    entities.extend(
        BambuServerSensor(coordinator, description) for description in SERVER_SENSORS if description.exists_fn(server)
    )
    async_add_entities(entities)


class BambuSensor(BambuPrinterEntity, SensorEntity):
    entity_description: BambuSensorDescription

    def __init__(self, coordinator: BambuCoordinator, printer_id: int, description: BambuSensorDescription) -> None:
        super().__init__(coordinator, printer_id, description.key)
        self.entity_description = description
        self._available_offline = description.available_offline

    @property
    def native_value(self) -> Value:
        return self.entity_description.value_fn(self.printer)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attributes_fn is None:
            return None
        return self.entity_description.attributes_fn(self.printer)


class BambuPlateSensor(BambuPrinterEntity, SensorEntity):
    """What the model saw on the plate at its last look."""

    _attr_translation_key = "plate"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(PLATE_STATES)
    _available_offline = True

    def __init__(self, coordinator: BambuCoordinator, printer_id: int) -> None:
        super().__init__(coordinator, printer_id, "plate")

    @property
    def native_value(self) -> str | None:
        view = self.coordinator.plate_views.get(self._printer_id)
        return view.plate if view else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        view = self.coordinator.plate_views.get(self._printer_id)
        if view is None:
            return None
        return {"confidence": view.confidence, "note": view.note, "looked_at": view.at}


class BambuPlateTypeSensor(BambuPrinterEntity, SensorEntity):
    """What is mounted as the bed, as the model saw it."""

    _attr_translation_key = "plate_type"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(PLATE_TYPES)
    _available_offline = True

    def __init__(self, coordinator: BambuCoordinator, printer_id: int) -> None:
        super().__init__(coordinator, printer_id, "plate_type")

    @property
    def native_value(self) -> str | None:
        view = self.coordinator.plate_views.get(self._printer_id)
        return view.plate_type if view else None


class BambuAmsSensor(BambuAmsEntity, SensorEntity):
    entity_description: BambuAmsSensorDescription

    def __init__(
        self, coordinator: BambuCoordinator, printer_id: int, ams_id: int, description: BambuAmsSensorDescription
    ) -> None:
        super().__init__(coordinator, printer_id, ams_id, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Value:
        unit = self.unit
        return self.entity_description.value_fn(unit) if unit is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        unit = self.unit
        if unit is None or self.entity_description.attributes_fn is None:
            return None
        return self.entity_description.attributes_fn(unit)


class BambuRackSensor(BambuPrinterEntity, SensorEntity):
    """A place in the nozzle rack: which nozzle sits there."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: BambuCoordinator, printer_id: int, nozzle_id: int) -> None:
        super().__init__(coordinator, printer_id, f"nozzle_rack_{nozzle_id}")
        self._nozzle_id = nozzle_id
        nozzle = self._nozzle
        self._attr_translation_key = "nozzle_rack"
        self._attr_translation_placeholders = {"place": str(nozzle.place if nozzle else nozzle_id)}

    @property
    def _nozzle(self) -> RackNozzle | None:
        return next((n for n in self.printer.state.nozzle_rack if n.id == self._nozzle_id), None)

    @property
    def native_value(self) -> str | None:
        nozzle = self._nozzle
        return (nozzle.label or "empty") if nozzle is not None else "empty"

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        nozzle = self._nozzle
        if nozzle is None:
            return None
        return {
            "type": nozzle.type,
            "diameter": nozzle.diameter,
            "print_hours": nozzle.print_hours,
            "max_temperature": nozzle.max_temperature,
            "serial": nozzle.serial,
            "filament_color": nozzle.filament_color,
            "filament_id": nozzle.filament_id,
        }


class BambuMaintenanceSensor(BambuServerEntity, SensorEntity):
    """Whether the printer's maintenance is due, as Bambuddy keeps it."""

    _attr_translation_key = "maintenance"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["ok", "due_soon", "overdue"]
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: BambuCoordinator, printer_id: int) -> None:
        super().__init__(coordinator, "maintenance", printer_id)

    @property
    def native_value(self) -> str | None:
        maintenance = self.server.maintenance.get(self._printer_id)
        return maintenance.state if maintenance else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        maintenance = self.server.maintenance.get(self._printer_id)
        if maintenance is None:
            return None
        return {
            "due_count": sum(task.due for task in maintenance.tasks),
            "due_soon_count": sum(task.due_soon for task in maintenance.tasks),
            "tasks": [
                {
                    "id": task.id,
                    "name": task.name,
                    "due": task.due,
                    "due_soon": task.due_soon,
                    "left": round(task.left, 1) if task.left is not None else None,
                    "unit": task.unit,
                    "interval": task.interval,
                    "last_done": task.last_done,
                }
                for task in maintenance.tasks
            ],
        }


class BambuPrintHoursSensor(BambuServerEntity, SensorEntity):
    _attr_translation_key = "print_hours"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.HOURS
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_suggested_display_precision = 0
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: BambuCoordinator, printer_id: int) -> None:
        super().__init__(coordinator, "print_hours", printer_id)

    @property
    def native_value(self) -> float | None:
        maintenance = self.server.maintenance.get(self._printer_id)
        return maintenance.print_hours if maintenance else None


class BambuPrinterQueueSensor(BambuServerEntity, SensorEntity):
    """How many jobs wait in Bambuddy's queue for this printer."""

    _attr_translation_key = "printer_queue"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: BambuCoordinator, printer_id: int) -> None:
        super().__init__(coordinator, "queue", printer_id)

    @property
    def native_value(self) -> int | None:
        return len(self.server.waiting(self._printer_id)) if self.server.queue is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"items": [_queue_item(item) for item in self.server.waiting(self._printer_id)]}


class BambuServerSensor(BambuServerEntity, SensorEntity):
    entity_description: BambuServerSensorDescription

    def __init__(self, coordinator: BambuCoordinator, description: BambuServerSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Value:
        return self.entity_description.value_fn(self.server)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attributes_fn is None:
            return None
        return self.entity_description.attributes_fn(self.server)
