"""What Bambuddy reports, as typed objects.

Every parser is tolerant: a field Bambuddy leaves out or sends as null becomes
None, never an exception. Bambuddy has no stable API promise, so a new or
missing field must not take the integration down.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

# tray_now / tray ids of the firmware
TRAY_EXTERNAL = 254
TRAY_NONE = 255
# AMS HT units count from here.
AMS_HT_FIRST_ID = 128
# `ams_type` as the printer reports it.
AMS_MODELS = {1: "AMS", 2: "AMS Lite", 3: "AMS 2 Pro", 4: "AMS HT", 5: "AMS Lite"}
# The AMS Lite reports 2 on the A1 and A1 mini and 5 on the A2L. It has no sensors and cannot dry.
AMS_LITE_TYPES = (2, 5)
# Extruder numbers of two-nozzle printers.
EXTRUDER_RIGHT = 0
EXTRUDER_LEFT = 1
# Ids at or above this are places in the nozzle rack; below, on the toolhead.
RACK_FIRST_ID = 16
SPEED_LEVELS = {1: "silent", 2: "standard", 3: "sport", 4: "ludicrous"}
AIRDUCT_MODES = {0: "cooling", 1: "heating", 2: "laser"}


def _int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _bool(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


# our name -> Bambuddy's status field
_FAN_FIELDS = {
    "part": "cooling_fan_speed",
    "aux": "big_fan1_speed",
    "chamber": "big_fan2_speed",
    "hotend": "heatbreak_fan_speed",
    "aux2": "left_aux_fan_speed",
}


def _str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def parse_time(value: Any) -> datetime | None:
    """Bambuddy's timestamps: ISO, with or without zone. Without one it is UTC."""
    text = _str(value)
    if text is None:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class PrinterInfo:
    """A printer as Bambuddy lists it."""

    id: int
    name: str
    serial: str | None
    model: str | None
    location: str | None
    nozzle_count: int
    is_active: bool

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> PrinterInfo:
        return cls(
            id=int(data["id"]),
            name=_str(data.get("name")) or f"Printer {data['id']}",
            serial=_str(data.get("serial_number")),
            model=_str(data.get("model")),
            location=_str(data.get("location")),
            nozzle_count=_int(data.get("nozzle_count")) or 1,
            is_active=bool(data.get("is_active", True)),
        )


@dataclass(frozen=True, slots=True)
class Temperatures:
    """Degrees Celsius. On two-nozzle printers `nozzle` is the left one and
    `nozzle_2` the right one."""

    nozzle: float | None = None
    nozzle_target: float | None = None
    nozzle_2: float | None = None
    nozzle_2_target: float | None = None
    bed: float | None = None
    bed_target: float | None = None
    chamber: float | None = None
    chamber_target: float | None = None

    @classmethod
    def from_api(cls, data: dict[str, Any] | None) -> Temperatures:
        data = data or {}
        return cls(**{name: _float(data.get(name)) for name in cls.__dataclass_fields__})


@dataclass(frozen=True, slots=True)
class Tray:
    """One slot of an AMS unit, or an external spool holder."""

    ams_id: int | None
    slot: int
    exists: bool
    material: str | None
    sub_brand: str | None
    color: str | None
    remain: int | None
    filament_id: str | None
    tag_uid: str | None
    nozzle_temp_min: int | None
    nozzle_temp_max: int | None

    @classmethod
    def from_api(cls, data: dict[str, Any], ams_id: int | None) -> Tray:
        material = _str(data.get("tray_type"))
        remain = _int(data.get("remain"))
        exists = data.get("exists")
        return cls(
            ams_id=ams_id,
            slot=_int(data.get("id")) or 0,
            # External holders report no `exists`: a material means a spool.
            exists=bool(exists) if exists is not None else material is not None,
            material=material,
            sub_brand=_str(data.get("tray_sub_brands")),
            color=_color(data.get("tray_color")),
            # -1: the spool has no chip, the printer cannot tell.
            # An external holder (no AMS) cannot tell either: its 0 means nothing.
            remain=remain if remain is not None and remain >= 0 and material and ams_id is not None else None,
            filament_id=_str(data.get("tray_info_idx")),
            tag_uid=_str(data.get("tag_uid")),
            nozzle_temp_min=_int(data.get("nozzle_temp_min")) or None,
            nozzle_temp_max=_int(data.get("nozzle_temp_max")) or None,
        )

    @property
    def name(self) -> str | None:
        """What is loaded, as a person would say it: "PLA Basic", else "PETG"."""
        if not self.exists:
            return None
        return self.sub_brand or self.material

    @property
    def global_id(self) -> int:
        """The number `tray_now` and the load command use for this slot."""
        if self.ams_id is None:
            return self.slot
        if self.ams_id >= AMS_HT_FIRST_ID:
            return self.ams_id
        return self.ams_id * 4 + self.slot


