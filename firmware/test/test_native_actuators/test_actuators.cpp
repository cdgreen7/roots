/*
  Native unit tests for src/actuators.cpp (water pump, grow light, fan).

  Runs on your computer, no ESP32 needed:   pio test -e native
  The Arduino core and NVS flash are replaced by test/native_stubs, so time, GPIO levels and
  saved settings are all under the test's control.
*/
#include <Arduino.h>  // the native stub; must come first so time() is redirected

#include <ArduinoJson.h>
#include <Preferences.h>  // the native stub; gives access to the fake flash (fake::nvs)
#include <unity.h>

#include <string>
#include <vector>

#include "actuators.h"
#include "board_settings.h"
#include "config.h"

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

static const time_t BASE_TIME = 1704067200;  // 2024-01-01 00:00:00 UTC, after the firmware's "clock synced" cutoff

struct Published {
  std::string subtopic;
  std::string payload;
  bool retained;
};
static std::vector<Published> published;

static bool capturePublish(const char* subtopic, const char* payload, bool retained) {
  published.push_back({subtopic, payload, retained});
  return true;
}

// Sends a JSON command to the actuator module, as if it arrived on roots/<id>/cmd.
static bool send(const char* json) {
  JsonDocument doc;
  DeserializationError err = deserializeJson(doc, json);
  TEST_ASSERT_FALSE_MESSAGE(err, "test command is not valid JSON");
  return actuators::handleCommand(doc);
}

// Returns the most recent payload published to the given subtopic ("actuators" or "rules").
static JsonDocument lastPublished(const char* subtopic) {
  for (auto it = published.rbegin(); it != published.rend(); ++it) {
    if (it->subtopic == subtopic) {
      JsonDocument doc;
      deserializeJson(doc, it->payload);
      return doc;
    }
  }
  TEST_FAIL_MESSAGE("nothing was published to that subtopic");
  return JsonDocument();
}

static Readings reading(float soilPct, int soilRaw = 2000, float tempC = 22.0f, float humidity = 50.0f,
                        bool climateOk = true) {
  Readings r{};
  r.climateOk = climateOk;
  r.tempC = tempC;
  r.humidity = humidity;
  r.soilRaw = soilRaw;
  r.soilPct = soilPct;
  r.lightOk = true;
  r.lux = 500.0f;
  return r;
}

// Moves the clock forward and runs the firmware's loop()-time housekeeping once.
static void advance(uint32_t ms) {
  fake::nowMs += ms;
  actuators::tick();
}

static void setHour(int hour) { fake::wallTime = BASE_TIME + hour * 3600 + 60; }

static bool pinOn(uint8_t pin, bool activeLow) { return fake::pinLevel[pin] == (activeLow ? LOW : HIGH); }
static bool pumpOn() { return pinOn(PIN_PUMP, PUMP_ACTIVE_LOW); }
static bool lightOn() { return pinOn(PIN_LIGHT, LIGHT_ACTIVE_LOW); }
static bool fanOn() { return pinOn(PIN_FAN, FAN_ACTIVE_LOW); }

static const char* DEFAULT_RULES =
    R"({"cmd":"rules","water_pump_auto":false,"grow_light_auto":false,"fan_auto":false,)"
    R"("soil_min":30,"soil_target":45,"pulse_s":5,"soak_s":300,"max_pulses":6,)"
    R"("temp_max":28,"humidity_max":75,"light_on_hour":7,"light_on_hours":14})";

// Auto watering with short timings so tests stay readable: 5 s pulses, 10 s soak.
static const char* AUTO_PUMP_RULES =
    R"({"cmd":"rules","water_pump_auto":true,"soil_min":30,"soil_target":45,"pulse_s":5,"soak_s":10,"max_pulses":6})";

