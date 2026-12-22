# Solar 2S

**An open-hardware solar charger for 2-cell (2S) Li-ion packs, with a fuel gauge, a solar power monitor and a 5 V / 2 A output, plus an ESP32 library that reads it all over I²C.**

Connect a "12 V" solar panel and a 7.4 V battery pack. The board charges the pack from the sun, reports battery % and the panel's watts, and powers your project from a steady 5 V that switches off before the pack runs flat. It suits off-grid sensors, trail cameras, weather stations and other ESP32 projects that live outdoors.

![Board top view](solar_2s_pcb/renders/board_top.png)

> **Branch `board-v2`:** the schematics on this branch are for board v2, which is not laid out or built yet. Everything else here describes the v1.0 boards. See [docs/BOARD_V2.md](docs/BOARD_V2.md).

## What it does

| Block | Chip | What you get |
|---|---|---|
| Solar charger | CN3722 (MPPT) | Charges a 2S Li-ion pack at 1.54 A from a 12 V panel. It keeps the panel near its best operating voltage (17.5 V), so it harvests more power than a plain charger |
| Fuel gauge | MAX17261 (I²C `0x36`) | Battery %, voltage, current, mAh left, time-to-empty / time-to-full, cycle count, health |
| Solar monitor | INA226 (I²C `0x40`) | Panel volts, amps, watts, and energy harvested per day |
| 5 V output | LMR33620 buck | 5.0 V at up to 2 A. Turns off below 6.0 V (3.0 V/cell) and back on above 6.55 V, so the pack is never over-drained |
| Connections | | Screw terminals for the panel and 5 V output, JST XH for the battery, a 6-pin header and two Qwiic / STEMMA QT sockets for I²C (plug in a controller and daisy-chain a sensor) |

The board is 100 × 70 mm with 2 layers, and is designed for **JLCPCB assembly**: every part in the BOM has an LCSC part number.

## What's in this repository

| Folder | Contents |
|---|---|
| [`solar_2s_pcb/`](solar_2s_pcb/README.md) | **The board.** KiCad project, ready-to-order fab files (Gerbers, BOM, pick-and-place), schematic PDFs, and the Python scripts that generate the whole design. Start with its README for specs, battery requirements, ordering steps and bring-up tests |
| [`docs/`](docs/TEST_PLAN.md) | Documentation schematic (PDF and KiCad source), bench test plan, next-revision notes, the board v2 changes and a datasheet for every part |
| [`Solar2S/`](Solar2S/README.md) | **The ESP32 Arduino / PlatformIO library**, with examples: basic readings, alert interrupts, deep-sleep sensor node, solar statistics, and a Wi-Fi web dashboard |
| `solar_2s_pcb/firmware/Solar2S/` | A second, identical copy of the library that ships with the board files |
| [`docker/esp32-test/`](docker/esp32-test/README.md) | Docker set-up that runs the library's host tests, compiles every example for ESP32, S3 and C3, and builds a bench-test firmware for stage 3 of the test plan |
| [`WEBDASHBOARD_SPLIT.md`](WEBDASHBOARD_SPLIT.md) | Notes on moving the WebDashboard example into its own project |

## Getting started

**1. Order the board.** Upload `solar_2s_pcb/fab/solar_2s_gerbers.zip` to JLCPCB, then `fab/solar-2s-8147-BOM.csv` and `fab/solar-2s-8147-CPL.csv` for assembly. These are the files the released revision was ordered with. They cover the 64 SMT parts. The through-hole connectors (J1–J4) aren't in them, so solder those yourself. Full steps are in the [board README](solar_2s_pcb/README.md#ordering-jlcpcb-example-other-fabs-are-similar).

**2. Pick a battery.** Use a 2S Li-ion pack **with its own protection BMS**. Check the pack lead's polarity against J2 (pin 1 = +) before plugging in. This board revision doesn't sense battery temperature, so charge the pack only within its rated temperature range (typically 0–45 °C).

**3. Read it from an ESP32.** Install the `Solar2S` library, wire SDA/SCL (or use a Qwiic cable), and:

```cpp
#include <Solar2S.h>
Solar2S battery;

void setup() {
  Serial.begin(115200);
  Solar2SConfig cfg;
  cfg.cellCapacity_mAh = 3000;        // capacity of ONE cell in your pack
  battery.begin(Wire, 21, 22, cfg);   // SDA, SCL pins
}

void loop() {
  battery.update();
  Serial.printf("%.1f %%  %.2f V  %.0f mA\n",
                battery.stateOfCharge(), battery.packVoltage(), battery.averageCurrent_mA());
  delay(1000);
}
```

## Building it yourself

- **Parts from DigiKey or Seeed Fusion:** run `python3 solar_2s_pcb/scripts/export_fab.py --bom-only` (no KiCad needed). It writes `solar_2s_pcb/fab/BOM.csv` with every part, including the connectors, plus DigiKey part numbers and Seeed Fusion MPN / Open Parts Library columns. Where DigiKey doesn't stock the exact part, the BOM names a same-spec substitute. The one exception is the CN3722 charger chip, which you'll need to get from LCSC.
- **Datasheets** for every part are in [`docs/datasheets/`](docs/datasheets/README.md).
- **Changing the design:** start with `solar_2s_pcb/scripts/design.py` and the build instructions in the board README. The KiCad files describe the released boards exactly; read the board README before re-running the generators. Known items for the next revision are in [`NEXT_REVISION.md`](docs/NEXT_REVISION.md), and the bench test plan is [`TEST_PLAN.md`](docs/TEST_PLAN.md). A documentation schematic of the as-built board is in [`docs/Solar2S_schematic.pdf`](docs/Solar2S_schematic.pdf).

## Status

This is a hobby project. The current board revision (silkscreen "v1.0") has been **released to production** as JLCPCB order 8147, and the files in `solar_2s_pcb/` describe those boards. The main chips' wiring has been checked against their datasheets, but the boards **haven't been tested on real hardware yet**. Follow the bring-up steps in the board README before trusting one with a battery outdoors. Start with a current-limited bench supply, then use a real pack.

## License

MIT. See [`Solar2S/LICENSE`](Solar2S/LICENSE).
