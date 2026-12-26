"""Setting up through the interface, step by step."""

from __future__ import annotations

from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import (
    CONF_API_KEY,
    CONF_CODE,
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_URL,
    CONF_USERNAME,
    CONF_VERIFY_SSL,
)
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.bambu_buddy.api import BambuAuthError, BambuConnectionError
from custom_components.bambu_buddy.const import (
    CONF_AUTO_ACKNOWLEDGE,
    CONF_CAMERA,
    CONF_MAINTENANCE,
    CONF_PLATE_AI,
    CONF_PLATE_AI_HINT,
    CONF_PLATE_AI_MINUTES,
    CONF_PLATE_EMPTY_MINUTES,
    CONF_PLATE_EMPTY_STATE,
    CONF_PLATE_SENSORS,
    CONF_PRINTERS,
    CONF_QUEUE,
    CONF_STATISTICS,
    DOMAIN,
)

from .conftest import URL

ADDRESS = {CONF_URL: "192.0.2.10:8050", CONF_VERIFY_SSL: True}
SCOPE = {CONF_CAMERA: True, CONF_QUEUE: True, CONF_MAINTENANCE: True, CONF_STATISTICS: True, CONF_AUTO_ACKNOWLEDGE: 10}


async def _address(hass: HomeAssistant, user_input: dict | None = None):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "user"
    return await hass.config_entries.flow.async_configure(result["flow_id"], user_input or ADDRESS)


async def _step(hass: HomeAssistant, result, user_input: dict):
    return await hass.config_entries.flow.async_configure(result["flow_id"], user_input)


async def _with_key(hass: HomeAssistant):
    """Address, then "Enter an API key", up to the printers."""
    result = await _address(hass)
    assert result["type"] is FlowResultType.MENU and result["menu_options"] == ["login", "api_key"]
    assert result["description_placeholders"]["version"] == "1.3.2"
    result = await _step(hass, result, {"next_step_id": "api_key"})
    assert result["step_id"] == "api_key"
    return await _step(hass, result, {CONF_API_KEY: " bb_test "})


async def test_with_an_api_key(hass: HomeAssistant, bambuddy) -> None:
    result = await _with_key(hass)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "printers"
    # The recorded key may control and view the camera and use the cloud.
    assert result["description_placeholders"] == {"control": "✓", "camera": "✓", "cloud": "✓"}
    result = await _step(hass, result, {CONF_PRINTERS: ["1", "3"]})
    # The Bambu account is connected already: that step is passed over.
    assert result["step_id"] == "scope"
    assert result["description_placeholders"]["account"] == "✓"
    assert result["description_placeholders"]["printers"] == "2"
    result = await _step(hass, result, {**SCOPE, CONF_CAMERA: False, CONF_AUTO_ACKNOWLEDGE: 30})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Bambuddy (192.0.2.10)"
    assert result["data"] == {CONF_URL: URL, CONF_API_KEY: "bb_test", CONF_VERIFY_SSL: True, CONF_PRINTERS: [1, 3]}
    assert result["options"] == {**SCOPE, CONF_CAMERA: False, CONF_AUTO_ACKNOWLEDGE: 30}
    assert result["result"].unique_id == URL
    assert hass.states.get("sensor.alpha_h2c_print_status") is not None
    assert hass.states.get("sensor.beta_p1s_print_status") is None
    assert hass.states.get("camera.alpha_h2c_camera") is None


