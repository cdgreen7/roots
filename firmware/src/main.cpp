/*
  Roots Firmware.
  This firmware is designed for an ESP32-based sensor board.
  It reads temperature, humidity, soil moisture, and light level.
  It connects to a Wi-Fi network and publishes sensor readings to an MQTT broker in JSON format. 
  It also listens for commands via MQTT to trigger readings or change the data send interval.


  Note: Debug statements are printed to the Serial console for monitoring and troubleshooting, these get dropped if no Serial monitor is connected.
*/
#include <Arduino.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <WiFiManager.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <Wire.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_AHTX0.h>
#include <Adafruit_TSL2591.h>
#include "config.h"
#include "ca_cert.h"
#include "readings.h"
#include "actuators.h"
#include "board_settings.h"

/*
  Globals
*/
WiFiClientSecure net;   // TLS connection to the broker
PubSubClient mqtt(net);
Adafruit_AHTX0 aht;
bool ahtFound = false;
Adafruit_TSL2591 tsl(2591);
bool tslFound = false;

String deviceId;
String topicSensorData, topicStatus, topicCmd;

uint32_t dataSendIntervalMS = SENSOR_DATA_SEND_INTERVAL;
uint32_t lastSend = 0;
uint32_t lastMqttAttempt = 0;
uint32_t lastControl = 0;


/*
  readAnalogAvg reads the given pin multiple times and returns the average. 
  Helpful for smoothing out noise in the readings.
*/
static int readAnalogAvg(uint8_t pin, uint8_t samples = 16) {
  uint32_t sum = 0;
  for (uint8_t i = 0; i < samples; i++) {
    sum += analogRead(pin);
    delay(2);
  }
  return sum / samples;
}


/*
  toPercent converts a raw sensor reading to a percentage based on the given calibration values.
  Helpful for analog sensors like soil moisture, which have different ranges depending on the sensor and environment.
  Works whether raw0 is above or below raw100 (the soil sensor reads lower when wet).
*/
static float toPercent(int raw, int raw0, int raw100) {
  float pct = (float)(raw - raw0) * 100.0f / (float)(raw100 - raw0);
  return constrain(pct, 0.0f, 100.0f);
}


/*
  readLux reads the TSL2591 and returns lux, or NAN on failure.
  Starts at medium gain; if the sensor saturates (bright sun), retries at low gain.
*/
static float readLux() {
  // If the TSL2591 light sensor is not found, return NAN to indicate failure.
  if (!tslFound) return NAN;

  // Start with medium gain; if the sensor saturates (bright sun), retry at low gain.
  tsl.setGain(TSL2591_GAIN_MED); 

  // Returns a 32-bit value with IR in the upper 16 bits and full spectrum in the lower 16 bits.
  uint32_t lum = tsl.getFullLuminosity(); 
  // Extract the IR and full spectrum values from the 32-bit luminosity value.
  uint16_t ir = lum >> 16, full = lum & 0xFFFF; 
  // Calculate lux from the full spectrum and IR values.
  float lux = tsl.calculateLux(full, ir); 

  if (lux < 0) {  // saturated
    tsl.setGain(TSL2591_GAIN_LOW);
    lum = tsl.getFullLuminosity();
    ir = lum >> 16; full = lum & 0xFFFF;
    lux = tsl.calculateLux(full, ir);
  }
  return (lux < 0) ? NAN : lux;
}


/*
  readClimate reads temperature and humidity from the AHT20 into the given Readings.
  Sets climateOk to false (and both values to NAN) if the sensor isn't found or the read fails.
*/
static void readClimate(Readings& read) {
  sensors_event_t humidity, temperature;
  read.climateOk = ahtFound && aht.getEvent(&humidity, &temperature);
  read.tempC     = read.climateOk ? temperature.temperature : NAN;
  read.humidity  = read.climateOk ? humidity.relative_humidity : NAN;
}


/*
  readSensors reads all the sensors and returns a Readings struct with the latest values.
*/
Readings readSensors() {
  Readings read;
  readClimate(read);

  read.soilRaw  = readAnalogAvg(PIN_SOIL);
    read.soilPct  = toPercent(read.soilRaw, boardSettings::soilDry(), boardSettings::soilWet());

  read.lux     = readLux();
  read.lightOk = !isnan(read.lux);
  return read;
}


