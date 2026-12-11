"""The cover image of the job."""

from __future__ import annotations

import logging
from datetime import datetime

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .api import BambuError
from .coordinator import BambuConfigEntry, BambuCoordinator
from .entity import BambuPrinterEntity

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: BambuConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(BambuCoverImage(hass, coordinator, printer_id) for printer_id in coordinator.data)


class BambuCoverImage(BambuPrinterEntity, ImageEntity):
    """Bambuddy has a cover for most jobs, not for all, and for some only
    while they run. The picture is fetched when a job appears and kept until
    the next one; the entity has a state only while there is a picture."""

    _attr_translation_key = "cover"
    _attr_content_type = "image/png"
    _available_offline = True

    def __init__(self, hass: HomeAssistant, coordinator: BambuCoordinator, printer_id: int) -> None:
        BambuPrinterEntity.__init__(self, coordinator, printer_id, "cover")
        ImageEntity.__init__(self, hass)
        self._job: str | None = None
        self._picture: bytes | None = None
        self._asked = False
        self._attr_image_last_updated: datetime | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._async_follow_job()

    @callback
    def _handle_coordinator_update(self) -> None:
        self._async_follow_job()
        super()._handle_coordinator_update()

    @callback
    def _async_follow_job(self) -> None:
        data = self.printer
        job = data.state.job_name if data.state.connected else self._job
        if job != self._job:
            self._job = job
            self._picture = None
            self._asked = False
            self._attr_image_last_updated = None
        # Asked once per job, and again while it runs: the cover of a job
        # sent from a slicer can arrive a moment after the start.
        if job and self._picture is None and (not self._asked or data.snapshot.active):
            self._asked = True
            self.hass.async_create_task(self._async_fetch(job), eager_start=False)

    async def _async_fetch(self, job: str) -> None:
        try:
            cover = await self.coordinator.client.cover(self._printer_id)
        except BambuError as err:
            _LOGGER.debug("No cover of printer %s: %s", self._printer_id, err)
            return
        if cover is None or job != self._job or self._picture is not None:
            return
        self._picture, self._attr_content_type = cover[0], cover[1] or "image/png"
        self._attr_image_last_updated = dt_util.utcnow()
        self.async_write_ha_state()

    async def async_image(self) -> bytes | None:
        return self._picture
