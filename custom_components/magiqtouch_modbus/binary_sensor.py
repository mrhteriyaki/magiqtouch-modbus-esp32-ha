from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_EVAP, UNIT_EVAP
from .coordinator import MagiqtouchConfigEntry, MTMODCoordinator
from .entity import unit_device_info

#Set in evap_mode while the cooler's quiet mode is on, including while the system is off.
EVAP_MODE_QUIET = 0x10


def _auto_clean_running(data: dict[str, Any]) -> bool | None:
    running = data.get("automatic_clean_running")
    return None if running is None else bool(running)


def _quiet_mode(data: dict[str, Any]) -> bool | None:
    evap_mode = data.get("evap_mode")
    return None if evap_mode is None else bool(evap_mode & EVAP_MODE_QUIET)


@dataclass(frozen=True, kw_only=True)
class MagiqtouchBinarySensorDescription(BinarySensorEntityDescription):
    value_fn: Callable[[dict[str, Any]], bool | None]


EVAP_BINARY_SENSORS = (
    MagiqtouchBinarySensorDescription(
        key="auto_clean",
        name="Auto Clean",
        device_class=BinarySensorDeviceClass.RUNNING,
        value_fn=_auto_clean_running,
    ),
    MagiqtouchBinarySensorDescription(
        key="quiet_mode",
        name="Quiet Mode",
        icon="mdi:volume-low",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_quiet_mode,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: MagiqtouchConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    if config_entry.data[CONF_EVAP]:
        async_add_entities(MagiqtouchEvapBinarySensor(config_entry, description) for description in EVAP_BINARY_SENSORS)


class MagiqtouchEvapBinarySensor(CoordinatorEntity[MTMODCoordinator], BinarySensorEntity):
    _attr_has_entity_name = True
    entity_description: MagiqtouchBinarySensorDescription

    def __init__(self, config_entry: MagiqtouchConfigEntry, description: MagiqtouchBinarySensorDescription):
        super().__init__(config_entry.runtime_data)
        self.entity_description = description
        self._attr_unique_id = f"{config_entry.entry_id}_{description.key}"
        self._attr_device_info = unit_device_info(config_entry, UNIT_EVAP)

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value_fn(self.coordinator.data)
