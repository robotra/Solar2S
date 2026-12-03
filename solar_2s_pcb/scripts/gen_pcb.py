"""
gen_pcb.py - builds solar_2s.kicad_pcb (placement only) from design.py.
Run with the system Python that has KiCad's 'pcbnew' module:  /usr/bin/python3 gen_pcb.py

Board: 100 x 70 mm, 2 layers, 4x M3 holes.
Signal flow is left -> right:

   [J1 solar]-D1-Cin-Q1-L1-R1 ==VBAT==> buck(U4)-L2-Cout-[J3 5V]
   [J2 batt ]-F1/R10 ......... gauge U2 + LDO U3 ......... [J4 header][J5 Qwiic]

Layout rules followed (from the CN3722 and LMR33630 datasheets):
  * Hot loop (input caps -> switch -> diode -> GND) kept as small as possible.
  * LMR33630 input HF cap (C17) sits right across the VIN/PGND pins.
  * Feedback dividers sit next to their FB pins, away from SW nodes.
  * Sense resistor R10 sits beside the battery connector, gauge right next to it.
"""
import os, sys
import pcbnew
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from design import PARTS

FP_DIR = os.path.join(os.environ.get("KICAD_SHARE_DIR", "/usr/share/kicad"), "footprints")
PROJ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OX, OY = 100.0, 100.0          # board origin in KiCad coordinates (mm)
W, H = 100.0, 70.0             # board size (mm)

# ref: (x, y, rotation_deg)   -- coordinates relative to board top-left, in mm
PLACE = {
    # ---------------- connectors & holes ----------------
    "J1": (5.5, 12.0, 270),   # solar   (pin1 VSOLAR at top)
    "J2": (5.5, 48.2, 270),   # battery JST XH (pin1 BAT+ at top, pin2 BAT- below)
    "J3": (94.5, 52.0, 90),   # 5V out  (pin1 +5V at bottom)
    "J4": (57.0, 66.0, 90),   # host header, pin1 (+5V) on the left
    "J5": (84.0, 64.6, 0),    # Qwiic
    "J6": (75.8, 64.6, 0),    # 2nd Qwiic, in the gap between J4 and J5
    "J7": (15.0, 37.1, 0),    # Pack thermistor, near U1 TEMP
    "H1": (4, 4, 0), "H2": (96, 4, 0), "H3": (4, 66, 0), "H4": (96, 66, 0),
    # ---------------- charger power stage ----------------
    "R22": (14.0, 5.5, 0),    # solar shunt: J1 side left, diode side right
    "U5": (23.5, 5.2, 180),   # INA226: IN+/IN-/VBUS face the shunt
    "C24": (23.5, 8.4, 0),
    "D6": (13.9, 21.5, 270),  # TVS straight below the panel side of D1
    "D1": (16.5, 14.0, 180),  # anode (VSOLAR) left, cathode right
    "C3": (20.6, 19.9, 270),
    "C1": (23.5, 18.5, 270),  # VCC_CHG top, GND bottom
    "C2": (27.0, 18.5, 270),
    "Q1": (31.5, 12.5, 0),    # S pins left, D pins right
    "D2": (34.5, 22.0, 270),  # cathode (SW) top, anode (GND) bottom
    "L1": (48.0, 12.5, 0),
    "R1": (60.5, 8.0, 0),     # 0.13R sense: CSP left, VBAT right
    "C5": (68.0, 10.5, 270),
    "C6": (71.5, 10.5, 270),
    # ---------------- charger controller ----------------
    "U1": (24.0, 31.0, 0),
    "C4": (17.5, 26.5, 0),    # VG-VCC
    "R4": (14.5, 31.0, 90),   # MPPT divider
    "R5": (17.0, 31.0, 90),
    "C8": (21.0, 36.6, 270),  # COM1 straight below pin 8
    "R6": (33.5, 35.5, 90),   # COM2 RC
    "C9": (36.0, 35.5, 90),
    "C10": (31.0, 31.5, 90),  # COM3
    "R2": (33.5, 29.5, 90),   # FB divider
    "R3": (36.0, 29.5, 90),
    "C7": (38.5, 29.5, 90),
    "R8": (5.5, 29.0, 0), "D3": (9.8, 29.0, 180),     # LEDs next to CHRG/DONE pins
    "R9": (5.5, 32.5, 0), "D4": (9.8, 32.5, 180),
    # ---------------- battery path + gauge ----------------
    "F1": (16.5, 45.0, 0),
    "R10": (16.5, 56.0, 0),
    "U2": (27.0, 55.5, 0),
    "C12": (22.5, 57.5, 90),
    "C11": (36.0, 57.3, 270),
    "R13": (31.0, 58.5, 270),
    "R12": (33.5, 58.5, 90),
    "R11": (38.6, 58.5, 270),
    "R14": (31.5, 50.5, 90),
    "R15": (34.0, 50.5, 90),
    "R16": (36.5, 50.5, 90),
    "U3": (23.0, 46.0, 0),
    "C13": (19.5, 49.5, 90),
    "C14": (26.5, 49.5, 90),
    # ---------------- 5 V buck ----------------
    "U4": (68.0, 40.0, 0),
    "C17": (63.0, 38.8, 90),  # 220n right across VIN(2)/PGND(1)
    "C15": (57.5, 46.6, 270),
    "C16": (61.0, 46.6, 270),
    "R17": (65.5, 47.5, 180),  # EN pad on the left, in line with R18-EN
    "R18": (65.5, 49.5, 0),
    "C18": (73.3, 39.5, 0),   # BOOT-SW, next to pins 7/8
    "C19": (74.0, 42.2, 0),   # VCC
    "R19": (73.5, 45.5, 0),   # FB divider
    "R20": (73.5, 47.5, 0),
    "L2": (83.0, 33.5, 0),
    "C20": (85.0, 45.0, 180),
    "C21": (85.0, 49.0, 180),
    "C22": (85.0, 53.0, 180),
    "C25": (85.0, 41.6, 180),  # 4th output cap (TI recommends 4 x 22 uF), between L2 and C20
    "C23": (85.5, 57.5, 180),
    "R21": (76.0, 56.5, 0), "D5": (80.0, 56.5, 0),
}

