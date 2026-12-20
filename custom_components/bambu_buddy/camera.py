"""The printer's camera, through Bambuddy."""

from __future__ import annotations

import logging

from aiohttp import web
from homeassistant.components.camera import Camera
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_aiohttp_proxy_web, async_get_clientsession
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import BambuAuthError, BambuError
from .const import CONF_CAMERA, PERMISSION_CAMERA
from .coordinator import BambuConfigEntry, BambuCoordinator
from .entity import BambuPrinterEntity

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0
_FPS = 10


async def async_setup_entry(
    hass: HomeAssistant, entry: BambuConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    if not entry.options.get(CONF_CAMERA, True) or not coordinator.allowed(PERMISSION_CAMERA):
        return
    async_add_entities(
        BambuCamera(coordinator, printer_id)
        # Not `ipcam`: in Bambuddy it is the printer's camera recording setting
        # (`ipcam_record`), not live view. With recording off the camera still streams.
        for printer_id in coordinator.data
    )


class BambuCamera(BambuPrinterEntity, Camera):
    _attr_translation_key = "camera"

    def __init__(self, coordinator: BambuCoordinator, printer_id: int) -> None:
        BambuPrinterEntity.__init__(self, coordinator, printer_id, "camera")
        Camera.__init__(self)

    async def async_camera_image(self, width: int | None = None, height: int | None = None) -> bytes | None:
        client = self.coordinator.client
        for fresh in (False, True):
            try:
                token = await self.coordinator.async_camera_token(fresh)
                return await client.camera_snapshot(self._printer_id, token)
            except BambuAuthError:
                # The token died early (Bambuddy restarted): once more with a new one.
                continue
            except BambuError as err:
                _LOGGER.debug("No camera picture of printer %s: %s", self._printer_id, err)
                return None
        return None

    async def handle_async_mjpeg_stream(self, request: web.Request) -> web.StreamResponse | None:
        try:
            token = await self.coordinator.async_camera_token()
        except BambuError as err:
            _LOGGER.debug("No camera stream of printer %s: %s", self._printer_id, err)
            return None
        client = self.coordinator.client
        session = async_get_clientsession(self.hass, verify_ssl=client.ssl)
        # The address carries the token: it never goes into a log.
        stream = session.get(client.camera_stream_url(self._printer_id, token, _FPS), timeout=None)
        return await async_aiohttp_proxy_web(self.hass, request, stream)
