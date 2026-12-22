#!/usr/bin/env python3
"""
gen_doc_schematic.py - the documentation schematic (docs/schematic/ at the repository root).

The project schematic (solar_2s.kicad_sch, made by gen_sch.py) puts each part on
its own with a net label on every pin. That's fine for a machine, but hard to
read. This script draws the same circuit the way a reviewer expects:

  * hierarchical: a cover sheet (block diagram, sheet index, notes) and one
    sheet per function
  * power flows left to right; positive rails point up, grounds point down
  * the power path and local circuits are wired; labels only where a wire
    would cross the sheet; hierarchical labels between sheets
  * a junction dot at every T and never a 4-way junction; no-connect flags on
    unused pins; decoupling capacitors drawn at the pin they serve
  * design equations next to the circuits they set

Connectivity is checked, not trusted: after writing the files it runs
kicad-cli, exports the netlist and compares every net pin-for-pin with
design.py. It also runs ERC and exports docs/Solar2S_schematic.pdf (repository root).

    python3 scripts/gen_doc_schematic.py          (needs kicad-cli for the checks/PDF)

It doesn't touch the released project files.
"""
import math, os, re, shutil, subprocess, sys, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import design  # noqa: E402

PROJ = os.path.abspath(os.path.join(HERE, ".."))
SRC_SCH = os.path.join(PROJ, "solar_2s.kicad_sch")
DOCS = os.path.abspath(os.path.join(PROJ, "..", "docs"))    # repository-root docs/
OUT = os.path.join(DOCS, "schematic")
PDF = os.path.join(DOCS, "Solar2S_schematic.pdf")
PROJECT = "solar2s_schematic"
DATE, REV = "2026-12-21", "2.0"      # board v2: schematic only so far
NS = uuid.UUID("6b1d0c52-6c58-4a7e-9a1e-50a12c0de2c5")
FS = 1.27                      # standard text size (mm)


def uid(*k):
    return str(uuid.uuid5(NS, "|".join(map(str, k))))


def q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def f(v):
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


# ---------------------------------------------------------------------------
# s-expressions (just enough to read the embedded library symbols)
# ---------------------------------------------------------------------------
TOK = re.compile(r'\s*(?:(\()|(\))|("(?:[^"\\]|\\.)*")|([^\s()"]+))')


def parse(text):
    pos, stack, cur = 0, [], []
    while pos < len(text):
        m = TOK.match(text, pos)
        if not m:
            break
        pos = m.end()
        if m.group(1):
            stack.append(cur); cur = []
        elif m.group(2):
            done = cur; cur = stack.pop(); cur.append(done)
        elif m.group(3) is not None:
            cur.append(m.group(3)[1:-1])
        else:
            cur.append(m.group(4))
    return cur[0]


def block(text, start):
    """Balanced (...) substring starting at text[start] == '('."""
    depth, i, instr = 0, start, False
    while True:
        c = text[i]
        if instr:
            if c == "\\": i += 1
            elif c == '"': instr = False
        elif c == '"': instr = True
        elif c == "(": depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1


def kids(node, key):
    return [e for e in node if isinstance(e, list) and e and e[0] == key]


# ---------------------------------------------------------------------------
# Library symbols: taken from the project schematic, so they are identical
# ---------------------------------------------------------------------------
SRC = open(SRC_SCH, encoding="utf-8").read()
LIBTEXT = {}
_lib_start = SRC.index("(lib_symbols")
_lib_block = block(SRC, _lib_start)
for m in re.finditer(r'\n    \(symbol "([^"]+)"', _lib_block):
    LIBTEXT[m.group(1)] = block(_lib_block, m.start() + 5)

# Bodies of symbols without a rectangle (lib coords, Y up): x0, y0, x1, y1
DEFAULT_BODY = {
    "Device:R": (-1.016, -2.54, 1.016, 2.54), "Device:L": (-1.016, -2.54, 1.016, 2.54),
    "Device:C": (-2.032, -0.762, 2.032, 0.762), "Device:Fuse": (-0.762, -2.54, 0.762, 2.54),
    "Device:D_Schottky": (-1.27, -1.27, 1.27, 1.27), "Device:D_Zener": (-1.27, -1.27, 1.27, 1.27),
    "Device:D_TVS": (-2.54, -1.27, 2.54, 1.27), "Connector:TestPoint": (-0.762, 0, 0.762, 4.064),
    "Jumper:SolderJumper_2_Open": (-1.27, -1.016, 1.27, 1.016),
    "Jumper:SolderJumper_2_Bridged": (-1.27, -1.016, 1.27, 1.016),
    "Device:LED": (-1.27, -1.27, 1.27, 1.27), "Mechanical:MountingHole": (-2.54, -2.54, 2.54, 2.54),
}


class Lib:
    def __init__(self, name, text):
        self.name, self.text, self.pins = name, text, {}
        xs, ys = [], []

        def walk(n):
            for e in n:
                if not isinstance(e, list):
                    continue
                if e[0] == "pin":
                    at = kids(e, "at")[0]
                    num = kids(e, "number")[0][1]
                    self.pins[num] = (float(at[1]), float(at[2]), float(at[3]))
                elif e[0] == "rectangle":
                    s, t = kids(e, "start")[0], kids(e, "end")[0]
                    xs.extend([float(s[1]), float(t[1])]); ys.extend([float(s[2]), float(t[2])])
                elif e[0] == "symbol":
                    walk(e)
        walk(parse(text))
        self.body = (min(xs), min(ys), max(xs), max(ys)) if xs else DEFAULT_BODY.get(name, (-1, -1, 1, 1))


# Power ports. Each defines a global net named after itself.
PLIB = "solar2s_doc"


def _power_lib(name, style, prefix=PLIB + ":"):
    if style == "pos":       # arrow up
        gfx = ("(polyline (pts (xy -0.762 1.27) (xy 0 2.54)) (stroke (width 0) (type default)) (fill (type none)))"
               "(polyline (pts (xy 0 0) (xy 0 2.54)) (stroke (width 0) (type default)) (fill (type none)))"
               "(polyline (pts (xy 0 2.54) (xy 0.762 1.27)) (stroke (width 0) (type default)) (fill (type none)))")
        val, ref, pang = 3.556, -3.81, 90
    elif style == "gnd":     # filled-outline triangle
        gfx = ("(polyline (pts (xy 0 0) (xy 0 -1.27) (xy 1.27 -1.27) (xy 0 -2.54) (xy -1.27 -1.27) (xy 0 -1.27)) "
               "(stroke (width 0) (type default)) (fill (type none)))")
        val, ref, pang = -3.81, -6.35, 270
    else:                    # "bat": three bars - battery negative / gauge reference
        gfx = ("(polyline (pts (xy 0 0) (xy 0 -1.27)) (stroke (width 0) (type default)) (fill (type none)))"
               "(polyline (pts (xy -1.27 -1.27) (xy 1.27 -1.27)) (stroke (width 0) (type default)) (fill (type none)))"
               "(polyline (pts (xy -0.762 -1.778) (xy 0.762 -1.778)) (stroke (width 0) (type default)) (fill (type none)))"
               "(polyline (pts (xy -0.254 -2.286) (xy 0.254 -2.286)) (stroke (width 0) (type default)) (fill (type none)))")
        val, ref, pang = -3.81, -6.35, 270
    if style == "flag":
        return (f'(symbol "{prefix}PWR_FLAG" (power) (pin_numbers hide) (pin_names (offset 0) hide) (in_bom yes) (on_board yes)\n'
                f'      (property "Reference" "#FLG" (at 0 1.905 0) (effects (font (size 1.27 1.27)) hide))\n'
                f'      (property "Value" "PWR_FLAG" (at 0 3.81 0) (effects (font (size 1.27 1.27))))\n'
                f'      (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))\n'
                f'      (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))\n'
                f'      (symbol "PWR_FLAG_0_0" (pin power_out line (at 0 0 90) (length 0) (name "pwr" (effects (font (size 1.27 1.27))))'
                f' (number "1" (effects (font (size 1.27 1.27))))))\n'
                f'      (symbol "PWR_FLAG_0_1" (polyline (pts (xy 0 0) (xy 0 1.27) (xy -1.016 1.905) (xy 0 2.54) (xy 1.016 1.905) (xy 0 1.27))'
                f' (stroke (width 0) (type default)) (fill (type none))))\n'
                f'    )')
    return (f'(symbol "{prefix}{name}" (power) (pin_names (offset 0)) (in_bom yes) (on_board yes)\n'
            f'      (property "Reference" "#PWR" (at 0 {ref} 0) (effects (font (size 1.27 1.27)) hide))\n'
            f'      (property "Value" "{name}" (at 0 {val} 0) (effects (font (size 1.27 1.27))))\n'
            f'      (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))\n'
            f'      (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))\n'
            f'      (symbol "{name}_0_1" {gfx})\n'
            f'      (symbol "{name}_1_1" (pin power_in line (at 0 0 {pang}) (length 0) hide '
            f'(name "{name}" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27))))))\n'
            f'    )')


POWER_STYLE = {"GND": "gnd", "BATN": "bat", "+3V3": "pos", "+3V3_GAUGE": "pos", "+5V": "pos", "VBAT": "pos",
               "VCC_CHG": "pos", "PWR_FLAG": "flag"}
for _n, _s in POWER_STYLE.items():
    LIBTEXT[f"{PLIB}:{_n}"] = _power_lib(_n, _s)
NOT_IN_BOM = ("Mechanical:MountingHole", "Connector:TestPoint")     # nothing to buy or place (as in gen_sch.py)
# The stacked SO-8 pins of Q1 and Q3 (S = 1,2,3, D = 5..8) would print their numbers on top of each other.
# The documentation library holds a copy with pin numbers hidden; the sheet prints them as text.
DOC_SYMBOLS = {"solar2s:PMOS_SO8": f"{PLIB}:PMOS_SO8"}
for _src, _dst in DOC_SYMBOLS.items():
    LIBTEXT[_dst] = LIBTEXT[_src].replace(f'(symbol "{_src}"', f'(symbol "{_dst}" (pin_numbers hide)', 1)
LIBS = {n: Lib(n, t) for n, t in LIBTEXT.items()}
PARTS = {p["ref"]: p for p in design.PARTS}


