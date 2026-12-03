// Host-side tests for the Solar2S library.
//
// A simulated MAX17261 sits behind a fake Wire bus. It behaves like the real
// chip in the ways that matter for start-up: POR is set at power-up, FStat.DNR
// stays set for a few reads, ModelCfg.Refresh clears itself after a few reads,
// registers are 16-bit little-endian.
//
// Build & run:  g++ -std=c++17 -Imocks -I../../src test_solar2s.cpp ../../src/Solar2S.cpp -o t && ./t
#include <Arduino.h>
#include <Wire.h>
#include <Preferences.h>
#include <map>
#include <vector>
#include <cstdio>
#include "Solar2S.h"

// ---- globals the mocks need -------------------------------------------------
uint32_t g_fake_millis = 0;
int g_attached_pin = -1;
FakeSerial Serial;
TwoWire Wire;
std::map<std::string, std::map<std::string, uint32_t>> g_nvs;

// ---- simulated gauge ----------------------------------------------------------
struct SimMAX17261 : I2CDevice {
  uint16_t reg[256] = {};
  uint8_t ptr = 0;
  int dnrReads = 3, refreshReads = 0;
  int rejectedWriteReg = -1;       // NACK writes to this register
  int ignoredWriteReg = -1;        // ACK writes to this register but keep the old value
  uint16_t statusSetOnWrite = 0;   // live alert bits that set again right after a Status write
  std::vector<std::pair<uint8_t, uint16_t>> writes;   // write log, in order

  SimMAX17261() { powerOn(); }
  void powerOn() {
    for (auto &r : reg) r = 0;
    reg[0x00] = 0x0002;        // Status: POR
    reg[0x3D] = 0x0001;        // FStat: DNR
    reg[0x1D] = 0x2210;        // Config default (datasheet)
    reg[0xBB] = 0x3658;        // Config2 default
    reg[0xBA] = 0x870C;        // HibCFG default
    reg[0x01] = 0xFF00; reg[0x02] = 0x7F80; reg[0x03] = 0xFF00; reg[0xB4] = 0x7F80;
    dnrReads = 3;
  }
  bool write(const std::vector<uint8_t>& b) override {
    ptr = b[0];
    if (b.size() == 3) {
      if (ptr == rejectedWriteReg) return false;
      uint16_t v = b[1] | (b[2] << 8);
      writes.push_back({ptr, v});
      if (ptr == ignoredWriteReg) return true;
      reg[ptr] = v;
      if (ptr == 0x00) reg[ptr] |= statusSetOnWrite;
      if (ptr == 0xDB && (v & 0x8000)) refreshReads = 3;   // model reload takes a moment
    }
    return true;
  }
  bool read(size_t n, std::vector<uint8_t>& out) override {
    if (n != 2) return false;
    if (ptr == 0x3D && dnrReads > 0 && --dnrReads == 0) reg[0x3D] &= ~1;
    if (ptr == 0xDB && refreshReads > 0 && --refreshReads == 0) reg[0xDB] &= ~0x8000;
    out = {(uint8_t)(reg[ptr] & 0xFF), (uint8_t)(reg[ptr] >> 8)};
    return true;
  }
  int indexOfWrite(uint8_t r) const {
    for (size_t i = 0; i < writes.size(); i++) if (writes[i].first == r) return (int)i;
    return -1;
  }
  bool wrote(uint8_t r, uint16_t v) const {
    for (auto &w : writes) if (w.first == r && w.second == v) return true;
    return false;
  }
};

