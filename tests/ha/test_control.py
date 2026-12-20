"""Buttons, light, fans, temperatures, choices, switches, actions, pictures."""

from __future__ import annotations

from datetime import timedelta

import pytest
from homeassistant.components.diagnostics import REDACTED
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.bambu_buddy.api import BambuPermissionError
from custom_components.bambu_buddy.const import (
    CONF_PLATE_AI,
    CONF_PLATE_AI_HINT,
    CONF_PLATE_AI_MINUTES,
    CONF_PLATE_EMPTY_MINUTES,
    CONF_PLATE_EMPTY_STATE,
    CONF_PLATE_SENSORS,
    CONF_PRINTERS,
    DOMAIN,
)
from custom_components.bambu_buddy.diagnostics import async_get_config_entry_diagnostics

from .conftest import RECORDED_AT, URL


async def call(hass: HomeAssistant, domain: str, service: str, entity_id: str | None = None, **data):
    if entity_id:
        data[ATTR_ENTITY_ID] = entity_id
    return await hass.services.async_call(domain, service, data, blocking=True)


def device_id(hass: HomeAssistant, entity_id: str) -> str:
    return er.async_get(hass).async_get(entity_id).device_id


async def refresh(hass: HomeAssistant, entry) -> None:
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


async def test_buttons_send_commands(hass: HomeAssistant, setup, bambuddy) -> None:
    bambuddy.set_state(2, "RUNNING", subtask_name="Halter")
    await refresh(hass, setup)
    await call(hass, "button", "press", "button.beta_p1s_pause_print")
    await call(hass, "button", "press", "button.beta_p1s_stop_print")
    await call(hass, "button", "press", "button.beta_p1s_refresh_status")
    await call(hass, "button", "press", "button.beta_p1s_clear_hms_messages")
    assert bambuddy.commands == [("pause", (2,)), ("stop", (2,)), ("refresh_status", (2,)), ("clear_hms", (2,))]


async def test_buttons_say_why_not(hass: HomeAssistant, setup, bambuddy) -> None:
    """Beta has finished: nothing to pause, resume or stop."""
    for button, key in (("pause_print", "not_printing"), ("resume_print", "not_paused"), ("stop_print", "no_job")):
        with pytest.raises(HomeAssistantError) as error:
            await call(hass, "button", "press", f"button.beta_p1s_{button}")
        assert error.value.translation_key == key
    assert bambuddy.commands == []


