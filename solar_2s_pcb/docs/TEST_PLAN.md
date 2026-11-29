# Solar 2S: hardware test plan

Work through this when the boards arrive from JLCPCB. It starts with checks that
can't damage anything and adds power, then load, then a real battery, then a real
panel. **Don't skip ahead.** Most problems on a new board (a part rotated wrong, a
solder bridge) show up in the first two stages, while a current-limited bench
supply can still stop them doing harm.

Each step lists what to do, what you should see, and the **pass range**. The
ranges come from the datasheets and part tolerances (see `scripts/design.py` and
the board README), so a reading inside the range is correct even if it isn't
the "typical" number. Write your readings on the [results sheet](#results-sheet)
at the end. Test one board fully before the others; once that one passes, the
others usually only need stages 0–3 and 5.

## Equipment

| Item | Used for | Notes |
|---|---|---|
| Digital multimeter (DMM) | everything | ideally two, so you can watch volts and amps at once |
| Bench power supply, **0–30 V with adjustable current limit** | stages 2–5 | two channels is handy but not required |
| Power resistors | load tests | 10 Ω 10 W, 5 Ω 10 W, 4.7 Ω 25 W, 2.7 Ω 25 W, 2.2 Ω 5 W, 100 Ω 2 W (or an electronic load). Aluminium-clad resistors need a heatsink or metal plate at full rating |
| ESP32 board + USB cable | stage 3 onward | with the `Solar2S` library installed |
| 2S Li-ion pack **with a protection BMS**, JST XH plug | stage 6 | start with it part-charged (7.2–7.6 V) |
| 12 V solar panel | stage 7 | "12 V" panel, open-circuit voltage ≤ 22 V |
| Magnifier or phone camera macro | stage 0 | |
| Oscilloscope | optional | switching frequency and 5 V ripple |
| IR thermometer or thermocouple | stages 4, 6, 7 | a fingertip works as a rough check (see stage 4) |

## Safety rules (read first)

* **Never connect a panel or battery backwards.** The board has no reverse-polarity
  protection on the solar side before the INA226. A reversed panel can destroy U5.
  Check polarity with the DMM *every time* before connecting.
* **Always use the bench supply's current limit** until stage 6. Set it before you
  connect the board.
* **Keep J1 at or below 22 V.** The surge diode D6 starts conducting at about 26.7 V,
  and the charger IC's absolute maximum is 30 V.
* **Don't plug the battery in or out while the charger is running** (CN3722 datasheet).
  Disconnect the solar input first.
* **Li-ion packs can deliver hundreds of amps into a short.** Only connect a pack in
  stage 6 or later, after every earlier stage has passed. F1 (7 A) protects the
  board, not your fingers.
* **Don't connect your ESP32's 3.3 V to the board's 3.3 V.** In stage 3, power the
  ESP32 from USB and connect only GND, SDA and SCL (plus ALRT if wanted).

## Where to measure

There are no test points; measure on these pads and pins:

| Signal | Where | Notes |
|---|---|---|
| GND | J3 "−" screw, J4 pin 2 | system ground |
| BATN (battery −) | J2 "−" pin | ~0 V from GND (10 mΩ R10 between them) |
| VBAT | either end of C5 or C6 (the end not on GND), or the F1 pad nearest U1 | battery + after the fuse |
| VSOLAR | J1 "+" | panel + |
| VCC_CHG | C1 or C2 (the end not on GND) | panel after diode D1: the charger's input |
| +5V | J3 "+" or J4 pin 1 | |
| +3V3 | J4 pin 3 | |
| SDA / SCL / ALRT | J4 pins 4 / 5 / 6 | |

---

## Stage 0: Visual inspection (no power)

| # | Check | Pass |
|---|---|---|
| 0.1 | Compare the board against `fab/assembly_top.pdf` and the [silkscreen](../README.md): every part present, nothing extra | all present |
| 0.2 | **Polarized parts face the right way**: U1–U5 pin-1 dots match the silkscreen triangle; Q1 pin-1 mark; D1, D2, D6 cathode bands at the marked end; LEDs D3–D5 cathode marks | all correct |
| 0.3 | U2 (MAX17261, 3 × 3 mm, 0.4 mm pitch) and U5 (INA226, 0.5 mm pitch): no solder bridges between pins under magnification | no bridges |
| 0.4 | U4 and U2 exposed pads: the part sits flat (not tilted on a blob of solder) | flat |
| 0.5 | Through-hole parts (J1–J4): fully seated, all pins soldered, J1/J3 wire entries face the board edge | ok |
| 0.6 | F1 is a 7 A fuse (marking on the body) | ok |

## Stage 1: Resistance checks (no power)

These catch shorts before anything is powered. Use the DMM's resistance range. Readings
on power rails creep upward for a few seconds as capacitors charge; read the value once
it settles. Put the red probe on the first point listed.

| # | Measure between | Expect | Fail if |
|---|---|---|---|
| 1.1 | J2 "+" and J2 "−" (battery input) | rises to > 20 kΩ (several divider chains in parallel, ~70–150 kΩ typical) | < 1 kΩ (short on the battery side) |
| 1.2 | J1 "+" and J1 "−" (solar input) | > 50 kΩ | < 1 kΩ |
| 1.3 | J3 "+" and J3 "−" (5 V output) | > 10 kΩ (FB divider is 125 kΩ) | < 1 kΩ |
| 1.4 | J4 pin 3 (+3V3) and J4 pin 2 (GND) | > 10 kΩ | < 1 kΩ |
| 1.5 | J4 pin 4 (SDA) to J4 pin 3 (+3V3) | 4.7 kΩ ± 5 % (R14) | far off: R14 missing or SDA shorted |
| 1.6 | J4 pin 5 (SCL) to J4 pin 3 | 4.7 kΩ ± 5 % (R15) | |
| 1.7 | J4 pin 6 (ALRT) to J4 pin 3 | 10 kΩ ± 5 % (R16) | |
| 1.8 | J2 "+" to VBAT (C5) | < 1 Ω (through fuse F1) | open: fuse missing or blown |
| 1.9 | J2 "−" to J3 "−" | < 1 Ω (through 10 mΩ R10) | open |
| 1.10 | J5 pins and J6 pins vs J4 | J5/J6 pin 1 = GND, 2 = 3V3, 3 = SDA, 4 = SCL (continuity to J4 pins 2, 3, 4, 5) | any mismatch |

## Stage 2: Battery side, from a bench supply (no battery, no panel)

This powers everything except the charger, through J2, with a safe current limit.

**Setup:** bench supply set to **7.4 V, current limit 200 mA**, output off. Connect + to
J2 pin 1 ("+"), − to J2 pin 2 ("−"). J1 and J3 unconnected. Turn the output on.

| # | Check | Expect | Pass range |
|---|---|---|---|
| 2.1 | Supply current right after switching on | small; supply stays in voltage mode | < 20 mA (the blue LED alone is ~1 mA). If it hits the 200 mA limit: switch off and look for a short or a reversed part |
| 2.2 | Blue LED D5 | on (dim, ~1 mA) | on |
| 2.3 | +5V at J3 | 5.02 V | **4.92–5.11 V** |
| 2.4 | +3V3 at J4 pin 3 | 3.30 V | **3.23–3.37 V** |
| 2.5 | ALRT at J4 pin 6 | high (pulled up) | ≈ 3.3 V |
| 2.6 | Red CHG and green FULL LEDs | off (no solar input) | off |
| 2.7 | Nothing warm to the touch after 1 minute | | nothing warm |

**Low-battery cut-off (U4 enable thresholds).** Keep the 200 mA limit. Watch J3 with the DMM.

| # | Check | Expect | Pass range |
|---|---|---|---|
| 2.8 | Lower the supply slowly (0.05 V steps, pause at each) from 7.4 V until J3 drops to 0 V and D5 goes out. Record the supply voltage | ~6.02 V | **5.85–6.20 V** |
| 2.9 | Raise it slowly until 5 V comes back | ~6.55 V | **6.38–6.70 V** |
| 2.10 | Hysteresis (2.9 − 2.8) | ~0.53 V | 0.4–0.65 V |
| 2.11 | Standby current with the supply at 5.8 V (5 V output off, no ESP32 connected) | the INA226 runs continuously until firmware puts it to sleep, so this is higher than in real use | < 0.6 mA |

Put the supply back to 7.4 V before continuing.

## Stage 3: I²C and firmware (supply still on J2)

**Setup:** as stage 2 at 7.4 V. Power the ESP32 from USB. Connect ESP32 GND → J4 pin 2,
SDA → J4 pin 4, SCL → J4 pin 5, and (for 3.9) a free GPIO → J4 pin 6. **Don't connect the
ESP32's 3.3 V or 5 V.**

| # | Check | Expect | Pass |
|---|---|---|---|
| 3.1 | Run an I²C scanner sketch | devices at **0x36** (MAX17261) and **0x40** (INA226), nothing else | both found |
| 3.2 | Read register `0xDB` (ModelCfg) after the library's `begin()`: `Serial.println(battery.readRegister(0xDB), HEX);` | firmware writes `0x8000`. **Record what it reads back**, including bit 3 (value `0x8008` = bit 3 set). This answers the open question from the datasheet review | record it |
| 3.3 | Run **BasicReadings** (set `cfg.cellCapacity_mAh` to your cells) | prints readings every second | runs, no I²C errors |
| 3.4 | `packVoltage()` vs DMM reading of J2 | equal | within **± 0.08 V** |
| 3.5 | `cellVoltage()` | half of 3.4 | within ± 0.04 V of DMM/2 |
| 3.6 | `current_mA()` with nothing on J3 | a few mA of discharge (the board's own draw) | \|I\| < 10 mA |
| 3.7 | `solarPresent()` / `panelVoltage()` with J1 open | INA226 found; panel ≈ 0 V | present, < 0.5 V |
| 3.8 | Move the I²C wires to a Qwiic cable in **J5**, then **J6** (cut or tape the cable's red 3.3 V wire, or use a host whose Qwiic 3.3 V you can leave off) | both devices found on each socket | both sockets work |
| 3.9 | Run **AlertInterrupt** with the ALRT wire connected; set a voltage alert just above the supply (e.g. `setVoltageAlert(7.5)`) | ALRT (J4 pin 6) goes low; the sketch reports the alert | alert seen |

## Stage 4: 5 V output under load (supply on J2)

**Setup:** supply on J2 at **7.4 V**, current limit raised to **3 A**. Load resistors on J3
(watch the resistor wattage: a 10 W resistor gets very hot at 10 W). Measure +5V at J3 and the
supply current.

| # | Load on J3 | Expect at J3 | Pass |
|---|---|---|---|
| 4.1 | 10 Ω (0.5 A) | 5.0 V | **4.90–5.11 V** |
| 4.2 | 5 Ω (1.0 A) | 5.0 V | 4.88–5.11 V; supply current ≈ 0.75 A (efficiency ≈ 90 %) |
| 4.3 | 2.7 Ω (≈ 1.85 A) for **15 minutes** | 5.0 V | 4.85–5.11 V, no cycling on/off |
| 4.4 | Temperatures at the end of 4.3 (25 °C room) | U4 warm (est. +20–35 °C), L2 lukewarm | no part above **85 °C**. Fingertip rule: if you can't keep a finger on it for 3 s it's above ~60 °C; check it with a thermometer |
| 4.5 | Start at 7.4 V, then lower the supply to **6.3 V** (near cut-off) with the 2.7 Ω load, for 2 minutes. Supply current ≈ 1.6 A | 5 V holds | ≥ 4.85 V, no cycling |
| 4.6 | Optional, scope: 5 V ripple at J3 with 1 A load (probe ground spring, 20 MHz limit) | small | < 50 mV peak-to-peak |
| 4.7 | Optional, scope: U4 switch node (L2 pad nearest U4) | 400 kHz square wave | **340–460 kHz** |

## Stage 5: Charger from a bench supply (resistor as the "battery")

A resistor across J2 stands in for a battery: the charger can't tell the difference, and a
resistor can't catch fire. Small resistor = "empty battery" (charger in constant-current
mode); large resistor = "nearly full" (constant-voltage mode).

**Setup:** disconnect the J2 supply. Bench supply on **J1**: **18.0 V, current limit 2.0 A**.
The resistor goes across J2 ("+" to "−"). DMM on VBAT (C5) and, if you have two, a second
DMM in series with the resistor as an ammeter. Change resistors with the J1 supply **off**.

| # | Resistor on J2 | What it tests | Expect | Pass range |
|---|---|---|---|---|
| 5.1 | 10 Ω | **Float (constant-voltage) voltage**: the resistor draws less than the charge current, so the charger holds float | VBAT 8.30 V, red CHG LED on | **8.20–8.45 V** |
| 5.2 | 4.7 Ω | **Charge current (constant-current)**: the resistor wants more than 1.54 A, so the charger limits current | resistor current 1.54 A (VBAT ≈ 7.2 V) | **1.46–1.62 A** |
| 5.3 | 4.7 Ω, after 10 minutes | Temperatures | Q1, D2, L1, R1 warm (D2 est. +25 °C) | nothing above 85 °C |
| 5.4 | 2.2 Ω | **Trickle mode**: at 1.54 A this resistor would sit below 5.5 V, which looks like a deeply flat pack, so the charger switches to a gentle trickle | current drops to trickle (VBAT ≈ 0.5 V) | **0.12–0.32 A** |
| 5.5 | 100 Ω | **End of charge**: current (83 mA) is below the 0.15 A termination level | green FULL LED comes on; VBAT then sags through the resistor, the charger restarts at ~7.95 V, and the LEDs alternate. That cycling is normal with a resistor | FULL lights; restart near **7.95 V** |
| 5.6 | 4.7 Ω, J1 supply current limit lowered to **0.8 A** | **MPPT**: the "panel" can't supply what the charger wants, so the charger backs off to hold the panel at its best voltage | the supply drops into current limit; J1 settles near 17.9 V (VCC_CHG ≈ 17.5 V) | J1 **17.0–18.7 V**, VCC_CHG **16.8–18.2 V**, steady |
| 5.7 | 10 Ω, J1 at 18 V, ESP32 running **SolarStats** | INA226 readings | `panelVoltage()` ≈ J1 DMM minus a few mV; `panelCurrent_mA()` ≈ supply's current reading | volts within ± 0.1 V; amps within ± 3 % or ± 5 mA |
| 5.8 | Optional, scope: charger switch node (L1 pad nearest Q1/D2) | ~300 kHz | 240–360 kHz |
| 5.9 | Turn the J1 supply off with 10 Ω still on J2 | VBAT falls; **no current flows back into J1** (DMM in series with J1, supply off but connected) | < 0.1 mA |

## Stage 6: Real 2S battery

Only after stages 0–5 pass. **Check the pack's plug polarity with the DMM first:** J2 pin 1
(the "+" mark) must get the pack's +.

| # | Check | Expect | Pass |
|---|---|---|---|
| 6.1 | Plug in the pack (J1 disconnected) | blue LED on, 5 V on J3 (if pack > 6.55 V) | as stage 2 |
| 6.2 | BasicReadings: pack voltage, cell voltage, % | sensible; voltage matches DMM | ± 0.08 V |
| 6.3 | Discharge current: 5 Ω on J3 (1 A at 5 V) | `current_mA()` ≈ −0.75 A (sign as printed by the library), DMM in series with the pack agrees | within ± 3 % |
| 6.4 | Connect the bench supply (18 V, 2 A limit) to J1 with the pack at 7.2–7.6 V | red CHG on; ~1.54 A into the pack (DMM in series), gauge state "Charging" | 1.46–1.62 A |
| 6.5 | Let it charge to full (hours). Log every 10 minutes: VBAT, current | current tapers once VBAT reaches ~8.3 V; green FULL when current < ~0.15 A | final VBAT **8.20–8.45 V**; FULL lights |
| 6.6 | At full: gauge `stateOfCharge()` | heads towards 100 % (the gauge learns over the first few full cycles) | > 90 % |
| 6.7 | Disconnect J1. With the pack full and 5 V unloaded, measure pack drain (DMM in series with the pack) | blue LED + regulators | ~1–2 mA |
| 6.8 | Deep-sleep test: run **LowBatteryDeepSleep**; check that it wakes on its timer and on ALRT | wakes both ways | ok |

## Stage 7: Real solar panel (outdoors)

| # | Check | Expect | Pass |
|---|---|---|---|
| 7.1 | Panel open-circuit voltage before connecting (DMM on its leads, in sun) | 19–22 V for a "12 V" panel | **≤ 22 V**. If higher (e.g. a "24 V" panel), don't connect |
| 7.2 | Connect panel to J1 (polarity checked) with a part-charged pack on J2 | red CHG on in sun | on |
| 7.3 | In bright sun with the pack below 8.2 V: voltage at J1 | panel held near its max-power point | **17.0–18.7 V** (it reads higher if the panel can't make 1.5 A) |
| 7.4 | Run **SolarStats** for a day | Wh harvested, peak W, sun minutes look sensible for the panel size | ok |
| 7.5 | Board temperature in direct sun inside its enclosure | | nothing above 85 °C (if hotter, shade the board or vent the box) |
| 7.6 | Overnight: no drain into the panel (ESP32 shows `panelCurrent_mA()` ≈ 0), and the pack loses only what the load uses | ok |

## Stage 8: Endurance (optional, recommended before leaving it outside)

Leave the system running for **3–7 days** with its real load and panel. Use **WebDashboard** or
**SolarStats** to log pack voltage, % and solar Wh. Pass if: the 5 V never drops out above
6.4 V, the pack fills on sunny days, the gauge % tracks the pack voltage sensibly after a
couple of full cycles, and nothing gets hot.

---

## If something fails

| Symptom | Likely cause | Check |
|---|---|---|
| Supply hits current limit in stage 2 | short or reversed part | stage 0.2/0.3 again; feel for the hot part with the supply at a low limit |
| No 5 V, blue LED off, supply above 6.7 V | U4 not running: EN divider (R17/R18), U4 soldering, its exposed pad | EN pin voltage should be > 1.26 V at 7.4 V supply (≈ 1.39 V) |
| 5 V wrong value | FB divider R19/R20 | 5 V × 24.9 / 124.9 ≈ 1.00 V at U4 pin 5 |
| 3.3 V missing | U3 rotated or bad joint | U3 pin 3 = VBAT, pin 2 = 3.3 V |
| I²C scan finds nothing | SDA/SCL swapped, no common GND, bridge on U2/U5 | stage 1.5–1.7 resistances; GND wire |
| Only 0x40 found | U2 (MAX17261) soldering; its BATT pin needs 3.3 V | +3V3 at C12 |
| No charging, CHG LED off | panel voltage below the charger's start-up (~7.5 V) or MPPT setpoint; U1 soldering; TEMP pin | U1 pin 6 (TEMP) should be 0.4–0.7 V; VCC_CHG present |
| Float voltage high | R2/R3 swapped or wrong value | R2 = 243 kΩ (top), R3 = 100 kΩ |
| Charge current wrong | R1 value or soldering | 0.13 Ω |
| 5 V cycles on/off near cut-off under load | battery/wiring resistance makes the voltage sag more than the 0.53 V hysteresis | thicker battery leads; lower load; let firmware shed load first |

---

## Results sheet

Board serial / date: ____________  Tester: ____________  Room temperature: ______ °C

| Step | Reading | Pass? | | Step | Reading | Pass? |
|---|---|---|---|---|---|---|
| 0.1–0.6 visual | | ☐ | | 4.1 5 V @ 0.5 A | | ☐ |
| 1.1–1.10 resistances | | ☐ | | 4.2 5 V @ 1 A / I in | | ☐ |
| 2.1 start-up current | | ☐ | | 4.3 5 V @ 1.85 A | | ☐ |
| 2.3 +5V | | ☐ | | 4.4 temperatures | | ☐ |
| 2.4 +3V3 | | ☐ | | 4.5 5 V @ 6.3 V in | | ☐ |
| 2.8 cut-off OFF | | ☐ | | 5.1 float voltage | | ☐ |
| 2.9 cut-off ON | | ☐ | | 5.2 charge current | | ☐ |
| 2.11 standby current | | ☐ | | 5.3 temperatures | | ☐ |
| 3.1 I²C 0x36 / 0x40 | | ☐ | | 5.4 trickle current | | ☐ |
| 3.2 ModelCfg readback | | — | | 5.5 FULL / restart V | | ☐ |
| 3.4 pack V vs DMM | | ☐ | | 5.6 MPPT J1 / VCC_CHG | | ☐ |
| 3.6 idle current | | ☐ | | 5.7 INA226 V / I | | ☐ |
| 3.8 J5 / J6 | | ☐ | | 5.9 back-feed into J1 | | ☐ |
| 3.9 ALRT | | ☐ | | 6.4–6.5 real charge | | ☐ |
| | | | | 7.1–7.6 panel | | ☐ |
