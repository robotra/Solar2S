# Next board revision: open items

The current revision (silkscreen "v1.0", JLCPCB order 8147) has been released to
production, so these items were not changed on it. Each one is a candidate for the
next revision. None of them stops the released board from working within its
stated limits.

Commit `32d1f5c` already has a layout with the pack NTC
input, the Kelvin R1 and the U4 via change below. That layout was never ordered.
It is a starting point for the next revision, not a record of the built boards.

## Hardware

| Item | What happens now | Possible fix |
|---|---|---|
| Battery temperature sensing | R7, a fixed 10 kΩ, holds the CN3722 TEMP pin at its 25 °C point, so charging never stops for temperature. The pack must be charged within its temperature range by the user, and its BMS is the only protection. | Replace R7 with a 2-pin connector for a pack-mounted 10 kΩ NTC (JST PH, B2B-PH-K-S, was J7 in `32d1f5c`). An open or shorted sensor then inhibits charging. |
| Charge-current sense (R1) | The CN3722 CSP and BAT pins connect to the `CHG_CSP` and `VBAT` pours near R1, not to R1's lands, so copper resistance in the pours adds to the 0.13 Ω reading. | 4-terminal (Kelvin) R1 land pattern with separate sense traces to U1 pins 13 and 14. |
| U4 thermal vias | KiCad's `Texas_HSOP-8-1EP_3.9x4.9mm_P1.27mm_ThermalVias` footprint puts the eight vias inside the exposed-pad paste and mask openings, so solder can wick through them. | Move the vias outside the paste and mask openings, or tent/plug them. |
| U5 footprint name | U5 uses `Package_SO:VSSOP-10_3x3mm_P0.5mm`, which KiCad 10's library no longer has. ERC and DRC report this as a library warning; the board itself is unaffected. | Use `Package_SO:TSSOP-10_3x3mm_P0.5mm`, then check the JLC rotation for `C49851` again. |
| R3 tolerance | R3 is 1 % (R2 is 0.1 %), so the calculated worst-case CV is 8.30 V instead of about 8.25 V. | Use a 0.1 % part for R3 as well. |
| Panel connected backwards (J1) | The input TVS conducts in the forward direction and holds the panel node at about −0.8 V. The INA226 (U5) inputs and VBUS are then below their −0.3 V absolute maximum, so U5 is likely damaged. | Put the reverse-blocking diode ahead of the INA226 shunt, or add a series P-FET at the panel input. |
| Battery connected backwards (J2) | Nothing blocks reverse current from the pack. | Reverse-battery P-FET (ideal-diode style) after F1. |
| 3.3 V rail after the 6.0 V cut-off | The 5 V output turns off, but the 3.3 V rail, the Qwiic ports (J5, J6) and the I2C pull-ups stay powered from the pack. A host attached to the pull-ups can be back-powered, and the pack keeps discharging. | Switch the 3.3 V loads with the same enable as the 5 V output, or add a load switch for the Qwiic ports. |
| 3.3 V budget | The MCP1703 (U3) is rated 250 mA, but in SOT-23 with up to 8.3 V in, heat limits it to about 50 mA, shared by the gauge, the INA226 and anything on the Qwiic ports. | Use a larger LDO package or a small buck regulator. |

## Fabrication files

| Item | Detail |
|---|---|
| Where the 8147 files came from | The ordered Gerbers in `fab/solar_2s_gerbers.zip` were plotted on 2026-12-03 13:03 UTC by KiCad 10.0.7 on Ubuntu 24.04 with X2 attributes on, so not by `export_fab.py` (which uses `--no-x2`). They match the layout of commit `6e369a2` with the zones refilled, the "5V 2A OUT" label changed to "5V OUT", and `--subtract-soldermask`. Gerbers exported from the current `solar_2s.kicad_pcb` are geometrically identical to them on every layer and drill file. `solar_2s_pcb/scripts/check_release.py` repeats this check. For the next release, make all order files with `export_fab.py`, commit them before ordering, and run `check_release.py --order <number>` on the files as uploaded. |
| Released files vs. `export_fab.py` | The production order used `fab/solar-2s-8147-BOM.csv` and `fab/solar-2s-8147-CPL.csv`, which cover only the SMT parts. `export_fab.py` writes `fab/BOM.csv` and `fab/CPL.csv` instead, with all connectors and with Seeed and DigiKey columns, plus a Seeed CPL zip. It also overwrites `fab/solar_2s_gerbers.zip`. |
| DigiKey numbers for R2 and R3 | The as-built R2 (YAGEO RT0603BRD0724K9L) and R3 (RS-03K1052FT) haven't been looked up on DigiKey. Run `scripts/digikey_lookup.py` with API keys to fill them in. |

## After the boards arrive

Record anything found during [TEST_PLAN.md](TEST_PLAN.md) here, so the next
revision starts from measured results.