async def test_plate_cleared(hass: HomeAssistant, setup, bambuddy, freezer) -> None:
    assert hass.states.get("sensor.beta_p1s_print_status").state == "finished"
    await call(hass, "button", "press", "button.beta_p1s_plate_cleared")
    await hass.async_block_till_done()
    # Bambuddy was waiting for the plate: it is told, and the state is put away.
    assert bambuddy.commands == [("clear_plate", (2,))]
    assert hass.states.get("sensor.beta_p1s_print_status").state == "idle"
    assert hass.states.get("sensor.beta_p1s_last_result").state == "completed"

    # Home Assistant restarts: Beta still counts as cleared.
    assert await hass.config_entries.async_reload(setup.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.beta_p1s_print_status").state == "idle"

    # The next job starts clean.
    bambuddy.set_state(2, "RUNNING", subtask_name="Neu")
    await refresh(hass, setup)
    freezer.tick(timedelta(minutes=30))
    bambuddy.set_state(2, "FINISH", subtask_name="Neu")
    await refresh(hass, setup)
    assert hass.states.get("sensor.beta_p1s_print_status").state == "finished"


async def test_plate_sensor_clears_the_plate(hass: HomeAssistant, entry, bambuddy, freezer) -> None:
    hass.config_entries.async_update_entry(
        entry,
        options={
            CONF_PLATE_SENSORS: {"2": "sensor.beta_plate"},
            CONF_PLATE_EMPTY_STATE: "empty",
            CONF_PLATE_EMPTY_MINUTES: 2,
        },
    )
    hass.states.async_set("sensor.beta_plate", "occupied")
    freezer.move_to(RECORDED_AT)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.beta_p1s_print_status").state == "finished"

    hass.states.async_set("sensor.beta_plate", "empty")
    await refresh(hass, entry)
    freezer.tick(timedelta(minutes=1))
    await refresh(hass, entry)
    # Not long enough yet.
    assert bambuddy.commands == []
    assert hass.states.get("sensor.beta_p1s_print_status").state == "finished"

    freezer.tick(timedelta(minutes=1))
    await refresh(hass, entry)
    await hass.async_block_till_done()
    # As if "Plate cleared" was pressed: Bambuddy is told, the state is put away.
    assert bambuddy.commands == [("clear_plate", (2,))]
    assert hass.states.get("sensor.beta_p1s_print_status").state == "idle"

    # Told once.
    freezer.tick(timedelta(minutes=5))
    await refresh(hass, entry)
    assert bambuddy.commands == [("clear_plate", (2,))]


class Looker:
    """Stands in for an AI task: answers what the test sets, and keeps what it was asked."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.answer: dict | None = {
            "plate": "occupied",
            "plate_type": "build_plate",
            "confidence": 97,
            "note": "a part",
        }
        self.asked: list[dict] = []
        hass.services.async_register("ai_task", "generate_data", self._answer, supports_response=SupportsResponse.ONLY)

    async def _answer(self, call: ServiceCall) -> dict:
        self.asked.append(dict(call.data))
        return {"conversation_id": "x", "data": self.answer}


@pytest.fixture
async def looking(hass: HomeAssistant, entry, freezer, monkeypatch) -> Looker:
    monkeypatch.setattr("custom_components.bambu_buddy.coordinator.PLATE_LIGHT_SETTLE", 0)
    looker = Looker(hass)
    hass.config_entries.async_update_entry(
        entry,
        options={CONF_PLATE_AI: "ai_task.looker", CONF_PLATE_AI_MINUTES: 5, CONF_PLATE_AI_HINT: "Mind the strip."},
    )
    freezer.move_to(RECORDED_AT)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return looker


async def look(hass: HomeAssistant, entry, freezer) -> None:
    freezer.tick(timedelta(minutes=5))
    await refresh(hass, entry)
    await hass.async_block_till_done()


async def test_ai_looks_and_clears_the_plate(hass: HomeAssistant, entry, bambuddy, freezer, looking) -> None:
    assert hass.states.get("sensor.beta_p1s_print_status").state == "finished"
    await look(hass, entry, freezer)
    # Asked about Beta's camera picture, with the owner's hint; the light was on for the look.
    asked = [call for call in looking.asked if "beta_p1s" in call["attachments"][0]["media_content_id"]]
    assert asked[-1]["attachments"] == [
        {"media_content_id": "media-source://camera/camera.beta_p1s_camera", "media_content_type": "image/jpeg"}
    ]
    assert asked[-1]["entity_id"] == "ai_task.looker" and asked[-1]["instructions"].endswith("Mind the strip.")
    assert ("set_chamber_light", (2, True)) in bambuddy.commands
    assert ("set_chamber_light", (2, False)) in bambuddy.commands
    plate = hass.states.get("sensor.beta_p1s_plate")
    assert plate.state == "occupied" and plate.attributes["confidence"] == 97 and plate.attributes["note"] == "a part"
    assert hass.states.get("sensor.beta_p1s_plate_type").state == "build_plate"

    looking.answer = {"plate": "empty", "plate_type": "build_plate", "confidence": 96, "note": "nothing"}
    await look(hass, entry, freezer)
    # One empty look is not enough.
    assert hass.states.get("sensor.beta_p1s_plate").state == "empty"
    assert hass.states.get("sensor.beta_p1s_print_status").state == "finished"
    assert not [command for command in bambuddy.commands if command[0] == "clear_plate"]

    await look(hass, entry, freezer)
    assert [command for command in bambuddy.commands if command[0] == "clear_plate"] == [("clear_plate", (2,))]
    assert hass.states.get("sensor.beta_p1s_print_status").state == "idle"

    # Idle: nobody looks any more.
    count = len(looking.asked)
    await look(hass, entry, freezer)
    assert len(looking.asked) == count


async def test_the_ai_learns_from_saved_pictures(hass: HomeAssistant, entry, bambuddy, freezer, looking) -> None:
    from pathlib import Path

    from homeassistant.components import media_source
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "media_source", {})
    beta = device_id(hass, "sensor.beta_p1s_print_status")
    with pytest.raises(ServiceValidationError):
        await call(hass, DOMAIN, "learn_plate", device_id="nothing", shows="empty")
    await call(hass, DOMAIN, "learn_plate", device_id=beta, shows="empty")
    saved = list(Path(hass.config.path("bambu_buddy", "plate_examples")).glob("*/empty.jpg"))
    assert len(saved) == 1 and saved[0].read_bytes()
    try:
        await look(hass, entry, freezer)
        asked = [c for c in looking.asked if "beta_p1s" in c["attachments"][-1]["media_content_id"]][-1]
        # The reference goes first, the present picture last, and the model is told which is which.
        reference = asked["attachments"][0]["media_content_id"]
        assert reference == f"media-source://bambu_buddy/{saved[0].parent.name}/empty.jpg"
        assert len(asked["attachments"]) == 2 and "Picture 1: an empty bed" in asked["instructions"]
        assert asked["instructions"].endswith("Mind the strip.")
        # An AI task can read the reference as a file.
        assert (await media_source.async_resolve_media(hass, reference, None)).path == saved[0]
        gone = await hass.services.async_call(
            DOMAIN, "forget_plate", {"device_id": beta}, blocking=True, return_response=True
        )
        assert gone == {"removed": 1} and not saved[0].exists()
    finally:
        for path in saved:
            path.unlink(missing_ok=True)


async def test_with_a_room_sensor_the_ai_waits_for_a_visit(
    hass: HomeAssistant, entry, bambuddy, freezer, monkeypatch
) -> None:
    from custom_components.bambu_buddy.const import CONF_PLATE_PRESENCE

    monkeypatch.setattr("custom_components.bambu_buddy.coordinator.PLATE_LIGHT_SETTLE", 0)

    looker = Looker(hass)
    looker.answer = {"plate": "empty", "plate_type": "build_plate", "confidence": 95, "note": ""}
    from custom_components.bambu_buddy.const import CONF_PLATE_PERSON

    hass.states.async_set("binary_sensor.room_person", "off")
    # A presence sensor that never lets go must not hold the look back: the camera decides.
    hass.states.async_set("binary_sensor.room_presence", "on")
    hass.config_entries.async_update_entry(
        entry,
        options={
            CONF_PLATE_AI: "ai_task.looker",
            CONF_PLATE_PERSON: ["binary_sensor.room_person"],
            CONF_PLATE_PRESENCE: ["binary_sensor.room_presence"],
        },
    )
    freezer.move_to(RECORDED_AT)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    looker.asked.clear()
    # The print has ended, nobody came: nobody is asked, however long it takes.
    for _ in range(3):
        await look(hass, entry, freezer)
    assert looker.asked == []
    # Somebody comes: still nothing. They leave: one look, a second to confirm, and the plate is clear.
    hass.states.async_set("binary_sensor.room_person", "on")
    await look(hass, entry, freezer)
    assert looker.asked == []
    hass.states.async_set("binary_sensor.room_person", "off")
    await look(hass, entry, freezer)
    assert len(looker.asked) == 1 and "beta_p1s" in looker.asked[0]["attachments"][-1]["media_content_id"]
    await look(hass, entry, freezer)
    assert len(looker.asked) == 2
    assert ("clear_plate", (2,)) in bambuddy.commands


async def test_ai_in_doubt_leaves_the_plate(hass: HomeAssistant, entry, bambuddy, freezer, looking) -> None:
    looking.answer = {"plate": "empty", "plate_type": "build_plate", "confidence": 55}
    for _ in range(4):
        await look(hass, entry, freezer)
    looking.answer = None
    await look(hass, entry, freezer)
    assert hass.states.get("sensor.beta_p1s_print_status").state == "finished"
    assert not [command for command in bambuddy.commands if command[0] == "clear_plate"]


async def test_check_plate_button(hass: HomeAssistant, entry, bambuddy, freezer, looking) -> None:
    looking.answer = {"plate": "empty", "plate_type": "laser_platform", "confidence": 99, "note": "grid"}
    # Alpha is printing: a look tells what is mounted, and clears nothing.
    await call(hass, "button", "press", "button.alpha_h2c_check_plate")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.alpha_h2c_plate_type").state == "laser_platform"
    assert not [command for command in bambuddy.commands if command[0] == "clear_plate"]

    looking.answer = None
    with pytest.raises(HomeAssistantError) as error:
        await call(hass, "button", "press", "button.alpha_h2c_check_plate")
    assert error.value.translation_key == "no_plate_view"


def _plate(item_id: int, plate: int, *, by_hand: bool = True) -> dict:
    """A plate of a job with several plates in Bambuddy's queue, for Beta."""
    return {
        "id": item_id,
        "printer_id": 2,
        "status": "pending",
        "position": plate,
        "library_file_name": "Halter.gcode.3mf",
        "plate_id": plate,
        "manual_start": by_hand,
    }


async def refresh_server(hass: HomeAssistant, entry) -> None:
    await entry.runtime_data.server.async_refresh()
    await hass.async_block_till_done()


async def test_next_plate(hass: HomeAssistant, setup, bambuddy) -> None:
    """Beta has finished plate 1; plates 2 and 3 wait for a start by hand."""
    assert hass.states.get("button.beta_p1s_print_next_plate").state == "unavailable"
    bambuddy.queue_raw = [_plate(22, 3), _plate(21, 2)]
    await refresh_server(hass, setup)
    found = hass.states.get("button.beta_p1s_print_next_plate")
    assert found.state != "unavailable"
    assert (found.attributes["item_id"], found.attributes["plate"], found.attributes["waiting"]) == (21, 2, 2)

    await call(hass, "button", "press", "button.beta_p1s_print_next_plate")
    await hass.async_block_till_done()
    # Bambuddy was waiting for the plate: it is told first, then plate 2 is started.
    assert bambuddy.commands == [("clear_plate", (2,)), ("queue_start", (21,))]
    assert hass.states.get("sensor.beta_p1s_print_status").state == "idle"
    # Plate 3 is not offered while plate 2 is on its way to the printer.
    assert hass.states.get("button.beta_p1s_print_next_plate").state == "unavailable"


async def test_next_plate_started_somewhere_else(hass: HomeAssistant, setup, bambuddy) -> None:
    bambuddy.queue_raw = [_plate(21, 2), _plate(22, 3)]
    await refresh_server(hass, setup)
    # The app has started plate 2 since the last poll: plate 3 must not follow it onto a full bed.
    bambuddy.queue_raw = [_plate(21, 2, by_hand=False), _plate(22, 3)]
    with pytest.raises(HomeAssistantError) as error:
        await call(hass, "button", "press", "button.beta_p1s_print_next_plate")
    assert error.value.translation_key == "plate_handover"
    assert bambuddy.commands == []

    # And cancelled there: nothing left to start.
    bambuddy.queue_raw = []
    with pytest.raises(HomeAssistantError) as error:
        await call(hass, "button", "press", "button.beta_p1s_print_next_plate")
    assert error.value.translation_key == "no_plate_waiting"
    assert bambuddy.commands == []


async def test_next_plate_not_during_a_print(hass: HomeAssistant, setup, bambuddy) -> None:
    bambuddy.queue_raw = [_plate(21, 2)]
    await refresh_server(hass, setup)
    bambuddy.set_state(2, "RUNNING")
    await refresh(hass, setup)
    with pytest.raises(HomeAssistantError) as error:
        await call(hass, "button", "press", "button.beta_p1s_print_next_plate")
    assert error.value.translation_key == "job_running"
    assert bambuddy.commands == []


async def test_plate_cleared_not_during_a_print(hass: HomeAssistant, setup, bambuddy) -> None:
    bambuddy.set_state(2, "RUNNING")
    await refresh(hass, setup)
    with pytest.raises(HomeAssistantError) as error:
        await call(hass, "button", "press", "button.beta_p1s_plate_cleared")
    assert error.value.translation_key == "job_running"


async def test_light_fans_temperatures(hass: HomeAssistant, setup, bambuddy) -> None:
    assert hass.states.get("light.alpha_h2c_chamber_light").state == STATE_OFF
    await call(hass, "light", "turn_on", "light.alpha_h2c_chamber_light")
    await call(hass, "fan", "set_percentage", "fan.beta_p1s_part_cooling_fan", percentage=47)
    await call(hass, "fan", "turn_off", "fan.beta_p1s_chamber_fan")
    await call(hass, "number", "set_value", "number.beta_p1s_nozzle_target_temperature", value=220)
    await call(hass, "number", "set_value", "number.beta_p1s_bed_target_temperature", value=60)
    # Two nozzles: the left one is extruder 1, the right one extruder 0.
    await call(hass, "number", "set_value", "number.alpha_h2c_left_nozzle_target_temperature", value=250)
    await call(hass, "number", "set_value", "number.alpha_h2c_right_nozzle_target_temperature", value=0)
    await call(hass, "number", "set_value", "number.alpha_h2c_chamber_target_temperature", value=45)
    assert bambuddy.commands == [
        ("set_chamber_light", (1, True)),
        ("set_fan", (2, "part", 50)),
        ("set_fan", (2, "chamber", 0)),
        ("set_nozzle_temperature", (2, 220)),
        ("set_bed_temperature", (2, 60)),
        ("set_nozzle_temperature", (1, 250, 1)),
        ("set_nozzle_temperature", (1, 0, 0)),
        ("set_chamber_temperature", (1, 45)),
    ]


async def test_choices(hass: HomeAssistant, setup, bambuddy) -> None:
    assert hass.states.get("select.beta_p1s_print_speed").state == "standard"
    # A speed is taken only during a job.
    with pytest.raises(HomeAssistantError) as error:
        await call(hass, "select", "select_option", "select.beta_p1s_print_speed", option="sport")
    assert error.value.translation_key == "no_job"
    bambuddy.set_state(2, "RUNNING")
    await refresh(hass, setup)
    await call(hass, "select", "select_option", "select.beta_p1s_print_speed", option="ludicrous")
    await call(hass, "select", "select_option", "select.alpha_h2c_active_nozzle", option="right")
    await call(hass, "select", "select_option", "select.alpha_h2c_airduct_mode", option="heating")
    with pytest.raises(HomeAssistantError) as error:
        await call(hass, "select", "select_option", "select.alpha_h2c_airduct_mode", option="laser")
    assert error.value.translation_key == "laser_mode"
    assert bambuddy.commands == [
        ("set_speed", (2, 4)),
        ("select_extruder", (1, 0)),
        ("set_airduct_mode", (1, "heating")),
    ]


async def test_switches(hass: HomeAssistant, setup, bambuddy) -> None:
    assert hass.states.get("switch.alpha_h2c_first_layer_inspection").state == STATE_ON
    assert hass.states.get("switch.alpha_h2c_spaghetti_detection").state == STATE_OFF
    await call(hass, "switch", "turn_on", "switch.alpha_h2c_spaghetti_detection")
    # The status calls it nozzle_clumping_detector, the command clump_detector.
    await call(hass, "switch", "turn_on", "switch.alpha_h2c_nozzle_clumping_detection")
    await call(hass, "switch", "turn_off", "switch.alpha_h2c_ams_filament_backup")
    assert bambuddy.commands == [
        ("set_print_option", (1, "spaghetti_detector", True)),
        ("set_print_option", (1, "clump_detector", True)),
        ("set_ams_backup", (1, False)),
    ]


async def test_refusal_is_readable(hass: HomeAssistant, setup, bambuddy) -> None:
    async def refused(*_):
        raise BambuPermissionError("API key lacks printers:control")

    bambuddy.set_chamber_light = refused
    with pytest.raises(HomeAssistantError) as error:
        await call(hass, "light", "turn_on", "light.alpha_h2c_chamber_light")
    assert error.value.translation_key == "not_allowed"


async def test_read_only_key(hass: HomeAssistant, entry, bambuddy, freezer) -> None:
    """Without "Control Printer": everything shows, nothing can be switched."""
    bambuddy.key_raw = {**bambuddy.key_raw, "permissions": ["printers:read", "camera:view"]}
    freezer.move_to(RECORDED_AT)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.alpha_h2c_print_status").state == "cancelled"
    assert hass.states.get("camera.alpha_h2c_camera") is not None
    for missing in (
        "button.alpha_h2c_pause_print",
        "light.alpha_h2c_chamber_light",
        "fan.beta_p1s_part_cooling_fan",
        "number.beta_p1s_bed_target_temperature",
        "select.beta_p1s_print_speed",
    ):
        assert hass.states.get(missing) is None
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"read_only_{entry.entry_id}") is not None
    # No cloud right: the Bambu account is not asked about.
    assert "cloud_status" not in bambuddy.calls