// Drives auto watering until the pump faults (one pulse allowed, soil never gets wetter).
static void causePumpFault() {
  send(R"({"cmd":"rules","water_pump_auto":true,"soil_min":30,"soil_target":45,"pulse_s":5,"soak_s":10,"max_pulses":1})");
  actuators::update(reading(20));
  advance(5000);
  fake::nowMs += 10000;
  actuators::update(reading(20));
}

// The actuator module keeps its state in static variables, so every test starts by putting it back
// to a known state: blank flash, actuator board, default rules, everything off and in auto.
void setUp() {
  fake::nowMs += 10000000;  // keep time moving forward between tests
  setHour(12);
  setenv("TZ", "UTC0", 1);
  tzset();
  fake::clearNvs();
  fake::resetPins();

  boardSettings::setHasActuators(true);
  actuators::begin(capturePublish);

  send(DEFAULT_RULES);
  send(R"({"cmd":"actuator","target":"water_pump","state":"off"})");
  send(R"({"cmd":"actuator","target":"grow_light","state":"off"})");
  send(R"({"cmd":"actuator","target":"fan","state":"off"})");
  send(R"({"cmd":"actuator","target":"water_pump","state":"auto"})");
  send(R"({"cmd":"actuator","target":"grow_light","state":"auto"})");
  send(R"({"cmd":"actuator","target":"fan","state":"auto"})");
  send(R"({"cmd":"pump_reset"})");
  actuators::update(reading(60));
  published.clear();
}

void tearDown() {}

// ---------------------------------------------------------------------------
// Startup and board type
// ---------------------------------------------------------------------------

void test_begin_drives_all_outputs_off() {
  TEST_ASSERT_EQUAL(OUTPUT, fake::pinModes[PIN_PUMP]);
  TEST_ASSERT_EQUAL(OUTPUT, fake::pinModes[PIN_LIGHT]);
  TEST_ASSERT_EQUAL(OUTPUT, fake::pinModes[PIN_FAN]);
  TEST_ASSERT_FALSE(pumpOn());
  TEST_ASSERT_FALSE(lightOn());
  TEST_ASSERT_FALSE(fanOn());
}

void test_sensor_only_board_ignores_actuator_commands() {
  boardSettings::setHasActuators(false);
  actuators::begin(capturePublish);

  TEST_ASSERT_FALSE(send(R"({"cmd":"actuator","target":"water_pump","state":"on"})"));
  actuators::update(reading(5));
  actuators::publishAll();

  TEST_ASSERT_FALSE(actuators::pumpRunning());
  TEST_ASSERT_FALSE(pumpOn());
  TEST_ASSERT_EQUAL(0, published.size());
}

void test_non_actuator_command_is_left_for_main() {
  TEST_ASSERT_FALSE(send(R"({"cmd":"calibrate","point":"dry"})"));
}

// ---------------------------------------------------------------------------
// Manual control from the app
// ---------------------------------------------------------------------------

void test_state_is_published_retained_with_every_actuator() {
  send(R"({"cmd":"actuator","target":"fan","state":"on"})");

  TEST_ASSERT_FALSE(published.empty());
  TEST_ASSERT_EQUAL_STRING("actuators", published.back().subtopic.c_str());
  TEST_ASSERT_TRUE(published.back().retained);

  JsonDocument s = lastPublished("actuators");
  TEST_ASSERT_TRUE(s["fan"]["on"].as<bool>());
  TEST_ASSERT_EQUAL_STRING("manual", s["fan"]["mode"].as<const char*>());
  TEST_ASSERT_FALSE(s["water_pump"]["on"].as<bool>());
  TEST_ASSERT_FALSE(s["grow_light"]["on"].as<bool>());
  TEST_ASSERT_FALSE(s["pump_fault"].as<bool>());
  TEST_ASSERT_TRUE(s["time_synced"].as<bool>());
}

