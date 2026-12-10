#pragma once
/*
  In-memory stand-in for the ESP32 Preferences (NVS flash) library, used only by the "native" test environment.
  Values are kept in fake::nvs, keyed "<namespace>/<key>", so a test can:
    - start from blank flash         -> fake::clearNvs()
    - check what the firmware saved  -> fake::nvs
    - simulate a reboot              -> call the module's begin()/load() again; fake::nvs is kept
*/
#include <cstring>
#include <map>
#include <string>
#include <vector>

#include "Arduino.h"

namespace fake {
inline std::map<std::string, std::vector<uint8_t>> nvs;
inline void clearNvs() { nvs.clear(); }
inline bool nvsHas(const std::string& key) { return nvs.count(key) > 0; }
}  // namespace fake

class Preferences {
 public:
  bool begin(const char* name, bool readOnly = false) {
    (void)readOnly;
    ns_ = name;
    return true;
  }
  void end() {}

  bool clear() {
    for (auto it = fake::nvs.begin(); it != fake::nvs.end();) {
      if (it->first.rfind(ns_ + "/", 0) == 0) it = fake::nvs.erase(it);
      else ++it;
    }
    return true;
  }
  bool remove(const char* key) { return fake::nvs.erase(k(key)) > 0; }
  bool isKey(const char* key) { return fake::nvs.count(k(key)) > 0; }

  size_t putBool(const char* key, bool v) { return putRaw(key, (uint8_t)(v ? 1 : 0)); }
  bool   getBool(const char* key, bool def = false) { return getRaw<uint8_t>(key, def ? 1 : 0) != 0; }

  size_t  putInt(const char* key, int32_t v) { return putRaw(key, v); }
  int32_t getInt(const char* key, int32_t def = 0) { return getRaw<int32_t>(key, def); }

  size_t putString(const char* key, const String& v) {
    fake::nvs[k(key)] = std::vector<uint8_t>(v.begin(), v.end());
    return v.size();
  }
  String getString(const char* key, const String& def = String()) {
    auto it = fake::nvs.find(k(key));
    if (it == fake::nvs.end()) return def;
    return String(it->second.begin(), it->second.end());
  }

  size_t putBytes(const char* key, const void* buf, size_t len) {
    const uint8_t* p = static_cast<const uint8_t*>(buf);
    fake::nvs[k(key)] = std::vector<uint8_t>(p, p + len);
    return len;
  }
  size_t getBytesLength(const char* key) {
    auto it = fake::nvs.find(k(key));
    return it == fake::nvs.end() ? 0 : it->second.size();
  }
  size_t getBytes(const char* key, void* buf, size_t maxLen) {
    auto it = fake::nvs.find(k(key));
    if (it == fake::nvs.end() || it->second.size() > maxLen) return 0;
    memcpy(buf, it->second.data(), it->second.size());
    return it->second.size();
  }

 private:
  std::string ns_;
  std::string k(const char* key) const { return ns_ + "/" + key; }

  template <class T>
  size_t putRaw(const char* key, const T& v) {
    const uint8_t* p = reinterpret_cast<const uint8_t*>(&v);
    fake::nvs[k(key)] = std::vector<uint8_t>(p, p + sizeof(T));
    return sizeof(T);
  }
  template <class T>
  T getRaw(const char* key, T def) {
    auto it = fake::nvs.find(k(key));
    if (it == fake::nvs.end() || it->second.size() != sizeof(T)) return def;
    T v;
    memcpy(&v, it->second.data(), sizeof(T));
    return v;
  }
};