def pretty(p):
    """Value as printed: units and spacing a reviewer expects."""
    v, sym = p["value"], p["symbol"]
    v = v.replace("uF", "µF").replace("uH", "µH")
    if sym == "Device:R":
        t = v.split()
        if t[0].endswith("R"): t[0] = t[0][:-1] + "Ω"
        elif t[0][-1] in "mkM" or t[0][-1].isdigit(): t[0] += "Ω"
        v = " ".join(t)
    return v


# ---------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------
def R(v):
    return round(v, 3)


def xform(px, py, X, Y, rot, mirror):
    if mirror == "y": px = -px
    if mirror == "x": py = -py
    a = math.radians(rot)
    rx = px * math.cos(a) - py * math.sin(a)
    ry = px * math.sin(a) + py * math.cos(a)
    return (R(X + rx), R(Y - ry))


class Placed:
    def __init__(self, ref, lib, X, Y, rot, mirror):
        assert mirror is None or rot == 0, "mirror only with rotation 0"
        self.ref, self.lib, self.X, self.Y, self.rot, self.mirror = ref, lib, X, Y, rot, mirror

    def pin(self, n):
        px, py, _ = self.lib.pins[str(n)]
        return xform(px, py, self.X, self.Y, self.rot, self.mirror)

    def outward(self, n):
        px, py, a = self.lib.pins[str(n)]
        a = math.radians(a)
        p0 = xform(px, py, 0, 0, self.rot, self.mirror)
        p1 = xform(px - math.cos(a), py - math.sin(a), 0, 0, self.rot, self.mirror)
        return (round(p1[0] - p0[0]), round(p1[1] - p0[1]))

    def bbox(self):
        x0, y0, x1, y1 = self.lib.body
        pts = [xform(x, y, self.X, self.Y, self.rot, self.mirror) for x in (x0, x1) for y in (y0, y1)]
        return (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))


# ---------------------------------------------------------------------------
# A sheet
# ---------------------------------------------------------------------------
class Sheet:
    def __init__(self, key, name, page, heading):
        self.key, self.name, self.page, self.heading = key, name, page, heading
        self.file = f"{key}.kicad_sch"
        self.syms, self.fields = {}, {}
        self.ports = []          # (net, x, y, rot, show_value)
        self.flags = []          # (x, y, rot)
        self.segs, self.labels, self.hlabels, self.ncs = [], [], [], []
        self.texts, self.rects, self.arrows = [], [], []
        self.sheet_pins = []     # root only: sheet-symbol pins count as connections
        self.used_libs = set()

    # ---- parts -------------------------------------------------------------
    def place(self, ref, x, y, rot=0, mirror=None, ref_at=None, val_at=None):
        sym = DOC_SYMBOLS.get(PARTS[ref]["symbol"], PARTS[ref]["symbol"])
        self.syms[ref] = Placed(ref, LIBS[sym], x, y, rot, mirror)
        self.fields[ref] = (ref_at, val_at)
        self.used_libs.add(sym)
        return self.syms[ref]

    def P(self, ref, pin):
        return self.syms[ref].pin(pin)

    # ---- wires -------------------------------------------------------------
    def wire(self, *pts):
        """Polyline. A point is (x, y), ('x', v) = go horizontally to x, ('y', v) = go vertically to y,
        or (ref, pin) for a pin position."""
        cur, out = None, []
        for p in pts:
            if isinstance(p, tuple) and isinstance(p[0], str) and p[0] in ("x", "y"):
                p = (R(p[1]), cur[1]) if p[0] == "x" else (cur[0], R(p[1]))
            elif isinstance(p, tuple) and isinstance(p[0], str):
                p = self.P(*p)
            else:
                p = (R(p[0]), R(p[1]))
            if cur is not None and p != cur:
                assert p[0] == cur[0] or p[1] == cur[1], f"{self.key}: diagonal wire {cur}->{p}"
                out.append((cur, p))
            cur = p
        self.segs.extend(out)
        return cur

    def stub(self, ref, pin, length=2.54):
        x, y = self.P(ref, pin)
        dx, dy = self.syms[ref].outward(pin)
        end = (R(x + dx * length), R(y + dy * length))
        self.wire((x, y), end)
        return end, (dx, dy)

    # ---- connection objects -------------------------------------------------
    def pwr(self, net, at, rot=0, show=True):
        self.ports.append((net, R(at[0]), R(at[1]), rot, show))
        self.used_libs.add(f"{PLIB}:{net}")

    def flag(self, at, rot=0):
        self.flags.append((R(at[0]), R(at[1]), rot))
        self.used_libs.add(f"{PLIB}:PWR_FLAG")

    def label(self, net, at, rot=0):
        self.labels.append((net, R(at[0]), R(at[1]), rot))

    def hlabel(self, net, at, rot=0, shape="bidirectional"):
        self.hlabels.append((net, R(at[0]), R(at[1]), rot, shape))

    def nc(self, ref, pin):
        self.ncs.append(self.P(ref, pin))

    def pin_to(self, ref, pin, kind, net=None, length=2.54, **kw):
        """Short wire out of a pin, ending in a port, label or hierarchical label."""
        end, d = self.stub(ref, pin, length)
        net = net or PARTS[ref]["pins"][str(pin)]
        rot_lbl = {(1, 0): 0, (-1, 0): 180, (0, -1): 90, (0, 1): 270}[d]
        if kind == "pwr":
            if net in ("GND", "BATN"):
                rot = {(0, 1): 0, (-1, 0): 270, (1, 0): 90}.get(d, 0)
            else:
                rot = {(0, -1): 0, (-1, 0): 90, (1, 0): 270}.get(d, 0)
            self.pwr(net, end, rot, **kw)
        elif kind == "label":
            self.label(net, end, rot_lbl)
        elif kind == "hlabel":
            self.hlabel(net, end, rot_lbl, **kw)
        return end

    def text(self, s, at, size=FS, bold=False, justify="left bottom", italic=False, color=None):
        self.texts.append((s, R(at[0]), R(at[1]), size, bold, justify, italic, color))

    def rect(self, a, b, dash=True):
        self.rects.append((a, b, dash))

    def note(self, at, title, lines, width=None):
        """A boxed note: bold title, then lines."""
        x, y = at
        self.text(title, (x + 1.27, y + 3.3), size=1.5, bold=True)
        for i, ln in enumerate(lines):
            self.text(ln, (x + 1.27, y + 6.6 + i * 2.6))
        w = width or (max(len(l) for l in lines + [title]) * 1.2 + 4)
        self.rect((x, y), (x + w, y + 8.3 + len(lines) * 2.6), dash=False)


# ---------------------------------------------------------------------------
# Checking and writing one sheet
# ---------------------------------------------------------------------------
def _on_interior(p, s):
    (x1, y1), (x2, y2) = s
    if x1 == x2 == p[0]:
        return min(y1, y2) < p[1] < max(y1, y2)
    if y1 == y2 == p[1]:
        return min(x1, x2) < p[0] < max(x1, x2)
    return False


def finish(sh, problems):
    # split wires wherever another wire ends on them (T-junctions)
    changed = True
    while changed:
        changed = False
        ends = {p for s in sh.segs for p in s}
        for i, s in enumerate(sh.segs):
            for p in ends:
                if _on_interior(p, s):
                    sh.segs[i:i + 1] = [(s[0], p), (p, s[1])]
                    changed = True
                    break
            if changed:
                break
    anchors = []
    for ref, pl in sh.syms.items():
        for n in pl.lib.pins:
            anchors.append((pl.pin(n), ref))
    for net, x, y, _r, _s in sh.ports:
        anchors.append(((x, y), net))
    for x, y, _r in sh.flags:
        anchors.append(((x, y), "PWR_FLAG"))
    for p in sh.sheet_pins:
        anchors.append((p, "sheet pin"))
    for p, who in anchors:
        for s in sh.segs:
            if _on_interior(p, s):
                problems.append(f"{sh.key}: pin of {who} at {p} sits in the middle of a wire")
    count = {}
    for s in sh.segs:
        for p in s:
            count[p] = count.get(p, 0) + 1
    pins_at = {}
    for p, _ in anchors:
        pins_at[p] = pins_at.get(p, 0) + 1
    junctions = []
    for p, n in count.items():
        total = n + pins_at.get(p, 0)
        if total >= 3:
            junctions.append(p)
        if n >= 4 or (n == 3 and pins_at.get(p, 0)):
            problems.append(f"{sh.key}: 4-way junction at {p}")
        if total == 1:
            tagged = any((x, y) == p for _, x, y, *_ in sh.labels) or \
                     any((x, y) == p for _, x, y, *_ in sh.hlabels)
            if not tagged:
                problems.append(f"{sh.key}: dangling wire end at {p}")
    # wires through part bodies
    for ref, pl in sh.syms.items():
        x0, y0, x1, y1 = pl.bbox()
        for (a, b) in sh.segs:
            if a[0] == b[0] and x0 + 0.2 < a[0] < x1 - 0.2 and min(a[1], b[1]) < y1 - 0.2 and max(a[1], b[1]) > y0 + 0.2:
                problems.append(f"{sh.key}: wire {a}-{b} crosses {ref}")
            if a[1] == b[1] and y0 + 0.2 < a[1] < y1 - 0.2 and min(a[0], b[0]) < x1 - 0.2 and max(a[0], b[0]) > x0 + 0.2:
                problems.append(f"{sh.key}: wire {a}-{b} crosses {ref}")
    # every pin of every part is placed somewhere
    return junctions


def screen_just(j, rot, mirror=None):
    """KiCad mirrors a field's left/right justification on symbols turned 90 or 180 degrees
    (and on Y-mirrored ones). Pre-flip it so the text lands on the side it is meant to."""
    if j not in ("left", "right"):
        return j
    flip = (rot in (90, 180)) != (mirror == "y")
    return {"left": "right", "right": "left"}[j] if flip else j


RATING = (("V", "Voltage"), ("%", "Tolerance"), ("W", "Power"))


def split_value(text):
    """'10µF 50V' -> ('10µF', 'Voltage', '50V'); values without a rating come back whole."""
    t = text.split()
    if len(t) == 2:
        for suffix, name in RATING:
            if t[1].endswith(suffix):
                return t[0], name, t[1]
    return text, None, None