void test_manual_pump_without_duration_runs_default_time() {
  send(R"({"cmd":"actuator","target":"water_pump","state":"on"})");
  TEST_ASSERT_TRUE(actuators::pumpRunning());
  TEST_ASSERT_TRUE(pumpOn());

  advance(PUMP_DEFAULT_S * 1000UL - 1);
  TEST_ASSERT_TRUE(pumpOn());

  advance(1);
  TEST_ASSERT_FALSE(pumpOn());
  TEST_ASSERT_FALSE(actuators::pumpRunning());
}

void test_manual_pump_is_capped_at_max_on_time() {
  send(R"({"cmd":"actuator","target":"water_pump","state":"on","duration_s":120})");

  advance(PUMP_MAX_ON_S * 1000UL - 1);
  TEST_ASSERT_TRUE(pumpOn());

  advance(1);
  TEST_ASSERT_FALSE(pumpOn());
}

void test_timed_override_expires() {
  send(R"({"cmd":"actuator","target":"fan","state":"on","duration_s":60})");

  advance(59999);
  TEST_ASSERT_TRUE(fanOn());

  advance(1);
  TEST_ASSERT_FALSE(fanOn());
}

void test_untimed_override_stays_until_changed() {
  send(R"({"cmd":"actuator","target":"grow_light","state":"on"})");
  advance(24UL * 3600UL * 1000UL);
  TEST_ASSERT_TRUE(lightOn());
}

void test_override_survives_millis_rollover() {
  fake::nowMs = 0xFFFFFFFFu - 4000;  // millis() wraps to 0 four seconds from now
  send(R"({"cmd":"actuator","target":"fan","state":"on","duration_s":10})");

  advance(9999);
  TEST_ASSERT_TRUE(fanOn());

  advance(1);
  TEST_ASSERT_FALSE(fanOn());
}

void test_toggle_and_short_aliases() {
  send(R"({"cmd":"actuator","target":"light","state":"toggle"})");
  TEST_ASSERT_TRUE(lightOn());
  send(R"({"cmd":"actuator","target":"light","state":"toggle"})");
  TEST_ASSERT_FALSE(lightOn());

  send(R"({"cmd":"actuator","target":"pump","state":"on","duration_s":3})");
  TEST_ASSERT_TRUE(pumpOn());
}

void test_unknown_target_or_state_changes_nothing() {
  TEST_ASSERT_TRUE(send(R"({"cmd":"actuator","target":"heater","state":"on"})"));
  TEST_ASSERT_TRUE(send(R"({"cmd":"actuator","target":"fan","state":"blink"})"));

  TEST_ASSERT_FALSE(pumpOn());
  TEST_ASSERT_FALSE(lightOn());
  TEST_ASSERT_FALSE(fanOn());
  TEST_ASSERT_EQUAL(0, published.size());
}

void test_auto_command_stops_manual_pump() {
  send(R"({"cmd":"actuator","target":"water_pump","state":"on","duration_s":30})");
  TEST_ASSERT_TRUE(pumpOn());

  send(R"({"cmd":"actuator","target":"water_pump","state":"auto"})");
  TEST_ASSERT_FALSE(pumpOn());
}

// ---------------------------------------------------------------------------
// Automatic watering
// ---------------------------------------------------------------------------

void test_auto_pump_waters_in_pulses_until_target() {
  send(AUTO_PUMP_RULES);

  actuators::update(reading(20));  // dry: first pulse starts straight away
  TEST_ASSERT_TRUE(pumpOn());

  advance(5000);  // pulse_s
  TEST_ASSERT_FALSE(pumpOn());

  fake::nowMs += 9999;  // still soaking
  actuators::update(reading(25));
  TEST_ASSERT_FALSE(pumpOn());

  fake::nowMs += 1;  // soak_s reached, still below target: second pulse
  actuators::update(reading(25));
  TEST_ASSERT_TRUE(pumpOn());

  advance(5000);
  fake::nowMs += 10000;
  actuators::update(reading(50));  // reached soil_target: done
  TEST_ASSERT_FALSE(pumpOn());

  fake::nowMs += 60000;
  actuators::update(reading(50));
  TEST_ASSERT_FALSE(pumpOn());
}