async def test_signing_in_creates_the_key(hass: HomeAssistant, bambuddy) -> None:
    result = await _address(hass)
    result = await _step(hass, result, {"next_step_id": "login"})
    assert result["step_id"] == "login"
    result = await _step(hass, result, {CONF_USERNAME: "andi", CONF_PASSWORD: "falsch"})
    assert result["errors"] == {"base": "invalid_login"}
    result = await _step(hass, result, {CONF_USERNAME: "andi", CONF_PASSWORD: "richtig"})
    assert result["step_id"] == "printers"
    name, (session, key_name, rights) = bambuddy.commands[0]
    assert (name, session, key_name) == ("create_api_key", "session-1", "Home Assistant")
    assert rights["can_read_status"] and rights["can_control_printer"] and rights["can_access_cloud"]
    result = await _step(hass, result, {CONF_PRINTERS: ["1", "2", "3"]})
    result = await _step(hass, result, SCOPE)
    await hass.async_block_till_done()
    # Only the key is kept: no name, no password, no session.
    assert result["data"] == {
        CONF_URL: URL,
        CONF_API_KEY: "bb_created",
        CONF_VERIFY_SSL: True,
        CONF_PRINTERS: [1, 2, 3],
    }


async def test_signing_in_with_a_second_factor(hass: HomeAssistant, bambuddy) -> None:
    bambuddy.login_answer = {"requires_2fa": True, "pre_auth_token": "pre", "two_fa_methods": ["totp"]}
    result = await _address(hass)
    result = await _step(hass, result, {"next_step_id": "login"})
    result = await _step(hass, result, {CONF_USERNAME: "andi", CONF_PASSWORD: "richtig"})
    assert result["step_id"] == "two_factor"
    result = await _step(hass, result, {CONF_CODE: "000000"})
    assert result["errors"] == {CONF_CODE: "invalid_code"}
    result = await _step(hass, result, {CONF_CODE: " 123456 "})
    assert result["step_id"] == "printers"
    assert bambuddy.commands[0][1][0] == "session-2fa"


async def test_person_may_not_create_keys(hass: HomeAssistant, bambuddy) -> None:
    """A user without api_keys:create."""
    bambuddy.person_raw = bambuddy.key_raw
    result = await _address(hass)
    result = await _step(hass, result, {"next_step_id": "login"})
    result = await _step(hass, result, {CONF_USERNAME: "andi", CONF_PASSWORD: "richtig"})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "key_create_denied"
    assert bambuddy.commands == []


async def test_bambu_account_is_connected_on_the_way(hass: HomeAssistant, bambuddy) -> None:
    bambuddy.cloud_raw = {"is_authenticated": False, "sign_in_expired": False}
    bambuddy.cloud_login_answer = {"success": False, "needs_verification": True, "message": "code", "tfa_key": "tfa"}
    result = await _with_key(hass)
    result = await _step(hass, result, {CONF_PRINTERS: ["1"]})
    assert result["step_id"] == "cloud"
    result = await _step(
        hass, result, {CONF_EMAIL: "a@example.com", CONF_PASSWORD: "geheim", "region": "global", "skip": False}
    )
    assert result["step_id"] == "cloud_code"
    assert result["description_placeholders"] == {"email": "a@example.com"}
    result = await _step(hass, result, {CONF_CODE: "111111"})
    assert result["errors"] == {CONF_CODE: "invalid_code"}
    result = await _step(hass, result, {CONF_CODE: "654321"})
    assert result["step_id"] == "scope" and result["description_placeholders"]["account"] == "✓"
    assert bambuddy.commands[-1] == ("cloud_verify", ("a@example.com", "654321", "tfa"))


async def test_bambu_account_can_be_skipped(hass: HomeAssistant, bambuddy) -> None:
    bambuddy.cloud_raw = {"is_authenticated": False, "sign_in_expired": False}
    result = await _with_key(hass)
    result = await _step(hass, result, {CONF_PRINTERS: ["1"]})
    result = await _step(hass, result, {"region": "global", "skip": True})
    assert result["step_id"] == "scope" and result["description_placeholders"]["account"] == "✗"
    assert not any(name == "cloud_login" for name, _ in bambuddy.commands)


async def test_bambu_account_refuses(hass: HomeAssistant, bambuddy) -> None:
    bambuddy.cloud_raw = {"is_authenticated": False, "sign_in_expired": False}
    bambuddy.cloud_login_answer = {"success": False, "needs_verification": False, "message": "wrong password"}
    result = await _with_key(hass)
    result = await _step(hass, result, {CONF_PRINTERS: ["1"]})
    result = await _step(
        hass, result, {CONF_EMAIL: "a@example.com", CONF_PASSWORD: "x", "region": "global", "skip": False}
    )
    assert result["step_id"] == "cloud" and result["errors"] == {"base": "cloud_failed"}


