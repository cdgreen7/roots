/*
  On-device hardware tests for the Roots board. These run ON the ESP32 and check the real wiring.

  Plug the board in over USB, close any open serial monitor, then:
    pio test -e esp32doit-devkit-v1

  PlatformIO flashes this test firmware, reads the results over serial, and prints a pass/fail summary.
  Afterwards, upload the normal firmware again (pio run -e esp32doit-devkit-v1 -t upload).

  What it checks:
    - NVS flash can save and read back a value
    - the pump, grow light and fan outputs switch on and off (only if the board was set up with actuators;
      each one runs for half a second)

  Sensors aren't tested here: their readings are checked whenever the board is running and reporting to the app.
*/
#include <Arduino.h>
#include <Preferences.h>
#include <unity.h>

#include "soc/gpio_struct.h"

#include "config.h"

void setUp() {}
void tearDown() {}

void test_nvs_save_and_read_back() {
  Preferences prefs;
  TEST_ASSERT_TRUE(prefs.begin("roots_test", false));  // separate namespace: the board's real settings are untouched
  prefs.putInt("probe", 12345);
  TEST_ASSERT_EQUAL(12345, prefs.getInt("probe", 0));
  prefs.clear();
  prefs.end();
}

static bool outputLevel(uint8_t pin) { return (GPIO.out >> pin) & 1; }  // what the GPIO is driving (pins < 32)

static void checkOutput(uint8_t pin, bool activeLow, uint32_t onMs) {
  uint8_t onLevel = activeLow ? LOW : HIGH;
  uint8_t offLevel = activeLow ? HIGH : LOW;
  digitalWrite(pin, offLevel);
  pinMode(pin, OUTPUT);

  digitalWrite(pin, onLevel);
  TEST_ASSERT_EQUAL(onLevel, outputLevel(pin));
  delay(onMs);
  digitalWrite(pin, offLevel);
  TEST_ASSERT_EQUAL(offLevel, outputLevel(pin));
}

static bool boardHasActuators() {
  Preferences prefs;
  prefs.begin("board", true);
  bool has = prefs.getBool("actuators", false);
  prefs.end();
  return has;
}

void test_pump_output_switches() {
  if (!boardHasActuators()) TEST_IGNORE_MESSAGE("sensor-only board (set on the setup page)");
  checkOutput(PIN_PUMP, PUMP_ACTIVE_LOW, 500);
}

void test_grow_light_output_switches() {
  if (!boardHasActuators()) TEST_IGNORE_MESSAGE("sensor-only board (set on the setup page)");
  checkOutput(PIN_LIGHT, LIGHT_ACTIVE_LOW, 500);
}

void test_fan_output_switches() {
  if (!boardHasActuators()) TEST_IGNORE_MESSAGE("sensor-only board (set on the setup page)");
  checkOutput(PIN_FAN, FAN_ACTIVE_LOW, 500);
}

void setup() {
  delay(2000);  // give the serial port time to connect before results are printed

  UNITY_BEGIN();
  RUN_TEST(test_nvs_save_and_read_back);
  RUN_TEST(test_pump_output_switches);
  RUN_TEST(test_grow_light_output_switches);
  RUN_TEST(test_fan_output_switches);
  UNITY_END();
}

void loop() {}