/*
  sendData reads the sensors, serializes the readings to JSON, and publishes them to the MQTT broker.
  calls readSensors() to get the latest readings, then constructs a JSON document with the device ID, uptime, and sensor values.
  If the AHT20 read fails, it sets the temperature and humidity fields to null in the JSON document, which the backend can interpret as a failed reading.
*/
void sendData() {
  Readings read = readSensors();

  JsonDocument sensorData;
  // Add the device ID and uptime in seconds to the JSON document.
  sensorData["device_id"] = deviceId;
  sensorData["uptime_s"]  = millis() / 1000;
  // Add the sensor readings to the JSON document. If the AHT20 read failed, set the temperature and humidity fields to null.
  if (read.climateOk) {
    sensorData["temp_c"]   = serialized(String(read.tempC, 1));
    sensorData["humidity"] = serialized(String(read.humidity, 1));
  } else {
    sensorData["temp_c"]   = nullptr;     
    sensorData["humidity"] = nullptr;
  }
  // Add the soil moisture to the JSON document, both as raw values and as percentages.
  sensorData["soil_pct"]  = serialized(String(read.soilPct, 1));
  sensorData["soil_raw"]  = read.soilRaw;
  // Add the light level to the JSON document. If the light sensor read failed, set the lux field to null.
  if (read.lightOk) {
    sensorData["light_lux"] = serialized(String(read.lux, 1));
  } else {
    sensorData["light_lux"] = nullptr;
  }
  sensorData["rssi"] = WiFi.RSSI();
  // Tells the backend whether this board drives actuators (chosen on the setup page), so the app only shows controls when it does.
  sensorData["has_actuators"] = boardSettings::hasActuators();
  // Serialize the JSON document to a buffer and publish it to the MQTT broker. Print the result to Serial for debugging.
  // At most, the buffer should be less than 210 bytes, but we use 256 to be safe. 
  char buf[256];
  size_t n = serializeJson(sensorData, buf, sizeof(buf));
  // If the serialized JSON somehow exceeds the buffer size, print an error and return without publishing.
  if (n >= sizeof(buf)) {
    Serial.println("[pub FAIL] payload truncated");
    return;
  }
  // Cast to uint8_t* so this hits the (payload, length, retained) overload; with a char* the
  // length silently becomes the "retained" flag and every reading gets retained on the broker.
  bool ok = mqtt.publish(topicSensorData.c_str(), (const uint8_t*)buf, n, false);
  Serial.printf("[pub %s] %s\n", ok ? "OK" : "FAIL", buf);
}


/*
  calibrateSoil saves the soil sensor's current raw reading as "dry" (0%) or "wet" (100%), or "reset" goes back
  to the defaults in config.h. Sent from the app's soil calibration buttons. Readings that look like a
  disconnected sensor, or a dry/wet pair too close together to give useful percentages, are not saved.
*/
static void calibrateSoil(const char* point) {
  if (strcmp(point, "reset") == 0) {
    boardSettings::setSoilCalibration(SOIL_RAW_DRY, SOIL_RAW_WET);
    Serial.println("[cal] soil calibration reset to defaults");
  } else {
    bool dry = strcmp(point, "dry") == 0;
    if (!dry && strcmp(point, "wet") != 0) {
      Serial.printf("[cal] unknown point: %s\n", point);
      return;
    }
    int raw = readAnalogAvg(PIN_SOIL, 64);  // more samples than usual for a steady reading
    if (raw < SOIL_RAW_MIN_VALID || raw > SOIL_RAW_MAX_VALID) {
      Serial.printf("[cal] raw %d looks wrong; is the soil sensor connected?\n", raw);
      return;
    }
    int newDry = dry ? raw : boardSettings::soilDry();
    int newWet = dry ? boardSettings::soilWet() : raw;
    if (abs(newDry - newWet) < SOIL_CAL_MIN_SPAN) {
      Serial.printf("[cal] dry %d and wet %d are too close together; not saved\n", newDry, newWet);
      return;
    }
    boardSettings::setSoilCalibration(newDry, newWet);
    Serial.printf("[cal] soil %s = %d (dry %d, wet %d)\n", point, raw, newDry, newWet);
  }
  sendData();          // publish a reading with the new calibration straight away
  lastSend = millis();
}


