"""Client for the update helper that runs next to Bambuddy (folder `updater`). No Home Assistant imports."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import aiohttp

from .client import DEFAULT_TIMEOUT, normalize_url
from .errors import BambuApiError, BambuAuthError, BambuConnectionError


@dataclass(frozen=True, slots=True)
class UpdaterStatus:
    state: str
    error: str | None

    @property
    def running(self) -> bool:
        return self.state == "running"


class UpdaterClient:
    """One update helper. It checks the API key with Bambuddy."""

    def __init__(self, session: aiohttp.ClientSession, url: str, api_key: str | None) -> None:
        self._session = session
        self.url = normalize_url(url)
        self._headers = {"X-API-Key": api_key} if api_key else {}

    async def _request(self, method: str, path: str, json: Any = None) -> tuple[int, dict[str, Any]]:
        try:
            async with self._session.request(
                method,
                f"{self.url}/api/v1{path}",
                json=json,
                headers=self._headers,
                timeout=aiohttp.ClientTimeout(total=DEFAULT_TIMEOUT),
                allow_redirects=False,
            ) as response:
                data = await response.json(content_type=None)
                status = response.status
        except (TimeoutError, aiohttp.ClientError, ValueError) as err:
            raise BambuConnectionError(f"no answer from the update helper ({type(err).__name__})") from err
        if not isinstance(data, dict):
            raise BambuConnectionError("no answer from the update helper")
        if status in (401, 403):
            raise BambuAuthError(str(data.get("detail") or status))
        if status >= 400 and status != 409:
            raise BambuApiError(status, str(data.get("detail") or status))
        return status, data

    async def status(self) -> UpdaterStatus:
        _, data = await self._request("GET", "/status")
        if data.get("service") != "bambuddy-updater":
            raise BambuConnectionError("this is not the update helper")
        error = data.get("error")
        return UpdaterStatus(state=str(data.get("state")), error=str(error) if error else None)

    async def start(self, version: str | None) -> None:
        """Starts the update; one that is running already is just as good."""
        await self._request("POST", "/update", {"version": version} if version else {})