async def test_actions_for_filament_and_drying(hass: HomeAssistant, setup, bambuddy) -> None:
    await call(hass, DOMAIN, "load_filament", "sensor.alpha_h2c_ams_b_slot_3")
    await call(hass, DOMAIN, "load_filament", "sensor.alpha_h2c_right_external_spool")
    await call(hass, DOMAIN, "refresh_rfid", "sensor.alpha_h2c_ams_b_slot_3")
    await call(hass, DOMAIN, "refresh_rfid", "sensor.alpha_h2c_ams_ht_b_slot_1")
    await call(hass, DOMAIN, "unload_filament", device_id=device_id(hass, "sensor.alpha_h2c_print_status"))
    ams = device_id(hass, "sensor.alpha_h2c_ams_ht_b_slot_1")
    await call(hass, DOMAIN, "start_drying", device_id=ams, temperature=65, duration=8, filament="PETG")
    await call(hass, DOMAIN, "stop_drying", device_id=ams)
    await call(hass, "button", "press", "button.alpha_h2c_ams_a_stop_drying")
    assert bambuddy.commands == [
        ("load_filament", (1, 6)),
        ("load_filament", (1, 255)),
        ("refresh_slot", (1, 1, 2)),
        ("refresh_slot", (1, 129, 0)),
        ("unload_filament", (1,)),
        ("start_drying", (1, 129, 65, 8, "PETG", False)),
        ("stop_drying", (1, 129)),
        ("stop_drying", (1, 0)),
    ]