/*
  onMessage is the MQTT callback that gets called when a message is received on a subscribed topic.
  It deserializes the JSON payload and checks for a "cmd" field.
  "read":     sends the latest sensor readings immediately and restarts the send timer.
  "interval": sets the send interval to "seconds" (5-3600).
  "calibrate": saves the soil sensor's current reading as "dry" (0%) or "wet" (100%), or "reset" to defaults.
  Anything else is logged as unknown.
*/
void onMessage(char* topic, byte* payload, unsigned int len) {
  JsonDocument command;
  // Deserialize the JSON payload. If it fails, print an error and return.
  if (deserializeJson(command, payload, len)) {
    Serial.println("[cmd] bad JSON");
    return;
  }
  const char* cmd = command["cmd"] | "";
  // If the command is "read", send the latest sensor readings immediately and restart the send timer.
  if (strcmp(cmd, "read") == 0) {
    sendData();
    lastSend = millis(); 
  } else if (strcmp(cmd, "interval") == 0) {
    uint32_t s = command["seconds"] | 0;
    // If the command is "interval", set the send interval to "seconds" (5-3600). If out of range, print an error.
    if (s >= 5 && s <= 3600) {
      dataSendIntervalMS = s * 1000UL;
      Serial.printf("[cmd] interval = %lus\n", (unsigned long)s);
    } else {
      Serial.printf("[cmd] interval out of range (5-3600): %lu\n", (unsigned long)s);
    }
  } else if (strcmp(cmd, "calibrate") == 0) {
    calibrateSoil(command["point"] | "");
  } else if (!actuators::handleCommand(command)) {
    Serial.printf("[cmd] unknown: %s\n", cmd);
  }
}


/*
  Time zones offered on the setup page: the name shown, and the POSIX rule the clock uses
  (including the daylight saving dates).
*/
static const char* const TIME_ZONES[][2] = {
  {"Alaska",   "AKST9AKDT,M3.2.0,M11.1.0"},
  {"Hawaii",   "HST10"},
  {"Pacific",  "PST8PDT,M3.2.0,M11.1.0"},
  {"Mountain", "MST7MDT,M3.2.0,M11.1.0"},
  {"Arizona",  "MST7"},
  {"Central",  "CST6CDT,M3.2.0,M11.1.0"},
  {"Eastern",  "EST5EDT,M3.2.0,M11.1.0"},
};


/*
  timeZoneSelectHtml builds the time zone dropdown for the setup page, with the current zone selected.
  Choosing an option copies its value into the hidden "tz" field, which WiFiManager saves.
*/
static String timeZoneSelectHtml(const char* current) {
  String html = "<label for='tzsel'>Time zone (for the grow light schedule)</label>"
                "<select id='tzsel' onchange=\"document.getElementById('tz').value=this.value\">";
  for (auto& zone : TIME_ZONES) {
    html += "<option value='" + String(zone[1]) + "'";
    if (strcmp(zone[1], current) == 0) html += " selected";
    html += ">" + String(zone[0]) + "</option>";
  }
  return html + "</select>";
}


/*
  isKnownTimeZone returns true if tz is one of TIME_ZONES, so a bad value from the setup page is never saved.
*/
static bool isKnownTimeZone(const char* tz) {
  for (auto& zone : TIME_ZONES) {
    if (strcmp(zone[1], tz) == 0) return true;
  }
  return false;
}


