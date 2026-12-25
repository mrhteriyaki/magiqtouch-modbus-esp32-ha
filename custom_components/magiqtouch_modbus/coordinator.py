import logging
import time

from datetime import timedelta
from typing import Any

from aiohttp import ClientError, ClientResponse, ClientSession, ClientTimeout

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import CONF_URL, MODE_COOLER_AUTO, MODE_HEATER

_LOGGER = logging.getLogger(__name__)

REQUEST_TIMEOUT = ClientTimeout(total=4)
#Consecutive failed polls where the last status is kept before entities go unavailable.
MAX_FAILURES = 5

#Status JSON location. Older firmware serves it from / and returns 404 for /api.
STATUS_PATH = "/api"
LEGACY_STATUS_PATH = "/"

#Details that rarely change (zone names, unit models), older firmware includes the zone names in the status.
SYSTEM_INFO_PATH = "/systeminfo"
SYSTEM_INFO_INTERVAL = 60 #Seconds.
SYSTEM_INFO_RETRY_INTERVAL = 10 #After a failed request, or while the module is still detecting units.

#Only requested while one of their sensors is enabled.
NETWORK_PATH = "/network"
ERRORS_PATH = "/errors"
DIAGNOSTICS_INTERVAL = timedelta(seconds=60)

#Temperatures read 0 until the panel's first update, and 157 when there is no sensor.
UNREPORTED_TEMPERATURES = (0, 157)

type MagiqtouchConfigEntry = ConfigEntry[MTMODCoordinator]


async def _async_read_json(response: ClientResponse) -> dict[str, Any]:
    response.raise_for_status()
    data = await response.json(content_type=None) #(content_type=None) Forces acceptance of the text/html
    if not isinstance(data, dict):
        raise ValueError(f"Unexpected response from {response.url}")
    return data


async def async_get_status(
    session: ClientSession, url: str, timeout: ClientTimeout, path: str = STATUS_PATH
) -> tuple[dict[str, Any], str]:
    """Return the status and the path it came from, falling back to the legacy path if /api isn't found."""
    async with session.get(url + path, timeout=timeout) as response:
        if path != STATUS_PATH or response.status != 404:
            return await _async_read_json(response), path
    return await async_get_status(session, url, timeout, LEGACY_STATUS_PATH)


async def _async_get_json(session: ClientSession, url: str, timeout: ClientTimeout) -> dict[str, Any]:
    async with session.get(url, timeout=timeout) as response:
        return await _async_read_json(response)


async def async_get_system_info(session: ClientSession, url: str, timeout: ClientTimeout) -> dict[str, Any]:
    return await _async_get_json(session, url + SYSTEM_INFO_PATH, timeout)


class MTMODCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    def __init__(self, hass: HomeAssistant, config_entry: MagiqtouchConfigEntry):
        super().__init__(
            hass,
            logger=_LOGGER,
            config_entry=config_entry,
            name="MTMOD Coordinator",
            update_interval=timedelta(seconds=1),
        )
        self.url = config_entry.data[CONF_URL].rstrip("/")
        self.session = async_get_clientsession(hass)
        self.failcount = 0
        self.status_path = STATUS_PATH
        #Whether the current data came from older firmware. status_path can't be used for this, it's reset by failed polls.
        self.legacy_status = False
        self.system_info: dict[str, Any] = {}
        self._next_system_info = 0.0

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            #The working path is remembered so older firmware isn't sent an extra /api request every poll.
            data, self.status_path = await async_get_status(self.session, self.url, REQUEST_TIMEOUT, self.status_path)
        except (ClientError, TimeoutError, ValueError) as ex:
            #Check /api and the system info again, the module may have restarted or had its firmware updated.
            self.status_path = STATUS_PATH
            self._next_system_info = 0.0
            self.failcount += 1
            if self.data is not None and self.failcount <= MAX_FAILURES:
                _LOGGER.debug("Status poll %s failed, keeping last status: %s", self.failcount, ex)
                return self.data
            raise UpdateFailed(f"Error getting status from HVAC Magiqtouch Modbus Interface: {ex}") from ex
        self.failcount = 0
        self.legacy_status = self.status_path == LEGACY_STATUS_PATH
        await self._async_update_system_info()
        return {**self.system_info, **data}

    async def _async_update_system_info(self) -> None:
        if self.legacy_status:
            self.system_info = {}
            return
        if time.monotonic() < self._next_system_info:
            return
        interval = SYSTEM_INFO_RETRY_INTERVAL
        try:
            self.system_info = await async_get_system_info(self.session, self.url, REQUEST_TIMEOUT)
            if self.system_info.get("unit_detection_done"):
                interval = SYSTEM_INFO_INTERVAL
        except (ClientError, TimeoutError, ValueError) as ex:
            #Not needed for control, keep the last details instead of failing the status update.
            _LOGGER.debug("System info request failed, keeping last details: %s", ex)
        self._next_system_info = time.monotonic() + interval

    def zone_temperature(self, zone: int) -> float | None:
        """Return the temperature measured by the zone's control panel, None if it isn't available."""
        #Older firmware only updates zone 1 while using a temperature target.
        if zone == 1 and self.legacy_status and self.data.get("system_mode") not in (MODE_COOLER_AUTO, MODE_HEATER):
            return None
        temperature = self.data.get(f"zone{zone}_temp_sensor")
        return None if temperature in UNREPORTED_TEMPERATURES else temperature

    async def async_send_command(self, payload: str) -> None:
        commandurl = self.url + "/command"
        try:
            async with self.session.post(commandurl, data=payload, timeout=REQUEST_TIMEOUT) as response:
                response.raise_for_status()
        except (ClientError, TimeoutError) as ex:
            raise HomeAssistantError(f"Failed to send command {payload} to {commandurl}: {ex}") from ex


class MTMODDiagnosticsCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls a diagnostics path. Nothing is requested unless an enabled entity is listening."""

    def __init__(self, hass: HomeAssistant, config_entry: MagiqtouchConfigEntry, path: str):
        super().__init__(
            hass,
            logger=_LOGGER,
            config_entry=config_entry,
            name=f"MTMOD Diagnostics {path}",
            update_interval=DIAGNOSTICS_INTERVAL,
        )
        self.url = config_entry.runtime_data.url + path
        self.session = async_get_clientsession(hass)

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return await _async_get_json(self.session, self.url, REQUEST_TIMEOUT)
        except (ClientError, TimeoutError, ValueError) as ex:
            raise UpdateFailed(f"Error getting diagnostics from {self.url}: {ex}") from ex
