"""Installing a new Bambuddy from Home Assistant."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant.components.update import UpdateEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr

from custom_components.bambu_buddy.const import CONF_CAMERA, CONF_UPDATER_URL

ENTITY = "update.bambuddy_192_0_2_10_bambuddy"
HELPER = "http://192.0.2.10:8056"
STATUS = f"{HELPER}/api/v1/status"


@pytest.fixture(autouse=True)
def _mocked_web(aioclient_mock) -> None:
    """Before the entry is set up, or it would keep a real web session."""


def answer(state: str, error: str | None = None) -> dict[str, object]:
    return {"service": "bambuddy-updater", "state": state, "error": error}


async def options(hass: HomeAssistant, entry, address: str):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "updater"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(result["flow_id"], {CONF_UPDATER_URL: address})
    await hass.async_block_till_done()
    return result


@pytest.fixture
async def ready(hass: HomeAssistant, entry, bambuddy, freezer):
    bambuddy.update_raw = {**bambuddy.update_raw, "update_available": True, "latest_version": "1.4.0"}
    hass.config_entries.async_update_entry(entry, options={CONF_CAMERA: True, CONF_UPDATER_URL: HELPER})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    with patch("custom_components.bambu_buddy.update.UPDATER_POLL", 0):
        yield entry


async def install(hass: HomeAssistant) -> None:
    await hass.services.async_call("update", "install", {"entity_id": ENTITY}, blocking=True)


async def test_without_a_helper_only_shown(hass: HomeAssistant, setup) -> None:
    assert hass.states.get(ENTITY).attributes["supported_features"] == 0


async def test_install(hass: HomeAssistant, ready, bambuddy, aioclient_mock) -> None:
    assert hass.states.get(ENTITY).attributes["supported_features"] == UpdateEntityFeature.INSTALL
    aioclient_mock.post(f"{HELPER}/api/v1/update", status=202, json=answer("running"))
    aioclient_mock.get(STATUS, json=answer("done"))
    bambuddy.update_raw = {**bambuddy.update_raw, "update_available": False, "current_version": "1.4.0"}

    async def version() -> str:
        return "1.4.0"

    bambuddy.version = version
    await install(hass)
    await hass.async_block_till_done()
    assert aioclient_mock.mock_calls[0][2] == {"version": "1.4.0"}
    assert aioclient_mock.mock_calls[0][3]["X-API-Key"] == "bb_test"
    assert hass.states.get(ENTITY).state == "off"
    assert hass.states.get(ENTITY).attributes["installed_version"] == "1.4.0"
    assert dr.async_get(hass).async_get(ready.runtime_data.server_device_id).sw_version == "1.4.0"


async def test_the_helper_says_why_not(hass: HomeAssistant, ready, aioclient_mock) -> None:
    aioclient_mock.post(f"{HELPER}/api/v1/update", status=202, json=answer("running"))
    aioclient_mock.get(STATUS, json=answer("failed", "only 1 GB free"))
    with pytest.raises(HomeAssistantError) as err:
        await install(hass)
    assert err.value.translation_placeholders == {"reason": "only 1 GB free"}


@pytest.mark.parametrize(
    "reply", [{"exc": TimeoutError}, {"status": 401, "json": {"detail": "no"}}, {"status": 503, "json": {}}]
)
async def test_not_started(hass: HomeAssistant, ready, aioclient_mock, reply) -> None:
    aioclient_mock.post(f"{HELPER}/api/v1/update", **reply)
    with pytest.raises(HomeAssistantError):
        await install(hass)


async def test_options(hass: HomeAssistant, setup, aioclient_mock) -> None:
    aioclient_mock.get(STATUS, json=answer("idle"))
    result = await options(hass, setup, "192.0.2.10:8056")
    assert result["type"] is FlowResultType.CREATE_ENTRY and setup.options[CONF_UPDATER_URL] == HELPER
    result = await options(hass, setup, " ")
    assert result["type"] is FlowResultType.CREATE_ENTRY and setup.options[CONF_UPDATER_URL] is None


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        ({"status": 403, "json": {"detail": "no"}}, "updater_refused"),
        ({"json": {"status": "healthy"}}, "updater_no_answer"),
        ({"exc": TimeoutError}, "updater_no_answer"),
    ],
)
async def test_options_refused(hass: HomeAssistant, setup, aioclient_mock, reply, error) -> None:
    aioclient_mock.get(STATUS, **reply)
    result = await options(hass, setup, "192.0.2.10:8056")
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": error}