async def test_actions_refuse_the_wrong_target(hass: HomeAssistant, setup, bambuddy) -> None:
    printer = device_id(hass, "sensor.alpha_h2c_print_status")
    with pytest.raises(ServiceValidationError) as error:
        await call(hass, DOMAIN, "start_drying", device_id=printer, temperature=55, duration=4)
    assert error.value.translation_key == "not_an_ams"
    with pytest.raises(ServiceValidationError) as error:
        await call(hass, DOMAIN, "load_filament", "sensor.alpha_h2c_print_status")
    assert error.value.translation_key == "not_a_slot"
    with pytest.raises(ServiceValidationError) as error:
        await call(hass, DOMAIN, "unload_filament", device_id="nobody")
    assert error.value.translation_key == "unknown_device"
    assert bambuddy.commands == []


async def test_actions_for_the_job_and_the_axes(hass: HomeAssistant, setup, bambuddy) -> None:
    printer = device_id(hass, "sensor.beta_p1s_print_status")
    objects = await hass.services.async_call(
        DOMAIN, "get_print_objects", {"device_id": printer}, blocking=True, return_response=True
    )
    assert objects["objects"][0]["id"] == 390
    await call(hass, DOMAIN, "skip_objects", device_id=printer, objects=[390, "391"])
    await call(hass, DOMAIN, "move_axis", device_id=printer, axis="x", distance=10)
    await call(hass, DOMAIN, "move_axis", device_id=printer, axis="z", distance=-5)
    await call(hass, DOMAIN, "home_axes", device_id=printer)
    await call(hass, DOMAIN, "extrude", device_id=printer, distance=20)
    assert bambuddy.commands == [
        ("skip_objects", (2, [390, 391])),
        ("move_xy", (2, 10.0)),
        ("move_bed", (2, -5.0)),
        ("home_axes", (2, "all")),
        ("extrude", (2, 20.0)),
    ]


