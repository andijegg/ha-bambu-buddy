"""What a person attaches to a bug report: everything, minus what is private."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.core import HomeAssistant

from .const import CONF_UPDATER_URL
from .coordinator import BambuConfigEntry

TO_REDACT = {
    CONF_API_KEY,
    CONF_URL,
    CONF_UPDATER_URL,
    "serial_number",
    "serial",
    "sn",
    "tag_uid",
    "tray_uuid",
    "ip_address",
    "access_code",
    "email",
    "username",
    "token",
    "cover_url",
    "name",
    "subtask_name",
    "current_print",
    "gcode_file",
    "job",
}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: BambuConfigEntry) -> dict[str, Any]:
    coordinator = entry.runtime_data
    server = coordinator.server.data
    printers = {}
    for printer_id, data in coordinator.data.items():
        result = data.snapshot.last_result
        printers[str(printer_id)] = {
            "model": data.info.model,
            "nozzle_count": data.info.nozzle_count,
            "print_status": data.snapshot.status.value,
            "active": data.snapshot.active,
            "gcode_state": data.snapshot.gcode_state,
            "last_result": (
                {"result": result.result.value, "source": result.source.value, "reason": result.reason}
                if result
                else None
            ),
            "status": async_redact_data(data.state.raw, TO_REDACT),
        }
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": async_redact_data(dict(entry.options), TO_REDACT),
        },
        "bambuddy_version": coordinator.version,
        "live_connected": coordinator.live_connected,
        "key": (
            {"is_admin": coordinator.key_info.is_admin, "permissions": sorted(coordinator.key_info.permissions)}
            if coordinator.key_info
            else None
        ),
        "printers": printers,
        "server": {
            "maintenance_printers": sorted(server.maintenance),
            "firmware_printers": sorted(server.firmware),
            "queue_items": len(server.queue) if server.queue is not None else None,
            "has_statistics": server.statistics is not None,
            "update": ({"current": server.update.current, "latest": server.update.latest} if server.update else None),
            "cloud": ({"connected": server.cloud.connected, "expired": server.cloud.expired} if server.cloud else None),
        },
    }
