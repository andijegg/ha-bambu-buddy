"""A Home Assistant with the integration, and a Bambuddy that is not there."""

from __future__ import annotations

import asyncio
import copy
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.const import CONF_API_KEY, CONF_URL, CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.bambu_buddy.api import (
    BambuAuthError,
    CloudStatus,
    FirmwareInfo,
    KeyInfo,
    Maintenance,
    PrinterInfo,
    PrinterState,
    PrintLogEntry,
    QueueItem,
    ServerUpdate,
    Statistics,
)
from custom_components.bambu_buddy.const import CONF_PRINTERS, DOMAIN

from ..conftest import load

URL = "http://192.0.2.10:8050"
# The moment the recordings were made: three minutes after Alpha was stopped.
RECORDED_AT = "2026-11-22 21:50:00+00:00"


class FakeBambuddy:
    """Answers like the recorded Bambuddy. Tests change `statuses_raw`,
    `logs_raw` and `error` to play what happens next."""

    def __init__(self) -> None:
        self.url = URL
        self.has_key = True
        self.ssl = True
        self.printers_raw = load("printers.json")
        self.statuses_raw: dict[int, dict[str, Any]] = {
            1: load("status_h2c_failed.json"),
            2: load("status_p1s_finish.json"),
            3: load("status_a1mini_idle.json"),
        }
        self.logs_raw: dict[int, list[dict[str, Any]]] = {
            1: load("print_log_h2c.json")["items"],
            2: load("print_log_p1s.json")["items"],
            3: [],
        }
        self.key_raw = load("auth_me.json")
        self.maintenance_raw = load("maintenance.json")
        self.firmware_raw = load("firmware.json")
        self.queue_raw = load("queue.json")
        self.statistics_raw = load("statistics.json")
        self.update_raw = load("update_check.json")
        self.cloud_raw = load("cloud_status.json")
        self.makerworld_raw = load("makerworld_status.json")
        # Every command sent, as (name, arguments).
        self.commands: list[tuple[str, tuple[Any, ...]]] = []
        # What signing in answers, and who the signed-in person is.
        self.login_answer: dict[str, Any] = {"access_token": "session-1", "requires_2fa": False}
        self.person_raw = {**self.key_raw, "permissions": [*self.key_raw["permissions"], "api_keys:create"]}
        self.cloud_login_answer: dict[str, Any] = {"success": True, "needs_verification": False, "message": "ok"}
        self.auth_on = True
        # Raised by every call while set.
        self.error: Exception | None = None
        self.calls: list[str] = []

    def _call(self, name: str) -> None:
        self.calls.append(name)
        if self.error is not None:
            raise self.error

    def set_state(self, printer_id: int, state: str, **changes: Any) -> None:
        raw = copy.deepcopy(self.statuses_raw[printer_id])
        raw["state"] = state
        raw.update(changes)
        self.statuses_raw[printer_id] = raw

    async def health(self) -> bool:
        self._call("health")
        return True

    async def version(self) -> str:
        self._call("version")
        return "1.3.2"

    async def auth_enabled(self) -> bool:
        self._call("auth_enabled")
        return self.auth_on

    async def key_info(self) -> KeyInfo:
        self._call("key_info")
        return KeyInfo.from_api(self.key_raw)

    async def printers(self) -> list[PrinterInfo]:
        self._call("printers")
        return [PrinterInfo.from_api(item) for item in self.printers_raw]

    async def statuses(self, printer_ids: list[int]) -> dict[int, PrinterState]:
        self._call("statuses")
        return {
            printer_id: PrinterState.from_api(self.statuses_raw[printer_id])
            for printer_id in printer_ids
            if printer_id in self.statuses_raw
        }

    async def last_print(self, printer_id: int) -> PrintLogEntry | None:
        self._call(f"last_print:{printer_id}")
        items = self.logs_raw.get(printer_id) or []
        return PrintLogEntry.from_api(items[0]) if items else None

    # --- the slow parts ---------------------------------------------------

    async def maintenance(self) -> dict[int, Maintenance]:
        self._call("maintenance")
        return {int(item["printer_id"]): Maintenance.from_api(item) for item in self.maintenance_raw}

    async def firmware(self) -> dict[int, FirmwareInfo]:
        self._call("firmware")
        return {int(item["printer_id"]): FirmwareInfo.from_api(item) for item in self.firmware_raw["updates"]}

    async def queue(self) -> list[QueueItem]:
        self._call("queue")
        return [QueueItem.from_api(item) for item in self.queue_raw]

    async def statistics(self) -> Statistics:
        self._call("statistics")
        return Statistics.from_api(self.statistics_raw)

    async def server_update(self) -> ServerUpdate:
        self._call("server_update")
        return ServerUpdate.from_api(self.update_raw)

    async def cloud_status(self) -> CloudStatus:
        self._call("cloud_status")
        return CloudStatus.from_api(self.cloud_raw, self.makerworld_raw)

    async def camera_token(self) -> str:
        self._call("camera_token")
        return "camtoken"

    async def camera_snapshot(self, printer_id: int, token: str) -> bytes:
        self._call(f"camera_snapshot:{printer_id}:{token}")
        return b"\xff\xd8jpeg"

    def camera_stream_url(self, printer_id: int, token: str, fps: int = 10) -> str:
        return f"{self.url}/api/v1/printers/{printer_id}/camera/stream?fps={fps}&token={token}"

    async def cover(self, printer_id: int) -> tuple[bytes, str] | None:
        self._call(f"cover:{printer_id}")
        return (b"\x89PNGcover", "image/png")

    async def print_objects(self, printer_id: int) -> dict[str, Any]:
        self._call("print_objects")
        return {"objects": [{"id": 390, "name": "Schnur", "skipped": False}], "total": 1}

    async def queue_add(self, **fields: Any) -> QueueItem:
        self._call("queue_add")
        self.commands.append(("queue_add", (fields,)))
        return QueueItem.from_api({"id": 77, "status": "pending", "position": 3, **fields})

    async def makerworld_resolve(self, url: str) -> dict[str, Any]:
        self.commands.append(("makerworld_resolve", (url,)))
        return {"model_id": 4711, "profile_id": 12}

    async def makerworld_import(self, model_id: int, profile_id: int | None = None) -> dict[str, Any]:
        self.commands.append(("makerworld_import", (model_id, profile_id)))
        return {"library_file_id": 99, "name": "Benchy"}

    # --- signing in --------------------------------------------------------

    async def login(self, username: str, password: str) -> dict[str, Any]:
        self._call("login")
        if password != "richtig":
            raise BambuAuthError("Incorrect username or password")
        return self.login_answer

    async def verify_2fa(self, pre_auth_token: str, code: str, method: str | None = None) -> str:
        self._call("verify_2fa")
        if code != "123456":
            raise BambuAuthError("Invalid code")
        return "session-2fa"

    async def session_permissions(self, session_token: str) -> KeyInfo:
        self._call("session_permissions")
        return KeyInfo.from_api(self.person_raw)

    async def create_api_key(self, session_token: str, name: str, **rights: bool) -> str:
        self._call("create_api_key")
        self.commands.append(("create_api_key", (session_token, name, rights)))
        return "bb_created"

    async def cloud_login(self, email: str, password: str, region: str = "global") -> dict[str, Any]:
        self.commands.append(("cloud_login", (email, region)))
        return self.cloud_login_answer

    async def cloud_verify(self, email: str, code: str, tfa_key: str | None, region: str = "global") -> dict[str, Any]:
        self.commands.append(("cloud_verify", (email, code, tfa_key)))
        if code != "654321":
            return {"success": False, "message": "wrong"}
        return {"success": True, "message": "ok"}

    def __getattr__(self, name: str) -> Any:
        """Every other command is recorded and succeeds."""
        if name.startswith("_") or name not in COMMANDS:
            raise AttributeError(name)

        async def command(*args: Any, **kwargs: Any) -> None:
            self._call(name)
            self.commands.append((name, (*args, *kwargs.values())))

        return command


