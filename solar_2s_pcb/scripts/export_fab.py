"""
export_fab.py - manufacturing outputs (Gerbers, drills, BOM, pick-and-place).
Formats follow JLCPCB's conventions, which most other fabs accept too.

  fab/gerbers/*.gbr + *.drl   -> zip them, upload to the fab
  fab/solar_2s_gerbers.zip    -> the same, already zipped
  fab/BOM.csv                 -> grouped bill of materials
  fab/CPL.csv                 -> component placement list (for SMT assembly)

  python3 scripts/export_fab.py              -> everything (needs kicad-cli)
  python3 scripts/export_fab.py --bom-only   -> just fab/BOM.csv (no KiCad needed),
                                                e.g. after re-running digikey_lookup.py
"""
import os, sys, csv, subprocess, zipfile, glob, re, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from design import PARTS

PROJ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PCB = os.path.join(PROJ, "solar_2s.kicad_pcb")
FAB = os.path.join(PROJ, "fab"); GER = os.path.join(FAB, "gerbers")
BOM_ONLY = "--bom-only" in sys.argv

def run(*a):
    subprocess.run(list(a), check=True, capture_output=True)

def export_gerbers():
    os.makedirs(GER, exist_ok=True)
    for f in glob.glob(os.path.join(GER, "*")): os.remove(f)

    layers = "F.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts"
    run("kicad-cli", "pcb", "export", "gerbers", "--layers", layers, "--subtract-soldermask",
        "--no-x2", "--use-drill-file-origin", "-o", GER + "/", PCB)
    run("kicad-cli", "pcb", "export", "drill", "--format", "excellon", "--excellon-separate-th",
        "--generate-map", "--map-format", "gerberx2", "-o", GER + "/", PCB)

    z = os.path.join(FAB, "solar_2s_gerbers.zip")
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(glob.glob(os.path.join(GER, "*"))):
            zf.write(f, os.path.basename(f))
    print("gerbers:", sorted(os.path.basename(f) for f in glob.glob(os.path.join(GER, "*"))))

if not BOM_ONLY:
    export_gerbers()

# ---------------- BOM (one line per LCSC part; else per value + footprint + MPN) ----------------
# Grouping by LCSC number keeps JLCPCB from flagging "multiple lines matched to the same part"
# when the same part is written with different value text (e.g. "100nF" vs "100nF 50V").
def digikey_note(p):
    """Explain the DigiKey column: blank when DigiKey sells the exact MPN."""
    if not p["digikey"]:
        return p["digikey_note"]
    if p["digikey_equiv"]:
        return f"equivalent: {p['digikey_mpn']}"   # substitute part, same specs
    return ""

groups = {}
for p in PARTS:
    if p["ref"].startswith("H"):        # mounting holes aren't parts
        continue
    fp = p["footprint"].split(":")[1]
    key = ("lcsc", p["lcsc"]) if p["lcsc"] else (p["value"], fp, p["mpn"])
    g = groups.setdefault(key, {"refs": [], "val": p["value"], "fp": fp, "mpn": p["mpn"],
                                "lcsc": p["lcsc"], "desc": p["desc"], "dk": p["digikey"],
                                "dk_note": digikey_note(p)})
    g["refs"].append(p["ref"])
    if len(p["value"]) > len(g["val"]):  # keep the most specific value text
        g["val"] = p["value"]
def refkey(r):
    m = re.match(r"([A-Z]+)(\d+)", r); return (m.group(1), int(m.group(2)))
rows = sorted(groups.values(), key=lambda g: refkey(sorted(g["refs"], key=refkey)[0]))
with open(os.path.join(FAB, "BOM.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    # JLCPCB BOM format: Comment / Designator / Footprint / LCSC Part #  (extra columns are ignored)
    # The DigiKey columns are for hand-building from a DigiKey order.
    w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #", "Qty", "Manufacturer Part",
                "DigiKey Part #", "DigiKey Note", "Description"])
    for g in rows:
        refs = sorted(g["refs"], key=refkey)
        w.writerow([g["val"], ",".join(refs), g["fp"], g["lcsc"], len(refs), g["mpn"],
                    g["dk"], g["dk_note"], g["desc"]])
