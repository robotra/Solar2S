"""
route.py - turns the placed board into a finished, DRC-checked board.
Run with:  /usr/bin/python3 route.py

Steps
  1. Draw copper ZONES for every high-current node (top layer).  Zones are how
     real power boards carry amps: a 5 mm wide pour instead of a skinny track.
  2. Export a Specctra DSN file and run the Freerouting autorouter (Java) for
     all the small signal connections.
  3. Import the routed result (SES), add a solid GND plane on the bottom and a
     GND fill on the top, then stitch them together with a grid of vias.
  4. Fill all zones and run KiCad's DRC; print a summary.
"""
import os, sys, subprocess, math
import pcbnew

PROJ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BOARD = os.path.join(PROJ, "solar_2s.kicad_pcb")
BUILD = os.path.join(PROJ, "build"); os.makedirs(BUILD, exist_ok=True)
FREEROUTING = "/home/claude/tools/freerouting.jar"
OX, OY, W, H = 100.0, 100.0, 100.0, 70.0

def mm(v): return pcbnew.FromMM(v)
def P(x, y): return pcbnew.VECTOR2I(mm(OX + x), mm(OY + y))

# ---------------------------------------------------------------------------
# Power zones: (net, layer, priority, [polygon points in board mm])
# Higher priority wins where zones overlap.  GND fills come last (priority 0).
# ---------------------------------------------------------------------------
POWER_ZONES = [
    # panel + : J1 up to the solar shunt R22
    ("VSOLAR",   [(2.8, 3.0), (12.2, 3.0), (12.2, 8.6), (11.0, 8.6), (11.0, 15.2), (2.8, 15.2)]),
    # after the shunt: R22 down to D1's anode and the TVS D6
    ("VSOLAR_S", [(14.6, 3.0), (18.0, 3.0), (18.0, 8.8), (15.3, 8.8), (15.3, 20.6),
                  (12.0, 20.6), (12.0, 9.3), (14.6, 9.3)]),
    ("VCC_CHG",  [(18.6, 9.6), (30.0, 9.6), (30.0, 13.7), (27.9, 13.7), (27.9, 18.9), (18.6, 18.9)]),  # notch keeps Q1 gate free
    # switch nodes: just big enough for the current, no bigger (they radiate noise)
    ("CHG_SW",   [(33.2, 9.6), (45.0, 9.6), (45.0, 15.0), (36.0, 15.0), (36.0, 20.2), (33.2, 20.2)]),
    ("CHG_CSP",  [(51.4, 5.8), (58.0, 5.8), (58.0, 15.0), (51.4, 15.0)]),
    # VBAT: charger output (top right) -> 2.7 mm column down -> tab into U4 VIN -> strip left to the fuse.
    # The column stays left of C17/U4-PGND so those GND pads keep their own copper.
    # The top notch gives the R1 Kelvin pads room to reach the bottom layer.
    ("VBAT",     [(63.2, 5.6), (73.6, 5.6), (73.6, 9.9), (62.2, 9.9), (62.2, 38.75), (66.1, 38.75),
                  (66.1, 40.0), (63.4, 40.0), (63.4, 45.0), (17.8, 45.0), (17.8, 40.4), (59.5, 40.4),
                  (59.5, 9.65), (63.2, 9.65)]),  # leaves U4-EN an exit
    ("VBAT_RAW", [(2.8, 41.6), (15.0, 41.6), (15.0, 49.3), (2.8, 49.3)]),
    ("BATN",     [(2.8, 50.1), (15.0, 50.1), (15.0, 59.0), (2.8, 59.0)]),
    ("BUCK_SW",  [(69.9, 37.15), (76.9, 37.15), (76.9, 34.4), (78.5, 34.4), (78.5, 38.55), (69.9, 38.55)]),  # 1.4 mm strip
    ("+5V",      [(85.6, 29.6), (90.6, 29.6), (90.6, 49.6), (97.8, 49.6), (97.8, 55.2),
                  (90.8, 55.2), (90.8, 59.4), (85.6, 59.4)]),
]

