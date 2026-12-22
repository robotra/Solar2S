"""
gen_sch.py - builds  solar_2s.kicad_sch  from design.py

How it works (KiCad 7 file format):
  1. Each symbol used is copied out of the stock KiCad library (or our solar2s lib)
     into the schematic's  (lib_symbols ...)  cache, so the file is self-contained.
  2. Parts are auto-placed in four labelled blocks (charger / gauge / buck / I/O).
  3. Instead of drawing wires, a *net label* is dropped exactly on every pin end.
     In KiCad two labels with the same name are electrically connected, so this
     produces a correct, ERC-checkable schematic that's still readable.
  4. Pins we leave open get a no-connect (X) flag; nets fed only by connectors
     get a PWR_FLAG so ERC knows they're intentionally powered from off-board.
"""
import re, uuid, math, os, datetime
from design import PARTS, nets

KICAD_SYM = os.path.join(os.environ.get("KICAD_SHARE_DIR", "/usr/share/kicad"), "symbols")
HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, ".."))
PROJECT_NAME = "solar_2s"
ROOT_UUID = str(uuid.uuid5(uuid.NAMESPACE_DNS, "solar_2s_root"))

def uid():
    return str(uuid.uuid4())

# ---------------------------------------------------------------------------
# Tiny s-expression helpers: we only need "find the balanced (...) block".
# ---------------------------------------------------------------------------
def block_at(text, start):
    """Return the balanced parenthesised block beginning at text[start] == '('."""
    depth, i, in_str = 0, start, False
    while i < len(text):
        ch = text[i]
        if in_str:
            if ch == "\\": i += 1
            elif ch == '"': in_str = False
        elif ch == '"': in_str = True
        elif ch == "(": depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1
    raise ValueError("unbalanced")

_lib_cache = {}
def lib_text(lib):
    if lib not in _lib_cache:
        path = (os.path.join(PROJ, "solar2s.kicad_sym") if lib == "solar2s"
                else os.path.join(KICAD_SYM, lib + ".kicad_sym"))
        with open(path, encoding="utf-8") as source:
            _lib_cache[lib] = source.read()
    return _lib_cache[lib]

def find_symbol(lib, name):
    t = lib_text(lib)
    m = re.search(r'\n\s*\(symbol "%s"' % re.escape(name), t)
    if not m:
        raise KeyError(f"{lib}:{name}")
    return block_at(t, t.index("(", m.start()))

def flattened_symbol(lib_id):
    """Get symbol text renamed to 'lib:name'. Resolves (extends ...) inheritance."""
    lib, name = lib_id.split(":")
    s = find_symbol(lib, name)
    ext = re.search(r'\(extends "([^"]+)"\)', s)
    if ext:
        parent = find_symbol(lib, ext.group(1))
        # child's properties override parent's
        for prop in ("Value", "Footprint", "Datasheet", "Description", "ki_description", "ki_keywords", "ki_fp_filters"):
            cm = re.search(r'\(property "%s" "([^"]*)"' % prop, s)
            if cm:
                parent = re.sub(r'(\(property "%s" ")[^"]*(")' % prop,
                                lambda m: m.group(1) + cm.group(1) + m.group(2), parent, count=1)
        s = parent.replace(f'"{ext.group(1)}_', f'"{name}_')
        s = s.replace(f'(symbol "{ext.group(1)}"', f'(symbol "{name}"', 1)
    s = s.replace(f'(symbol "{name}"', f'(symbol "{lib_id}"', 1)
    return s

def symbol_pins(sym_text):
    """[(number, name, type, x, y, angle)] in library coordinates (y up)."""
    pins = []
    for m in re.finditer(r'\(pin (\w+) \w+\s*\(at ([-\d.]+) ([-\d.]+) (\d+)\)', sym_text):
        blk = block_at(sym_text, m.start())
        nm = re.search(r'\(name "([^"]*)"', blk).group(1)
        no = re.search(r'\(number "([^"]*)"', blk).group(1)
        pins.append((no, nm, m.group(1), float(m.group(2)), float(m.group(3)), int(m.group(4))))
    return pins

# ---------------------------------------------------------------------------
# Geometry: library coords (y up) -> schematic coords (y down) with rotation
# ---------------------------------------------------------------------------
def to_sheet(sx, sy, rot, px, py):
    r = math.radians(rot)
    rx = px * math.cos(r) - py * math.sin(r)
    ry = px * math.sin(r) + py * math.cos(r)
    return round(sx + rx, 2), round(sy - ry, 2)

def snap(v, g=2.54):
    return round(round(v / g) * g, 2)