void test_auto_pump_does_nothing_when_soil_is_wet_enough() {
  send(AUTO_PUMP_RULES);
  actuators::update(reading(35));  // above soil_min
  TEST_ASSERT_FALSE(pumpOn());
}

void test_auto_pump_never_waters_on_bad_sensor_reading() {
  send(AUTO_PUMP_RULES);

  actuators::update(reading(0, SOIL_RAW_MIN_VALID - 1));  // shorted / disconnected
  TEST_ASSERT_FALSE(pumpOn());
  actuators::update(reading(0, SOIL_RAW_MAX_VALID + 1));
  TEST_ASSERT_FALSE(pumpOn());

  actuators::update(reading(20));  // good reading: starts a pulse
  TEST_ASSERT_TRUE(pumpOn());
  actuators::update(reading(20, SOIL_RAW_MAX_VALID + 1));  // sensor fails mid-pulse: stop now
  TEST_ASSERT_FALSE(pumpOn());
}

void test_pump_fault_after_max_pulses_disables_auto_watering() {
  causePumpFault();
  TEST_ASSERT_FALSE(pumpOn());

  JsonDocument s = lastPublished("actuators");
  TEST_ASSERT_TRUE(s["pump_fault"].as<bool>());
  TEST_ASSERT_EQUAL_STRING("manual", s["water_pump"]["mode"].as<const char*>());

  fake::nowMs += 60000;
  actuators::update(reading(20));
  TEST_ASSERT_FALSE(pumpOn());
}

void test_pump_reset_clears_fault_and_resumes_watering() {
  causePumpFault();

  send(R"({"cmd":"pump_reset"})");
  TEST_ASSERT_FALSE(lastPublished("actuators")["pump_fault"].as<bool>());

  actuators::update(reading(20));
  TEST_ASSERT_TRUE(pumpOn());
}

void test_pump_fault_survives_reboot() {
  causePumpFault();

  actuators::begin(capturePublish);  // reboot: flash (fake::nvs) is kept
  actuators::publishAll();
  TEST_ASSERT_TRUE(lastPublished("actuators")["pump_fault"].as<bool>());

  actuators::update(reading(20));
  TEST_ASSERT_FALSE(pumpOn());
}

// ---------------------------------------------------------------------------
// Fan
// ---------------------------------------------------------------------------

void test_fan_temperature_hysteresis() {
  send(R"({"cmd":"rules","fan_auto":true,"temp_max":28})");

  actuators::update(reading(60, 2000, 28.5f));
  TEST_ASSERT_TRUE(fanOn());
  actuators::update(reading(60, 2000, 27.5f));  // inside the 1 C band: stays on
  TEST_ASSERT_TRUE(fanOn());
  actuators::update(reading(60, 2000, 26.9f));
  TEST_ASSERT_FALSE(fanOn());
  actuators::update(reading(60, 2000, 28.0f));  // must go above temp_max to start
  TEST_ASSERT_FALSE(fanOn());
}

void test_fan_humidity_hysteresis() {
  send(R"({"cmd":"rules","fan_auto":true,"humidity_max":75})");

  actuators::update(reading(60, 2000, 22, 76));
  TEST_ASSERT_TRUE(fanOn());
  actuators::update(reading(60, 2000, 22, 71));  // inside the 5 % band
  TEST_ASSERT_TRUE(fanOn());
  actuators::update(reading(60, 2000, 22, 69));
  TEST_ASSERT_FALSE(fanOn());
}

void test_fan_holds_state_when_climate_sensor_fails() {
  send(R"({"cmd":"rules","fan_auto":true,"temp_max":28})");
  actuators::update(reading(60, 2000, 30));
  TEST_ASSERT_TRUE(fanOn());

  actuators::update(reading(60, 2000, 10, 50, false));  // AHT20 read failed
  TEST_ASSERT_TRUE(fanOn());
}

