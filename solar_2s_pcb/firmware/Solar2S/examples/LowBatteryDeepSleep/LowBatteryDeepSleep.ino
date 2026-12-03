/*
  LowBatteryDeepSleep - a solar sensor-node pattern.

  The ESP32 spends almost all its time in deep sleep (~10 µA). It wakes:
    * every WAKE_MINUTES to log the battery (and do your own work), or
    * immediately when the fuel gauge pulls its ALRT pin low because the
      battery dropped below LOW_PCT (or recovered above RECOVER_PCT).

  When the battery is low it switches into "save power" mode (longer sleeps);
  when the sun has charged it back up it switches back. The gauge does the
  watching, so the ESP32 never has to wake just to check.

  Extra wiring:  J4 pin 6 (ALRT) -> GPIO 33
  ALRT is active LOW and already pulled up to 3.3 V on the board.
  Use an RTC-capable GPIO on classic ESP32 / S2 / S3 (e.g. 25, 26, 27, 32, 33).
*/
#include <Solar2S.h>
#include "esp_sleep.h"

constexpr int      ALERT_PIN    = 33;
constexpr float    LOW_PCT      = 20;   // enter power-save below this
constexpr float    RECOVER_PCT  = 40;   // leave power-save above this
constexpr uint32_t WAKE_MINUTES = 10;   // normal wake interval
constexpr uint32_t SAVE_MINUTES = 60;   // wake interval while the battery is low

RTC_DATA_ATTR bool lowPowerMode = false;  // survives deep sleep
RTC_DATA_ATTR uint32_t bootCount = 0;

Solar2S battery;

void armAlert() {
  // Only watch for the transition we care about next, so ALRT isn't held low
  // (a held-low pin would wake the ESP32 again immediately).
  if (lowPowerMode) battery.setSocAlert(0, RECOVER_PCT);   // tell me when it's charged back up
  else              battery.setSocAlert(LOW_PCT, 255);     // tell me when it gets low
  battery.clearAlerts();
  battery.enableAlertPin(true);
}

void goToSleep() {
  uint64_t minutes = lowPowerMode ? SAVE_MINUTES : WAKE_MINUTES;
  esp_sleep_enable_timer_wakeup(minutes * 60ULL * 1000000ULL);
#if SOC_PM_SUPPORT_EXT0_WAKEUP
  esp_sleep_enable_ext0_wakeup((gpio_num_t)ALERT_PIN, 0);          // wake when ALRT goes LOW
#elif SOC_GPIO_SUPPORT_DEEPSLEEP_WAKEUP
  esp_deep_sleep_enable_gpio_wakeup(1ULL << ALERT_PIN, ESP_GPIO_WAKEUP_GPIO_LOW);  // ESP32-C3/C6
#endif
  Serial.printf("Sleeping %llu min (%s mode)\n", (unsigned long long)minutes,
                lowPowerMode ? "power-save" : "normal");
  Serial.flush();
  battery.solarPowerDown();   // INA226 solar monitor: 0.33 mA -> ~2 uA while we sleep (begin() wakes it)
  esp_deep_sleep_start();
}

void setup() {
  Serial.begin(115200);
  delay(200);
  bootCount++;

  Solar2SConfig cfg;
  cfg.cellCapacity_mAh = 3000;   // <-- your cell capacity
  if (!battery.begin(Wire, 21, 22, cfg)) {
    // Not found, or found but set-up didn't finish: either way the reading
    // can't be trusted, so sleep and try again on the next wake.
    Serial.println(battery.isConnected() ? "Gauge set-up incomplete - sleeping, will retry on wake"
                                         : "Gauge not found - sleeping anyway");
    goToSleep();
  }
  battery.update();

  bool byAlert = esp_sleep_get_wakeup_cause() == ESP_SLEEP_WAKEUP_EXT0 ||
                 esp_sleep_get_wakeup_cause() == ESP_SLEEP_WAKEUP_GPIO;
  uint16_t flags = battery.alerts();
  Serial.printf("Boot #%lu, woke by %s, SoC %.1f %%, %.2f V\n", (unsigned long)bootCount,
                byAlert ? "ALERT" : "timer/reset", battery.stateOfCharge(), battery.packVoltage());

  // Decide the mode from the alert flags AND the actual reading (covers the
  // very first boot, before any alert threshold has been armed).
  float soc = battery.stateOfCharge();
  if (!lowPowerMode && ((flags & Solar2SAlert::SocLow) || soc < LOW_PCT)) {
    Serial.println("Battery LOW -> power-save mode");
    lowPowerMode = true;
  } else if (lowPowerMode && ((flags & Solar2SAlert::SocHigh) || soc > RECOVER_PCT)) {
    Serial.println("Battery recovered -> normal mode");
    lowPowerMode = false;
  }

  if (!lowPowerMode) {
    // ---- your normal work goes here (read sensors, send data, ...) ----
  }

  armAlert();
  goToSleep();
}

void loop() {}  // never reached