def field_pos(pl, ref_at, val_at):
    """Default Reference / Value positions (absolute) and justification."""
    X, Y, rot = pl.X, pl.Y, pl.rot
    lib = pl.lib.name
    vertical = rot in (0, 180)
    if lib in ("Device:R", "Device:L", "Device:Fuse", "Device:C"):
        d = 3.048 if lib == "Device:C" else 2.286
        if vertical:
            r, v = (X + d, Y - 1.27, "left"), (X + d, Y + 1.27, "left")
        else:
            r, v = (X, Y - d - 0.6, "center"), (X, Y + d + 0.6, "center")
    elif lib in ("Device:D_Schottky", "Device:D_Zener", "Device:D_TVS", "Device:LED"):
        if vertical:
            r, v = (X, Y - 3.3, "center"), (X, Y + 3.3, "center")
        else:
            r, v = (X + 2.794, Y - 1.27, "left"), (X + 2.794, Y + 1.27, "left")
    else:
        x0, y0, x1, y1 = pl.bbox()
        r, v = (x0, y0 - 1.27, "left"), (x0, y1 + 2.54, "left")
    if ref_at:
        r = ref_at
    if val_at:
        v = val_at
    return r, v


def write_sheet(sh, root_uuid, sheet_uuid, refs, problems, root_items=""):
    junctions = finish(sh, problems)
    out = [f'(kicad_sch (version 20230121) (generator eeschema)',
           f'  (uuid {uid("file", sh.key)})',
           f'  (paper "A4")',
           f'  (title_block (title {q("Solar 2S - " + sh.name)}) (date "{DATE}") (rev "{REV}")'
           f' (company "Solar2S open hardware")'
           f' (comment 1 "Documentation schematic. Connectivity is checked against scripts/design.py")'
           f' (comment 2 "Board v2: schematic only, no layout yet. The built boards are v1.0 (order 8147)")'
           f' (comment 3 "Drawn by scripts/gen_doc_schematic.py"))',
           "  (lib_symbols"]
    for name in sorted(sh.used_libs):
        out.append("    " + LIBTEXT[name])
    out.append("  )")
    path = f"/{root_uuid}" + (f"/{sheet_uuid}" if sheet_uuid else "")

    def inst(ref):
        return (f'    (instances (project "{PROJECT}" (path "{path}" (reference "{ref}") (unit 1))))')

    # heading
    out.append(f'  (text {q(sh.heading)} (at 17.78 20.32 0) (effects (font (size 2.54 2.54) (thickness 0.508) bold)'
               f' (justify left bottom)) (uuid {uid(sh.key, "heading")}))')
    for ref, pl in sh.syms.items():
        p = PARTS[ref]
        (rx, ry, rj), (vx, vy, vj) = field_pos(pl, *sh.fields[ref])
        fa = 0 if pl.rot in (0, 180) else 90
        mir = f" (mirror {pl.mirror})" if pl.mirror else ""
        value, extra = pretty(p), None
        if pl.lib.name in ("Device:R", "Device:C") and pl.rot in (0, 180):
            # stack ref / value / rating beside an upright passive so neighbours don't collide
            main, fname, rating = split_value(value)
            if fname:
                value = main
                ry, vy = ry - 1.27, vy - 1.27
                extra = (fname, rating, vx, vy + 2.54, vj)
        rj, vj = screen_just(rj, pl.rot, pl.mirror), screen_just(vj, pl.rot, pl.mirror)
        jr = "" if rj == "center" else f" (justify {rj})"
        jv = "" if vj == "center" else f" (justify {vj})"
        hidden = [("Footprint", p["footprint"]), ("Datasheet", ""), ("MPN", p.get("mpn", "")),
                  ("LCSC", p.get("lcsc", "")), ("DigiKey", p.get("digikey", "") or ""),
                  ("Description", p.get("desc", ""))]
        s = [f'  (symbol (lib_id "{pl.lib.name}") (at {f(pl.X)} {f(pl.Y)} {pl.rot}){mir} (unit 1)',
             f'    (in_bom {"no" if p["symbol"].startswith(NOT_IN_BOM) else "yes"}) (on_board yes) (dnp no)'
             f' (uuid {uid(sh.key, ref)})',
             f'    (property "Reference" "{ref}" (at {f(rx)} {f(ry)} {fa}) (effects (font (size {FS} {FS})){jr}))',
             f'    (property "Value" {q(value)} (at {f(vx)} {f(vy)} {fa}) (effects (font (size {FS} {FS})){jv}))']
        if extra:
            en, ev, ex, ey, ej = extra
            ej = screen_just(ej, pl.rot, pl.mirror)
            je = "" if ej == "center" else f" (justify {ej})"
            s.append(f'    (property "{en}" {q(ev)} (at {f(ex)} {f(ey)} {fa})'
                     f' (effects (font (size {FS} {FS}) (color 0 132 132 1)){je}))')
        for k, v in hidden:
            s.append(f'    (property "{k}" {q(v)} (at {f(pl.X)} {f(pl.Y)} 0) (effects (font (size {FS} {FS})) hide))')
        for n in pl.lib.pins:
            s.append(f'    (pin "{n}" (uuid {uid(sh.key, ref, "pin", n)}))')
        s.append(inst(ref))
        s.append("  )")
        out.extend(s)
    for i, (net, x, y, rot, show) in enumerate(sh.ports):
        ref = refs.next("#PWR")
        style = POWER_STYLE[net]
        vy = 3.556 if style == "pos" else -3.81
        vx_, vy_ = xform(0, vy, x, y, rot, None)
        just, pa = "", 0
        if rot in (90, 270):
            # sideways port: horizontal text just past the end of the symbol
            dx = (-1 if rot == 90 else 1) if style == "pos" else (1 if rot == 90 else -1)
            vx_, vy_ = R(x + dx * 3.3), y
            just = f" (justify {screen_just('right' if dx < 0 else 'left', rot)})"
            pa = 90
        hide = "" if show else " hide"
        out += [f'  (symbol (lib_id "{PLIB}:{net}") (at {f(x)} {f(y)} {rot}) (unit 1)',
                f'    (in_bom yes) (on_board yes) (dnp no) (uuid {uid(sh.key, "pwr", i)})',
                f'    (property "Reference" "{ref}" (at {f(x)} {f(y)} 0) (effects (font (size {FS} {FS})) hide))',
                f'    (property "Value" "{net}" (at {f(vx_)} {f(vy_)} {pa}) (effects (font (size {FS} {FS})){just}{hide}))',
                f'    (property "Footprint" "" (at {f(x)} {f(y)} 0) (effects (font (size {FS} {FS})) hide))',
                f'    (property "Datasheet" "" (at {f(x)} {f(y)} 0) (effects (font (size {FS} {FS})) hide))',
                f'    (pin "1" (uuid {uid(sh.key, "pwrpin", i)}))',
                inst(ref), "  )"]
    for i, (x, y, rot) in enumerate(sh.flags):
        ref = refs.next("#FLG")
        vx_, vy_ = xform(0, 4.0, x, y, rot, None)
        just, pa = "", 0
        if rot in (90, 270):
            dx = 1 if rot == 270 else -1
            vx_, vy_ = R(x + dx * 3.3), y
            just = f" (justify {screen_just('left' if dx > 0 else 'right', rot)})"
            pa = 90
        out += [f'  (symbol (lib_id "{PLIB}:PWR_FLAG") (at {f(x)} {f(y)} {rot}) (unit 1)',
                f'    (in_bom yes) (on_board yes) (dnp no) (uuid {uid(sh.key, "flg", i)})',
                f'    (property "Reference" "{ref}" (at {f(x)} {f(y)} 0) (effects (font (size {FS} {FS})) hide))',
                f'    (property "Value" "PWR_FLAG" (at {f(vx_)} {f(vy_)} {pa}) (effects (font (size 1 1)){just}))',
                f'    (property "Footprint" "" (at {f(x)} {f(y)} 0) (effects (font (size {FS} {FS})) hide))',
                f'    (property "Datasheet" "" (at {f(x)} {f(y)} 0) (effects (font (size {FS} {FS})) hide))',
                f'    (pin "1" (uuid {uid(sh.key, "flgpin", i)}))',
                inst(ref), "  )"]
    for i, (a, b) in enumerate(sh.segs):
        out.append(f'  (wire (pts (xy {f(a[0])} {f(a[1])}) (xy {f(b[0])} {f(b[1])})) (stroke (width 0) (type default))'
                   f' (uuid {uid(sh.key, "w", i)}))')
    for i, p in enumerate(junctions):
        out.append(f'  (junction (at {f(p[0])} {f(p[1])}) (diameter 0) (color 0 0 0 0) (uuid {uid(sh.key, "j", i)}))')
    for i, p in enumerate(sh.ncs):
        out.append(f'  (no_connect (at {f(p[0])} {f(p[1])}) (uuid {uid(sh.key, "nc", i)}))')
    for i, (net, x, y, rot) in enumerate(sh.labels):
        j = {0: "left bottom", 90: "left bottom", 180: "right bottom", 270: "right bottom"}[rot]
        out.append(f'  (label {q(net)} (at {f(x)} {f(y)} {rot}) (fields_autoplaced) (effects (font (size {FS} {FS}))'
                   f' (justify {j})) (uuid {uid(sh.key, "l", i)}))')
    for i, (net, x, y, rot, shape) in enumerate(sh.hlabels):
        j = "left" if rot in (0, 90) else "right"
        out.append(f'  (hierarchical_label {q(net)} (shape {shape}) (at {f(x)} {f(y)} {rot}) (fields_autoplaced)'
                   f' (effects (font (size {FS} {FS})) (justify {j})) (uuid {uid(sh.key, "h", i)}))')
    for i, (s, x, y, size, bold, just, ital, color) in enumerate(sh.texts):
        b = " (thickness 0.3) bold" if bold else ""
        it = " italic" if ital else ""
        if color:
            it += " (color {} {} {} 1)".format(*color)
        just = " ".join(w for w in just.split() if w != "center") or "bottom"
        out.append(f'  (text {q(s)} (at {f(x)} {f(y)} 0) (effects (font (size {size} {size}){b}{it}) (justify {just}))'
                   f' (uuid {uid(sh.key, "t", i)}))')
    for i, (a, b, dash) in enumerate(sh.rects):
        out.append(f'  (rectangle (start {f(a[0])} {f(a[1])}) (end {f(b[0])} {f(b[1])}) (stroke (width {0.15 if dash else 0.2})'
                   f' (type {"dash" if dash else "solid"})) (fill (type none)) (uuid {uid(sh.key, "r", i)}))')
    for i, (a, b) in enumerate(sh.arrows):      # horizontal power-flow arrows (graphics only)
        hx = b[0] - 1.8
        for j, pts in enumerate(((a, b), ((hx, b[1] - 1.0), b, (hx, b[1] + 1.0)))):
            xy = " ".join(f"(xy {f(p[0])} {f(p[1])})" for p in pts)
            out.append(f'  (polyline (pts {xy}) (stroke (width 0.5) (type solid) (color 194 0 0 1))'
                       f' (uuid {uid(sh.key, "a", i, j)}))')
    out.append(root_items)
    out.append(")")
    return "\n".join(o for o in out if o) + "\n"