def _color(value: Any) -> str | None:
    """RRGGBBAA as the printer sends it -> #RRGGBB; fully transparent is none."""
    text = _str(value)
    if text is None or len(text) < 6:
        return None
    if len(text) >= 8 and text[6:8] == "00":
        return None
    return "#" + text[:6].upper()


@dataclass(frozen=True, slots=True)
class AmsUnit:
    """An AMS, AMS 2 Pro, AMS Lite or AMS HT."""

    id: int
    is_ht: bool
    serial: str | None
    module_type: str | None
    firmware: str | None
    humidity: int | None
    temperature: float | None
    trays: tuple[Tray, ...]
    drying: bool
    drying_minutes_left: int | None
    drying_target_temperature: int | None
    drying_filament: str | None
    # 0 = right nozzle, 1 = left nozzle; None on one-nozzle printers.
    extruder: int | None = None
    ams_type: int | None = None

    @classmethod
    def from_api(cls, data: dict[str, Any], extruder: int | None = None) -> AmsUnit:
        ams_id = _int(data.get("id")) or 0
        dry_left = _int(data.get("dry_time")) or 0
        return cls(
            id=ams_id,
            is_ht=bool(data.get("is_ams_ht")) or ams_id >= AMS_HT_FIRST_ID,
            serial=_str(data.get("serial_number")),
            module_type=_str(data.get("module_type")),
            firmware=_str(data.get("sw_ver")),
            humidity=_int(data.get("humidity")),
            temperature=_float(data.get("temp")),
            trays=tuple(Tray.from_api(tray, ams_id) for tray in data.get("tray") or []),
            drying=dry_left > 0,
            drying_minutes_left=dry_left if dry_left > 0 else None,
            drying_target_temperature=_int(data.get("dry_target_temp")) if dry_left > 0 else None,
            drying_filament=_str(data.get("dry_filament")) if dry_left > 0 else None,
            extruder=extruder,
            ams_type=_int(data.get("ams_type")),
        )

    @property
    def model(self) -> str:
        """The unit's product name."""
        return AMS_MODELS.get(self.ams_type or 0) or ("AMS HT" if self.is_ht else "AMS")

    @property
    def is_lite(self) -> bool:
        """An AMS Lite: no humidity or temperature sensor, no drying."""
        return self.ams_type in AMS_LITE_TYPES

    def holds(self, global_tray_id: int | None) -> bool:
        """Whether the tray the printer feeds from sits in this unit."""
        return global_tray_id is not None and any(tray.global_id == global_tray_id for tray in self.trays)

    @property
    def letter(self) -> str:
        """A, B, C ... counted within its kind, as the printer labels them."""
        index = self.id - AMS_HT_FIRST_ID if self.id >= AMS_HT_FIRST_ID else self.id
        return chr(ord("A") + index) if 0 <= index < 26 else str(index)

    @property
    def label(self) -> str:
        return f"AMS HT {self.letter}" if self.is_ht else f"AMS {self.letter}"


# "AMS / AMS HT <unit> slot <n>: feed resistance is too high" (xxxx-2n00-0002-0025). With the Filament Track Switch
# on the H2C the assist motors report it on almost every filament change while the print carries on. The printer has
# no switch for it, so it is left out here: no entity, no card and no automation sees it (Andi, 06.12.2026).
_FEED_RESISTANCE = re.compile(r"(07|18)[0-9A-F]{2}2[0-9A-F]0000020025")


def _is_muted(data: dict[str, Any]) -> bool:
    code = "".join(ch for ch in str(data.get("full_code") or "").upper() if ch in "0123456789ABCDEF")
    return bool(_FEED_RESISTANCE.fullmatch(code))