async def test_actions_for_maintenance_queue_makerworld(hass: HomeAssistant, setup, bambuddy) -> None:
    printer = device_id(hass, "sensor.alpha_h2c_print_status")
    task = hass.states.get("sensor.alpha_h2c_maintenance").attributes["tasks"][0]["id"]
    await call(hass, DOMAIN, "mark_maintenance_done", device_id=printer, task_id=task, notes="geschmiert")
    with pytest.raises(ServiceValidationError) as error:
        await call(hass, DOMAIN, "mark_maintenance_done", device_id=printer, task_id=99999)
    assert error.value.translation_key == "unknown_task"

    added = await hass.services.async_call(
        DOMAIN,
        "queue_add",
        {"device_id": printer, "library_file_id": 44, "plate_id": 1, "ams_mapping": [4]},
        blocking=True,
        return_response=True,
    )
    assert added == {"id": 77, "status": "pending", "position": 3}
    with pytest.raises(ServiceValidationError) as error:
        await call(hass, DOMAIN, "queue_add", device_id=printer)
    assert error.value.translation_key == "what_to_print"
    await call(hass, DOMAIN, "queue_start", item_id=8)
    await call(hass, DOMAIN, "queue_cancel", item_id=9)

    imported = await hass.services.async_call(
        DOMAIN,
        "makerworld_import",
        {"url": "https://makerworld.com/de/models/4711"},
        blocking=True,
        return_response=True,
    )
    assert imported == {"library_file_id": 99, "name": "Benchy"}
    assert bambuddy.commands == [
        ("perform_maintenance", (task, "geschmiert")),
        ("queue_add", ({"printer_id": 1, "library_file_id": 44, "plate_id": 1, "ams_mapping": [4]},)),
        ("queue_start", (8,)),
        ("queue_cancel", (9,)),
        ("makerworld_resolve", ("https://makerworld.com/de/models/4711",)),
        ("makerworld_import", (4711, 12)),
    ]


