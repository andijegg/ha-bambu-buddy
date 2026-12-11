"""New firmware for a printer, a new release of Bambuddy. Shown, not installed."""

from __future__ import annotations

from homeassistant.components.update import UpdateDeviceClass, UpdateEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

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
