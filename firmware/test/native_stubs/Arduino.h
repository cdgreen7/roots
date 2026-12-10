#pragma once
/*
  Minimal stand-in for the Arduino core, used only by the "native" test environment.
  It lets actuators.cpp and board_settings.cpp compile and run on a laptop with no ESP32 attached.

  Tests control the fake hardware through the `fake` namespace:
    fake::nowMs     - what millis() returns (advance it to simulate time passing)
    fake::wallTime  - what time() returns (the real-world clock used by the grow light schedule)
    fake::pinLevel  - the last level written to each GPIO with digitalWrite()
    fake::pinMode   - the last mode set on each GPIO with pinMode()
*/
#include <algorithm>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <string>
#include <time.h>

using std::max;
using std::min;

typedef uint8_t byte;
using String = std::string;

#define HIGH   0x1
#define LOW    0x0
#define INPUT  0x01
#define OUTPUT 0x03

namespace fake {
inline uint32_t nowMs = 0;
inline time_t   wallTime = 0;
inline int      pinLevel[40] = {};
inline int      pinModes[40] = {};
inline bool     verbose = false;  // set true to see the firmware's Serial log while debugging a test

inline void resetPins() {
  for (int i = 0; i < 40; i++) { pinLevel[i] = -1; pinModes[i] = -1; }
}
}  // namespace fake

inline uint32_t millis() { return fake::nowMs; }
inline void delay(uint32_t ms) { fake::nowMs += ms; }
inline void pinMode(uint8_t pin, uint8_t mode) { fake::pinModes[pin] = mode; }
inline void digitalWrite(uint8_t pin, uint8_t level) { fake::pinLevel[pin] = level; }
inline int  digitalRead(uint8_t pin) { return fake::pinLevel[pin]; }

template <class T, class L, class H>
inline T constrain(T x, L lo, H hi) {
  return x < (T)lo ? (T)lo : (x > (T)hi ? (T)hi : x);
}

// Serial: silent unless fake::verbose is set.
struct FakeSerial {
  void begin(unsigned long) {}
  int printf(const char* fmt, ...) {
    if (!fake::verbose) return 0;
    va_list args;
    va_start(args, fmt);
    int n = vprintf(fmt, args);
    va_end(args);
    return n;
  }
  void print(const char* s) { if (fake::verbose) fputs(s, stdout); }
  void println(const char* s = "") { if (fake::verbose) puts(s); }
};
inline FakeSerial Serial;

// time(): the firmware calls time(nullptr) to read the wall clock. Route it to fake::wallTime.
// <time.h> is already included above, so this macro only affects code compiled after this header.
inline time_t fake_time(time_t* out) {
  if (out) *out = fake::wallTime;
  return fake::wallTime;
}
#define time(out) fake_time(out)
