# Solar2S — ESP32 library for the Solar 2S charger board

Read your battery from an ESP32 in three lines: state of charge, voltage, current, remaining mAh, time-to-empty / time-to-full, temperature, cycle count and battery health. The library also handles the board's alert pin (including waking the ESP32 from deep sleep), and backs up what the fuel gauge learns about your battery to ESP32 flash.

From the board's **INA226 solar monitor** it also reports the solar panel's voltage, current and watts, the **energy harvested per day**, peak power, minutes of sun, and an estimate of how much power your load is using.

The board reports through a **MAX17261** fuel gauge on I²C address **0x36**, and an **INA226** solar monitor at **0x40**. Both share the same two wires. The library is pre-set for this board (10 mΩ sense resistor, 2 cells, 1.54 A charger, 6.0 V cut-off). The only setting you must give it is **your cell capacity**.

## Install
* **Arduino IDE:** copy the `Solar2S` folder into the `libraries` folder of your sketchbook and restart the IDE. Or zip the folder and use *Sketch → Include Library → Add .ZIP Library…*.
* **PlatformIO:** copy the `Solar2S` folder into your project's `lib/` folder, or add `lib_deps = symlink://path/to/Solar2S`.

It runs on any ESP32 (classic, S2, S3, C3, C6) with the Arduino core 2.x or 3.x. It also compiles on other Arduino boards, minus the flash backup.

## Wiring
| Board (J4 header) | ESP32 |
|---|---|
| pin 1 — 5V | 5V / VIN (optional: run the ESP32 from the board) |
| pin 2 — GND | GND |
| pin 4 — SDA | GPIO 21 (or any pin, pass it to `begin`) |
| pin 5 — SCL | GPIO 22 |
| pin 6 — ALRT | any input GPIO (only for the alert examples) |

Or plug a **Qwiic / STEMMA QT** cable into J5 or J6 (3.3 V, GND, SDA, SCL). The two sockets are wired in parallel, so one can go to your ESP32 and the other on to a Qwiic sensor. The board already has the I²C pull-ups, so you don't need to add any.

The Qwiic sockets' 3.3 V comes from the board's small regulator, which can supply about **45 mA** in total to whatever is plugged in. That's plenty for sensors. Most ESP32 boards put their own 3.3 V on their Qwiic socket, so a standard cable would tie the two regulators' outputs together. For such a board, **remove the cable's red wire** (or tape it off). If you're wiring by hand from the J4 header, connect only GND, SDA and SCL, plus 5 V if the board should power the ESP32. Never connect the ESP32's 3.3 V pin to J4 pin 3.

## Quick start
```cpp
#include <Solar2S.h>
Solar2S battery;

void setup() {
  Serial.begin(115200);
  Solar2SConfig cfg;
  cfg.cellCapacity_mAh = 3000;        // capacity of ONE cell
  battery.begin(Wire, 21, 22, cfg);   // SDA, SCL
}

void loop() {
  battery.update();                   // read everything (~3 ms)
  Serial.printf("%.1f %%  %.2f V  %.0f mA  %s\n",
                battery.stateOfCharge(), battery.packVoltage(),
                battery.averageCurrent_mA(), Solar2S::stateName(battery.state()));
  delay(1000);
}
```

## Examples
| Example | What it shows |
|---|---|
| **BasicReadings** | Every value, once a second, on the Serial Monitor |
| **AlertInterrupt** | The gauge interrupts the ESP32 on each 1 % step, on low battery, and on heavy load. No polling |
| **LowBatteryDeepSleep** | A solar sensor-node pattern: deep sleep, wake on a timer **or** the ALRT pin, with an automatic power-save mode when the battery is low |
| **SolarStats** | Panel volts / amps / watts, sun-limited vs battery-limited, Wh today / yesterday / lifetime, load estimate |
| **WebDashboard** | A live battery + solar page over Wi-Fi, plus a `/api` JSON endpoint for Home Assistant / Node-RED |

## What you get
| Call | Meaning |
|---|---|
| `stateOfCharge()` | 0–100 % |
| `packVoltage()` / `cellVoltage()` | volts (pack = both cells) |
| `current_mA()` / `averageCurrent_mA()` | **+ = charging**, − = discharging |
| `remaining_mAh()` / `fullCapacity_mAh()` | charge left / what a full charge holds (learned over time) |
| `timeToEmpty_s()` | seconds until the **5 V output cuts off** (−1 if not discharging) |
| `timeToFull_s()` | seconds until charged (−1 if not charging) |
| `state()` | `Charging`, `Discharging`, `Idle`, `Full`, `Unknown` |
| `outputLikelyOn()` | mirrors the hardware cut-off (off < 6.02 V, on > 6.55 V) |
| `temperature_C()` | gauge chip temperature (the board has no thermistor) |
| `cycles()` / `health_pct()` | full-cycle count / learned capacity vs. rated |
| `reading()` | everything above in one struct |