# ---------------------------------------------------------------------------
# Layout: which parts go in which block, and where each block lives (A3 sheet).
# ---------------------------------------------------------------------------
BLOCKS = [
    ("1. SOLAR CHARGER (CN3722) + INA226 SOLAR MONITOR",
     (12.7, 25.4), ["U1", "Q1", "U5", "R1", "Q2", "JP2", "R22", "C24", "D6", "D1", "D2", "L1", "C1", "C2", "C3", "C4", "C5", "C6",
                    "R2", "R3", "C7", "R4", "R5", "C8", "R6", "C9", "C10", "R7",
                    "R8", "D3", "R9", "D4", "D7", "R23", "R25", "R28"]),
    ("2. FUEL GAUGE (MAX17261, I2C 0x36) + ALWAYS-ON 3.3 V + PACK REVERSE BLOCK",
     (215.9, 25.4), ["U2", "U3", "Q3", "R10", "F1", "R11", "R12", "R13", "C11", "C12",
                     "R14", "R15", "R16", "C13", "C14", "R24", "Q4", "R26", "R27"]),
    ("3. 5 V / 2 A BUCK (cutoff 6.0 V / restart 6.55 V) + SWITCHED 3.3 V",
     (12.7, 160.02), ["U4", "U6", "L2", "C15", "C16", "C17", "R17", "R18", "C18", "C19",
                      "R19", "R20", "C20", "C21", "C22", "C25", "C23", "R21", "D5", "C26", "C27"]),
    ("4. CONNECTORS & MOUNTING",
     (215.9, 160.02), ["J1", "J2", "J3", "J4", "J5", "J6", "J7", "JP1", "H1", "H2", "H3", "H4",
                       "TP1", "TP2", "TP3", "TP4", "TP5", "TP6"]),
]
FIXED = {"Q3": (317.5, 116.84), "Q4": (373.38, 116.84)}   # big parts placed clear of the auto column and grid
NOT_IN_BOM = ("Mechanical:MountingHole", "Connector:TestPoint")   # nothing to buy or place
TWO_TERMINAL_ROT = {"Device:R": 90, "Device:C": 90, "Device:L": 90, "Device:Fuse": 90}

