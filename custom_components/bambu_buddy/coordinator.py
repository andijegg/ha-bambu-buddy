"""Reads one Bambuddy: its printers quickly, the rest now and then."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from . import plate_examples
from .api import (
    BambuAuthError,
    BambuClient,
    BambuError,
    BambuPermissionError,
    CloudStatus,
    FirmwareInfo,
    KeyInfo,
    Maintenance,
    PrinterInfo,
    PrinterState,
    PrintEvent,
    PrintStatus,
    PrintTracker,
    QueueItem,
    ServerUpdate,
    Snapshot,
    Statistics,
    UpdaterClient,
)
from .api.live import PRINTER_MESSAGES, listen
from .api.plate import PlateLooks, PlateView, PlateWatch
from .api.state import ACTIVE_STATES
from .const import (
    COMMAND_SETTLE,
    CONF_AUTO_ACKNOWLEDGE,
    CONF_CAMERA,
    CONF_MAINTENANCE,
    CONF_PLATE_AI,
    CONF_PLATE_AI_HINT,
    CONF_PLATE_AI_MINUTES,
    CONF_PLATE_EMPTY_MINUTES,
    CONF_PLATE_EMPTY_STATE,
    CONF_PLATE_PERSON,
    CONF_PLATE_PRESENCE,
    CONF_PLATE_SENSORS,
    CONF_QUEUE,
    CONF_STATISTICS,
    DEFAULT_AUTO_ACKNOWLEDGE,
    DEFAULT_PLATE_AI_MINUTES,
    DEFAULT_PLATE_EMPTY_MINUTES,
    DEFAULT_PLATE_EMPTY_STATE,
    DOMAIN,
    EVENT_BAMBU,
    LIVE_BACKOFF_FIRST,
    LIVE_BACKOFF_MAX,
    PERMISSION_CAMERA,
    PERMISSION_CLOUD,
    PERMISSION_CONTROL,
    PLATE_LIGHT_SETTLE,
    POLL_ALONE,
    POLL_LIVE,
    POLL_SERVER,
    POLL_VERDICT,
)
from .hms import HmsTexts
from .plate_ai import async_ask, same_picture, signature

_LOGGER = logging.getLogger(__name__)

type BambuConfigEntry = ConfigEntry[BambuCoordinator]

# The end time moves with every reading; below this it is left alone.
_END_TIME_JITTER = timedelta(seconds=90)
_QUEUE_WAITING = frozenset({"pending", "waiting", "scheduled"})


def plates_by_hand(items: Iterable[QueueItem], printer_id: int) -> list[QueueItem]:
    """The jobs of a printer that wait in Bambuddy's queue for a start by hand,
    the next one first. Empty while a released job has not started yet: Bambuddy
    is handing it to the printer, and a plate started now would follow it onto
    a full bed."""
    waiting = [item for item in items if item.printer_id == printer_id and item.status in _QUEUE_WAITING]
    if any(not item.manual_start for item in waiting):
        return []
    return sorted(waiting, key=lambda item: (item.position if item.position is not None else 1 << 30, item.id))
# Bambuddy's token lives 60 minutes.
CAMERA_TOKEN_LIFE = timedelta(minutes=45)


@dataclass(frozen=True, slots=True)
class PrinterData:
    """One printer after an update."""

    info: PrinterInfo
    state: PrinterState
    snapshot: Snapshot
    end_time: datetime | None


@dataclass(frozen=True, slots=True)
class ServerData:
    """What changes slowly. A part Bambuddy refused or that is turned off is
    None or empty."""

    maintenance: dict[int, Maintenance] = field(default_factory=dict)
    firmware: dict[int, FirmwareInfo] = field(default_factory=dict)
    queue: tuple[QueueItem, ...] | None = None
    statistics: Statistics | None = None
    update: ServerUpdate | None = None
    cloud: CloudStatus | None = None

    def waiting(self, printer_id: int | None = None) -> list[QueueItem]:
        """Queue items not started yet; for one printer or all."""
        return [
            item
            for item in self.queue or ()
            if item.status in _QUEUE_WAITING and (printer_id is None or item.printer_id == printer_id)
        ]

    def by_hand(self, printer_id: int) -> list[QueueItem]:
        """The plates of a printer that wait for a start by hand."""
        return plates_by_hand(self.queue or (), printer_id)


class BambuCoordinator(DataUpdateCoordinator[dict[int, PrinterData]]):
    """The printers of one Bambuddy server."""

    config_entry: BambuConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: BambuConfigEntry,
        client: BambuClient,
        printers: list[PrinterInfo],
        version: str | None,
        key_info: KeyInfo | None,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=POLL_ALONE,
            # A burst of live messages becomes one read.
            request_refresh_debouncer=Debouncer(hass, _LOGGER, cooldown=1.0, immediate=False),
        )
        self.client = client
        self.version = version
        # Set when an update helper runs next to Bambuddy.
        self.updater: UpdaterClient | None = None
        # None: Bambuddy's authentication is off, everything is allowed.
        self.key_info = key_info
        self.printers = {printer.id: printer for printer in printers}
        minutes = entry.options.get(CONF_AUTO_ACKNOWLEDGE, DEFAULT_AUTO_ACKNOWLEDGE)
        auto = {PrintStatus.CANCELLED: timedelta(minutes=minutes) if minutes else None}
        self._trackers = {printer.id: PrintTracker(auto) for printer in printers}
        # A sensor that sees the empty plate, per printer: (entity id, its watch).
        empty_state = entry.options.get(CONF_PLATE_EMPTY_STATE, DEFAULT_PLATE_EMPTY_STATE)
        hold = timedelta(minutes=entry.options.get(CONF_PLATE_EMPTY_MINUTES, DEFAULT_PLATE_EMPTY_MINUTES))
        self._plate_watches: dict[int, tuple[str, PlateWatch]] = {
            int(printer_id): (entity_id, PlateWatch(empty_state, hold))
            for printer_id, entity_id in (entry.options.get(CONF_PLATE_SENSORS) or {}).items()
            if int(printer_id) in self.printers and entity_id
        }
        # A model that looks at the camera picture, for the printers without a sensor of their own.
        self.plate_ai: str | None = entry.options.get(CONF_PLATE_AI) or None
        if not entry.options.get(CONF_CAMERA, True):
            self.plate_ai = None
        self._plate_hint: str | None = entry.options.get(CONF_PLATE_AI_HINT) or None
        interval = timedelta(minutes=entry.options.get(CONF_PLATE_AI_MINUTES, DEFAULT_PLATE_AI_MINUTES))
        # Sensors that know whether somebody is in the printers' room: a look only after a visit.
        # The main ones see a person (a camera); the others only stand in when those saw nobody.
        self._plate_person: list[str] = list(entry.options.get(CONF_PLATE_PERSON) or [])
        self._plate_presence: list[str] = list(entry.options.get(CONF_PLATE_PRESENCE) or [])
        self._plate_looks = {
            printer.id: PlateLooks(interval, by_presence=bool(self._plate_person or self._plate_presence))
            for printer in printers
            if printer.id not in self._plate_watches
        }
        # What the last look found, per printer; the picture it was asked about, small.
        self.plate_views: dict[int, PlateView] = {}
        self._plate_pictures: dict[int, bytes] = {}
        self._plate_agreed: dict[int, int] = {}
        self._plate_looking: set[int] = set()
        # Printers whose plate the model or a sensor reported clear, not a person.
        self._plate_not_by_hand: set[int] = set()
        # Printers whose print log was read for their present rest.
        self._log_read: set[int] = set()
        self._verdict_timer: CALLBACK_TYPE | None = None
        self._event_listeners: list[Callable[[int, PrintEvent], None]] = []
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        # "printer id:unit id" -> the serial the AMS unit reported.
        self._ams_serials: dict[str, str] = {}
        self.live_connected = False
        self.hms_texts = HmsTexts()
        self._camera_token: str | None = None
        # device key -> (printer id, AMS id or None), filled when the devices are registered.
        self.devices: dict[str, tuple[int, int | None]] = {}
        self.server_device_id: str | None = None
        self._camera_token_until = dt_util.utcnow()
        self.server = BambuServerCoordinator(hass, entry, self)

    def allowed(self, permission: str) -> bool:
        return self.key_info is None or permission in self.key_info.permissions

    def device_key(self, printer_id: int) -> str:
        """Names a printer in unique ids: its serial, else the entry and its id."""
        serial = self.printers[printer_id].serial
        return serial or f"{self.config_entry.entry_id}_{printer_id}"

    def ams_key(self, printer_id: int, ams_id: int) -> str:
        """Names an AMS unit: its serial, else the printer and the unit's id."""
        data = self.data.get(printer_id) if self.data else None
        unit = next((u for u in data.state.ams if u.id == ams_id), None) if data else None
        if unit is not None and unit.serial and unit.serial != "N/A":
            return unit.serial
        # A unit that does not say its serial just now keeps the one it said before:
        # otherwise it would show up as a second device.
        return self._ams_serials.get(f"{printer_id}:{ams_id}") or self.ams_fallback_key(printer_id, ams_id)

    def ams_fallback_key(self, printer_id: int, ams_id: int) -> str:
        return f"{self.device_key(printer_id)}_ams_{ams_id}"

    async def async_remember_ams(self) -> None:
        """Keeps the serials the units report, for the times they do not."""
        seen = dict(self._ams_serials)
        for printer_id, data in (self.data or {}).items():
            for unit in data.state.ams:
                if unit.serial and unit.serial != "N/A":
                    seen[f"{printer_id}:{unit.id}"] = unit.serial
        if seen != self._ams_serials:
            self._ams_serials = seen
            await self._async_save_acknowledged()

    def hms_errors(self, printer_id: int) -> list[dict[str, Any]]:
        """The printer's messages with their text in Home Assistant's language."""
        data = self.data[printer_id]
        language = self.hass.config.language
        return [
            {
                "code": error.code,
                "severity": error.severity,
                "text": self.hms_texts.text(error.code, language, data.info.model) or error.description,
                "description": error.description,
            }
            for error in data.state.hms_errors
        ]

    # --- the camera's token ----------------------------------------------

    async def async_camera_token(self, fresh: bool = False) -> str:
        """Bambuddy's camera takes a token in the address, good for an hour."""
        now = dt_util.utcnow()
        if fresh or self._camera_token is None or now >= self._camera_token_until:
            self._camera_token = await self.client.camera_token()
            self._camera_token_until = now + CAMERA_TOKEN_LIFE
        return self._camera_token

    # --- acknowledged job ends survive a restart -------------------------

    async def async_restore(self) -> None:
        stored = await self._store.async_load() or {}
        self._ams_serials = {str(key): str(serial) for key, serial in (stored.get("ams") or {}).items()}
        for printer_id, key in (stored.get("acknowledged") or {}).items():
            tracker = self._trackers.get(int(printer_id))
            if tracker is not None:
                tracker.restore(key)

    async def async_acknowledge(self, printer_id: int) -> bool:
        """The plate is clear: the end state goes back to idle."""
        tracker = self._trackers[printer_id]
        if not tracker.acknowledge():
            return False
        await self._async_save_acknowledged()
        await self.async_refresh()
        return True

    async def _async_plate_seen_empty(self, printer_id: int, entity_id: str) -> None:
        """The plate sensor saw the plate empty for long enough: as if "Plate cleared" was pressed."""
        _LOGGER.info("Plate of printer %s is empty according to %s", printer_id, entity_id)
        # What the model found empty is not kept as a picture of an empty plate: it would teach itself its errors.
        self._plate_not_by_hand.add(printer_id)
        data = (self.data or {}).get(printer_id)
        if data is not None and data.state.awaiting_plate_clear:
            try:
                await self.async_command(self.client.clear_plate(printer_id))
            except HomeAssistantError as err:
                # Home Assistant's own state still goes back to idle.
                _LOGGER.warning("Bambuddy did not take the cleared plate of printer %s: %s", printer_id, err)
        await self.async_acknowledge(printer_id)

    def _plate_room(self, sensors: list[str]) -> tuple[bool, datetime | None]:
        """Whether these sensors have somebody in the printers' room now, and when they last saw it left."""
        present = False
        left: datetime | None = None
        for entity_id in sensors:
            state = self.hass.states.get(entity_id)
            if state is None:
                continue
            if state.state == STATE_ON:
                present = True
            elif state.state == STATE_OFF and (left is None or state.last_changed > left):
                left = state.last_changed
        return present, left

    def plate_camera(self, printer_id: int) -> str | None:
        """The entity id of the printer's camera here, for the model to look through."""
        unique_id = f"{self.device_key(printer_id)}_camera"
        return er.async_get(self.hass).async_get_entity_id("camera", DOMAIN, unique_id)

    async def async_check_plate(self, printer_id: int) -> PlateView | None:
        """Looks at the plate now. While the plate waits, enough empty looks clear it."""
        if self.plate_ai is None or printer_id in self._plate_looking:
            return self.plate_views.get(printer_id)
        self._plate_looking.add(printer_id)
        try:
            view = await self._async_look_at_plate(printer_id)
        finally:
            self._plate_looking.discard(printer_id)
        if view is not None:
            self.plate_views[printer_id] = view
            self.async_update_listeners()
        looks = self._plate_looks.get(printer_id)
        data = (self.data or {}).get(printer_id)
        waiting = data is not None and data.snapshot.status in (
            PrintStatus.FINISHED,
            PrintStatus.FAILED,
            PrintStatus.CANCELLED,
        )
        if looks is not None and waiting and looks.result(view):
            await self._async_plate_seen_empty(printer_id, self.plate_ai)
        return view

    async def async_learn_plate(self, printer_id: int, label: str, by_itself: bool = False) -> bool:
        """Keeps the camera's present picture as what this printer's bed looks like for a label.

        `by_itself`: not asked for by the owner, kept among the newest few of its kind.
        """
        data = (self.data or {}).get(printer_id)
        if data is None or not data.state.connected or not self.allowed(PERMISSION_CAMERA):
            return False
        lit = data.state.chamber_light is False and self.allowed(PERMISSION_CONTROL)
        try:
            if lit:
                await self.client.set_chamber_light(printer_id, True)
                await asyncio.sleep(PLATE_LIGHT_SETTLE)
            try:
                picture = await self.client.camera_snapshot(printer_id, await self.async_camera_token())
            except BambuError as err:
                _LOGGER.warning("No camera picture of printer %s to learn from: %s", printer_id, err)
                return False
        finally:
            if lit:
                try:
                    await self.client.set_chamber_light(printer_id, False)
                except BambuError as err:
                    _LOGGER.debug("Light of printer %s stays on: %s", printer_id, err)
        if not picture:
            return False
        await self.hass.async_add_executor_job(
            plate_examples.save_auto if by_itself else plate_examples.save,
            Path(self.hass.config.path()),
            self.device_key(printer_id),
            label,
            picture,
        )
        self._plate_forget_answer(printer_id)
        return True

    async def async_forget_plate(self, printer_id: int, label: str | None) -> int:
        gone = await self.hass.async_add_executor_job(
            plate_examples.forget, Path(self.hass.config.path()), self.device_key(printer_id), label
        )
        self._plate_forget_answer(printer_id)
        return gone

    def _plate_keep_learning(
        self,
        printer_id: int,
        before: PrinterState,
        state: PrinterState,
        status: PrintStatus,
        events: list[PrintEvent],
    ) -> None:
        """Every print teaches: what the bed looks like when a print has ended, and after somebody cleared it."""
        label = None
        if PrintEvent.STARTED in events:
            self._plate_not_by_hand.discard(printer_id)
        if PrintEvent.FINISHED in events:
            label = "occupied"
        elif before.awaiting_plate_clear and not state.awaiting_plate_clear and state.connected:
            by_hand = printer_id not in self._plate_not_by_hand
            self._plate_not_by_hand.discard(printer_id)
            if by_hand and status not in (PrintStatus.PRINTING, PrintStatus.PAUSED):
                label = "empty"
        if label is not None:
            self.config_entry.async_create_task(
                self.hass, self.async_learn_plate(printer_id, label, by_itself=True), "bambu_buddy plate learns"
            )

    def _plate_forget_answer(self, printer_id: int) -> None:
        """What the model learns from changed: its last answer is not reused."""
        self._plate_pictures.pop(printer_id, None)
        self._plate_agreed.pop(printer_id, None)

    async def _async_look_at_plate(self, printer_id: int) -> PlateView | None:
        camera = self.plate_camera(printer_id)
        data = (self.data or {}).get(printer_id)
        if camera is None or data is None or not data.state.connected or not self.allowed(PERMISSION_CAMERA):
            return None
        # In the dark there is nothing to see: the light goes on for the look.
        lit = data.state.chamber_light is False and self.allowed(PERMISSION_CONTROL)
        try:
            if lit:
                await self.client.set_chamber_light(printer_id, True)
                await asyncio.sleep(PLATE_LIGHT_SETTLE)
            # Nothing moved since the last look: the model would say the same.
            small = None
            try:
                token = await self.async_camera_token()
                picture = await self.client.camera_snapshot(printer_id, token)
                small = await self.hass.async_add_executor_job(signature, picture) if picture else None
            except BambuError as err:
                _LOGGER.debug("No camera picture of printer %s: %s", printer_id, err)
            known = self.plate_views.get(printer_id)
            unchanged = same_picture(small, self._plate_pictures.get(printer_id))
            # A model can err once: an answer is only kept for an unchanged picture after it was given twice.
            if known is not None and unchanged and self._plate_agreed.get(printer_id, 0) >= 2:
                return known
            examples = await self.hass.async_add_executor_job(
                plate_examples.examples, Path(self.hass.config.path()), self.device_key(printer_id)
            )
            view = await async_ask(self.hass, self.plate_ai or "", camera, self._plate_hint, examples)
            if view is not None and small is not None:
                same_answer = known is not None and unchanged and known.plate == view.plate
                self._plate_agreed[printer_id] = self._plate_agreed.get(printer_id, 0) + 1 if same_answer else 1
                self._plate_pictures[printer_id] = small
            if view is not None:
                _LOGGER.info(
                    "Plate of printer %s: %s, %s, %s%% (%s)",
                    printer_id,
                    view.plate,
                    view.plate_type,
                    view.confidence,
                    view.note,
                )
            return view
        finally:
            if lit:
                try:
                    await self.client.set_chamber_light(printer_id, False)
                except BambuError as err:
                    _LOGGER.debug("Light of printer %s stays on: %s", printer_id, err)

    async def _async_save_acknowledged(self) -> None:
        await self._store.async_save(
            {
                "acknowledged": {
                    str(pid): tracker.acknowledged_key
                    for pid, tracker in self._trackers.items()
                    if tracker.acknowledged_key
                },
                "ams": self._ams_serials,
            }
        )

    # --- events ----------------------------------------------------------

    @callback
    def async_listen_events(self, listener: Callable[[int, PrintEvent], None]) -> CALLBACK_TYPE:
        self._event_listeners.append(listener)
        return lambda: self._event_listeners.remove(listener)

    # --- commands --------------------------------------------------------

    async def async_command(self, call: Awaitable[Any]) -> Any:
        """Sends a command; Bambuddy's refusal becomes an error a person can
        read. The status is read again once the printer has acted."""
        try:
            result = await call
        except BambuPermissionError as err:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="not_allowed") from err
        except BambuError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"reason": str(err)},
            ) from err

        async def _later(_: datetime) -> None:
            await self.async_request_refresh()

        self.config_entry.async_on_unload(async_call_later(self.hass, COMMAND_SETTLE, _later))
        return result

    # --- reading ---------------------------------------------------------

    async def _async_update_data(self) -> dict[int, PrinterData]:
        try:
            states = await self.client.statuses(list(self.printers))
        except BambuAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except BambuError as err:
            raise UpdateFailed(str(err)) from err

        now = dt_util.utcnow()
        data: dict[int, PrinterData] = {}
        awaiting = False
        job_ended = False
        acknowledged_before = {pid: tracker.acknowledged_key for pid, tracker in self._trackers.items()}
        for printer_id, info in self.printers.items():
            # A printer Bambuddy no longer reports counts as not connected.
            state = states.get(printer_id) or PrinterState.from_api({"id": printer_id, "connected": False})
            tracker = self._trackers[printer_id]
            snapshot = tracker.update(state, now)
            events = list(snapshot.events)

            if state.gcode_state in ACTIVE_STATES:
                self._log_read.discard(printer_id)
            elif (
                state.connected
                and (tracker.awaiting_verdict or printer_id not in self._log_read)
                and await self._async_read_log(printer_id, tracker)
            ):
                snapshot = tracker.update(state, now)
                events.extend(snapshot.events)
            awaiting = awaiting or tracker.awaiting_verdict

            watch = self._plate_watches.get(printer_id)
            if watch is not None:
                sensor = self.hass.states.get(watch[0])
                waiting = snapshot.status in (PrintStatus.FINISHED, PrintStatus.FAILED, PrintStatus.CANCELLED)
                if watch[1].update(waiting, sensor.state if sensor else None, now):
                    self.config_entry.async_create_task(
                        self.hass, self._async_plate_seen_empty(printer_id, watch[0]), "bambu_buddy plate seen empty"
                    )

            looks = self._plate_looks.get(printer_id) if self.plate_ai else None
            if looks is not None:
                waiting = state.connected and snapshot.status in (
                    PrintStatus.FINISHED,
                    PrintStatus.FAILED,
                    PrintStatus.CANCELLED,
                )
                main, others = self._plate_person, self._plate_presence
                if not main:
                    main, others = others, []
                room = (*self._plate_room(main), *self._plate_room(others))
                if looks.due(waiting, now, *room) and printer_id not in self._plate_looking:
                    self.config_entry.async_create_task(
                        self.hass, self.async_check_plate(printer_id), "bambu_buddy plate look"
                    )

            previous = (self.data or {}).get(printer_id)
            if self.plate_ai and previous is not None:
                self._plate_keep_learning(printer_id, previous.state, state, snapshot.status, events)
            data[printer_id] = PrinterData(info, state, snapshot, _end_time(state, snapshot, now, previous))
            for event in events:
                job_ended = job_ended or event in (PrintEvent.FINISHED, PrintEvent.CANCELLED, PrintEvent.FAILED)
                self.hass.bus.async_fire(
                    EVENT_BAMBU,
                    {
                        "printer_id": printer_id,
                        "serial": info.serial,
                        "name": info.name,
                        "type": event.value,
                        "job": state.job_name,
                    },
                )
                for listener in list(self._event_listeners):
                    listener(printer_id, event)

        if acknowledged_before != {pid: tracker.acknowledged_key for pid, tracker in self._trackers.items()}:
            # A plate reported clear in another app, or a new job: kept across a restart.
            await self._async_save_acknowledged()
        self._async_schedule_verdict(awaiting)
        if job_ended:
            # Print hours, queue and totals moved.
            self.hass.async_create_task(self.server.async_request_refresh(), eager_start=False)
        return data

    async def _async_read_log(self, printer_id: int, tracker: PrintTracker) -> bool:
        """The printer's newest log entry into its tracker. False: not read."""
        try:
            entry = await self.client.last_print(printer_id)
        except BambuError as err:
            # The state still shows; the log is asked again with the next read.
            _LOGGER.debug("Print log of printer %s not read: %s", printer_id, err)
            return False
        tracker.apply_log_entry(entry)
        self._log_read.add(printer_id)
        return True

    @callback
    def _async_schedule_verdict(self, awaiting: bool) -> None:
        """While a verdict is open, read again soon."""
        if self._verdict_timer is not None:
            self._verdict_timer()
            self._verdict_timer = None
        if not awaiting:
            return

        async def _again(_: datetime) -> None:
            self._verdict_timer = None
            await self.async_request_refresh()

        self._verdict_timer = async_call_later(self.hass, POLL_VERDICT, _again)

    # --- live ------------------------------------------------------------

    @callback
    def async_handle_message(self, message: dict[str, Any]) -> None:
        """A message of the live connection."""
        kind = message.get("type")
        if kind not in PRINTER_MESSAGES:
            return
        printer_id = message.get("printer_id")
        tracker = self._trackers.get(printer_id) if isinstance(printer_id, int) else None
        if kind == "print_complete" and tracker is not None:
            payload = message.get("data")
            if isinstance(payload, dict):
                tracker.apply_print_complete(payload, dt_util.utcnow())
            # The log has the details (reason, weight): read it once more.
            self._log_read.discard(printer_id)
        self.hass.async_create_task(self.async_request_refresh(), eager_start=True)

    @callback
    def async_set_live(self, connected: bool) -> None:
        self.live_connected = connected
        self.update_interval = POLL_LIVE if connected else POLL_ALONE

    async def async_run_live(self) -> None:
        """Keeps the live connection up until the entry unloads. The timer
        goes on whatever the socket does."""
        session = async_get_clientsession(self.hass, verify_ssl=self.client.ssl)
        backoff = LIVE_BACKOFF_FIRST
        while True:
            connected = False

            def _connected() -> None:
                nonlocal connected
                connected = True
                self.async_set_live(True)

            try:
                await listen(session, self.client, self.async_handle_message, _connected)
            except BambuAuthError:
                # The key may lack websocket:connect, or was changed. The
                # status read notices a dead key by itself.
                _LOGGER.debug("Live connection refused")
                backoff = LIVE_BACKOFF_MAX
            except BambuError as err:
                _LOGGER.debug("Live connection ended: %s", err)
            finally:
                self.async_set_live(False)
            if connected:
                backoff = LIVE_BACKOFF_FIRST
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, LIVE_BACKOFF_MAX)

    async def async_shutdown(self) -> None:
        if self._verdict_timer is not None:
            self._verdict_timer()
            self._verdict_timer = None
        await self.server.async_shutdown()
        await super().async_shutdown()


