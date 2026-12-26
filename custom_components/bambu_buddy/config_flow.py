"""Setting up, step by step: address, access, printers, Bambu account, scope.
Later: a new key, a new address, other printers, other settings."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import (
    CONF_API_KEY,
    CONF_CODE,
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_URL,
    CONF_USERNAME,
    CONF_VERIFY_SSL,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    BambuAuthError,
    BambuClient,
    BambuError,
    BambuPermissionError,
    KeyInfo,
    PrinterInfo,
    UpdaterClient,
    normalize_url,
)
from .const import (
    CONF_AUTO_ACKNOWLEDGE,
    CONF_CAMERA,
    CONF_MAINTENANCE,
    CONF_PLATE_AI,
    CONF_PLATE_AI_HINT,
    CONF_PLATE_AI_MINUTES,
    CONF_PLATE_EMPTY_MINUTES,
    CONF_PLATE_EMPTY_STATE,
    CONF_PLATE_PERSON,
    CONF_PLATE_PRESENCE,
    CONF_PLATE_SENSORS,
    CONF_PRINTERS,
    CONF_QUEUE,
    CONF_STATISTICS,
    CONF_UPDATER_URL,
    DEFAULT_AUTO_ACKNOWLEDGE,
    DEFAULT_PLATE_AI_MINUTES,
    DEFAULT_PLATE_EMPTY_MINUTES,
    DEFAULT_PLATE_EMPTY_STATE,
    DOMAIN,
    KEY_NAME,
    KEY_RIGHTS,
    PERMISSION_CAMERA,
    PERMISSION_CLOUD,
    PERMISSION_CONTROL,
    PERMISSION_CREATE_KEY,
    PERMISSION_READ,
)
from .takeover import async_take_over, old_entries

_LOGGER = logging.getLogger(__name__)

CONF_REGION = "region"
CONF_SKIP = "skip"
UPDATER_DOCS = "https://github.com/andijegg/ha-bambu-buddy#updating-bambuddy-from-home-assistant"

_PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
_REGIONS = SelectSelector(SelectSelectorConfig(options=["global", "china"], translation_key="region"))
_MINUTES = NumberSelector(
    NumberSelectorConfig(min=0, max=240, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="min")
)

_PLATE_SENSOR = EntitySelector(EntitySelectorConfig(domain=["sensor", "binary_sensor"]))
_PLATE_AI = EntitySelector(EntitySelectorConfig(domain="ai_task"))
_PLATE_HINT = TextSelector(TextSelectorConfig(multiline=True))
_PLATE_MINUTES = NumberSelector(
    NumberSelectorConfig(min=1, max=120, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="min")
)

_SCOPE_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_CAMERA, default=True): bool,
        vol.Required(CONF_QUEUE, default=True): bool,
        vol.Required(CONF_MAINTENANCE, default=True): bool,
        vol.Required(CONF_STATISTICS, default=True): bool,
        vol.Required(CONF_AUTO_ACKNOWLEDGE, default=DEFAULT_AUTO_ACKNOWLEDGE): _MINUTES,
    }
)


def _scope(user_input: Mapping[str, Any]) -> dict[str, Any]:
    return {
        CONF_CAMERA: bool(user_input.get(CONF_CAMERA, True)),
        CONF_QUEUE: bool(user_input.get(CONF_QUEUE, True)),
        CONF_MAINTENANCE: bool(user_input.get(CONF_MAINTENANCE, True)),
        CONF_STATISTICS: bool(user_input.get(CONF_STATISTICS, True)),
        CONF_AUTO_ACKNOWLEDGE: int(user_input.get(CONF_AUTO_ACKNOWLEDGE, DEFAULT_AUTO_ACKNOWLEDGE)),
    }


def _label(printer: PrinterInfo) -> str:
    return f"{printer.name} ({printer.model})" if printer.model else printer.name


def _printers_schema(printers: list[PrinterInfo], chosen: list[int] | None = None) -> vol.Schema:
    ids = [str(printer.id) for printer in printers]
    default = [item for item in ids if chosen is None or int(item) in chosen]
    options = [SelectOptionDict(value=str(printer.id), label=_label(printer)) for printer in printers]
    return vol.Schema(
        {
            vol.Required(CONF_PRINTERS, default=default): SelectSelector(
                SelectSelectorConfig(options=options, multiple=True)
            )
        }
    )


class BambuConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._url = ""
        self._verify_ssl = True
        self._api_key: str | None = None
        self._auth_on = True
        self._version: str | None = None
        self._key_info: KeyInfo | None = None
        self._printers: list[PrinterInfo] = []
        self._chosen: list[int] = []
        # While a person signs in.
        self._pre_auth_token: str | None = None
        self._two_fa_methods: list[str] = []
        # While the Bambu account is connected.
        self._cloud: dict[str, Any] = {}
        self._cloud_connected = False

    def _client(self, api_key: str | None = None) -> BambuClient:
        return BambuClient(
            async_get_clientsession(self.hass, verify_ssl=self._verify_ssl),
            self._url,
            api_key if api_key is not None else self._api_key,
            verify_ssl=self._verify_ssl,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: Any) -> BambuOptionsFlow:
        return BambuOptionsFlow()

    # --- 1: the address ---------------------------------------------------

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        # An entry from before the integration was renamed is moved here, nothing is asked.
        if earlier := old_entries(self.hass):
            try:
                for entry in earlier:
                    await async_take_over(self.hass, entry)
            except Exception:
                _LOGGER.exception("Taking over the earlier entry failed")
                return self.async_abort(reason="take_over_failed")
            return self.async_abort(reason="taken_over")
        errors: dict[str, str] = {}
        if user_input is not None:
            self._verify_ssl = user_input.get(CONF_VERIFY_SSL, True)
            try:
                self._url = normalize_url(user_input[CONF_URL])
            except ValueError:
                errors[CONF_URL] = "invalid_url"
            else:
                await self.async_set_unique_id(self._url)
                self._abort_if_unique_id_configured()
                try:
                    client = self._client()
                    await client.health()
                    self._version = await client.version()
                    self._auth_on = await client.auth_enabled()
                except BambuError:
                    errors["base"] = "cannot_connect"
                else:
                    if not self._auth_on:
                        # Nothing to sign in to: Bambuddy answers everybody.
                        return await self._async_after_access()
                    return await self.async_step_access()

        schema = vol.Schema({vol.Required(CONF_URL): str, vol.Required(CONF_VERIFY_SSL, default=True): bool})
        return self.async_show_form(
            step_id="user", data_schema=self.add_suggested_values_to_schema(schema, user_input), errors=errors
        )

    # --- 2: access --------------------------------------------------------

    async def async_step_access(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="access",
            menu_options=["login", "api_key"],
            description_placeholders={"version": self._version or "?"},
        )

    async def async_step_api_key(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await self._async_take_key(user_input[CONF_API_KEY].strip())
            if not errors:
                return await self._async_after_access()
        return self.async_show_form(
            step_id="api_key",
            data_schema=vol.Schema({vol.Required(CONF_API_KEY): _PASSWORD}),
            description_placeholders={"url": self._url},
            errors=errors,
        )

    async def _async_take_key(self, api_key: str) -> dict[str, str]:
        """Checks a key; empty when it is good and remembered."""
        try:
            info = await self._client(api_key).key_info()
        except BambuAuthError:
            return {CONF_API_KEY: "invalid_auth"}
        except BambuPermissionError:
            return {CONF_API_KEY: "missing_permission"}
        except BambuError:
            return {"base": "cannot_connect"}
        if PERMISSION_READ not in info.permissions:
            return {CONF_API_KEY: "missing_permission"}
        self._api_key, self._key_info = api_key, info
        return {}

    async def async_step_login(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                answer = await self._client().login(user_input[CONF_USERNAME], user_input[CONF_PASSWORD])
            except (BambuAuthError, BambuPermissionError):
                errors["base"] = "invalid_login"
            except BambuError:
                errors["base"] = "cannot_connect"
            else:
                if answer.get("requires_2fa"):
                    self._pre_auth_token = answer.get("pre_auth_token")
                    self._two_fa_methods = [str(method) for method in answer.get("two_fa_methods") or []]
                    return await self.async_step_two_factor()
                token = answer.get("access_token")
                if not isinstance(token, str) or not token:
                    errors["base"] = "invalid_login"
                else:
                    return await self._async_create_key(token, "login")
        schema = vol.Schema({vol.Required(CONF_USERNAME): str, vol.Required(CONF_PASSWORD): _PASSWORD})
        return self.async_show_form(
            step_id="login",
            # The password is never shown again, the name is.
            data_schema=self.add_suggested_values_to_schema(
                schema, {CONF_USERNAME: user_input[CONF_USERNAME]} if user_input else None
            ),
            errors=errors,
        )

    async def async_step_two_factor(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None and self._pre_auth_token:
            method = self._two_fa_methods[0] if self._two_fa_methods else None
            try:
                token = await self._client().verify_2fa(self._pre_auth_token, user_input[CONF_CODE].strip(), method)
            except (BambuAuthError, BambuPermissionError):
                errors[CONF_CODE] = "invalid_code"
            except BambuError:
                errors["base"] = "cannot_connect"
            else:
                return await self._async_create_key(token, "two_factor")
        return self.async_show_form(
            step_id="two_factor", data_schema=vol.Schema({vol.Required(CONF_CODE): str}), errors=errors
        )

    async def _async_create_key(self, session_token: str, step_id: str) -> ConfigFlowResult:
        """The signed-in person gets a key for Home Assistant. Only the key
        is kept; name, password and session are forgotten."""
        client = self._client()
        try:
            person = await client.session_permissions(session_token)
            if PERMISSION_CREATE_KEY not in person.permissions and not person.is_admin:
                return self.async_abort(reason="key_create_denied")
            rights = dict(KEY_RIGHTS)
            if PERMISSION_CLOUD not in person.permissions:
                rights["can_access_cloud"] = False
            api_key = await client.create_api_key(session_token, KEY_NAME, **rights)
        except (BambuAuthError, BambuPermissionError):
            return self.async_abort(reason="key_create_denied")
        except BambuError:
            return self.async_abort(reason="cannot_connect")
        if await self._async_take_key(api_key):
            return self.async_abort(reason="key_create_denied")
        return await self._async_after_access()

    # --- 3: printers ------------------------------------------------------

    async def _async_after_access(self) -> ConfigFlowResult:
        try:
            self._printers = await self._client().printers()
        except BambuError:
            return self.async_abort(reason="cannot_connect")
        if not self._printers:
            return await self.async_step_cloud()
        return await self.async_step_printers()

    def _rights(self) -> dict[str, str]:
        """What the key may do, for the texts: yes or no per line."""
        info = self._key_info

        def mark(permission: str) -> str:
            return "✓" if info is None or permission in info.permissions else "✗"

        return {
            "control": mark(PERMISSION_CONTROL),
            "camera": mark(PERMISSION_CAMERA),
            "cloud": mark(PERMISSION_CLOUD),
        }

    async def async_step_printers(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            known = {printer.id for printer in self._printers}
            self._chosen = [int(item) for item in user_input[CONF_PRINTERS] if int(item) in known]
            return await self.async_step_cloud()
        return self.async_show_form(
            step_id="printers",
            data_schema=_printers_schema(self._printers),
            description_placeholders=self._rights(),
        )

    # --- 4: the Bambu account, for MakerWorld ------------------------------

    async def async_step_cloud(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        info = self._key_info
        if info is None or PERMISSION_CLOUD not in info.permissions:
            # Without authentication there is no account per person, and
            # without the permission the key may not touch it.
            return await self.async_step_scope()
        client = self._client()
        errors: dict[str, str] = {}
        if user_input is None:
            try:
                status = await client.cloud_status()
            except BambuError:
                return await self.async_step_scope()
            if status.connected and not status.expired:
                self._cloud_connected = True
                return await self.async_step_scope()
        elif user_input.get(CONF_SKIP) or not user_input.get(CONF_EMAIL):
            return await self.async_step_scope()
        else:
            self._cloud = {
                CONF_EMAIL: user_input[CONF_EMAIL].strip(),
                CONF_REGION: user_input.get(CONF_REGION, "global"),
            }
            try:
                answer = await client.cloud_login(
                    self._cloud[CONF_EMAIL], user_input.get(CONF_PASSWORD, ""), self._cloud[CONF_REGION]
                )
            except BambuError:
                errors["base"] = "cloud_failed"
            else:
                if answer.get("needs_verification"):
                    self._cloud["tfa_key"] = answer.get("tfa_key")
                    return await self.async_step_cloud_code()
                if answer.get("success"):
                    self._cloud_connected = True
                    return await self.async_step_scope()
                errors["base"] = "cloud_failed"
        schema = vol.Schema(
            {
                vol.Optional(CONF_EMAIL): str,
                vol.Optional(CONF_PASSWORD): _PASSWORD,
                vol.Required(CONF_REGION, default="global"): _REGIONS,
                vol.Required(CONF_SKIP, default=False): bool,
            }
        )
        return self.async_show_form(
            step_id="cloud",
            data_schema=self.add_suggested_values_to_schema(
                schema, {CONF_EMAIL: user_input.get(CONF_EMAIL)} if user_input else None
            ),
            errors=errors,
        )

    async def async_step_cloud_code(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                answer = await self._client().cloud_verify(
                    self._cloud[CONF_EMAIL],
                    user_input[CONF_CODE].strip(),
                    self._cloud.get("tfa_key"),
                    self._cloud[CONF_REGION],
                )
            except BambuError:
                errors[CONF_CODE] = "invalid_code"
            else:
                if answer.get("success"):
                    self._cloud_connected = True
                    return await self.async_step_scope()
                errors[CONF_CODE] = "invalid_code"
        return self.async_show_form(
            step_id="cloud_code",
            data_schema=vol.Schema({vol.Required(CONF_CODE): str}),
            description_placeholders={"email": self._cloud.get(CONF_EMAIL, "")},
            errors=errors,
        )

    # --- 5: what to show ---------------------------------------------------

    async def async_step_scope(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            host = urlsplit(self._url).hostname or self._url
            return self.async_create_entry(
                title=f"Bambuddy ({host})",
                data={
                    CONF_URL: self._url,
                    CONF_API_KEY: self._api_key,
                    CONF_VERIFY_SSL: self._verify_ssl,
                    CONF_PRINTERS: self._chosen,
                },
                options=_scope(user_input),
            )
        return self.async_show_form(
            step_id="scope",
            data_schema=_SCOPE_SCHEMA,
            description_placeholders={
                "printers": str(len(self._chosen)),
                "account": "✓" if self._cloud_connected else "✗",
                **self._rights(),
            },
        )

    # --- later: a new key, a new address -----------------------------------

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        self._url, self._verify_ssl = entry.data[CONF_URL], entry.data.get(CONF_VERIFY_SSL, True)
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await self._async_take_key(user_input[CONF_API_KEY].strip())
            if not errors:
                return self.async_update_reload_and_abort(entry, data_updates={CONF_API_KEY: self._api_key})
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_API_KEY): _PASSWORD}),
            description_placeholders={"url": self._url},
            errors=errors,
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            self._verify_ssl = user_input.get(CONF_VERIFY_SSL, True)
            try:
                self._url = normalize_url(user_input[CONF_URL])
            except ValueError:
                errors[CONF_URL] = "invalid_url"
            else:
                try:
                    client = self._client(entry.data.get(CONF_API_KEY) or "")
                    await client.health()
                    # The same Bambuddy at a new address knows the same key.
                    if await client.auth_enabled():
                        await client.key_info()
                except (BambuAuthError, BambuPermissionError):
                    errors["base"] = "other_bambuddy"
                except BambuError:
                    errors["base"] = "cannot_connect"
                else:
                    if any(
                        other.unique_id == self._url and other.entry_id != entry.entry_id
                        for other in self._async_current_entries()
                    ):
                        return self.async_abort(reason="already_configured")
                    return self.async_update_reload_and_abort(
                        entry,
                        unique_id=self._url,
                        data_updates={CONF_URL: self._url, CONF_VERIFY_SSL: self._verify_ssl},
                    )
        schema = vol.Schema({vol.Required(CONF_URL): str, vol.Required(CONF_VERIFY_SSL, default=True): bool})
        suggested = user_input or {
            CONF_URL: entry.data[CONF_URL],
            CONF_VERIFY_SSL: entry.data.get(CONF_VERIFY_SSL, True),
        }
        return self.async_show_form(
            step_id="reconfigure", data_schema=self.add_suggested_values_to_schema(schema, suggested), errors=errors
        )


class BambuOptionsFlow(OptionsFlow):
    """Configure: which printers, and what to show."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="init", menu_options=["printers", "scope", "plate", "updater"])

    async def async_step_updater(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The helper that updates Bambuddy. An empty address turns the button off."""
        entry = self.config_entry
        errors: dict[str, str] = {}
        if user_input is not None:
            address = str(user_input.get(CONF_UPDATER_URL) or "").strip()
            if not address:
                return self.async_create_entry(data={**entry.options, CONF_UPDATER_URL: None})
            try:
                updater = UpdaterClient(async_get_clientsession(self.hass), address, entry.data.get(CONF_API_KEY))
                await updater.status()
            except ValueError:
                errors[CONF_UPDATER_URL] = "invalid_url"
            except BambuAuthError:
                errors["base"] = "updater_refused"
            except BambuError:
                errors["base"] = "updater_no_answer"
            else:
                return self.async_create_entry(data={**entry.options, CONF_UPDATER_URL: updater.url})
        suggested = user_input or {CONF_UPDATER_URL: entry.options.get(CONF_UPDATER_URL)}
        return self.async_show_form(
            step_id="updater",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Optional(CONF_UPDATER_URL): str}), suggested
            ),
            description_placeholders={"docs": UPDATER_DOCS},
            errors=errors,
        )

    async def async_step_plate(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """A sensor per printer that sees the empty plate. The fields carry the printers' names."""
        entry = self.config_entry
        printers = entry.runtime_data.printers
        labels = {_label(printer): printer_id for printer_id, printer in printers.items()}
        if user_input is not None:
            sensors = {str(labels[label]): user_input[label] for label in labels if user_input.get(label)}
            return self.async_create_entry(
                data={
                    **entry.options,
                    CONF_PLATE_AI: user_input.get(CONF_PLATE_AI) or None,
                    CONF_PLATE_AI_MINUTES: int(user_input[CONF_PLATE_AI_MINUTES]),
                    CONF_PLATE_AI_HINT: str(user_input.get(CONF_PLATE_AI_HINT) or "").strip() or None,
                    CONF_PLATE_PERSON: list(user_input.get(CONF_PLATE_PERSON) or []),
                    CONF_PLATE_PRESENCE: list(user_input.get(CONF_PLATE_PRESENCE) or []),
                    CONF_PLATE_SENSORS: sensors,
                    CONF_PLATE_EMPTY_STATE: str(user_input[CONF_PLATE_EMPTY_STATE]).strip(),
                    CONF_PLATE_EMPTY_MINUTES: int(user_input[CONF_PLATE_EMPTY_MINUTES]),
                }
            )
        chosen = entry.options.get(CONF_PLATE_SENSORS) or {}
        fields: dict[Any, Any] = {
            vol.Optional(CONF_PLATE_AI): _PLATE_AI,
            vol.Required(CONF_PLATE_AI_MINUTES): _PLATE_MINUTES,
            vol.Optional(CONF_PLATE_AI_HINT): _PLATE_HINT,
            vol.Optional(CONF_PLATE_PERSON): EntitySelector(
                EntitySelectorConfig(domain="binary_sensor", multiple=True)
            ),
            vol.Optional(CONF_PLATE_PRESENCE): EntitySelector(
                EntitySelectorConfig(domain="binary_sensor", multiple=True)
            ),
        }
        fields.update({vol.Optional(label): _PLATE_SENSOR for label in labels})
        fields[vol.Required(CONF_PLATE_EMPTY_STATE)] = str
        fields[vol.Required(CONF_PLATE_EMPTY_MINUTES)] = _PLATE_MINUTES
        suggested = {
            label: chosen[str(printer_id)] for label, printer_id in labels.items() if str(printer_id) in chosen
        }
        suggested[CONF_PLATE_AI_MINUTES] = entry.options.get(CONF_PLATE_AI_MINUTES, DEFAULT_PLATE_AI_MINUTES)
        for key in (CONF_PLATE_AI, CONF_PLATE_AI_HINT, CONF_PLATE_PERSON, CONF_PLATE_PRESENCE):
            if entry.options.get(key):
                suggested[key] = entry.options[key]
        suggested[CONF_PLATE_EMPTY_STATE] = entry.options.get(CONF_PLATE_EMPTY_STATE, DEFAULT_PLATE_EMPTY_STATE)
        suggested[CONF_PLATE_EMPTY_MINUTES] = entry.options.get(CONF_PLATE_EMPTY_MINUTES, DEFAULT_PLATE_EMPTY_MINUTES)
        return self.async_show_form(
            step_id="plate", data_schema=self.add_suggested_values_to_schema(vol.Schema(fields), suggested)
        )

    async def async_step_printers(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self.config_entry
        coordinator = entry.runtime_data
        try:
            printers = await coordinator.client.printers()
        except BambuError:
            return self.async_abort(reason="cannot_connect")
        if user_input is not None:
            known = {printer.id for printer in printers}
            chosen = [int(item) for item in user_input[CONF_PRINTERS] if int(item) in known]
            self.hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_PRINTERS: chosen})
            # Leaves the options as they are; the data change reloads.
            self.hass.config_entries.async_schedule_reload(entry.entry_id)
            return self.async_create_entry(data=dict(entry.options))
        return self.async_show_form(
            step_id="printers", data_schema=_printers_schema(printers, entry.data.get(CONF_PRINTERS))
        )

    async def async_step_scope(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            # What the other steps set stays.
            return self.async_create_entry(data={**self.config_entry.options, **_scope(user_input)})
        return self.async_show_form(
            step_id="scope",
            data_schema=self.add_suggested_values_to_schema(_SCOPE_SCHEMA, _scope(self.config_entry.options)),
        )
