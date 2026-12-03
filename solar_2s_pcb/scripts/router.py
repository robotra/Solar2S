"""
router.py - a small, transparent grid autorouter for this board.
Run with:  /usr/bin/python3 router.py      (needs KiCad's pcbnew + numpy + scipy)

Why a custom router?  It keeps the whole flow self-contained and readable.
KiCad's own DRC checks the result afterwards, so the router doesn't have to be
perfect - it just has to produce copper that passes the rules.

HOW IT WORKS
------------
* The board is a 0.1 mm grid on two layers (0 = top, 1 = bottom).
* For every grid point we record which net's copper is "too close" to it
  (an 'owner' map). A track of net N may only use points owned by nobody or by N.
  Separate maps exist for 0.15 mm tracks, 0.2 mm tracks and 0.6 mm vias, because
  each needs a different clearance halo.
* Each net is connected with repeated Dijkstra searches: grow from the copper
  already connected, stop at the first point of an unconnected pad/zone.
  Moving diagonally costs sqrt(2), the bottom layer costs 3x (keep the GND plane
  solid) and a via costs 15.
* Power nets already have copper zones (from route.py), so the router only adds
  thin connections from those zones to small control pins.
* GND pads get a short track to a via into the bottom ground plane.
"""
import os, sys, math, heapq
import numpy as np
from scipy import ndimage
import pcbnew

PROJ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BOARD = os.path.join(PROJ, "solar_2s.kicad_pcb")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from route import POWER_ZONES, OX, OY, W, H

G = 0.1                         # grid pitch, mm
NX, NY = int(W / G) + 1, int(H / G) + 1
CLR = 0.2                       # design-rule clearance, mm
MARGIN = 0.04                   # extra safety for grid discretisation
EDGE = 0.35                     # copper-to-board-edge
VIA_R, VIA_DRILL = 0.3, 0.3     # 0.6 mm via, 0.3 mm drill
HW = {"t15": 0.075, "t20": 0.10, "t40": 0.20}
FINE_NETS = {"GAUGE_CELLX", "GAUGE_REG", "ALRT_N", "SDA", "SCL", "+3V3", "BATN", "VSOLAR", "VSOLAR_S"}  # touch 0.4/0.5 mm-pitch ICs
FREE, MULTI = -1, -2
NOBODY = 10_000                 # pseudo-net for copper with no net (NC pins, holes)

def mm(v): return pcbnew.FromMM(v)
def to_board(v): return pcbnew.ToMM(v)

