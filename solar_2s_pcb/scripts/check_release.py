"""
check_release.py - prove that solar_2s.kicad_pcb is the board a fab order was made from.

  python3 scripts/check_release.py                 -> checks the released order (8147)
  python3 scripts/check_release.py --order 8147    -> same, explicit
  python3 scripts/check_release.py --gerbers other.zip --bom b.csv --cpl c.csv

Three checks, each against the files that were actually uploaded to the fab:

  1. Gerbers + drills: re-exports them from solar_2s.kicad_pcb with kicad-cli and
     compares every layer GEOMETRICALLY with the uploaded zip: tracks, flashes per
     aperture shape, copper/mask regions and drill hits per tool size. Headers,
     dates, attributes and aperture numbering are ignored, so files plotted on
     another machine or KiCad build still compare equal when the copper is equal.
  2. BOM: every designator's LCSC part, footprint and value text match design.py.
  3. CPL: every placement matches the board's position and rotation after the
     JLCPCB corrections in export_fab.py (JLC_CORRECTIONS).

Exit code 0 when everything matches, 1 otherwise. Needs kicad-cli (KiCad 10) on
PATH; the released board's zones are already filled, so nothing is refilled here.
Writes only to a temporary folder: the board and fab/ files are not changed.
"""
import argparse, ast, csv, math, os, re, shutil, subprocess, sys, tempfile, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
from design import PARTS

PCB = os.path.join(PROJ, "solar_2s.kicad_pcb")
FAB = os.path.join(PROJ, "fab")
# Gerber layers in the released zip (the board has no bottom-side SMD parts, so no B.Paste)
LAYERS = "F.Cu,B.Cu,F.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts"
# Parts that are deliberately not in the assembly files
NOT_ASSEMBLED = re.compile(r"^(H\d+|FID\d+|J[1-4])$")


# ---------------------------------------------------------------- Gerber / drill geometry
def load_geometry(path):
    """Reduce a Gerber or Excellon file to sets of drawn objects, in mm."""
    t = open(path, encoding="utf-8", errors="replace").read()
    if path.lower().endswith(".drl"):
        tools = dict(re.findall(r"^(T\d+)C([\d.]+)", t, re.M))
        cur, hits = None, set()
        for line in t.splitlines():
            m = re.match(r"^(T\d+)$", line)
            if m:
                cur = tools.get(m.group(1))
                continue
            m = re.match(r"^X(-?[\d.]+)Y(-?[\d.]+)", line)
            if m:
                hits.add((cur, round(float(m.group(1)), 3), round(float(m.group(2)), 3)))
        slots = set(re.findall(r"^X[^\n]*G85[^\n]*$", t, re.M))
        return {"hits": hits, "slots": slots}

    dec = int(re.search(r"%FSLAX(\d)(\d)Y", t).group(2))
    apertures = dict(re.findall(r"%ADD(\d+)([^*]+)\*%", t))
    tracks, flashes, regions = set(), set(), set()
    cur, x, y, in_region, region, pol = None, 0.0, 0.0, False, [], "D"
    token = re.compile(r"%LP([DC])\*%|(G36)\*|(G37)\*|D(\d{2,})\*|(?:X(-?\d+))?(?:Y(-?\d+))?D0([123])\*")
    for tok in token.finditer(t):
        if tok.group(1):
            pol = tok.group(1); continue
        if tok.group(2):
            in_region, region = True, []; continue
        if tok.group(3):
            in_region = False; regions.add((pol, tuple(region))); continue
        if tok.group(4):
            cur = tok.group(4); continue
        nx = int(tok.group(5)) / 10 ** dec if tok.group(5) else x
        ny = int(tok.group(6)) / 10 ** dec if tok.group(6) else y
        op = tok.group(7)
        if in_region:
            region.append((op, round(nx, 3), round(ny, 3)))
        elif op == "1":
            ends = sorted([(round(x, 3), round(y, 3)), (round(nx, 3), round(ny, 3))])
            tracks.add((pol, apertures.get(cur), tuple(ends)))
        elif op == "3":
            flashes.add((pol, apertures.get(cur), round(nx, 3), round(ny, 3)))
        x, y = nx, ny
    return {"tracks": tracks, "flashes": flashes, "regions": regions}


def check_gerbers(zip_path, cli, work):
    print(f"== Gerbers and drills vs {os.path.relpath(zip_path, PROJ)}")
    ordered, fresh = os.path.join(work, "ordered"), os.path.join(work, "fresh")
    os.makedirs(ordered); os.makedirs(fresh)
    with zipfile.ZipFile(zip_path) as z:
        for name in z.namelist():
            base = os.path.basename(name)
            if base:                                  # flatten; never write outside `ordered`
                with open(os.path.join(ordered, base), "wb") as fo:
                    fo.write(z.read(name))
    subprocess.run([cli, "pcb", "export", "gerbers", "--layers", LAYERS, "--subtract-soldermask",
                    "-o", fresh + os.sep, PCB], check=True, capture_output=True)
    subprocess.run([cli, "pcb", "export", "drill", "--format", "excellon", "--excellon-separate-th",
                    "-o", fresh + os.sep, PCB], check=True, capture_output=True)
    ok = True
    for name in sorted(os.listdir(ordered)):
        mine = os.path.join(fresh, name)
        if not os.path.exists(mine):
            print(f"  {name}: not produced from the board file"); ok = False; continue
        a, b = load_geometry(os.path.join(ordered, name)), load_geometry(mine)
        diffs = {k: (len(a[k] - b[k]), len(b[k] - a[k])) for k in a}
        same = all(d == (0, 0) for d in diffs.values())
        ok &= same
        counts = ", ".join(f"{k} {len(a[k])}" for k in a)
        if same:
            print(f"  {name}: identical ({counts})")
        else:
            detail = ", ".join(f"{k}: {n_a} only in order, {n_b} only in board"
                               for k, (n_a, n_b) in diffs.items() if (n_a, n_b) != (0, 0))
            print(f"  {name}: DIFFERS ({detail})")
    return ok


