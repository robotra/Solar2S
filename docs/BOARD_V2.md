# Board v2 (branch `board-v2`)

**Status: schematic only.** Board v2 has no layout, has not been built, and none of
its figures are measured. The boards that exist are v1.0 (JLCPCB order 8147).

| What | State on this branch |
|---|---|
| Netlist `solar_2s_pcb/scripts/design.py` | v2, 94 parts, 47 nets |
| Project schematic `solar_2s_pcb/solar_2s.kicad_sch`, `build/schematic.pdf` | v2. Matches `design.py` pin for pin (`check_sch.py`: 47 nets, 0 problems). ERC: 0 errors, 0 warnings |
| Documentation schematic `docs/Solar2S_schematic.pdf`, `docs/schematic/` | v2, 5 sheets. Same netlist check, ERC 0 / 0 |
| Datasheets `docs/datasheets/` | v2 parts added, index regenerated. The v1-only files (SMBJ24A, 7 A fuse, old R2/R3) are still in the folder but no longer in the index |
| `solar_2s.kicad_pcb`, `fab/`, `renders/`, `docs/Solar2S_datasheet.pdf` | **Still v1.0.** They describe the built boards, not this schematic |
| `docs/TEST_PLAN.md`, the READMEs' specs, the Solar2S library | Still written for v1.0 |

All LCSC part numbers were in stock on 2026-12-21 (`check_stock.py`).

## What changed from v1.0

Each open item in [NEXT_REVISION.md](NEXT_REVISION.md) is listed with what v2 does about it.

