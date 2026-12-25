from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .const import CONF_EVAP, CONF_HEATER, CONF_URL, DOMAIN, UNIT_EVAP, UNIT_HEATER
from .coordinator import MagiqtouchConfigEntry, MTMODCoordinator
from .entity import controller_device_details, unit_identifier

PLATFORMS = [Platform.BINARY_SENSOR, Platform.CLIMATE, Platform.SENSOR]

LEGACY_UNIQUE_ID_PREFIX = "magiqtouch_zone_"

#Unit, setting and device name.
UNITS = (
    (UNIT_EVAP, CONF_EVAP, "Evaporative Cooler"),
    (UNIT_HEATER, CONF_HEATER, "Heater"),
)


@callback
def _async_setup_devices(hass: HomeAssistant, entry: MagiqtouchConfigEntry) -> None:
    """Add the module and a device for each installed unit, and keep the unit details up to date."""
    coordinator = entry.runtime_data
    device_registry = dr.async_get(hass)
    controller = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id, **controller_device_details(entry)
    )

    def unit_details(unit: str) -> dict[str, str]:
        #Blank until the panel sends them, leave those out so the stored details are kept.
        details = {}
        for field, key in (("model", "model"), ("serial", "serial_number"), ("software", "sw_version")):
            value = str(coordinator.data.get(f"{unit}_{field}") or "").strip()
            if value:
                details[key] = value
        return details

    current: dict[str, dict[str, str]] = {}

    @callback
    def update_units() -> None:
        for unit, setting, name in UNITS:
            if not entry.data[setting]:
                continue
            details = unit_details(unit)
            if current.get(unit) == details:
                continue
            current[unit] = details
            device = device_registry.async_get_or_create(
                config_entry_id=entry.entry_id,
                identifiers={unit_identifier(entry, unit)},
                name=name,
                **details,
            )
            #Set here as async_get_or_create only accepts via_device_id on newer HA, and via_device is deprecated.
            device_registry.async_update_device(device.id, via_device_id=controller.id)

    #Remove the device of a unit that was unticked with Reconfigure.
    removed = {unit_identifier(entry, unit) for unit, setting, _ in UNITS if not entry.data[setting]}
    for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
        if device.identifiers & removed:
            device_registry.async_remove_device(device.id)

    update_units()
    entry.async_on_unload(coordinator.async_add_listener(update_units))


async def async_setup_entry(hass: HomeAssistant, entry: MagiqtouchConfigEntry) -> bool:
    coordinator = MTMODCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    _async_setup_devices(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: MagiqtouchConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_migrate_entry(hass: HomeAssistant, entry: MagiqtouchConfigEntry) -> bool:
    if entry.version > 1:
        return False #Downgrade from a future version.

    if entry.minor_version < 2:
        #1.1 -> 1.2: Entity and device IDs were global (zone number / URL), scope them to the config entry.
        @callback
        def migrate_unique_id(entity_entry: er.RegistryEntry) -> dict[str, str] | None:
            if entity_entry.unique_id.startswith(LEGACY_UNIQUE_ID_PREFIX):
                zone = entity_entry.unique_id.removeprefix(LEGACY_UNIQUE_ID_PREFIX)
                return {"new_unique_id": f"{entry.entry_id}_zone_{zone}"}
            return None

        await er.async_migrate_entries(hass, entry.entry_id, migrate_unique_id)

        #Only look at this entry's devices, identifiers aren't unique across config entries.
        device_registry = dr.async_get(hass)
        legacy_identifier = (DOMAIN, entry.data[CONF_URL])
        for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
            if legacy_identifier in device.identifiers:
                device_registry.async_update_device(device.id, new_identifiers={(DOMAIN, entry.entry_id)})

        #Entries created before 1.2 had no unique ID, use the URL so the device can't be added twice.
        unique_id = entry.unique_id
        url = entry.data[CONF_URL].rstrip("/")
        if unique_id is None and not any(
            other.unique_id == url for other in hass.config_entries.async_entries(DOMAIN)
        ):
            unique_id = url
        hass.config_entries.async_update_entry(entry, unique_id=unique_id, minor_version=2)

    return True
