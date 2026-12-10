# Firmware tests

PlatformIO Unit Testing with the Unity framework. There are two kinds of tests:

| Folder | Runs on | Env | What it covers |
|---|---|---|---|
| `test_native_actuators/` | Your computer | `native` | Pump, grow light and fan logic in `src/actuators.cpp`: manual commands, the pump's default and maximum run times, timed overrides (including when `millis()` rolls over), pulse-and-soak auto watering, pump fault and reset, ignoring bad soil readings, fan hysteresis, grow light schedule (including past midnight and before the clock syncs), rule clamping, rules saved to flash |
| `test_native_board_settings/` | Your computer | `native` | `src/board_settings.cpp`: defaults on a blank board, loading and saving setup-page answers in flash |
| `test_embedded_hardware/` | The ESP32 | `esp32doit-devkit-v1` | NVS flash, pump/light/fan outputs switch |

`native_stubs/` holds small fake versions of `Arduino.h` and `Preferences.h`. They let the firmware compile on a laptop and let tests control the clock (`fake::nowMs`, `fake::wallTime`), GPIO levels (`fake::pinLevel`) and flash (`fake::nvs`).

## Running

From the `firmware/` folder (or the PlatformIO sidebar → *Test*):

```bash
# Native tests (no board needed; needs a C++ compiler: Xcode Command Line Tools on macOS)
pio test -e native

# On-device tests (board plugged in over USB, serial monitor closed)
pio test -e esp32doit-devkit-v1
```

Add `-v` to see each test's name and result.

The on-device tests replace the normal firmware on the board. Afterwards, upload the normal firmware again:

```bash
pio run -e esp32doit-devkit-v1 -t upload
```

If the board was set up as sensors-only, the on-device tests skip the pump, light and fan checks. Each of those outputs runs for half a second during the test.

Sensors aren't unit tested: their readings are checked whenever the board is running and reporting to the app.

## Not covered

`src/main.cpp` (Wi-Fi setup page, MQTT connection, publishing readings, soil calibration command) has no unit tests. Its helper functions are `static` and mixed in with `setup()`/`loop()`. Moving `toPercent()` and the command parsing into their own `.cpp` file would make them testable the same way.
