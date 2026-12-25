DOMAIN = "magiqtouch_modbus"

#Config entry data keys (kept as-is for existing entries).
CONF_URL = "HVAC URL"
CONF_ZONES = "Zones"
CONF_EVAP = "Evaporative Unit"
CONF_HEATER = "Heater Unit"

#The ESP32 module only reports and controls zones 1 and 2.
MAX_ZONES = 2

#Units shown as their own device, also the prefix of their fields in the system info.
UNIT_EVAP = "evap"
UNIT_HEATER = "heater"

#system_mode values reported by the module.
MODE_FAN_EXTERNAL = 0
MODE_FAN_RECYCLE = 1
MODE_COOLER_MANUAL = 2
MODE_COOLER_AUTO = 3
MODE_HEATER = 4

EVENT_FAN_SPEED_CHANGED = "magiqtouch_fan_speed_changed"
