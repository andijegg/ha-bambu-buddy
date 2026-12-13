"""Actions that need more than a button: filament, drying, objects, axes,
maintenance, the queue, MakerWorld."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_DEVICE_ID, ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN
from .coordinator import BambuCoordinator
from .plate_examples import LABELS

_DEVICE = {vol.Required(ATTR_DEVICE_ID): cv.string}
_ENTITY = {vol.Required(ATTR_ENTITY_ID): cv.entity_id}
_OPTIONAL_DEVICE = {vol.Optional(ATTR_DEVICE_ID): cv.string}


def _error(key: str, **placeholders: str) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN, translation_key=key, translation_placeholders=placeholders or None
    )


def _coordinators(hass: HomeAssistant) -> list[BambuCoordinator]:
    return [
        entry.runtime_data
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED
    ]


def _resolve_device(hass: HomeAssistant, device_id: str) -> tuple[BambuCoordinator, int, int | None]:
    """A device of ours -> its coordinator, printer and, for an AMS unit, the unit."""
    device = dr.async_get(hass).async_get(device_id)
    if device is None:
        raise _error("unknown_device")
    keys = {key for domain, key in device.identifiers if domain == DOMAIN}
    for coordinator in _coordinators(hass):
        for key in keys:
            found = coordinator.devices.get(key)
            if found is not None:
                return coordinator, found[0], found[1]
    raise _error("unknown_device")


def _printer(hass: HomeAssistant, call: ServiceCall) -> tuple[BambuCoordinator, int]:
    coordinator, printer_id, _ = _resolve_device(hass, call.data[ATTR_DEVICE_ID])
    return coordinator, printer_id


def _ams(hass: HomeAssistant, call: ServiceCall) -> tuple[BambuCoordinator, int, int]:
    coordinator, printer_id, ams_id = _resolve_device(hass, call.data[ATTR_DEVICE_ID])
    if ams_id is None:
        raise _error("not_an_ams")
    return coordinator, printer_id, ams_id


def _tray(hass: HomeAssistant, call: ServiceCall) -> tuple[BambuCoordinator, int, int, int | None]:
    """A slot's or spool holder's sensor -> coordinator, printer, tray number, AMS unit."""
    entity_id = call.data[ATTR_ENTITY_ID]
    entry = er.async_get(hass).async_get(entity_id)
    state = hass.states.get(entity_id)
    tray_id = state.attributes.get("tray_id") if state else None
    if entry is None or entry.device_id is None or not isinstance(tray_id, int):
        raise _error("not_a_slot")
    coordinator, printer_id, ams_id = _resolve_device(hass, entry.device_id)
    return coordinator, printer_id, tray_id, ams_id


def _server(hass: HomeAssistant, call: ServiceCall) -> BambuCoordinator:
    """The Bambuddy a call without a printer means: the device's, else the only one."""
    device_id = call.data.get(ATTR_DEVICE_ID)
    if device_id:
        device = dr.async_get(hass).async_get(device_id)
        entries = device.config_entries if device else set()
        for coordinator in _coordinators(hass):
            if coordinator.config_entry.entry_id in entries:
                return coordinator
        raise _error("unknown_device")
    coordinators = _coordinators(hass)
    if len(coordinators) != 1:
        raise _error("which_bambuddy")
    return coordinators[0]


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    async def load_filament(call: ServiceCall) -> None:
        coordinator, printer_id, tray_id, _ = _tray(hass, call)
        await coordinator.async_command(coordinator.client.load_filament(printer_id, tray_id))

    async def unload_filament(call: ServiceCall) -> None:
        coordinator, printer_id = _printer(hass, call)
        await coordinator.async_command(coordinator.client.unload_filament(printer_id))

    async def refresh_rfid(call: ServiceCall) -> None:
        coordinator, printer_id, tray_id, ams_id = _tray(hass, call)
        if ams_id is None:
            raise _error("not_a_slot")
        slot = tray_id - ams_id * 4 if ams_id < 128 else 0
        await coordinator.async_command(coordinator.client.refresh_slot(printer_id, ams_id, slot))

    async def start_drying(call: ServiceCall) -> None:
        coordinator, printer_id, ams_id = _ams(hass, call)
        await coordinator.async_command(
            coordinator.client.start_drying(
                printer_id,
                ams_id,
                call.data["temperature"],
                call.data["duration"],
                call.data.get("filament"),
                call.data.get("rotate_tray", False),
            )
        )

    async def stop_drying(call: ServiceCall) -> None:
        coordinator, printer_id, ams_id = _ams(hass, call)
        await coordinator.async_command(coordinator.client.stop_drying(printer_id, ams_id))

    async def get_print_objects(call: ServiceCall) -> ServiceResponse:
        coordinator, printer_id = _printer(hass, call)
        return await coordinator.async_command(coordinator.client.print_objects(printer_id))

    async def skip_objects(call: ServiceCall) -> None:
        coordinator, printer_id = _printer(hass, call)
        await coordinator.async_command(coordinator.client.skip_objects(printer_id, call.data["objects"]))

    async def move_axis(call: ServiceCall) -> None:
        coordinator, printer_id = _printer(hass, call)
        axis, distance = call.data["axis"], call.data["distance"]
        client = coordinator.client
        if axis == "z":
            command = client.move_bed(printer_id, distance)
        else:
            command = client.move_xy(printer_id, **{axis: distance})
        await coordinator.async_command(command)

    async def home_axes(call: ServiceCall) -> None:
        coordinator, printer_id = _printer(hass, call)
        await coordinator.async_command(coordinator.client.home_axes(printer_id, call.data.get("axes", "all")))

    async def extrude(call: ServiceCall) -> None:
        coordinator, printer_id = _printer(hass, call)
        await coordinator.async_command(coordinator.client.extrude(printer_id, call.data["distance"]))

    async def mark_maintenance_done(call: ServiceCall) -> None:
        coordinator, printer_id = _printer(hass, call)
        maintenance = coordinator.server.data.maintenance.get(printer_id)
        task_id = call.data["task_id"]
        if maintenance is None or all(task.id != task_id for task in maintenance.tasks):
            raise _error("unknown_task")
        await coordinator.async_command(coordinator.client.perform_maintenance(task_id, call.data.get("notes")))
        await coordinator.server.async_request_refresh()

    async def queue_add(call: ServiceCall) -> ServiceResponse:
        coordinator, printer_id = _printer(hass, call)
        if "library_file_id" not in call.data and "archive_id" not in call.data:
            raise _error("what_to_print")
        fields: dict[str, Any] = {key: value for key, value in call.data.items() if key != ATTR_DEVICE_ID}
        item = await coordinator.async_command(coordinator.client.queue_add(printer_id=printer_id, **fields))
        await coordinator.server.async_request_refresh()
        return {"id": item.id, "status": item.status, "position": item.position}

    async def queue_start(call: ServiceCall) -> None:
        coordinator = _server(hass, call)
        await coordinator.async_command(coordinator.client.queue_start(call.data["item_id"]))
        await coordinator.server.async_request_refresh()

    async def queue_cancel(call: ServiceCall) -> None:
        coordinator = _server(hass, call)
        await coordinator.async_command(coordinator.client.queue_cancel(call.data["item_id"]))
        await coordinator.server.async_request_refresh()

    async def makerworld_import(call: ServiceCall) -> ServiceResponse:
        coordinator = _server(hass, call)
        client = coordinator.client
        model_id, profile_id = call.data.get("model_id"), call.data.get("profile_id")
        if model_id is None:
            if "url" not in call.data:
                raise _error("which_model")
            resolved = await coordinator.async_command(client.makerworld_resolve(call.data["url"]))
            model_id = resolved.get("model_id")
            profile_id = profile_id or resolved.get("profile_id")
            if not isinstance(model_id, int):
                raise _error("which_model")
        return await coordinator.async_command(client.makerworld_import(model_id, profile_id))

    async def learn_plate(call: ServiceCall) -> None:
        coordinator, printer_id = _printer(hass, call)
        if not await coordinator.async_learn_plate(printer_id, call.data["shows"]):
            raise _error("no_plate_picture")

    async def forget_plate(call: ServiceCall) -> ServiceResponse:
        coordinator, printer_id = _printer(hass, call)
        return {"removed": await coordinator.async_forget_plate(printer_id, call.data.get("shows"))}

    register = hass.services.async_register
    register(DOMAIN, "learn_plate", learn_plate, vol.Schema({**_DEVICE, vol.Required("shows"): vol.In(list(LABELS))}))
    register(
        DOMAIN,
        "forget_plate",
        forget_plate,
        vol.Schema({**_DEVICE, vol.Optional("shows"): vol.In(list(LABELS))}),
        supports_response=SupportsResponse.OPTIONAL,
    )
    register(DOMAIN, "load_filament", load_filament, vol.Schema(_ENTITY))
    register(DOMAIN, "unload_filament", unload_filament, vol.Schema(_DEVICE))
    register(DOMAIN, "refresh_rfid", refresh_rfid, vol.Schema(_ENTITY))
    register(
        DOMAIN,
        "start_drying",
        start_drying,
        vol.Schema(
            {
                **_DEVICE,
                vol.Required("temperature"): vol.All(vol.Coerce(int), vol.Range(min=45, max=85)),
                vol.Required("duration"): vol.All(vol.Coerce(int), vol.Range(min=1, max=24)),
                vol.Optional("filament"): cv.string,
                vol.Optional("rotate_tray", default=False): cv.boolean,
            }
        ),
    )
    register(DOMAIN, "stop_drying", stop_drying, vol.Schema(_DEVICE))
    register(
        DOMAIN, "get_print_objects", get_print_objects, vol.Schema(_DEVICE), supports_response=SupportsResponse.ONLY
    )
    register(
        DOMAIN,
        "skip_objects",
        skip_objects,
        vol.Schema({**_DEVICE, vol.Required("objects"): vol.All(cv.ensure_list, [vol.Coerce(int)], vol.Length(min=1))}),
    )
    register(
        DOMAIN,
        "move_axis",
        move_axis,
        vol.Schema(
            {
                **_DEVICE,
                vol.Required("axis"): vol.In(["x", "y", "z"]),
                vol.Required("distance"): vol.All(vol.Coerce(float), vol.Range(min=-100, max=100)),
            }
        ),
    )
    register(
        DOMAIN,
        "home_axes",
        home_axes,
        vol.Schema({**_DEVICE, vol.Optional("axes", default="all"): vol.In(["all", "xy", "z"])}),
    )
    register(
        DOMAIN,
        "extrude",
        extrude,
        vol.Schema({**_DEVICE, vol.Required("distance"): vol.All(vol.Coerce(float), vol.Range(min=-100, max=100))}),
    )
    register(
        DOMAIN,
        "mark_maintenance_done",
        mark_maintenance_done,
        vol.Schema({**_DEVICE, vol.Required("task_id"): vol.Coerce(int), vol.Optional("notes"): cv.string}),
    )
    register(
        DOMAIN,
        "queue_add",
        queue_add,
        vol.Schema(
            {
                **_DEVICE,
                vol.Optional("library_file_id"): vol.Coerce(int),
                vol.Optional("archive_id"): vol.Coerce(int),
                vol.Optional("plate_id"): vol.Coerce(int),
                vol.Optional("ams_mapping"): vol.All(cv.ensure_list, [vol.Coerce(int)]),
                vol.Optional("manual_start"): cv.boolean,
                vol.Optional("timelapse"): cv.boolean,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    item = {**_OPTIONAL_DEVICE, vol.Required("item_id"): vol.Coerce(int)}
    register(DOMAIN, "queue_start", queue_start, vol.Schema(item))
    register(DOMAIN, "queue_cancel", queue_cancel, vol.Schema(item))
    register(
        DOMAIN,
        "makerworld_import",
        makerworld_import,
        vol.Schema(
            {
                **_OPTIONAL_DEVICE,
                vol.Optional("url"): cv.string,
                vol.Optional("model_id"): vol.Coerce(int),
                vol.Optional("profile_id"): vol.Coerce(int),
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