def mm(v):
    return pcbnew.FromMM(v)

def set_part_fields(fp, part):
    for name, value in (("MPN", part["mpn"]), ("LCSC", part["lcsc"]),
                        ("DigiKey", part["digikey"]), ("Description", part["desc"])):
        if not value:
            continue
        if hasattr(fp, "SetProperty"):
            fp.SetProperty(name, value)
        else:
            fp.SetField(name, value)
            fp.GetField(name).SetVisible(False)

def place_references(board, gap=0.3):
    """Put each silkscreen reference in the first free spot around its part
    (above, below, left, right, then the corners). A spot is free when the
    text's real outline (+gap) touches no part outline, pad, via, board text or
    other reference. Parts with no free spot get the label hidden on silk - it
    stays on the Fab layer for the assembly drawing."""
    g = mm(gap)
    def box(bb, grow=0):
        return (bb.GetLeft() - grow, bb.GetTop() - grow, bb.GetRight() + grow, bb.GetBottom() + grow)
    def hit(a, b):
        return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])
    fps = list(board.GetFootprints())
    bodies = {f.GetReference(): box(f.GetBoundingBox(False, False)) for f in fps}
    copper = [box(p.GetBoundingBox()) for f in fps for p in f.Pads()]
    copper += [box(t.GetBoundingBox()) for t in board.GetTracks() if t.GetClass() == "PCB_VIA"]
    taken = [box(t.GetBoundingBox()) for t in board.GetDrawings()
             if t.GetClass() == "PCB_TEXT" and t.GetLayer() == pcbnew.F_SilkS]
    edge = (mm(OX + 0.6), mm(OY + 0.6), mm(OX + W - 0.6), mm(OY + H - 0.6))
    hidden = []
    for f in sorted(fps, key=lambda f: f.GetReference()):
        ref = f.Reference()
        if f.GetReference().startswith("H"):
            ref.SetVisible(False); continue
        ref.SetVisible(True)
        ref.SetTextAngle(pcbnew.EDA_ANGLE(0, pcbnew.DEGREES_T))
        l, t, r, b = bodies[f.GetReference()]
        cx, cy = (l + r) // 2, (t + b) // 2
        ref.SetPosition(pcbnew.VECTOR2I(cx, cy))
        tb0 = box(ref.GetBoundingBox())
        tw, th = tb0[2] - tb0[0], tb0[3] - tb0[1]
        cands = [(cx, t - g - th // 2), (cx, b + g + th // 2), (l - g - tw // 2, cy), (r + g + tw // 2, cy),
                 (l - g - tw // 2, t - g - th // 2), (r + g + tw // 2, t - g - th // 2),
                 (l - g - tw // 2, b + g + th // 2), (r + g + tw // 2, b + g + th // 2)]
        # vertical label candidates (text turned 90 deg) for tight spots
        vcands = [(l - g - th // 2, cy), (r + g + th // 2, cy)]
        for x, y in cands + [(None, v) for v in vcands]:
            if x is None:
                ref.SetTextAngle(pcbnew.EDA_ANGLE(90, pcbnew.DEGREES_T)); x, y = y
            ref.SetPosition(pcbnew.VECTOR2I(int(x), int(y)))
            tb = box(ref.GetBoundingBox(), g)
            inside = tb[0] > edge[0] and tb[1] > edge[1] and tb[2] < edge[2] and tb[3] < edge[3]
            if inside and not any(hit(tb, bb) for bb in bodies.values()) \
                    and not any(hit(tb, c) for c in copper) and not any(hit(tb, o) for o in taken):
                taken.append(box(ref.GetBoundingBox()))
                break
        else:
            ref.SetVisible(False); hidden.append(f.GetReference())
    return hidden

def build():
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(2)
    ds = board.GetDesignSettings()
    ds.SetBoardThickness(mm(1.6))

    # nets
    netinfo = {}
    def net(name):
        if name not in netinfo:
            n = pcbnew.NETINFO_ITEM(board, name)
            board.Add(n)
            netinfo[name] = n
        return netinfo[name]

    for p in PARTS:
        lib, name = p["footprint"].split(":")
        library_dir = PROJ if lib == "solar2s" else FP_DIR
        fp = pcbnew.FootprintLoad(os.path.join(library_dir, lib + ".pretty"), name)
        if fp is None:
            raise RuntimeError("footprint not found: " + p["footprint"])
        fp.SetReference(p["ref"])
        fp.SetValue(p["value"])
        fp.SetFPIDAsString(p["footprint"])
        x, y, rot = PLACE[p["ref"]]
        board.Add(fp)
        fp.SetPosition(pcbnew.VECTOR2I(mm(OX + x), mm(OY + y)))
        fp.SetOrientationDegrees(rot)
        for pad in fp.Pads():
            n = p["pins"].get(pad.GetNumber())
            if n:
                pad.SetNet(net(n))
        # keep silkscreen reference small and tidy
        fp.Reference().SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8)))
        fp.Reference().SetTextThickness(mm(0.12))
        fp.Value().SetVisible(False)
        set_part_fields(fp, p)

    # three fiducials (asymmetric) so pick-and-place machines can align the board
    for i, (fx, fy) in enumerate([(8.5, 37.5), (93.0, 25.0), (45.0, 66.0)], 1):
        f = pcbnew.FootprintLoad(os.path.join(FP_DIR, "Fiducial.pretty"), "Fiducial_1mm_Mask2mm")
        f.SetReference(f"FID{i}"); f.SetValue("Fiducial")
        f.SetAttributes(f.GetAttributes() | pcbnew.FP_BOARD_ONLY)
        f.SetFPIDAsString("Fiducial:Fiducial_1mm_Mask2mm")
        board.Add(f); f.SetPosition(pcbnew.VECTOR2I(mm(OX + fx), mm(OY + fy)))
        f.Reference().SetVisible(False); f.Value().SetVisible(False)

    # board outline with 2 mm corner radius
    def seg(x1, y1, x2, y2):
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(pcbnew.VECTOR2I(mm(OX + x1), mm(OY + y1)))
        s.SetEnd(pcbnew.VECTOR2I(mm(OX + x2), mm(OY + y2)))
        s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(mm(0.1)); board.Add(s)
    def arc(cx, cy, sx, sy, ang):
        a = pcbnew.PCB_SHAPE(board)
        a.SetShape(pcbnew.SHAPE_T_ARC)
        a.SetCenter(pcbnew.VECTOR2I(mm(OX + cx), mm(OY + cy)))
        a.SetStart(pcbnew.VECTOR2I(mm(OX + sx), mm(OY + sy)))
        a.SetArcAngleAndEnd(pcbnew.EDA_ANGLE(ang, pcbnew.DEGREES_T), True)
        a.SetLayer(pcbnew.Edge_Cuts); a.SetWidth(mm(0.1)); board.Add(a)
    r = 2.0
    seg(r, 0, W - r, 0); seg(W, r, W, H - r); seg(W - r, H, r, H); seg(0, H - r, 0, r)
    arc(W - r, r, W - r, 0, 90); arc(W - r, H - r, W, H - r, 90)
    arc(r, H - r, r, H, 90); arc(r, r, 0, r, 90)

    # silkscreen labels for the user
    def text(s, x, y, size=1.2, layer=pcbnew.F_SilkS, bold=True):
        t = pcbnew.PCB_TEXT(board)
        t.SetText(s); t.SetPosition(pcbnew.VECTOR2I(mm(OX + x), mm(OY + y)))
        t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size))); t.SetTextThickness(mm(size * 0.15))
        t.SetBold(bold); t.SetLayer(layer)
        if layer == pcbnew.B_SilkS:
            t.SetMirrored(True)          # bottom text must be mirrored to read correctly from below
        board.Add(t)
    text("SOLAR", 13.0, 8.4, 1.0)
    text("12V PANEL", 6.0, 25.0, 0.9)
    text("BATTERY", 9.5, 42.0, 1.0)
    text("2S Li-ion", 12.0, 61.0, 0.9)
    text("5V 2A OUT", 88.5, 38.0, 1.0)
    text("5V GND 3V3 SDA SCL ALRT", 63.4, 62.6, 0.8, bold=False)
    text("QWIIC x2", 80.0, 60.4, 0.8)   # above J6 + J5 (both ports)
    text("CHG", 9.8, 27.4, 0.8); text("FULL", 9.8, 34.1, 0.8); text("5V", 83.0, 56.5, 0.8)
    text("PACK NTC", 17.5, 41.0, 0.8)
    # polarity marks next to every screw-terminal pin
    for lbl, x, y in (("+", 5.5, 7.3), ("-", 5.5, 21.9), ("+", 9.4, 48.2), ("-", 9.4, 50.7),
                      ("+", 94.5, 57.8), ("-", 94.5, 41.0)):
        text(lbl, x, y, 1.6)
    text("SOLAR 2S CHARGER + FUEL GAUGE v1.1", 50.0, 2.4, 1.1)
    text("MAX17261 I2C 0x36", 50.0, 68.2, 0.8, pcbnew.B_SilkS, False)

    place_references(board)
    path = os.path.join(PROJ, "solar_2s.kicad_pcb")
    pcbnew.SaveBoard(path, board)
    print("wrote", path, "footprints:", len(board.GetFootprints()))

if __name__ == "__main__":
    build()