def add_zone(board, netname, layer, pts, priority, connection, clearance=0.3, name=""):
    z = pcbnew.ZONE(board)
    z.SetLayer(layer)
    z.SetNetCode(board.GetNetcodeFromNetname(netname))
    ol = z.Outline(); ol.NewOutline()
    for x, y in pts:
        ol.Append(mm(OX + x), mm(OY + y))
    z.SetAssignedPriority(priority)
    z.SetPadConnection(connection)
    z.SetLocalClearance(mm(clearance))
    z.SetMinThickness(mm(0.25))
    z.SetThermalReliefGap(mm(0.4))
    z.SetThermalReliefSpokeWidth(mm(0.5))
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    z.SetZoneName(name or netname)
    board.Add(z)
    return z

def fill(board):
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())

def step1_zones():
    b = pcbnew.LoadBoard(BOARD)
    for z in list(b.Zones()):
        b.Remove(z)
    for net, pts in POWER_ZONES:
        add_zone(b, net, pcbnew.F_Cu, pts, 2, pcbnew.ZONE_CONNECTION_FULL)   # solid joints: carry amps, no ambiguity
    fill(b)
    pcbnew.SaveBoard(BOARD, b)
    return b

def step2_autoroute():
    b = pcbnew.LoadBoard(BOARD)
    dsn = os.path.join(BUILD, "solar_2s.dsn")
    ses = os.path.join(BUILD, "solar_2s.ses")
    if os.path.exists(ses): os.remove(ses)
    assert pcbnew.ExportSpecctraDSN(b, dsn), "DSN export failed"
    cmd = ["java", "-Djava.awt.headless=true", "-jar", FREEROUTING,
           "-de", dsn, "-do", ses, "-mp", "40", "-dct", "0"]
    print("running:", " ".join(cmd))
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1500)
    open(os.path.join(BUILD, "freerouting.log"), "w").write(r.stdout + r.stderr)
    assert os.path.exists(ses), "Freerouting produced no SES file (see build/freerouting.log)"
    assert pcbnew.ImportSpecctraSES(b, ses), "SES import failed"
    pcbnew.SaveBoard(BOARD, b)

def seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0 if L2 == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))