print("BOM lines:", len(rows))
if BOM_ONLY:
    sys.exit(0)

# ---------------- CPL / pick-and-place ----------------
# JLCPCB places each part using its own (EasyEDA) footprint, whose 0° orientation and origin
# can differ from the KiCad footprint. Corrections are per LCSC part, found by comparing the
# pad layout and silkscreen of the footprint drawing on each part's LCSC product page with the
# KiCad footprint (checked 29 Nov 2026). Diodes/LEDs were checked by their polarity marks, not
# pad numbers (EasyEDA sometimes numbers the anode as pad 1). Parts not listed need no change.
# A NEW LCSC PART NEEDS CHECKING: an unlisted part is assumed to match KiCad.
#   lcsc: (rotation added, origin offset dx, dy in KiCad footprint coords, mm)
JLC_CORRECTIONS = {
    "C77905":   (270, 0, 0),      # U1 CN3722, TSSOP-16 (EasyEDA pin 1 bottom-left, horizontal)
    "C7457893": (270, 0, 0),      # U2 MAX17261, TDFN-14 (bottom-left)
    "C144183":  (180, 0, 0),      # U3 MCP1703, SOT-23-3 "-BR" (pins 1-2 on the right)
    "C49851":   (270, 0, 0),      # U5 INA226, MSOP-10 (bottom-left)
    "C2841482": (270, 0, 0),      # Q1 AO4407A, SOP-8 (bottom-left)
    "C158012":  (180, 1.25, 0),   # J2 JST XH: EasyEDA pin 1 on the right; origin mid-body, KiCad's on pin 1
    "C7509570": (0, 2.54, 0),     # J1/J3 screw terminal: origin mid-body, KiCad's on pin 1
    "C492405":  (270, 0, 6.35),   # J4 1x6 header: horizontal in EasyEDA; origin mid-row, KiCad's on pin 1
}
LCSC_OF = {p["ref"]: p["lcsc"] for p in PARTS}

def jlc_place(ref, x, y, rot, side):
    """KiCad position (mm, Y up as kicad-cli writes it) -> JLCPCB Mid X/Y and rotation"""
    corr, dx, dy = JLC_CORRECTIONS.get(LCSC_OF.get(ref, ""), (0, 0, 0))
    if (corr or dx or dy) and side != "top":
        sys.exit(f"{ref}: JLC correction for a bottom-side part is not worked out")
    a = math.radians(rot)       # KiCad rotation is counter-clockwise; footprint dy points down
    x += dx * math.cos(a) + dy * math.sin(a)
    y -= -dx * math.sin(a) + dy * math.cos(a)
    return x, y, (rot + corr) % 360

pos = os.path.join(FAB, "positions_kicad.csv")
run("kicad-cli", "pcb", "export", "pos", "--format", "csv", "--units", "mm", "--side", "both",
    "-o", pos, PCB)
with open(pos) as fi, open(os.path.join(FAB, "CPL.csv"), "w", newline="", encoding="utf-8") as fo:
    r = csv.DictReader(fi); w = csv.writer(fo)
    w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
    for row in r:
        # Mounting holes and fiducials are board features, not placed parts
        if row["Ref"].startswith(("H", "FID")): continue
        x, y, rot = jlc_place(row["Ref"], float(row["PosX"]), float(row["PosY"]),
                              float(row["Rot"]), row["Side"])
        w.writerow([row["Ref"], f"{x:.4f}mm", f"{y:.4f}mm",
                    "Top" if row["Side"] == "top" else "Bottom", f"{rot:g}"])
os.remove(pos)
print("CPL written")

# assembly drawing: every reference designator (incl. ones too cramped for silkscreen)
run("kicad-cli", "pcb", "export", "pdf", "--layers", "F.Fab,F.SilkS,Edge.Cuts",
    "-o", os.path.join(FAB, "assembly_top.pdf"), PCB)
print("assembly drawing written")
