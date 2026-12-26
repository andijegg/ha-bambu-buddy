"""New firmware for a printer: shown. A new release of Bambuddy: shown, and installed with the update helper."""

from __future__ import annotations

import asyncio
from typing import Any

from homeassistant.components.update import UpdateDeviceClass, UpdateEntity, UpdateEntityFeature
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import BambuConnectionError, BambuError
from .const import DOMAIN, UPDATER_POLL, UPDATER_TIMEOUT
from .coordinator import BambuConfigEntry, BambuCoordinator
from .entity import BambuServerEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: BambuConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    server = coordinator.server.data
    entities: list[UpdateEntity] = [
        BambuFirmwareUpdate(coordinator, printer_id) for printer_id in coordinator.data if printer_id in server.firmware
    ]
    if server.update is not None:
        entities.append(BambuServerUpdate(coordinator))
    async_add_entities(entities)


class BambuFirmwareUpdate(BambuServerEntity, UpdateEntity):
    _attr_translation_key = "firmware"
    _attr_device_class = UpdateDeviceClass.FIRMWARE
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: BambuCoordinator, printer_id: int) -> None:
        super().__init__(coordinator, "firmware", printer_id)

    @property
    def installed_version(self) -> str | None:
        firmware = self.server.firmware.get(self._printer_id)
        return firmware.current if firmware else None

    @property
    def latest_version(self) -> str | None:
        firmware = self.server.firmware.get(self._printer_id)
        if firmware is None:
            return None
        return firmware.latest if firmware.update_available else firmware.current

    @property
    def release_summary(self) -> str | None:
        firmware = self.server.firmware.get(self._printer_id)
        notes = firmware.release_notes if firmware and firmware.update_available else None
        # Home Assistant takes 255 characters at most.
        return notes[:252] + "..." if notes and len(notes) > 255 else notes


class BambuServerUpdate(BambuServerEntity, UpdateEntity):
    _attr_translation_key = "bambuddy_update"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: BambuCoordinator) -> None:
        super().__init__(coordinator, "bambuddy_update")
        if coordinator.updater is not None:
            self._attr_supported_features = UpdateEntityFeature.INSTALL

    @property
    def installed_version(self) -> str | None:
        update = self.server.update
        return (update.current if update else None) or self.printers.version

    @property
    def latest_version(self) -> str | None:
        update = self.server.update
        if update is None:
            return None
        return update.latest if update.update_available else self.installed_version

    @property
    def release_url(self) -> str | None:
        return self.server.update.release_url if self.server.update else None

    async def async_install(self, version: str | None, backup: bool, **kwargs: Any) -> None:
        """The helper does the work; here is only waiting for how it ends."""
        updater = self.printers.updater
        assert updater is not None  # Without a helper there is no install feature.
        try:
            await updater.start(self.latest_version)
            async with asyncio.timeout(UPDATER_TIMEOUT):
                while True:
                    await asyncio.sleep(UPDATER_POLL)
                    try:
                        status = await updater.status()
                    except BambuConnectionError:
                        continue
                    if not status.running:
                        break
        except TimeoutError as err:
            raise _failed("no result after 30 minutes") from err
        except BambuError as err:
            raise _failed(str(err)) from err
        finally:
            await self._async_read_again()
        if status.state != "done":
            raise _failed(status.error or status.state)

    async def _async_read_again(self) -> None:
        """Bambuddy was away and may be a new version."""
        try:
            self.printers.version = await self.printers.client.version()
        except BambuError:
            return
        dr.async_get(self.hass).async_update_device(self.printers.server_device_id, sw_version=self.printers.version)
        await self.coordinator.async_refresh()
        await self.printers.async_request_refresh()


def _failed(reason: str) -> HomeAssistantError:
    return HomeAssistantError(
        translation_domain=DOMAIN, translation_key="update_failed", translation_placeholders={"reason": reason}
    )