class Refs:
    def __init__(self):
        self.n = {}

    def next(self, prefix):
        self.n[prefix] = self.n.get(prefix, 0) + 1
        return f"{prefix}{self.n[prefix]:02d}"


# ===========================================================================
# Sheet 2 - solar input and power monitor
# ===========================================================================
def sheet_input():
    s = Sheet("input", "Solar Input & Power Monitor", 2,
              "SOLAR INPUT, REVERSE-POLARITY BLOCK AND POWER MONITOR")
    Yr = 63.5
    s.place("J1", 25.4, Yr, mirror="y", ref_at=(25.4, 59.69, "center"), val_at=(25.4, 69.85, "center"))
    s.place("D6", 45.72, 72.39, rot=270, ref_at=(48.26, 71.12, "left"), val_at=(48.26, 73.66, "left"))
    s.place("Q2", 55.88, 60.96, rot=270, ref_at=(62.23, 57.15, "left"), val_at=(62.23, 59.69, "left"))
    s.place("D7", 63.5, 45.72, rot=180)
    s.place("R23", 48.26, 45.72, rot=270)
    s.place("R22", 91.44, 76.2, ref_at=(88.9, 76.2, "right"), val_at=(88.9, 78.74, "right"))
    s.place("U5", 119.38, 72.39, ref_at=(111.76, 60.96, "left"), val_at=(120.65, 88.39, "left"))
    s.place("C24", 137.16, 59.69)
    s.place("R28", 142.24, 74.93, rot=270, ref_at=(142.24, 77.47, "center"), val_at=(142.24, 80.01, "center"))
    s.place("TP2", 147.32, 96.52, ref_at=(147.32, 89.6, "center"), val_at=(147.32, 91.6, "center"))

    # panel ground with its power flag
    s.wire(("J1", 2), ("x", 33.02), ("y", 71.12), ("y", 73.66))
    s.pwr("GND", (33.02, 73.66), show=False)
    s.flag((33.02, 71.12), rot=270)
    # panel + : surge clamp at the connector, then the reverse-polarity FET
    s.wire(("J1", 1), ("x", 45.72), ("Q2", 3))
    s.label("VSOLAR_IN", (31.75, Yr))
    s.wire((45.72, Yr), ("D6", 1))
    s.pwr("GND", s.P("D6", 2), show=False)
    # Q2 gate: pulled to ground by R23, clamped to the source by D7
    s.wire(("Q2", 1), ("y", 45.72), ("D7", 2))
    s.wire(("R23", 1), (55.88, 45.72))
    s.wire(("R23", 2), ("x", 40.64), ("y", 50.8))
    s.pwr("GND", (40.64, 50.8), show=False)
    s.wire(("D7", 1), ("x", 76.2), ("y", Yr))
    # through the shunt, with Kelvin taps to the INA226
    s.wire(("Q2", 2), ("x", 76.2), ("x", 91.44), ("y", 67.31), ("R22", 1))
    s.label("VSOLAR", (78.74, Yr))
    s.wire((91.44, 67.31), ("x", 96.52), ("y", 74.93), ("U5", 10))
    s.wire(("R22", 2), ("y", 83.82), ("y", 96.52), ("x", 139.7), ("x", 147.32), ("x", 162.56))
    s.wire((91.44, 83.82), ("x", 97.79), ("y", 77.47), ("U5", 9))
    s.pin_to("U5", 8, "pwr")
    # supply and decoupling (the switched 3.3 V: U5 is off while the 5 V output is off)
    s.wire(("U5", 6), ("y", 55.88), ("y", 53.34))
    s.pwr("+3V3", (119.38, 53.34))
    s.wire((119.38, 55.88), ("C24", 1))
    s.pwr("GND", s.P("C24", 2), show=False)
    s.pwr("GND", s.P("U5", 7), show=False)
    # address straps A1 = A0 = GND -> 0x40
    s.wire(("U5", 1), ("x", 132.08), ("y", 67.31))
    s.wire(("U5", 2), (132.08, 67.31))
    s.pwr("GND", (132.08, 67.31), show=False)
    s.pin_to("U5", 4, "hlabel", length=25.4, shape="bidirectional")
    # SCL through R28: U5's SCL pin may not go above VS + 0.3 V, and VS is off while the 5 V is off
    s.wire(("U5", 5), ("R28", 2))
    s.pin_to("R28", 1, "hlabel", length=8.89, shape="input")
    s.nc("U5", 3)
    # out to the charger
    s.flag((139.7, 96.52), rot=180)
    s.pwr("VCC_CHG", (162.56, 96.52))

    s.text("Solar panel\n12 V nominal (Vmp ≈ 17.5 V)\nOpen-circuit voltage ≤ 22 V", (17.78, 88.9))
    s.text("Kelvin sense:\ntake IN+/IN- at\nthe R22 pads", (66.04, 88.9), italic=True)
    s.text("I²C address 0x40\n(A0 = A1 = GND)", (134.62, 86.36), italic=True)
    s.text("To MPPT charger (sheet 3)", (139.7, 104.14), italic=True)
    s.note((170.18, 30.48), "POWER MONITOR (U5)",
           ["Shunt R22 = 10 mΩ high side, after Q2",
            "Current LSB 2.5 µV / 10 mΩ = 250 µA, range ±8.2 A",
            "Bus voltage LSB 1.25 mV, 0 - 36 V",
            "Powered from the switched +3V3, so it reads only",
            "while the 5 V output is on. Its inputs take 0 - 36 V",
            "with the supply off (INA226 datasheet)",
            "R28: SCL may not exceed VS + 0.3 V. With U5 off, R28",
            "keeps the current into the pin's clamp below 5 mA"])
    s.note((170.18, 63.5), "INPUT PROTECTION",
           ["D6 SMBJ24CA: bidirectional 24 V stand-off TVS at",
            "the connector. Clamps cable surges of either",
            "polarity to 38.9 V, inside Q2's 60 V rating",
            "Q2 PMV100EPA: blocks a reversed panel. Forward:",
            "body diode, then R23 pulls the gate low and the",
            "channel turns on (0.13 Ω). Reversed: Vgs = 0, off",
            "D7 12 V: keeps Vgs inside ±20 V; 0.1 mA in R23",
            "A reversed 22 V panel is below D6's stand-off"])
    return s