/*
  connectWiFi joins the Wi-Fi network saved on the board. If there isn't one (a new board) or it can't be
  reached, the board opens its own Wi-Fi network named after its device ID (e.g. roots-a1b2c3) with a setup
  page where the user picks their network and enters the password. The answers are saved, so this only
  happens again if the network can't be reached at boot or the BOOT button is held.
  After SETUP_PORTAL_TIMEOUT_S the board carries on offline (outputs stay off, actuator rules resume)
  and keeps retrying the saved network in the background.
*/
void connectWiFi() {
  WiFiManager wm;
  wm.setConnectTimeout(WIFI_CONNECT_TIMEOUT / 1000);
  wm.setConfigPortalTimeout(SETUP_PORTAL_TIMEOUT_S);
  wm.setTitle("Roots setup");

  // Shown under the Wi-Fi fields, so the user can type it into the app's Add device screen.
  String idHtml = "<p>Device ID: <b>" + deviceId + "</b><br>Enter this in the Roots app's Add device screen.</p>";
  WiFiManagerParameter idText(idHtml.c_str());
  wm.addParameter(&idText);

  // Board type question. Checked = sensors + water pump, grow light and fan; unchecked = sensors only.
  WiFiManagerParameter actuatorsBox("actuators", "This board has a water pump, grow light and fan", "T", 2,
      boardSettings::hasActuators() ? "type=\"checkbox\" checked" : "type=\"checkbox\"", WFM_LABEL_AFTER);
  wm.addParameter(&actuatorsBox);

  // Time zone dropdown. The hidden field holds the value the dropdown picks, because WiFiManager only saves inputs.
  WiFiManagerParameter tzField("tz", "", boardSettings::timeZone(), 40, "type=\"hidden\"");
  wm.addParameter(&tzField);
  String tzHtml = timeZoneSelectHtml(boardSettings::timeZone());
  WiFiManagerParameter tzSelect(tzHtml.c_str());
  wm.addParameter(&tzSelect);

  // Runs when the setup page is saved. A different board type takes effect after a restart,
  // because the actuators were already set up for the old one. The time zone applies straight away.
  bool typeChanged = false;
  wm.setSaveParamsCallback([&]() {
    bool hasActuators = strcmp(actuatorsBox.getValue(), "T") == 0;  // an unchecked box sends nothing
    typeChanged = hasActuators != boardSettings::hasActuators();
    boardSettings::setHasActuators(hasActuators);
    if (isKnownTimeZone(tzField.getValue())) boardSettings::setTimeZone(tzField.getValue());
  });

  Serial.println("Wi-Fi connecting (setup network opens if the saved network can't be reached)");
  if (wm.autoConnect(deviceId.c_str())) {
    Serial.printf("Wi-Fi OK, IP %s\n", WiFi.localIP().toString().c_str());
  } else {
    Serial.println("Wi-Fi not connected; running offline and retrying in the background");
  }
  WiFi.setAutoReconnect(true);

  if (typeChanged) {
    Serial.println("Board type changed on the setup page; restarting");
    delay(200);
    ESP.restart();
  }
}


/*
  connectMqtt connects to the MQTT broker using the credentials in secrets.h.
  Sets a Last Will so the broker publishes a retained "offline" status if the board drops off.
  On success, publishes a retained "online" status and subscribes to the command topic.
  On failure, prints the error code to Serial. loop() retries every MQTT_RETRY_INTERVAL.
*/
bool connectMqtt() {
  const char* user = strlen(MQTT_USER) ? MQTT_USER : nullptr;
  const char* pass = strlen(MQTT_PASS) ? MQTT_PASS : nullptr;

  // Last Will: broker publishes "offline" (retained) if the board drops off.
  bool ok = mqtt.connect(deviceId.c_str(), user, pass, topicStatus.c_str(), 1, true, "offline");

  // If the connection is successful, publish "online" and subscribe to the command topic. Otherwise, print an error message.
  if (ok) {
    mqtt.publish(topicStatus.c_str(), "online", true);
    mqtt.subscribe(topicCmd.c_str(), 1);
    Serial.println("MQTT connected");
    actuators::publishAll();
  } else {
    Serial.printf("MQTT failed, rc=%d\n", mqtt.state());
  }
  return ok;
}


/*
  setupSensors initializes the ADC, then the AHT20 temperature/humidity sensor and the TSL2591 light sensor on the shared I2C bus.
*/
void setupSensors() {
  analogReadResolution(12);         // 0-4095
  analogSetAttenuation(ADC_11db);   // full 0-3.3 V range

  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
  ahtFound = aht.begin(&Wire);
  Serial.println(ahtFound ? "AHT20 found" : "AHT20 NOT found! Check SDA/SCL wiring");

  tslFound = tsl.begin();
  if (tslFound) {
    tsl.setTiming(TSL2591_INTEGRATIONTIME_100MS);
    Serial.println("TSL2591 found");
  } else {
    Serial.println("TSL2591 NOT found! Check SDA/SCL wiring");
  }
}


