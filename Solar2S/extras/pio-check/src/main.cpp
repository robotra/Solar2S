// Copy of examples/BasicReadings for the compile check.
#include <Arduino.h>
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
    Serial.println("Fuel gauge not found! Check SDA/SCL/GND and that the battery is connected.");
    while (true) delay(1000);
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
  delay(1000);
}
