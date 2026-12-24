from typing import Any

import voluptuous as vol
from aiohttp import ClientError, ClientTimeout

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import SelectSelector, SelectSelectorConfig, SelectSelectorMode

from .const import CONF_EVAP, CONF_HEATER, CONF_URL, CONF_ZONES, DOMAIN, MAX_ZONES
from .coordinator import async_get_status, async_get_system_info

REQUEST_TIMEOUT = ClientTimeout(total=10)


def _url_schema(defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema({
        vol.Required(CONF_URL, default=defaults.get(CONF_URL, vol.UNDEFINED)): str,  # User enters API URL
    })


#Dropdown, a number range is shown as a slider without the value. Options must be strings, the entry stores an int.
ZONES_SELECTOR = vol.All(
    SelectSelector(SelectSelectorConfig(
        options=[str(zone) for zone in range(1, MAX_ZONES + 1)],
        mode=SelectSelectorMode.DROPDOWN,
    )),
    vol.Coerce(int),
)


def _units_schema(defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema({
        vol.Required(CONF_ZONES, default=str(defaults.get(CONF_ZONES, 1))): ZONES_SELECTOR,
        vol.Required(CONF_EVAP, default=defaults.get(CONF_EVAP, True)): bool,
        vol.Required(CONF_HEATER, default=defaults.get(CONF_HEATER, True)): bool,
    })


def _detected_units(info: dict[str, Any]) -> dict[str, Any]:
    """Setup defaults from the system info, anything not reported is left out."""
    detected: dict[str, Any] = {}
    if info.get("zones") in range(1, MAX_ZONES + 1):
        detected[CONF_ZONES] = info["zones"]
    #A unit may still be found until detection is done, so don't untick it before then.
    if info.get("unit_detection_done"):
        evap, heater = bool(info.get("evap_detected")), bool(info.get("heater_detected"))
        if evap or heater:
            detected[CONF_EVAP] = evap
            detected[CONF_HEATER] = heater
    return detected


def _validate_units(user_input: dict[str, Any]) -> dict[str, str]:
    if not user_input[CONF_EVAP] and not user_input[CONF_HEATER]:
        return {"base": "no_units"}
    return {}


class MagiqtouchModbusConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1
    MINOR_VERSION = 2

    def __init__(self) -> None:
        self._url = ""
        self._detected: dict[str, Any] = {}

    async def _async_validate_url(self, user_input: dict[str, Any]) -> dict[str, str]:
        user_input[CONF_URL] = user_input[CONF_URL].strip().rstrip("/")
        if not user_input[CONF_URL].startswith(("http://", "https://")):
            return {CONF_URL: "invalid_url"}
        # Test if API is reachable
        session = async_get_clientsession(self.hass)
        try:
            await async_get_status(session, user_input[CONF_URL], REQUEST_TIMEOUT)
        except (ClientError, TimeoutError, ValueError):
            return {"base": "cannot_connect"}
        return {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            errors = await self._async_validate_url(user_input)
            if not errors:
                self._url = user_input[CONF_URL]
                await self.async_set_unique_id(self._url, raise_on_progress=False)
                self._abort_if_unique_id_configured()
                try:
                    info = await async_get_system_info(async_get_clientsession(self.hass), self._url, REQUEST_TIMEOUT)
                except (ClientError, TimeoutError, ValueError):
                    info = {} #Older firmware, the units are entered manually.
                self._detected = _detected_units(info)
                return await self.async_step_units()

        return self.async_show_form(step_id="user", data_schema=_url_schema(user_input or {}), errors=errors)

    async def async_step_units(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            errors = _validate_units(user_input)
            if not errors:
                self._abort_if_unique_id_configured() #May have been added while this form was open.
                return self.async_create_entry(title="MagiqTouch Modbus", data={CONF_URL: self._url, **user_input})

        return self.async_show_form(step_id="units", data_schema=_units_schema(user_input or self._detected), errors=errors)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            errors = _validate_units(user_input) or await self._async_validate_url(user_input)
            if not errors:
                url = user_input[CONF_URL]
                if any(other.entry_id != entry.entry_id and other.unique_id == url for other in self._async_current_entries()):
                    return self.async_abort(reason="already_configured")
                return self.async_update_reload_and_abort(entry, unique_id=url, data_updates=user_input)

        defaults = user_input or dict(entry.data)
        schema = _url_schema(defaults).extend(_units_schema(defaults).schema)
        return self.async_show_form(step_id="reconfigure", data_schema=schema, errors=errors)