// ---- simulated INA226 (MSB-first registers) ----------------------------------------
struct SimINA226 : I2CDevice {
  uint16_t reg[256] = {}; uint8_t ptr = 0;
  int rejectedReadReg = -1;
  SimINA226() { reg[0x00] = 0x4127; reg[0xFE] = 0x5449; reg[0xFF] = 0x2260; }
  void set(float volts, float amps) {            // what the panel is doing
    reg[0x02] = (uint16_t)(volts / 1.25e-3f + 0.5f);
    reg[0x01] = (uint16_t)(int16_t)lroundf(amps * 0.010f / 2.5e-6f);
  }
  bool write(const std::vector<uint8_t>& b) override {
    ptr = b[0];
    if (b.size() == 3) reg[ptr] = (uint16_t)(b[1] << 8 | b[2]);
    return true; }
  bool read(size_t n, std::vector<uint8_t>& out) override {
    if (n != 2 || ptr == rejectedReadReg) return false;
    out = {(uint8_t)(reg[ptr] >> 8), (uint8_t)(reg[ptr] & 0xFF)};
    return true; }
};
static SimINA226 *g_ina = nullptr;

// ---- tiny test framework --------------------------------------------------------
static int g_pass = 0, g_fail = 0;
#define CHECK(cond) do { if (cond) g_pass++; else { g_fail++; printf("  FAIL %s:%d  %s\n", __FILE__, __LINE__, #cond); } } while (0)
#define NEAR(a, b, tol) CHECK(fabs((double)(a) - (double)(b)) <= (tol))
#define TEST(name) printf("- %s\n", name);

static SimMAX17261 *fresh(Solar2S &b, bool start = true, uint16_t mah = 3000) {
  static SimMAX17261 *sim = nullptr;
  delete sim; sim = new SimMAX17261();
  Wire = TwoWire(); Wire.dev = sim;
  delete g_ina; g_ina = new SimINA226(); Wire.dev2 = g_ina;
  if (start) { Solar2SConfig c; c.cellCapacity_mAh = mah; b = Solar2S(); b.begin(Wire, 21, 22, c); }
  return sim;
}

