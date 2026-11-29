#pragma once
#include <Arduino.h>
#define WL_CONNECTED 3
struct IPAddress { String toString() const { return String("0.0.0.0"); } };
struct WiFiClass { void begin(const char*, const char*) {} int status() { return WL_CONNECTED; } IPAddress localIP() { return {}; } };
inline WiFiClass WiFi;
