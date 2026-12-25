from typing import Any

from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import MagiqtouchConfigEntry, MTMODCoordinator


def controller_device_details(config_entry: MagiqtouchConfigEntry) -> dict[str, Any]:
    return {
        "identifiers": {(DOMAIN, config_entry.entry_id)},
        "name": "Magiqtouch ESP32 Controller",
        "model": "Modbus ESP32 Interface",
        "configuration_url": config_entry.runtime_data.url,
    }


def controller_device_info(config_entry: MagiqtouchConfigEntry) -> DeviceInfo:
    return DeviceInfo(**controller_device_details(config_entry))


def unit_identifier(config_entry: MagiqtouchConfigEntry, unit: str) -> tuple[str, str]:
    return (DOMAIN, f"{config_entry.entry_id}_{unit}")


def unit_device_info(config_entry: MagiqtouchConfigEntry, unit: str) -> DeviceInfo:
    """Link to the evap or heater device, its details are set during setup."""
    return DeviceInfo(identifiers={unit_identifier(config_entry, unit)})


class MagiqtouchZoneEntity(CoordinatorEntity[MTMODCoordinator]):
    """Entity for a zone, named after the zone name reported by the module."""

    _name_suffix = ""

    def __init__(self, coordinator: MTMODCoordinator, config_entry: MagiqtouchConfigEntry, zone: int):
        super().__init__(coordinator)
        self.zone = zone
        self._attr_name = f"Zone {zone}{self._name_suffix}"
        self._attr_device_info = controller_device_info(config_entry)
        self._update_name()

    @callback
    def _handle_coordinator_update(self) -> None:
        previous_name = self._attr_name
        self._update_name()
        if self._attr_name != previous_name and self.registry_entry is not None:
            #HA only stores the name when the entity is added, the device page shows the stored name.
            er.async_get(self.hass).async_update_entity(self.entity_id, original_name=self._attr_name)
        self._update_from_data()
        super()._handle_coordinator_update()

    def _update_name(self) -> None:
        #Older firmware doesn't report zone names, keep the current name if missing or blank.
        name = self.coordinator.data.get(f"zone{self.zone}_name")
        if isinstance(name, str) and (name := name.strip()):
            self._attr_name = f"{name}{self._name_suffix}"

    def _update_from_data(self) -> None:
        raise NotImplementedError