# ---------------------------------------------------------------- BOM and placement
def refkey(r):
    m = re.match(r"([A-Z]+)(\d+)", r)
    return (m.group(1), int(m.group(2))) if m else (r, 0)


def check_bom(bom_path):
    print(f"== BOM vs design.py ({os.path.relpath(bom_path, PROJ)})")
    parts = {p["ref"]: p for p in PARTS}
    ok, seen = True, set()
    for row in csv.DictReader(open(bom_path, encoding="utf-8-sig")):
        refs = [d.strip() for d in row["Designator"].split(",") if d.strip()]
        if row.get("Qty") and int(row["Qty"]) != len(refs):
            print(f"  {row['Designator']}: Qty {row['Qty']} but {len(refs)} designators"); ok = False
        for ref in refs:
            seen.add(ref)
            p = parts.get(ref)
            if not p:
                print(f"  {ref}: in the BOM but not in design.py"); ok = False; continue
            for what, bom_val, des_val in (("LCSC", row["LCSC Part #"], p["lcsc"]),
                                           ("footprint", row["Footprint"], p["footprint"].split(":")[1]),
                                           ("value", row["Comment"], p["value"])):
                if bom_val != des_val:
                    print(f"  {ref}: {what} {bom_val!r} in the BOM, {des_val!r} in design.py"); ok = False
    unexpected = sorted((r for r in set(parts) - seen if not NOT_ASSEMBLED.match(r)), key=refkey)
    if unexpected:
        print("  in design.py but missing from the BOM:", ", ".join(unexpected)); ok = False
    if ok:
        print(f"  {len(seen)} designators match")
    return ok, seen


def check_cpl(cpl_path, bom_refs, cli, work):
    print(f"== Placement vs board ({os.path.relpath(cpl_path, PROJ)})")
    src = open(os.path.join(HERE, "export_fab.py"), encoding="utf-8").read()
    corrections = ast.literal_eval(re.search(r"JLC_CORRECTIONS = (\{.*?\n\})", src, re.S).group(1))
    lcsc = {p["ref"]: p["lcsc"] for p in PARTS}
    pos_csv = os.path.join(work, "pos.csv")
    subprocess.run([cli, "pcb", "export", "pos", "--format", "csv", "--units", "mm", "--side", "both",
                    "-o", pos_csv, PCB], check=True, capture_output=True)
    board = {r["Ref"]: r for r in csv.DictReader(open(pos_csv, encoding="utf-8"))}
    cpl = {r["Designator"]: r for r in csv.DictReader(open(cpl_path, encoding="utf-8-sig"))}
    ok = True
    for name, refs in (("in the BOM but not the CPL", set(bom_refs) - set(cpl)),
                       ("in the CPL but not the BOM", set(cpl) - set(bom_refs))):
        if refs:
            print(f"  {name}:", ", ".join(sorted(refs, key=refkey))); ok = False
    for ref in sorted(cpl, key=refkey):
        c, b = cpl[ref], board.get(ref)
        if not b:
            print(f"  {ref}: not on the board"); ok = False; continue
        # the same transform export_fab.py applies (KiCad rotation is counter-clockwise, Y up)
        rot_add, dx, dy = corrections.get(lcsc.get(ref, ""), (0, 0, 0))
        bx, by, br = float(b["PosX"]), float(b["PosY"]), float(b["Rot"]) % 360
        a = math.radians(br)
        ex = bx + dx * math.cos(a) + dy * math.sin(a)
        ey = by - (-dx * math.sin(a) + dy * math.cos(a))
        er = (br + rot_add) % 360
        cx, cy = float(c["Mid X"].removesuffix("mm")), float(c["Mid Y"].removesuffix("mm"))
        cr = float(c["Rotation"]) % 360
        problems = []
        if c["Layer"].lower() != b["Side"].lower():
            problems.append(f"layer {c['Layer']} vs board {b['Side']}")
        if math.hypot(cx - ex, cy - ey) > 0.05:
            problems.append(f"position {math.hypot(cx - ex, cy - ey):.2f} mm off")
        if abs((cr - er + 180) % 360 - 180) > 0.1:
            problems.append(f"rotation {cr:g} vs expected {er:g}")
        if problems:
            print(f"  {ref}: " + "; ".join(problems)); ok = False
    if ok:
        print(f"  {len(cpl)} placements match")
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("--order", default="8147", help="order number in the fab/solar-2s-<order>-*.csv names")
    ap.add_argument("--gerbers", default=os.path.join(FAB, "solar_2s_gerbers.zip"))
    ap.add_argument("--bom")
    ap.add_argument("--cpl")
    args = ap.parse_args()
    bom = args.bom or os.path.join(FAB, f"solar-2s-{args.order}-BOM.csv")
    cpl = args.cpl or os.path.join(FAB, f"solar-2s-{args.order}-CPL.csv")
    cli = shutil.which("kicad-cli")
    if not cli:
        sys.exit("kicad-cli not found: add KiCad's bin folder to PATH")
    with tempfile.TemporaryDirectory() as work:
        ok = check_gerbers(os.path.abspath(args.gerbers), cli, work)
        bom_ok, refs = check_bom(os.path.abspath(bom))
        ok &= bom_ok
        ok &= check_cpl(os.path.abspath(cpl), refs, cli, work)
    print("RELEASE MATCHES THE BOARD FILE" if ok else "RELEASE DOES NOT MATCH THE BOARD FILE")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