async def test_key_without_cloud_right_skips_the_account(hass: HomeAssistant, bambuddy) -> None:
    bambuddy.key_raw = {**bambuddy.key_raw, "permissions": ["printers:read"]}
    result = await _with_key(hass)
    assert result["description_placeholders"] == {"control": "✗", "camera": "✗", "cloud": "✗"}
    result = await _step(hass, result, {CONF_PRINTERS: ["1"]})
    assert result["step_id"] == "scope"
    assert "cloud_status" not in bambuddy.calls


async def test_no_answer_then_corrected(hass: HomeAssistant, bambuddy) -> None:
    bambuddy.error = BambuConnectionError("no answer")
    result = await _address(hass)
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": "cannot_connect"}
    bambuddy.error = None
    result = await _step(hass, result, ADDRESS)
    assert result["type"] is FlowResultType.MENU


async def test_wrong_key(hass: HomeAssistant, bambuddy) -> None:
    async def refused():
        raise BambuAuthError("Invalid API key")

    bambuddy.key_info = refused
    result = await _with_key(hass)
    assert result["step_id"] == "api_key" and result["errors"] == {CONF_API_KEY: "invalid_auth"}


async def test_key_without_read_permission(hass: HomeAssistant, bambuddy) -> None:
    bambuddy.key_raw = {**bambuddy.key_raw, "permissions": ["queue:read"]}
    result = await _with_key(hass)
    assert result["errors"] == {CONF_API_KEY: "missing_permission"}


async def test_no_key_needed_without_authentication(hass: HomeAssistant, bambuddy) -> None:
    bambuddy.auth_on = False
    result = await _address(hass)
    # No menu, no key, no Bambu account per person.
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "printers"
    result = await _step(hass, result, {CONF_PRINTERS: ["2"]})
    assert result["step_id"] == "scope"
    assert "key_info" not in bambuddy.calls


async def test_not_an_address(hass: HomeAssistant, bambuddy) -> None:
    result = await _address(hass, {**ADDRESS, CONF_URL: "ftp://x"})
    assert result["errors"] == {CONF_URL: "invalid_url"}
    assert bambuddy.calls == []


async def test_same_bambuddy_twice(hass: HomeAssistant, entry) -> None:
    # Written differently, the same server.
    result = await _address(hass, {**ADDRESS, CONF_URL: "http://192.0.2.10:8050/api/v1/"})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"


async def test_bambuddy_without_printers(hass: HomeAssistant, bambuddy) -> None:
    bambuddy.printers_raw = []
    result = await _with_key(hass)
    assert result["step_id"] == "scope"
    result = await _step(hass, result, SCOPE)
    assert result["type"] is FlowResultType.CREATE_ENTRY and result["data"][CONF_PRINTERS] == []


async def test_new_key(hass: HomeAssistant, setup, bambuddy) -> None:
    result = await setup.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "reauth_confirm"
    assert result["description_placeholders"]["url"] == URL
    result = await _step(hass, result, {CONF_API_KEY: " bb_new "})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reauth_successful"
    assert setup.data[CONF_API_KEY] == "bb_new"


async def test_new_address(hass: HomeAssistant, setup, bambuddy) -> None:
    result = await setup.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    result = await _step(hass, result, {CONF_URL: "bambuddy.example.com", CONF_VERIFY_SSL: False})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reconfigure_successful"
    assert setup.data[CONF_URL] == "http://bambuddy.example.com"
    assert setup.unique_id == "http://bambuddy.example.com"
    assert setup.data[CONF_API_KEY] == "bb_test" and setup.data[CONF_VERIFY_SSL] is False


