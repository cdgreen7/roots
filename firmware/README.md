# Roots Board Firmware

Firmware for the Roots plant board: an ESP32 that reads its sensors, sends the readings to the Roots server over MQTT, and runs the water pump, grow light, and fan by itself based on rules set in the app.

## Contents
- [What it does](#what-it-does)
- [Hardware and wiring](#hardware-and-wiring)
- [Building and flashing](#building-and-flashing)
- [First-time setup](#first-time-setup)
- [Soil sensor calibration](#soil-sensor-calibration)
- [Project structure](#project-structure)
- [How it works](#how-it-works)
- [MQTT](#mqtt)
- [Configuration](#configuration)
- [Troubleshooting](#troubleshooting)

## What it does

- Reads **soil moisture**, **temperature**, **humidity**, and **light** every 10 seconds and publishes them as JSON.
- Runs the **water pump**, **grow light**, and **fan** automatically from rules stored on the board, so the plant is cared for even when Wi-Fi or the server is down.
- Accepts commands from the server: manual on/off, rule changes, pump fault reset, soil calibration.
- Sets itself up without code changes: a new board opens its own Wi-Fi network with a setup page.

A board can be **sensors only** or **sensors + actuators**; the same firmware runs on both, and the type is chosen on the setup page.

## Hardware and wiring

### Parts
- ESP32 DevKit V1
- Capacitive soil moisture sensor (TLC555I based)
- AHT20 temperature/humidity sensor (I2C, address `0x38`)
- TSL2591 light sensor (I2C, address `0x29`)
- Optional: 5 V USB water pump, USB grow light, 5 V fan, plus a logic-level N-MOSFET module (or 3.3 V relay module) for each, and flyback diodes for the pump and fan. If you choose to add these, you should add all three. The system is not built to properly accept these modularly.

### Sensors

| Sensor | Pin | ESP32 |
|---|---|---|
| Soil moisture | AOUT | GPIO34 |
| AHT20 | SDA / SCL | GPIO21 / GPIO22 |
| TSL2591 | SDA / SCL | GPIO21 / GPIO22 |
| All sensors | VCC / GND | 3.3 V / GND |

The AHT20 and TSL2591 share the I2C bus. The soil sensor must be on an ADC1 pin (GPIO 32–39), because ADC2 can't be used while Wi-Fi is on.

### Actuators (optional)

| Actuator | ESP32 | Notes |
|---|---|---|
| Water pump | GPIO25 | Every run is timed: 5 s by default, never more than 30 s |
| Grow light | GPIO26 | Follows a daily schedule (needs internet time) |
| Fan | GPIO27 | Turns on above a temperature or humidity, with hysteresis |

Never power a load straight from a GPIO. Switch each 5 V line on the low side with a logic-level N-MOSFET module (or a relay module that triggers at 3.3 V), put a flyback diode across the pump and fan, and connect the 5 V supply's ground to the ESP32's GND. Relay modules are usually active-low; set `*_ACTIVE_LOW true` in `config.h` for those.

## Building and flashing

Built with [PlatformIO](https://platformio.org/) (VS Code extension or CLI). Libraries download automatically from `platformio.ini`: Adafruit AHTX0, Adafruit Unified Sensor, Adafruit TSL2591, ArduinoJson, PubSubClient, and WiFiManager.

1. Copy `include/secrets.h.example` to `include/secrets.h` and fill in the board's MQTT login. The broker doesn't allow anonymous clients; ask the team for the `roots-board` password.
   ```cpp
   #define MQTT_USER     "roots-board"
   #define MQTT_PASS     "..."
   ```
2. Build, flash, and watch the output:
   ```bash
   pio run                  # build
   pio run -t upload        # flash over USB
   pio device monitor       # serial output at 115200 baud
   ```

To wipe everything saved on the board (Wi-Fi, board type, time zone, rules, calibration), run `pio run -t erase` before uploading.

## First-time setup

Wi-Fi, board type, and time zone aren't compiled in. When the board can't reach a saved Wi-Fi network at boot (a new board, a new router, or after holding **BOOT** for 5 seconds), it creates its own Wi-Fi network named after its device ID, e.g. `roots-a1b2c3`.

1. Join that network from a phone. The setup page opens (if it doesn't, browse to `192.168.4.1`).
2. Pick your Wi-Fi network and enter the password. The ESP32 only supports **2.4 GHz** networks.
3. Tick **"This board has a water pump, grow light and fan"** if it does.
4. Pick your **time zone** (used for the grow light schedule).
5. Note the **device ID** shown on the page, and save.

The board connects and remembers the answers. In the app, open **Profile → Add device** and enter the device ID. The board has to be online first: the server only accepts IDs it has heard from.

If nobody finishes setup within 5 minutes, the board carries on offline (rules keep running) and opens the setup network again on its next restart. **Holding BOOT for 5 seconds** forgets the Wi-Fi and reopens setup at any time, for example to move the board to a new network or change its type. A board updated from older firmware keeps its saved Wi-Fi but starts as sensors only, so run setup once on boards with actuators.

## Soil sensor calibration

Every soil sensor reads a little differently. In the app, open **Plant settings → Soil sensor calibration**:

1. Wipe the sensor, hold it in dry air, and tap **Dry** (saved as 0%).
2. Put it in water up to the line on the sensor, and tap **Wet** (saved as 100%).

The board takes the reading itself and saves it in flash. Readings that look like a disconnected sensor, or a dry/wet pair too close together, are rejected (the serial monitor shows `[cal] ...`). **Reset to defaults** goes back to `SOIL_RAW_DRY` / `SOIL_RAW_WET` in `config.h`.

## Project structure

- **`src/`** – the firmware code. `main.cpp` handles Wi-Fi setup, MQTT, and reading the sensors; `actuators.cpp` runs the pump, fan, and grow light rules; `board_settings.cpp` saves the board's settings to flash.
- **`include/`** – headers and config: pin numbers and defaults (`config.h`), the server's CA certificate, and `secrets.h` (copy it from `secrets.h.example`; it's gitignored).
- **`platformio.ini`** – board type, libraries, and build settings.

## How it works

### Boot
1. Load saved settings (board type, time zone, soil calibration).
2. Drive every actuator output **off** before anything else, so nothing switches on by accident at boot.
3. Start the sensors and work out the device ID: `roots-` plus the last 3 bytes of the MAC address.
4. Connect to Wi-Fi, or open the setup page (see above).
5. Start syncing the clock over NTP (for the light schedule) and set up the MQTT client.

### Main loop
- **Every pass:** check the BOOT button, run actuator timers and safety cut-offs (`actuators::tick`).
- **Every 10 s:** read the sensors and run the automation rules (`actuators::update`). This happens whether or not the board is online.
- **If connected:** handle incoming commands and publish a reading every 10 s.
- **If disconnected:** retry MQTT every 5 s and try Wi-Fi every 30 s. Reconnects are skipped while the pump is running, so a slow connection attempt can never stop the pump from switching off on time.

### Automation rules
Rules are saved in flash and evaluated on the board. The server sends changes; the board is the source of truth and publishes its current rules back.

- **Watering:** below `soil_min`, the pump runs in short pulses (`pulse_s`), waiting `soak_s` between them for the water to soak in, until the soil reaches `soil_target`. If `max_pulses` don't get there, it sets a **pump fault** and stops auto watering until it's reset (usually an empty reservoir or a sensor out of the soil). It never waters on readings that look like a disconnected sensor.
- **Fan:** on above `temp_max` or `humidity_max`, off again once both are a little below (1 °C / 5 % hysteresis).
- **Grow light:** on at `light_on_hour` for `light_on_hours` each day, in the time zone from setup. It waits until the clock has synced over the internet.

Each rule has an on/off switch (`*_auto`), and all of them start **off** on a new board. Pressing On or Off in the app is a **manual override**: that actuator ignores its rule until it's set back to **Auto** (timed overrides like "Water 5s" end by themselves).

Defaults: `soil_min` 30 %, `soil_target` 45 %, `pulse_s` 5, `soak_s` 300, `max_pulses` 6, `temp_max` 28 °C, `humidity_max` 75 %, light on at 7:00 for 14 hours.

## MQTT

The board connects to `roots-plants.duckdns.org:8883` over TLS and only trusts certificates signed by Let's Encrypt. All topics are under `roots/<deviceId>/`:

| Topic | Direction | Retained | Payload |
|---|---|---|---|
| `sensordata` | board → server | no | Sensor readings, every 10 s |
| `status` | board → server | yes | `online`, or `offline` (the broker sends this as the board's Last Will if it drops off) |
| `actuators` | board → server | yes | On/off and auto/manual for each actuator, pump fault, clock synced |
| `rules` | board → server | yes | The current rule set |
| `cmd` | server → board | no | Commands (below) |

A `sensordata` message:
```json
{
  "device_id": "roots-a1b2c3",
  "uptime_s": 123,
  "temp_c": 22.5,
  "humidity": 55.0,
  "soil_pct": 42.0,
  "soil_raw": 2100,
  "light_lux": 134.2,
  "rssi": -61,
  "has_actuators": true
}
```
`temp_c` and `humidity` are `null` if the AHT20 read fails, and `light_lux` is `null` if the TSL2591 read fails.

### Commands
Sent to `roots/<deviceId>/cmd` as JSON:

```json
{"cmd":"actuator","target":"water_pump","state":"on","duration_s":10}
{"cmd":"actuator","target":"fan","state":"off"}
{"cmd":"actuator","target":"grow_light","state":"auto"}
{"cmd":"rules","fan_auto":true,"temp_max":28,"humidity_max":75}
{"cmd":"pump_reset"}
{"cmd":"calibrate","point":"dry"}
{"cmd":"actuators"}
{"cmd":"read"}
{"cmd":"interval","seconds":30}
```

- `actuator`: `state` is `on`, `off`, `toggle`, or `auto`. `on`/`off` is a manual override until `auto`; with `duration_s` it ends by itself.
- `rules`: a partial update. Only the fields sent change, and they're saved to flash.
- `calibrate`: `point` is `dry`, `wet`, or `reset`.
- `actuators`: republish actuator state and rules.
- `read` and `interval` are for testing (`interval` is 5–3600 s and resets to 10 s on reboot).

The server sends `actuator`, `rules`, `pump_reset`, `calibrate`, and `actuators`. To send commands by hand:
```bash
mosquitto_pub -h roots-plants.duckdns.org -p 8883 --capath /etc/ssl/certs \
  -u <user> -P <password> -t roots/roots-a1b2c3/cmd -m '{"cmd":"read"}'
```

## Configuration

Compile-time settings are in [`include/config.h`](include/config.h):

| Setting | Default | What it is |
|---|---|---|
| `MQTT_HOST`, `MQTT_PORT` | `roots-plants.duckdns.org`, `8883` | Where the broker is |
| `PIN_SOIL`, `PIN_I2C_SDA`, `PIN_I2C_SCL` | 34, 21, 22 | Sensor pins |
| `PIN_PUMP`, `PIN_LIGHT`, `PIN_FAN` | 25, 26, 27 | Actuator pins |
| `*_ACTIVE_LOW` | `false` | Set `true` for relay modules that switch on with LOW |
| `PUMP_DEFAULT_S`, `PUMP_MAX_ON_S` | 5, 30 | Manual pump run time and the hard cap per run |
| `SOIL_RAW_DRY`, `SOIL_RAW_WET` | 3000, 1300 | Default soil calibration |
| `SENSOR_DATA_SEND_INTERVAL` | 10 s | How often readings are published |
| `SETUP_PORTAL_TIMEOUT_S` | 300 | How long the setup network stays up |
| `TZ_INFO` | Alaska | Default time zone before setup |

Settings chosen at setup or from the app (board type, time zone, soil calibration, rules) are saved in the ESP32's flash and survive reboots and reflashing; `pio run -t erase` clears them.

## Troubleshooting

| Serial output / symptom | Likely cause |
|---|---|
| `AHT20 NOT found` / `TSL2591 NOT found` | SDA/SCL wiring, or the sensor isn't powered |
| Setup network never appears | The board already has working Wi-Fi saved. Hold BOOT for 5 s |
| `Wi-Fi not connected` | Wrong password, or a 5 GHz-only network |
| `MQTT failed, rc=5` | Wrong `MQTT_USER` / `MQTT_PASS` in `secrets.h` |
| `MQTT failed, rc=-2` | Can't reach the broker: no internet, port 8883 blocked, or the server's certificate changed (restart the broker; see the [server README](../server/README.md#mqtt-broker)) |
| App shows no controls on a board with actuators | Board type is set to sensors only. Hold BOOT for 5s and redo setup |
| An actuator ignores its rule | It's on a manual override (press **Auto** in the app), or its auto switch is off |
| Grow light ignores the schedule | The clock hasn't synced (needs internet after each reboot) |
| `[act] PUMP FAULT` | Auto watering gave up. Check the reservoir, tubing, and sensor, then reset the pump in the app |
