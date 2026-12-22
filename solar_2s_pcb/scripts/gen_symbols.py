"""
gen_symbols.py - writes the project symbol library  solar2s.kicad_sym
containing the parts KiCad's stock libraries don't have:

  * CN3722   - Consonance MPPT solar charge controller (TSSOP-16)
  * PMOS_SO8 - generic SO-8 P-channel MOSFET, pins 1-3 = S, 4 = G, 5-8 = D (AO4459 etc.)
  * Shunt_Kelvin - 2512 resistor with separate sense takeoffs at its two lands
  * PMOS_SOT23 - SOT-23 P-channel MOSFET, 1 = G, 2 = S, 3 = D (PMV100EPA)
  * LDO_SOT223_IGO - SOT-223 LDO with pin 1 = VIN, 2 = GND, 3 = VOUT (AP2114HA)
  * NMOS_SOT23 - SOT-23 N-channel MOSFET, 1 = G, 2 = S, 3 = D (2N7002)

Pin numbers/names come straight from the CN3722 datasheet pin table.
"""
import os

def pin(num, name, x, y, ang, ptype="passive", length=2.54):
    return (f'      (pin {ptype} line (at {x} {y} {ang}) (length {length})\n'
            f'        (name "{name}" (effects (font (size 1.27 1.27))))\n'
            f'        (number "{num}" (effects (font (size 1.27 1.27))))\n      )\n')

def symbol(name, ref, value, footprint, datasheet, rect, pins, desc):
    x1, y1, x2, y2 = rect
    s  = f'  (symbol "{name}" (in_bom yes) (on_board yes)\n'
    s += f'    (property "Reference" "{ref}" (at {x1} {y1 + 1.27} 0) (effects (font (size 1.27 1.27)) (justify left bottom)))\n'
    s += f'    (property "Value" "{value}" (at {x1} {y2 - 1.27} 0) (effects (font (size 1.27 1.27)) (justify left top)))\n'
    s += f'    (property "Footprint" "{footprint}" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))\n'
    s += f'    (property "Datasheet" "{datasheet}" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))\n'
    s += f'    (property "ki_description" "{desc}" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))\n'
    s += f'    (symbol "{name}_0_1"\n'
    s += f'      (rectangle (start {x1} {y1}) (end {x2} {y2}) (stroke (width 0.254) (type default)) (fill (type background)))\n'
    s += f'    )\n    (symbol "{name}_1_1"\n'
    s += "".join(pins)
    s += '    )\n  )\n'
    return s

# ---------------- CN3722 ----------------
# Body from x=-10.16..10.16, y=12.7..-15.24 ; pins 2.54 long outside the body.
L, Rx = -12.7, 12.7
cn = [
    pin(15, "VCC",  L, 10.16, 0, "power_in"),
    pin(1,  "VG",   L, 7.62, 0),
    pin(16, "DRV",  L, 5.08, 0, "output"),
    pin(7,  "MPPT", L, 0, 0, "input"),
    pin(6,  "TEMP", L, -2.54, 0, "input"),
    pin(4,  "~{CHRG}", L, -7.62, 0, "open_collector"),
    pin(5,  "~{DONE}", L, -10.16, 0, "open_collector"),
    pin(13, "CSP",  Rx, 10.16, 180, "input"),
    pin(14, "BAT",  Rx, 7.62, 180, "input"),
    pin(10, "FB",   Rx, 2.54, 180, "input"),
    pin(8,  "COM1", Rx, -2.54, 180),
    pin(9,  "COM2", Rx, -5.08, 180),
    pin(11, "COM3", Rx, -7.62, 180),
    pin(12, "NC",   Rx, -10.16, 180, "no_connect"),
    pin(2,  "PGND", -2.54, -17.78, 90, "power_in"),
    pin(3,  "GND",  2.54, -17.78, 90, "power_in"),
]
cn3722 = symbol("CN3722", "U", "CN3722", "Package_SO:TSSOP-16_4.4x5mm_P0.65mm",
                "http://www.consonance-elec.com/pdf/datasheet/DSE-CN3722.pdf",
                (-10.16, 12.7, 10.16, -15.24), cn,
                "5A multi-chemistry PWM buck charger controller with solar MPPT, TSSOP-16")

