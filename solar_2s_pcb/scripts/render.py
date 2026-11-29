"""render.py - colour-coded PNG previews of the board (top & bottom) using matplotlib.
Each power net gets its own colour so you can see where the amps flow."""
import os, pcbnew
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon, Circle, Rectangle

PROJ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
b = pcbnew.LoadBoard(os.path.join(PROJ, "solar_2s.kicad_pcb"))
pcbnew.ZONE_FILLER(b).Fill(b.Zones())
OX, OY = 100, 100
C = {"GND": "#3b6fb6", "VSOLAR": "#f2a900", "VSOLAR_S": "#d4b106", "VCC_CHG": "#e07b00", "CHG_SW": "#c0392b",
     "CHG_CSP": "#d35400", "VBAT": "#27ae60", "VBAT_RAW": "#1e8449", "BATN": "#5d6d7e",
     "BUCK_SW": "#8e44ad", "+5V": "#e84393"}
def col(net, layer):
    return C.get(net, "#b08d57" if layer == pcbnew.F_Cu else "#6c8ebf")
mm = pcbnew.ToMM

def draw(layer, fname, title):
    fig, ax = plt.subplots(figsize=(12, 8.6), dpi=150)
    ax.set_facecolor("#0d2a12"); fig.patch.set_facecolor("white")
    ax.add_patch(Rectangle((0, 0), 100, 70, color="#14451d", zorder=0))
    for z in b.Zones():
        if not z.IsOnLayer(layer): continue
        poly = z.GetFilledPolysList(layer)
        for i in range(poly.OutlineCount()):
            o = poly.Outline(i)
            pts = [(mm(o.CPoint(k).x) - OX, mm(o.CPoint(k).y) - OY) for k in range(o.PointCount())]
            ax.add_patch(Polygon(pts, closed=True, color=col(z.GetNetname(), layer), alpha=0.85, zorder=1, lw=0))
    for t in b.GetTracks():
        if t.GetClass() == "PCB_VIA":
            p = t.GetPosition()
            ax.add_patch(Circle((mm(p.x) - OX, mm(p.y) - OY), 0.3, color="#c8c8c8", zorder=4))
            ax.add_patch(Circle((mm(p.x) - OX, mm(p.y) - OY), 0.15, color="black", zorder=5))
        elif t.GetLayer() == layer:
            s, e = t.GetStart(), t.GetEnd()
            ax.plot([mm(s.x) - OX, mm(e.x) - OX], [mm(s.y) - OY, mm(e.y) - OY],
                    color=col(t.GetNetname(), layer), lw=mm(t.GetWidth()) * 5.2, solid_capstyle="round", zorder=3)
    for f in b.GetFootprints():
        for pad in f.Pads():
            if not pad.IsOnLayer(layer) and pad.GetAttribute() == pcbnew.PAD_ATTRIB_SMD: continue
            bb = pad.GetBoundingBox()
            x0, y0 = mm(bb.GetLeft()) - OX, mm(bb.GetTop()) - OY
            ax.add_patch(Rectangle((x0, y0), mm(bb.GetWidth()), mm(bb.GetHeight()), color="#d4af37", zorder=6, lw=0))
            if pad.HasHole():
                p = pad.GetPosition()
                ax.add_patch(Circle((mm(p.x) - OX, mm(p.y) - OY), mm(pad.GetDrillSize().x) / 2, color="black", zorder=7))
        if layer == pcbnew.F_Cu and not f.GetReference().startswith("H"):
            p = f.GetPosition()
            ax.text(mm(p.x) - OX, mm(p.y) - OY, f.GetReference(), color="white", fontsize=5.5,
                    ha="center", va="center", zorder=8, fontweight="bold")
    ax.set_xlim(-1, 101); ax.set_ylim(71, -1); ax.set_aspect("equal"); ax.axis("off")
    if layer == pcbnew.B_Cu: ax.invert_xaxis()
    handles = [plt.Line2D([], [], color=c, lw=6, label=n) for n, c in C.items()]
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.01), ncol=10, fontsize=7, frameon=False)
    ax.set_title(title, fontsize=11)
    fig.savefig(os.path.join(PROJ, "renders", fname), bbox_inches="tight"); plt.close(fig)

os.makedirs(os.path.join(PROJ, "renders"), exist_ok=True)
draw(pcbnew.F_Cu, "board_top.png", "Top copper (100 x 70 mm) - power nets colour-coded")
draw(pcbnew.B_Cu, "board_bottom.png", "Bottom copper (viewed from below) - solid GND plane")
print("renders written")
