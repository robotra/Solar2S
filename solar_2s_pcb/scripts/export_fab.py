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
import os, sys, csv, subprocess, zipfile, glob, re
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
pos = os.path.join(FAB, "positions_kicad.csv")
run("kicad-cli", "pcb", "export", "pos", "--format", "csv", "--units", "mm", "--side", "both",
    "-o", pos, PCB)
with open(pos) as fi, open(os.path.join(FAB, "CPL.csv"), "w", newline="", encoding="utf-8") as fo:
    r = csv.DictReader(fi); w = csv.writer(fo)
    w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
    for row in r:
        # Mounting holes and fiducials are board features, not placed parts
        if row["Ref"].startswith(("H", "FID")): continue
        w.writerow([row["Ref"], row["PosX"] + "mm", row["PosY"] + "mm",
                    "Top" if row["Side"] == "top" else "Bottom", row["Rot"]])
os.remove(pos)
print("CPL written")

# assembly drawing: every reference designator (incl. ones too cramped for silkscreen)
run("kicad-cli", "pcb", "export", "pdf", "--layers", "F.Fab,F.SilkS,Edge.Cuts",
    "-o", os.path.join(FAB, "assembly_top.pdf"), PCB)
print("assembly drawing written")
