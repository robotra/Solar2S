# Solar 2S Li-ion Charger + Fuel Gauge + 5 V / 2 A

A 100 × 70 mm, 2-layer KiCad board that:

1. **Takes a 12 V solar panel** (MPPT-tracked, 28 V max) and **charges a 2-cell (2S) Li-ion pack** at up to 1.5 A.
2. **Reports state of charge** (%, mAh, voltage, current, time-to-empty/full) over **I²C** (address `0x36`), on a 2.54 mm header and two Qwiic/STEMMA QT connectors (J5, J6; wired in parallel so you can daisy-chain sensors).
3. **Measures the solar panel** with a TI INA226 power monitor (I²C `0x40`, same bus): panel volts, amps, watts and energy per day.
4. **Outputs a steady 5 V at up to 2 A**, and shuts off automatically at 6.0 V (3.0 V per cell) so the pack is never over-drained.

Use a 7.4 V nominal 2S Li-ion pack with its own protection BMS. The charger is set to 1.54 A and 8.15 V in constant-voltage mode. The CN3722 and resistor tolerances give a calculated maximum of 8.30 V. Check that the pack accepts that charge current and voltage. **This revision has no battery temperature sensing.** A fixed 10 kΩ resistor (R7) holds the charger's TEMP pin at its 25 °C point, so the charger never stops for temperature. Charge only within the pack's temperature range, and rely on the pack's BMS for its own temperature protection.

![top](renders/board_top.png)

> **Branch `board-v2`:** on this branch `scripts/design.py`, `solar_2s.kicad_sch`, `build/schematic.pdf` and the documentation schematic are **board v2**, which is a schematic only: no layout, not built, nothing measured. The layout (`solar_2s.kicad_pcb`), `fab/`, `renders/` and the rest of this README still describe the v1.0 boards. [BOARD_V2.md](../docs/BOARD_V2.md) lists the changes.

**Release status:** this revision (silkscreen "v1.0") has been released to production as JLCPCB order 8147. The layout and fab files in this folder describe the boards as built (on `main`, so do `scripts/design.py` and the schematics): Gerbers exported from `solar_2s.kicad_pcb` match the ordered `fab/solar_2s_gerbers.zip` on every layer and drill file. Changes go to the next revision; [NEXT_REVISION.md](../docs/NEXT_REVISION.md) lists the known items.

## Specs at a glance

