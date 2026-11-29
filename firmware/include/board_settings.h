#pragma once
/*
  Board settings chosen on the Wi-Fi setup page and saved in flash (NVS), so they survive power cycles.
  The Wi-Fi network itself is saved by WiFiManager; these are the other answers from that page.
*/
namespace boardSettings {

void load();                       // read the saved settings; call once at the start of setup()
bool hasActuators();               // true if this board drives a water pump, grow light and fan
void setHasActuators(bool value);  // save the answer from the setup page

}  // namespace boardSettings