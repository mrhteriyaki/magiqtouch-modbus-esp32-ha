from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator

from .const import (
    CONF_EVAP,
    CONF_HEATER,
    CONF_ZONES,
    MODE_FAN_RECYCLE,
    MODE_HEATER,
    UNIT_HEATER,
)
from .coordinator import (
    ERRORS_PATH,
    NETWORK_PATH,
    MagiqtouchConfigEntry,
    MTMODCoordinator,
    MTMODDiagnosticsCoordinator,
)
from .entity import MagiqtouchZoneEntity, controller_device_info, unit_device_info


def _fan_speed(data: dict[str, Any]) -> int | None:
    """Speed set by the panel, 0 while the system is off."""
    system_mode = data.get("system_mode")
    if system_mode is None:
        return None
    if data.get("system_power") == 0:
        return 0
    return data.get("heater_fanspeed" if system_mode in (MODE_FAN_RECYCLE, MODE_HEATER) else "evap_fanspeed")


@dataclass(frozen=True, kw_only=True)
class MagiqtouchSensorDescription(SensorEntityDescription):
    value_fn: Callable[[dict[str, Any]], float | None]


FAN_SPEED_SENSOR = MagiqtouchSensorDescription(
    key="fan_speed",
    name="Fan Speed",
    icon="mdi:fan",
    state_class=SensorStateClass.MEASUREMENT,
    value_fn=_fan_speed,
)

HEATER_THERMISTOR_SENSOR = MagiqtouchSensorDescription(
    key="heater_thermistor",
    name="Thermistor Temperature",
    device_class=SensorDeviceClass.TEMPERATURE,
    state_class=SensorStateClass.MEASUREMENT,
    native_unit_of_measurement=UnitOfTemperature.CELSIUS,
    entity_category=EntityCategory.DIAGNOSTIC,
    value_fn=lambda data: data.get("heater_therm_temp") or None, #Reads 0 until the panel's first update.
)


def _error_percent_sensor(field: str, name: str) -> MagiqtouchSensorDescription:
    return MagiqtouchSensorDescription(
        key=field,
        name=name,
        icon="mdi:alert-circle-outline",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda data: data.get(field),
    )


#Disabled by default, each path is only requested while one of its sensors is enabled.
DIAGNOSTIC_SENSORS = {
    NETWORK_PATH: (
        MagiqtouchSensorDescription(
            key="wifi_signal",
            name="WiFi Signal",
            device_class=SensorDeviceClass.SIGNAL_STRENGTH,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
            entity_category=EntityCategory.DIAGNOSTIC,
            entity_registry_enabled_default=False,
            value_fn=lambda data: data.get("WIFI_dBm") or None, #Reads 0 when WiFi isn't connected.
        ),
    ),
    ERRORS_PATH: (
        _error_percent_sensor("port1_error_percent", "Modbus Port 1 Errors"),
        _error_percent_sensor("port2_error_percent", "Modbus Port 2 Errors"),
        _error_percent_sensor("unit_no_reply_percent", "Modbus Unit No Reply"),
    ),
}


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: MagiqtouchConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = config_entry.runtime_data
    controller = controller_device_info(config_entry)

    entities: list[SensorEntity] = []
    for path, descriptions in DIAGNOSTIC_SENSORS.items():
        diagnostics = MTMODDiagnosticsCoordinator(hass, config_entry, path)
        entities.extend(
            MagiqtouchDiagnosticSensor(diagnostics, config_entry, description, controller)
            for description in descriptions
        )

    #Same zones as the climate entities, zones 2+ are heater zones only.
    zone_count = 0
    if config_entry.data[CONF_HEATER]:
        zone_count = config_entry.data[CONF_ZONES]
        entities.append(MagiqtouchSensor(
            coordinator, config_entry, HEATER_THERMISTOR_SENSOR, unit_device_info(config_entry, UNIT_HEATER)
        ))
    elif config_entry.data[CONF_EVAP]:
        zone_count = 1
    if zone_count:
        entities.append(MagiqtouchSensor(coordinator, config_entry, FAN_SPEED_SENSOR, controller))
    entities.extend(
        MagiqtouchTemperatureSensor(coordinator, config_entry, zone) for zone in range(1, zone_count + 1)
    )

    async_add_entities(entities)


class MagiqtouchTemperatureSensor(MagiqtouchZoneEntity, SensorEntity):
    """Temperature measured by the zone's control panel."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _name_suffix = " Temperature"

    def __init__(self, coordinator: MTMODCoordinator, config_entry: MagiqtouchConfigEntry, zone: int):
        super().__init__(coordinator, config_entry, zone)
        self._attr_unique_id = f"{config_entry.entry_id}_zone_{zone}_temperature"
        self._update_from_data()

    def _update_from_data(self) -> None:
        self._attr_native_value = self.coordinator.zone_temperature(self.zone)


class MagiqtouchSensor(CoordinatorEntity[DataUpdateCoordinator[dict[str, Any]]], SensorEntity):
    _attr_has_entity_name = True
    entity_description: MagiqtouchSensorDescription

    def __init__(
        self,
        coordinator: DataUpdateCoordinator[dict[str, Any]],
        config_entry: MagiqtouchConfigEntry,
        description: MagiqtouchSensorDescription,
        device_info: DeviceInfo,
    ):
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{config_entry.entry_id}_{description.key}"
        self._attr_device_info = device_info

    @property
    def native_value(self) -> float | None:
        if self.coordinator.data is None: #Diagnostics are first requested after the entity is added.
            return None
        return self.entity_description.value_fn(self.coordinator.data)


class MagiqtouchDiagnosticSensor(MagiqtouchSensor):
    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self.coordinator.data is None:
            await self.coordinator.async_request_refresh()