async def test_two_bambuddies_need_a_device(hass: HomeAssistant, setup, bambuddy, freezer) -> None:
    second = MockConfigEntry(
        domain=DOMAIN,
        title="Bambuddy (zwei)",
        unique_id="http://192.0.2.20:8050",
        data={**setup.data, "url": "http://192.0.2.20:8050", CONF_PRINTERS: []},
    )
    second.add_to_hass(hass)
    assert await hass.config_entries.async_setup(second.entry_id)
    await hass.async_block_till_done()
    with pytest.raises(ServiceValidationError) as error:
        await call(hass, DOMAIN, "queue_start", item_id=8)
    assert error.value.translation_key == "which_bambuddy"
    await call(hass, DOMAIN, "queue_start", item_id=8, device_id=device_id(hass, "sensor.alpha_h2c_print_status"))
    assert bambuddy.commands == [("queue_start", (8,))]


async def test_camera_and_cover(hass: HomeAssistant, setup, bambuddy, freezer) -> None:
    from homeassistant.components.camera import async_get_image

    image = await async_get_image(hass, "camera.alpha_h2c_camera")
    assert image.content == b"\xff\xd8jpeg"
    await async_get_image(hass, "camera.beta_p1s_camera")
    # One token serves all cameras; the picture comes with the token, not the key.
    assert bambuddy.calls.count("camera_token") == 1
    assert "camera_snapshot:1:camtoken" in bambuddy.calls

    # The cover was fetched when the job appeared, and is served from memory.
    cover = hass.states.get("image.alpha_h2c_cover_image")
    assert cover is not None and cover.state not in ("unknown", "unavailable")
    entity = hass.data["image"].get_entity("image.alpha_h2c_cover_image")
    assert await entity.async_image() == b"\x89PNGcover"
    assert bambuddy.calls.count("cover:1") == 1
    # Gamma has no job: no picture, and Bambuddy is not asked.
    assert hass.states.get("image.gamma_a1_mini_cover_image").state == "unknown"
    assert "cover:3" not in bambuddy.calls
    shown = cover.state
    bambuddy.set_state(1, "RUNNING", subtask_name="Anderes Teil")
    freezer.tick(timedelta(minutes=1))
    await refresh(hass, setup)
    # A new job is a new picture: the entity's time stamp moves.
    assert hass.states.get("image.alpha_h2c_cover_image").state != shown
    assert bambuddy.calls.count("cover:1") == 2


