/*
  AlertInterrupt - let the fuel gauge tap the ESP32 on the shoulder.

  Instead of polling, the gauge pulls ALRT low when:
    * state of charge changes by 1 %          (great for updating a display)
    * the battery drops below 15 %
    * the pack discharges harder than 1.9 A   (5 V output near its limit)
  The interrupt only sets a flag; the real work happens in loop().

  Extra wiring:  J4 pin 6 (ALRT) -> GPIO 4  (any input-capable GPIO works)
*/
#include <Solar2S.h>

constexpr int ALERT_PIN = 4;
Solar2S battery;
volatile bool alertFired = false;

void IRAM_ATTR onAlert() { alertFired = true; }   // keep ISRs tiny

void setup() {
  Serial.begin(115200);
  Solar2SConfig cfg;
  cfg.cellCapacity_mAh = 3000;   // <-- your cell capacity
  if (!battery.begin(Wire, 21, 22, cfg)) {
    if (!battery.isConnected()) { Serial.println("Gauge not found"); while (true) delay(1000); }
    Serial.println("Gauge set-up incomplete - update() will retry");
  }

  battery.disableAllAlertThresholds();
  battery.setSocAlert(15);               // below 15 %
  battery.setCurrentAlert(1900, 2000);   // discharge > 1.9 A, charge > 2.0 A
  battery.enableSocChangeAlert(true);    // every 1 % step
  battery.clearAlerts();
  battery.enableAlertPin(true);
  battery.attachAlertInterrupt(ALERT_PIN, onAlert);
  Serial.println("Waiting for alerts...");
}

void loop() {
  if (alertFired) {
    alertFired = false;
    uint16_t a = battery.alerts();
    battery.update();
    Serial.printf("ALERT 0x%04X  SoC %.1f %%  %.0f mA\n", a, battery.stateOfCharge(), battery.current_mA());
    if (a & Solar2SAlert::SocChanged1)   Serial.println("  -> SoC changed by 1 %");
    if (a & Solar2SAlert::SocLow)        Serial.println("  -> battery LOW");
    if (a & Solar2SAlert::DischargeHigh) Serial.println("  -> heavy load on the 5 V output");
    if (a & Solar2SAlert::ChargeHigh)    Serial.println("  -> charge current above limit");
    battery.clearAlerts(a);              // release the ALRT pin
  }
  delay(10);
}
