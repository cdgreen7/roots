#include "board_settings.h"
#include <Preferences.h>
#include "config.h"

namespace boardSettings {
static Preferences prefs;
static bool actuators = false;  // a new board counts as sensors only until the setup page says otherwise
static String tz = TZ_INFO;
static int soilDryRaw = SOIL_RAW_DRY;
static int soilWetRaw = SOIL_RAW_WET;

void load() {
  prefs.begin("board", false);
  actuators = prefs.getBool("actuators", false);
  tz = prefs.getString("tz", TZ_INFO);
  soilDryRaw = prefs.getInt("soil_dry", SOIL_RAW_DRY);
  soilWetRaw = prefs.getInt("soil_wet", SOIL_RAW_WET);
}

bool hasActuators() { return actuators; }

void setHasActuators(bool value) {
  actuators = value;
  prefs.putBool("actuators", value);
}

const char* timeZone() { return tz.c_str(); }

void setTimeZone(const char* value) {
  tz = value;
  prefs.putString("tz", tz);
}

int soilDry() { return soilDryRaw; }
int soilWet() { return soilWetRaw; }

void setSoilCalibration(int dry, int wet) {
  soilDryRaw = dry;
  soilWetRaw = wet;
  prefs.putInt("soil_dry", dry);
  prefs.putInt("soil_wet", wet);
}
}  // namespace boardSettings