@dataclass(frozen=True, slots=True)
class HmsError:
    code: str | None
    severity: int | None
    description: str | None

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> HmsError:
        return cls(
            code=_str(data.get("full_code")) or _str(data.get("code")),
            severity=_int(data.get("severity")),
            description=_str(data.get("description")),
        )


@dataclass(frozen=True, slots=True)
class Nozzle:
    type: str | None
    diameter: float | None

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Nozzle:
        return cls(type=_str(data.get("nozzle_type")), diameter=_float(data.get("nozzle_diameter")))


@dataclass(frozen=True, slots=True)
class RackNozzle:
    """A nozzle of a printer with a nozzle rack: on the toolhead or in a place
    of the rack."""

    id: int
    type: str | None
    diameter: float | None
    print_hours: float | None
    max_temperature: int | None
    serial: str | None
    filament_color: str | None
    filament_id: str | None

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> RackNozzle:
        seconds = _int(data.get("print_time_s"))
        serial = _str(data.get("serial_number"))
        return cls(
            id=_int(data.get("id")) or 0,
            type=_str(data.get("nozzle_type")),
            diameter=_float(data.get("nozzle_diameter")),
            print_hours=round(seconds / 3600, 1) if seconds is not None else None,
            max_temperature=_int(data.get("max_temp")) or None,
            serial=serial if serial != "N/A" else None,
            filament_color=_color(data.get("filament_color")),
            filament_id=_str(data.get("filament_id")),
        )

    @property
    def in_rack(self) -> bool:
        return self.id >= RACK_FIRST_ID

    @property
    def place(self) -> int:
        """1, 2, 3 ... as counted on the rack."""
        return self.id - RACK_FIRST_ID + 1

    @property
    def label(self) -> str | None:
        """ "HS01 0.4": the code and the diameter."""
        if self.type is None and self.diameter is None:
            return None
        return " ".join(part for part in (self.type, f"{self.diameter:g}" if self.diameter else None) if part)