async def test_job_without_a_cover(hass: HomeAssistant, entry, bambuddy, freezer) -> None:
    """Bambuddy has no cover for some jobs: no picture, no error."""

    async def none(printer_id: int):
        bambuddy.calls.append(f"cover:{printer_id}")
        return None

    bambuddy.cover = none
    freezer.move_to(RECORDED_AT)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("image.alpha_h2c_cover_image").state == "unknown"
    # A job that ended is asked about once, not with every reading.
    await refresh(hass, entry)
    await refresh(hass, entry)
    assert bambuddy.calls.count("cover:1") == 1


async def test_diagnostics_hide_what_is_private(hass: HomeAssistant, setup) -> None:
    report = await async_get_config_entry_diagnostics(hass, setup)
    assert report["entry"]["data"]["api_key"] == REDACTED and report["entry"]["data"]["url"] == REDACTED
    text = str(report)
    assert "bb_test" not in text and URL not in text
    alpha = report["printers"]["1"]
    assert alpha["print_status"] == "cancelled" and alpha["last_result"]["reason"] == "userCancelled"
    assert alpha["status"]["ams"][0]["serial_number"] == REDACTED
    assert alpha["status"]["ams"][0]["tray"][1]["tag_uid"] == REDACTED
    assert alpha["status"]["subtask_name"] == REDACTED
    assert "SN" not in str(alpha["status"]["nozzle_rack"])
    assert report["bambuddy_version"] == "1.3.2" and "printers:control" in report["key"]["permissions"]


async def test_printer_gone_from_bambuddy(hass: HomeAssistant, entry, bambuddy, freezer) -> None:
    bambuddy.printers_raw = [item for item in bambuddy.printers_raw if item["id"] != 3]
    del bambuddy.statuses_raw[3]
    freezer.move_to(RECORDED_AT)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.gamma_a1_mini_print_status") is None
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"printer_gone_{entry.entry_id}")
    assert issue is not None and issue.translation_placeholders == {"count": "1"}
    assert dr.async_get(hass).async_get_device_by_identifier((DOMAIN, entry.entry_id), entry.entry_id) is not None


async def test_bambu_account_expired(hass: HomeAssistant, entry, bambuddy, freezer) -> None:
    bambuddy.cloud_raw = {"is_authenticated": True, "sign_in_expired": True}
    freezer.move_to(RECORDED_AT)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.bambuddy_192_0_2_10_bambu_account").state == STATE_OFF
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"cloud_expired_{entry.entry_id}") is not None
