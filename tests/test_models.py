"""The recorded answers parse, and the values are the ones the printers showed."""

from __future__ import annotations

from datetime import UTC, datetime

from custom_components.bambu_buddy.api import PrinterInfo, PrinterState, PrintLogEntry
from custom_components.bambu_buddy.api.models import KeyInfo, Tray, parse_time

from .conftest import load


def test_printer_list() -> None:
    printers = [PrinterInfo.from_api(item) for item in load("printers.json")]
    assert [(p.id, p.model, p.nozzle_count) for p in printers] == [(1, "H2C", 2), (2, "P1S", 1), (3, "A1 Mini", 1)]
    assert all(p.serial and p.serial.startswith("SN") for p in printers)
    assert printers[0].location == "Workshop"


def test_h2c_two_nozzles_five_ams(raw_h2c) -> None:
    state = PrinterState.from_api(raw_h2c)
    assert state.connected and state.gcode_state == "FAILED"
    assert state.job_name == "Abdeckplatte"
    assert state.hms_errors == ()
    assert state.awaiting_plate_clear is True
    assert len(state.nozzles) == 2 and state.nozzles[0].diameter == 0.4
    assert state.temperatures.nozzle_2 is not None and state.temperatures.chamber is not None
    assert [unit.label for unit in state.ams] == ["AMS A", "AMS B", "AMS HT A", "AMS HT B", "AMS HT C"]
    assert [unit.extruder for unit in state.ams] == [0, 0, 1, 1, 1]
    assert state.ams[0].drying and state.ams[0].drying_target_temperature == 65
    assert state.ams[0].drying_filament == "PETG"
    # tray_now 255: nothing loaded
    assert state.active_tray is None


def test_h2c_trays(raw_h2c) -> None:
    state = PrinterState.from_api(raw_h2c)
    first, second = state.ams[0].trays[0], state.ams[0].trays[1]
    assert (first.material, first.color, first.name) == ("PETG", "#0ACC38", "PETG")
    # No chip: the printer cannot tell what is left.
    assert first.remain is None
    assert (second.name, second.remain) == ("ABS", 100)
    assert state.ams[1].trays[0].name == "PLA Basic"
    assert [tray.global_id for tray in state.ams[1].trays] == [4, 5, 6, 7]
    assert state.ams[2].trays[0].global_id == 128
    empty = state.ams[4].trays[0]
    assert not empty.exists and empty.name is None and empty.color is None


def test_h2c_external_spools(raw_h2c) -> None:
    left, right = PrinterState.from_api(raw_h2c).external_spools
    assert not left.exists and left.color is None
    assert right.exists and right.material == "TPU"


def test_drying_from_the_screen_only() -> None:
    """A P1S with an AMS 2 Pro dries, but only when started at the printer."""
    p1s = PrinterState.from_api(
        {
            "id": 2,
            "connected": True,
            "supports_drying": False,
            "drying_screen_only": True,
            "ams": [{"id": 0, "ams_type": 3}],
        }
    )
    assert p1s.drying_screen_only and not p1s.supports_drying and not p1s.drying_while_printing
    h2c = PrinterState.from_api(
        {"id": 1, "connected": True, "supports_drying": True, "supports_drying_while_printing": True}
    )
    assert h2c.drying_while_printing and not h2c.drying_screen_only


def test_p1s_and_a1mini(raw_p1s, raw_a1mini) -> None:
    p1s = PrinterState.from_api(raw_p1s)
    assert p1s.gcode_state == "FINISH" and p1s.progress == 100.0
    assert p1s.temperatures.chamber is None and p1s.temperatures.nozzle_2 is None
    assert [unit.label for unit in p1s.ams] == ["AMS A"]
    assert not p1s.ams[0].drying and p1s.ams[0].extruder is None
    # The second, empty nozzle entry of a one-nozzle printer is dropped.
    assert len(p1s.nozzles) == 1 and p1s.nozzles[0].type == "hardened_steel"
    a1 = PrinterState.from_api(raw_a1mini)
    assert a1.gcode_state == "IDLE" and a1.job_name is None


def test_bulk_matches_single(raw_h2c) -> None:
    states = {item["id"]: PrinterState.from_api(item) for item in load("bulk_statuses.json")}
    assert sorted(states) == [1, 2, 3]
    assert states[1].gcode_state == PrinterState.from_api(raw_h2c).gcode_state


def test_print_log() -> None:
    entries = [PrintLogEntry.from_api(item) for item in load("print_log_h2c.json")["items"]]
    newest = entries[0]
    assert (newest.status, newest.failure_reason, newest.name) == ("cancelled", "userCancelled", "Abdeckplatte")
    assert newest.completed_at == datetime(2026, 11, 22, 21, 47, 19, 110075, tzinfo=UTC)
    assert newest.duration_seconds == 2221 and newest.filament_grams == 15.3
    assert load("print_log_a1mini.json")["items"] == []


def test_key_info() -> None:
    info = KeyInfo.from_api(load("auth_me.json"))
    assert info.username == "tester" and not info.is_admin
    assert "camera:view" in info.permissions


def test_ams_lite_on_a2l() -> None:
    """The A2L reports its AMS Lite as type 5 (A1 and A1 mini: 2). Both are an AMS Lite."""
    a2l = PrinterState.from_api(
        {
            "id": 4,
            "connected": True,
            "supports_drying": True,
            "ams": [
                {
                    "id": 6,
                    "humidity": 0,
                    "temp": 0.0,
                    "is_ams_ht": False,
                    "module_type": "ams_f1",
                    "ams_type": 5,
                    "tray": [],
                }
            ],
        }
    )
    a1 = PrinterState.from_api({"id": 3, "connected": True, "ams": [{"id": 0, "ams_type": 2, "tray": []}]})
    pro = PrinterState.from_api({"id": 2, "connected": True, "ams": [{"id": 0, "ams_type": 3, "tray": []}]})
    assert a2l.ams[0].model == "AMS Lite" and a2l.ams[0].is_lite
    assert a1.ams[0].model == "AMS Lite" and a1.ams[0].is_lite
    assert pro.ams[0].model == "AMS 2 Pro" and not pro.ams[0].is_lite


def test_tolerant_of_missing_fields() -> None:
    state = PrinterState.from_api({"id": 7, "connected": False})
    assert state.gcode_state is None and state.ams == () and state.temperatures.bed is None
    tray = Tray.from_api({}, 0)
    assert not tray.exists and tray.remain is None
    assert parse_time("kein Datum") is None and parse_time(None) is None
    assert parse_time("2026-11-22T17:00:17.250490Z") == datetime(2026, 11, 22, 17, 0, 17, 250490, tzinfo=UTC)


def test_feed_resistance_warning_is_left_out(raw_h2c) -> None:
    """The AMS feed resistance warning never reaches the state; every other message does."""
    raw = dict(raw_h2c)
    raw["hms_errors"] = [
        {"code": "0x20025", "full_code": "1800200000020025", "severity": 2},
        {"code": "0x20025", "full_code": "0701230000020025", "severity": 2},
        {"code": "0x20025", "full_code": "0700_2000_0002_0025", "severity": 2},
        {"code": "0x20012", "full_code": "1800200000020012", "severity": 2},
        {"code": "0x2000e", "full_code": "050003000002000E", "severity": 2},
        {"code": "0x20025", "severity": 2},
    ]
    state = PrinterState.from_api(raw)
    assert [error.code for error in state.hms_errors] == ["1800200000020012", "050003000002000E", "0x20025"]