# ===========================================================================
# Sheet 3 - MPPT charger
# ===========================================================================
def sheet_charger():
    s = Sheet("charger", "MPPT Charger", 3, "MPPT SOLAR CHARGER  (CN3722, 1.54 A, 8.15 V CV)")
    Yr = 45.72
    for ref, x in (("C1", 25.4), ("C2", 36.83), ("C3", 48.26)):
        s.place(ref, x, 52.07)
    s.place("R25", 59.69, 52.07)
    s.place("Q1", 76.2, 48.26, rot=90, ref_at=(76.2, 41.91, "center"), val_at=(78.74, 57.15, "left"))
    s.place("D1", 96.52, Yr, rot=180)
    s.place("D2", 104.14, 53.34, rot=270, ref_at=(106.68, 52.07, "left"), val_at=(106.68, 54.61, "left"))
    s.place("L1", 116.84, Yr, rot=90)
    s.place("R1", 139.7, 48.26, ref_at=(139.7, 40.64, "center"), val_at=(139.7, 55.88, "center"))
    s.place("R2", 157.48, 53.34)
    s.place("C7", 170.18, 53.34)
    s.place("R3", 157.48, 66.04)
    s.place("C5", 182.88, 52.07)
    s.place("C6", 195.58, 52.07)
    s.place("U1", 109.22, 86.36, ref_at=(99.06, 72.39, "left"), val_at=(105.41, 72.39, "left"))
    s.place("C4", 88.9, 74.93, rot=180, ref_at=(86.36, 73.66, "right"), val_at=(86.36, 76.2, "right"))
    s.place("R4", 50.8, 80.01)
    s.place("R5", 50.8, 92.71)
    s.place("C10", 124.46, 97.79)
    s.place("R6", 139.7, 91.44, rot=90, ref_at=(139.7, 94.62, "center"), val_at=(139.7, 97.16, "center"))
    s.place("C9", 147.32, 95.25)
    s.place("C8", 160.02, 92.71)

    # input rail with bulk decoupling and the bleed resistor
    s.pwr("VCC_CHG", (20.32, Yr))
    s.wire((20.32, Yr), ("x", 25.4), ("x", 36.83), ("x", 48.26), ("x", 59.69), ("Q1", 1))
    for ref in ("C1", "C2", "C3", "R25"):
        s.wire((s.P(ref, 1)[0], Yr), (ref, 1))
        s.pwr("GND", s.P(ref, 2), show=False)
    # switch, blocking diode, catch diode, inductor, current-sense resistor
    s.wire(("Q1", 5), ("D1", 2))
    s.label("CHG_QD", (85.0, Yr))
    PINNUM = (169, 0, 0)
    s.text("1,2,3", (s.P("Q1", 1)[0] + 0.5, Yr - 0.5), size=1.0, color=PINNUM)
    s.text("5-8", (s.P("Q1", 5)[0] - 0.5, Yr - 0.5), size=1.0, justify="right bottom", color=PINNUM)
    s.text("4", (s.P("Q1", 4)[0] - 0.5, s.P("Q1", 4)[1] - 0.6), size=1.0, justify="right bottom", color=PINNUM)
    s.wire(("D1", 1), ("x", 104.14), ("L1", 1))
    s.label("CHG_SW", (105.0, Yr))
    s.wire((104.14, Yr), ("D2", 1))
    s.pwr("GND", s.P("D2", 2), show=False)
    s.wire(("L1", 2), ("R1", 1))
    s.label("CHG_CSP", (121.5, Yr))
    # output rail, feedback divider and output capacitors
    s.wire(("R1", 2), ("x", 157.48), ("x", 170.18), ("x", 182.88), ("x", 195.58), ("x", 208.28))
    s.pwr("VBAT", (208.28, Yr))
    s.wire((157.48, Yr), ("R2", 1))
    s.wire((170.18, Yr), ("C7", 1))
    s.wire(("R2", 2), ("y", 58.42), ("y", 60.96), ("R3", 1))
    s.wire(("C7", 2), ("y", 58.42), ("x", 157.48))
    s.pwr("GND", s.P("R3", 2), show=False)
    for ref in ("C5", "C6"):
        s.wire((s.P(ref, 1)[0], Yr), (ref, 1))
        s.pwr("GND", s.P(ref, 2), show=False)
    s.wire((157.48, 60.96), ("x", 152.4), ("y", 83.82), ("U1", 10))
    s.label("CHG_FB", (125.0, 83.82))
    # Kelvin sense lines from R1's own lands (pads 3 and 4) to CSP and BAT
    s.wire(("R1", 3), ("y", 76.2), ("U1", 13))
    s.wire(("R1", 4), ("y", 78.74), ("U1", 14))
    s.text("Kelvin sense from\nR1's own lands\n(pads 3 and 4)", (113.03, 67.31), italic=True)
    # gate drive
    s.wire(("Q1", 4), ("y", 81.28), ("U1", 16))
    s.label("CHG_DRV", (79.0, 81.28))
    # VCC and the gate-driver supply capacitor
    s.wire(("U1", 15), ("x", 93.98), ("y", 71.12), ("y", 68.58))
    s.pwr("VCC_CHG", (93.98, 68.58))
    s.wire(("U1", 1), ("C4", 1))
    s.wire(("C4", 2), (93.98, 71.12))
    # MPPT divider
    s.wire(("R4", 1), ("y", 73.66))
    s.pwr("VCC_CHG", (50.8, 73.66))
    s.wire(("R4", 2), ("y", 86.36), ("R5", 1))
    s.wire((50.8, 86.36), ("U1", 7))
    s.label("CHG_MPPT", (54.0, 86.36))
    s.pwr("GND", s.P("R5", 2), show=False)
    # status and temperature pins go to their own blocks
    s.pin_to("U1", 6, "label", length=5.08)
    s.pin_to("U1", 4, "label", length=5.08)
    s.pin_to("U1", 5, "label", length=5.08)
    s.pwr("GND", s.P("U1", 2), show=False)
    s.pwr("GND", s.P("U1", 3), show=False)
    # loop compensation
    s.wire(("U1", 11), ("C10", 1))
    s.pwr("GND", s.P("C10", 2), show=False)
    s.wire(("U1", 9), ("R6", 1))
    s.wire(("R6", 2), ("C9", 1))
    s.pwr("GND", s.P("C9", 2), show=False)
    s.wire(("U1", 8), ("C8", 1))
    s.pwr("GND", s.P("C8", 2), show=False)
    s.nc("U1", 12)

    # status LEDs
    s.rect((17.78, 109.22), (63.5, 157.48))
    s.text("STATUS LEDS", (20.32, 113.03), size=1.5, bold=True)
    for r, d, x, lbl, what in (("R8", "D3", 25.4, "CHRG_N", "charging"),
                               ("R9", "D4", 45.72, "DONE_N", "done")):
        s.place(r, x, 128.27)
        s.place(d, x, 139.7, rot=90, ref_at=(x + 2.54, 138.43, "left"), val_at=(x + 2.54, 140.97, "left"))
        s.wire((x, 120.65), (r, 1))
        s.pwr("VCC_CHG", (x, 120.65))
        s.wire((r, 2), (d, 2))
        s.wire((d, 1), ("y", 147.32), ("x", x + 7.62))
        s.label(lbl, (x + 7.62, 147.32))
        s.text(what, (x + 7.62, 151.13), italic=True)
    # TEMP pin: pack thermistor on J7, or the fixed resistor through JP2
    s.rect((68.58, 109.22), (160.02, 157.48))
    s.text("BATTERY TEMPERATURE INPUT", (71.12, 113.03), size=1.5, bold=True)
    s.place("R7", 78.74, 127.0)
    s.place("JP2", 78.74, 135.89, rot=270, ref_at=(81.28, 134.62, "left"), val_at=(81.28, 137.16, "left"))
    s.place("J7", 119.38, 119.38, ref_at=(119.38, 115.57, "center"), val_at=(119.38, 125.73, "center"))
    s.wire(("R7", 1), ("y", 119.38), ("J7", 1))
    s.label("CHG_TEMP", (86.36, 119.38))
    s.pwr("GND", s.P("JP2", 2), show=False)
    s.wire(("J7", 2), ("x", 109.22), ("y", 127.0))
    s.pwr("GND", (109.22, 127.0), show=False)
    s.text("JP2 bridged (as shipped): fixed 10 kΩ = a 10 kΩ NTC\nat 25 °C, so no temperature cut-off, as on v1.\n"
           "Pack NTC (10 kΩ at 25 °C) on J7: cut JP2 first.\nCharging pauses above 1.61 V (≈ 0 °C) and below\n"
           "0.175 V (≈ 50 °C). JP2 cut and J7 empty: no charging.",
           (96.52, 154.94), italic=True)
    s.text("JST PH,\nso the XH pack\nplug can't fit", (127.0, 123.19), italic=True)

    s.note((180.34, 68.58), "DESIGN EQUATIONS",
           ["Charge current  I = 200 mV / R1 = 1.54 A",
            "  (trickle 0.23 A below 5.4 V, ends near 0.15 A)",
            "CV voltage  V = 2.416 V × (1 + R2/R3) + I_FB × R2",
            "  = 8.15 V nominal, 8.05 - 8.26 V (R2, R3 0.1 %)",
            "MPPT  V = 1.04 V × (1 + R4/R5) = 17.5 V at VCC_CHG",
            "C7 = 8 × R3/R2 pF (feed-forward)",
            "Q1 P-FET buck, D2 catch diode, L1 33 µH",
            "D1 between Q1 and L1, as in the CN3722 datasheet:",
            "  at night the pack can't hold VCC_CHG up.",
            "  R25 drains D1's leakage"])
    s.text("Status pins are open-drain (low = on)", (20.32, 161.29), italic=True)
    return s