// ---------------------------------------------------------------------------
// Grow light schedule
// ---------------------------------------------------------------------------

static void expectLightAt(int hour, bool on) {
  setHour(hour);
  actuators::update(reading(60));
  char msg[32];
  snprintf(msg, sizeof(msg), "hour %d", hour);
  TEST_ASSERT_EQUAL_MESSAGE(on, lightOn(), msg);
}

void test_light_schedule_daytime() {
  send(R"({"cmd":"rules","grow_light_auto":true,"light_on_hour":7,"light_on_hours":14})");
  expectLightAt(6, false);
  expectLightAt(7, true);
  expectLightAt(20, true);
  expectLightAt(21, false);
}

void test_light_schedule_wraps_past_midnight() {
  send(R"({"cmd":"rules","grow_light_auto":true,"light_on_hour":20,"light_on_hours":8})");
  expectLightAt(19, false);
  expectLightAt(20, true);
  expectLightAt(23, true);
  expectLightAt(0, true);
  expectLightAt(3, true);
  expectLightAt(4, false);
}

void test_light_schedule_always_and_never() {
  send(R"({"cmd":"rules","grow_light_auto":true,"light_on_hours":24})");
  expectLightAt(2, true);
  expectLightAt(14, true);

  send(R"({"cmd":"rules","light_on_hours":0})");
  expectLightAt(2, false);
  expectLightAt(14, false);
}

void test_light_schedule_waits_for_clock_sync() {
  fake::wallTime = 1000;  // 1970: NTP hasn't set the clock yet
  send(R"({"cmd":"rules","grow_light_auto":true,"light_on_hours":24})");
  actuators::update(reading(60));
  TEST_ASSERT_FALSE(lightOn());
  TEST_ASSERT_FALSE(lastPublished("actuators")["time_synced"].as<bool>());

  setHour(12);  // clock synced
  actuators::update(reading(60));
  TEST_ASSERT_TRUE(lightOn());
}

void test_light_schedule_checked_without_sensor_reads() {
  send(R"({"cmd":"rules","grow_light_auto":true,"light_on_hour":7,"light_on_hours":14})");
  expectLightAt(6, false);

  setHour(7);
  advance(30000);  // tick() re-checks the schedule every 30 s on its own
  TEST_ASSERT_TRUE(lightOn());
}

// ---------------------------------------------------------------------------
// Rules from the app
// ---------------------------------------------------------------------------

void test_rules_are_clamped_to_safe_ranges() {
  send(R"({"cmd":"rules","pulse_s":999,"soak_s":1,"max_pulses":0,"temp_max":100,)"
       R"("soil_min":-5,"light_on_hour":30,"light_on_hours":99})");

  TEST_ASSERT_TRUE(published.size() > 0);
  JsonDocument r = lastPublished("rules");
  TEST_ASSERT_EQUAL(PUMP_MAX_ON_S, r["pulse_s"].as<int>());
  TEST_ASSERT_EQUAL(10, r["soak_s"].as<int>());
  TEST_ASSERT_EQUAL(1, r["max_pulses"].as<int>());
  TEST_ASSERT_EQUAL_FLOAT(60.0f, r["temp_max"].as<float>());
  TEST_ASSERT_EQUAL_FLOAT(0.0f, r["soil_min"].as<float>());
  TEST_ASSERT_EQUAL(23, r["light_on_hour"].as<int>());
  TEST_ASSERT_EQUAL(24, r["light_on_hours"].as<int>());
}

void test_soil_target_is_kept_above_soil_min() {
  send(R"({"cmd":"rules","soil_min":50,"soil_target":40})");
  TEST_ASSERT_EQUAL_FLOAT(60.0f, lastPublished("rules")["soil_target"].as<float>());

  send(R"({"cmd":"rules","soil_min":95,"soil_target":90})");
  TEST_ASSERT_EQUAL_FLOAT(100.0f, lastPublished("rules")["soil_target"].as<float>());
}