COMMANDS = frozenset(
    {
        "pause",
        "resume",
        "stop",
        "set_chamber_light",
        "clear_plate",
        "refresh_status",
        "clear_hms",
        "set_speed",
        "set_nozzle_temperature",
        "set_bed_temperature",
        "set_chamber_temperature",
        "set_fan",
        "set_airduct_mode",
        "select_extruder",
        "set_print_option",
        "set_ams_backup",
        "load_filament",
        "unload_filament",
        "refresh_slot",
        "start_drying",
        "stop_drying",
        "skip_objects",
        "home_axes",
        "move_xy",
        "move_bed",
        "extrude",
        "perform_maintenance",
        "queue_start",
        "queue_cancel",
    }
)


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations: None) -> None:
    """Home Assistant loads integrations from custom_components."""


@pytest.fixture
def bambuddy() -> FakeBambuddy:
    return FakeBambuddy()


@pytest.fixture(autouse=True)
def _patched(bambuddy: FakeBambuddy):
    """The integration talks to the fake, and its live connection waits."""

    async def never(*_: Any, **__: Any) -> None:
        await asyncio.Event().wait()

    with (
        patch("custom_components.bambu_buddy.coordinator.COMMAND_SETTLE", 0),
        patch("custom_components.bambu_buddy.BambuClient", return_value=bambuddy),
        patch("custom_components.bambu_buddy.config_flow.BambuClient", return_value=bambuddy),
        patch("custom_components.bambu_buddy.coordinator.listen", never),
    ):
        yield


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Bambuddy (192.0.2.10)",
        unique_id=URL,
        data={CONF_URL: URL, CONF_API_KEY: "bb_test", CONF_VERIFY_SSL: True, CONF_PRINTERS: [1, 2, 3]},
    )
    config_entry.add_to_hass(hass)
    return config_entry


@pytest.fixture
async def setup(hass: HomeAssistant, entry: MockConfigEntry, freezer) -> MockConfigEntry:
    freezer.move_to(RECORDED_AT)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
