"""Bambu: Home Assistant integration for Bambuddy."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import CONF_API_KEY, CONF_URL, CONF_VERIFY_SSL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import BambuAuthError, BambuClient, BambuError, UpdaterClient
from .const import CARD_URL, CONF_PRINTERS, CONF_UPDATER_URL, DOMAIN, PERMISSION_CONTROL
from .coordinator import BambuConfigEntry, BambuCoordinator
from .services import async_setup_services

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CAMERA,
    Platform.EVENT,
    Platform.FAN,
    Platform.IMAGE,
    Platform.LIGHT,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.UPDATE,
]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
_CARD_FILE = Path(__file__).parent / "frontend" / "bambu-buddy-card.js"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async_setup_services(hass)
    # The dashboard card comes with the integration: nothing to install.
    await hass.http.async_register_static_paths([StaticPathConfig(CARD_URL, str(_CARD_FILE), cache_headers=False)])
    if "frontend" in hass.config.components:
        add_extra_js_url(hass, f"{CARD_URL}?v={_card_version()}")
    return True


def _card_version() -> str:
    """Changes when the file does, so browsers fetch the new card."""
    try:
        return str(int(_CARD_FILE.stat().st_mtime))
    except OSError:
        return "0"


async def async_setup_entry(hass: HomeAssistant, entry: BambuConfigEntry) -> bool:
    verify_ssl = entry.data.get(CONF_VERIFY_SSL, True)
    api_key = entry.data.get(CONF_API_KEY)
    client = BambuClient(
        async_get_clientsession(hass, verify_ssl=verify_ssl), entry.data[CONF_URL], api_key, verify_ssl=verify_ssl
    )
    try:
        version = await client.version()
        key_info = await client.key_info() if api_key else None
        known = await client.printers()
    except BambuAuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except BambuError as err:
        raise ConfigEntryNotReady(str(err)) from err

    chosen = entry.data.get(CONF_PRINTERS)
    printers = [printer for printer in known if chosen is None or printer.id in chosen]
    coordinator = BambuCoordinator(hass, entry, client, printers, version, key_info)
    if updater_url := entry.options.get(CONF_UPDATER_URL):
        coordinator.updater = UpdaterClient(async_get_clientsession(hass), updater_url, api_key)
    await coordinator.async_restore()
    await hass.async_add_executor_job(coordinator.hms_texts.load)
    await coordinator.async_config_entry_first_refresh()
    await coordinator.server.async_config_entry_first_refresh()
    await coordinator.async_remember_ams()
    entry.runtime_data = coordinator

    _async_register_devices(hass, entry, coordinator)
    _async_update_issues(hass, entry, coordinator, {printer.id for printer in known})

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_create_background_task(hass, coordinator.async_run_live(), "bambu_buddy live connection")
    entry.async_on_unload(entry.add_update_listener(_async_options_changed))
    return True


def _async_register_devices(hass: HomeAssistant, entry: BambuConfigEntry, coordinator: BambuCoordinator) -> None:
    """Server, printers below it, AMS units below their printer."""
    devices = dr.async_get(hass)
    server = devices.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        manufacturer="Bambuddy",
        model="Bambuddy",
        sw_version=coordinator.version,
        configuration_url=coordinator.client.url,
        entry_type=dr.DeviceEntryType.SERVICE,
    )
    coordinator.server_device_id = server.id
    for printer_id, data in coordinator.data.items():
        key = coordinator.device_key(printer_id)
        printer = devices.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(DOMAIN, key)},
            name=data.info.name,
            manufacturer="Bambu Lab",
            model=data.info.model,
            serial_number=data.info.serial,
            sw_version=data.state.firmware,
            via_device_id=server.id,
        )
        coordinator.devices[key] = (printer_id, None)
        for unit in data.state.ams:
            ams_key = coordinator.ams_key(printer_id, unit.id)
            # The unit was once set up before it said its serial: that device is the same unit.
            fallback_key = coordinator.ams_fallback_key(printer_id, unit.id)
            if ams_key != fallback_key:
                for device in dr.async_entries_for_config_entry(devices, entry.entry_id):
                    if (DOMAIN, fallback_key) in device.identifiers:
                        devices.async_remove_device(device.id)
            devices.async_get_or_create(
                config_entry_id=entry.entry_id,
                identifiers={(DOMAIN, ams_key)},
                # Starts with the printer's name, so the units sort below it.
                name=f"{data.info.name} {unit.label}",
                manufacturer="Bambu Lab",
                model=unit.model,
                serial_number=unit.serial if unit.serial != "N/A" else None,
                sw_version=unit.firmware,
                via_device_id=printer.id,
            )
            coordinator.devices[ams_key] = (printer_id, unit.id)


def _async_update_issues(
    hass: HomeAssistant, entry: BambuConfigEntry, coordinator: BambuCoordinator, known: set[int]
) -> None:
    """What a person should know about, under Settings -> Repairs."""
    chosen = set(entry.data.get(CONF_PRINTERS) or [])
    gone = sorted(chosen - known)
    if gone:
        ir.async_create_issue(
            hass,
            DOMAIN,
            f"printer_gone_{entry.entry_id}",
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="printer_gone",
            translation_placeholders={"count": str(len(gone))},
        )
    else:
        ir.async_delete_issue(hass, DOMAIN, f"printer_gone_{entry.entry_id}")
    if coordinator.allowed(PERMISSION_CONTROL):
        ir.async_delete_issue(hass, DOMAIN, f"read_only_{entry.entry_id}")
    else:
        ir.async_create_issue(
            hass,
            DOMAIN,
            f"read_only_{entry.entry_id}",
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="read_only",
        )
    cloud = coordinator.server.data.cloud
    if cloud is not None and cloud.expired:
        ir.async_create_issue(
            hass,
            DOMAIN,
            f"cloud_expired_{entry.entry_id}",
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="cloud_expired",
            translation_placeholders={"url": coordinator.client.url},
        )
    else:
        ir.async_delete_issue(hass, DOMAIN, f"cloud_expired_{entry.entry_id}")


async def _async_options_changed(hass: HomeAssistant, entry: BambuConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: BambuConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: BambuConfigEntry, device: dr.DeviceEntry
) -> bool:
    """A device may go once Bambuddy no longer reports it."""
    coordinator = entry.runtime_data
    return not any(domain == DOMAIN and key in coordinator.devices for domain, key in device.identifiers) or all(
        coordinator.devices[key][0] not in coordinator.data
        for domain, key in device.identifiers
        if domain == DOMAIN and key in coordinator.devices
    )
