"""An entry from before the rename is taken over without losing anything."""

from __future__ import annotations

from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.const import CONF_API_KEY, CONF_URL, CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.bambu_buddy.const import CONF_PRINTERS, DOMAIN
from custom_components.bambu_buddy.takeover import OLD_DOMAIN

from .conftest import RECORDED_AT, URL


async def _earlier_installation(hass: HomeAssistant, entry: MockConfigEntry) -> tuple[MockConfigEntry, dict, dict]:
    """Registries as the integration left them while it was still called bambu."""
    entities = er.async_get(hass)
    devices = dr.async_get(hass)
    seen_entities = [
        (e.domain, e.unique_id, e.entity_id, e.device_id, e.disabled_by, e.translation_key)
        for e in er.async_entries_for_config_entry(entities, entry.entry_id)
    ]
    seen_devices = {
        d.id: (set(d.identifiers), d.name, d.via_device_id)
        for d in dr.async_entries_for_config_entry(devices, entry.entry_id)
    }
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert not er.async_entries_for_config_entry(entities, entry.entry_id)

    old = MockConfigEntry(domain=OLD_DOMAIN, title=entry.title, unique_id=URL, data=dict(entry.data), options={})
    old.add_to_hass(hass)

    def then(key: str) -> str:
        return key.replace(entry.entry_id, old.entry_id)

    device_ids: dict[str, str] = {}
    pending = dict(seen_devices)
    while pending:
        for device_id, (identifiers, name, via) in list(pending.items()):
            if via is not None and via not in device_ids:
                continue
            created = devices.async_get_or_create(
                config_entry_id=old.entry_id,
                identifiers={(OLD_DOMAIN, then(key)) for _, key in identifiers},
                name=name,
            )
            if via is not None:
                devices.async_update_device(created.id, via_device_id=device_ids[via])
            device_ids[device_id] = created.id
            del pending[device_id]

    entity_ids: dict[str, str] = {}
    for index, (domain, unique_id, entity_id, device_id, disabled_by, key) in enumerate(seen_entities):
        created = entities.async_get_or_create(
            domain,
            OLD_DOMAIN,
            then(unique_id),
            config_entry=old,
            device_id=device_ids.get(device_id),
            suggested_object_id=entity_id.split(".", 1)[1],
            disabled_by=disabled_by,
            translation_key=key,
            has_entity_name=True,
        )
        # A person renamed every tenth entity.
        if index % 10 == 0:
            created = entities.async_update_entity(
                created.entity_id, new_entity_id=f"{domain}.umbenannt_{index}", name=f"Eigener Name {index}"
            )
        # ... and switched every seventh off.
        if index % 7 == 0 and created.disabled_by is None:
            created = entities.async_update_entity(created.entity_id, disabled_by=er.RegistryEntryDisabler.USER)
        entity_ids[created.entity_id] = created.disabled_by
    await Store(hass, 1, f"{OLD_DOMAIN}.{old.entry_id}").async_save({"merker": 1})
    return old, entity_ids, device_ids


async def test_earlier_entry_is_taken_over(hass: HomeAssistant, setup, freezer) -> None:
    freezer.move_to(RECORDED_AT)
    old, before, device_ids = await _earlier_installation(hass, setup)
    entities = er.async_get(hass)
    devices = dr.async_get(hass)
    assert len(before) > 100 and len(device_ids) >= 4

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "taken_over"

    assert not hass.config_entries.async_entries(OLD_DOMAIN)
    (new,) = hass.config_entries.async_entries(DOMAIN)
    assert new.state is ConfigEntryState.LOADED
    assert new.data[CONF_URL] == URL and new.data[CONF_API_KEY] == "bb_test" and new.data[CONF_VERIFY_SSL] is True
    assert new.data[CONF_PRINTERS] == [1, 2, 3]

    after = er.async_entries_for_config_entry(entities, new.entry_id)
    # Every entity kept its id, nothing was created a second time.
    assert {e.entity_id for e in after} == set(before)
    assert all(e.platform == DOMAIN for e in after)
    assert not [e for e in entities.entities.values() if e.platform == OLD_DOMAIN]
    renamed = [e for e in after if e.entity_id.split(".", 1)[1].startswith("umbenannt_")]
    assert renamed and all(e.name and e.name.startswith("Eigener Name") for e in renamed)
    assert old.entry_id not in " ".join(e.unique_id for e in after)
    # What was switched off stays off, by the person or by the integration.
    assert {e.entity_id: e.disabled_by for e in after} == before
    assert {er.RegistryEntryDisabler.USER, None} <= set(before.values())

    now = dr.async_entries_for_config_entry(devices, new.entry_id)
    assert {d.id for d in now} == set(device_ids.values())
    assert all(domain == DOMAIN for d in now for domain, _ in d.identifiers)
    assert all(d.config_entry_id == new.entry_id and d.disabled_by is None for d in now)

    # The entities are alive again.
    alive = [hass.states.get(e.entity_id) for e in after if e.disabled_by is None]
    assert all(state is not None for state in alive)
    assert sum(1 for state in alive if state.state not in ("unavailable",)) > 50

    assert await Store(hass, 1, f"{DOMAIN}.{new.entry_id}").async_load() is not None
    assert await Store(hass, 1, f"{OLD_DOMAIN}.{old.entry_id}").async_load() is None


async def test_without_an_earlier_entry_the_dialog_starts(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "user"
