/*
  BasicReadings - print everything the Solar 2S board knows about its battery.

  Wiring (board connector J4 or the Qwiic port J5 -> ESP32):
      J4 pin 2  GND  -> GND
      J4 pin 4  SDA  -> GPIO 21   (ESP32 default SDA)
      J4 pin 5  SCL  -> GPIO 22   (ESP32 default SCL)
      J4 pin 1  5V   -> 5V / VIN  (optional: power the ESP32 from the board)

  Open the Serial Monitor at 115200 baud.
*/
#include <Solar2S.h>

Solar2S battery;

void setup() {
  Serial.begin(115200);
  delay(500);

  Solar2SConfig cfg;
  cfg.cellCapacity_mAh = 3000;   // <-- CHANGE THIS: capacity printed on ONE of your cells

  // SDA = 21, SCL = 22. Change them if you wired different pins.
  if (!battery.begin(Wire, 21, 22, cfg)) {
    if (!battery.isConnected()) {
      Serial.println("Fuel gauge not found! Check SDA/SCL/GND and that the battery is connected.");
      while (true) delay(1000);
    }
    // Found, but its set-up didn't finish (e.g. an I2C glitch): update() retries it.
    Serial.printf("Fuel gauge set-up incomplete (error 0x%X) - retrying in update()\n", battery.lastError());
  }
  Serial.println("Solar 2S board found.");
}

void loop() {
  if (!battery.update()) {
    Serial.println("Read failed (I2C error " + String(battery.lastError()) + ")");
    delay(1000);
    return;
  }

  char tte[16], ttf[16];
  Solar2S::formatDuration(battery.timeToEmpty_s(), tte, sizeof tte);
  Solar2S::formatDuration(battery.timeToFull_s(), ttf, sizeof ttf);

  Serial.printf("SoC %5.1f %% | %5.2f V (%4.2f V/cell) | %+7.0f mA %-11s | "
                "%4.0f/%4.0f mAh | empty in %s | full in %s | %4.1f C | "
                "%.2f cycles | health %3.0f %% | 5V out %s\n",
                battery.stateOfCharge(), battery.packVoltage(), battery.cellVoltage(),
                battery.averageCurrent_mA(), Solar2S::stateName(battery.state()),
                battery.remaining_mAh(), battery.fullCapacity_mAh(), tte, ttf,
                battery.temperature_C(), battery.cycles(), battery.health_pct(),
                battery.outputLikelyOn() ? "on" : "off");
  if (battery.solar().valid)
    Serial.printf("      solar %5.2f V %5.0f mA %5.2f W | today %.2f Wh | load ~%.2f W\n",
                  battery.panelVoltage(), battery.panelCurrent_mA(), battery.panelPower_W(),
                  battery.solarEnergyToday_Wh(), battery.loadPower_W());
  else if (battery.solarPresent())
    Serial.println("      solar reading unavailable");
  delay(1000);
}
