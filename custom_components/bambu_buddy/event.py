"""What happens to a print, as an event entity for automations."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import PrintEvent
from .coordinator import BambuConfigEntry, BambuCoordinator
from .entity import BambuPrinterEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: BambuConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(BambuPrintEvent(coordinator, printer_id) for printer_id in coordinator.data)


class BambuPrintEvent(BambuPrinterEntity, EventEntity):
    """Started, paused, resumed, finished, cancelled, failed."""

    _attr_translation_key = "print_event"
    _attr_event_types = [event.value for event in PrintEvent]
    _available_offline = True

    def __init__(self, coordinator: BambuCoordinator, printer_id: int) -> None:
        super().__init__(coordinator, printer_id, "print_event")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.coordinator.async_listen_events(self._async_event))

    @callback
    def _async_event(self, printer_id: int, event: PrintEvent) -> None:
        if printer_id != self._printer_id:
            return
        data = self.coordinator.data.get(printer_id) if self.coordinator.data else None
        # The coordinator fires while it still builds its data: the job name
        # of the last reading is close enough.
        self._trigger_event(event.value, {"job": data.state.job_name if data else None})
        self.async_write_ha_state()

    @callback
    def _handle_coordinator_update(self) -> None:
        # The state changes only with an event, never with a reading.
        return