class Router:
    def __init__(self, board):
        self.b = board
        self.netid, self.netcode = {}, {}
        for name, item in board.GetNetsByName().items():
            n = str(name)
            if n:
                self.netid[n] = len(self.netid)
                self.netcode[n] = item.GetNetCode()   # cache: avoids a flaky SWIG lookup later
        self.maps = {k: np.full((2, NY, NX), FREE, np.int32) for k in ("t15", "t20", "t40", "via")}
        self.halo = {"t15": CLR + HW["t15"] + MARGIN, "t20": CLR + HW["t20"] + MARGIN,
                     "t40": CLR + HW["t40"] + MARGIN,
                     "via": CLR + VIA_R + MARGIN}
        self.new_tracks, self.new_vias = [], []
        self.stub_ids = set()
        self.xs = np.arange(NX) * G
        self.ys = np.arange(NY) * G

    # ------------------------------------------------------------------ marking
    def _claim(self, mapname, layer, mask, nid):
        m = self.maps[mapname][layer]
        sub = m[mask]
        sub = np.where(sub == FREE, nid, np.where(sub == nid, nid, MULTI))
        m[mask] = sub

    def mark_rect(self, layers, nid, x0, y0, x1, y1, extra=0.0):
        for k, halo in self.halo.items():
            r = halo + extra
            ix0, ix1 = max(0, int((x0 - r) / G)), min(NX - 1, int((x1 + r) / G) + 1)
            iy0, iy1 = max(0, int((y0 - r) / G)), min(NY - 1, int((y1 + r) / G) + 1)
            X, Y = np.meshgrid(self.xs[ix0:ix1 + 1], self.ys[iy0:iy1 + 1])
            dx = np.maximum(np.maximum(x0 - X, 0), X - x1)
            dy = np.maximum(np.maximum(y0 - Y, 0), Y - y1)
            close = np.hypot(dx, dy) < r
            for l in layers:
                full = np.zeros((NY, NX), bool)
                full[iy0:iy1 + 1, ix0:ix1 + 1] = close
                self._claim(k, l, full, nid)

    def mark_seg(self, layer, nid, x0, y0, x1, y1, hw):
        for k, halo in self.halo.items():
            r = halo + hw
            ix0, ix1 = max(0, int((min(x0, x1) - r) / G)), min(NX - 1, int((max(x0, x1) + r) / G) + 1)
            iy0, iy1 = max(0, int((min(y0, y1) - r) / G)), min(NY - 1, int((max(y0, y1) + r) / G) + 1)
            X, Y = np.meshgrid(self.xs[ix0:ix1 + 1], self.ys[iy0:iy1 + 1])
            dx, dy = x1 - x0, y1 - y0
            L2 = dx * dx + dy * dy
            t = np.zeros_like(X) if L2 == 0 else np.clip(((X - x0) * dx + (Y - y0) * dy) / L2, 0, 1)
            d = np.hypot(X - (x0 + t * dx), Y - (y0 + t * dy))
            full = np.zeros((NY, NX), bool)
            full[iy0:iy1 + 1, ix0:ix1 + 1] = d < r
            self._claim(k, layer, full, nid)

    def mark_circle(self, layers, nid, x, y, rad):
        for l in layers:
            self.mark_seg(l, nid, x, y, x, y, rad)

    def poly_mask(self, pts):
        from matplotlib.path import Path
        path = Path(pts)
        X, Y = np.meshgrid(self.xs, self.ys)
        return path.contains_points(np.c_[X.ravel(), Y.ravel()]).reshape(NY, NX)

    def mark_mask(self, layer, nid, mask):
        dist = ndimage.distance_transform_edt(~mask) * G
        for k, halo in self.halo.items():
            self._claim(k, layer, dist < halo, nid)

    # ------------------------------------------------------------------ setup
    def load_obstacles(self):
        b = self.b
        # board edge keep-out
        edge = np.zeros((NY, NX), bool)
        ex = int(EDGE / G)
        edge[:ex + 1, :] = edge[-ex - 1:, :] = True
        edge[:, :ex + 1] = edge[:, -ex - 1:] = True
        for k in self.maps:
            r = int(math.ceil((self.halo[k] - CLR) / G))
            grown = ndimage.binary_dilation(edge, iterations=max(r, 1))
            for l in (0, 1):
                self.maps[k][l][grown] = MULTI
        # pads
        self.pad_cells = {}           # net -> list of (layer, set_of_(iy,ix)) groups
        for fp in b.GetFootprints():
            for pad in fp.Pads():
                bb = pad.GetBoundingBox()
                x0, y0 = to_board(bb.GetLeft()) - OX, to_board(bb.GetTop()) - OY
                x1, y1 = to_board(bb.GetRight()) - OX, to_board(bb.GetBottom()) - OY
                layers = [l for l, lid in ((0, pcbnew.F_Cu), (1, pcbnew.B_Cu)) if pad.IsOnLayer(lid)]
                if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                    layers = [0, 1]
                net = pad.GetNetname()
                nid = self.netid.get(net, NOBODY) if net else NOBODY
                # fiducials: 1 mm copper in a 2 mm bare-mask window with 0.5 mm clearance -> keep tracks out of the window
                extra = 0.85 if fp.GetReference().startswith("FID") else 0.0
                self.mark_rect(layers, nid, x0, y0, x1, y1, extra)
                if net:
                    ix0, ix1 = int(math.ceil(x0 / G)), int(math.floor(x1 / G))
                    iy0, iy1 = int(math.ceil(y0 / G)), int(math.floor(y1 / G))
                    # only grid points that are really on the pad copper (round pads!)
                    cells = {(l, iy, ix) for l in layers for iy in range(iy0, iy1 + 1)
                             for ix in range(ix0, ix1 + 1)
                             if pad.HitTest(pcbnew.VECTOR2I(mm(OX + ix * G), mm(OY + iy * G)))}
                    if not cells:   # pad smaller than grid: take nearest point
                        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                        cells = {(l, round(cy / G), round(cx / G)) for l in layers}
                    self.pad_cells.setdefault(net, []).append(
                        dict(ref=fp.GetReference(), pad=pad.GetNumber(), cells=cells,
                             smd=pad.GetAttribute() == pcbnew.PAD_ATTRIB_SMD,
                             center=((x0 + x1) / 2, (y0 + y1) / 2), fp=fp))
        # no via may sit in or touch an SMD pad (solder would wick away): block via map there
        r = int(math.ceil((VIA_R + 0.15) / G))
        for fp in b.GetFootprints():
            for pad in fp.Pads():
                if pad.GetAttribute() != pcbnew.PAD_ATTRIB_SMD: continue
                bb = pad.GetBoundingBox()
                ix0 = max(0, int((to_board(bb.GetLeft()) - OX) / G) - r); ix1 = min(NX - 1, int((to_board(bb.GetRight()) - OX) / G) + r)
                iy0 = max(0, int((to_board(bb.GetTop()) - OY) / G) - r); iy1 = min(NY - 1, int((to_board(bb.GetBottom()) - OY) / G) + r)
                self.maps["via"][:, iy0:iy1 + 1, ix0:ix1 + 1] = MULTI
        # power zones (top layer)
        self.zone_cells = {}
        for net, pts in POWER_ZONES:
            mask = self.poly_mask(pts)
            self.mark_mask(0, self.netid[net], mask)
            # connection targets: only the part of the zone >= 0.5 mm in from its edge,
            # so every track overlaps the poured copper solidly instead of kissing its edge
            inner = ndimage.binary_erosion(mask, iterations=5)
            iy, ix = np.nonzero(inner)
            self.zone_cells[net] = {(0, int(a), int(c)) for a, c in zip(iy, ix)}

    # ------------------------------------------------------------------ geometry out
    def add_track(self, net, l, x0, y0, x1, y1, width):
        self.new_tracks.append((net, l, x0, y0, x1, y1, width))
        self.mark_seg(l, self.netid[net], x0, y0, x1, y1, width / 2)

    def add_via(self, net, x, y):
        self.new_vias.append((net, x, y))
        self.mark_circle((0, 1), self.netid[net], x, y, VIA_R)
        # drill-to-drill spacing: no other via (any net) within 0.65 mm
        r = int(0.65 / G) + 1
        cx, cy = int(round(x / G)), int(round(y / G))
        Y, X = np.ogrid[-r:r + 1, -r:r + 1]
        disk = (X * X + Y * Y) * G * G < 0.65 ** 2
        for l in (0, 1):
            sub = self.maps["via"][l, cy - r:cy + r + 1, cx - r:cx + r + 1]
            sub[disk[:sub.shape[0], :sub.shape[1]]] = MULTI

    def commit_path(self, net, path, width):
        """path = list of (l, iy, ix). Emit straight segments + vias."""
        if len(path) < 2:
            return
        segs, start = [], 0
        def direction(a, b): return (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        i = 1
        while i < len(path):
            if path[i][0] != path[i - 1][0]:          # layer change -> via
                if i - 1 > start:
                    segs.append((path[start], path[i - 1]))
                l, iy, ix = path[i]
                self.add_via(net, ix * G, iy * G)
                start = i; i += 1; continue
            if i - start >= 2 and direction(path[i - 2], path[i - 1]) != direction(path[i - 1], path[i]):
                segs.append((path[start], path[i - 1])); start = i - 1
            i += 1
        if len(path) - 1 > start:
            segs.append((path[start], path[-1]))
        for a, b in segs:
            if a[1:] == b[1:]: continue
            self.add_track(net, a[0], a[2] * G, a[1] * G, b[2] * G, b[1] * G, width)

    # ------------------------------------------------------------------ search
    def search(self, net, sources, targets, width_key, window, own, max_cost=1e9, via_ok=True,
               allow_layers=(0, 1)):
        nid = self.netid[net]
        tm = self.maps[width_key]
        vm = self.maps["via"]
        x0, y0, x1, y1 = window
        dist = {}
        prev = {}
        pq = []
        for s in sources:
            dist[s] = 0.0
            heapq.heappush(pq, (0.0, s))
        nb = [(-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0),
              (-1, -1, 1.4142), (-1, 1, 1.4142), (1, -1, 1.4142), (1, 1, 1.4142)]
        layer_cost = (1.0, 3.0)
        def free(l, iy, ix):
            o = tm[l, iy, ix]
            return o == FREE or o == nid or (l, iy, ix) in own
        while pq:
            d, s = heapq.heappop(pq)
            if d > dist.get(s, 1e18): continue
            if s in targets:
                path = [s]
                while path[-1] in prev: path.append(prev[path[-1]])
                return path[::-1]
            if d > max_cost: break
            l, iy, ix = s
            for dy, dx, c in nb:
                ny, nx = iy + dy, ix + dx
                if not (y0 <= ny <= y1 and x0 <= nx <= x1): continue
                if not free(l, ny, nx): continue
                if dy and dx and not (free(l, iy + dy, ix) or free(l, iy, ix + dx)):
                    continue   # don't squeeze diagonally between two obstacles
                t = (l, ny, nx)
                nd = d + c * layer_cost[l]
                if nd < dist.get(t, 1e18):
                    dist[t] = nd; prev[t] = s; heapq.heappush(pq, (nd, t))
            if via_ok:
                ol = 1 - l
                if ol in allow_layers and all(vm[k, iy, ix] in (FREE, nid) for k in (0, 1)) \
                        and free(ol, iy, ix):
                    t = (ol, iy, ix)
                    nd = d + 15.0
                    if nd < dist.get(t, 1e18):
                        dist[t] = nd; prev[t] = s; heapq.heappush(pq, (nd, t))
        return None

    # ------------------------------------------------------------------ nets
    def fine_pitch_stubs(self, ref="U2"):
        """Straight escape stubs from the 0.4 mm-pitch gauge pins (0.15 mm wide)."""
        out = {}
        for net, groups in self.pad_cells.items():
            for g in groups:
                if g["ref"] != ref or (ref == "U2" and (g["pad"] == "15" or net == "GND")): continue
                fp = g["fp"]
                cx0, cy0 = to_board(fp.GetPosition().x) - OX, to_board(fp.GetPosition().y) - OY
                px, py = g["center"]
                sgn = 1 if px > cx0 else -1
                x_end_pad = px + sgn * 0.35
                # nested escape: inner pins get longer stubs so the L-bends don't cross
                length = ({"14": 0.45, "13": 0.85, "12": 1.25, "11": 1.25, "10": 0.85, "9": 0.45, "8": 0.45,
                           "1": 0.45, "6": 0.85}.get(g["pad"], 0.45) if ref == "U2" else 0.45)
                x_tip = round((x_end_pad + sgn * length) / G) * G
                y = round(py / G) * G
                self.stub_ids.add(len(self.new_tracks))
                self.add_track(net, 0, px, py, x_tip, y, 0.15)
                tip = (0, int(round(y / G)), int(round(x_tip / G)))
                g["cells"] = set(g["cells"]) | {tip} | {(0, tip[1], tip[2] - sgn * k) for k in range(1, 5)}
                out[(net, g["pad"])] = tip
        return out

    def route_net(self, net, groups, width_key, width):
        """Connect all groups (each a set of cells) of one net."""
        if len(groups) < 2: return True
        own = set().union(*groups)
        tree = set(groups[0]); remaining = [set(g) for g in groups[1:]]
        allcells = list(own)
        ys = [c[1] for c in allcells]; xs = [c[2] for c in allcells]
        pad = 120   # 12 mm search margin
        window = (max(0, min(xs) - pad), max(0, min(ys) - pad), min(NX - 1, max(xs) + pad), min(NY - 1, max(ys) + pad))
        ok = True
        while remaining:
            targets = set().union(*remaining)
            path = self.search(net, tree, targets, width_key, window, own)
            if path is None:
                print(f"   !! could not connect part of {net}")
                ok = False; break
            self.commit_path(net, path, width)
            tree |= set(path)
            end = path[-1]
            hit = [g for g in remaining if end in g][0]
            remaining.remove(hit); tree |= hit
        return ok

    def groups_for(self, net):
        groups = [set(g["cells"]) for g in self.pad_cells.get(net, [])]
        if net in self.zone_cells:
            z = self.zone_cells[net]
            merged = set(z)
            rest = []
            for g in groups:
                if g & z: merged |= g
                else: rest.append(g)
            groups = [merged] + rest
        return groups

    def gnd_escape(self, g):
        """Short top-layer track from an SMD GND pad to a new via into the GND plane."""
        nid = self.netid["GND"]
        vm = self.maps["via"]
        cells = [c for c in g["cells"] if c[0] == 0]
        cy = int(round(g["center"][1] / G)); cx = int(round(g["center"][0] / G))
        # never drop the via inside (or touching) the pad itself: solder would wick down it
        ys_ = [c[1] for c in g["cells"]]; xs_ = [c[2] for c in g["cells"]]
        keep = int(math.ceil((VIA_R + 0.15) / G))
        py0, py1, px0, px1 = min(ys_) - keep, max(ys_) + keep, min(xs_) - keep, max(xs_) + keep
        targets = set()
        for iy in range(cy - 30, cy + 31):
            for ix in range(cx - 30, cx + 31):
                if py0 <= iy <= py1 and px0 <= ix <= px1:
                    continue
                if 0 <= iy < NY and 0 <= ix < NX and vm[0, iy, ix] in (FREE, nid) and vm[1, iy, ix] in (FREE, nid):
                    targets.add((0, iy, ix))
        targets |= {c for c in self.gnd_anchor if c[0] == 0 and abs(c[1] - cy) <= 30 and abs(c[2] - cx) <= 30
                    and not (py0 <= c[1] <= py1 and px0 <= c[2] <= px1 and c not in g["cells"] and c in self.gnd_via_cells)}
        if not targets: return False
        own = set(cells)
        fine = g["ref"] in ("U5",)          # 0.5 mm-pitch part: thin escape
        path = self.search("GND", set(cells), targets, "t15" if fine else "t20",
                           (cx - 35, cy - 35, cx + 35, cy + 35), own, via_ok=False, allow_layers=(0,))
        if path is None: return False
        self.commit_path("GND", path, 0.15 if fine else (0.3 if len(path) > 1 else 0.2))
        l, iy, ix = path[-1]
        if path[-1] not in self.gnd_anchor:
            self.add_via("GND", ix * G, iy * G)
            self.gnd_via_cells.add(path[-1])
        self.gnd_anchor |= set(path) | set(cells)
        return True

    # ------------------------------------------------------------------ main
    ORDER = ["CHG_CSP_SENSE", "CHG_BAT_SENSE", "VSOLAR", "VSOLAR_S", "ALRT_N", "SCL", "SDA", "GAUGE_REG", "GAUGE_CELLX", "BATN", "GAUGE_DIV", "+3V3",
             "CHG_VG", "CHG_DRV", "CHRG_N", "DONE_N", "CHG_TEMP", "CHG_MPPT", "CHG_COM1",
             "CHG_COM2", "CHG_COM2_RC", "CHG_COM3", "CHG_FB", "CHG_CSP", "VCC_CHG",
             "LED_CHG_A", "LED_DONE_A", "BUCK_EN", "BUCK_FB", "BUCK_VCC", "BUCK_BOOT", "BUCK_SW",
             "LED_PWR_A", "VBAT", "VBAT_RAW", "VSOLAR", "+5V", "CHG_SW"]

    def run(self, order=None, gnd_first=()):
        """Route everything.  gnd_first = (ref, pad) GND pads whose escape via
        failed last attempt: they get their via BEFORE the signal nets, while
        there is still room next to the pad.  Returns (failed_nets, failed_gnd)."""
        order = order or self.ORDER
        self.load_obstacles()
        self.fine_pitch_stubs("U2")
        self.fine_pitch_stubs("U5")
        # Kelvin connection: gauge CSN (U2-7) straight to the GND end of R10
        u2_7 = [g for g in self.pad_cells["GND"] if g["ref"] == "U2" and g["pad"] == "7"][0]
        r10_2 = [g for g in self.pad_cells["GND"] if g["ref"] == "R10" and g["pad"] == "2"][0]
        self.route_net("GND", [u2_7["cells"], r10_2["cells"]], "t15", 0.15)

        # GND bookkeeping: THT pads and U4's exposed pad already reach the plane
        self.gnd_anchor = set(); self.gnd_via_cells = set()
        for g in self.pad_cells["GND"]:
            if not g["smd"] or (g["ref"] == "U4" and g["pad"] == "9"):
                self.gnd_anchor |= g["cells"]
        failed_gnd = []
        done = set()
        for g in self.pad_cells["GND"]:                  # priority escapes (see docstring)
            if (g["ref"], g["pad"]) in gnd_first:
                done.add((g["ref"], g["pad"]))
                if not self.gnd_escape(g):
                    failed_gnd.append((g["ref"], g["pad"])); print("   !! no GND via for", g["ref"], g["pad"])

        failed = []
        for net in order:
            fine = net in FINE_NETS
            groups = self.groups_for(net)
            print(f"routing {net:12s} groups={len(groups)}")
            key, w = ("t15", 0.15) if fine else ("t40", 0.4) if net == "+5V" else ("t20", 0.25 if net in ("VBAT", "VCC_CHG") else 0.2)
            if not self.route_net(net, groups, key, w):
                failed.append(net)
        # GND: every SMD GND pad gets an escape via (THT pads reach the plane directly)
        smd = [g for g in self.pad_cells["GND"] if g["smd"] and g["ref"] != "U2"
               and not (g["ref"] == "U4" and g["pad"] == "9") and (g["ref"], g["pad"]) not in done]
        smd.sort(key=lambda g: (g["ref"] != "U4", g["ref"] != "C17"))   # U4 PGND first, then C17
        for g in smd:
            if not self.gnd_escape(g):
                failed_gnd.append((g["ref"], g["pad"])); print("   !! no GND via for", g["ref"], g["pad"])
        print("failed nets:", failed, " GND escapes failed:", len(failed_gnd))
        return failed, failed_gnd

    def write(self):
        b = self.b
        for t in list(b.GetTracks()):
            b.Remove(t)
        # drop escape stubs whose tip nothing else ended up using
        ends = {}
        for i, (net, l, x0, y0, x1, y1, w) in enumerate(self.new_tracks):
            for pt in ((round(x0, 2), round(y0, 2)), (round(x1, 2), round(y1, 2))):
                ends.setdefault((net, l, pt), set()).add(i)
        for net, x, y in self.new_vias:
            for l in (0, 1):
                ends.setdefault((net, l, (round(x, 2), round(y, 2))), set()).add(-1)
        keep = []
        for i, tr in enumerate(self.new_tracks):
            net, l, x0, y0, x1, y1, w = tr
            if i in self.stub_ids and len(ends[(net, l, (round(x1, 2), round(y1, 2)))]) < 2:
                continue
            keep.append(tr)
        self.new_tracks = keep
        for net, l, x0, y0, x1, y1, w in self.new_tracks:
            t = pcbnew.PCB_TRACK(b)
            t.SetStart(pcbnew.VECTOR2I(mm(OX + x0), mm(OY + y0)))
            t.SetEnd(pcbnew.VECTOR2I(mm(OX + x1), mm(OY + y1)))
            t.SetWidth(mm(w)); t.SetLayer(pcbnew.F_Cu if l == 0 else pcbnew.B_Cu)
            t.SetNetCode(self.netcode[net]); b.Add(t)
        for net, x, y in self.new_vias:
            v = pcbnew.PCB_VIA(b)
            v.SetPosition(pcbnew.VECTOR2I(mm(OX + x), mm(OY + y)))
            v.SetWidth(mm(2 * VIA_R)); v.SetDrill(mm(VIA_DRILL))
            v.SetNetCode(self.netcode[net]); b.Add(v)
        pcbnew.SaveBoard(BOARD, b)
        print(f"wrote {len(self.new_tracks)} track segments, {len(self.new_vias)} vias")

if __name__ == "__main__":
    # Rip-up and retry: nets that fail are moved to the front of the queue and the
    # whole board is routed again from scratch (max 6 attempts).
    # GND pads whose escape via failed are remembered too, and get their via
    # first on the next attempt (they used to be left unconnected).
    order = list(Router.ORDER)
    gnd_first = set()
    for attempt in range(1, 7):
        b = pcbnew.LoadBoard(BOARD)
        r = Router(b)
        print(f"=== attempt {attempt}")
        failed, failed_gnd = r.run(order, gnd_first)
        if not failed and not failed_gnd:
            break
        order = failed + [n for n in order if n not in failed]
        gnd_first |= set(failed_gnd)
    if failed or failed_gnd:
        raise SystemExit(f"Unrouted nets: {failed}. Failed GND escapes: {failed_gnd}")
    r.write()
