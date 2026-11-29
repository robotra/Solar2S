// ESP32 Preferences (NVS) stand-in backed by a std::map that survives across objects.
#pragma once
#include <map>
#include <string>
#include <stdint.h>
#include <string.h>
extern std::map<std::string, std::map<std::string, uint32_t>> g_nvs;
class Preferences { std::string ns; bool ro = false, open = false;
 public:
  bool begin(const char* n, bool readOnly) { ns = n; ro = readOnly; open = true; return true; }
  void end() { open = false; }
  void putUChar(const char* k, uint8_t v) { g_nvs[ns][k] = v; }
  void putUShort(const char* k, uint16_t v) { g_nvs[ns][k] = v; }
  uint8_t getUChar(const char* k, uint8_t d) { auto& m = g_nvs[ns]; return m.count(k) ? (uint8_t)m[k] : d; }
  uint16_t getUShort(const char* k, uint16_t d) { auto& m = g_nvs[ns]; return m.count(k) ? (uint16_t)m[k] : d; }
  void putUInt(const char* k, uint32_t v) { g_nvs[ns][k] = v; }
  uint32_t getUInt(const char* k, uint32_t d) { auto& m = g_nvs[ns]; return m.count(k) ? m[k] : d; }
  void putFloat(const char* k, float v) { uint32_t b; memcpy(&b, &v, 4); g_nvs[ns][k] = b; }
  float getFloat(const char* k, float d) { auto& m = g_nvs[ns]; if (!m.count(k)) return d; float f; uint32_t b = m[k]; memcpy(&f, &b, 4); return f; }
  bool clear() { g_nvs[ns].clear(); return true; }
};