int main() {
  printf("Solar2S host tests\n");

  { TEST("begin(): EZ configuration values and order (UG6595 Option 1)");
    Solar2S b; SimMAX17261 *s = fresh(b);
    CHECK(Wire.sda == 21 && Wire.scl == 22 && Wire.clock == 100000);
    CHECK(s->wrote(0x18, 6000));            // DesignCap: 3000 mAh / 0.5 mAh
    CHECK(s->wrote(0x1E, 934));             // IChgTerm: 146 mA / 0.15625 mA
    CHECK(s->wrote(0x3A, (300 << 7) | 97)); // VEmpty: 3.00 V empty, 3.88 V recovery = 0x9661
    CHECK(s->wrote(0xDB, 0x8000));          // ModelCfg: refresh, VChg=0
    CHECK(s->wrote(0x60, 0x0090) && s->wrote(0xBA, 0x0000));   // left hibernate
    CHECK(s->reg[0xBA] == 0x870C);          // ...and restored HibCFG afterwards
    CHECK(s->indexOfWrite(0x18) < s->indexOfWrite(0xDB));      // capacity before model load
    CHECK((s->reg[0x00] & 0x0002) == 0);    // POR cleared
    CHECK((s->reg[0x1D] & 0x8010) == 0);    // Config: TSel=0, ETHRM=0 (no thermistor)
    CHECK(s->reg[0x1D] == (0x2210 & ~0x0010));
  }

  { TEST("begin(): no reconfiguration when the gauge was already running");
    Solar2S b; SimMAX17261 *s = fresh(b, false);
    s->reg[0x00] = 0; s->reg[0x3D] = 0;
    Solar2SConfig c; CHECK(b.begin(Wire, -1, -1, c));
    CHECK(s->indexOfWrite(0x18) == -1 && s->indexOfWrite(0xDB) == -1);
  }

  { TEST("begin(): returns false when nothing answers at 0x36");
    Solar2S b; fresh(b, false); Wire.devAddr = 0x37;
    Solar2SConfig c; CHECK(!b.begin(Wire, 21, 22, c)); CHECK(!b.isConnected());
  }

  { TEST("gauge configuration NACK: preserves POR, restores hibernate, retries on update");
    Solar2S b; SimMAX17261 *s = fresh(b, false);
    s->rejectedWriteReg = max17261::DESIGNCAP;
    CHECK(!b.begin());
    CHECK(b.lastError() == 3);
    CHECK(b.gaugeWasReset());
    CHECK(s->reg[max17261::HIBCFG] == 0x870C);
    CHECK(s->indexOfWrite(max17261::MODELCFG) == -1);
    s->rejectedWriteReg = -1;
    const size_t writesBefore = s->writes.size();
    CHECK(!b.update() && !b.reading().valid);     // too soon after the failed try: no retry yet
    CHECK(b.lastError() == Solar2SError::ConfigPending);
    CHECK(s->writes.size() == writesBefore);
    delay(Solar2S::CONFIG_RETRY_MS);
    CHECK(b.update() && b.reading().valid);
    CHECK(!b.gaugeWasReset() && s->reg[max17261::DESIGNCAP] == 6000);
  }

  { TEST("gauge configuration: a setting that doesn't stick reports VerifyMismatch");
    Solar2S b; SimMAX17261 *s = fresh(b, false);
    s->ignoredWriteReg = max17261::VEMPTY;
    CHECK(!b.begin());
    CHECK(b.lastError() == Solar2SError::VerifyMismatch);
    CHECK(b.isConnected());                        // so an example would warn, not halt
    CHECK(s->reg[max17261::HIBCFG] == 0x870C && b.gaugeWasReset());
  }

  { TEST("gauge configuration: power-up that never finishes reports Timeout");
    Solar2S b; SimMAX17261 *s = fresh(b, false);
    s->dnrReads = 100000;
    CHECK(!b.begin());
    CHECK(b.lastError() == Solar2SError::Timeout);
    CHECK(s->indexOfWrite(max17261::DESIGNCAP) == -1);
  }

  { TEST("gauge configuration: an alert bit setting during the POR clear is not a failure");
    Solar2S b; SimMAX17261 *s = fresh(b, false);
    s->statusSetOnWrite = 0x0080;                  // dSOCi: 1 % step happened just then
    CHECK(b.begin());
    CHECK(!b.gaugeWasReset() && (s->reg[0x00] & 0x0080));
  }

  { TEST("INA226 read failure: invalidates the sample and skips the energy gap");
    Solar2S b; SimMAX17261 *s = fresh(b);
    s->reg[max17261::AVGVCELL] = 47360;
    g_ina->set(18.0f, 1.0f);
    CHECK(b.update() && b.solar().valid);
    delay(1000);
    CHECK(b.update());
    const float energy = b.solarEnergyToday_Wh();
    CHECK(energy > 0);
    g_ina->rejectedReadReg = 0x01;
    delay(1000);
    CHECK(b.update() && b.solarPresent() && !b.solar().valid);
    CHECK(b.panelPower_W() == 0 && !b.solar().producing);
    g_ina->rejectedReadReg = -1;
    delay(1000);
    CHECK(b.update() && b.solar().valid);
    CHECK(b.solarEnergyToday_Wh() == energy);
  }

  { TEST("update(): unit conversions");
    Solar2S b; SimMAX17261 *s = fresh(b);
    s->reg[0x06] = 50 * 256;                       // 50 %
    s->reg[0x19] = (uint16_t)(3.7 / 78.125e-6);    // 3.7 V per cell
    s->reg[0x0B] = (uint16_t)(int16_t)-6400;       // -1000 mA average
    s->reg[0x0A] = (uint16_t)(int16_t)-6080;       // -950 mA instantaneous
    s->reg[0x05] = 3000;                           // 1500 mAh
    s->reg[0x10] = 5800;                           // 2900 mAh
    s->reg[0x11] = 640;                            // 3600 s
    s->reg[0x20] = 0xFFFF;                         // not applicable
    s->reg[0x08] = (uint16_t)(int16_t)(25.5 * 256);
    s->reg[0x17] = 250;                            // 2.50 cycles
    s->reg[0x07] = 95 * 256;                       // 95 %
    CHECK(b.update());
    NEAR(b.stateOfCharge(), 50.0, 0.01);
    NEAR(b.cellVoltage(), 3.7, 0.001);
    NEAR(b.packVoltage(), 7.4, 0.002);
    NEAR(b.averageCurrent_mA(), -1000.0, 0.01);
    NEAR(b.current_mA(), -950.0, 0.01);
    NEAR(b.remaining_mAh(), 1500.0, 0.01);
    NEAR(b.fullCapacity_mAh(), 2900.0, 0.01);
    CHECK(b.timeToEmpty_s() == 3600);
    CHECK(b.timeToFull_s() == -1);
    NEAR(b.temperature_C(), 25.5, 0.01);
    NEAR(b.cycles(), 2.5, 0.001);
    NEAR(b.health_pct(), 95.0, 0.01);
    CHECK(b.state() == Solar2SState::Discharging);
  }

  { TEST("update(): battery state classification");
    Solar2S b; SimMAX17261 *s = fresh(b);
    s->reg[0x06] = 60 * 256; s->reg[0x0B] = 6400; s->reg[0x20] = 1000;   // +1000 mA
    b.update(); CHECK(b.state() == Solar2SState::Charging); CHECK(b.timeToFull_s() == 5625);
    CHECK(b.timeToEmpty_s() == -1);
    s->reg[0x06] = 100 * 256; s->reg[0x0B] = (uint16_t)(int16_t)-200;   // -31 mA, full
    b.update(); CHECK(b.state() == Solar2SState::Full);
    s->reg[0x06] = 60 * 256; s->reg[0x0B] = 50;                          // ~8 mA
    b.update(); CHECK(b.state() == Solar2SState::Idle);
    CHECK(strcmp(Solar2S::stateName(Solar2SState::Charging), "charging") == 0);
  }

  { TEST("update(): reconfigures automatically after a gauge power loss");
    Solar2S b; SimMAX17261 *s = fresh(b);
    s->powerOn(); s->writes.clear();
    CHECK(b.update());
    CHECK(s->wrote(0x18, 6000) && (s->reg[0x00] & 0x0002) == 0);
  }

  { TEST("update(): fails cleanly when the bus dies");
    Solar2S b; fresh(b); Wire.dev = nullptr;
    CHECK(!b.update()); CHECK(!b.reading().valid); CHECK(b.state() == Solar2SState::Unknown);
  }

  { TEST("alert threshold encodings (datasheet formats)");
    Solar2S b; SimMAX17261 *s = fresh(b);
    b.setSocAlert(20);                CHECK(s->reg[0x03] == 0xFF14);
    b.setSocAlert(20, 90);            CHECK(s->reg[0x03] == 0x5A14);
    b.setVoltageAlert(6.0f, 8.6f);    CHECK(s->reg[0x01] == 0xD796);   // per cell 3.00/4.30 V, 20 mV LSB
    b.setTemperatureAlert(-10, 60);   CHECK(s->reg[0x02] == 0x3CF6);
    b.setCurrentAlert(1900, 2000);    CHECK(s->reg[0xB4] == 0x32D0);   // -48 / +50 x 40 mA
    b.disableAllAlertThresholds();
    CHECK(s->reg[0x01] == 0xFF00 && s->reg[0x02] == 0x7F80 && s->reg[0x03] == 0xFF00 && s->reg[0xB4] == 0x7F80);
    b.enableAlertPin(true);           CHECK(s->reg[0x1D] & 0x0004);
    b.enableAlertPin(false);          CHECK(!(s->reg[0x1D] & 0x0004));
    b.enableSocChangeAlert(true);     CHECK(s->reg[0xBB] & 0x0080);
    b.enableSocChangeAlert(false);    CHECK(!(s->reg[0xBB] & 0x0080));
  }

  { TEST("alerts() / clearAlerts() never touch POR unless asked");
    Solar2S b; SimMAX17261 *s = fresh(b);
    s->reg[0x00] = 0x0400 | 0x0080 | 0x0002;      // SocLow + 1% + POR
    uint16_t a = b.alerts();
    CHECK(a & Solar2SAlert::SocLow); CHECK(a & Solar2SAlert::SocChanged1); CHECK(a & Solar2SAlert::PowerOnReset);
    b.clearAlerts();
    CHECK(s->reg[0x00] == 0x0002);
    b.attachAlertInterrupt(33, [] {}); CHECK(g_attached_pin == 33);
  }

  { TEST("learned data: saved when Cycles bit 6 toggles, restored after power loss");
    g_nvs.clear();
    Solar2S b; SimMAX17261 *s = fresh(b);
    s->reg[0x38] = 0x1234; s->reg[0x39] = 0x2345; s->reg[0x10] = 5600; s->reg[0x23] = 5500;
    s->reg[0x17] = 63;  b.update();               // bit 6 = 0 (first read just records it)
    CHECK(g_nvs["solar2s"].empty());
    s->reg[0x17] = 64;  b.update();               // bit 6 -> 1 : save
    CHECK(g_nvs["solar2s"]["rcomp0"] == 0x1234 && g_nvs["solar2s"]["fcnom"] == 5500);
    CHECK(g_nvs["solar2s"]["cycles"] == 64 && g_nvs["solar2s"]["design"] == 6000);

    s->powerOn(); s->writes.clear();              // battery unplugged and replugged
    s->reg[0xFF] = 50 * 256;                      // VFSOC 50 % (1/256 % per LSB)
    b.update();
    CHECK(s->reg[0x38] == 0x1234 && s->reg[0x39] == 0x2345);
    CHECK(s->reg[0x23] == 5500 && s->reg[0x45] == 2750 && s->reg[0x46] == 0x0C80);
    CHECK(s->reg[0x10] == 5600 && s->reg[0x17] == 64);
    CHECK(s->reg[0x0F] == 5500 / 2 && s->reg[0x1F] == 5500 / 2);   // MixCap/AvCap from VFSOC
    CHECK(s->indexOfWrite(0xDB) < s->indexOfWrite(0x38));          // model loaded first
    CHECK((s->reg[0x00] & 0x0002) == 0);
  }

  { TEST("learned data: ignored if saved for a different battery capacity");
    Solar2S b; SimMAX17261 *s = fresh(b, true, 2500);            // NVS still holds 3000 mAh data
    CHECK(s->indexOfWrite(0x38) == -1);
    b.eraseLearnedData(); CHECK(g_nvs["solar2s"].empty());
  }

  { TEST("5 V output hysteresis mirrors the EN divider (6.02 V off / 6.55 V on)");
    Solar2S b; SimMAX17261 *s = fresh(b);
    auto setV = [&](double v) { s->reg[0x19] = (uint16_t)(v / 2 / 78.125e-6); b.update(); };
    setV(7.0);  CHECK(b.outputLikelyOn());
    setV(6.1);  CHECK(b.outputLikelyOn());
    setV(5.98); CHECK(!b.outputLikelyOn());
    setV(6.4);  CHECK(!b.outputLikelyOn());
    setV(6.6);  CHECK(b.outputLikelyOn());
  }

  { TEST("helpers");
    char buf[16];
    CHECK(strcmp(Solar2S::formatDuration(-1, buf, sizeof buf), "--") == 0);
    CHECK(strcmp(Solar2S::formatDuration(3600 + 25 * 60, buf, sizeof buf), "1h 25m") == 0);
    CHECK(strcmp(Solar2S::formatDuration(3 * 86400 + 7200, buf, sizeof buf), "3d 2h") == 0);
    Solar2S b; SimMAX17261 *s = fresh(b);
    s->reg[0x1B] = (215 << 8) | 150; float mn, mx;
    CHECK(b.minMaxPackVoltage(mn, mx)); NEAR(mn, 6.0, 0.001); NEAR(mx, 8.6, 0.001);
    NEAR(b.capacityToMah(b.mahToCapacity(1234.5f)), 1234.5, 0.5);
    NEAR(b.currentToMa((int16_t)b.maToCurrent(-777)), -777, 0.16);
  }

  { TEST("solar: INA226 detected and configured (AVG 64, 1.1 ms, continuous)");
    g_nvs.clear();
    Solar2S b; fresh(b);
    CHECK(b.solarPresent());
    CHECK(g_ina->reg[0x00] == 0x0727);
    CHECK(g_ina->reg[0x05] == 5120);               // 0.00512 / (0.1 mA x 10 mOhm)
  }

  { TEST("solar: board without the INA226 still works");
    Solar2S b; fresh(b, false); Wire.dev2 = nullptr;
    Solar2SConfig c; CHECK(b.begin(Wire, 21, 22, c)); CHECK(!b.solarPresent());
    CHECK(b.update()); CHECK(b.panelPower_W() == 0);
  }

  { TEST("solar: volts / amps / watts / MPP / load estimate");
    Solar2S b; SimMAX17261 *s = fresh(b);
    s->reg[0x06] = 60 * 256; s->reg[0x19] = (uint16_t)(3.7 / 78.125e-6);   // 7.4 V pack
    s->reg[0x0B] = 6400;                                                   // +1000 mA into battery
    g_ina->set(17.9f, 0.800f);
    CHECK(b.update());
    NEAR(b.panelVoltage(), 17.9, 0.002);
    NEAR(b.panelCurrent_mA(), 800.0, 0.3);
    NEAR(b.panelPower_W(), 14.32, 0.01);
    CHECK(b.solar().producing && b.solar().atMaxPowerPoint);
    NEAR(b.solar().batteryPower_W, 7.4, 0.01);
    NEAR(b.loadPower_W(), 14.32 * 0.9 - 7.4, 0.02);                       // 5.49 W
    g_ina->set(20.5f, 0.300f); b.update();
    CHECK(b.solar().producing && !b.solar().atMaxPowerPoint);             // battery-limited, not sun-limited
    g_ina->set(21.0f, -0.0002f); b.update();
    CHECK(!b.solar().producing && b.panelPower_W() == 0);                 // night/open circuit, noise clipped
  }

  { TEST("solar: energy integration, peak, sun minutes");
    Solar2S b; SimMAX17261 *s = fresh(b);
    s->reg[0x19] = (uint16_t)(3.7 / 78.125e-6);
    g_ina->set(18.0f, 0.5f);                       // 9 W for one hour, updated every second
    for (int i = 0; i <= 3600; i++) { b.update(); g_fake_millis += 1000; }
    NEAR(b.solarEnergyToday_Wh(), 9.0, 0.05);
    NEAR(b.sunMinutesToday(), 60.0, 0.1);
    NEAR(b.solarPeakToday_W(), 9.0, 0.01);
    g_ina->set(18.0f, 0.5f); g_fake_millis += 5UL * 60 * 1000; b.update();   // 5-minute gap: skipped, not guessed
    NEAR(b.solarEnergyToday_Wh(), 9.0, 0.05);
  }

  { TEST("solar: new day after >= 3 h of darkness; lifetime total kept in NVS");
    g_nvs.clear();
    Solar2S b; SimMAX17261 *s = fresh(b);
    s->reg[0x19] = (uint16_t)(3.7 / 78.125e-6);
    g_ina->set(18.0f, 1.0f);                                  // 18 W for 30 min -> 9 Wh
    for (int i = 0; i <= 1800; i++) { b.update(); g_fake_millis += 1000; }
    g_ina->set(19.0f, 0.0f);                                  // night: 4 h, sampled every 30 s
    for (int i = 0; i < 480; i++) { b.update(); g_fake_millis += 30000; }
    NEAR(b.solarEnergyToday_Wh(), 9.0, 0.06);                 // still "today" until the sun is back
    g_ina->set(18.0f, 1.0f); b.update(); g_fake_millis += 1000; b.update();
    NEAR(b.solar().yesterdayEnergy_Wh, 9.0, 0.06);
    NEAR(b.solar().lifetimeEnergy_Wh, 9.0, 0.06);
    CHECK(b.solar().days == 1);
    // new day = the 30 s dawn interval (trapezoid 0 -> 18 W = 0.075 Wh) + 1 s at 18 W (0.005 Wh)
    NEAR(b.solarEnergyToday_Wh(), 0.080, 0.002); CHECK(b.solarPeakToday_W() > 17.9);
    float saved; uint32_t bits = g_nvs["solar2s"]["lifeWh"]; memcpy(&saved, &bits, 4);
    NEAR(saved, 9.0, 0.06);
    Solar2S b2; Solar2SConfig c; b2.begin(Wire, -1, -1, c);  // reboot: lifetime restored
    NEAR(b2.solar().lifetimeEnergy_Wh, 9.0, 0.06); CHECK(b2.solar().days == 1);
  }

  { TEST("solar: short cloud / dark spell does NOT start a new day");
    g_nvs.clear();
    Solar2S b; SimMAX17261 *s = fresh(b);
    s->reg[0x19] = (uint16_t)(3.7 / 78.125e-6);
    g_ina->set(18.0f, 1.0f); for (int i = 0; i < 60; i++) { b.update(); g_fake_millis += 1000; }
    g_ina->set(19.0f, 0.0f); for (int i = 0; i < 120; i++) { b.update(); g_fake_millis += 30000; }   // 1 h
    g_ina->set(18.0f, 1.0f); b.update();
    CHECK(b.solar().days == 0); CHECK(b.solarEnergyToday_Wh() > 0.29);
  }

  { TEST("solar: INA226 sleeps near the cut-off and before deep sleep, wakes again");
    Solar2S b; SimMAX17261 *s = fresh(b);
    g_ina->set(18.0f, 0.5f);
    auto setPack = [&](double v) { s->reg[0x19] = (uint16_t)(v / 2 / 78.125e-6); b.update(); };
    setPack(7.4);  CHECK(!b.solarAsleep() && (g_ina->reg[0x00] & 7) == 7 && b.panelPower_W() > 8.9);
    setPack(6.05); CHECK(b.solarAsleep() && (g_ina->reg[0x00] & 7) == 0 && b.panelPower_W() == 0);
    setPack(6.2);  CHECK(b.solarAsleep());                                    // hysteresis
    setPack(6.4);  CHECK(!b.solarAsleep() && g_ina->reg[0x00] == 0x0727);
    b.solarPowerDown(); CHECK((g_ina->reg[0x00] & 7) == 0);
    Solar2SConfig c; b.begin(Wire, -1, -1, c); CHECK(g_ina->reg[0x00] == 0x0727 && !b.solarAsleep());
  }

  { TEST("solar: deep-sleep helpers keep totals");
    Solar2S b; fresh(b);
    Solar2SSolar st; st.todayEnergy_Wh = 3.5f; st.days = 4; st.present = false;
    b.restoreSolarStats(st);
    CHECK(b.solarPresent()); NEAR(b.solarEnergyToday_Wh(), 3.5, 1e-6); CHECK(b.solar().days == 4);
    b.startNewDay(); NEAR(b.solar().yesterdayEnergy_Wh, 3.5, 1e-6); CHECK(b.solarEnergyToday_Wh() == 0);
  }

  printf("\n%d passed, %d failed\n", g_pass, g_fail);
  return g_fail ? 1 : 0;
}
