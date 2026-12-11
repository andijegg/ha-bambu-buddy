"""HTTP client for Bambuddy's REST API. No Home Assistant imports."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

import aiohttp

from .errors import (
    BambuApiError,
    BambuAuthError,
    BambuConnectionError,
    BambuNotFoundError,
    BambuPermissionError,
)
from .models import (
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

API_PREFIX = "/api/v1"
DEFAULT_TIMEOUT = 10


def normalize_url(address: str) -> str:
    """What a person types -> the base address.

    "192.168.1.50:8050", "http://host:8050/", "https://bambuddy.example.com/api/v1"
    all work. Without a scheme it is http.
    """
    text = address.strip()
    if not text:
        raise ValueError("empty address")
    if "://" not in text:
        text = "http://" + text
    parts = urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"not an http address: {address!r}")
    path = parts.path.rstrip("/")
    if path.endswith(API_PREFIX):
        path = path[: -len(API_PREFIX)]
    return f"{parts.scheme}://{parts.netloc}{path}"


class BambuClient:
    """One Bambuddy server, one API key."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        url: str,
        api_key: str | None = None,
        *,
        verify_ssl: bool = True,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        self._session = session
        self.url = normalize_url(url)
        self._api_key = api_key
        self._ssl = verify_ssl
        self._timeout = aiohttp.ClientTimeout(total=timeout)

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any = None,
        api: bool = True,
        auth: bool = True,
        bearer: str | None = None,
        raw: bool = False,
    ) -> Any:
        url = self.url + (API_PREFIX if api else "") + path
        headers = {} if raw else {"Accept": "application/json"}
        if bearer:
            # A person's session, used only while setting up.
            headers["Authorization"] = f"Bearer {bearer}"
        elif auth and self._api_key:
            headers["X-API-Key"] = self._api_key
        if params:
            # aiohttp takes no booleans; Bambuddy reads "true"/"false".
            params = {
                key: ("true" if value else "false") if isinstance(value, bool) else value
                for key, value in params.items()
                if value is not None
            }
        try:
            async with self._session.request(
                method, url, params=params, json=json, headers=headers, timeout=self._timeout, ssl=self._ssl
            ) as response:
                if response.status >= 400:
                    raise _error(response.status, await _detail(response))
                if response.status == 204:
                    return None
                if raw:
                    return await response.read(), response.content_type
                try:
                    return await response.json(content_type=None)
                except ValueError as err:
                    raise BambuApiError(response.status, "answer is not JSON") from err
        except (TimeoutError, aiohttp.ClientError) as err:
            # Never the error's own text: it may carry the address with a token.
            raise BambuConnectionError(f"no answer from Bambuddy ({type(err).__name__})") from err

    @property
    def has_key(self) -> bool:
        return bool(self._api_key)

    @property
    def ssl(self) -> bool:
        """What aiohttp takes as `ssl`: True verifies the certificate."""
        return self._ssl

    def websocket_url(self) -> str:
        """Without the token: `ws://host/api/v1/ws`."""
        return "ws" + self.url[len("http") :] + API_PREFIX + "/ws"

    # --- without a key -------------------------------------------------

    async def health(self) -> bool:
        data = await self._request("GET", "/health", api=False, auth=False)
        return isinstance(data, dict) and data.get("status") == "healthy"

    async def version(self) -> str | None:
        data = await self._request("GET", "/updates/version", auth=False)
        return data.get("version") if isinstance(data, dict) else None

    async def auth_enabled(self) -> bool:
        data = await self._request("GET", "/auth/status", auth=False)
        return bool(isinstance(data, dict) and data.get("auth_enabled"))

    # --- reading -------------------------------------------------------

    async def key_info(self) -> KeyInfo:
        return KeyInfo.from_api(await self._request("GET", "/auth/me"))

    async def printers(self) -> list[PrinterInfo]:
        data = await self._request("GET", "/printers/")
        return [PrinterInfo.from_api(item) for item in data or []]

    async def status(self, printer_id: int) -> PrinterState:
        return PrinterState.from_api(await self._request("GET", f"/printers/{printer_id}/status"))

    async def statuses(self, printer_ids: list[int]) -> dict[int, PrinterState]:
        """All printers in one request."""
        data = await self._request(
            "GET", "/bulk/printer-statuses", params={"ids": ",".join(str(i) for i in printer_ids)}
        )
        states = [PrinterState.from_api(item) for item in data or [] if isinstance(item, dict) and "id" in item]
        return {state.id: state for state in states}

    async def print_log(self, printer_id: int, limit: int = 1) -> list[PrintLogEntry]:
        """Newest first."""
        data = await self._request(
            "GET",
            "/print-log/",
            params={"printer_id": printer_id, "limit": limit, "sort_by": "date", "sort_dir": "desc"},
        )
        items = data.get("items") if isinstance(data, dict) else data
        return [PrintLogEntry.from_api(item) for item in items or []]

    async def last_print(self, printer_id: int) -> PrintLogEntry | None:
        entries = await self.print_log(printer_id, limit=1)
        return entries[0] if entries else None

    # --- tokens for the WebSocket and the camera -----------------------

    async def websocket_token(self) -> str:
        return _token(await self._request("POST", "/auth/ws-token"))

    async def camera_token(self) -> str:
        return _token(await self._request("POST", "/printers/camera/stream-token"))

    # --- control -------------------------------------------------------

    async def pause(self, printer_id: int) -> None:
        await self._request("POST", f"/printers/{printer_id}/print/pause")

    async def resume(self, printer_id: int) -> None:
        await self._request("POST", f"/printers/{printer_id}/print/resume")

    async def stop(self, printer_id: int) -> None:
        await self._request("POST", f"/printers/{printer_id}/print/stop")

    async def set_chamber_light(self, printer_id: int, on: bool) -> None:
        await self._request("POST", f"/printers/{printer_id}/chamber-light", params={"on": on})

    async def clear_plate(self, printer_id: int) -> None:
        await self._request("POST", f"/printers/{printer_id}/clear-plate")

    async def refresh_status(self, printer_id: int) -> None:
        await self._request("POST", f"/printers/{printer_id}/refresh-status")

    async def clear_hms(self, printer_id: int) -> None:
        await self._request("POST", f"/printers/{printer_id}/hms/clear")

    async def set_speed(self, printer_id: int, level: int) -> None:
        """1 silent, 2 standard, 3 sport, 4 ludicrous."""
        await self._request("POST", f"/printers/{printer_id}/print-speed", params={"mode": level})

    async def set_nozzle_temperature(self, printer_id: int, target: int, extruder: int = 0) -> None:
        """`extruder`: 0 right (the only one on most printers), 1 left."""
        await self._request(
            "POST", f"/printers/{printer_id}/temperature/nozzle", params={"target": target, "nozzle": extruder}
        )

    async def set_bed_temperature(self, printer_id: int, target: int) -> None:
        await self._request("POST", f"/printers/{printer_id}/temperature/bed", params={"target": target})

    async def set_chamber_temperature(self, printer_id: int, target: int) -> None:
        await self._request("POST", f"/printers/{printer_id}/temperature/chamber", params={"target": target})

    async def set_fan(self, printer_id: int, fan: str, percent: int) -> None:
        """`fan`: part, aux, aux2 or chamber."""
        await self._request("POST", f"/printers/{printer_id}/fan-speed", params={"fan": fan, "speed": percent})

    async def set_airduct_mode(self, printer_id: int, mode: str) -> None:
        """`mode`: cooling or heating."""
        await self._request("POST", f"/printers/{printer_id}/airduct-mode", params={"mode": mode})

    async def select_extruder(self, printer_id: int, extruder: int) -> None:
        await self._request("POST", f"/printers/{printer_id}/select-extruder", params={"extruder": extruder})

    async def set_print_option(self, printer_id: int, name: str, enabled: bool) -> None:
        await self._request(
            "POST", f"/printers/{printer_id}/print-options", params={"module_name": name, "enabled": enabled}
        )

    async def set_ams_backup(self, printer_id: int, enabled: bool) -> None:
        await self._request("POST", f"/printers/{printer_id}/ams-backup", params={"enabled": enabled})

    # --- filament -------------------------------------------------------

    async def load_filament(self, printer_id: int, tray_id: int, extruder: int | None = None) -> None:
        await self._request(
            "POST", f"/printers/{printer_id}/ams/load", params={"tray_id": tray_id, "extruder_id": extruder}
        )

    async def unload_filament(self, printer_id: int) -> None:
        await self._request("POST", f"/printers/{printer_id}/ams/unload")

    async def refresh_slot(self, printer_id: int, ams_id: int, slot: int) -> None:
        """Reads the spool's chip again."""
        await self._request("POST", f"/printers/{printer_id}/ams/{ams_id}/slot/{slot}/refresh")

    async def start_drying(
        self,
        printer_id: int,
        ams_id: int,
        temperature: int,
        hours: int,
        filament: str | None = None,
        rotate_tray: bool = False,
    ) -> None:
        await self._request(
            "POST",
            f"/printers/{printer_id}/drying/start",
            params={
                "ams_id": ams_id,
                "temp": temperature,
                "duration": hours,
                "filament": filament,
                "rotate_tray": rotate_tray,
            },
        )

    async def stop_drying(self, printer_id: int, ams_id: int) -> None:
        await self._request("POST", f"/printers/{printer_id}/drying/stop", params={"ams_id": ams_id})

    # --- the running job ------------------------------------------------

    async def print_objects(self, printer_id: int) -> dict[str, Any]:
        data = await self._request("GET", f"/printers/{printer_id}/print/objects")
        return data if isinstance(data, dict) else {}

    async def skip_objects(self, printer_id: int, object_ids: list[int]) -> None:
        await self._request("POST", f"/printers/{printer_id}/print/skip-objects", json=object_ids)

    # --- moving ---------------------------------------------------------

    async def home_axes(self, printer_id: int, axes: str = "all") -> None:
        await self._request("POST", f"/printers/{printer_id}/home-axes", params={"axes": axes})

    async def move_xy(self, printer_id: int, x: float = 0, y: float = 0) -> None:
        await self._request("POST", f"/printers/{printer_id}/xy-jog", params={"x": x, "y": y})

    async def move_bed(self, printer_id: int, distance: float) -> None:
        await self._request("POST", f"/printers/{printer_id}/bed-jog", params={"distance": distance})

    async def extrude(self, printer_id: int, distance: float) -> None:
        """Millimetres; negative retracts."""
        await self._request("POST", f"/printers/{printer_id}/extruder-jog", params={"distance": distance})

    # --- pictures -------------------------------------------------------

    async def camera_snapshot(self, printer_id: int, token: str) -> bytes | None:
        data = await self._request(
            "GET", f"/printers/{printer_id}/camera/snapshot", params={"token": token}, auth=False, raw=True
        )
        return data[0] if data else None

    def camera_stream_url(self, printer_id: int, token: str, fps: int = 10) -> str:
        """Carries the token: never log it."""
        return f"{self.url}{API_PREFIX}/printers/{printer_id}/camera/stream?fps={fps}&token={token}"

    async def cover(self, printer_id: int) -> tuple[bytes, str] | None:
        """The running job's cover image and its type; None when there is none."""
        try:
            data = await self._request("GET", f"/printers/{printer_id}/cover", raw=True)
        except BambuNotFoundError:
            return None
        return data if data and data[0] else None

    # --- the server -----------------------------------------------------

    async def maintenance(self) -> dict[int, Maintenance]:
        data = await self._request("GET", "/maintenance/overview")
        return {
            int(item["printer_id"]): Maintenance.from_api(item)
            for item in data or []
            if isinstance(item, dict) and "printer_id" in item
        }

    async def perform_maintenance(self, item_id: int, notes: str | None = None) -> None:
        await self._request("POST", f"/maintenance/items/{item_id}/perform", json={"notes": notes})

    async def firmware(self) -> dict[int, FirmwareInfo]:
        data = await self._request("GET", "/firmware/updates")
        items = data.get("updates") if isinstance(data, dict) else data
        return {
            int(item["printer_id"]): FirmwareInfo.from_api(item)
            for item in items or []
            if isinstance(item, dict) and "printer_id" in item
        }

    async def queue(self) -> list[QueueItem]:
        data = await self._request("GET", "/queue/")
        items = data.get("items") if isinstance(data, dict) else data
        return [QueueItem.from_api(item) for item in items or [] if isinstance(item, dict)]

    async def queue_add(self, **fields: Any) -> QueueItem:
        """`fields` as Bambuddy's queue takes them: printer_id, library_file_id
        or archive_id, plate_id, ams_mapping, manual_start ..."""
        body = {key: value for key, value in fields.items() if value is not None}
        return QueueItem.from_api(await self._request("POST", "/queue/", json=body))

    async def queue_start(self, item_id: int) -> None:
        await self._request("POST", f"/queue/{item_id}/start")

    async def queue_cancel(self, item_id: int) -> None:
        await self._request("POST", f"/queue/{item_id}/cancel")

    async def statistics(self) -> Statistics:
        return Statistics.from_api(await self._request("GET", "/archives/stats") or {})

    async def server_update(self) -> ServerUpdate:
        return ServerUpdate.from_api(await self._request("GET", "/updates/check") or {})

    async def cloud_status(self) -> CloudStatus:
        cloud = await self._request("GET", "/cloud/status")
        try:
            makerworld = await self._request("GET", "/makerworld/status")
        except BambuPermissionError:
            makerworld = None
        return CloudStatus.from_api(cloud, makerworld)

    async def cloud_login(self, email: str, password: str, region: str = "global") -> dict[str, Any]:
        """Connects the key owner's Bambu account. The answer says whether a
        code is needed (`needs_verification`, `tfa_key`)."""
        data = await self._request(
            "POST", "/cloud/login", json={"email": email, "password": password, "region": region}
        )
        return data if isinstance(data, dict) else {}

    async def cloud_verify(self, email: str, code: str, tfa_key: str | None, region: str = "global") -> dict[str, Any]:
        data = await self._request(
            "POST", "/cloud/verify", json={"email": email, "code": code, "tfa_key": tfa_key, "region": region}
        )
        return data if isinstance(data, dict) else {}

    async def makerworld_resolve(self, url: str) -> dict[str, Any]:
        data = await self._request("POST", "/makerworld/resolve", json={"url": url})
        return data if isinstance(data, dict) else {}

    async def makerworld_import(self, model_id: int, profile_id: int | None = None) -> dict[str, Any]:
        data = await self._request("POST", "/makerworld/import", json={"model_id": model_id, "profile_id": profile_id})
        return data if isinstance(data, dict) else {}

    # --- a person signs in, only while setting up -----------------------

    async def login(self, username: str, password: str) -> dict[str, Any]:
        """Bambuddy's answer: `access_token`, or `requires_2fa` with a
        `pre_auth_token` and the `two_fa_methods`."""
        data = await self._request("POST", "/auth/login", json={"username": username, "password": password}, auth=False)
        return data if isinstance(data, dict) else {}

    async def verify_2fa(self, pre_auth_token: str, code: str, method: str | None = None) -> str:
        body = {"pre_auth_token": pre_auth_token, "code": code}
        if method:
            body["method"] = method
        data = await self._request("POST", "/auth/2fa/verify", json=body, auth=False)
        return _token({"token": data.get("access_token")} if isinstance(data, dict) else None)

    async def session_permissions(self, session_token: str) -> KeyInfo:
        return KeyInfo.from_api(await self._request("GET", "/auth/me", bearer=session_token))

    async def create_api_key(self, session_token: str, name: str, **rights: bool) -> str:
        """A new key for the signed-in person; returns the key itself, which
        Bambuddy shows only this once."""
        data = await self._request("POST", "/api-keys/", json={"name": name, **rights}, bearer=session_token)
        return _token({"token": data.get("key")} if isinstance(data, dict) else None)


def _token(data: Any) -> str:
    token = data.get("token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token:
        raise BambuApiError(200, "no token in the answer")
    return token


async def _detail(response: aiohttp.ClientResponse) -> str:
    try:
        data = await response.json(content_type=None)
    except (ValueError, aiohttp.ClientError):
        return response.reason or ""
    detail = data.get("detail") if isinstance(data, dict) else None
    return detail if isinstance(detail, str) else response.reason or ""


def _error(status: int, detail: str) -> Exception:
    if status == 401:
        return BambuAuthError(detail or "key refused")
    if status == 403:
        return BambuPermissionError(detail or "not allowed")
    if status == 404:
        return BambuNotFoundError(detail or "not found")
    return BambuApiError(status, detail)
