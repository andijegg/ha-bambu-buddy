"""What the entities of a printer, an AMS unit and the server share."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import AmsUnit
from .const import DOMAIN
from .coordinator import BambuCoordinator, BambuServerCoordinator, PrinterData, ServerData

# The devices themselves are registered when the entry is set up; an entity
# only names the one it belongs to.


class BambuPrinterEntity(CoordinatorEntity[BambuCoordinator]):
    """An entity of one printer."""

    _attr_has_entity_name = True
    # Shows something sensible while Bambuddy has lost the printer.
    _available_offline = False

    def __init__(self, coordinator: BambuCoordinator, printer_id: int, key: str) -> None:
        super().__init__(coordinator)
        self._printer_id = printer_id
        device_key = coordinator.device_key(printer_id)
        self._attr_unique_id = f"{device_key}_{key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, device_key)})

    @property
    def printer(self) -> PrinterData:
        return self.coordinator.data[self._printer_id]

    @property
    def available(self) -> bool:
        if not super().available or self._printer_id not in self.coordinator.data:
            return False
        return self._available_offline or self.printer.state.connected


class BambuAmsEntity(CoordinatorEntity[BambuCoordinator]):
    """An entity of one AMS unit."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: BambuCoordinator, printer_id: int, ams_id: int, key: str) -> None:
        super().__init__(coordinator)
        self._printer_id = printer_id
        self._ams_id = ams_id
        ams_key = coordinator.ams_key(printer_id, ams_id)
        self._attr_unique_id = f"{ams_key}_{key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, ams_key)})

    @property
    def printer(self) -> PrinterData:
        return self.coordinator.data[self._printer_id]

    @property
    def unit(self) -> AmsUnit | None:
        return next((unit for unit in self.printer.state.ams if unit.id == self._ams_id), None)

    @property
    def available(self) -> bool:
        return (
            super().available
            and self._printer_id in self.coordinator.data
            and self.printer.state.connected
            and self.unit is not None
        )


class BambuServerEntity(CoordinatorEntity[BambuServerCoordinator]):
    """An entity of the Bambuddy server, or one that shows its slow data."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: BambuCoordinator, key: str, printer_id: int | None = None) -> None:
        super().__init__(coordinator.server)
        self.printers = coordinator
        self._printer_id = printer_id
        device_key = coordinator.device_key(printer_id) if printer_id is not None else coordinator.config_entry.entry_id
        self._attr_unique_id = f"{device_key}_{key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, device_key)})

    @property
    def server(self) -> ServerData:
        return self.coordinator.data