## Solar statistics
| Call | Meaning |
|---|---|
| `solarPresent()` | INA226 found at 0x40. If it doesn't answer, this is false and the battery readings still work |
| `solar().valid` | The latest update captured a live panel reading. If false, the instantaneous fields are zero and the energy totals are retained |
| `panelVoltage()` / `panelCurrent_mA()` / `panelPower_W()` | what the panel is delivering into the charger right now |
| `solar().producing` | power above 0.1 W |
| `solar().atMaxPowerPoint` | the charger is holding the panel at ~17.9 V: **more sun would mean more power** (sun-limited). Producing but *not* at the MPP means the battery doesn't need more (battery-limited) |
| `solarEnergyToday_Wh()` / `solarPeakToday_W()` / `sunMinutesToday()` | today's harvest |
| `solar().yesterdayEnergy_Wh` / `lifetimeEnergy_Wh` / `days` | history (lifetime is saved to flash once a day) |
| `solar().batteryPower_W` | + into the battery, − out of it |
| `loadPower_W()` | **estimate** of what your 5 V load (plus the board) is drawing: solar × 90 % charger efficiency − battery power |
| `startNewDay()` | roll the daily totals over yourself (e.g. at midnight from NTP) |

Energy is added up inside `update()`, using the average of each pair of samples, so call `update()` every 1–10 s while you want it counted. Gaps longer than 60 s are skipped, not guessed. A new "day" starts automatically when the sun returns after 3+ hours of darkness. **Power:** the INA226 draws 0.33 mA while measuring. `update()` puts it to sleep automatically below 6.10 V (just before the 5 V cut-off) and wakes it above 6.35 V. Call `solarPowerDown()` before ESP32 deep sleep (the deep-sleep example does). In deep-sleep projects, keep `battery.solar()` in `RTC_DATA_ATTR` memory and hand it back with `restoreSolarStats()` after waking. Energy is only counted while awake.

## Alerts
```cpp
battery.setSocAlert(20);              // below 20 %
battery.setVoltageAlert(6.4);         // pack below 6.4 V
battery.setCurrentAlert(1900, 1700);  // discharge > 1.9 A or charge > 1.7 A (40 mA steps)
battery.setTemperatureAlert(-10, 60);
battery.enableSocChangeAlert(true);   // every 1 %
battery.enableAlertPin(true);
// ...later
uint16_t a = battery.alerts();
if (a & Solar2SAlert::SocLow) { /* ... */ }
battery.clearAlerts(a);
```
ALRT is active-low and stays low while a condition is true. Arm only the transition you care about next, as the deep-sleep example does, so it doesn't keep waking the ESP32.

## How it works (the short version)
* **Setup:** on power-up the MAX17261 forgets its settings (its *POR* flag is set). `begin()` then runs Analog Devices' "EZ config" sequence from their host software guide (UG6595): wait for the chip to be ready, then write your capacity, the charge-termination current and the empty voltage, then load the model. If the gauge was already running, `begin()` leaves it alone, so it keeps everything it has learned. `update()` checks POR every time, so unplugging the battery is handled automatically.
* **When set-up fails:** every setting is read back to confirm it. `begin()` returns false either when the gauge doesn't answer or when its set-up didn't finish; `isConnected()` tells the two apart. After a failed set-up, `update()` returns false and retries it every 10 s (`Solar2S::CONFIG_RETRY_MS`). `lastError()` says why: a Wire error code (1–5, or 0xFF for a short read), `Solar2SError::VerifyMismatch` (a setting didn't stick), `Solar2SError::Timeout` (the gauge didn't finish starting or loading its model) or `Solar2SError::ConfigPending` (waiting to retry).
* **Learning:** the gauge refines its picture of your battery as it cycles. Every 64 % of charge throughput (ADI's recommendation), the library copies the learned values into ESP32 flash, and restores them after a power loss. If you fit a new battery, call `eraseLearnedData()`. Changing `cellCapacity_mAh` also ignores old data automatically.
* **Units:** register LSBs come from the datasheet. Capacity is 5 µVh/R_sense (0.5 mAh on this board), current is 1.5625 µV/R_sense (0.156 mA), cell voltage is 78.125 µV, times are 5.625 s, and SoC/temperature are 1/256.

## Testing
`extras/test` holds a host-side test suite. A simulated MAX17261 checks every configuration value, unit conversion, alert encoding and the save/restore sequence, plus a simulated INA226 for the solar maths: 147 checks in all, with no hardware needed:
```
cd extras/test
g++ -std=c++17 -Imocks -I../../src test_solar2s.cpp ../../src/Solar2S.cpp -o t && ./t
```
`extras/pio-check` compiles the library against the real ESP32 core for ESP32, S3 and C3: `pio run -d extras/pio-check`.

## License
MIT