async def test_new_address_is_another_bambuddy(hass: HomeAssistant, setup, bambuddy) -> None:
    result = await setup.start_reconfigure_flow(hass)

    async def refused():
        raise BambuAuthError("Invalid API key")

    bambuddy.key_info = refused
    result = await _step(hass, result, {CONF_URL: "192.0.2.99:8050", CONF_VERIFY_SSL: True})
    assert result["errors"] == {"base": "other_bambuddy"}
    assert setup.data[CONF_URL] == URL


async def test_options_printers(hass: HomeAssistant, setup, bambuddy) -> None:
    result = await hass.config_entries.options.async_init(setup.entry_id)
    assert result["type"] is FlowResultType.MENU and result["menu_options"] == ["printers", "scope", "plate", "updater"]
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "printers"})
    assert result["step_id"] == "printers"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {CONF_PRINTERS: ["2"]})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert setup.data[CONF_PRINTERS] == [2]
    assert sorted(setup.runtime_data.data) == [2]


async def test_options_scope(hass: HomeAssistant, setup, bambuddy) -> None:
    assert hass.states.get("sensor.bambuddy_192_0_2_10_prints") is not None
    result = await hass.config_entries.options.async_init(setup.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "scope"})
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**SCOPE, CONF_STATISTICS: False, CONF_AUTO_ACKNOWLEDGE: 0}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert setup.options[CONF_STATISTICS] is False and setup.options[CONF_AUTO_ACKNOWLEDGE] == 0
    # Reloaded: the totals are not asked for any more.
    assert setup.runtime_data.server.data.statistics is None


async def test_options_plate_sensor(hass: HomeAssistant, setup, bambuddy) -> None:
    hass.states.async_set("sensor.beta_plate", "occupied")
    result = await hass.config_entries.options.async_init(setup.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "plate"})
    assert result["step_id"] == "plate"
    # One field per printer, under the printer's name.
    fields = [str(key) for key in result["data_schema"].schema]
    beta = next(field for field in fields if field.startswith("Beta"))
    assert len(fields) == 5 + 3 + 2
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            beta: "sensor.beta_plate",
            CONF_PLATE_EMPTY_STATE: " empty ",
            CONF_PLATE_EMPTY_MINUTES: 5,
            CONF_PLATE_AI: "ai_task.looker",
            CONF_PLATE_AI_MINUTES: 10,
            CONF_PLATE_AI_HINT: " The strip in front is the printer's. ",
        },
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert setup.options[CONF_PLATE_SENSORS] == {"2": "sensor.beta_plate"}
    assert setup.options[CONF_PLATE_EMPTY_STATE] == "empty" and setup.options[CONF_PLATE_EMPTY_MINUTES] == 5
    assert setup.options[CONF_PLATE_AI] == "ai_task.looker" and setup.options[CONF_PLATE_AI_MINUTES] == 10
    assert setup.options[CONF_PLATE_AI_HINT] == "The strip in front is the printer's."
    # The AI brings its entities, for every printer.
    assert hass.states.get("sensor.beta_p1s_plate") is not None
    assert hass.states.get("sensor.beta_p1s_plate_type") is not None
    assert hass.states.get("button.beta_p1s_check_plate") is not None

    # "What to show" keeps the sensors.
    result = await hass.config_entries.options.async_init(setup.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "scope"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], SCOPE)
    await hass.async_block_till_done()
    assert setup.options[CONF_PLATE_SENSORS] == {"2": "sensor.beta_plate"}

    # Emptying the field takes the sensor away.
    result = await hass.config_entries.options.async_init(setup.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "plate"})
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_PLATE_EMPTY_STATE: "empty", CONF_PLATE_EMPTY_MINUTES: 5, CONF_PLATE_AI_MINUTES: 10}
    )
    await hass.async_block_till_done()
    assert setup.options[CONF_PLATE_SENSORS] == {}
    assert setup.options[CONF_PLATE_AI] is None and setup.options[CONF_PLATE_AI_HINT] is None
