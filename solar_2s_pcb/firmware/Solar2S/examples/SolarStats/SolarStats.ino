/*
  SolarStats - what is the solar panel actually doing?

  Needs the board revision with the INA226 solar monitor (U5, I2C address 0x40).
  Prints every 5 s:
    * panel voltage, current and power
    * whether the charger is holding the panel at its maximum power point
      ("sun-limited") or the battery doesn't need more ("battery-limited")
    * energy harvested today, peak power, minutes of sun, yesterday's total
    * how much power your load is using (estimate)

  A "day" starts when the sun returns after 3+ hours of darkness. If your ESP32
  knows the real time (NTP), call battery.startNewDay() at midnight instead.

  Wiring: same as BasicReadings (GND, SDA -> 21, SCL -> 22).
*/
#include <Solar2S.h>

Solar2S battery;

void setup() {
  Serial.begin(115200);
  delay(500);
  Solar2SConfig cfg;
  cfg.cellCapacity_mAh = 3000;   // <-- your cell capacity
  if (!battery.begin(Wire, 21, 22, cfg)) {
    if (!battery.isConnected()) {
      Serial.println("Fuel gauge not found - check wiring");
      while (true) delay(1000);
    }
    Serial.println("Fuel gauge set-up incomplete - update() will retry");
  }
  if (!battery.solarPresent())
    Serial.println("No INA226 at 0x40: this board revision has no solar monitor.");
}

void loop() {
  static uint32_t lastPrint = 0;
  battery.update();                       // call often: energy is integrated between calls

  if (millis() - lastPrint >= 5000 && battery.solarPresent()) {
    lastPrint = millis();
    const Solar2SSolar &s = battery.solar();
    if (!s.valid) {
      Serial.println("Solar reading unavailable");
    } else {
      const char *why = !s.producing       ? "dark"
                      : s.atMaxPowerPoint  ? "sun-limited (at max power point)"
                                           : "battery-limited (charger needs less)";
      Serial.printf("Panel %5.2f V  %5.0f mA  %5.2f W  [%s]\n",
                    s.panelVoltage_V, s.panelCurrent_mA, s.panelPower_W, why);
      Serial.printf("  Today: %.2f Wh, peak %.2f W, %.0f min of sun | yesterday %.2f Wh | lifetime %.1f Wh (%lu days)\n",
                    s.todayEnergy_Wh, s.todayPeakPower_W, s.todaySunMinutes,
                    s.yesterdayEnergy_Wh, s.lifetimeEnergy_Wh, (unsigned long)s.days);
      Serial.printf("  Battery %+.2f W (%s, %.1f %%) | load ~%.2f W\n",
                    s.batteryPower_W, Solar2S::stateName(battery.state()),
                    battery.stateOfCharge(), s.loadPower_W);
    }
  }
  delay(1000);
}