# ===========================================================================
# Sheet 4 - battery input, reverse-polarity block, fuel gauge, gauge supply
# ===========================================================================
def sheet_battery():
    s = Sheet("battery", "Battery, Fuel Gauge & Gauge Supply", 4,
              "BATTERY INPUT, REVERSE-POLARITY BLOCK AND FUEL GAUGE (MAX17261, I²C 0x36)")
    Yr = 58.42
    s.place("J2", 25.4, Yr, mirror="y", ref_at=(25.4, 54.61, "center"), val_at=(25.4, 64.77, "center"))
    s.place("F1", 48.26, Yr, rot=90)
    s.place("R26", 58.42, 50.8, rot=180, ref_at=(55.88, 50.8, "right"), val_at=(55.88, 53.34, "right"))
    s.place("Q4", 76.2, 35.56, ref_at=(82.55, 34.29, "left"), val_at=(82.55, 36.83, "left"))
    s.place("Q3", 96.52, 55.88, rot=270, ref_at=(102.87, 50.8, "left"), val_at=(102.87, 53.34, "left"))
    s.place("R24", 105.41, 35.56, rot=90)
    s.place("R27", 96.52, 68.58, rot=270)
    s.place("TP3", 129.54, Yr, ref_at=(129.54, 51.5, "center"), val_at=(129.54, 53.5, "center"))

    # battery connector, fuse
    s.wire(("J2", 1), ("F1", 1))
    s.label("VBAT_RAW", (31.75, Yr))
    s.wire(("J2", 2), ("x", 33.02), ("y", 63.5), ("y", 66.04))
    s.pwr("BATN", (33.02, 66.04))
    s.flag((33.02, 63.5), rot=270)
    # pack side of Q3, with the polarity sense (R26 -> Q4 gate) and the wake-up resistor R27
    s.wire(("F1", 2), ("x", 58.42), ("x", 81.28), ("Q3", 5))
    s.label("VBAT_F", (62.23, Yr))
    s.wire((58.42, Yr), ("R26", 1))
    s.wire(("R26", 2), ("y", 35.56), ("Q4", 1))
    s.label("BAT_DET", (59.0, 35.56))
    s.pwr("GND", s.P("Q4", 2), show=False)
    # Q3 gate: R24 to the source, Q4 pulls it to ground
    s.wire(("Q4", 3), ("x", 96.52), ("y", 35.56), ("Q3", 4))
    s.label("BAT_G", (82.55, 27.94))
    s.wire((96.52, 35.56), ("R24", 1))
    s.wire(("R24", 2), ("x", 114.3), ("y", Yr))
    s.wire(("R27", 2), ("x", 81.28), ("y", Yr))
    s.wire(("R27", 1), ("x", 109.22), ("y", Yr))
    PINNUM = (169, 0, 0)
    s.text("5-8", (s.P("Q3", 5)[0] + 0.5, Yr - 0.5), size=1.0, color=PINNUM)
    s.text("1,2,3", (s.P("Q3", 1)[0] - 0.5, Yr - 0.5), size=1.0, justify="right bottom", color=PINNUM)
    s.text("4", (s.P("Q3", 4)[0] - 0.5, s.P("Q3", 4)[1] + 2.0), size=1.0, justify="right bottom", color=PINNUM)
    # VBAT rail
    s.wire(("Q3", 1), ("x", 109.22), ("x", 114.3), ("x", 121.92), ("x", 129.54), ("x", 139.7))
    s.flag((121.92, Yr))
    s.pwr("VBAT", (139.7, Yr))

    dy = 33.02          # the gauge circuit, drawn below the battery input
    s.place("R11", 55.88, 55.88 + dy, ref_at=(53.34, 54.61 + dy, "right"), val_at=(53.34, 57.15 + dy, "right"))
    s.place("R12", 55.88, 66.04 + dy, ref_at=(53.34, 64.77 + dy, "right"), val_at=(53.34, 67.31 + dy, "right"))
    s.place("R13", 55.88, 83.82 + dy, ref_at=(53.34, 82.55 + dy, "right"), val_at=(53.34, 85.09 + dy, "right"))
    s.place("U2", 88.9, 81.28 + dy, ref_at=(91.44, 67.31 + dy, "left"), val_at=(96.52, 67.31 + dy, "left"))
    s.place("R10", 68.58, 99.06 + dy, rot=270, ref_at=(68.58, 96.52 + dy, "center"), val_at=(62.23, 104.14 + dy, "right"))
    s.place("C12", 73.66, 64.77 + dy, ref_at=(71.12, 63.5 + dy, "right"), val_at=(71.12, 66.04 + dy, "right"))
    s.place("C11", 104.14, 90.17 + dy)
    s.place("R15", 137.16, 64.77 + dy, rot=180)     # SCL pull-up (pin 1 on the line)
    s.place("R14", 149.86, 90.17 + dy, rot=180)     # SDA pull-up
    s.place("R16", 162.56, 113.03 + dy, rot=180)    # ALRT_N pull-up
    # 2S divider into CELLX
    s.wire(("R11", 1), ("y", 48.26 + dy))
    s.pwr("VBAT", (55.88, 48.26 + dy))
    s.wire(("R11", 2), ("R12", 1))
    s.wire(("R12", 2), ("y", 76.2 + dy), ("R13", 1))
    s.wire((55.88, 76.2 + dy), ("U2", 10))
    s.label("GAUGE_CELLX", (60.0, 76.2 + dy))
    s.pwr("BATN", s.P("R13", 2))
    # gauge supply (always on) and thermistor input
    s.wire(("U2", 6), ("y", 60.96 + dy), ("y", 58.42 + dy))
    s.pwr("+3V3_GAUGE", (88.9, 58.42 + dy))
    s.wire((88.9, 60.96 + dy), ("C12", 1))
    s.pwr("BATN", s.P("C12", 2))
    s.pin_to("U2", 1, "pwr")
    s.nc("U2", 3)
    # sense resistor with Kelvin lines to CSN / CSPL
    s.wire(("R10", 1), ("y", 88.9 + dy), ("U2", 9))
    s.wire(("R10", 1), ("y", 101.6 + dy))
    s.pwr("BATN", (72.39, 101.6 + dy))
    s.wire(("R10", 2), ("y", 86.36 + dy), ("U2", 7))
    s.wire(("R10", 2), ("y", 101.6 + dy))
    s.pwr("GND", (64.77, 101.6 + dy), show=False)
    s.text("Kelvin sense at R10 pads", (27.94, 142.24), italic=True)
    s.text("BATN = battery - (cell side of R10)", (27.94, 144.78), italic=True)
    # regulator output and ground
    s.wire(("U2", 11), ("C11", 1))
    s.pwr("BATN", s.P("C11", 2))
    s.pwr("BATN", s.P("U2", 8))
    # I²C and alert with pull-ups to the switched 3.3 V
    s.wire(("U2", 14), ("x", 137.16), ("x", 190.5))
    s.hlabel("SCL", (190.5, 73.66 + dy), 0, "input")
    s.wire(("R15", 1), (137.16, 73.66 + dy))
    s.wire(("R15", 2), ("y", 58.42 + dy))
    s.pwr("+3V3", (137.16, 58.42 + dy))
    s.wire(("U2", 13), ("x", 127.0), ("y", 99.06 + dy), ("x", 149.86), ("x", 190.5))
    s.hlabel("SDA", (190.5, 99.06 + dy), 0, "bidirectional")
    s.wire(("R14", 1), (149.86, 99.06 + dy))
    s.wire(("R14", 2), ("y", 83.82 + dy))
    s.pwr("+3V3", (149.86, 83.82 + dy))
    s.wire(("U2", 12), ("x", 121.92), ("y", 121.92 + dy), ("x", 162.56), ("x", 190.5))
    s.hlabel("ALRT_N", (190.5, 121.92 + dy), 0, "output")
    s.wire(("R16", 1), (162.56, 121.92 + dy))
    s.wire(("R16", 2), ("y", 106.68 + dy))
    s.pwr("+3V3", (162.56, 106.68 + dy))

    # always-on 3.3 V for the gauge
    y0 = 157.48
    s.rect((17.78, y0), (116.84, y0 + 33.02))
    s.text("ALWAYS-ON 3.3 V FOR THE GAUGE ONLY (U3, about 20 µA load)", (20.32, y0 + 3.81), size=1.5, bold=True)
    s.place("C13", 43.18, y0 + 16.51)
    s.place("U3", 63.5, y0 + 12.7, ref_at=(58.42, y0 + 7.62, "left"), val_at=(63.5, y0 + 7.62, "left"))
    s.place("C14", 81.28, y0 + 16.51)
    s.place("TP6", 91.44, y0 + 12.7, ref_at=(91.44, y0 + 5.8, "center"), val_at=(91.44, y0 + 7.8, "center"))
    s.pwr("VBAT", (30.48, y0 + 12.7))
    s.wire((30.48, y0 + 12.7), ("x", 43.18), ("U3", 3))
    s.wire((43.18, y0 + 12.7), ("C13", 1))
    s.pwr("GND", s.P("C13", 2), show=False)
    s.pwr("GND", s.P("U3", 1), show=False)
    s.wire(("U3", 2), ("x", 81.28), ("x", 91.44), ("x", 104.14))
    s.wire((81.28, y0 + 12.7), ("C14", 1))
    s.pwr("GND", s.P("C14", 2), show=False)
    s.pwr("+3V3_GAUGE", (104.14, y0 + 12.7))

    s.note((149.86, 25.4), "PACK REVERSE-POLARITY BLOCK (Q3, Q4)",
           ["R24 holds Q3 off. Q4 turns it on only while the pack",
            "side (VBAT_F) is above about 2 V, so a reversed pack",
            "is never connected, even when the charger is",
            "powering VBAT. Q3 then blocks 16.6 V (rated 30 V)",
            "Correct pack: body diode, then Q4 and Q3 turn on",
            "R27 lets the charger lift the pack terminal when",
            "nothing drives it, to wake a locked-out BMS",
            "Reversed pack: 0.7 - 1.7 mA through R27",
            "F1 4 A: J2 contacts are rated 3 A"])
    s.note((200.66, 73.66), "FUEL GAUGE (U2)",
           ["ModelGauge m5 EZ, host sets it up after",
            "power-on (Solar2S library)",
            "CELLX = VBAT × R13 / (R11+R12+R13) = 0.2",
            "R10 10 mΩ low-side: BATN is the pack -",
            "terminal, GND is the system side",
            "TH tied to its supply: internal temperature",
            "Supply +3V3_GAUGE stays on below the",
            "5 V cut-off, so the gauge keeps tracking"])
    s.note((200.66, 109.22), "I²C BUS",
           ["Pull-ups R14 (SDA), R15 (SCL) 4.7 kΩ and R16",
            "(ALRT_N) 10 kΩ go to the switched +3V3:",
            "the bus is unpowered while the 5 V is off",
            "Keep the gauge's Config.COMMSH bit at 0",
            "MAX17261 0x36, INA226 0x40"])
    return s


