# Solar 2S

**An open-hardware solar charger for 2-cell (2S) Li-ion packs, with a fuel gauge, a solar power monitor and a 5 V / 2 A output, plus an ESP32 library that reads it all over I²C.**

Connect a "12 V" solar panel and a 7.4 V battery pack. The board charges the pack from the sun, reports battery % and the panel's watts, and powers your project from a steady 5 V that switches off before the pack runs flat. It suits off-grid sensors, trail cameras, weather stations and other ESP32 projects that live outdoors.

![Board top view](solar_2s_pcb/renders/board_top.png)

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
| [`solar_2s_pcb/`](solar_2s_pcb/README.md) | **The board.** KiCad project, ready-to-order fab files (Gerbers, BOM, pick-and-place), schematic PDF, datasheets, and the Python scripts that generate the whole design. Start with its README for specs, battery requirements, ordering steps and bring-up tests |
| [`Solar2S/`](Solar2S/README.md) | **The ESP32 Arduino / PlatformIO library**, with examples: basic readings, alert interrupts, deep-sleep sensor node, solar statistics, and a Wi-Fi web dashboard |
| `solar_2s_pcb/firmware/Solar2S/` | A second, identical copy of the library that ships with the board files |
| [`WEBDASHBOARD_SPLIT.md`](WEBDASHBOARD_SPLIT.md) | Notes on moving the WebDashboard example into its own project |

## Getting started

**1. Order the board.** Upload `solar_2s_pcb/fab/solar_2s_gerbers.zip` to JLCPCB, then `fab/BOM.csv` and `fab/CPL.csv` for assembly. J1–J4 and J7 are through-hole. Select through-hole assembly or solder them yourself. Full steps are in the [board README](solar_2s_pcb/README.md#ordering-jlcpcb-example-other-fabs-are-similar).

**2. Pick a battery.** Use a 2S Li-ion pack **with its own protection BMS**. Check the pack lead's polarity against J2 (pin 1 = +) before plugging in. Connect a compatible 10 kΩ pack-mounted NTC to J7 for charging and verify its cutoff temperatures against the pack specification.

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

- **Parts from DigiKey:** the BOM also has DigiKey part numbers, for a hand-built board. Where DigiKey doesn't stock the exact part, the BOM names a same-spec substitute. The one exception is the CN3722 charger chip, which you'll need to get from LCSC.
- **Datasheets** for every part are in [`solar_2s_pcb/docs/datasheets/`](solar_2s_pcb/docs/datasheets/README.md).
- **Changing the design:** start with `solar_2s_pcb/scripts/design.py` and the build instructions in the board README. This revision was regenerated and checked with KiCad 10.

## Status

This is a hobby project. The main chips' wiring has been checked against their datasheets (a full parts review is in progress), but the board **hasn't yet been built and tested on real hardware**. Follow the bring-up steps in the board README (bench supply with a current limit first, then a real pack) before trusting it with a battery outdoors.

## License

MIT. See [`Solar2S/LICENSE`](Solar2S/LICENSE).