void test_partial_rules_update_keeps_other_values() {
  send(R"({"cmd":"rules","temp_max":30})");
  JsonDocument r = lastPublished("rules");
  TEST_ASSERT_EQUAL_FLOAT(30.0f, r["temp_max"].as<float>());
  TEST_ASSERT_EQUAL_FLOAT(30.0f, r["soil_min"].as<float>());
  TEST_ASSERT_EQUAL(14, r["light_on_hours"].as<int>());
}

void test_rules_are_loaded_from_flash_after_reboot() {
  send(R"({"cmd":"rules","soil_min":33})");
  TEST_ASSERT_TRUE(fake::nvsHas("roots/rules"));
  std::vector<uint8_t> savedAt33 = fake::nvs["roots/rules"];

  send(R"({"cmd":"rules","soil_min":40})");  // change the live rules...
  fake::nvs["roots/rules"] = savedAt33;         // ...but flash holds the soil_min 33 version

  actuators::begin(capturePublish);  // reboot
  actuators::publishAll();
  TEST_ASSERT_EQUAL_FLOAT(33.0f, lastPublished("rules")["soil_min"].as<float>());
}

void test_actuators_command_republishes_state_and_rules() {
  send(R"({"cmd":"actuators"})");
  bool sawState = false, sawRules = false;
  for (auto& p : published) {
    if (p.subtopic == "actuators") sawState = true;
    if (p.subtopic == "rules") sawRules = p.retained;
  }
  TEST_ASSERT_TRUE(sawState);
  TEST_ASSERT_TRUE(sawRules);
}

// ---------------------------------------------------------------------------

int main(int, char**) {
  UNITY_BEGIN();

  RUN_TEST(test_begin_drives_all_outputs_off);
  RUN_TEST(test_sensor_only_board_ignores_actuator_commands);
  RUN_TEST(test_non_actuator_command_is_left_for_main);

  RUN_TEST(test_state_is_published_retained_with_every_actuator);
  RUN_TEST(test_manual_pump_without_duration_runs_default_time);
  RUN_TEST(test_manual_pump_is_capped_at_max_on_time);
  RUN_TEST(test_timed_override_expires);
  RUN_TEST(test_untimed_override_stays_until_changed);
  RUN_TEST(test_override_survives_millis_rollover);
  RUN_TEST(test_toggle_and_short_aliases);
  RUN_TEST(test_unknown_target_or_state_changes_nothing);
  RUN_TEST(test_auto_command_stops_manual_pump);

  RUN_TEST(test_auto_pump_waters_in_pulses_until_target);
  RUN_TEST(test_auto_pump_does_nothing_when_soil_is_wet_enough);
  RUN_TEST(test_auto_pump_never_waters_on_bad_sensor_reading);
  RUN_TEST(test_pump_fault_after_max_pulses_disables_auto_watering);
  RUN_TEST(test_pump_reset_clears_fault_and_resumes_watering);
  RUN_TEST(test_pump_fault_survives_reboot);

  RUN_TEST(test_fan_temperature_hysteresis);
  RUN_TEST(test_fan_humidity_hysteresis);
  RUN_TEST(test_fan_holds_state_when_climate_sensor_fails);

  RUN_TEST(test_light_schedule_daytime);
  RUN_TEST(test_light_schedule_wraps_past_midnight);
  RUN_TEST(test_light_schedule_always_and_never);
  RUN_TEST(test_light_schedule_waits_for_clock_sync);
  RUN_TEST(test_light_schedule_checked_without_sensor_reads);

  RUN_TEST(test_rules_are_clamped_to_safe_ranges);
  RUN_TEST(test_soil_target_is_kept_above_soil_min);
  RUN_TEST(test_partial_rules_update_keeps_other_values);
  RUN_TEST(test_rules_are_loaded_from_flash_after_reboot);
  RUN_TEST(test_actuators_command_republishes_state_and_rules);

  return UNITY_END();
}