@dataclass(frozen=True, slots=True)
class PrinterState:
    """`GET /printers/{id}/status`, reduced to what the integration uses.
    `raw` keeps the whole answer for diagnostics and for later fields."""

    id: int
    name: str | None
    connected: bool
    gcode_state: str | None
    job_name: str | None
    progress: float | None
    remaining_minutes: int | None
    layer: int | None
    total_layers: int | None
    stage: int | None
    stage_name: str | None
    temperatures: Temperatures
    hms_errors: tuple[HmsError, ...]
    ams: tuple[AmsUnit, ...]
    external_spools: tuple[Tray, ...]
    active_tray: int | None
    nozzles: tuple[Nozzle, ...]
    active_extruder: int | None
    chamber_light: bool | None
    door_open: bool | None
    speed_level: int | None
    wifi_signal: int | None
    wired_network: bool | None
    firmware: str | None
    awaiting_plate_clear: bool
    # Percent. Keys: part, aux, chamber, hotend, aux2.
    fans: dict[str, int] = field(default_factory=dict)
    airduct_mode: int | None = None
    nozzle_rack: tuple[RackNozzle, ...] = ()
    # The printer's own detections: name -> on/off.
    print_options: dict[str, bool] = field(default_factory=dict)
    ams_filament_backup: bool | None = None
    supports_chamber_heater: bool = False
    supports_drying: bool = False
    # P1P and P1S: the AMS dries, but the printer starts it only from its own screen.
    drying_screen_only: bool = False
    drying_while_printing: bool = False
    has_exhaust_fan: bool = False
    timelapse: bool | None = None
    sdcard: bool | None = None
    printable_objects: int | None = None
    raw: dict[str, Any] = field(repr=False, compare=False, default_factory=dict)

    @property
    def two_nozzles(self) -> bool:
        return len(self.nozzles) > 1

    def tray(self, global_tray_id: int | None) -> Tray | None:
        """The tray with this number: in an AMS unit or on an external holder."""
        if global_tray_id is None:
            return None
        for unit in self.ams:
            for tray in unit.trays:
                if tray.global_id == global_tray_id:
                    return tray
        for tray in self.external_spools:
            if tray.slot == global_tray_id:
                return tray
        return None

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> PrinterState:
        state = _str(data.get("state"))
        # One-nozzle printers send a second, empty entry.
        nozzles = [
            item
            for item in data.get("nozzles") or []
            if _str(item.get("nozzle_type")) or _str(item.get("nozzle_diameter"))
        ]
        # One-nozzle printers send a map too (everything on 0): it says nothing.
        extruders = (data.get("ams_extruder_map") or {}) if len(nozzles) > 1 else {}
        tray_now = _int(data.get("tray_now"))
        return cls(
            id=int(data["id"]),
            name=_str(data.get("name")),
            connected=bool(data.get("connected")),
            gcode_state=state.upper() if state else None,
            job_name=_str(data.get("subtask_name")) or _str(data.get("current_print")),
            progress=_float(data.get("progress")),
            remaining_minutes=_int(data.get("remaining_time")),
            layer=_int(data.get("layer_num")),
            total_layers=_int(data.get("total_layers")),
            stage=_int(data.get("stg_cur")),
            stage_name=_str(data.get("stg_cur_name")),
            temperatures=Temperatures.from_api(data.get("temperatures")),
            hms_errors=tuple(HmsError.from_api(item) for item in data.get("hms_errors") or [] if not _is_muted(item)),
            ams=tuple(
                AmsUnit.from_api(unit, _int(extruders.get(str(unit.get("id"))))) for unit in data.get("ams") or []
            ),
            external_spools=tuple(Tray.from_api(tray, None) for tray in data.get("vt_tray") or []),
            active_tray=tray_now if tray_now is not None and tray_now != TRAY_NONE else None,
            nozzles=tuple(Nozzle.from_api(item) for item in nozzles),
            active_extruder=_int(data.get("active_extruder")),
            chamber_light=_bool(data.get("chamber_light")),
            door_open=_bool(data.get("door_open")),
            speed_level=_int(data.get("speed_level")),
            wifi_signal=_int(data.get("wifi_signal")),
            wired_network=_bool(data.get("wired_network")),
            firmware=_str(data.get("firmware_version")),
            awaiting_plate_clear=bool(data.get("awaiting_plate_clear")),
            fans={name: value for name, key in _FAN_FIELDS.items() if (value := _int(data.get(key))) is not None},
            airduct_mode=_int(data.get("airduct_mode")),
            nozzle_rack=tuple(RackNozzle.from_api(item) for item in data.get("nozzle_rack") or []),
            print_options={
                str(name): value for name, value in (data.get("print_options") or {}).items() if isinstance(value, bool)
            },
            ams_filament_backup=_bool(data.get("ams_filament_backup")),
            supports_chamber_heater=bool(data.get("supports_chamber_heater")),
            supports_drying=bool(data.get("supports_drying")),
            drying_screen_only=bool(data.get("drying_screen_only")),
            drying_while_printing=bool(data.get("supports_drying_while_printing")),
            has_exhaust_fan=bool(data.get("exhaust_fan_present")),
            timelapse=_bool(data.get("timelapse")),
            sdcard=_bool(data.get("sdcard")),
            printable_objects=_int(data.get("printable_objects_count")),
            raw=data,
        )


@dataclass(frozen=True, slots=True)
class PrintLogEntry:
    """One line of Bambuddy's print log."""

    id: int
    printer_id: int | None
    name: str | None
    status: str | None
    failure_reason: str | None
    started_at: datetime | None
    completed_at: datetime | None
    duration_seconds: int | None
    filament_type: str | None
    filament_grams: float | None

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> PrintLogEntry:
        status = _str(data.get("status"))
        return cls(
            id=int(data["id"]),
            printer_id=_int(data.get("printer_id")),
            name=_str(data.get("print_name")),
            status=status.lower() if status else None,
            failure_reason=_str(data.get("failure_reason")),
            started_at=parse_time(data.get("started_at")),
            completed_at=parse_time(data.get("completed_at")),
            duration_seconds=_int(data.get("duration_seconds")),
            filament_type=_str(data.get("filament_type")),
            filament_grams=_float(data.get("filament_used_grams")),
        )


@dataclass(frozen=True, slots=True)
class KeyInfo:
    """`GET /auth/me`: who owns the key and what it may really do."""

    username: str | None
    is_admin: bool
    permissions: frozenset[str]

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> KeyInfo:
        return cls(
            username=_str(data.get("username")),
            is_admin=bool(data.get("is_admin")),
            permissions=frozenset(str(item) for item in data.get("permissions") or []),
        )


