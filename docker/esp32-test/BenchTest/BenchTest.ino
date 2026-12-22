/*
  BenchTest - runs stage 3 of docs/TEST_PLAN.md (I2C and firmware) on a real board
  and prints a PASS / FAIL / CHECK line for each step.

  Wiring (board J4 -> ESP32).  Power the board first: 7.4 V on J2, 200 mA limit.
      J4 pin 2  GND  -> GND
      J4 pin 4  SDA  -> SDA   (GPIO 21 on a classic ESP32, GPIO 8 on S3 / C3 dev boards)
      J4 pin 5  SCL  -> SCL   (GPIO 22 on a classic ESP32, GPIO 9 on S3 / C3 dev boards)
      J4 pin 6  ALRT -> GPIO 4            (only for the alert test, step 3.9)
      J4 pin 1  5V   -> 5V / VIN          (optional: run the ESP32 from the board)
  Never connect J4 pin 3 (3.3 V) to the ESP32.

  Serial Monitor at 115200 baud.  Keys:  a = alert test (3.9)   s = scan the bus again
                                         r = print the start-up checks again

  The pins and the cell capacity can be changed at build time:
      -DSDA_PIN=.. -DSCL_PIN=.. -DALRT_PIN=.. -DCELL_CAPACITY_MAH=..
*/
#include <Arduino.h>
#include <Wire.h>
#include <Solar2S.h>

#ifndef SDA_PIN
#define SDA_PIN SDA                 // the board's default I2C pins
#endif
#ifndef SCL_PIN
#define SCL_PIN SCL
#endif
#ifndef ALRT_PIN
#define ALRT_PIN 4
#endif
#ifndef CELL_CAPACITY_MAH
#define CELL_CAPACITY_MAH 3000      // capacity of ONE cell; it does not affect these checks
#endif

constexpr uint8_t GAUGE_ADDR = 0x36, SOLAR_ADDR = 0x40;
constexpr uint8_t REG_MODELCFG = 0xDB;

Solar2S battery;
bool gaugeAnswers = false;
uint32_t lastPrint = 0;

void verdict(const char *step, const char *result, const String &text) {
  Serial.printf("[%-5s] %-4s %s\n", result, step, text.c_str());
}

// Step 3.1: both chips answer and nothing else is on the bus.
void scanBus() {
  String found, extra;
  bool gauge = false, solar = false;
  for (uint8_t addr = 1; addr < 127; addr++) {
    Wire.beginTransmission(addr);
    if (Wire.endTransmission() != 0) continue;
    char buf[8];
    snprintf(buf, sizeof(buf), "0x%02X ", addr);
    found += buf;
    if (addr == GAUGE_ADDR) gauge = true;
    else if (addr == SOLAR_ADDR) solar = true;
    else extra += buf;
  }
  if (found.length() == 0) found = "nothing ";
  gaugeAnswers = gauge;
  if (gauge && solar && extra.length() == 0) {
    verdict("3.1", "PASS", "I2C scan found " + found + "(fuel gauge and solar monitor)");
  } else if (gauge && solar) {
    verdict("3.1", "CHECK", "I2C scan found " + found + "- both chips answer, plus " + extra +
            "(fine if that is a sensor you plugged in)");
  } else {
    verdict("3.1", "FAIL", "I2C scan found " + found + "- expected 0x36 and 0x40. Check GND, SDA, SCL "
            "and that the board is powered");
  }
}

void startupChecks() {
  Serial.println();
  Serial.printf("Solar2S bench test.  SDA = GPIO %d, SCL = GPIO %d, ALRT = GPIO %d\n",
                (int)SDA_PIN, (int)SCL_PIN, (int)ALRT_PIN);

  Solar2SConfig cfg;
  cfg.cellCapacity_mAh = CELL_CAPACITY_MAH;
  bool ok = battery.begin(Wire, SDA_PIN, SCL_PIN, cfg);   // starts I2C, sets up the gauge

  scanBus();

  // Step 3.3: the library's set-up of the fuel gauge.
  if (ok) {
    verdict("3.3", "PASS", "fuel-gauge set-up completed");
  } else if (!gaugeAnswers) {
    verdict("3.3", "FAIL", "fuel gauge does not answer at 0x36");
  } else {
    char buf[96];
    snprintf(buf, sizeof(buf), "set-up incomplete, error 0x%X (0x100 = a setting did not read back, "
             "0x101 = timeout)", battery.lastError());
    verdict("3.3", "FAIL", String(buf) + " - write this code down; the library retries every 10 s");
  }

  // Step 3.2: read ModelCfg back.  The library writes 0x8000; the test plan asks for the value.
  uint16_t model;
  if (gaugeAnswers && battery.readRegister(REG_MODELCFG, model)) {
    char buf[96];
    snprintf(buf, sizeof(buf), "ModelCfg (0xDB) reads 0x%04X, bit 3 is %s - write this on the results sheet",
             model, (model & 0x0008) ? "SET" : "clear");
    verdict("3.2", "NOTE", buf);
  } else {
    verdict("3.2", "FAIL", "could not read ModelCfg (0xDB)");
  }

  // Step 3.7: the solar monitor.
  battery.update();
  if (battery.solarPresent()) {
    verdict("3.7", "PASS", "solar monitor found at 0x40 (with J1 open the panel line below should read under 0.5 V)");
  } else {
    verdict("3.7", "FAIL", "solar monitor (INA226) not found at 0x40");
  }
  Serial.println("Readings follow every 2 s.  Compare 'pack' with a meter on J2 (step 3.4: within 0.08 V).");
  Serial.println("Keys: a = alert test (3.9), s = scan again, r = repeat these checks.");
}