| | Value | Set by |
|---|---|---|
| Solar input | 7.5–28 V (12 V "nominal" panel, Vmp ≈ 17.5 V) | CN3722 limits |
| MPPT set-point | 17.5 V at the panel | R4 / R5 |
| Charge current | 1.54 A (0.23 A trickle below 5.5 V, ends at ~0.15 A) | R1 = 0.13 Ω |
| Charge voltage | 8.15 V typical, 8.30 V calculated maximum | R2 (24.9 kΩ 0.1 %) / R3 (10.5 kΩ 1 %) |
| Charge temperature | Not sensed: TEMP is held at the 25 °C point | R7 (fixed 10 kΩ) |
| 5 V output | 5.02 V, 2 A peak / **1.8 A continuous** (LMR33620), 400 kHz buck | R19 / R20 |
| Low-battery cutoff | off < 6.02 V, back on > 6.55 V | R17 / R18 |
| Fuel gauge | MAX17261 ModelGauge m5 EZ, 10 mΩ low-side sense | R10, R11–R13 |
| Solar monitor | INA226, 10 mΩ high-side shunt between J1 and D1: 250 µA / 1.25 mV resolution, 0–36 V | R22, U5 |
| Battery fuse | 7 A very-fast | F1 |
| Battery drain with 5 V off | ≈ 0.3 mA, estimated from datasheet figures and not yet measured: charge-voltage divider R2/R3 ≈ 170 µA, MPPT divider R4/R5 ≈ 35 µA (fed through Q1's body diode), buck in standby ≈ 25 µA, D1/D2 leakage ≈ 20 µA, gauge ≈ 15 µA, and the other dividers, LDO and charger BAT pin ≈ 30 µA. The CN3722 supply pin's sleep current is not specified and adds to this | ≈ 7 % of a 3000 mAh pack per month, so unplug the pack for storage. The INA226 draws 0.33 mA while measuring; the library puts it to sleep before the cut-off and before deep sleep |

## Important: battery requirements
* Use a **2S pack that has its own protection BMS** (over-charge, over-discharge, short-circuit). This board does **not balance cells** or protect individual cells.
* The battery plugs into **J2, a JST XH 2-pin** (B2B-XH-A; the cable needs an XHP-2 housing). **Pin 1 = +, pin 2 = −**, marked + / − on the board. JST has no polarity standard, so check your pack's lead before plugging in. XH contacts are rated 3 A, comfortably above this board's ~1.9 A maximum battery draw. Use the pack's **main power lead**, not its 3-pin balance plug.
* Rated for standard Li-ion (NMC / LiCoO₂). **Not for LiFePO₄** without changing R2/R3 and the firmware model.

## Files

| Path | What it is |
|---|---|
| `solar_2s.kicad_pro / .kicad_sch / .kicad_pcb` | KiCad project, regenerated and checked with KiCad 10 |
| `solar2s.kicad_sym` | Project symbols. All footprints come from KiCad's standard libraries |
| [`../docs/Solar2S_datasheet.pdf`](../docs/Solar2S_datasheet.pdf) | Datasheet for the whole v1.0 board: ratings, electrical characteristics, pinouts, mechanical drawing and known limitations. Built by `scripts/gen_datasheet.py` (needs `reportlab` and `pillow`) |
| [`../docs/Solar2S_schematic.pdf`](../docs/Solar2S_schematic.pdf), `../docs/schematic/` | Five-sheet documentation schematic, drawn by `scripts/gen_doc_schematic.py` and checked against `design.py`. On this branch it shows board v2; the as-built v1.0 version is on `main` |
| `fab/solar_2s_gerbers.zip` | **Upload this to the PCB fab** (Gerbers + drill files) |
| `fab/solar-2s-8147-BOM.csv`, `fab/solar-2s-8147-CPL.csv` | **The released assembly files**: BOM and pick-and-place for the 64 SMT parts (JLCPCB format). The through-hole connectors aren't included |
| `fab/BOM.csv` (generated) | Full BOM including connectors, with DigiKey and Seeed Fusion columns. Run `python3 scripts/export_fab.py --bom-only` to create it |
| `fab/assembly_top.pdf` | Assembly drawing with every reference designator, including parts whose labels are hidden on the silkscreen |
| `build/schematic.pdf` | Printable schematic |
| `build/drc.rpt` | KiCad design-rule-check report |
| `firmware/Solar2S/` | ESP32 Arduino/PlatformIO library + examples (see its own README) |
| `renders/` | Top / bottom board previews |
| `scripts/` | The Python that generated everything (see "Changing the design"), plus `check_release.py`, which checks the board file against the order files, and `sim_reverse_pack.py`, the ngspice check of board v2's pack reverse-polarity circuit |

## Ordering (JLCPCB example; other fabs are similar)
1. Upload `fab/solar_2s_gerbers.zip`. Use 2 layers, 1.6 mm board. 1 oz copper is fine at the 2 A limits (2 oz adds headroom).
2. For assembly, upload `fab/solar-2s-8147-BOM.csv` and `fab/solar-2s-8147-CPL.csv`. Check the rotation preview for the ICs, diodes and LEDs (fabs often need 90° or 180° corrections). The MPNs in the BOM are examples; any part with the same value, voltage and package works.
3. J1–J4 are through-hole and aren't in the released BOM or CPL, so solder them by hand. Their parts are B2B-XH-A (J2), two Phoenix 1729128 terminals (J1, J3) and a 1×6 2.54 mm header (J4). U4 uses KiCad's `Texas_HSOP-8-1EP_3.9x4.9mm_P1.27mm_ThermalVias` footprint, whose thermal vias are inside the exposed pad, so check that joint (test plan step 0.4).

## Bring-up (do it in this order)
The full step-by-step checklist, with expected values, pass ranges, safety notes and a results sheet, is in **[TEST_PLAN.md](../docs/TEST_PLAN.md)**. The short version:

1. **Without a battery**, power J2 from a bench supply set to **7.4 V with a 200 mA current limit**. You should see 5.0 V on J3 and the blue LED on. Lower the supply: the output should switch off at about 6.0 V and come back at about 6.55 V.
2. Run the Arduino sketch. It should find the gauge at `0x36`, and the per-cell voltage it reports should be half the supply voltage.
3. Run the charger bench tests with a dummy battery load on J2. Verify 8.15 V nominal CV regulation (8.00–8.30 V).
4. Test a BMS-protected pack at room temperature, then test the real panel.

## Firmware
Install the **Solar2S** library from `firmware/Solar2S` (Arduino IDE: *Add .ZIP Library*, or copy into PlatformIO's `lib/`), open *Examples → Solar2S → BasicReadings* and set `cfg.cellCapacity_mAh` to the capacity of **one** cell. The library configures the gauge after any power loss, keeps its learned battery data in ESP32 flash, and covers alerts, deep-sleep wake and a Wi-Fi dashboard.

The I²C pull-ups go to 3.3 V. That works directly with 3.3 V boards (ESP32, RP2040, Pi) and is read correctly by 5 V AVR Arduinos.

## Things worth knowing / checking
* **Screw-terminal orientation** (J1 solar, J3 5 V out): I placed the Phoenix MKDS terminals so the wire entry faces the board edge, based on the KiCad footprint's front marking. Confirm it in KiCad's 3D viewer before ordering.
* **Inductors**: L1 = Bourns SRR1210-330M (33 µH, Isat 3.7 A), L2 = Bourns SRR1210-100M (10 µH, Isat 6.5 A), both 12 × 12 × 10 mm on the SRR1210 land pattern. Any shielded 12 × 12 mm part with the same pad layout and at least these ratings works.
* **5 V output current:** the LMR33620's minimum current limit is 1.95 A. Near the 6 V cutoff, a 2 A load leaves very little margin on a low-limit chip, so the 5 V could sag. Plan on **1.8 A continuous**; 2 A is fine for short peaks or with a fuller battery.
* **Solar monitor limits:** the INA226 measures up to 36 V on the panel side, comfortably above any 12 V panel (≈ 22 V open-circuit). Its inputs survive 40 V; D6 clamps surges.
* **Solar-input surge protection:** D6 (SMBJ24A, 24 V standoff, 600 W) clamps spikes picked up by long panel cables. Under a large surge its clamp voltage can exceed the CN3722's 30 V limit, so it reduces risk rather than eliminating it. Don't use panels whose open-circuit voltage can exceed 24 V (e.g. "24 V" panels). If you also want less switching noise on the cable, a ≥ 3 A power ferrite bead in series with J1 is the next step (not on this revision).
* **Different panel?** Set R4 = 10 kΩ × (Vmp / 1.04 − 1). For example, Vmp = 15 V gives 133 kΩ.
* **Different charge current?** R1 = 0.2 V / I. Keep it ≤ 2.5 A with the parts as listed.
* **Load sharing**: the 5 V load runs straight off the battery node. A load drawing more than about 150 mA from the battery node can prevent charge termination while the sun is out.
* **The J4 header's 5 V pin** uses a thin trace (fine for ~1 A, e.g. powering a microcontroller). Take the full 2 A from J3.
* **No battery temperature cut-off:** R7 is a fixed 10 kΩ on the CN3722 TEMP pin. That is the datasheet's connection when temperature sensing isn't used: it reads like a 10 kΩ NTC at 25 °C, so the charger always sees a normal temperature. Don't charge a pack that is below 0 °C or above 45 °C (or the pack's own limits).
* **3.3 V budget:** the MCP1703 (U3) is rated 250 mA, but in its SOT-23 package with up to 8.3 V in, heat limits it to about 50 mA. The gauge and the INA226 use about 1 mA, so keep Qwiic devices on J5/J6 to roughly 45 mA in total.
* **Layer checks:** KiCad 10 reports zero schematic ERC errors, zero PCB DRC rule violations and zero unconnected pads. The warnings that remain are library notes, not design errors. KiCad 10's library no longer has `Package_SO:VSSOP-10_3x3mm_P0.5mm`, U5's footprint on the released board, and the other footprints differ in minor details from the current library copies. The separate schematic parity check compares schematic names such as `/VBAT` with PCB names such as `VBAT`. All connected pins match after removing the leading slash. The routing vias are tented, the bottom silkscreen text is mirrored, and each M3 mounting hole has a copper keepout.

## Independent review (kicad-happy v3.0.2)
The reports in `build/kicad_happy/` are from 29 November 2026 and cover the layout that was released. Since then the zones have been refilled with KiCad 10.0.7, which is how the order's Gerbers were made, and one silkscreen label was edited. See `build/drc.rpt` for the current KiCad checks.

An earlier run's findings led to these fixes, which carried over: no vias in or touching pads (GND escapes and one signal via were wicking risks), smaller switch-node copper for both regulators, traces that end ≥ 0.5 mm inside power pours instead of on their edge, fiducials, and a 0.4 mm +5 V feed to the header.

The baseline report had zero PCB errors and these warnings:
* *0.15 mm traces* into the fuel gauge (U2) and solar monitor (U5): needed for their 0.4 mm / 0.5 mm pin pitch (fine at JLCPCB, which goes down to 0.127 mm). The tool lists these by net (SDA, SCL, ALRT_N, BATN, GAUGE_REG, VSOLAR). On VSOLAR, the 0.15 mm trace is only U5's IN+ sense line from R22; the panel current flows from J1 to R22 through a copper pour.
* *VBAT trace 0.25 mm "too narrow for ~1.5 A"*: the tool estimates current per net. All of VBAT's amps run through the copper pour; the thin traces only feed sense pins, the 3.3 V LDO and dividers (µA–mA).
* *No thermal vias under U2*: the fuel gauge dissipates microwatts.
* *No test points*: J4 brings out 5 V, 3.3 V, GND and I²C; probe the rest on component pads.
* *EMC: no filter on the solar input (reported as an "error" for J1), and missing stitching vias where small signals change layer*: relevant for FCC/CE compliance testing of a product, not for a hobby build. See the README note on adding a ferrite if you want it.
* *Paste on 36 % of copper features*: expected; through-hole pads, vias and pour areas get no solder paste.
* *Thermal analyzer: skipped*. It needs power-dissipation figures extracted from datasheets, which this run didn't have, so it assessed no parts. The datasheet review's hand estimates are the thermal check: about 0.5 W in D2, 0.3 W in R1 (1 W part) and 0.7 W in U4 at 2 A.

## JLCPCB parts & stock (checked 29 Nov 2026)
Run `python3 scripts/check_stock.py 5` (for 5 boards) before ordering. It shows live LCSC stock and price for every line and flags anything short. JLCPCB's assembly stock is separate but usually close; its BOM tool has the final word.

Every line of the BOM has an **LCSC Part #**, so JLCPCB's BOM tool matches each line directly. If you substitute a part, pick X7R/X5R with the listed voltage, and 0.1 % for R2 and R11–R13.

| Part | LCSC # | Stock seen | Note |
|---|---|---|---|
| CN3722 (U1) | C77905 | ~6,800 | |
| INA226AIDGSR (U5) | C49851 | not shown | solar monitor; verify in BOM tool |
| MAX17261METD+ (U2) | C7457893 | **87** | Scarcest part: fine for a few boards, check before ordering |
| MCP1703AT-3302E/CB (U3) | C144183 | ~4,800 | |
| LMR33620ADDAR (U4) | C2071694 | ~2,100 | |
| AO4407A (Q1) | C2841482 | ~3,400 | replaces AO4459 (not stocked) |
| SS54 SMC (D1, D2) | C5204950 | ~72,000 | |
| SMBJ24A (D6) | C5343588 | ~2,900 | one-directional (only version stocked) |
| 0451007.MRL fuse (F1) | C99548 | ~23,000 | |
| WSL2512R0100FEA (R10, R22) | C844901 | ~13,500 | |
| 25121WF130LT4E 0.13 Ω 1 W (R1) | C620836 | ~3,850 | |
| SRR1210-330M (L1) | C3224641 | ~345 | alt. any shielded 12×12 33 µH ≥ 3 A on the same land pattern |
| SRR1210-100M (L2) | C1329583 | ~300 | 10 µH (the 8.2 µH SRR1210-8R2Y is out of stock; TI's minimum here is 4.5 µH) |
| GRM32ER71H106KA12L (C1, C2, C15, C16) | C77102 | ~19,700 | |
| GRM31CR61H106KA12L (C5, C6) | C77092 | ~40,000 | |
| CL32A226KAJNNNE (C20–C22, C25) | C52306 | ~37,000 | |
| RT0603BRD0724K9L 24.9 kΩ 0.1 % (R2) / RS-03K1052FT 10.5 kΩ 1 % (R3) | C136967 / C321674 | Verify both at order time | charge-voltage divider |
| B2B-XH-A (J2) | C158012 | ~456,000 | |
| SM04B-SRSS-TB (J5, J6) | C160404 | ~21,000 | |
| Phoenix 1729128 (J1, J3) | C7509570 | ~5,100 | through-hole screw terminal (genuine Phoenix; C91153 is a second listing of the same part) |
| XFCN PZ254V-11-06P (J4) | C492405 | ~85,800 | through-hole 1x6 2.54 mm header |

JLCPCB's BOM tool shows live assembly stock. J1–J4 have LCSC part numbers in `design.py` and the generated `fab/BOM.csv`, in case a later order adds through-hole assembly.

### Seeed Fusion PCBA

The generated `fab/BOM.csv` has **Seeed MPN**, **Seeed OPL SKU** and **Seeed Note** columns. The OPL SKU is filled in when the part is in Seeed's Open Parts Library, which makes it cheaper and faster. The note explains any OPL part that differs from the design part. The data is in `scripts/seeed_opl.json`. `python3 scripts/export_fab.py --no-gerbers` also writes `fab/seeed/solar_2s_CPL.zip`, the placement file in the zipped form Seeed's upload asks for, with plain KiCad rotations. The JLCPCB corrections aren't applied, because they only suit JLCPCB's part library.

### DigiKey part numbers (for hand assembly)

The generated `fab/BOM.csv` also has **DigiKey Part #** and **DigiKey Note** columns, and the schematic/PCB symbols carry a hidden `DigiKey` field. Paste the BOM into DigiKey's BOM Manager (or the cart's "upload a list" option) to order everything for a hand-built board. All numbers are Cut Tape where DigiKey offers it, so you can buy small quantities.

- **Blank note:** DigiKey sells the exact part in the "Manufacturer Part" column.
- **`equivalent: …`:** DigiKey doesn't sell that MPN (mostly UNI-ROYAL/FH/KENTO parts picked from JLCPCB's stock), so the DigiKey number is for a part with the same value, package and equal or better ratings (for example a YAGEO RC0603 1 % resistor). JLCPCB assembly still uses the LCSC part.
- **CN3722 (U1)** isn't sold by DigiKey and has no drop-in substitute. Buy it from LCSC (C77905).

The numbers live in `scripts/digikey_parts.json`, which `scripts/digikey_lookup.py` writes using the [DigiKey API](https://developer.digikey.com). The normal build reads the JSON, so it works offline and needs no keys. To refresh it after changing parts:

```sh
export DIGIKEY_CLIENT_ID=...       # from your DigiKey developer app - never commit these
export DIGIKEY_CLIENT_SECRET=...
python3 scripts/digikey_lookup.py          # writes scripts/digikey_parts.json
python3 scripts/export_fab.py --bom-only   # rewrites fab/BOM.csv (no KiCad needed)
```

### JLCPCB Open API

`scripts/jlc_api.py` is a minimal client for JLCPCB's Open API. It signs each request as their "API Request Signature" document describes. It reads `JLCPCB_APP_ID`, `JLCPCB_ACCESS_KEY` and `JLCPCB_SECRET_KEY` from the environment or from `~/.jlcpcb.env`, outside the repository. **Never commit these keys.** Run `python3 scripts/jlc_api.py selftest` to check the signing against JLCPCB's sample, and `python3 scripts/jlc_api.py get <path>` for a signed GET.

Substitutes are listed in `EQUIVALENTS` near the top of `digikey_lookup.py`. The JSON also records the stock and unit price seen at lookup time. At the last lookup, C1/C2/C15/C16, C5/C6 and U4 (LMR33620ADDAR) showed **0 in stock**, so check those before ordering.

## Datasheets

PDFs for every part are saved in [`docs/datasheets/`](../docs/datasheets/README.md) at the repository root: `lcsc/` holds the parts JLCPCB places and `digikey/` holds the parts on a DigiKey order. Run `python3 scripts/fetch_datasheets.py` to refresh them.

| Part | Used for | Datasheet | Checked against datasheet? |
|---|---|---|---|
| CN3722 (U1) | Solar MPPT charger | [mirror PDF](https://www.mikrocontroller.net/attachment/563792/CN3722-CONSONANCE.pdf), [LCSC C77905](https://www.lcsc.com/product-detail/C77905.html) | ✅ pinout, FB 2.416 V, MPPT 1.04 V, 200 mV sense, compensation values |
| MAX17261METD+ (U2) | Fuel gauge | [Analog Devices](https://wcm-cce.cldnet.analog.com/media/en/technical-documentation/data-sheets/MAX17261.pdf) | ✅ pinout, CELLX divider, register formats |
| LMR33620ADDA (U4) | 5 V / 2 A buck | [TI LMR33620](https://www.ti.com/product/LMR33620) | ✅ against its own datasheet: pinout, 400 kHz "A" version, FB 1.0 V, EN thresholds, inductor and capacitor values, land pattern |
| INA226 (U5) | Solar power monitor | [TI datasheet](https://www.ti.com/lit/gpn/ina226) | ✅ pinout, register map, LSBs, address 0x40 with A0 = A1 = GND |
| MCP1703A-3302 (U3) | 3.3 V LDO | [Microchip](http://ww1.microchip.com/downloads/en/DeviceDoc/20005122B.pdf) | ✅ SOT-23A pinout (1 GND, 2 VOUT, 3 VIN), 16 V max input, capacitor values |
| AO4407A (Q1) | Charger P-FET | [JLCPCB C2841482](https://jlcpcb.com/partdetail/3024118-AO4407A/C2841482) | ✅ UMW datasheet: S 1-3, G 4, D 5-8, −30 V, ±25 V gate |
| SS54 (D1, D2) | Schottky 40 V 5 A | [LCSC C5204950](https://www.lcsc.com/product-detail/C5204950.html) | ✅ SMC (DO-214AB) package, 40 V / 5 A, polarity |
| 0451007.MRL (F1) | 7 A fuse | Littelfuse NANO2 451 | ✅ rating and size (2410) |

## PCB design rules

Use these review rules on low-voltage boards. Derive the numeric limits for each board from its fabricator, stackup, and electrical requirements. The [Solar2S KiCad profile](solar_2s.kicad_dru) loads with this project and extends the constraints in `solar_2s.kicad_pro`.

| Check | Solar2S rule |
|---|---|
| Trace geometry | Use 0.20 mm for ordinary signals. The DRC floor is 0.15 mm for fine-pitch escapes. Routed `+5V` segments need at least 0.40 mm. Assess the main power paths and their returns for current, temperature rise, and voltage drop. |
| Fabrication geometry | The project uses 0.20 mm default copper clearance, 0.50 mm minimum copper-to-edge clearance, and 0.25 mm minimum hole-to-hole spacing. Routing vias need at least a 0.60 mm diameter, a 0.30 mm drill, and a 0.15 mm annular ring. |
| Via and stencil separation | Keep routing-via drill edges at least 0.15 mm from SMD copper, including on the same net. Review package thermal holes against the actual paste and mask layers. On the released board, U4's footprint puts its thermal vias inside the exposed pad; the next revision should move them outside the paste and mask openings. |
| Switching and sensing | Keep `CHG_SW` and `BUCK_SW` on front copper with no routing vias. On the released board, the CN3722's CSP and BAT sense lines join the `CHG_CSP` and `VBAT` pours near R1 rather than R1's lands. The next revision should use Kelvin traces to the resistor lands. |

### Engineering review before release

1. **Set the electrical limits.** Record input transients, load current, ambient temperature, and fault behavior. Check worst-case voltages and currents using component tolerances, temperature, and DC bias. For a battery charger, verify the pack's voltage, current and temperature limits, and test the temperature-sensor fault behavior wherever a sensor is fitted.
2. **Verify every part.** Compare the exact MPN's pinout, land pattern, exposed pad, polarity, and connector mating orientation with the schematic and PCB. Review each substitute and any footprint or BOM change against the same requirements.
3. **Review the current loops and measurement paths.** Place bypass capacitors at their pins, minimize switching-loop area, keep return paths continuous, and take Kelvin measurements at the shunt pads. Check copper bottlenecks at pad entries, thermal spokes, and layer transitions. Review heat dissipation at sustained load and the intended enclosure temperature.
4. **Review the actual fabrication exports.** Inspect copper, mask, paste, drill files, board outline, and mechanical keepouts. Reconcile BOM and placement references, then check pin 1, polarity, and rotation in the assembler's preview.
5. **Verify before bench bring-up.** Run ERC, refill the copper zones, run DRC, and reconcile schematic nets with the routed pads. Resolve errors and investigate each warning before release. Follow the [bench test plan](../docs/TEST_PLAN.md) with current-limited supplies and dummy loads before connecting a real pack.

From the repository root, run the release checks with KiCad 10. The `--refill-zones` check refreshes pours for DRC without saving them to the board.

```sh
kicad-cli sch erc --exit-code-violations solar_2s_pcb/solar_2s.kicad_sch
kicad-cli pcb drc --refill-zones --exit-code-violations solar_2s_pcb/solar_2s.kicad_pcb
```

## Changing the design
**The released board:** `solar_2s.kicad_pcb` is the layout that was ordered. Don't run `./build_all.sh` to reproduce it: the scripts place and route a fresh board, and KiCad 10's library no longer has U5's `VSSOP-10_3x3mm_P0.5mm` footprint, so the result won't match order 8147. To confirm that the board file still matches the order, run `python3 scripts/check_release.py` (needs `kicad-cli` on PATH). It re-exports the Gerbers and drills and compares them geometrically with `fab/solar_2s_gerbers.zip`. It also checks `fab/solar-2s-8147-BOM.csv` against `design.py` and `fab/solar-2s-8147-CPL.csv` against the board positions. Use the scripts for the next revision.

Everything is generated from **`scripts/design.py`** (parts, values and every connection, with the design equations in its header). After editing it, run `./build_all.sh` and then `python3 scripts/export_fab.py`. That writes the Gerbers, `fab/BOM.csv`, `fab/CPL.csv` (with JLCPCB rotation and origin corrections for each LCSC part) and the Seeed CPL zip. It doesn't overwrite the released `solar-2s-8147-*` files, but it does overwrite the released `fab/solar_2s_gerbers.zip`, so keep a copy (or use `--no-gerbers`). A part that isn't in `JLC_CORRECTIONS` in `export_fab.py` is assumed to need no correction, so check any new part's rotation. The scripts regenerate the schematic, check it against design.py, place and route the PCB with the included grid router, pour ground, and run DRC. You can also just edit the `.kicad_sch` / `.kicad_pcb` in KiCad by hand like any other project. If you do, stop using the scripts, or they'll overwrite your edits.