def build():
    by_ref = {p["ref"]: p for p in PARTS}
    lib_ids = sorted({p["symbol"] for p in PARTS} | {"power:PWR_FLAG"})
    sym_txt = {lid: flattened_symbol(lid) for lid in lib_ids}
    sym_pins = {lid: symbol_pins(t) for lid, t in sym_txt.items()}

    items = []          # schematic body s-exprs
    label_pts = set()   # avoid duplicate labels on stacked pins
    placed = {}

    def add_label(net, x, y, ang):
        key = (net, x, y)
        if key in label_pts:
            return
        label_pts.add(key)
        just = "right" if ang in (180, 270) else "left"
        items.append(f'  (label "{net}" (at {x} {y} {ang}) (fields_autoplaced)\n'
                     f'    (effects (font (size 1.27 1.27)) (justify {just} bottom)) (uuid {uid()}))')

    def place(p, x, y, rot):
        lid = p["symbol"]
        x, y = snap(x), snap(y)
        placed[p["ref"]] = (x, y, rot)
        pins = sym_pins[lid]
        pin_xml = "".join(f'    (pin "{no}" (uuid {uid()}))\n' for no, *_ in pins)
        fp = p["footprint"]
        extra_fields = "".join(
            f'    (property "{name}" "{value}" (at {x} {y} 0) (effects (font (size 1.27 1.27)) hide))\n'
            for name, value in (("MPN", p["mpn"]), ("LCSC", p["lcsc"]),
                                ("DigiKey", p["digikey"]), ("Description", p["desc"])) if value
        )
        # property text positions: above / below the part
        ys = [to_sheet(x, y, rot, px, py)[1] for _, _, _, px, py, _ in pins] or [y]
        # leave room for net labels that stick out of top/bottom pins
        pin_angles = [(pang + rot) % 360 for *_, pang in pins]
        # (a label on a vertical pin runs along the pin's axis: allow for the length of its net name)
        def reach(angle):
            names = [p["pins"].get(no) or "" for no, *_rest, pang in pins if (pang + rot) % 360 == angle]
            return max(8.89, 2.5 + 1.15 * max(map(len, names))) if names else 3.81
        top = min(ys + [y]) - reach(270)
        bot = max(ys + [y]) + reach(90)
        if lid in TWO_TERMINAL_ROT or lid.startswith("Device:D") or lid.startswith("Device:LED"):
            top, bot = y - 2.54, y + 2.54
        items.append(
            f'  (symbol (lib_id "{lid}") (at {x} {y} {rot}) (unit 1)\n'
            f'    (in_bom {"no" if p["symbol"] in NOT_IN_BOM or p["symbol"].startswith("Jumper:SolderJumper") else "yes"}) (on_board yes) '
            f'(dnp {"yes" if p["dnp"] else "no"}) (uuid {uid()})\n'
            f'    (property "Reference" "{p["ref"]}" (at {x} {top} {rot}) (effects (font (size 1.27 1.27))))\n'
            f'    (property "Value" "{p["value"]}" (at {x} {bot} {rot}) (effects (font (size 1.27 1.27))))\n'
            f'    (property "Footprint" "{fp}" (at {x} {y} 0) (effects (font (size 1.27 1.27)) hide))\n'
            f'    (property "Datasheet" "" (at {x} {y} 0) (effects (font (size 1.27 1.27)) hide))\n'
            + extra_fields + pin_xml +
            f'    (instances (project "{PROJECT_NAME}" (path "/{ROOT_UUID}" (reference "{p["ref"]}") (unit 1))))\n'
            f'  )')
        # labels / no-connects on every pin
        for no, nm, ptype, px, py, pang in pins:
            ax, ay = to_sheet(x, y, rot, px, py)
            net = p["pins"].get(no, None)
            if net is None:
                items.append(f'  (no_connect (at {ax} {ay}) (uuid {uid()}))')
            else:
                add_label(net, ax, ay, (pang + rot + 180) % 360)

    def extent(lid, rot):
        pts = [to_sheet(0, 0, rot, px, py) for _, _, _, px, py, _ in sym_pins[lid]] or [(0, 0)]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return min(xs), max(xs), min(ys), max(ys)

    # ---- place each block ------------------------------------------------
    for title, (bx, by), refs in BLOCKS:
        items.append(f'  (text "{title}" (at {bx} {by - 7.62} 0)\n'
                     f'    (effects (font (size 2.54 2.54) (thickness 0.5) bold) (justify left bottom)) (uuid {uid()}))')
        bottom = 250 if "J1" in refs else by + 120
        items.append(f'  (rectangle (start {bx - 2.54} {by - 12.7}) (end {bx + 195} {bottom})\n'
                     f'    (stroke (width 0.2) (type dash)) (fill (type none)) (uuid {uid()}))')
        big = [r for r in refs if by_ref[r]["symbol"] not in TWO_TERMINAL_ROT
               and not by_ref[r]["symbol"].startswith(("Device:D", "Device:LED"))]
        small = [r for r in refs if r not in big]
        if "U1" in refs:
            for ref, x, y in (("U1", 38.1, 48.26), ("Q1", 66.04, 124.46), ("Q2", 114.3, 121.92),
                              ("U5", 38.1, 101.6), ("R1", 160.02, 134.62), ("JP2", 38.1, 137.16)):
                place(by_ref[ref], x, y, 0)
            for i, ref in enumerate(small):
                lid = by_ref[ref]["symbol"]
                place(by_ref[ref], 93.98 + 45.72 * (i % 3), by + 5.08 + 9.65 * (i // 3),
                      TWO_TERMINAL_ROT.get(lid, 0))
            continue
        if "J1" in refs:
            for x, positions in ((241.3, (("J1", 175.26), ("J2", 193.04), ("J3", 210.82), ("J4", 228.6))),
                                 (302.26, (("J5", 175.26), ("J6", 195.58), ("J7", 213.36))),
                                 (335.28, (("JP1", 177.8),)),
                                 (365.76, (("H1", 175.26), ("H2", 185.42), ("H3", 195.58), ("H4", 205.74))),
                                 # test points: the net label hangs down from each pad, so leave 20 mm below
                                 (386.08, (("TP1", 175.26), ("TP2", 195.58), ("TP3", 215.9))),
                                 (401.32, (("TP4", 175.26), ("TP5", 195.58), ("TP6", 215.9)))):
                for ref, y in positions:
                    place(by_ref[ref], x, y, 0)
            continue
        # parts with a fixed spot (kept clear of the auto-placed column and grid)
        for r, (fx, fy) in FIXED.items():
            if r in big:
                place(by_ref[r], fx, fy, 0)
                big.remove(r)
        # big parts: column on the left of the block, labels need ~22 mm each side
        cx, cy = bx + 25.4, by + 5.08
        col_bottom = by + 110
        for r in big:
            lid = by_ref[r]["symbol"]
            x0, x1, y0, y1 = extent(lid, 0)
            if cy - y0 + (y1 - y0) > col_bottom:
                cx += 60; cy = by + 5.08
            place(by_ref[r], cx, cy - y0 + 2.54, 0)
            cy += (y1 - y0) + 25.4
        # small two-terminal parts: grid to the right
        gx0 = bx + 78.74
        col_w, row_h = 45.72, 12.7
        ncols = 3
        for i, r in enumerate(small):
            lid = by_ref[r]["symbol"]
            rot = TWO_TERMINAL_ROT.get(lid, 0)
            col, row = i % ncols, i // ncols
            place(by_ref[r], gx0 + col * col_w, by + 5.08 + row * row_h * 1.0, rot)

    # ---- PWR_FLAGs for nets that have power_in pins but no power_out driver
    pin_type = {}
    for p in PARTS:
        for no, nm, ptype, *_ in sym_pins[p["symbol"]]:
            pin_type[(p["ref"], no)] = ptype
    flag_nets = []
    for net, conns in nets().items():
        types = {pin_type.get(c) for c in conns}
        if "power_in" in types and "power_out" not in types:
            flag_nets.append(net)
    fx, fy = 279.4, 238.76
    items.append(f'  (text "Power flags (tell ERC these nets are fed from off-board connectors)" (at {fx - 5} {fy - 7.62} 0)\n'
                 f'    (effects (font (size 1.27 1.27)) (justify left bottom)) (uuid {uid()}))')
    for i, net in enumerate(sorted(flag_nets)):
        x, y = snap(fx + i * 22.86), snap(fy)
        items.append(
            f'  (symbol (lib_id "power:PWR_FLAG") (at {x} {y} 0) (unit 1)\n'
            f'    (in_bom yes) (on_board yes) (dnp no) (uuid {uid()})\n'
            f'    (property "Reference" "#FLG{i+1:02d}" (at {x} {y - 5} 0) (effects (font (size 1.27 1.27)) hide))\n'
            f'    (property "Value" "PWR_FLAG" (at {x} {y - 3.81} 0) (effects (font (size 1.27 1.27))))\n'
            f'    (property "Footprint" "" (at {x} {y} 0) (effects (font (size 1.27 1.27)) hide))\n'
            f'    (property "Datasheet" "" (at {x} {y} 0) (effects (font (size 1.27 1.27)) hide))\n'
            f'    (pin "1" (uuid {uid()}))\n'
            f'    (instances (project "{PROJECT_NAME}" (path "/{ROOT_UUID}" (reference "#FLG{i+1:02d}") (unit 1))))\n'
            f'  )')
        add_label(net, x, y, 270)

    # ---- design notes on the sheet ----------------------------------------
    notes = [
        "DESIGN NOTES",
        "- Battery must be a 2S Li-ion pack WITH its own protection BMS (over-charge / over-discharge / short).",
        "- Charge CV is 8.15 V nominal, 8.26 V calculated maximum.  Charge current 1.54 A = 0.2 V / R1 (Kelvin pads 3, 4).",
        "- Pack NTC (10k at 25 C) on J7: cut JP2 first.  JP2 bridged = fixed 10k R7, no temperature cut-off.",
        "- Q2 / Q3 block a reversed panel / pack.  Q4 turns Q3 on only while the pack side is positive; R27 lets the charger wake a locked-out BMS.",
        "- D6 (bidirectional TVS) is at J1, ahead of Q2.  D1 between Q1 and L1 (CN3722 Fig. 1) stops night back-feed.  F1 is 4 A.",
        "- +3V3 (U6, from +5V) turns off with the 5 V; +3V3_GAUGE (U3) feeds only U2.  Qwiic power needs JP1 closed.",
        "- R28 limits the current into U5's SCL pin (maximum VS + 0.3 V) while U5 is unpowered.",
        "- 5 V buck turns OFF below 6.02 V and back ON above 6.55 V (R17/R18 on EN).",
        "- MAX17261 needs a one-time init from the host after power-up (see firmware/). Keep Config.COMMSH = 0.",
        "- R10 Kelvin sense: U2 pin 9 (CSPL) to BATN side, U2 pin 7 (CSN) to GND side of R10.",
    ]
    for i, n in enumerate(notes):
        items.append(f'  (text "{n}" (at 15.24 {245 + i * 3.05} 0)\n'
                     f'    (effects (font (size 1.27 1.27) {"bold" if i == 0 else ""}) (justify left bottom)) (uuid {uid()}))')

    today = datetime.date.today().isoformat()
    out = ['(kicad_sch (version 20230121) (generator eeschema)',
           f'  (uuid {ROOT_UUID})',
           '  (paper "A3")',
           '  (title_block (title "Solar 2S Li-ion Charger + Fuel Gauge + 5V/2A")'
           f' (date "{today}") (rev "2.0") (comment 1 "Generated from scripts/design.py"))',
           '  (lib_symbols']
    for lid in lib_ids:
        out.append("    " + sym_txt[lid].expandtabs(2).replace("\n", "\n    "))
    out.append('  )')
    out += items
    out.append('  (sheet_instances (path "/" (page "1")))')
    out.append(')')
    path = os.path.join(PROJ, PROJECT_NAME + ".kicad_sch")
    with open(path, "w", encoding="utf-8") as target:
        target.write("\n".join(out) + "\n")
    print("wrote", path, "flags on:", flag_nets)

if __name__ == "__main__":
    build()