| Item | v2 change | Parts |
|---|---|---|
| Battery temperature sensing | Pack NTC connector J7 (JST PH, so the XH pack plug can't go in it) on the CN3722 TEMP pin. The fixed 10 kΩ R7 stays in circuit through solder jumper JP2, which is bridged as shipped, so packs without an NTC work as on v1. **Cut JP2 when you fit an NTC.** With a 10 kΩ NTC, charging pauses below about 0 °C and above about 50 °C. If JP2 is cut and J7 is empty, charging stays off. | J7, JP2 |
| Charge-current sense | R1 gets a 4-terminal (Kelvin) land pattern. U1's CSP and BAT pins connect to R1's own lands through nets `CHG_CSP_SENSE` and `CHG_BAT_SENSE`. | R1 |
| U4 thermal vias | Footprint `solar2s:HSOP-8_ThermalVias_Outside_Paste`: the vias sit outside the paste and mask openings. | U4 |
| U5 footprint name | `Package_SO:TSSOP-10_3x3mm_P0.5mm`. The JLC rotation for C49851 has to be checked again at layout. | U5 |
| CV tolerance and divider current | R2/R3 = 100 kΩ / 42.2 kΩ, both 0.1 %. CV 8.146 V nominal, 8.05 to 8.26 V calculated. The divider takes 42 µA at 6 V (v1: about 170 µA). C7 stays 3.3 pF (datasheet: 8 × R3/R2 pF). | R2, R3 |
| Panel connected backwards | Q2, a −60 V P-FET in series at J1, with a 12 V gate clamp D7 and gate pull-down R23. A reversed panel leaves Q2 off, so nothing behind it sees negative voltage. | Q2, D7, R23 |
| Input surge clamp | D6 becomes a bidirectional SMBJ24CA and moves to the J1 terminals, ahead of Q2. It clamps surges of either polarity to 38.9 V, inside Q2's 60 V rating, and the surge current doesn't pass through Q2. A reversed 22 V panel is below its 24 V stand-off. | D6 |
| Battery connected backwards | Q3 (AO4407A) after the fuse, switched by Q4, which senses the polarity on the pack side. See [Pack reverse-polarity circuit](#pack-reverse-polarity-circuit). | Q3, Q4, R24, R26, R27 |
| Battery fuse | 4 A instead of 7 A. The J2 contacts are rated 3 A and the largest battery current is about 1.9 A. | F1 |
| D1 position | D1 moves between Q1's drain and the L1/D2 node, as in Figure 1 of the CN3722 datasheet. With no sun the pack can no longer hold `VCC_CHG` up. R25 (20 kΩ) drains D1's reverse leakage, as the datasheet asks. | D1, R25 |
| 3.3 V after the cut-off, 3.3 V budget | Two rails. U3 (MCP1703) now feeds only the gauge: `+3V3_GAUGE`, always on. New U6 (AP2114HA-3.3, SOT-223, fed from +5V) supplies `+3V3` for the INA226, the I²C and ALERT pull-ups, J4 pin 3 and the Qwiic ports. It turns off with the 5 V cut-off. Budget about 300 mA (v1: about 50 mA). | U6, C26, C27 |
| INA226 with its supply off | The INA226's SCL pin may not go above VS + 0.3 V (its SDA pin takes 6 V whatever VS is). U5 is unpowered while the 5 V is off, so R28 (1 kΩ) in its SCL line keeps the current into the pin's clamp below the 5 mA limit if a host holds SCL high. | R28 |
| Qwiic 3.3 V pin | Pin 2 of J5 and J6 is its own net, `QWIIC_3V3`. It joins `+3V3` only through solder jumper JP1, open as shipped. | JP1 |
| Test points | 1.5 mm pads on GND, VCC_CHG, VBAT, +5V, +3V3 and +3V3_GAUGE. | TP1–TP6 |

Not in v2: a power path (running the 5 V from the panel with no pack), a larger
5 V regulator, and cell balancing. The pack still needs its own BMS.

## Ratings and set-points, v1.0 against v2

The v2 column is calculated from datasheets, like the v1 column was before the boards were built.

| | v1.0 (built) | v2 (schematic) |
|---|---|---|
| Panel | "12 V" panel | "12 V" panel, open-circuit voltage 22 V max |
| Panel reversed | The INA226 is likely damaged | Blocked by Q2 |
| Panel voltage at the MPP, as the INA226 reads it | About 17.9 V (17.5 V + D1) | About 17.5 V (D1 is no longer in that path) |
| Charge current | 1.54 A | 1.54 A, sensed at R1's lands |
| Charge voltage | 8.15 V typical, 8.30 V maximum | 8.15 V typical, 8.05 to 8.26 V |
| Charge temperature | Not sensed | Optional pack NTC: about 0 to 50 °C |
| Pack reversed | No protection | Blocked by Q3. The pack then supplies about 0.7 mA (about 1.6 mA with sun) |
| Battery fuse | 7 A | 4 A |
| 5 V output | 5.02 V, 1.8 A continuous, off below 6.02 V, on above 6.55 V | Unchanged. The 3.3 V load now comes out of this budget |
| 3.3 V for the user | About 50 mA, always on | About 300 mA, on only while the 5 V is on |
| Battery drain with the 5 V off | About 0.3 mA (estimate) | About 0.15 mA (estimate) |

The hot threshold is higher than most cells allow for charging (45 °C): the CN3722's
thresholds are fixed, and the pin current has a ±25 % tolerance, which moves each
threshold by about 5 °C. Treat the NTC input as a back-up to the pack's BMS.

The 0.15 mA is made up of R2+R3 42 µA, U4 in standby 24 µA, R17+R18 11 µA, the
CN3722's BAT and CSP pins about 10 µA, R24 6 µA, the CELLX divider 6 µA, the gauge
5 to 15 µA and U3 2 µA, plus the reverse leakage of D1 and D2. The Schottky leakage
is not specified at this voltage and doubles about every 10 °C, so it is the least
certain part.

## Pack reverse-polarity circuit

The usual circuit ties the P-FET's gate to ground. That is not safe on this board,
because the charger can power VBAT by itself. With a reversed pack plugged in and
the sun out, the gate at ground would turn Q3 on into the reversed pack.

v2 uses this instead:

- R24 (1 MΩ, gate to source) holds Q3 off.
- Q4 (2N7002) pulls Q3's gate to ground only while the pack side of Q3 (`VBAT_F`)
  is above Q4's threshold of 1 to 2.5 V. R26 (100 kΩ) feeds Q4's gate.
- R27 (10 kΩ) joins VBAT to the pack side, so the charger can lift the pack
  terminal when nothing drives it. That turns Q3 on for a pack whose BMS has
  locked out and needs a charge voltage to wake.

Both circuits were simulated in ngspice with `solar_2s_pcb/scripts/sim_reverse_pack.py`.
The models are first-order (see the script's header), so the figures show direction
and rough size only.

| Case | Gate to ground (not used) | v2 circuit |
|---|---|---|
| Correct pack, no sun | VBAT 7.4 V, Q3 on | VBAT 7.4 V, Q3 on |
| Correct pack plugged in while charging | Q3 on, charging | Q3 on, charging |
| Reversed pack, no sun | Q3 off, no current | Q3 off. VBAT −0.16 V (held by D2), 0.7 mA from the pack through R27 |
| Reversed pack, then sun | **VBAT pulled to about −5.8 V, then held near 1.9 V with about 2.1 W in Q3 for as long as the sun shines** | Q3 stays off. VBAT 8.15 V, 1.6 mA from the pack |
| Reversed pack plugged in while charging | **The same: VBAT to about −5.9 V, then 2.1 W in Q3** | Q3 stays off. VBAT dips to about 1.5 V and recovers to 8.15 V |
| Pack with its BMS locked out, sun | Charges | Q3 turns on, charges at 1.54 A |
| No pack, sun | VBAT 8.15 V | VBAT 8.15 V |

With a reversed pack Q3 blocks the pack voltage plus the charge voltage, 16.6 V at
most, against its 30 V rating. To the rest of the board a reversed pack looks like
no pack.

## Behaviour that changes for the user

- **A pack NTC needs JP2 cut.** With R7 still in parallel the TEMP pin can never
  reach the cold threshold.
- **Qwiic sensors get no power from the board until JP1 is closed.** A host with
  its own 3.3 V on its Qwiic port no longer needs the cable's red wire removed.
- **The 3.3 V pin on J4, the INA226 and the I²C pull-ups are off while the 5 V is off.**
  The gauge stays powered and keeps counting. A host powered from the board is
  off as well, so it sees nothing new. A host with its own supply and its own
  pull-ups cannot rely on the bus in that state, because the board's pull-up
  resistors then load the bus towards the unpowered rail. On v1 such a host could
  read the gauge of a flat pack while it charged; on v2 it has to wait until the
  5 V is back (above 6.55 V).
- **The gauge's `Config.COMMSH` bit must stay 0**, which is the power-on value and
  the library doesn't set it. With it set, the gauge would shut down when the bus
  sits low.
- **A reversed pack or panel does nothing visible.** With a reversed pack and sun,
  the charger behaves as it does with no pack.

## Firmware

The Solar2S library is written for v1.0 and works on v2 as it is. Two things to revisit
when v2 boards exist:

- `mppPanelVoltage` defaults to 17.9 V. On v2 the INA226 reads about 17.5 V at the
  maximum power point, which is still inside the library's ±0.7 V window. Set it
  to 17.5 for v2.
- The INA226 loses its configuration each time the 5 V turns off. A host powered
  from the board restarts and runs `begin()` again, which sets it up. A host with
  its own supply would keep reading with the INA226's power-on averaging; the
  library has no check for that yet.

## Tests to add to the test plan

[TEST_PLAN.md](TEST_PLAN.md) covers v1.0. v2 adds these, all with a current-limited bench supply first:

1. Reversed supply on J1 (up to 22 V): under 0.1 mA, and nothing behind Q2 goes negative.
2. Reversed supply on J2 (8.4 V): about 0.8 mA. Then with J1 powered: about 1.7 mA, VBAT 8.15 V, Q3 cold.
3. Correct pack: voltage from J2 pin 1 to TP3 at 1.5 A is below 80 mV (fuse plus Q3).
4. A pack with its BMS tripped starts charging.
5. Decade box on J7 with JP2 cut: charging stops above about 30 kΩ and below about 3.2 kΩ. J7 empty: no charging.
6. Below the cut-off: TP5 (+3V3) at 0 V, TP6 (+3V3_GAUGE) at 3.3 V, and the gauge's coulomb count carries on.
7. Battery drain at 5.8 V on J2 with J1 open: about 0.15 mA.
8. CV between 8.05 and 8.26 V.
9. Temperature of D1, Q2 and U6 (at 300 mA) at full charge current.

## Board size

v1.0 is 100 × 70 mm. Its footprints, measured from `solar_2s.kicad_pcb`, cover
1,692 mm² of courtyard on 7,000 mm², so the board is 24 % filled. The v2 parts
cover 1,917 mm² (courtyards summed from the footprint libraries).

| Outline | Area against v1 | Fill, v2 parts as they are | Fill with the smaller parts below |
|---|---|---|---|
| 100 × 70 mm | 100 % | 27 % | 22 % |
| 80 × 55 mm | 63 % | 44 % | 34 % |
| **75 × 50 mm** | **54 %** | **51 %** | 40 % |
| 70 × 50 mm | 50 % | 55 % | 43 % |
| 65 × 45 mm | 42 % | 66 % | 51 % |
| 60 × 45 mm | 39 % | 71 % | 56 % |

A single-sided, two-layer board with through-hole connectors on its edges is
comfortable to place and route up to about 50 to 55 % fill. So:

- **75 × 50 mm needs no part changes.** That is the suggested target.
- **About 65 × 45 mm** needs smaller parts for the biggest footprints. These cut
  the courtyard total to about 1,500 mm²:

  | Part | Now | Smaller | Saves | To check first |
  |---|---|---|---|---|
  | L1 33 µH | 12 × 12 mm | 8 × 8 mm | 85 mm² | Saturation above 2 A, and its resistance (heat) |
  | L2 10 µH | 12 × 12 mm | 7 × 7 mm | 103 mm² | Saturation above the LMR33620's 4 A current limit |
  | D1, D2 SS54 | SMC | SMA (SS34) | 82 mm² | About 0.3 W each in a smaller package |
  | R22, R10 10 mΩ | 2512 | 1206 | 39 mm² | Under 50 mW each, so the rating is not a concern |
  | J1, J3 | 5.08 mm screw terminal | 3.5 mm | 104 mm² | Wire size the terminal accepts |

  No replacement part has been chosen or checked against a datasheet yet.
- **Below about 60 × 45 mm** needs 0402 passives (about 100 mm² more), parts on
  both sides or four layers, and gives up hand-probing. Not suggested for this board.

What limits the size is heat, not area. At full charge current and full 5 V load
the board dissipates roughly 2.5 to 3 W (calculated). By the usual rule for a bare
board in still air, that is an average rise of about 20 °C on 100 × 70 mm, about
40 °C on 75 × 50 mm and about 50 °C on 65 × 45 mm, and the hot parts sit above
the average. **Measure the temperature rise of a v1.0 board at full load before
fixing the v2 outline.** Scale it by the area ratio to see what the smaller board would do.

Other things that set the outline: the connectors need about 70 mm of board edge,
the four M3 holes take 150 mm² (M2.5 or two holes would do on a smaller board),
and the placement in `gen_pcb.py` is a table of coordinates for 100 × 70 mm that
has to be rewritten for v2 at any size.

## Still open

- **Layout**: placement, routing, DRC, fab files and a v2 silkscreen label. D1 is
  now in the charger's switching loop (Q1 → D1 → D2), so keep that loop tight.
  Q2, Q3 and U6 need copper for heat. Route the R1 sense pair as a pair. Widen
  the 5 V trace to J4.
- **Fab outputs**: `export_fab.py` has to leave the solder jumpers and test points
  out of the BOM and placement files, and the JLC rotations for U5, U6, Q2, Q4,
  D7 and J7 need checking.
- **DigiKey numbers** for the new parts (`digikey_lookup.py`, needs API keys).
- **Measurements on v1.0 that v2 relies on**: the temperature rise at full load
  (board size) and the supply current with J1 open and 5.8 V on J2 (the D1 move).
- `docs/Solar2S_datasheet.pdf`, the READMEs' spec tables and TEST_PLAN.md get their
  v2 versions once there is a layout.