# ===========================================================================
# Sheet 5 - 5 V output, switched 3.3 V and host interface
# ===========================================================================
def sheet_output():
    s = Sheet("output", "5 V Output, 3.3 V & Host Interface", 5,
              "5 V / 2 A BUCK (LMR33620), LOW-BATTERY CUT-OFF, SWITCHED 3.3 V AND HOST CONNECTORS")
    Yr = 45.72
    for ref, x in (("C15", 25.4), ("C16", 38.1), ("C17", 50.8)):
        s.place(ref, x, 52.07)
    s.place("R17", 66.04, 53.34)
    s.place("R18", 66.04, 68.58)
    s.place("U4", 91.44, 60.96, ref_at=(83.82, 50.8, "left"), val_at=(104.14, 76.2, "right"))
    s.place("C19", 78.74, 80.01, ref_at=(76.2, 78.74, "right"), val_at=(76.2, 81.28, "right"))
    s.place("C18", 109.22, 54.61, ref_at=(111.76, 49.53, "left"), val_at=(111.76, 52.07, "left"))
    s.place("L2", 121.92, 58.42, rot=90)
    s.place("R19", 132.08, 68.58)
    s.place("R20", 132.08, 82.55)
    Yo = 58.42
    xs = (144.78, 157.48, 170.18, 182.88, 195.58)
    for ref, x in zip(("C20", "C21", "C22", "C25", "C23"), xs):
        s.place(ref, x, 64.77)
    s.place("R21", 208.28, 64.77)
    s.place("D5", 208.28, 74.93, rot=90, ref_at=(210.82, 73.66, "left"), val_at=(210.82, 76.2, "left"))
    s.place("TP4", 220.98, Yo, ref_at=(220.98, 51.5, "center"), val_at=(220.98, 53.5, "center"))
    s.place("J3", 248.92, Yo, ref_at=(248.92, 54.61, "center"), val_at=(248.92, 64.77, "center"))

    # input rail and decoupling
    s.pwr("VBAT", (20.32, Yr))
    s.wire((20.32, Yr), ("x", 25.4), ("x", 38.1), ("x", 50.8), ("x", 66.04), ("x", 78.74), ("y", 55.88), ("U4", 2))
    for ref in ("C15", "C16", "C17"):
        s.wire((s.P(ref, 1)[0], Yr), (ref, 1))
        s.pwr("GND", s.P(ref, 2), show=False)
    # enable divider = low-battery cut-off
    s.wire((66.04, Yr), ("R17", 1))
    s.wire(("R17", 2), ("y", 60.96), ("R18", 1))
    s.wire((66.04, 60.96), ("U4", 3))
    s.label("BUCK_EN", (69.0, 60.96))
    s.pwr("GND", s.P("R18", 2), show=False)
    # internal LDO bypass
    s.wire(("U4", 6), ("x", 78.74), ("C19", 1))
    s.pwr("GND", s.P("C19", 2), show=False)
    s.pwr("GND", s.P("U4", 1), show=False)
    # bootstrap, switch node, inductor
    s.wire(("U4", 7), ("x", 104.14), ("y", 50.8), ("C18", 1))
    s.wire(("U4", 8), ("C18", 2), ("L2", 1))
    s.label("BUCK_SW", (110.49, Yo))
    s.nc("U4", 4)
    # feedback divider
    s.wire(("U4", 5), ("x", 106.68), ("y", 78.74), ("R20", 1))
    s.label("BUCK_FB", (109.22, 78.74))
    s.wire(("R19", 2), ("R20", 1))
    s.pwr("GND", s.P("R20", 2), show=False)
    # +5V rail, output capacitors, power LED, test point, output terminal
    s.wire(("L2", 2), ("x", 132.08), ("x", 137.16), *[("x", x) for x in xs], ("x", 208.28), ("x", 220.98),
           ("x", 233.68), ("J3", 1))
    s.wire((132.08, Yo), ("R19", 1))
    s.flag((137.16, Yo))
    for ref in ("C20", "C21", "C22", "C25", "C23"):
        s.wire((s.P(ref, 1)[0], Yo), (ref, 1))
        s.pwr("GND", s.P(ref, 2), show=False)
    s.wire((208.28, Yo), ("R21", 1))
    s.wire(("R21", 2), ("D5", 2))
    s.pwr("GND", s.P("D5", 1), show=False)
    s.wire((233.68, Yo), ("y", 53.34))
    s.pwr("+5V", (233.68, 53.34))
    s.wire(("J3", 2), ("x", 241.3), ("y", 66.04))
    s.pwr("GND", (241.3, 66.04), show=False)

    # switched 3.3 V
    s.rect((17.78, 101.6), (106.68, 147.32))
    s.text("SWITCHED 3.3 V (U6): OFF WHEN THE 5 V IS OFF", (20.32, 105.41), size=1.5, bold=True)
    s.place("C26", 43.18, 123.19)
    s.place("U6", 63.5, 119.38, ref_at=(58.42, 114.3, "left"), val_at=(63.5, 114.3, "left"))
    s.place("C27", 81.28, 123.19)
    s.place("TP5", 91.44, 119.38, ref_at=(91.44, 112.5, "center"), val_at=(91.44, 114.5, "center"))
    s.pwr("+5V", (30.48, 119.38))
    s.wire((30.48, 119.38), ("x", 43.18), ("U6", 1))
    s.wire((43.18, 119.38), ("C26", 1))
    s.pwr("GND", s.P("C26", 2), show=False)
    s.pwr("GND", s.P("U6", 2), show=False)
    s.wire(("U6", 3), ("x", 81.28), ("x", 91.44), ("x", 99.06))
    s.wire((81.28, 119.38), ("C27", 1))
    s.pwr("GND", s.P("C27", 2), show=False)
    s.pwr("+3V3", (99.06, 119.38))
    s.text("AP2114HA: pin 1 = VIN, 2 (tab) = GND, 3 = VOUT.\nFeeds U5, the I²C and ALERT pull-ups, J4 pin 3\n"
           "and, through JP1, the Qwiic ports. About 300 mA", (20.32, 144.78), italic=True)

    # host connectors
    s.rect((111.76, 101.6), (281.94, 147.32))
    s.text("HOST INTERFACE", (114.3, 105.41), size=1.5, bold=True)
    s.place("J4", 152.4, 121.92, ref_at=(152.4, 111.76, "center"), val_at=(152.4, 133.35, "center"))
    s.place("J5", 205.74, 119.38, ref_at=(205.74, 114.3, "center"), val_at=(205.74, 128.27, "center"))
    s.place("J6", 261.62, 119.38, ref_at=(261.62, 114.3, "center"), val_at=(261.62, 128.27, "center"))
    for j, pins in (("J4", (1, 2, 3, 4, 5, 6)), ("J5", (1, 2, 3, 4)), ("J6", (1, 2, 3, 4))):
        for n in pins:
            net = PARTS[j]["pins"][str(n)]
            if net in ("+5V", "+3V3", "GND"):
                s.pin_to(j, n, "pwr", length=5.08)
            elif net == "QWIIC_3V3":
                s.pin_to(j, n, "label", length=12.7)
            else:
                shape = {"SDA": "bidirectional", "SCL": "output", "ALRT_N": "input"}[net]
                s.pin_to(j, n, "hlabel", length=5.08, shape=shape)
    s.place("JP1", 228.6, 139.7, ref_at=(228.6, 136.2, "center"), val_at=(228.6, 143.2, "center"))
    s.pin_to("JP1", 1, "label", length=5.08)
    s.pin_to("JP1", 2, "pwr", length=5.08)
    s.text("2.54 mm header", (144.78, 137.16), italic=True)
    s.text("Qwiic / STEMMA QT (JST SH)\nJ5 and J6 in parallel", (190.5, 133.35), italic=True)
    s.text("JP1 open (as shipped): the Qwiic ports pass power\nbetween each other but not from this board.",
           (156.21, 145.4), italic=True)

    # mechanical and ground test point
    s.rect((17.78, 152.4), (124.46, 182.88))
    s.text("MECHANICAL, GROUND TEST POINT", (20.32, 156.21), size=1.5, bold=True)
    for i, h in enumerate(("H1", "H2", "H3", "H4")):
        x = 30.48 + i * 17.78
        s.place(h, x, 167.64, ref_at=(x, 162.56, "center"), val_at=(x, 173.99, "center"))
    s.text("M3 mounting holes, copper keep-out", (20.32, 180.34), italic=True)
    s.place("TP1", 109.22, 170.18, ref_at=(109.22, 163.3, "center"), val_at=(109.22, 165.3, "center"))
    s.wire(("TP1", 1), ("y", 172.72))
    s.pwr("GND", (109.22, 172.72), show=False)

    s.note((129.54, 152.4), "DESIGN EQUATIONS",
           ["Vout = 1.0 V × (1 + R19/R20) = 5.02 V",
            "EN: off < 6.02 V, on > 6.55 V",
            "400 kHz, L2 10 µH",
            "+5V: 1.8 A cont., 2 A peak, shared",
            "with the +3V3 load (U6)"], width=45)
    return s


# ===========================================================================
# Sheet 1 - cover: block diagram, index, notes
# ===========================================================================
SHEETS = [sheet_input, sheet_charger, sheet_battery, sheet_output]


