# Moving WebDashboard into its own project

The `WebDashboard` example is moving out of the Solar2S library into a separate project.
This guide lists what to move, what to edit in the library afterwards, and what the new project needs.

> **Two copies of the library.** This folder holds the library twice:
> `Solar2S/` and `solar_2s_pcb/firmware/Solar2S/`. They are currently identical.
> Make every change below in **both**, or delete one copy and keep the other as the only source.

## 1. Files to move

| Path (in each library copy) | What it is | Action |
|---|---|---|
| `examples/WebDashboard/WebDashboard.ino` | The dashboard sketch | **Move** to the new project |
| `extras/test/mocks_esp/WiFi.h` | Host-side stub of `WiFi`, used only to compile WebDashboard off-target | **Move** (or delete) |
| `extras/test/mocks_esp/WebServer.h` | Host-side stub of `WebServer`, same purpose | **Move** (or delete) |
| `extras/test/mocks_esp/esp_sleep.h` | Stub used by **LowBatteryDeepSleep** | **Keep** in the library |

No other library file includes `WiFi.h` or `WebServer.h`. The host test suite
(`extras/test/test_solar2s.cpp`) builds with `-Imocks` only, so it doesn't use these two stubs.

## 2. Edits in the library after the move

| File | Change |
|---|---|
| `README.md`, Examples table (line 54) | Delete the `**WebDashboard**` row. Optionally add a line pointing to the new project. |
| `library.json` | No change. `"examples": ["examples/*/*.ino"]` picks up whatever is left. |
| `library.properties`, `keywords.txt` | No change. Neither mentions WebDashboard. |
| `extras/pio-check/` | No change. It only builds BasicReadings. |
| Version | Optional: bump to `1.1.1` in `library.json` and `library.properties`. |

PowerShell, run from this folder (`...\Embedded & Gadgets\Solar2S`), with the new project at
`..\Solar2S-WebDashboard` as an example location:

```powershell
$new = "..\Solar2S-WebDashboard"
New-Item -ItemType Directory -Force "$new\src", "$new\test\mocks" | Out-Null
Move-Item "Solar2S\examples\WebDashboard\WebDashboard.ino" "$new\src\main.cpp"
Move-Item "Solar2S\extras\test\mocks_esp\WiFi.h", "Solar2S\extras\test\mocks_esp\WebServer.h" "$new\test\mocks\"
Remove-Item "Solar2S\examples\WebDashboard"
# second copy: identical, so just delete it
Remove-Item -Recurse "solar_2s_pcb\firmware\Solar2S\examples\WebDashboard"
Remove-Item "solar_2s_pcb\firmware\Solar2S\extras\test\mocks_esp\WiFi.h", "solar_2s_pcb\firmware\Solar2S\extras\test\mocks_esp\WebServer.h"
```

If you rename the sketch to `main.cpp` for PlatformIO, add `#include <Arduino.h>` as its first line.
For the Arduino IDE, keep it as `WebDashboard/WebDashboard.ino` instead.

## 3. Setting up the new project (PlatformIO)

```
Solar2S-WebDashboard/
├── platformio.ini
├── src/main.cpp            (was WebDashboard.ino)
├── include/secrets.h       (Wi-Fi name/password; add to .gitignore)
└── test/mocks/             (WiFi.h, WebServer.h, only if you want host builds)
```

```ini
[env:esp32dev]
platform  = espressif32@6.13.0      ; pin it: this PC also has 55.x (core 3.x) installed
board     = esp32dev
framework = arduino
monitor_speed = 115200
lib_deps  = symlink://../Solar2S/Solar2S   ; path to ONE copy of the library
```

**Pin the platform version.** An unpinned `platform = espressif32` picks whichever version is
installed, and this PC currently has both 6.13.0 (Arduino core 2.x) and 55.03.311 (core 3.x).

### Things to fix on the way

1. **The library doesn't compile on Arduino-ESP32 core 2.x yet.** ESP-IDF defines its own `STATUS`
   type, which clashes with `max17261::STATUS` because of `using namespace max17261;` in
   `Solar2S.cpp`. The fix is to write `max17261::STATUS` at the 9 places it's used.
   Tested: with that change, all remaining examples build for esp32dev and esp32-c3.
2. **Wi-Fi credentials are hard-coded** (`WIFI_SSID` / `WIFI_PASS`). Move them to
   `include/secrets.h` and keep that file out of git.
3. `setup()` waits forever for Wi-Fi (`while (WiFi.status() != WL_CONNECTED)`). Add a timeout
   or a reconnect in `loop()` if the board must keep logging when the network is down.

## 4. What the dashboard uses from Solar2S

These are the library calls the new project depends on. They are the API to keep stable,
or to update together:

- `Solar2S`, `Solar2SConfig::cellCapacity_mAh`, `begin(Wire, 21, 22, cfg)`
- `update()`, called from `/api` and also every 2 s in `loop()` so solar energy keeps integrating
- `reading()`, which returns a `Solar2SReading`: `valid`, `soc_pct`, `packVoltage_V`, `cellVoltage_V`,
  `avgCurrent_mA`, `remaining_mAh`, `fullCapacity_mAh`, `timeToEmpty_s`, `timeToFull_s`,
  `temperature_C`, `cycles`, `health_pct`, `state`, `alerts`
- `reading().solar`, which returns a `Solar2SSolar`: `present`, `panelVoltage_V`, `panelCurrent_mA`,
  `panelPower_W`, `todayEnergy_Wh`, `todayPeakPower_W`, `todaySunMinutes`,
  `yesterdayEnergy_Wh`, `lifetimeEnergy_Wh`, `loadPower_W`
- `Solar2S::formatDuration()`, `Solar2S::stateName()`, `outputLikelyOn()`

## 5. `/api` JSON fields (for Node-RED / Home Assistant)

`GET http://<ip>/api` returns one object:

| Field | Unit / type |
|---|---|
| `valid` | bool: gauge read OK |
| `soc_pct` | % |
| `pack_v`, `cell_v` | V |
| `current_ma` | mA, averaged; + charging, − discharging |
| `remaining_mah`, `full_mah` | mAh |
| `time_to_empty`, `time_to_full` | text, e.g. `"3h 25m"` or `"--"` |
| `tte_s`, `ttf_s` | seconds, −1 = not applicable |
| `temp_c` | °C (gauge chip temperature) |
| `cycles` | equivalent full cycles |
| `health_pct` | % of rated capacity |
| `state` | `charging` / `discharging` / `idle` / `full` / `unknown` |
| `output_on` | bool: 5 V output likely on |
| `alerts` | gauge Status alert bits (number) |
| `solar_present` | bool: INA226 fitted |
| `solar_v`, `solar_ma`, `solar_w` | panel V / mA / W |
| `solar_today_wh`, `solar_peak_w`, `sun_min` | today's energy, peak power, minutes of sun |
| `solar_yesterday_wh`, `solar_lifetime_wh` | Wh |
| `load_w` | W, an **estimate** (solar × 90% − battery power) |

If you change these names in the new project, update anything that reads them as well.

## 6. Checklist

- [ ] WebDashboard sketch moved into the new project
- [ ] `WiFi.h` / `WebServer.h` stubs moved or deleted; `esp_sleep.h` kept
- [ ] WebDashboard row removed from `README.md` in both library copies, or one copy deleted
- [ ] `STATUS` fix applied in the library
- [ ] New project builds with `pio run`, and `/api` returns JSON on the device
- [ ] Wi-Fi credentials moved to an ignored `secrets.h`
