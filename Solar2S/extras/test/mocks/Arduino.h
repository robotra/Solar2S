// Minimal Arduino API stand-in so the library can be compiled and tested on a PC.
#pragma once
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <math.h>
#include <string>
#define ESP32 1
#define INPUT_PULLUP 0x05
#define FALLING 0x02
#define IRAM_ATTR
#define PROGMEM
#define RTC_DATA_ATTR
extern uint32_t g_fake_millis;
inline uint32_t millis() { return g_fake_millis; }
inline void delay(uint32_t ms) { g_fake_millis += ms; }
inline void pinMode(int, int) {}
inline int digitalPinToInterrupt(int p) { return p; }
extern int g_attached_pin;
inline void attachInterrupt(int pin, void (*)(), int) { g_attached_pin = pin; }
class String : public std::string { public: String(const char*s=""):std::string(s){} String(int v):std::string(std::to_string(v)){} String(unsigned v):std::string(std::to_string(v)){}
  String operator+(const String&o) const { return String((std::string(*this)+std::string(o)).c_str()); } const char* c_str() const { return std::string::c_str(); } };
inline String operator+(const char*a,const String&b){ return String((std::string(a)+std::string(b)).c_str()); }
struct FakeSerial { void begin(long){} template<class T> void print(T){} template<class T> void println(T){} void println(){} void flush(){}
  int printf(const char*,...){ return 0; } operator bool() const { return true; } };
extern FakeSerial Serial;