# ---------------- PMOS SO-8 ----------------
# Stacked pins: 1,2,3 (S) share one point at the top, 5..8 (D) share one at the bottom.
pm = [pin(4, "G", -7.62, 0, 0)]
for i, n in enumerate((1, 2, 3)):
    pm.append(pin(n, "S", 2.54, 7.62, 270))
for n in (5, 6, 7, 8):
    pm.append(pin(n, "D", 2.54, -7.62, 90))
pmos = symbol("PMOS_SO8", "Q", "PMOS_SO8", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
              "https://www.aosmd.com/pdfs/datasheet/AO4459.pdf",
              (-5.08, 5.08, 5.08, -5.08), pm,
              "P-channel MOSFET in SO-8, S=1,2,3 G=4 D=5..8")

shunt = symbol("Shunt_Kelvin", "R", "Shunt_Kelvin", "solar2s:R_2512_Kelvin", "",
               (-5.08, 5.08, 5.08, -5.08),
               [pin(1, "IN", -7.62, 2.54, 0), pin(2, "OUT", 7.62, 2.54, 180),
                pin(3, "S+", -7.62, -2.54, 0), pin(4, "S-", 7.62, -2.54, 180)],
               "Two-terminal shunt with isolated PCB sense routes")

# ---------------- PMOS SOT-23 ----------------
# Nexperia/JEDEC SOT-23 FET pinout: 1 = G, 2 = S, 3 = D (PMV100EPA datasheet, table 2).
pmos23 = symbol("PMOS_SOT23", "Q", "PMOS_SOT23", "Package_TO_SOT_SMD:SOT-23",
                "https://assets.nexperia.com/documents/data-sheet/PMV100EPA.pdf",
                (-5.08, 5.08, 5.08, -5.08),
                [pin(1, "G", -7.62, 0, 0), pin(2, "S", 2.54, 7.62, 270), pin(3, "D", 2.54, -7.62, 90)],
                "P-channel MOSFET in SOT-23, G=1 S=2 D=3")

# ---------------- NMOS SOT-23 ----------------
# 2N7002 (JSCJ datasheet): 1 = G, 2 = S, 3 = D.  Drain drawn at the top.
nmos23 = symbol("NMOS_SOT23", "Q", "NMOS_SOT23", "Package_TO_SOT_SMD:SOT-23", "",
                (-5.08, 5.08, 5.08, -5.08),
                [pin(1, "G", -7.62, 0, 0), pin(3, "D", 2.54, 7.62, 270), pin(2, "S", 2.54, -7.62, 90)],
                "N-channel MOSFET in SOT-23, G=1 S=2 D=3")

# ---------------- 3-pin LDO, SOT-223 "HA" pinout ----------------
# AP2114HA: pin 1 = VIN, pin 2 (and tab) = GND, pin 3 = VOUT (datasheet pin table, SOT-223 (HA)).
# Not the AMS1117 order (1 = GND, 2 = VOUT, 3 = VIN), hence its own symbol.
ldo = symbol("LDO_SOT223_IGO", "U", "LDO_SOT223_IGO", "Package_TO_SOT_SMD:SOT-223-3_TabPin2",
             "https://www.diodes.com/assets/Datasheets/AP2114.pdf",
             (-5.08, 2.54, 5.08, -5.08),
             [pin(1, "VI", -7.62, 0, 0, "power_in"), pin(3, "VO", 7.62, 0, 180, "power_out"),
              pin(2, "GND", 0, -7.62, 90, "power_in")],
             "Fixed LDO in SOT-223, pin 1 = VIN, 2/tab = GND, 3 = VOUT (AP2114HA)")

out = os.path.join(os.path.dirname(__file__), "..", "solar2s.kicad_sym")
with open(out, "w") as f:
    f.write('(kicad_symbol_lib (version 20220914) (generator solar2s_gen)\n')
    f.write(cn3722)
    f.write(pmos)
    f.write(shunt)
    f.write(pmos23)
    f.write(nmos23)
    f.write(ldo)
    f.write(')\n')
print("wrote", os.path.abspath(out))
