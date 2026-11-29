#include "board_settings.h"
#include <Preferences.h>
#include "config.h"

namespace boardSettings {

static Preferences prefs;
static bool actuators = false;  // a new board counts as sensors only until the setup page says otherwise
static String tz = TZ_INFO;

void load() {
  prefs.begin("board", false);
  actuators = prefs.getBool("actuators", false);
  tz = prefs.getString("tz", TZ_INFO);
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

}  // namespace boardSettings