def step3_ground():
    b = pcbnew.LoadBoard(BOARD)
    full = [(0.3, 0.3), (W - 0.3, 0.3), (W - 0.3, H - 0.3), (0.3, H - 0.3)]
    # copper keep-out rings (6 mm) round the M3 holes so screw heads / metal standoffs can't touch GND
    for hx, hy in [(4, 4), (96, 4), (4, 66), (96, 66)]:
        k = pcbnew.ZONE(b)
        k.SetIsRuleArea(True)
        if hasattr(k, "SetDoNotAllowZoneFills"):
            k.SetDoNotAllowZoneFills(True)
        else:
            k.SetDoNotAllowCopperPour(True)
        k.SetDoNotAllowTracks(True); k.SetDoNotAllowVias(True)
        k.SetDoNotAllowPads(False); k.SetDoNotAllowFootprints(False)
        ls = pcbnew.LSET(); ls.AddLayer(pcbnew.F_Cu); ls.AddLayer(pcbnew.B_Cu); k.SetLayerSet(ls)
        ol = k.Outline(); ol.NewOutline()
        for i in range(32):
            a = 2 * math.pi * i / 32
            ol.Append(mm(OX + hx + 3.0 * math.cos(a)), mm(OY + hy + 3.0 * math.sin(a)))
        k.SetZoneName("hole_keepout"); b.Add(k)
    add_zone(b, "GND", pcbnew.B_Cu, full, 0, pcbnew.ZONE_CONNECTION_THT_THERMAL, 0.3, "GND_bottom")
    add_zone(b, "GND", pcbnew.F_Cu, full, 0, pcbnew.ZONE_CONNECTION_THT_THERMAL, 0.3, "GND_top")
    # The J4 and J7 ground pins have little room for top-side thermal spokes.
    for fp in b.GetFootprints():
        if fp.GetReference() in ("J4", "J7"):
            for pad in fp.Pads():
                if pad.GetNumber() == "2":
                    if hasattr(pad, "SetLocalZoneConnection"):
                        pad.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)
                    else:
                        pad.SetZoneConnection(pcbnew.ZONE_CONNECTION_FULL)
    fill(b)

    # --- stitching vias on a 4 mm grid wherever both GND fills have copper
    gnd = b.GetNetcodeFromNetname("GND")
    top = [z for z in b.Zones() if z.GetZoneName() == "GND_top"][0]
    bot = [z for z in b.Zones() if z.GetZoneName() == "GND_bottom"][0]
    obstacles = []   # (kind, geometry, radius) for every non-GND copper item
    for pad in b.GetPads():
        bb = pad.GetBoundingBox()
        obstacles.append(("box", (pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetTop()),
                                  pcbnew.ToMM(bb.GetRight()), pcbnew.ToMM(bb.GetBottom())),
                          pad.GetNetCode() == gnd))
    for t in b.GetTracks():
        if t.GetClass() == "PCB_VIA":          # keep drill-to-drill spacing for every via
            p_ = t.GetPosition()
            obstacles.append(("seg", (pcbnew.ToMM(p_.x), pcbnew.ToMM(p_.y), pcbnew.ToMM(p_.x), pcbnew.ToMM(p_.y), 0.3), False))
            continue
        if t.GetNetCode() == gnd: continue
        w = pcbnew.ToMM(t.GetWidth()) / 2
        s, e = t.GetStart(), t.GetEnd()
        obstacles.append(("seg", (pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y), w), False))
    holes = [(4, 4), (96, 4), (4, 66), (96, 66)]
    vr, need = 0.3, 0.45       # via radius, clearance + margin
    added = 0
    y = 3.0
    while y < H - 2:
        x = 3.0
        while x < W - 2:
            if any(math.hypot(x - hx, y - hy) < 4.5 for hx, hy in holes):
                x += 4; continue
            px, py = OX + x, OY + y
            ok = top.HitTestFilledArea(pcbnew.F_Cu, P(x, y), mm(vr + 0.05)) and \
                 bot.HitTestFilledArea(pcbnew.B_Cu, P(x, y), mm(vr + 0.05))
            if ok:
                for kind, g, isgnd in obstacles:
                    if kind == "box":
                        l, t_, r_, bt = g
                        dx = max(l - px, 0, px - r_); dy = max(t_ - py, 0, py - bt)
                        if math.hypot(dx, dy) < vr + need:
                            ok = False; break
                    else:
                        if seg_dist(px, py, *g[:4]) < vr + need + g[4]:
                            ok = False; break
            if ok:
                v = pcbnew.PCB_VIA(b)
                v.SetPosition(P(x, y)); v.SetDrill(mm(0.3)); v.SetWidth(mm(0.6))
                v.SetNetCode(gnd); b.Add(v); added += 1
            x += 4
        y += 4
    fill(b)
    pcbnew.SaveBoard(BOARD, b)
    print("stitching vias added:", added)

def step_silk():
    """Final silkscreen pass once all vias exist, and tent the vias."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from gen_pcb import place_references
    b = pcbnew.LoadBoard(BOARD)
    hidden = place_references(b)
    plot_options = b.GetPlotOptions()
    if hasattr(plot_options, "SetPlotViaOnMaskLayer"):
        plot_options.SetPlotViaOnMaskLayer(False)
    else:
        for via in b.GetTracks():
            if via.GetClass() == "PCB_VIA":
                via.SetFrontTentingMode(pcbnew.TENTING_MODE_TENTED)
                via.SetBackTentingMode(pcbnew.TENTING_MODE_TENTED)
    fill(b)
    pcbnew.SaveBoard(BOARD, b)
    print("silk references hidden (no free spot):", hidden)

def step4_drc():
    b = pcbnew.LoadBoard(BOARD)
    fill(b)
    pcbnew.SaveBoard(BOARD, b)
    rpt = os.path.join(BUILD, "drc.rpt")
    subprocess.run(["kicad-cli", "pcb", "drc", "-o", rpt, BOARD], check=True)
    with open(rpt, encoding="utf-8") as report:
        txt = report.read()
    print(txt[:3000])

if __name__ == "__main__":
    steps = sys.argv[1:] or ["zones", "route", "ground", "silk", "drc"]
    if "zones" in steps: step1_zones()
    if "route" in steps: step2_autoroute()
    if "ground" in steps: step3_ground()
    if "silk" in steps: step_silk()
    if "drc" in steps: step4_drc()