/*
  setupDeviceId builds a unique device ID from the MAC address and the MQTT topic strings.
  Must run after WiFi.mode() (so the Wi-Fi hardware can report its MAC) and before connectWiFi(),
  which names the setup network after the device ID.
*/
void setupDeviceId() {
  uint8_t mac[6];
  WiFi.macAddress(mac);
  char id[20];
  snprintf(id, sizeof(id), "roots-%02x%02x%02x", mac[3], mac[4], mac[5]);
  deviceId = id;

  String base     = String(TOPIC_ROOT) + "/" + deviceId;
  topicSensorData = base + "/sensordata";
  topicStatus     = base + "/status";
  topicCmd        = base + "/cmd";
  Serial.printf("Device ID: %s\n", deviceId.c_str());
}


/*
  mqttPublish publishes to roots/<deviceId>/<subtopic>. Passed to the actuator module.
*/
bool mqttPublish(const char* subtopic, const char* payload, bool retained) {
  if (!mqtt.connected()) return false;
  String topic = String(TOPIC_ROOT) + "/" + deviceId + "/" + subtopic;
  return mqtt.publish(topic.c_str(), payload, retained);
}


/*
  setupMqtt configures the MQTT client. The actual connection happens in loop().
*/
void setupMqtt() {
  net.setCACert(ROOT_CA);   // only trust a broker certificate signed by Let's Encrypt
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setCallback(onMessage);
  mqtt.setBufferSize(512);
  mqtt.setKeepAlive(30);
  mqtt.setSocketTimeout(5);  // seconds; bounds how long a stalled connect/read can block loop()
}


/*
  checkSetupButton forgets the saved Wi-Fi and restarts into setup mode when the BOOT button is held
  for SETUP_HOLD_MS, so the setup page opens again (to change network, board type or time zone).
  Restarting also switches every output off.
*/
void checkSetupButton() {
  static uint32_t pressedSince = 0;
  if (digitalRead(PIN_SETUP_BUTTON) == LOW) {
    if (pressedSince == 0) pressedSince = millis();
    if (millis() - pressedSince >= SETUP_HOLD_MS) {
      Serial.println("Setup button held: forgetting Wi-Fi and restarting into setup");
      WiFiManager wm;
      wm.resetSettings();
      delay(200);
      ESP.restart();
    }
  } else {
    pressedSince = 0;
  }
}


/*
  setup runs once at boot, initializing Serial, sensors, Wi-Fi, device ID, and MQTT.
*/
void setup() {
  Serial.begin(115200);
  boardSettings::load();            // before actuators::begin, which reads the board type
  pinMode(PIN_SETUP_BUTTON, INPUT_PULLUP);
  actuators::begin(mqttPublish);    // first, so every output is held OFF from boot
  setupSensors();
  WiFi.mode(WIFI_STA);  // starts the Wi-Fi hardware so setupDeviceId can read the MAC address
  setupDeviceId();
  connectWiFi();
  configTzTime(boardSettings::timeZone(), NTP_SERVER1, NTP_SERVER2);  // clock for the grow light schedule
  setupMqtt();
}


/*
  loop runs the main application logic, handling MQTT connection management and sensor data transmission.
*/
void loop() {
  checkSetupButton();
  // Actuator timers and local control run even when MQTT/Wi-Fi is down.
  actuators::tick();
  if (millis() - lastControl >= CONTROL_INTERVAL) {
    lastControl = millis();
    actuators::update(readSensors());
  }

  // If the MQTT client is not connected, attempt to reconnect every 5 seconds.
  if (!mqtt.connected()) {
    uint32_t now = millis();
    // Auto-reconnect doesn't always retry if the first connection at boot never succeeded, so nudge it.
    static uint32_t lastWifiNudge = 0;
    if (WiFi.status() != WL_CONNECTED && now - lastWifiNudge >= 30000UL) {
      lastWifiNudge = now;
      WiFi.reconnect();
    }
    if (now - lastMqttAttempt >= MQTT_RETRY_INTERVAL) {
      lastMqttAttempt = now;
      // Never block on a reconnect while the pump is on: tick() must be free to switch it off on time.
      if (WiFi.status() == WL_CONNECTED && !actuators::pumpRunning()) connectMqtt();
    }
    return;
  }
  // If connected, call mqtt.loop() to process incoming messages and maintain the connection.
  mqtt.loop();

  // If the data send interval has elapsed, read the sensors and send the data.
  if (millis() - lastSend >= dataSendIntervalMS) {
    lastSend = millis();
    sendData();
  }
}