@dataclass(frozen=True, slots=True)
class MaintenanceTask:
    id: int
    name: str | None
    due: bool
    due_soon: bool
    # What is left until it is due, in hours or days as `unit` says.
    left: float | None
    unit: str
    interval: float | None
    last_done: datetime | None

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> MaintenanceTask:
        days = (_str(data.get("interval_type")) or "hours") == "days"
        return cls(
            id=int(data["id"]),
            name=_str(data.get("maintenance_type_name")),
            due=bool(data.get("is_due")),
            due_soon=bool(data.get("is_warning")),
            left=_float(data.get("days_until_due" if days else "hours_until_due")),
            unit="days" if days else "hours",
            interval=_float(data.get("interval_hours")),
            last_done=parse_time(data.get("last_performed_at")),
        )


@dataclass(frozen=True, slots=True)
class Maintenance:
    """A printer's maintenance as Bambuddy keeps it."""

    print_hours: float | None
    tasks: tuple[MaintenanceTask, ...]

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Maintenance:
        return cls(
            print_hours=_float(data.get("total_print_hours")),
            tasks=tuple(
                MaintenanceTask.from_api(item)
                for item in data.get("maintenance_items") or []
                if item.get("enabled", True)
            ),
        )

    @property
    def state(self) -> str:
        if any(task.due for task in self.tasks):
            return "overdue"
        if any(task.due_soon for task in self.tasks):
            return "due_soon"
        return "ok"


@dataclass(frozen=True, slots=True)
class FirmwareInfo:
    current: str | None
    latest: str | None
    update_available: bool
    release_notes: str | None

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> FirmwareInfo:
        return cls(
            current=_str(data.get("current_version")),
            latest=_str(data.get("latest_version")),
            update_available=bool(data.get("update_available")),
            release_notes=_str(data.get("release_notes")),
        )


@dataclass(frozen=True, slots=True)
class QueueItem:
    id: int
    printer_id: int | None
    status: str | None
    position: int | None
    name: str | None
    print_seconds: int | None
    scheduled: datetime | None
    waiting_reason: str | None
    manual_start: bool
    plate: int | None = None

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> QueueItem:
        return cls(
            id=int(data["id"]),
            printer_id=_int(data.get("printer_id")),
            status=_str(data.get("status")),
            position=_int(data.get("position")),
            name=_str(data.get("archive_name")) or _str(data.get("library_file_name")),
            print_seconds=_int(data.get("print_time_seconds")),
            scheduled=parse_time(data.get("scheduled_time")),
            waiting_reason=_str(data.get("waiting_reason")),
            manual_start=bool(data.get("manual_start")),
            plate=_int(data.get("plate_id")),
        )


@dataclass(frozen=True, slots=True)
class Statistics:
    """Bambuddy's totals over all archived prints."""

    total_prints: int | None
    successful_prints: int | None
    failed_prints: int | None
    cancelled_prints: int | None
    print_hours: float | None
    filament_grams: float | None

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Statistics:
        return cls(
            total_prints=_int(data.get("total_prints")),
            successful_prints=_int(data.get("successful_prints")),
            failed_prints=_int(data.get("failed_prints")),
            cancelled_prints=_int(data.get("cancelled_prints")),
            print_hours=_float(data.get("total_print_time_hours")),
            filament_grams=_float(data.get("total_filament_grams")),
        )


@dataclass(frozen=True, slots=True)
class CloudStatus:
    """The Bambu account of the key's owner, and what MakerWorld allows."""

    connected: bool
    expired: bool
    can_download: bool

    @classmethod
    def from_api(cls, cloud: dict[str, Any] | None, makerworld: dict[str, Any] | None) -> CloudStatus:
        cloud, makerworld = cloud or {}, makerworld or {}
        return cls(
            connected=bool(cloud.get("is_authenticated")),
            expired=bool(cloud.get("sign_in_expired") or makerworld.get("sign_in_expired")),
            can_download=bool(makerworld.get("can_download")),
        )


@dataclass(frozen=True, slots=True)
class ServerUpdate:
    current: str | None
    latest: str | None
    update_available: bool
    release_notes: str | None
    release_url: str | None

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> ServerUpdate:
        return cls(
            current=_str(data.get("current_version")),
            latest=_str(data.get("latest_version")),
            update_available=bool(data.get("update_available")),
            release_notes=_str(data.get("release_notes")),
            release_url=_str(data.get("release_url")),
        )
