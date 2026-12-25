# MagiqTouch Modbus for Home Assistant

A Home Assistant integration for controlling a MagiqTouch HVAC system through the [MagiqTouch Modbus ESP32 interface](https://github.com/mrhteriyaki/magiqtouch-modbus-esp32).

![Zone 1 and Zone 2 thermostat cards](Images/dashboard.png)

## Requirements

- The [MagiqTouch Modbus ESP32 interface](https://github.com/mrhteriyaki/magiqtouch-modbus-esp32), connected to your HVAC system and reachable on your network.

## Installation

**HACS (recommended)**
Add `https://github.com/mrhteriyaki/magiqtouch-modbus-esp32-ha` to HACS as a custom repository, then install **MagiqTouch ModBus**.

**Manual**
Copy the `custom_components/magiqtouch_modbus` folder into your Home Assistant `config/custom_components` directory, then restart Home Assistant.

## Configuration

Add the integration from **Settings → Devices & Services → Add Integration** and enter the URL, then check the zones and units on the next page. If the module firmware reports them they are already filled in, otherwise enter them manually.

| Setting | Description |
| --- | --- |
| URL | Address of the ESP32 module, e.g. `http://esp32-aircon.local` |
| Zones | Number of zones, 1 or 2 |
| Evap / Heater | Tick the units installed in your system (at least one) |

| 1. Module URL | 2. Installed units |
| --- | --- |
| ![Setup page asking for the module URL](Images/setup-url.png) | ![Setup page for zones and units](Images/setup-units.png) |

To change these later (e.g. if the module's IP address changes), use **Reconfigure** on the integration entry.

## Zones

If the module firmware reports zone names (`zone1_name` / `zone2_name`), they are used in place of "Zone 1" and "Zone 2". A name set in Home Assistant takes priority.

**Zone 1** controls the whole system: power, mode (Fan / Cooler / Heater) and fan speed.
- **Heater mode:** the Swing option opens or closes the Zone 1 heater tube.
- **Fan mode** (with both Evap and Heater units): Swing selects External or Recycle air.
- **Current temperature:** shown in every mode, including off, to 0.1 °C. Older module firmware (without the `/api` endpoint) only reports it in whole degrees, and it is only shown in Heater mode or Cooler mode with the fan set to Temperature.

**Zone 2** is a heater-only zone. Turning it on or off opens or closes the Zone 2 heater tube. Turning it on while the system is off or in another mode switches the whole system to Heater mode.

| Cooler mode: fan speed 1–10, or Temperature | Fan mode: External or Recycle air |
| --- | --- |
| ![Fan speed menu in Cooler mode](Images/zone1-fan-speed.png) | ![Zone 1 in Fan mode with the Swing option](Images/zone1-fan-mode.png) |

## Sensors

| Entity | Available with | Description |
| --- | --- | --- |
| Zone temperature | Each zone | Reading from the zone's control panel. Matches the zone's current temperature above, unknown while the panel isn't reporting one. |
| Fan Speed | All systems | Speed set by the panel (0–10), including while the fan is set to Temperature. 0 while the system is off. |
| Auto Clean | Evap | On during an automatic clean or a pad flush. |
| Quiet Mode | Evap | On while the cooler's quiet mode is on, including while the system is off. |
| Thermistor Temperature | Heater | Temperature reported by the heater's thermistor. |

The cooler and heater are shown as their own devices, with the model, serial number and software version if the module firmware reports them.

These are disabled by default and can be enabled from the device page. They are updated once a minute, and only requested from the module while enabled:

| Entity | Description |
| --- | --- |
| WiFi Signal | Signal strength of the module. |
| Modbus Port 1 / Port 2 Errors | Percentage of damaged messages on each port since the module restarted. |
| Modbus Unit No Reply | Percentage of requests to the cooler and heater that had no valid reply since the module restarted. |

## Logbook

Fan speed changes are recorded in the logbook alongside mode changes:

![Logbook showing mode and fan speed changes](Images/logbook.png)
