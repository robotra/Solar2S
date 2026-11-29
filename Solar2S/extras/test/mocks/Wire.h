// TwoWire stand-in that forwards I2C traffic to a simulated device.
#pragma once
#include <stdint.h>
#include <stddef.h>
#include <vector>
struct I2CDevice { virtual ~I2CDevice() {}
  virtual bool write(const std::vector<uint8_t>& bytes) = 0;          // false = NACK
  virtual bool read(size_t n, std::vector<uint8_t>& out) = 0; };
class TwoWire {
 public:
  I2CDevice* dev = nullptr; uint8_t devAddr = 0x36;     // fuel gauge
  I2CDevice* dev2 = nullptr; uint8_t dev2Addr = 0x40;   // second device (INA226)
  I2CDevice* pick(uint8_t a) { return (dev && a == devAddr) ? dev : (dev2 && a == dev2Addr) ? dev2 : nullptr; }
  uint8_t addr = 0; std::vector<uint8_t> tx, rx; size_t rxPos = 0; uint32_t clock = 0; int sda=-1, scl=-1;
  bool begin(int sdaPin = -1, int sclPin = -1) { sda = sdaPin; scl = sclPin; return true; }
  void setClock(uint32_t hz) { clock = hz; }
  void beginTransmission(uint8_t a) { addr = a; tx.clear(); }
  size_t write(uint8_t b) { tx.push_back(b); return 1; }
  uint8_t endTransmission(bool stop = true) { (void)stop;
    I2CDevice* d = pick(addr); if (!d) return 2;          // address NACK
    if (tx.empty()) return 0;
    return d->write(tx) ? 0 : 3; }
  int requestFrom(int a, int n) { rx.clear(); rxPos = 0;
    I2CDevice* d = pick((uint8_t)a); if (!d) return 0;
    if (!d->read((size_t)n, rx)) return 0;
    return (int)rx.size(); }
  int read() { return rxPos < rx.size() ? rx[rxPos++] : -1; }
};
extern TwoWire Wire;