bool waitForPin(int level, uint32_t timeoutMs) {
  uint32_t start = millis();
  while (millis() - start < timeoutMs) {
    if (digitalRead(ALRT_PIN) == level) return true;
    delay(10);
  }
  return false;
}

// Step 3.9: make the gauge raise a low-voltage alert and watch the ALRT pin.
void alertTest() {
  if (!battery.update()) {
    verdict("3.9", "FAIL", "cannot read the fuel gauge");
    return;
  }
  float pack = battery.packVoltage();
  battery.disableAllAlertThresholds();
  battery.clearAlerts();
  battery.enableAlertPin(true);
  delay(400);
  bool idleHigh = digitalRead(ALRT_PIN) == HIGH;

  battery.setVoltageAlert(pack + 0.30f);            // "alert when the pack is below this"
  bool wentLow = waitForPin(LOW, 4000);
  uint16_t flags = battery.alerts();
  bool flagged = flags & Solar2SAlert::VoltageLow;

  battery.disableAllAlertThresholds();              // put everything back
  battery.clearAlerts();
  bool released = waitForPin(HIGH, 4000);
  battery.enableAlertPin(false);

  char buf[160];
  if (idleHigh && wentLow && flagged && released) {
    snprintf(buf, sizeof(buf), "ALRT went low for a %.2f V threshold (pack %.2f V) and released again",
             pack + 0.30f, pack);
    verdict("3.9", "PASS", buf);
  } else if (flagged && !wentLow) {
    snprintf(buf, sizeof(buf), "the gauge raised the alert (flags 0x%04X) but GPIO %d stayed high - "
             "check the wire from J4 pin 6", flags, (int)ALRT_PIN);
    verdict("3.9", "FAIL", buf);
  } else {
    snprintf(buf, sizeof(buf), "idle high: %s, went low: %s, flag set: %s (0x%04X), released: %s",
             idleHigh ? "yes" : "NO", wentLow ? "yes" : "NO", flagged ? "yes" : "NO", flags,
             released ? "yes" : "NO");
    verdict("3.9", "FAIL", buf);
  }
}

void printReadings() {
  if (!battery.update()) {
    Serial.printf("read failed (error 0x%X)\n", battery.lastError());
    return;
  }
  const Solar2SReading &r = battery.reading();
  Serial.printf("pack %.3f V  cell %.3f V  current %+.1f mA  SoC %.1f %%  %.1f C  %s  5V %s  ALRT %s",
                r.packVoltage_V, r.cellVoltage_V, r.current_mA, r.soc_pct, r.temperature_C,
                Solar2S::stateName(r.state), battery.outputLikelyOn() ? "on" : "off",
                digitalRead(ALRT_PIN) ? "high" : "LOW");
  if (r.solar.present && r.solar.valid) {
    Serial.printf("  | panel %.2f V  %+.1f mA  %.2f W\n", r.solar.panelVoltage_V, r.solar.panelCurrent_mA,
                  r.solar.panelPower_W);
  } else if (r.solar.present) {
    Serial.println("  | panel: monitor asleep or no reading");
  } else {
    Serial.println("  | panel: monitor not found");
  }
}

void setup() {
  Serial.begin(115200);
  delay(1500);                       // time to open the Serial Monitor
  pinMode(ALRT_PIN, INPUT_PULLUP);   // the board has its own 10 k pull-up; this keeps an unwired pin high
  startupChecks();
}

void loop() {
  if (Serial.available()) {
    int c = Serial.read();
    if (c == 'a' || c == 'A') alertTest();
    else if (c == 's' || c == 'S') scanBus();
    else if (c == 'r' || c == 'R') startupChecks();
  }
  if (millis() - lastPrint >= 2000) {
    lastPrint = millis();
    printReadings();
  }
  delay(10);
}
