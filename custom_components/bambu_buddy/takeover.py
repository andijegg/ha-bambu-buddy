"""Take over an entry of this integration's earlier name.

Before it was published, the integration was called "bambu". An entry of that
name is moved here with its devices and entities, so entity ids, names, areas
and the recorded history stay as they are.
"""

from __future__ import annotations

import logging
from types import MappingProxyType

from homeassistant.config_entries import ConfigEntry, ConfigEntryDisabler, ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

OLD_DOMAIN = "bambu"


@callback
def old_entries(hass: HomeAssistant) -> list[ConfigEntry]:
    return list(hass.config_entries.async_entries(OLD_DOMAIN))


async def async_take_over(hass: HomeAssistant, old: ConfigEntry) -> ConfigEntry:
    """Move one entry of the old name here and return the new entry."""
    if old.state is ConfigEntryState.LOADED and not await hass.config_entries.async_unload(old.entry_id):
        raise RuntimeError("the old entry could not be unloaded")

    new = ConfigEntry(
        data=dict(old.data),
        # Kept off until the devices and entities are here, or setting it up would create them a second time.
        disabled_by=ConfigEntryDisabler.USER,
        discovery_keys=MappingProxyType({}),
        domain=DOMAIN,
        minor_version=old.minor_version,
        options=dict(old.options),
        pref_disable_new_entities=old.pref_disable_new_entities,
        pref_disable_polling=old.pref_disable_polling,
        source=old.source,
        subentries_data=None,
        title=old.title,
        unique_id=old.unique_id,
        version=old.version,
    )

    def renamed(key: str) -> str:
        # The server device and a printer without a serial number carry the entry's id.
        return key.replace(old.entry_id, new.entry_id)

    # What the user acknowledged ("Plate cleared") lives in a store of its own.
    stored = await Store(hass, 1, f"{OLD_DOMAIN}.{old.entry_id}").async_load()
    if stored is not None:
        await Store(hass, 1, f"{DOMAIN}.{new.entry_id}").async_save(stored)

    await hass.config_entries.async_add(new)

    entities = er.async_get(hass)
    moved = 0
    for entity in er.async_entries_for_config_entry(entities, old.entry_id):
        # An unloaded entity leaves an "unavailable" state behind.
        hass.states.async_remove(entity.entity_id)
        unique_id = renamed(entity.unique_id)
        if unique_id == entity.unique_id:
            entities.async_update_entity_platform(entity.entity_id, DOMAIN, new_config_entry_id=new.entry_id)
        else:
            entities.async_update_entity_platform(
                entity.entity_id, DOMAIN, new_config_entry_id=new.entry_id, new_unique_id=unique_id
            )
        moved += 1

    devices = dr.async_get(hass)
    old_devices = dr.async_entries_for_config_entry(devices, old.entry_id)
    for device in old_devices:
        identifiers = {
            (DOMAIN, renamed(key)) if domain == OLD_DOMAIN else (domain, key) for domain, key in device.identifiers
        }
        devices.async_update_device(device.id, new_identifiers=identifiers, new_config_entry_id=new.entry_id)

    await hass.config_entries.async_remove(old.entry_id)
    await Store(hass, 1, f"{OLD_DOMAIN}.{old.entry_id}").async_remove()
    issues = ir.async_get(hass)
    for domain, issue_id in list(issues.issues):
        if domain == OLD_DOMAIN:
            ir.async_delete_issue(hass, OLD_DOMAIN, issue_id)

    if old.disabled_by is None:
        await hass.config_entries.async_set_disabled_by(new.entry_id, None)

    _LOGGER.info("Took over the entry %s: %d entities, %d devices", old.title, moved, len(old_devices))
    return new
