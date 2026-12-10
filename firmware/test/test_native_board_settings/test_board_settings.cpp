/*
  Native unit tests for src/board_settings.cpp (answers from the Wi-Fi setup page, saved in flash).

  Runs on your computer, no ESP32 needed:   pio test -e native
*/
#include <Arduino.h>
#include <Preferences.h>
#include <unity.h>

#include "board_settings.h"
#include "config.h"

void setUp() { fake::clearNvs(); }
void tearDown() {}

void test_blank_board_uses_defaults() {
  boardSettings::load();

  TEST_ASSERT_FALSE(boardSettings::hasActuators());  // new boards count as sensors only
  TEST_ASSERT_EQUAL_STRING(TZ_INFO, boardSettings::timeZone());
  TEST_ASSERT_EQUAL(SOIL_RAW_DRY, boardSettings::soilDry());
  TEST_ASSERT_EQUAL(SOIL_RAW_WET, boardSettings::soilWet());
}

void test_load_reads_values_saved_in_flash() {
  Preferences flash;
  flash.begin("board", false);
  flash.putBool("actuators", true);
  flash.putString("tz", "PST8PDT,M3.2.0,M11.1.0");
  flash.putInt("soil_dry", 2800);
  flash.putInt("soil_wet", 1200);

  boardSettings::load();

  TEST_ASSERT_TRUE(boardSettings::hasActuators());
  TEST_ASSERT_EQUAL_STRING("PST8PDT,M3.2.0,M11.1.0", boardSettings::timeZone());
  TEST_ASSERT_EQUAL(2800, boardSettings::soilDry());
  TEST_ASSERT_EQUAL(1200, boardSettings::soilWet());
}

void test_setters_save_to_flash_and_survive_reboot() {
  boardSettings::load();
  boardSettings::setHasActuators(true);
  boardSettings::setTimeZone("EST5EDT,M3.2.0,M11.1.0");
  boardSettings::setSoilCalibration(2500, 1100);

  TEST_ASSERT_TRUE(fake::nvsHas("board/actuators"));
  TEST_ASSERT_TRUE(fake::nvsHas("board/tz"));
  TEST_ASSERT_TRUE(fake::nvsHas("board/soil_dry"));
  TEST_ASSERT_TRUE(fake::nvsHas("board/soil_wet"));

  boardSettings::load();  // reboot

  TEST_ASSERT_TRUE(boardSettings::hasActuators());
  TEST_ASSERT_EQUAL_STRING("EST5EDT,M3.2.0,M11.1.0", boardSettings::timeZone());
  TEST_ASSERT_EQUAL(2500, boardSettings::soilDry());
  TEST_ASSERT_EQUAL(1100, boardSettings::soilWet());
}

void test_erased_flash_falls_back_to_defaults() {
  boardSettings::setHasActuators(true);
  boardSettings::setSoilCalibration(2500, 1100);

  fake::clearNvs();  // flash erased (e.g. "Erase Flash" in PlatformIO)
  boardSettings::load();

  TEST_ASSERT_FALSE(boardSettings::hasActuators());
  TEST_ASSERT_EQUAL(SOIL_RAW_DRY, boardSettings::soilDry());
  TEST_ASSERT_EQUAL(SOIL_RAW_WET, boardSettings::soilWet());
}

int main(int, char**) {
  UNITY_BEGIN();
  RUN_TEST(test_blank_board_uses_defaults);
  RUN_TEST(test_load_reads_values_saved_in_flash);
  RUN_TEST(test_setters_save_to_flash_and_survive_reboot);
  RUN_TEST(test_erased_flash_falls_back_to_defaults);
  return UNITY_END();
}