def root_sheet(subs):
    s = Sheet("root", "Overview", 1, "SOLAR 2S  -  2-CELL Li-ion MPPT SOLAR CHARGER, FUEL GAUGE AND 5 V / 2 A OUTPUT")
    root_uuid = uid("file", "root")
    boxes = {"input": (22.86, 48.26), "charger": (86.36, 48.26), "battery": (149.86, 48.26), "output": (213.36, 48.26)}
    W, H = 50.8, 27.94
    pins = {"input": [("SCL", "input", "top", 40.64), ("SDA", "bidirectional", "bottom", 40.64)],
            "charger": [],
            "battery": [("SCL", "input", "top", 35.56), ("SDA", "bidirectional", "bottom", 35.56),
                        ("ALRT_N", "output", "right", 22.86)],
            "output": [("SCL", "output", "top", 10.16), ("SDA", "bidirectional", "bottom", 10.16),
                       ("ALRT_N", "input", "left", 22.86)]}
    blurbs = {"input": ["J1 panel input, D6 TVS", "Q2 reverse-polarity FET", "R22 + U5 INA226 monitor"],
              "charger": ["U1 CN3722 MPPT buck", "Q1, D1, L1, D2, R1 0.13 Ω", "J7 pack NTC, status LEDs"],
              "battery": ["J2 2S pack, F1 4 A, Q3/Q4", "U2 MAX17261 fuel gauge", "U3 gauge supply"],
              "output": ["U4 LMR33620 5 V / 2 A", "U6 switched 3.3 V", "J3 out, J4 header, J5/J6 Qwiic"]}
    items = []
    sheet_uuids = {}
    for sub in subs:
        x, y = boxes[sub.key]
        su = uid("sheet", sub.key)
        sheet_uuids[sub.key] = su
        pl = []
        for name, shape, edge, off in pins[sub.key]:
            if edge == "top":
                at, ang, j = (x + off, y), 90, "right"
            elif edge == "bottom":
                at, ang, j = (x + off, y + H), 270, "left"
            elif edge == "right":
                at, ang, j = (x + W, y + off), 0, "right"
            else:
                at, ang, j = (x, y + off), 180, "left"
            s.sheet_pins.append((R(at[0]), R(at[1])))
            pl.append(f'    (pin "{name}" {shape} (at {f(at[0])} {f(at[1])} {ang}) (effects (font (size {FS} {FS})) (justify {j}))'
                      f' (uuid {uid("sheetpin", sub.key, name)}))')
        items.append(
            f'  (sheet (at {f(x)} {f(y)}) (size {f(W)} {f(H)}) (fields_autoplaced)\n'
            f'    (stroke (width 0.254) (type solid)) (fill (color 255 255 225 1.0000))\n'
            f'    (uuid {su})\n'
            f'    (property "Sheetname" {q(sub.name)} (at {f(x)} {f(y - 0.7)} 0) (effects (font (size 1.5 1.5) bold) (justify left bottom)))\n'
            f'    (property "Sheetfile" "{sub.file}" (at {f(x)} {f(y + H + 0.6)} 0) (effects (font (size 1.0 1.0)) (justify left top)))\n'
            + "\n".join(pl) + "\n"
            f'    (instances (project "{PROJECT}" (path "/{root_uuid}" (page "{sub.page}"))))\n'
            f'  )')
        for i, ln in enumerate(blurbs[sub.key]):
            s.text(ln, (x + 2.54, y + 8.89 + i * 3.3), italic=True)
        s.text(f"Sheet {sub.page}", (x + W - 2.0, y + H - 1.6), size=1.0, justify="right bottom")
    # I²C: SCL above the blocks, SDA below; ALRT_N between gauge and host
    ys, yd = 40.64, 83.82
    s.wire((22.86 + 40.64, 48.26), ("y", ys), ("x", 149.86 + 35.56), ("x", 213.36 + 10.16), ("y", 48.26))
    s.wire((149.86 + 35.56, ys), ("y", 48.26))
    s.label("SCL", (66.04, ys))
    s.wire((22.86 + 40.64, 48.26 + H), ("y", yd), ("x", 149.86 + 35.56), ("x", 213.36 + 10.16), ("y", 48.26 + H))
    s.wire((149.86 + 35.56, yd), ("y", 48.26 + H))
    s.label("SDA", (66.04, yd))
    s.wire((149.86 + W, 48.26 + 22.86), (213.36, 48.26 + 22.86))
    s.label("ALRT_N", (201.93, 48.26 + 22.86))
    s.text("I²C bus, 100 kHz, 3.3 V (pull-ups on the switched +3V3)", (106.68, 39.37), italic=True)
    # power flow arrows (drawing only, not wires)
    for (x0, x1, lbl) in ((73.66, 86.36, "VCC_CHG"), (137.16, 149.86, "VBAT"), (200.66, 213.36, "VBAT")):
        yy = 57.15
        s.texts.append((lbl, R((x0 + x1) / 2), R(yy - 1.2), 1.0, True, "center bottom", False, None))
        s.arrows.append(((x0 + 0.6, yy), (x1 - 0.6, yy)))
    s.text("Thick arrows between blocks show power flow (power nets are global)", (22.86, 92.71), italic=True)

    # power tree
    x0, y0 = 22.86, 101.6
    s.text("POWER TREE", (x0, y0), size=1.5, bold=True)
    tree = ["Solar panel 12 V (J1) -> Q2 -> R22 shunt -> VCC_CHG",
            "VCC_CHG -> U1 CN3722 MPPT buck (1.54 A) -> VBAT, 8.15 V CV",
            "2S Li-ion pack with BMS (J2) -> F1 4 A -> Q3 -> VBAT",
            "VBAT -> U4 LMR33620 -> +5V, 2 A (off below 6.02 V) -> J3, J4",
            "+5V -> U6 AP2114HA -> +3V3 (~300 mA) -> U5, pull-ups, J4, JP1 -> Qwiic",
            "VBAT -> U3 MCP1703 -> +3V3_GAUGE (always on) -> U2 only"]
    for i, t in enumerate(tree):
        s.text(t, (x0 + 2.54, y0 + 4.5 + i * 3.0))
    # notes
    s.text("GENERAL NOTES", (x0, 127.0), size=1.5, bold=True)
    notes = ["1. Resistors 0603 1 % unless noted; capacitors X7R/X5R (C7 C0G), voltage as marked.",
             "2. The battery must be a 2S Li-ion pack with its own protection BMS.",
             "3. GND is the system ground. BATN is the pack negative terminal, on the cell side of R10.",
             "4. Same connectivity as scripts/design.py; part numbers are in each symbol's fields.",
             "5. Board v2 is a schematic only: no layout, not built, nothing measured. Changes from v1.0: docs/BOARD_V2.md.",
             "6. Solder jumpers as shipped: JP1 open (no 3.3 V to the Qwiic ports), JP2 bridged (no pack thermistor)."]
    for i, t in enumerate(notes):
        s.text(t, (x0 + 2.54, 131.5 + i * 3.0))
    # sheet index and I²C map
    xi, yi = 177.8, 101.6
    s.text("SHEET INDEX", (xi, yi), size=1.5, bold=True)
    idx = [("1", "Overview"), ("2", "Solar Input & Power Monitor"), ("3", "MPPT Charger"),
           ("4", "Battery, Fuel Gauge & Gauge Supply"), ("5", "5 V Output, 3.3 V & Host Interface")]
    for i, (n, t) in enumerate(idx):
        s.text(f"{n}   {t}", (xi + 2.54, yi + 4.5 + i * 3.0))
    s.text("I²C ADDRESSES", (xi, 125.73), size=1.5, bold=True)
    s.text("0x36   U2 MAX17261 fuel gauge", (xi + 2.54, 130.2))
    s.text("0x40   U5 INA226 solar monitor", (xi + 2.54, 133.2))
    return s, root_uuid, sheet_uuids, "\n".join(items) + '\n  (sheet_instances (path "/" (page "1")))'


# ===========================================================================
# Build, then verify with KiCad
# ===========================================================================
def kicad_cli():
    for c in (shutil.which("kicad-cli"), r"C:\Program Files\KiCad\10.0\bin\kicad-cli.exe",
              "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli", "/usr/bin/kicad-cli"):
        if c and os.path.exists(c):
            return c
    return None


def read_netlist(path):
    t = parse(open(path, encoding="utf-8").read())
    nets = {}
    for n in kids(kids(t, "nets")[0], "net"):
        name = kids(n, "name")[0][1]
        nodes = frozenset((kids(nd, "ref")[0][1], kids(nd, "pin")[0][1]) for nd in kids(n, "node")
                          if not kids(nd, "ref")[0][1].startswith("#"))
        if nodes:
            nets[name] = nodes
    return nets


def main():
    os.makedirs(OUT, exist_ok=True)
    problems = []
    subs = [fn() for fn in SHEETS]
    placed = {ref for sh in subs for ref in sh.syms}
    missing = sorted(set(PARTS) - placed, key=lambda r: (r[0], int(re.sub(r"\D", "", r) or 0)))
    if missing:
        problems.append(f"parts not drawn: {', '.join(missing)}")
    root, root_uuid, sheet_uuids, root_items = root_sheet(subs)
    refs = Refs()
    with open(os.path.join(OUT, f"{PROJECT}.kicad_sch"), "w", encoding="utf-8") as fo:
        fo.write(write_sheet(root, root_uuid, None, refs, problems, root_items))
    for sh in subs:
        with open(os.path.join(OUT, sh.file), "w", encoding="utf-8") as fo:
            fo.write(write_sheet(sh, root_uuid, sheet_uuids[sh.key], refs, problems))
    # project library for the power ports, and library tables so ERC finds every symbol and footprint
    with open(os.path.join(OUT, f"{PLIB}.kicad_sym"), "w", encoding="utf-8") as fo:
        fo.write("(kicad_symbol_lib (version 20220914) (generator gen_doc_schematic)\n")
        for n, st in POWER_STYLE.items():
            fo.write("  " + _power_lib(n, st, prefix="") + "\n")
        for dst in DOC_SYMBOLS.values():
            fo.write("  " + LIBTEXT[dst].replace(f'(symbol "{dst}"', f'(symbol "{dst.split(":", 1)[1]}"', 1) + "\n")
        fo.write(")\n")
    with open(os.path.join(OUT, "sym-lib-table"), "w", encoding="utf-8") as fo:
        fo.write("(sym_lib_table\n  (version 7)\n"
                 '  (lib (name "solar2s")(type "KiCad")(uri "${KIPRJMOD}/../../solar_2s_pcb/solar2s.kicad_sym")(options "")(descr ""))\n'
                 f'  (lib (name "{PLIB}")(type "KiCad")(uri "${{KIPRJMOD}}/{PLIB}.kicad_sym")(options "")(descr "Power ports"))\n)\n')
    with open(os.path.join(OUT, "fp-lib-table"), "w", encoding="utf-8") as fo:
        fo.write("(fp_lib_table\n  (version 7)\n"
                 '  (lib (name "solar2s")(type "KiCad")(uri "${KIPRJMOD}/../../solar_2s_pcb/solar2s.pretty")'
                 '(options "")(descr "Solar2S footprints"))\n)\n')
    pro = os.path.join(OUT, f"{PROJECT}.kicad_pro")
    if not os.path.exists(pro):
        with open(pro, "w", encoding="utf-8") as fo:
            fo.write('{\n  "meta": {"filename": "%s.kicad_pro", "version": 1}\n}\n' % PROJECT)
    for p in problems:
        print("LAYOUT:", p)

    cli = kicad_cli()
    if not cli:
        print("kicad-cli not found: files written, connectivity NOT checked")
        return 1 if problems else 0
    root_file = os.path.join(OUT, f"{PROJECT}.kicad_sch")
    net = os.path.join(OUT, "check.net")
    subprocess.run([cli, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", net, root_file],
                   check=True, capture_output=True)
    got = read_netlist(net)
    os.remove(net)
    want = {}
    for n, conns in design.nets().items():
        want[n] = frozenset(conns)
    got_sets, want_sets = set(got.values()), set(want.values())
    bad = 0
    for n, ws in want.items():
        if ws not in got_sets:
            bad += 1
            near = [g for g in got_sets if g & ws]
            print(f"NET MISMATCH {n}: design {sorted(ws)}")
            for g in near:
                print(f"     drawn as {sorted(g)}")
    # A drawn net that isn't a design net is fine only if it is a single unconnected pin
    # (an NC pin or a mounting hole); anything bigger is a connection the design doesn't have.
    for g in got_sets - want_sets:
        if len(g) > 1:
            bad += 1
            print(f"EXTRA NET: {sorted(g)}")
    print(f"netlist: {len(want)} design nets, {len(got)} drawn nets, {bad} mismatches")
    erc = os.path.join(OUT, "erc.rpt")
    subprocess.run([cli, "sch", "erc", "--severity-all", "-o", erc, root_file], capture_output=True)
    txt = open(erc, encoding="utf-8").read()
    m = re.search(r"\*\* ERC messages: (\d+)\s+Errors (\d+)\s+Warnings (\d+)", txt)
    print("ERC:", m.group(0).replace("\n", " ") if m else "see " + erc)
    subprocess.run([cli, "sch", "export", "pdf", "-o", PDF, root_file], check=True, capture_output=True)
    print("PDF:", os.path.relpath(PDF, os.path.dirname(PROJ)))
    return 1 if (bad or problems) else 0


if __name__ == "__main__":
    sys.exit(main())
