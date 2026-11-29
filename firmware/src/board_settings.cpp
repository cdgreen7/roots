#include "board_settings.h"
#include <Preferences.h>

namespace boardSettings {

static Preferences prefs;
static bool actuators = false;  // a new board counts as sensors only until the setup page says otherwise

void load() {
  prefs.begin("board", false);
  actuators = prefs.getBool("actuators", false);
}

bool hasActuators() { return actuators; }

void setHasActuators(bool value) {
  actuators = value;
  prefs.putBool("actuators", value);
}

}  // namespace boardSettings