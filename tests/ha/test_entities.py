"""The entities show what the three recorded printers showed, and follow."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_capture_events, async_fire_time_changed

from custom_components.bambu_buddy.api import BambuAuthError, BambuConnectionError
from custom_components.bambu_buddy.const import DOMAIN, EVENT_BAMBU

from .conftest import RECORDED_AT

HMS = [{"code": "0x8010", "full_code": "0700_8010", "severity": 2, "description": "AMS assist motor overloaded"}]
SERVER = "bambuddy_192_0_2_10"


def state(hass: HomeAssistant, entity_id: str) -> str:
    found = hass.states.get(entity_id)
    assert found is not None, f"{entity_id} is missing"
    return found.state


def attributes(hass: HomeAssistant, entity_id: str) -> dict:
    found = hass.states.get(entity_id)
    assert found is not None, f"{entity_id} is missing"
    return dict(found.attributes)


async def refresh(hass: HomeAssistant, entry) -> None:
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


# --- the job ---------------------------------------------------------------


async def test_cancelled_print_is_not_active(hass: HomeAssistant, setup) -> None:
    """Alpha as recorded: the printer says FAILED at 0 %."""
    assert state(hass, "sensor.alpha_h2c_print_status") == "cancelled"
    assert state(hass, "binary_sensor.alpha_h2c_print_running") == STATE_OFF
    assert attributes(hass, "sensor.alpha_h2c_print_status")["gcode_state"] == "FAILED"
    result = attributes(hass, "sensor.alpha_h2c_last_result")
    assert state(hass, "sensor.alpha_h2c_last_result") == "cancelled"
    assert result["source"] == "reported"
    assert result["reason"] == "userCancelled"
    assert result["job"] == "Abdeckplatte"
    assert result["filament_grams"] == 15.3
    assert state(hass, "sensor.alpha_h2c_remaining_time") == STATE_UNKNOWN
    assert state(hass, "sensor.alpha_h2c_end_time") == STATE_UNKNOWN
    assert state(hass, "binary_sensor.alpha_h2c_clear_the_plate") == STATE_ON


async def test_cancelled_returns_to_idle(hass: HomeAssistant, setup, freezer) -> None:
    # Stopped 21:47:19; ten minutes later the printer counts as free again.
    freezer.move_to("2026-11-22 21:57:30+00:00")
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    await refresh(hass, setup)
    assert state(hass, "sensor.alpha_h2c_print_status") == "idle"
    assert state(hass, "sensor.alpha_h2c_last_result") == "cancelled"


async def test_other_printers(hass: HomeAssistant, setup) -> None:
    assert state(hass, "sensor.beta_p1s_print_status") == "finished"
    assert state(hass, "sensor.beta_p1s_progress") == "100.0"
    assert state(hass, "sensor.beta_p1s_last_result") == "completed"
    assert state(hass, "binary_sensor.beta_p1s_print_running") == STATE_OFF
    assert state(hass, "sensor.gamma_a1_mini_print_status") == "idle"
    assert state(hass, "sensor.gamma_a1_mini_last_result") == STATE_UNKNOWN
    assert state(hass, "sensor.gamma_a1_mini_progress") == STATE_UNKNOWN
    assert state(hass, "binary_sensor.gamma_a1_mini_connection") == STATE_ON


async def test_a_print_from_start_to_stop(hass: HomeAssistant, setup, bambuddy, freezer) -> None:
    events = async_capture_events(hass, EVENT_BAMBU)
    coordinator = setup.runtime_data
    assert state(hass, "event.gamma_a1_mini_print") == STATE_UNKNOWN

    bambuddy.set_state(
        3,
        "RUNNING",
        subtask_name="Benchy",
        progress=12.0,
        remaining_time=95,
        layer_num=8,
        total_layers=120,
        stg_cur_name="Printing",
    )
    coordinator.async_handle_message({"type": "print_start", "printer_id": 3, "data": {}})
    await refresh(hass, setup)
    assert state(hass, "sensor.gamma_a1_mini_print_status") == "printing"
    assert state(hass, "binary_sensor.gamma_a1_mini_print_running") == STATE_ON
    assert state(hass, "sensor.gamma_a1_mini_progress") == "12.0"
    assert state(hass, "sensor.gamma_a1_mini_remaining_time") == "95"
    assert state(hass, "sensor.gamma_a1_mini_job") == "Benchy"
    # The stage is a fixed word; Bambuddy's own text stays readable beside it.
    assert state(hass, "sensor.gamma_a1_mini_stage") == "printing"
    assert attributes(hass, "sensor.gamma_a1_mini_stage")["text"] == "Printing"
    assert dt_util.parse_datetime(state(hass, "sensor.gamma_a1_mini_end_time")) == dt_util.parse_datetime(
        "2026-11-22 23:25:00+00:00"
    )
    assert [event.data["type"] for event in events] == ["started"]
    assert events[0].data["name"] == "Gamma A1 mini" and events[0].data["job"] == "Benchy"
    assert attributes(hass, "event.gamma_a1_mini_print")["event_type"] == "started"

    # Stopped in the app: the printer says FAILED, Bambuddy says cancelled.
    freezer.tick(timedelta(minutes=20))
    bambuddy.set_state(3, "FAILED", subtask_name="Benchy", progress=30.0, remaining_time=0)
    coordinator.async_handle_message({"type": "print_complete", "printer_id": 3, "data": {"status": "cancelled"}})
    await refresh(hass, setup)
    assert state(hass, "sensor.gamma_a1_mini_print_status") == "cancelled"
    assert state(hass, "binary_sensor.gamma_a1_mini_print_running") == STATE_OFF
    assert state(hass, "sensor.gamma_a1_mini_remaining_time") == STATE_UNKNOWN
    assert [event.data["type"] for event in events] == ["started", "cancelled"]
    assert attributes(hass, "event.gamma_a1_mini_print")["event_type"] == "cancelled"
    # The other printers' event entities did not move.
    assert state(hass, "event.alpha_h2c_print") == STATE_UNKNOWN


async def test_a_real_failure(hass: HomeAssistant, setup, bambuddy, freezer) -> None:
    events = async_capture_events(hass, EVENT_BAMBU)
    bambuddy.set_state(2, "RUNNING", subtask_name="Halter")
    await refresh(hass, setup)
    freezer.tick(timedelta(minutes=30))
    bambuddy.set_state(2, "FAILED", subtask_name="Halter", hms_errors=HMS)
    bambuddy.logs_raw[2] = [
        {
            "id": 50,
            "printer_id": 2,
            "print_name": "Halter",
            "status": "failed",
            "failure_reason": "filamentRunout",
            "completed_at": dt_util.utcnow().isoformat(),
        }
    ]
    await refresh(hass, setup)
    assert state(hass, "sensor.beta_p1s_print_status") == "failed"
    assert attributes(hass, "sensor.beta_p1s_last_result")["reason"] == "filamentRunout"
    assert state(hass, "binary_sensor.beta_p1s_hms_messages") == STATE_ON
    assert state(hass, "sensor.beta_p1s_hms_message_count") == "1"
    message = attributes(hass, "binary_sensor.beta_p1s_hms_messages")
    assert message["errors"][0]["code"] == "0700_8010" and message["count"] == 1
    # The table has this code: its wording replaces Bambuddy's shorter one.
    assert message["text"].startswith("The AMS assist motor is overloaded")
    assert message["errors"][0]["description"] == "AMS assist motor overloaded"
    assert [event.data["type"] for event in events] == ["started", "failed"]


async def test_stage_names_why_a_print_paused(hass: HomeAssistant, setup, bambuddy) -> None:
    """Automations tell a pause by hand from one the printer made."""
    # Outside a job the stage is idle, whatever number the printer still reports (the A1 keeps a 0).
    assert state(hass, "sensor.gamma_a1_mini_stage") == "idle"
    assert state(hass, "sensor.alpha_h2c_stage") == "idle"
    bambuddy.set_state(2, "PAUSE", stg_cur=16, stg_cur_name="Paused by the user")
    await refresh(hass, setup)
    assert state(hass, "sensor.beta_p1s_stage") == "paused_user"
    bambuddy.set_state(2, "PAUSE", stg_cur=6, stg_cur_name="Paused (filament ran out)")
    await refresh(hass, setup)
    assert state(hass, "sensor.beta_p1s_stage") == "paused_filament_runout"
    bambuddy.set_state(2, "RUNNING", stg_cur=4)
    await refresh(hass, setup)
    assert state(hass, "sensor.beta_p1s_stage") == "changing_filament"
    # A number no table knows yet.
    bambuddy.set_state(2, "RUNNING", stg_cur=999)
    await refresh(hass, setup)
    assert state(hass, "sensor.beta_p1s_stage") == "unknown"
    assert attributes(hass, "sensor.beta_p1s_stage")["number"] == 999


async def test_hms_messages_in_the_language_of_home_assistant(hass: HomeAssistant, setup, bambuddy) -> None:
    real = [
        {
            "code": "0x20041",
            "full_code": "0500040000020041",
            "severity": 2,
            "description": "The laser module has been used for a long time.",
        },
        {"code": "0x1", "full_code": "FFFF000000000001", "severity": 3, "description": "Only Bambuddy knows this one."},
    ]
    bambuddy.set_state(1, "FINISH", hms_errors=real)
    hass.config.language = "de"
    await refresh(hass, setup)
    shown = attributes(hass, "binary_sensor.alpha_h2c_hms_messages")
    assert shown["count"] == 2 and shown["code"] == "0500040000020041"
    assert shown["text"].startswith("Das Lasermodul wird schon seit langem verwendet")
    # A code the table lacks keeps Bambuddy's own words.
    assert shown["errors"][1]["text"] == "Only Bambuddy knows this one."
    hass.config.language = "en"
    await refresh(hass, setup)
    assert attributes(hass, "binary_sensor.alpha_h2c_hms_messages")["text"].startswith("The laser module has been used")
    bambuddy.set_state(1, "FINISH", hms_errors=[])
    await refresh(hass, setup)
    cleared = attributes(hass, "binary_sensor.alpha_h2c_hms_messages")
    assert cleared["count"] == 0 and cleared["text"] is None and cleared["errors"] == []


# --- what a printer has ------------------------------------------------------


async def test_entities_follow_the_model(hass: HomeAssistant, setup) -> None:
    # Two nozzles: left and right, no plain "nozzle".
    assert state(hass, "sensor.alpha_h2c_left_nozzle_temperature") == "30.0"
    assert state(hass, "sensor.alpha_h2c_right_nozzle_temperature") == "34.0"
    assert hass.states.get("sensor.alpha_h2c_nozzle_temperature") is None
    assert state(hass, "sensor.alpha_h2c_right_nozzle_type") == "HS01"
    assert state(hass, "sensor.alpha_h2c_left_nozzle_type") == "HH01"
    assert state(hass, "sensor.alpha_h2c_left_nozzle_diameter") == "0.4"
    assert state(hass, "sensor.alpha_h2c_chamber_temperature") == "28.0"
    assert state(hass, "binary_sensor.alpha_h2c_door") == STATE_OFF
    assert state(hass, "select.alpha_h2c_active_nozzle") == "left"
    assert state(hass, "number.alpha_h2c_chamber_target_temperature") == "0.0"
    # One nozzle, no chamber sensor, no heater.
    assert state(hass, "sensor.beta_p1s_nozzle_temperature") == "30.0"
    assert state(hass, "sensor.beta_p1s_nozzle_type") == "hardened_steel"
    assert hass.states.get("sensor.beta_p1s_left_nozzle_temperature") is None
    assert hass.states.get("sensor.beta_p1s_chamber_temperature") is None
    assert hass.states.get("number.beta_p1s_chamber_target_temperature") is None
    assert hass.states.get("select.beta_p1s_active_nozzle") is None
    assert state(hass, "sensor.alpha_h2c_wi_fi_signal") == "-53"


async def test_filament(hass: HomeAssistant, setup) -> None:
    # Alpha: two holders, 254 left (empty), 255 right (TPU). Nothing loaded.
    assert state(hass, "sensor.alpha_h2c_left_external_spool") == "empty"
    assert state(hass, "sensor.alpha_h2c_right_external_spool") == "TPU"
    assert attributes(hass, "sensor.alpha_h2c_right_external_spool")["tray_id"] == 255
    assert hass.states.get("sensor.alpha_h2c_external_spool") is None
    assert state(hass, "sensor.alpha_h2c_active_filament") == "none"
    # Beta: one holder.
    assert state(hass, "sensor.beta_p1s_external_spool") == "empty"
    assert hass.states.get("sensor.beta_p1s_left_external_spool") is None


async def test_nozzle_rack(hass: HomeAssistant, setup) -> None:
    # Places 1, 2, 3, 5, 6 of Alpha' rack hold a nozzle; Beta has no rack.
    assert state(hass, "sensor.alpha_h2c_nozzle_rack_1") == "HH01 0.6"
    rack = attributes(hass, "sensor.alpha_h2c_nozzle_rack_1")
    assert rack["print_hours"] == 68.2 and rack["max_temperature"] == 350 and rack["serial"].startswith("SN")
    assert state(hass, "sensor.alpha_h2c_nozzle_rack_6") == "HS01 0.4"
    assert hass.states.get("sensor.alpha_h2c_nozzle_rack_4") is None
    assert hass.states.get("sensor.beta_p1s_nozzle_rack_1") is None


async def test_ams_units(hass: HomeAssistant, setup) -> None:
    # Alpha: two AMS 2 Pro and three AMS HT, each a device of its own.
    assert state(hass, "sensor.alpha_h2c_ams_a_humidity") == "4"
    assert state(hass, "sensor.alpha_h2c_ams_a_temperature") == "65.0"
    assert state(hass, "sensor.alpha_h2c_ams_a_slot_1") == "PETG"
    slot = attributes(hass, "sensor.alpha_h2c_ams_a_slot_2")
    assert state(hass, "sensor.alpha_h2c_ams_a_slot_2") == "ABS"
    assert slot["color"] == "#FFFFFF" and slot["remaining"] == 100 and slot["tray_id"] == 1 and slot["has_chip"]
    assert state(hass, "sensor.alpha_h2c_ams_b_slot_1") == "PLA Basic"
    assert attributes(hass, "sensor.alpha_h2c_ams_b_slot_4")["tray_id"] == 7
    # Drying, as recorded.
    assert state(hass, "binary_sensor.alpha_h2c_ams_a_drying") == STATE_ON
    assert state(hass, "sensor.alpha_h2c_ams_a_drying_time_left") == "542"
    assert state(hass, "sensor.alpha_h2c_ams_a_drying_temperature") == "65"
    assert state(hass, "binary_sensor.alpha_h2c_ams_a_active") == STATE_OFF
    assert state(hass, "sensor.alpha_h2c_ams_a_connected_nozzle") == "right"
    assert state(hass, "sensor.alpha_h2c_ams_ht_a_connected_nozzle") == "left"
    # An AMS HT has one slot; the third one is empty and not drying.
    assert state(hass, "sensor.alpha_h2c_ams_ht_a_slot_1") == "PETG"
    assert attributes(hass, "sensor.alpha_h2c_ams_ht_a_slot_1")["tray_id"] == 128
    assert hass.states.get("sensor.alpha_h2c_ams_ht_a_slot_2") is None
    assert state(hass, "sensor.alpha_h2c_ams_ht_c_slot_1") == "empty"
    assert state(hass, "binary_sensor.alpha_h2c_ams_ht_c_drying") == STATE_OFF
    # What the card's drying dialog reads: the unit's limit and whether the start works from afar.
    assert attributes(hass, "binary_sensor.alpha_h2c_ams_a_drying")["max_temperature"] == 65
    assert attributes(hass, "binary_sensor.alpha_h2c_ams_ht_c_drying")["max_temperature"] == 85
    assert attributes(hass, "binary_sensor.alpha_h2c_ams_a_drying")["remote_start"] is True
    # Beta's plain AMS cannot dry; Gamma's AMS Lite has no climate sensor.
    assert state(hass, "sensor.beta_p1s_ams_a_humidity") == "30"
    assert hass.states.get("binary_sensor.beta_p1s_ams_a_drying") is None
    assert hass.states.get("sensor.beta_p1s_ams_a_connected_nozzle") is None
    assert hass.states.get("sensor.gamma_a1_mini_ams_a_humidity") is None
    assert hass.states.get("sensor.gamma_a1_mini_ams_a_slot_1") is not None


async def test_devices(hass: HomeAssistant, setup) -> None:
    devices = dr.async_get(hass)
    server = devices.async_get_device_by_identifier((DOMAIN, setup.entry_id), setup.entry_id)
    assert server is not None and server.sw_version == "1.3.2"
    ours = dr.async_entries_for_config_entry(devices, setup.entry_id)
    printers = [d for d in ours if d.via_device_id == server.id]
    assert sorted(d.name for d in printers) == ["Alpha H2C", "Beta P1S", "Gamma A1 mini"]
    assert all(d.manufacturer == "Bambu Lab" for d in printers)
    alpha = next(d for d in printers if d.name == "Alpha H2C")
    assert alpha.model == "H2C" and alpha.sw_version == "01.03.00.00" and alpha.serial_number.startswith("SN")
    units = sorted((d.name, d.model) for d in ours if d.via_device_id == alpha.id)
    assert units == [
        ("Alpha H2C AMS A", "AMS 2 Pro"),
        ("Alpha H2C AMS B", "AMS 2 Pro"),
        ("Alpha H2C AMS HT A", "AMS HT"),
        ("Alpha H2C AMS HT B", "AMS HT"),
        ("Alpha H2C AMS HT C", "AMS HT"),
    ]
    assert len(ours) == 1 + 3 + 5 + 1 + 1
    # The unique id hangs on the serial, not on the name.
    entity = er.async_get(hass).async_get("sensor.alpha_h2c_print_status")
    assert entity.unique_id == f"{alpha.serial_number}_print_status"


# --- the server --------------------------------------------------------------


async def test_maintenance_firmware_queue_totals(hass: HomeAssistant, setup) -> None:
    assert state(hass, "sensor.alpha_h2c_maintenance") in ("ok", "due_soon", "overdue")
    tasks = attributes(hass, "sensor.alpha_h2c_maintenance")["tasks"]
    assert tasks and {"id", "name", "due", "due_soon", "left", "unit"} <= set(tasks[0])
    assert float(state(hass, "sensor.alpha_h2c_print_hours")) > 40
    assert state(hass, "update.alpha_h2c_firmware") == STATE_OFF
    assert attributes(hass, "update.alpha_h2c_firmware")["installed_version"] == "01.03.00.00"
    assert state(hass, f"update.{SERVER}_bambuddy") == STATE_OFF
    assert attributes(hass, f"update.{SERVER}_bambuddy")["installed_version"] == "1.3.2"
    # Two jobs wait for Alpha, none for Beta.
    assert state(hass, "sensor.alpha_h2c_queue") == "2"
    assert state(hass, "sensor.beta_p1s_queue") == "0"
    assert state(hass, f"sensor.{SERVER}_queue") == "2"
    assert len(attributes(hass, "sensor.alpha_h2c_queue")["items"]) == 2
    assert state(hass, f"sensor.{SERVER}_prints") == "65"
    assert state(hass, f"sensor.{SERVER}_cancelled_prints") == "3"
    assert state(hass, f"binary_sensor.{SERVER}_bambu_account") == STATE_ON


async def test_new_bambuddy_release(hass: HomeAssistant, setup, bambuddy) -> None:
    bambuddy.update_raw = {**bambuddy.update_raw, "update_available": True, "latest_version": "1.4.0"}
    await setup.runtime_data.server.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, f"update.{SERVER}_bambuddy") == STATE_ON
    assert attributes(hass, f"update.{SERVER}_bambuddy")["latest_version"] == "1.4.0"


async def test_a_refused_part_leaves_the_rest(hass: HomeAssistant, entry, bambuddy, freezer) -> None:
    """A key without the maintenance right: no maintenance, everything else."""

    async def refused():
        from custom_components.bambu_buddy.api import BambuPermissionError

        raise BambuPermissionError("not allowed")

    bambuddy.maintenance = refused
    freezer.move_to("2026-11-22 21:50:00+00:00")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.alpha_h2c_maintenance") is None
    assert state(hass, "sensor.alpha_h2c_queue") == "2"
    assert state(hass, "sensor.alpha_h2c_print_status") == "cancelled"


# --- when things go wrong ------------------------------------------------------


async def test_printer_switched_off(hass: HomeAssistant, setup, bambuddy) -> None:
    bambuddy.set_state(2, "FINISH", connected=False)
    await refresh(hass, setup)
    assert state(hass, "sensor.beta_p1s_print_status") == "offline"
    assert state(hass, "binary_sensor.beta_p1s_connection") == STATE_OFF
    assert state(hass, "binary_sensor.beta_p1s_print_running") == STATE_OFF
    assert state(hass, "sensor.beta_p1s_nozzle_temperature") == STATE_UNAVAILABLE
    assert state(hass, "sensor.beta_p1s_ams_a_humidity") == STATE_UNAVAILABLE
    assert state(hass, "light.beta_p1s_chamber_light") == STATE_UNAVAILABLE
    # The others are untouched.
    assert state(hass, "sensor.alpha_h2c_print_status") == "cancelled"


async def test_bambuddy_down_and_back(hass: HomeAssistant, setup, bambuddy) -> None:
    bambuddy.error = BambuConnectionError("no answer")
    await refresh(hass, setup)
    assert state(hass, "sensor.alpha_h2c_print_status") == STATE_UNAVAILABLE
    assert state(hass, "binary_sensor.beta_p1s_print_running") == STATE_UNAVAILABLE
    bambuddy.error = None
    await refresh(hass, setup)
    assert state(hass, "sensor.beta_p1s_print_status") == "finished"


async def test_dead_key_asks_for_a_new_one(hass: HomeAssistant, setup, bambuddy) -> None:
    bambuddy.error = BambuAuthError("Invalid API key")
    await refresh(hass, setup)
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [flow["context"]["source"] for flow in flows] == ["reauth"]


async def test_bambuddy_down_at_start(hass: HomeAssistant, entry, bambuddy) -> None:
    bambuddy.error = BambuConnectionError("no answer")
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_print_log_unreadable(hass: HomeAssistant, entry, bambuddy, freezer) -> None:
    """Without the log the state still shows; the verdict is inferred."""

    async def refused(printer_id: int):
        raise BambuConnectionError("no answer")

    bambuddy.last_print = refused
    freezer.move_to("2026-11-22 21:50:00+00:00")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert state(hass, "sensor.alpha_h2c_print_status") == "cancelled"
    assert state(hass, "sensor.alpha_h2c_last_result") == STATE_UNKNOWN


async def test_other_messages_read_nothing(hass: HomeAssistant, setup, bambuddy) -> None:
    before = len(bambuddy.calls)
    setup.runtime_data.async_handle_message({"type": "archive_updated", "data": {}})
    setup.runtime_data.async_handle_message({"nonsense": True})
    await hass.async_block_till_done()
    assert len(bambuddy.calls) == before


async def test_unload(hass: HomeAssistant, setup) -> None:
    assert await hass.config_entries.async_unload(setup.entry_id)
    await hass.async_block_till_done()
    assert setup.state is ConfigEntryState.NOT_LOADED
    assert state(hass, "sensor.alpha_h2c_print_status") == STATE_UNAVAILABLE


async def test_ams_without_its_serial_is_no_second_device(hass: HomeAssistant, setup, bambuddy) -> None:
    entry = setup
    devices = dr.async_get(hass)
    coordinator = entry.runtime_data
    # Left from a start at which the AMS HT C did not say its serial.
    stale = devices.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, coordinator.ams_fallback_key(1, 130))},
        name="Alpha H2C AMS HT C",
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    # The left-over is gone; the unit is there once.
    assert devices.async_get(stale.id) is None
    named = [
        device
        for device in dr.async_entries_for_config_entry(devices, entry.entry_id)
        if device.name == "Alpha H2C AMS HT C"
    ]
    assert len(named) == 1

    # The unit stops saying its serial: it stays the device it was.
    coordinator = entry.runtime_data
    known = coordinator.ams_key(1, 130)
    raw = bambuddy.statuses_raw[1]
    for unit in raw["ams"]:
        if unit["id"] == 130:
            unit["serial_number"] = None
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.ams_key(1, 130) == known
    named = [
        device
        for device in dr.async_entries_for_config_entry(devices, entry.entry_id)
        if device.name == "Alpha H2C AMS HT C"
    ]
    assert len(named) == 1


async def test_camera_with_recording_off(hass: HomeAssistant, entry, bambuddy, freezer) -> None:
    """Bambuddy's `ipcam` is the printer's recording setting: off, the camera still streams."""
    bambuddy.statuses_raw[2]["ipcam"] = False
    freezer.move_to(RECORDED_AT)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("camera.beta_p1s_camera") is not None