class BambuServerCoordinator(DataUpdateCoordinator[ServerData]):
    """Maintenance, firmware, queue, totals, updates, the Bambu account."""

    config_entry: BambuConfigEntry

    def __init__(self, hass: HomeAssistant, entry: BambuConfigEntry, printers: BambuCoordinator) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} server",
            update_interval=POLL_SERVER,
            request_refresh_debouncer=Debouncer(hass, _LOGGER, cooldown=5.0, immediate=False),
        )
        self._printers = printers

    async def _async_part(self, name: str, call: Callable[[], Awaitable[Any]], empty: Any) -> Any:
        """One part; a refusal or failure leaves it empty and the rest alone."""
        try:
            return await call()
        except BambuAuthError:
            raise
        except BambuError as err:
            _LOGGER.debug("%s not read: %s", name, err)
            return empty

    async def _async_update_data(self) -> ServerData:
        client = self._printers.client
        options = self.config_entry.options
        try:
            return ServerData(
                maintenance=(
                    await self._async_part("maintenance", client.maintenance, {})
                    if options.get(CONF_MAINTENANCE, True)
                    else {}
                ),
                firmware=await self._async_part("firmware", client.firmware, {}),
                queue=(
                    _tuple(await self._async_part("queue", client.queue, None))
                    if options.get(CONF_QUEUE, True)
                    else None
                ),
                statistics=(
                    await self._async_part("statistics", client.statistics, None)
                    if options.get(CONF_STATISTICS, True)
                    else None
                ),
                update=await self._async_part("update", client.server_update, None),
                cloud=(
                    await self._async_part("cloud", client.cloud_status, None)
                    if self._printers.allowed(PERMISSION_CLOUD)
                    else None
                ),
            )
        except BambuAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err


def _tuple(items: list[QueueItem] | None) -> tuple[QueueItem, ...] | None:
    return tuple(items) if items is not None else None


def _end_time(state: PrinterState, snapshot: Snapshot, now: datetime, previous: PrinterData | None) -> datetime | None:
    if not snapshot.active or not state.remaining_minutes:
        return None
    end = (now + timedelta(minutes=state.remaining_minutes)).replace(second=0, microsecond=0)
    if previous is not None and previous.end_time is not None and abs(end - previous.end_time) < _END_TIME_JITTER:
        return previous.end_time
    return end
