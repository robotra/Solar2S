#!/usr/bin/env python3
"""
gen_datasheet.py  -  builds docs/Solar2S_datasheet.pdf, the datasheet for the
whole board (revision v1.0).

    python3 scripts/gen_datasheet.py            (needs: reportlab, pillow)

The text and the tables are written out in this file.  The numbers in them come
from design.py (set-points), docs/TEST_PLAN.md (pass ranges, used as min / max)
and the part datasheets in docs/datasheets/.  If you change a value in
design.py, change it here as well.

Two things are read from the project files, so they can't drift:
  * the mechanical drawing takes the outline, holes and part positions from
    solar_2s.kicad_pcb;
  * the board picture is renders/board_top_3d.png.  Re-create it with
        kicad-cli pcb render --side top --background transparent \
            --quality basic -w 3200 -h 2400 --zoom 0.95 \
            -o top.png solar_2s.kicad_pcb
    and crop it to the board edge (the picture must show exactly 100 x 70 mm,
    because the call-outs are placed in board millimetres).
"""
import math
import os
import re
import sys
import tempfile

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (BaseDocTemplate, Flowable, Frame, KeepTogether,
                                NextPageTemplate, PageBreak, PageTemplate,
                                Paragraph, Preformatted, Spacer, Table,
                                TableStyle)

HERE = os.path.dirname(os.path.abspath(__file__))
PCB_DIR = os.path.dirname(HERE)
ROOT = os.path.dirname(PCB_DIR)
OUT = os.path.join(ROOT, "docs", "Solar2S_datasheet.pdf")
PCB = os.path.join(PCB_DIR, "solar_2s.kicad_pcb")
HERO = os.path.join(PCB_DIR, "renders", "board_top_3d.png")

BOARD_REV = "v1.0"
DOC_REV = "A"
DOC_DATE = "December 2026"

BOARD_W, BOARD_H = 100.0, 70.0          # mm, checked against Edge.Cuts below

# ---------------------------------------------------------------------------
# Colours and fonts
# ---------------------------------------------------------------------------
ACCENT = colors.HexColor("#0E6655")
INK = colors.HexColor("#1A1F24")
GREY = colors.HexColor("#5F6B76")
RULE = colors.HexColor("#C4CDD2")
HEAD_FILL = colors.HexColor("#E6EEEC")
GROUP_FILL = colors.HexColor("#F3F6F5")
CONN_FILL = colors.HexColor("#E9EDF0")
NOTE_FILL = colors.HexColor("#FFF6DF")
NOTE_BAR = colors.HexColor("#D08A00")
SIGNAL = colors.HexColor("#0E6655")

# A font with Ω, µ, ≈, ≤ and → is needed, so the PDF base fonts won't do.
_FONT_SETS = [
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf",
     "C:/Windows/Fonts/ariali.ttf", "C:/Windows/Fonts/arialbi.ttf"),
    ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
     "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
     "/usr/share/fonts/truetype/liberation/LiberationSans-Italic.ttf",
     "/usr/share/fonts/truetype/liberation/LiberationSans-BoldItalic.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf"),
    ("/Library/Fonts/Arial.ttf", "/Library/Fonts/Arial Bold.ttf",
     "/Library/Fonts/Arial Italic.ttf", "/Library/Fonts/Arial Bold Italic.ttf"),
]


def register_fonts():
    for reg, bold, ital, boldital in _FONT_SETS:
        if all(os.path.exists(p) for p in (reg, bold, ital, boldital)):
            pdfmetrics.registerFont(TTFont("DS", reg))
            pdfmetrics.registerFont(TTFont("DS-Bold", bold))
            pdfmetrics.registerFont(TTFont("DS-Italic", ital))
            pdfmetrics.registerFont(TTFont("DS-BoldItalic", boldital))
            pdfmetrics.registerFontFamily("DS", normal="DS", bold="DS-Bold",
                                          italic="DS-Italic",
                                          boldItalic="DS-BoldItalic")
            return
    sys.exit("No usable font found (Arial, Liberation Sans or DejaVu Sans). "
             "Add your font's path to _FONT_SETS in gen_datasheet.py.")


F, FB, FI = "DS", "DS-Bold", "DS-Italic"

PAGE_W, PAGE_H = A4
MARGIN = 18 * mm
CONTENT_W = PAGE_W - 2 * MARGIN         # 174 mm

ST = {}


def make_styles():
    ST["body"] = ParagraphStyle("body", fontName=F, fontSize=8.8, leading=12,
                                textColor=INK, spaceAfter=4)
    ST["small"] = ParagraphStyle("small", parent=ST["body"], fontSize=7.6,
                                 leading=10, textColor=GREY, spaceAfter=2)
    ST["h1"] = ParagraphStyle("h1", fontName=FB, fontSize=12, leading=15,
                              textColor=ACCENT, spaceBefore=10, spaceAfter=5,
                              keepWithNext=1)
    ST["h2"] = ParagraphStyle("h2", fontName=FB, fontSize=9.4, leading=12,
                              textColor=INK, spaceBefore=6, spaceAfter=2,
                              keepWithNext=1)
    ST["bullet"] = ParagraphStyle("bullet", parent=ST["body"], leftIndent=9,
                                  bulletIndent=0, spaceAfter=2.2)
    ST["cell"] = ParagraphStyle("cell", fontName=F, fontSize=8, leading=10,
                                textColor=INK)
    ST["cellc"] = ParagraphStyle("cellc", parent=ST["cell"], alignment=TA_CENTER)
    ST["cellh"] = ParagraphStyle("cellh", parent=ST["cell"], fontName=FB)
    ST["cellhc"] = ParagraphStyle("cellhc", parent=ST["cellh"],
                                  alignment=TA_CENTER)
    ST["group"] = ParagraphStyle("group", parent=ST["cell"], fontName=FB,
                                 fontSize=7.4, textColor=ACCENT)
    ST["caption"] = ParagraphStyle("caption", parent=ST["small"],
                                   alignment=TA_CENTER, spaceBefore=3,
                                   spaceAfter=6)
    ST["note"] = ParagraphStyle("note", parent=ST["body"], fontSize=8.2,
                                leading=11, spaceAfter=0)
    ST["code"] = ParagraphStyle("code", fontName="Courier", fontSize=7.8,
                                leading=9.8, textColor=INK)


# ---------------------------------------------------------------------------
# Small building blocks
# ---------------------------------------------------------------------------
_section = [0]
_UNIT = re.compile(r"(?<=\d) (?=(?:V|A|W|s|%|mA|µA|mV|µV|mAh|mm|mm²|mΩ|kΩ|Ω|kHz|"
                   r"MHz|Nm|°C)(?![A-Za-z]))")


def nb(text):
    """Non-breaking space between a number and its unit."""
    return _UNIT.sub("\u00a0", text)


def H1(text):
    _section[0] += 1
    return Paragraph(f"{_section[0]}&nbsp;&nbsp;{text}", ST["h1"])


def H2(text):
    return Paragraph(text, ST["h2"])


def P(text, style="body"):
    return Paragraph(nb(text), ST[style])


def bullets(items):
    return [Paragraph(nb(t), ST["bullet"], bulletText="•") for t in items]


def table(header, rows, widths, center_from=None, repeat=1, upper=True):
    """rows: list of lists of strings.  A row given as a plain string is a
    group heading that spans the table.  center_from = first centred column."""
    ncol = len(header)
    if center_from is None:
        center_from = ncol
    data = [[Paragraph(h, ST["cellhc"] if i >= center_from else ST["cellh"])
             for i, h in enumerate(header)]]
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), HEAD_FILL),
        ("LINEABOVE", (0, 0), (-1, 0), 0.9, ACCENT),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, ACCENT),
        ("LINEBELOW", (0, -1), (-1, -1), 0.9, ACCENT),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.8),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]
    for r in rows:
        i = len(data)
        if isinstance(r, str):
            data.append([Paragraph(r.upper() if upper else r, ST["group"])]
                        + [""] * (ncol - 1))
            style += [("SPAN", (0, i), (-1, i)),
                      ("BACKGROUND", (0, i), (-1, i), GROUP_FILL),
                      ("LINEABOVE", (0, i), (-1, i), 0.4, RULE)]
        else:
            data.append([Paragraph(nb(c), ST["cellc"] if j >= center_from
                                   else ST["cell"]) for j, c in enumerate(r)])
            style.append(("LINEABOVE", (0, i), (-1, i), 0.3, RULE))
    t = Table(data, colWidths=[w * mm for w in widths], repeatRows=repeat)
    t.setStyle(TableStyle(style))
    return t


def note_box(text, width=CONTENT_W):
    t = Table([[Paragraph(nb(text), ST["note"])]], colWidths=[width])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), NOTE_FILL),
        ("LINEBEFORE", (0, 0), (0, -1), 2.2, NOTE_BAR),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


class Drawing(Flowable):
    """Base for the hand-drawn figures: works in millimetres, origin bottom-left."""
    W = 174.0
    H = 50.0

    def wrap(self, aw, ah):
        return self.W * mm, self.H * mm

    # --- primitives (all in mm) ---
    def line(self, pts, width=0.9, color=INK, dash=None):
        c = self.canv
        c.setStrokeColor(color)
        c.setLineWidth(width)
        c.setDash(dash or [])
        c.setLineCap(1)
        c.setLineJoin(1)
        p = c.beginPath()
        p.moveTo(pts[0][0] * mm, pts[0][1] * mm)
        for x, y in pts[1:]:
            p.lineTo(x * mm, y * mm)
        c.drawPath(p, stroke=1, fill=0)
        c.setDash([])

    def arrow(self, pts, width=0.9, color=INK, dash=None, head=1.9):
        (x0, y0), (x1, y1) = pts[-2], pts[-1]
        a = math.atan2(y1 - y0, x1 - x0)
        end = (x1 - head * 0.8 * math.cos(a), y1 - head * 0.8 * math.sin(a))
        self.line(list(pts[:-1]) + [end], width, color, dash)
        c = self.canv
        c.setFillColor(color)
        p = c.beginPath()
        p.moveTo(x1 * mm, y1 * mm)
        for s in (+1, -1):
            p.lineTo((x1 - head * math.cos(a) + s * head * 0.42 * math.sin(a)) * mm,
                     (y1 - head * math.sin(a) - s * head * 0.42 * math.cos(a)) * mm)
        p.close()
        c.drawPath(p, stroke=0, fill=1)

    def dot(self, x, y, r=0.75, color=INK):
        c = self.canv
        c.setFillColor(color)
        c.circle(x * mm, y * mm, r * mm, stroke=0, fill=1)

    def text(self, x, y, s, size=6.6, font=None, color=INK, align="c"):
        c = self.canv
        c.setFillColor(color)
        c.setFont(font or F, size)
        if align == "c":
            c.drawCentredString(x * mm, y * mm, s)
        elif align == "r":
            c.drawRightString(x * mm, y * mm, s)
        else:
            c.drawString(x * mm, y * mm, s)

    def box(self, x0, x1, yc, lines, h=13.0, fill=colors.white, size=6.4,
            bold_first=True, stroke=INK):
        c = self.canv
        c.setStrokeColor(stroke)
        c.setLineWidth(0.8)
        c.setFillColor(fill)
        c.roundRect(x0 * mm, (yc - h / 2) * mm, (x1 - x0) * mm, h * mm,
                    1.2 * mm, stroke=1, fill=1)
        lead = size * 1.22 * 0.3528            # line pitch in mm
        top = yc + (len(lines) - 1) * lead / 2 - size * 0.3528 * 0.35
        for i, s in enumerate(lines):
            self.text((x0 + x1) / 2, top - i * lead, s, size,
                      FB if (bold_first and i == 0) else F)


# ---------------------------------------------------------------------------
# Figure: functional block diagram
# ---------------------------------------------------------------------------
class BlockDiagram(Drawing):
    W, H = 172.0, 106.0

    def draw(self):
        self.canv.translate((CONTENT_W - self.W * mm) / 2, 0)
        c0, c1, c2, c3, c4, c5 = ((0, 20), (26, 47), (53, 70), (76, 103),
                                  (113, 136), (142, 166))
        bus, route = 108, 170
        yS, yB, yN = 72, 44, 20          # solar row, battery + row, battery - row
        yTop, y5, yBot, yAlt = 90, 58, 5, 81
        h = 13.0

        # ---- signal wiring first (dashed), so the boxes sit on top ----
        sig = dict(width=0.8, color=SIGNAL, dash=[2.2, 1.6])
        xm = (c1[0] + c1[1]) / 2
        self.arrow([(xm, yS + h / 2), (xm, yTop), (c5[0], yTop)], **sig)
        self.arrow([(xm, yN - h / 2), (xm, yBot), (route, yBot), (route, yAlt),
                    (c5[1], yAlt)], **sig)
        self.text(94, yTop + 1.4, "I²C", 6.6, FB, SIGNAL)
        self.text(94, yBot + 1.4, "I²C and alert", 6.6, FB, SIGNAL)

        # ---- power wiring ----
        self.arrow([(c0[1], yS), (c1[0], yS)])
        self.arrow([(c1[1], yS), (c2[0], yS)])
        self.arrow([(c2[1], yS), (c3[0], yS)])
        self.line([(c3[1], yS), (bus, yS)])
        self.arrow([(bus, yS), (c4[0], yS)])
        self.arrow([(c4[1], yS), (c5[0], yS)])
        self.line([(bus, yS), (bus, yB)], width=1.5)
        self.arrow([(c0[1], yB), (c1[0], yB)])
        self.line([(c1[1], yB), (bus, yB)])
        self.arrow([(bus, yB), (c4[0], yB)])
        self.arrow([(c4[1], yB), (c5[0], yB)])
        self.arrow([(139, yB), (139, y5), (c5[0], y5)])
        self.dot(bus, yS)
        self.dot(bus, yB)
        self.dot(139, yB)
        self.text(bus - 1.8, (yS + yB) / 2 - 1, "VBAT", 6.6, FB, align="r")
        self.arrow([(c0[1], yN), (c1[0], yN)])
        # ground symbol after the sense resistor
        gx = 56
        self.line([(c1[1], yN), (gx, yN), (gx, yN - 3)])
        for i, w in enumerate((3.0, 2.0, 1.0)):
            self.line([(gx - w, yN - 3 - i * 1.1), (gx + w, yN - 3 - i * 1.1)],
                      width=0.8)
        self.text(gx + 4.6, yN - 4.6, "GND", 6.2, color=GREY, align="l")

        # ---- boxes ----
        self.box(*c0, yS, ["J1", "Solar panel", "input"], fill=CONN_FILL)
        self.box(*c1, yS, ["Solar monitor", "INA226 (U5)", "R22 10 mΩ shunt"])
        self.box(*c2, yS, ["Blocking", "diode D1"], bold_first=False)
        self.box(*c3, yS, ["MPPT charger", "CN3722 (U1)", "1.54 A, 8.15 V"])
        self.box(*c4, yS, ["3.3 V regulator", "MCP1703A (U3)"])
        self.box(*c1, yB, ["Fuse F1", "7 A"], bold_first=False)
        self.box(*c4, yB, ["5 V converter", "LMR33620 (U4)", "cut-off 6.02 V"])
        self.box(*c5, yB, ["J3", "5 V output"], fill=CONN_FILL)
        self.box(*c1, yN, ["Fuel gauge", "MAX17261 (U2)", "R10 10 mΩ sense"])
        # battery connector: one tall box with + and - terminals
        self.box(*c0, (yB + yN) / 2, ["J2", "2S Li-ion", "pack"],
                 h=yB - yN + 16, fill=CONN_FILL)
        self.text(c0[1] - 1.6, yB - 0.9, "+", 8, FB, align="r")
        self.text(c0[1] - 1.6, yN - 0.9, "−", 8, FB, align="r")
        # host connectors: one tall box, entries labelled inside
        top, bot = 97, 52
        self.box(*c5, (top + bot) / 2, [], h=top - bot, fill=CONN_FILL)
        self.text((c5[0] + c5[1]) / 2, top + 5.2, "J4 header", 6.4, FB)
        self.text((c5[0] + c5[1]) / 2, top + 2.0, "J5, J6 Qwiic sockets", 6.4)
        self.text(c5[0] + 1.6, yTop - 0.8, "SDA, SCL", 6.2, align="l")
        self.text(c5[1] - 1.6, yAlt - 0.8, "SDA, SCL, ALRT", 6.2, align="r")
        self.text(c5[0] + 1.6, yS - 0.8, "3.3 V", 6.2, align="l")
        self.text(c5[0] + 1.6, y5 - 0.8, "5 V (J4 only)", 6.2, align="l")

        # ---- legend ----
        lx, ly = 66, 30
        self.line([(lx, ly), (lx + 9, ly)])
        self.text(lx + 11, ly - 0.8, "Power", 6.2, color=GREY, align="l")
        self.line([(lx, ly - 5), (lx + 9, ly - 5)], **sig)
        self.text(lx + 11, ly - 5.8, "I²C bus and alert line", 6.2, color=GREY,
                  align="l")


# ---------------------------------------------------------------------------
# Figure: typical connection
# ---------------------------------------------------------------------------
class TypicalApp(Drawing):
    W, H = 174.0, 66.0

    def draw(self):
        bx0, bx1, by0, by1 = 62, 112, 2, 64
        c = self.canv
        c.setStrokeColor(ACCENT)
        c.setLineWidth(1.3)
        c.setFillColor(colors.HexColor("#F2F7F5"))
        c.roundRect(bx0 * mm, by0 * mm, (bx1 - bx0) * mm, (by1 - by0) * mm,
                    2 * mm, stroke=1, fill=1)
        self.text((bx0 + bx1) / 2, 34.5, "Solar2S", 11, FB, ACCENT)
        self.text((bx0 + bx1) / 2, 30.2, "board", 7, color=GREY)

        def ext(x0, x1, yc, lines, h):
            self.box(x0, x1, yc, lines, h=h, fill=CONN_FILL, size=6.8)

        # left: panel and pack
        ext(0, 38, 53, ["12 V solar panel", "Voc 22 V or less"], 15)
        ext(0, 38, 14, ["2S Li-ion pack", "with protection BMS", "JST XHP-2 plug"],
            18)
        for y, name, sign in ((57, "J1 +", "+"), (49, "J1 −", "−")):
            self.line([(38, y), (bx0, y)])
            self.dot(bx0, y, 0.9, ACCENT)
            self.text(bx0 + 2, y - 0.9, name, 6.6, align="l")
            self.text(40, y + 1.0, sign, 7.5, FB, align="l")
        for y, name, sign in ((18, "J2 +  (pin 1)", "+"),
                              (10, "J2 −  (pin 2)", "−")):
            self.line([(38, y), (bx0, y)])
            self.dot(bx0, y, 0.9, ACCENT)
            self.text(bx0 + 2, y - 0.9, name, 6.6, align="l")
            self.text(40, y + 1.0, sign, 7.5, FB, align="l")

        # right: load and host
        ext(134, 174, 57, ["5 V load", "up to 1.8 A continuous"], 13)
        for y, name in ((60, "J3 +"), (54, "J3 −")):
            self.line([(bx1, y), (134, y)])
            self.dot(bx1, y, 0.9, ACCENT)
            self.text(bx1 - 2, y - 0.9, name, 6.6, align="r")
        ext(134, 174, 21.5, [], 35)
        self.text(154, 41.2, "ESP32 or other 3.3 V host", 6.8, FB)
        pins = [(34, "J4-1  5 V", "5V / VIN", INK, None),
                (28, "J4-2  GND", "GND", INK, None),
                (22, "J4-4  SDA", "GPIO 21 (SDA)", SIGNAL, [2.2, 1.6]),
                (16, "J4-5  SCL", "GPIO 22 (SCL)", SIGNAL, [2.2, 1.6]),
                (10, "J4-6  ALRT", "any GPIO (optional)", SIGNAL, [2.2, 1.6])]
        for y, left, right, col, dash in pins:
            self.line([(bx1, y), (134, y)], color=col, dash=dash,
                      width=0.9 if dash is None else 0.8)
            self.dot(bx1, y, 0.9, ACCENT)
            self.text(bx1 - 2, y - 0.9, left, 6.6, align="r")
            self.text(136, y - 0.9, right, 6.4, align="l")


# ---------------------------------------------------------------------------
# Board data from the .kicad_pcb (outline, holes, part outlines, pads)
# ---------------------------------------------------------------------------
def _sexpr(s):
    stack, i, n = [[]], 0, len(s)
    while i < n:
        ch = s[i]
        if ch == "(":
            stack.append([])
            i += 1
        elif ch == ")":
            x = stack.pop()
            stack[-1].append(x)
            i += 1
        elif ch == '"':
            j, buf = i + 1, []
            while s[j] != '"':
                if s[j] == "\\":
                    j += 1
                buf.append(s[j])
                j += 1
            stack[-1].append("".join(buf))
            i = j + 1
        elif ch.isspace():
            i += 1
        else:
            j = i
            while j < n and not s[j].isspace() and s[j] not in "()":
                j += 1
            stack[-1].append(s[i:j])
            i = j
    return stack[0][0]


def _find(node, key):
    return [x for x in node if isinstance(x, list) and x and x[0] == key]


def load_board():
    """Returns ({ref: {box, at, pads}}, (x0, y0)) with coordinates in mm from
    the board's top-left corner, y downwards (as in KiCad)."""
    tree = _sexpr(open(PCB, encoding="utf-8").read())
    xs, ys = [], []
    for kind in ("gr_line", "gr_arc", "gr_rect"):
        for g in _find(tree, kind):
            if _find(g, "layer")[0][1] != "Edge.Cuts":
                continue
            for k in ("start", "end"):
                p = _find(g, k)[0]
                xs.append(float(p[1]))
                ys.append(float(p[2]))
    x0, y0 = min(xs), min(ys)
    w, h = max(xs) - x0, max(ys) - y0
    if abs(w - BOARD_W) > 0.01 or abs(h - BOARD_H) > 0.01:
        sys.exit(f"Board outline is {w} x {h} mm, expected {BOARD_W} x {BOARD_H}.")
    parts = {}
    for fp in _find(tree, "footprint"):
        at = _find(fp, "at")[0]
        ox, oy = float(at[1]), float(at[2])
        th = math.radians(float(at[3]) if len(at) > 3 else 0.0)
        ref = [p[2] for p in _find(fp, "property") if p[1] == "Reference"][0]

        def tr(x, y):
            return (ox + x * math.cos(th) + y * math.sin(th) - x0,
                    oy - x * math.sin(th) + y * math.cos(th) - y0)

        pts = []
        for kind in ("fp_rect", "fp_line", "fp_poly", "fp_circle"):
            for g in _find(fp, kind):
                if _find(g, "layer")[0][1] != "F.CrtYd":
                    continue
                if kind == "fp_poly":
                    for xy in _find(_find(g, "pts")[0], "xy"):
                        pts.append(tr(float(xy[1]), float(xy[2])))
                elif kind == "fp_circle":
                    cc, e = _find(g, "center")[0], _find(g, "end")[0]
                    r = math.hypot(float(e[1]) - float(cc[1]),
                                   float(e[2]) - float(cc[2]))
                    for a in range(0, 360, 30):
                        pts.append(tr(float(cc[1]) + r * math.cos(math.radians(a)),
                                      float(cc[2]) + r * math.sin(math.radians(a))))
                else:
                    for k in ("start", "end"):
                        p = _find(g, k)[0]
                        pts.append(tr(float(p[1]), float(p[2])))
        pads = {}
        for pad in _find(fp, "pad"):
            pa = _find(pad, "at")[0]
            pads.setdefault(pad[1], tr(float(pa[1]), float(pa[2])))
        box = None
        if pts:
            box = (min(p[0] for p in pts), min(p[1] for p in pts),
                   max(p[0] for p in pts), max(p[1] for p in pts))
        parts[ref] = dict(box=box, at=(ox - x0, oy - y0), pads=pads)
    return parts


# ---------------------------------------------------------------------------
# Figure: board picture with call-outs
# ---------------------------------------------------------------------------
class BoardCallouts(Drawing):
    W = 174.0
    IMG_W = 108.0                               # mm on the page
    TOP, BOTTOM = 7.0, 9.0

    def __init__(self, jpeg):
        super().__init__()
        self.jpeg = jpeg
        self.s = self.IMG_W / BOARD_W
        self.H = self.TOP + self.BOTTOM + BOARD_H * self.s

    def pt(self, bx, by):
        """board mm (y down) -> figure mm"""
        x0 = (self.W - self.IMG_W) / 2
        return x0 + bx * self.s, self.BOTTOM + (BOARD_H - by) * self.s

    def leader(self, start, target):
        self.line([start, target], width=1.9, color=colors.white)
        self.line([start, target], width=0.55, color=INK)
        c = self.canv
        c.setFillColor(colors.white)
        c.circle(target[0] * mm, target[1] * mm, 0.95 * mm, stroke=0, fill=1)
        self.dot(*target, r=0.6, color=NOTE_BAR)

    def draw(self):
        x0 = (self.W - self.IMG_W) / 2
        self.canv.drawImage(self.jpeg, x0 * mm, self.BOTTOM * mm,
                            self.IMG_W * mm, BOARD_H * self.s * mm)
        size = 7.2
        left = [   # (label, label y in board mm, target in board mm)
            ("U5  Solar monitor", 4.5, (22.0, 5.2)),
            ("J1  Solar input", 14.5, (3.0, 14.5)),
            ("U1  Charger", 23.0, (21.5, 29.5)),
            ("D3  CHG LED (red)", 30.0, (9.8, 29.0)),
            ("D4  FULL LED (green)", 36.5, (9.8, 32.5)),
            ("F1  Battery fuse", 41.5, (14.0, 44.2)),
            ("U3  3.3 V regulator", 47.0, (22.6, 46.2)),
            ("J2  Battery", 52.5, (3.0, 50.2)),
            ("U2  Fuel gauge", 58.5, (26.0, 55.5)),
        ]
        right = [
            ("L1  Charger inductor", 12.5, (52.0, 12.5)),
            ("L2  5 V inductor", 31.0, (88.0, 31.0)),
            ("U4  5 V converter", 38.0, (70.5, 39.5)),
            ("J3  5 V output", 49.5, (97.5, 49.5)),
            ("D5  5 V LED (blue)", 57.5, (80.8, 56.5)),
        ]
        for label, ly, tgt in left:
            lx, y = self.pt(0, ly)
            self.leader((lx - 1.5, y), self.pt(*tgt))
            self.text(lx - 2.6, y - 0.9, label, size, align="r")
        for label, ly, tgt in right:
            lx, y = self.pt(BOARD_W, ly)
            self.leader((lx + 1.5, y), self.pt(*tgt))
            self.text(lx + 2.6, y - 0.9, label, size, align="l")
        bottom = [("J4  Host header", 57.0, (63.3, 66.6)),
                  ("J6  Qwiic", 76.0, (75.8, 67.0)),
                  ("J5  Qwiic", 90.5, (84.0, 67.0))]
        for label, lxb, tgt in bottom:
            x, y = self.pt(lxb, BOARD_H)
            self.leader((x, y - 1.5), self.pt(*tgt))
            self.text(x, y - 5.0, label, size)


# ---------------------------------------------------------------------------
# Figure: mechanical drawing, scale 1:1
# ---------------------------------------------------------------------------
class MechDrawing(Drawing):
    W = 174.0
    X0, Y0 = 44.0, 9.0                 # figure position of the board's bottom-left
    H = BOARD_H + 9.0 + 15.0

    def __init__(self, parts):
        super().__init__()
        self.parts = parts

    def pt(self, bx, by):
        return self.X0 + bx, self.Y0 + (BOARD_H - by)

    def rect(self, box, stroke, fill=None, width=0.5):
        c = self.canv
        x0, y1 = self.pt(box[0], box[1])
        x1, y0 = self.pt(box[2], box[3])
        c.setStrokeColor(stroke)
        c.setLineWidth(width)
        if fill is not None:
            c.setFillColor(fill)
        c.rect(x0 * mm, y0 * mm, (x1 - x0) * mm, (y1 - y0) * mm, stroke=1,
               fill=0 if fill is None else 1)

    def dim_h(self, bx0, bx1, off, label):
        """horizontal dimension above the board, off mm above its top edge"""
        (xa, yt), (xb, _) = self.pt(bx0, 0), self.pt(bx1, 0)
        y = yt + off
        for x in (xa, xb):
            self.line([(x, yt + 0.8), (x, y + 1.2)], width=0.3, color=GREY)
        self.arrow([(xb, y), (xa, y)], width=0.35, color=INK, head=1.6)
        self.arrow([(xa, y), (xb, y)], width=0.35, color=INK, head=1.6)
        c = self.canv
        w = pdfmetrics.stringWidth(label, F, 6.8) / mm + 2
        c.setFillColor(colors.white)
        c.rect(((xa + xb) / 2 - w / 2) * mm, (y - 1.3) * mm, w * mm, 2.6 * mm,
               stroke=0, fill=1)
        self.text((xa + xb) / 2, y - 0.85, label, 6.8)

    def dim_v(self, by0, by1, off, label):
        """vertical dimension left of the board, off mm left of its left edge"""
        (xl, ya), (_, yb) = self.pt(0, by0), self.pt(0, by1)
        x = xl - off
        for y in (ya, yb):
            self.line([(xl - 0.8, y), (x - 1.2, y)], width=0.3, color=GREY)
        self.arrow([(x, yb), (x, ya)], width=0.35, color=INK, head=1.6)
        self.arrow([(x, ya), (x, yb)], width=0.35, color=INK, head=1.6)
        c = self.canv
        w = pdfmetrics.stringWidth(label, F, 6.8) / mm + 2
        c.saveState()
        c.translate(x * mm, (ya + yb) / 2 * mm)
        c.rotate(90)
        c.setFillColor(colors.white)
        c.rect(-w / 2 * mm, -1.3 * mm, w * mm, 2.6 * mm, stroke=0, fill=1)
        c.setFillColor(INK)
        c.setFont(F, 6.8)
        c.drawCentredString(0, -0.85 * mm, label)
        c.restoreState()

    def draw(self):
        c = self.canv
        P_ = self.parts
        # board outline
        c.setStrokeColor(INK)
        c.setLineWidth(1.0)
        c.setFillColor(colors.HexColor("#F7FAF9"))
        c.roundRect(self.X0 * mm, self.Y0 * mm, BOARD_W * mm, BOARD_H * mm,
                    2 * mm, stroke=1, fill=1)
        # other parts, light
        for ref, p in sorted(P_.items()):
            if p["box"] is None or ref[0] in "JH" or ref.startswith("FID"):
                continue
            big = re.match(r"^(U\d|L\d|Q1|D[126]|F1|R1|R10|R22)$", ref)
            self.rect(p["box"], RULE if not big else GREY, None,
                      0.3 if not big else 0.45)
            if big:
                bx = (p["box"][0] + p["box"][2]) / 2
                by = (p["box"][1] + p["box"][3]) / 2
                x, y = self.pt(bx, by)
                self.text(x, y - 0.75, ref, 5.4, color=GREY)
        # mounting holes
        for ref in ("H1", "H2", "H3", "H4"):
            x, y = self.pt(*P_[ref]["at"])
            c.setStrokeColor(INK)
            c.setLineWidth(0.7)
            c.setFillColor(colors.white)
            c.circle(x * mm, y * mm, 1.6 * mm, stroke=1, fill=1)
            self.line([(x - 2.6, y), (x + 2.6, y)], width=0.25, color=GREY)
            self.line([(x, y - 2.6), (x, y + 2.6)], width=0.25, color=GREY)
        # connectors
        for ref in ("J1", "J2", "J3", "J4", "J5", "J6"):
            p = P_[ref]
            self.rect(p["box"], ACCENT, colors.HexColor("#DDEBE7"), 0.8)
            for num, (px, py) in p["pads"].items():
                if not num.isdigit():
                    continue
                x, y = self.pt(px, py)
                r = 0.38 if ref in ("J5", "J6") else 0.75
                if num == "1":
                    self.dot(x, y, r, ACCENT)
                else:
                    c.setStrokeColor(ACCENT)
                    c.setLineWidth(0.5)
                    c.setFillColor(colors.white)
                    c.circle(x * mm, y * mm, r * mm, stroke=1, fill=1)
        for ref, (dx, dy) in {"J1": (0, 8.3), "J2": (8.0, 0), "J3": (0, 8.3),
                              "J4": (0, -4.2), "J5": (0, -5.6),
                              "J6": (0, -5.6)}.items():
            b = P_[ref]["box"]
            x, y = self.pt((b[0] + b[2]) / 2 + dx, (b[1] + b[3]) / 2 + dy)
            self.text(x, y - 0.85, ref, 7, FB, ACCENT)
        # dimensions
        hx = [P_[r]["at"][0] for r in ("H1", "H2")]
        hy = [P_[r]["at"][1] for r in ("H1", "H3")]
        self.dim_h(hx[0], hx[1], 4.0, f"{hx[1] - hx[0]:.1f}")
        self.dim_h(0, BOARD_W, 10.0, f"{BOARD_W:.1f}")
        self.dim_v(hy[0], hy[1], 4.0, f"{hy[1] - hy[0]:.1f}")
        self.dim_v(0, BOARD_H, 10.0, f"{BOARD_H:.1f}")
        # notes on the right
        x, y = self.pt(*P_["H2"]["at"])
        self.line([(x + 1.3, y + 1.0), (x + 7, y + 4.5), (x + 9, y + 4.5)],
                  width=0.35)
        self.text(x + 10, y + 3.7, "4 × Ø3.2 hole for M3,", 6.8, align="l")
        self.text(x + 10, y + 0.7, f"{hx[0]:.1f} mm from each edge", 6.8,
                  align="l")
        xr, yr = self.pt(BOARD_W, BOARD_H)
        self.line([(xr - 0.5, yr + 0.5), (xr + 7, yr + 5), (xr + 9, yr + 5)],
                  width=0.35)
        self.text(xr + 10, yr + 4.2, "Corner radius 2.0", 6.8, align="l")
        xl, yl = self.pt(0, BOARD_H)
        self.dot(xl - 14.5, yl - 5.6, 0.75, ACCENT)
        self.text(xl - 12.5, yl - 6.4, "Pin 1", 6.8, align="l")
        self.text(self.X0 + BOARD_W / 2, yl - 6.4,
                  "Top view, component side.  Dimensions in millimetres.",
                  6.8, color=GREY)


# ---------------------------------------------------------------------------
# Page furniture
# ---------------------------------------------------------------------------
class NumberedCanvas(rl_canvas.Canvas):
    """Draws 'Page n of N' once the page count is known."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._pages = []

    def showPage(self):
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._pages)
        for state in self._pages:
            self.__dict__.update(state)
            self.setFont(F, 7.4)
            self.setFillColor(GREY)
            self.drawRightString(PAGE_W - MARGIN, 10.5 * mm,
                                 f"Page {self._pageNumber} of {total}")
            super().showPage()
        super().save()


def _footer(c):
    c.setStrokeColor(RULE)
    c.setLineWidth(0.5)
    c.line(MARGIN, 14 * mm, PAGE_W - MARGIN, 14 * mm)
    c.setFont(F, 7.4)
    c.setFillColor(GREY)
    c.drawString(MARGIN, 10.5 * mm,
                 f"Solar2S datasheet, revision {DOC_REV}, {DOC_DATE}")


def cover_page(c, doc):
    c.saveState()
    band = 33 * mm
    c.setFillColor(ACCENT)
    c.rect(0, PAGE_H - band, PAGE_W, band, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont(FB, 30)
    c.drawString(MARGIN, PAGE_H - 17.5 * mm, "Solar2S")
    c.setFont(F, 11.5)
    c.drawString(MARGIN, PAGE_H - 25.5 * mm,
                 "2S Li-ion solar charger with fuel gauge, solar power monitor "
                 "and 5 V output")
    c.setFont(FB, 9)
    c.drawRightString(PAGE_W - MARGIN, PAGE_H - 12 * mm, "DATASHEET")
    c.setFont(F, 8.4)
    c.drawRightString(PAGE_W - MARGIN, PAGE_H - 16.6 * mm,
                      f"Board revision {BOARD_REV}")
    _footer(c)
    c.restoreState()


def normal_page(c, doc):
    c.saveState()
    c.setFont(FB, 10)
    c.setFillColor(ACCENT)
    c.drawString(MARGIN, PAGE_H - 13 * mm, "Solar2S")
    c.setFont(F, 7.6)
    c.setFillColor(GREY)
    c.drawRightString(PAGE_W - MARGIN, PAGE_H - 13 * mm,
                      f"Board revision {BOARD_REV}")
    c.setStrokeColor(ACCENT)
    c.setLineWidth(0.9)
    c.line(MARGIN, PAGE_H - 15.5 * mm, PAGE_W - MARGIN, PAGE_H - 15.5 * mm)
    _footer(c)
    c.restoreState()


# ---------------------------------------------------------------------------
# Content
# ---------------------------------------------------------------------------
def build_story(jpeg, parts):
    s = [NextPageTemplate("normal")]

    # ------------------------------------------------------------ cover ----
    left = [H1("Features")] + bullets([
        "MPPT solar charger for 2-cell (2S) Li-ion packs: 1.54 A, 8.15 V",
        "For 12 V panels: the panel is held at 17.9 V at the input terminal",
        "Fuel gauge on I²C (0x36): state of charge, capacity, voltage, current, "
        "time to empty and time to full",
        "Solar power monitor on I²C (0x40): panel voltage, current and power",
        "5 V output: 1.8 A continuous, 2 A peak",
        "Low-battery cut-off: 5 V off below 6.02 V, on again above 6.55 V",
        "3.3 V rail for I²C devices, 45 mA available",
        "Alert output from the fuel gauge (open drain, active low)",
        "Six-pin 2.54 mm host header and two Qwiic / STEMMA QT sockets",
        "7 A battery fuse and 24 V input surge clamp",
        "Charging, full and 5 V indicator LEDs",
        "100 mm × 70 mm, two layers, four M3 mounting holes",
        "ESP32 Arduino / PlatformIO library with five examples",
    ])
    right = [H1("Applications")] + bullets([
        "Off-grid sensor nodes",
        "Weather stations",
        "Trail and wildlife cameras",
        "Remote data loggers",
        "Outdoor ESP32 and other 3.3 V microcontroller projects",
    ]) + [H1("Description"), P(
        "The Solar2S board charges a 2-cell Li-ion pack from a 12 V solar panel, "
        "measures the pack and the panel, and supplies a regulated 5 V output "
        "from the pack."), P(
        "A CN3722 buck charger holds the panel near its maximum-power voltage "
        "while it charges the pack at up to 1.54 A to 8.15 V. A MAX17261 fuel "
        "gauge and an INA226 power monitor share one I²C bus, which is brought "
        "out on a six-pin header and two Qwiic sockets."), P(
        "The 5 V converter switches off when the pack falls to 6.02 V (3.0 V "
        "per cell) and restarts at 6.55 V, so a load cannot run the pack flat."),
        P("The pack must have its own protection circuit (BMS). The board does "
          "not balance cells and does not sense battery temperature.")]
    gap = 8
    colw = (CONTENT_W - gap * mm) / 2
    cols = Table([[left, "", right]], colWidths=[colw, gap * mm, colw])
    cols.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                              ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                              ("TOPPADDING", (0, 0), (-1, -1), 0),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    s.append(cols)
    s.append(Spacer(1, 5 * mm))

    class Hero(Flowable):
        w = 128.0

        def wrap(self, aw, ah):
            return CONTENT_W, self.w * BOARD_H / BOARD_W * mm

        def draw(self):
            self.canv.drawImage(jpeg, (CONTENT_W - self.w * mm) / 2, 0,
                                self.w * mm, self.w * BOARD_H / BOARD_W * mm)

    s.append(Hero())
    s.append(P("Top view of board revision v1.0, rendered from the design files. "
               "The picture leaves out the inductors L1 and L2.",
               "caption"))
    s.append(note_box(
        "<b>How to read the values in this document.</b> Typical values are "
        "calculated from the fitted part values and the part datasheets. "
        "Minimum and maximum values are the pass limits of the bench test plan, "
        "which allow for part tolerances. Board revision v1.0 has not been "
        "characterised yet, so none of the values is a measured result."))
    s.append(PageBreak())

    # --------------------------------------------- block diagram, description
    s.append(H1("Functional block diagram"))
    s.append(BlockDiagram())
    s.append(P("Figure 1. Functional block diagram", "caption"))

    s.append(H1("Functional description"))
    s.append(H2("Solar input and charger"))
    s.append(P(
        "Panel current enters at J1, passes the 10 mΩ shunt R22 and the "
        "blocking diode D1, and feeds the CN3722 buck charger (U1 with Q1, D2 "
        "and L1). D6 clamps voltage spikes on the input. When the input falls "
        "to the maximum-power set-point, the charger reduces its charge "
        "current to hold the input there. The set-point is 17.5 V at the "
        "charger, which is about 17.9 V at J1. A panel that cannot supply the "
        "full charge current is therefore kept near its best operating voltage."))
    s.append(P(
        "Charging has three phases. Below about 5.4 V the pack is trickle "
        "charged at 0.23 A. Above that it is charged at 1.54 A until it reaches "
        "8.15 V, and then held at 8.15 V while the current falls. Charging ends "
        "when the current has fallen to about 0.15 A, and starts again when "
        "the pack has dropped to about 7.8 V. D1 stops the pack from "
        "discharging into the panel at night."))
    s.append(H2("Battery path and fuel gauge"))
    s.append(P(
        "The pack connects at J2. Its positive lead passes the 7 A fuse F1 to "
        "the VBAT node, which is the charger output and the supply for both "
        "regulators. Its negative lead returns to system ground through the "
        "10 mΩ sense resistor R10. The MAX17261 (U2) measures the voltage "
        "across R10 and the pack voltage, and calculates state of charge with "
        "its ModelGauge m5 EZ algorithm. The only setting it needs is the cell "
        "capacity. The gauge counts only the current that flows through R10, "
        "so connect every load to the board's GND (J3 or J4) and never "
        "directly to the pack's negative lead."))
    s.append(H2("Solar monitor"))
    s.append(P(
        "The INA226 (U5) measures the voltage across R22 and the panel "
        "voltage on the charger side of R22. It draws 0.33 mA while it "
        "measures and can be put to sleep over I²C. The library does this "
        "just before the low-battery cut-off."))
    s.append(H2("5 V output and low-battery cut-off"))
    s.append(P(
        "The LMR33620 buck converter (U4 with L2) supplies 5 V to J3 and to "
        "J4 pin 1 from the VBAT node. A divider on its enable pin switches it "
        "off when VBAT falls below 6.02 V and on again above 6.55 V. The load "
        "is supplied from the same node that the charger feeds, so while the "
        "panel is producing, the load is powered by the panel first and by the "
        "pack for the remainder."))
    s.append(H2("3.3 V rail"))
    s.append(P(
        "The MCP1703A regulator (U3) supplies the fuel gauge, the solar "
        "monitor and the I²C pull-ups, and is brought out on J4 pin 3 and on "
        "pin 2 of J5 and J6. Heat in U3 limits the external load to about "
        "45 mA in total. This rail stays on below the low-battery cut-off."))
    s.append(PageBreak())

    # ------------------------------------------------------------ ratings --
    s.append(H1("Absolute maximum ratings"))
    s.append(P("Stress above these limits can damage the board. They are "
               "limits for survival, not for operation."))
    s.append(table(
        ["Parameter", "Min", "Max", "Unit"],
        [["Voltage at J1, + to −, continuous <super>(1)</super>", "0", "24", "V"],
         ["Voltage at J2, + to − <super>(2)</super>", "0", "16", "V"],
         ["Current through J2, continuous <super>(3)</super>", "", "3", "A"],
         ["Current from J4 pin 1 (5 V) <super>(4)</super>", "", "1", "A"],
         ["External load on the 3.3 V rail: J4 pin 3, J5 and J6 in total "
          "<super>(5)</super>", "", "45", "mA"],
         ["Voltage at SDA, SCL and ALRT <super>(6)</super>", "−0.3", "3.6", "V"],
         ["Temperature of the board and of any part <super>(7)</super>", "−25",
          "85", "°C"]],
        [126, 16, 16, 16], center_from=1))
    s.append(Spacer(1, 2 * mm))
    for t in [
        "(1) 24 V is the working voltage of the surge clamp D6, which starts "
        "to conduct at 26.7 V or above. The charger IC (U1) is rated 30 V "
        "absolute maximum.",
        "(2) Limit of the 3.3 V regulator U3, whose input is rated for 16 V "
        "in operation.",
        "(3) Contact rating of the JST XH connector. The fuse F1 is 7 A and "
        "protects the board's copper, not the connector.",
        "(4) Limit of the trace to J4. Take larger currents from J3.",
        "(5) Thermal limit of U3 in its SOT-23 package at a pack voltage of "
        "8.3 V.",
        "(6) The solar monitor's SCL pin is rated to its supply voltage plus "
        "0.3 V.",
        "(7) Lowest-rated parts: J2 is rated −25 °C to +85 °C, and the "
        "charger IC, the fuel gauge and the X5R capacitors to +85 °C. Not "
        "verified by test.",
    ]:
        s.append(P(t, "small"))
    s.append(Spacer(1, 2 * mm))
    s.append(note_box(
        "<b>No reverse-polarity protection.</b> Neither J1 nor J2 is protected "
        "against a reversed connection. A reversed panel is likely to destroy "
        "the solar monitor U5. Check polarity with a meter before connecting "
        "a panel or a pack. Do not apply an external voltage to J3, to J4 "
        "pin 1 or to any 3.3 V pin."))

    s.append(H1("Recommended operating conditions"))
    s.append(table(
        ["Parameter", "Min", "Nom", "Max", "Unit"],
        [["Panel open-circuit voltage", "", "", "22", "V"],
         ["Panel maximum-power voltage (Vmp) <super>(1)</super>", "17", "17.5",
          "18", "V"],
         ["Panel power for the full charge current <super>(2)</super>", "14",
          "", "", "W"],
         ["Pack voltage (2S Li-ion, NMC or LiCoO<sub>2</sub>)", "6.0", "7.4",
          "8.4", "V"],
         ["Charge current the pack must accept", "1.64", "", "", "A"],
         ["Charge voltage the pack must accept", "8.30", "", "", "V"],
         ["Load on the 5 V output, continuous", "0", "", "1.8", "A"],
         ["Load on the 5 V output for charging to finish <super>(3)</super>",
          "", "", "0.15", "A"],
         ["External load on the 3.3 V rail", "0", "", "45", "mA"],
         ["Logic level of the I²C host", "", "3.3", "", "V"],
         ["Ambient temperature while charging <super>(4)</super>", "0", "",
          "45", "°C"]],
        [110, 16, 16, 16, 16], center_from=1))
    s.append(Spacer(1, 2 * mm))
    for t in [
        "(1) For a panel with a different Vmp, change R4 (section "
        "“Changing the set-points”).",
        "(2) 12.6 W into the pack at an estimated charger efficiency of 90 %. "
        "A smaller panel works; the charger reduces the charge current to "
        "match it.",
        "(3) The load shares the battery node with the charger. A load above "
        "about 0.15 A while the panel is producing can keep the charge "
        "current above the end-of-charge level, so the FULL LED does not "
        "light. The pack is still held at 8.15 V.",
        "(4) Typical range for Li-ion packs; use the pack's own limits. The "
        "board has no battery temperature cut-off.",
    ]:
        s.append(P(t, "small"))
    s.append(PageBreak())

    # ------------------------------------------------------- electrical ----
    s.append(H1("Electrical characteristics"))
    s.append(P("At 25 °C. Typical values are calculated; minimum and maximum "
               "values are the test-plan limits (docs/TEST_PLAN.md). None is a "
               "measured result."))
    W6 = [58, 56, 15, 15, 15, 15]
    s.append(table(
        ["Parameter", "Conditions", "Min", "Typ", "Max", "Unit"],
        ["Solar input and charger",
         ["Charge voltage", "Constant-voltage phase, at VBAT", "8.00", "8.15",
          "8.30", "V"],
         ["Charge current", "Constant-current phase", "1.44", "1.54", "1.64",
          "A"],
         ["Trickle charge current", "Pack below the trickle threshold", "0.12",
          "0.23", "0.32", "A"],
         ["Trickle threshold", "66.7 % of the charge voltage", "", "5.4", "",
          "V"],
         ["End-of-charge current", "", "", "0.15", "", "A"],
         ["Recharge threshold", "Pack voltage falling after end of charge", "",
          "7.8", "", "V"],
         ["Maximum-power set-point", "At J1, input power limited", "17.0",
          "17.9", "18.7", "V"],
         ["", "At the charger input (C1, C2)", "16.8", "17.5", "18.2", "V"],
         ["Minimum input voltage for the charger", "Operating range of U1",
          "7.5", "", "", "V"],
         ["Input current at J1", "Full charge current, input at the "
          "set-point", "", "0.8", "", "A"],
         ["Charger switching frequency", "", "240", "300", "360", "kHz"],
         ["Current back into the panel", "J1 unpowered, 7.4 V at J2", "", "",
          "0.1", "mA"],
         "5 V output",
         ["Output voltage", "No load, VBAT = 7.4 V", "4.92", "5.02", "5.11",
          "V"],
         ["", "1.85 A load, VBAT = 6.3 V to 7.4 V", "4.85", "", "5.11", "V"],
         ["Output current", "Continuous", "", "", "1.8", "A"],
         ["", "Short peaks, pack well above the cut-off", "", "", "2.0", "A"],
         ["Converter current limit", "U4 datasheet minimum", "1.95", "", "",
          "A"],
         ["Efficiency", "1 A load, VBAT = 7.4 V", "", "90", "", "%"],
         ["Output ripple", "1 A load, 20 MHz bandwidth", "", "", "50",
          "mV p-p"],
         ["Switching frequency", "", "340", "400", "460", "kHz"],
         ["Cut-off threshold", "VBAT falling", "5.85", "6.02", "6.20", "V"],
         ["Turn-on threshold", "VBAT rising", "6.38", "6.55", "6.70", "V"],
         ["Cut-off hysteresis", "", "0.40", "0.53", "0.65", "V"],
         "3.3 V rail",
         ["Output voltage", "VBAT = 7.4 V", "3.23", "3.30", "3.37", "V"],
         "Current drawn from the pack, panel dark",
         ["5 V output on", "No load, pack full", "", "1 to 2", "", "mA"],
         ["5 V output off", "Below the cut-off, solar monitor asleep", "",
          "0.3", "", "mA"],
         ["", "Below the cut-off, solar monitor measuring", "", "0.65", "",
          "mA"],
         "I²C interface",
         ["Fuel gauge address", "MAX17261, 7-bit", "", "0x36", "", ""],
         ["Solar monitor address", "INA226, 7-bit", "", "0x40", "", ""],
         ["SCL clock frequency", "", "", "", "400", "kHz"],
         ["Pull-up resistors, SDA and SCL", "To the 3.3 V rail (R14, R15)", "",
          "4.7", "", "kΩ"],
         ["Pull-up resistor, ALRT", "To the 3.3 V rail (R16)", "", "10", "",
          "kΩ"],
         ],
        W6, center_from=2))
    s.append(Spacer(1, 2 * mm))
    s.append(P(
        "The pack currents with the panel dark are estimates from the part "
        "datasheets. The sleep current of the charger IC's supply pin is not "
        "specified and adds to them. At 0.3 mA a 3000 mAh pack loses about "
        "7 % of its charge per month, so unplug the pack for storage.",
        "small"))
    s.append(PageBreak())


    # ------------------------------------------------------- connectors ----
    s.append(H1("Connectors and pin functions"))
    s.append(BoardCallouts(jpeg))
    s.append(P("Figure 2. Connectors, indicators and main parts", "caption"))
    s.append(table(
        ["Connector", "Pin", "Name", "Function"],
        ["J1  Solar input: Phoenix Contact 1729128 screw terminal, 5.08 mm",
         ["J1", "1", "+", "Panel positive. Marked + on the board."],
         ["", "2", "−", "Panel negative, system ground."],
         "J2  Battery: JST B2B-XH-A, 2.5 mm. Mating housing XHP-2",
         ["J2", "1", "+", "Pack positive, to the fuse F1. Marked + on the "
          "board."],
         ["", "2", "−", "Pack negative. This is not system ground: the 10 mΩ "
          "sense resistor R10 sits between this pin and ground."],
         "J3  5 V output: Phoenix Contact 1729128 screw terminal, 5.08 mm",
         ["J3", "1", "+", "5 V output. Marked + on the board."],
         ["", "2", "−", "System ground."],
         "J4  Host header: 1 × 6 pin header, 2.54 mm",
         ["J4", "1", "5V", "5 V output, 1 A maximum. Off below the "
          "low-battery cut-off."],
         ["", "2", "GND", "System ground."],
         ["", "3", "3V3", "3.3 V output from the board's regulator. Never "
          "connect it to another 3.3 V supply."],
         ["", "4", "SDA", "I²C data, pulled up to 3.3 V through 4.7 kΩ."],
         ["", "5", "SCL", "I²C clock, pulled up to 3.3 V through 4.7 kΩ."],
         ["", "6", "ALRT", "Fuel-gauge alert. Open drain, active low, pulled "
          "up to 3.3 V through 10 kΩ."],
         "J5, J6  Qwiic / STEMMA QT sockets: JST SM04B-SRSS-TB, 1.0 mm. "
         "Wired in parallel",
         ["J5, J6", "1", "GND", "System ground (black wire of a Qwiic cable)."],
         ["", "2", "3V3", "3.3 V output from the board's regulator (red). "
          "See section “Connecting a host”."],
         ["", "3", "SDA", "I²C data (blue)."],
         ["", "4", "SCL", "I²C clock (yellow)."]],
        [22, 12, 16, 124], upper=False))
    s.append(Spacer(1, 2 * mm))
    s.append(P(
        "J1 and J3 accept wire from 0.14 mm² to 1.5 mm² (26 to 16 AWG). Strip "
        "6 mm and tighten to 0.5 to 0.6 Nm with a 0.6 mm × 3.5 mm slotted "
        "screwdriver. Pin 1 of J5 and J6 is at the left when the socket "
        "opening faces you.", "small"))

    s.append(PageBreak())

    s.append(H1("Indicators and alert output"))
    s.append(table(
        ["LED", "Marking", "Colour", "Meaning when lit"],
        [["D3", "CHG", "Red", "The charger is charging the pack."],
         ["D4", "FULL", "Green", "Charging has finished."],
         ["D5", "5V", "Blue", "The 5 V output is on."]],
        [22, 22, 22, 108]))
    s.append(Spacer(1, 2 * mm))
    s.append(P(
        "D3 and D4 are both off when the panel gives too little voltage for "
        "the charger to run. The ALRT pin is driven by the fuel gauge only. "
        "It goes low, and stays low, while an enabled alert condition is "
        "true: state of charge, pack voltage, current or temperature beyond "
        "a threshold, or each 1 % change in state of charge. The thresholds "
        "are set over I²C. The pin can wake an ESP32 from deep sleep."))

    # ------------------------------------------------------- mechanical ----
    s.append(KeepTogether([
        H1("Mechanical data"),
        MechDrawing(parts),
        P("Figure 4. Board outline, mounting holes and connector positions. "
          "Scale 1:1 when printed at 100 %.", "caption")]))
    j = {r: parts[r]["pads"] for r in ("J1", "J2", "J3", "J4")}

    def xy(p):
        return f"{p[0]:.2f}, {p[1]:.2f}"

    s.append(table(
        ["Item", "Position (x, y) <super>(1)</super>", "Notes"],
        [["Board", "", "100.0 × 70.0 mm, 1.6 mm thick, two layers, corner "
          "radius 2.0 mm"],
         ["Mounting holes", "4, 4;  96, 4;  4, 66;  96, 66", "Ø3.2 mm for M3"],
         ["J1 pin 1 (+)", xy(j["J1"]["1"]), "Pin 2 is 5.08 mm below."],
         ["J2 pin 1 (+)", xy(j["J2"]["1"]), "Pin 2 is 2.50 mm below."],
         ["J3 pin 1 (+)", xy(j["J3"]["1"]), "Pin 2 is 5.08 mm above."],
         ["J4 pin 1 (5V)", xy(j["J4"]["1"]), "Pins 2 to 6 follow at 2.54 mm "
          "to the right."],
         ["J6, J5 centre", f"{parts['J6']['at'][0]:.1f}, "
          f"{parts['J6']['at'][1]:.1f};  {parts['J5']['at'][0]:.1f}, "
          f"{parts['J5']['at'][1]:.1f}", "Openings face the bottom edge."],
         ["Height above the board", "", "About 10 mm: screw terminals J1 and "
          "J3, inductors L1 and L2"],
         ["Below the board", "", "Through-hole pins only, about 2 mm"]],
        [38, 50, 86]))
    s.append(Spacer(1, 2 * mm))
    s.append(P("(1) In millimetres from the top-left corner of the board as "
               "drawn in Figure 4, x to the right and y downwards.", "small"))

    s.append(PageBreak())

    # ------------------------------------------------------ application ----
    s.append(H1("Application information"))
    s.append(KeepTogether([H2("Typical connection"), TypicalApp(),
                           P("Figure 3. Typical connection. J4 pin 3 (3.3 V) "
                             "stays unconnected when the host has its own "
                             "3.3 V regulator.", "caption")]))
    s.append(H2("Order of connection"))
    s.append(P(
        "Connect the pack first and the panel second. Disconnect the panel "
        "before unplugging the pack: the charger IC must not have the battery "
        "connected or removed while it is running."))
    s.append(H2("Choosing the panel"))
    s.append(P(
        "Use a 12 V panel: Vmp of 17 V to 18 V and an open-circuit voltage of "
        "22 V or less. Do not use 24 V panels. Full charge current needs "
        "about 14 W from the panel. A smaller panel charges more slowly, and "
        "a larger one gives the full current in weaker light. The charger "
        "sets the input current, which is about 0.8 A at most, so the "
        "panel's rated current is not a limit."))
    s.append(H2("Choosing the battery"))
    s.extend(bullets([
        "Use a 2S Li-ion pack (NMC or LiCoO<sub>2</sub>, 7.4 V nominal) with "
        "its own protection BMS for over-charge, over-discharge and short "
        "circuit. The board does not protect or balance individual cells.",
        "The pack must accept a charge current of 1.64 A and a charge voltage "
        "of 8.30 V.",
        "Connect the pack's main power lead, not its balance plug. JST XH has "
        "no polarity standard, so check the lead against the + and − marks "
        "at J2.",
        "LiFePO<sub>4</sub> packs are not suitable without changing R2, R3 "
        "and the fuel-gauge model in the firmware.",
        "Charge only within the pack's temperature range.",
    ]))
    s.append(H2("Connecting a host"))
    s.append(P(
        "Use a host with 3.3 V logic. The board has the I²C pull-ups, so add "
        "none. The table shows the connection to an ESP32 through J4."))
    s.append(table(
        ["J4 pin", "Name", "ESP32", "Notes"],
        [["1", "5V", "5V or VIN", "Optional: powers the host from the board. "
          "Leave it open if the host has its own supply."],
         ["2", "GND", "GND", "Always needed."],
         ["3", "3V3", "Not connected", "Do not join it to the host's 3.3 V "
          "pin: that ties two regulator outputs together."],
         ["4", "SDA", "GPIO 21", "Any pin works; pass it to begin()."],
         ["5", "SCL", "GPIO 22", "Any pin works; pass it to begin()."],
         ["6", "ALRT", "Any input", "Optional. Needed only for alerts and "
          "wake from deep sleep."]],
        [16, 16, 30, 112]))
    s.append(Spacer(1, 2.5 * mm))
    s.append(note_box(
        "<b>Qwiic cables and hosts with their own 3.3 V.</b> Pin 2 of J5 and "
        "J6 is connected directly to the board's 3.3 V rail. Most "
        "microcontroller boards also put their own 3.3 V on their Qwiic "
        "socket, so a standard cable joins the two regulators. For such a "
        "host, remove the red wire from the cable. Sensors that take their "
        "power from the socket need no change."))
    s.append(PageBreak())

    # --------------------------------------------------------- firmware ----
    s.append(H1("Firmware"))
    s.append(P(
        "The Solar2S library (Arduino IDE and PlatformIO, MIT licence) is in "
        "the repository under <font name='Courier'>Solar2S/</font>. It runs on "
        "any ESP32 with Arduino core 2.x or 3.x. It configures the fuel gauge "
        "after a power loss, keeps the gauge's learned battery data in flash, "
        "adds up the solar energy per day, and handles alerts and wake from "
        "deep sleep. The only setting it needs is the capacity of one cell."))
    code = (
        "#include <Solar2S.h>\n"
        "Solar2S battery;\n"
        "\n"
        "void setup() {\n"
        "  Serial.begin(115200);\n"
        "  Solar2SConfig cfg;\n"
        "  cfg.cellCapacity_mAh = 3000;        // capacity of ONE cell\n"
        "  battery.begin(Wire, 21, 22, cfg);   // SDA, SCL\n"
        "}\n"
        "\n"
        "void loop() {\n"
        "  battery.update();\n"
        "  Serial.printf(\"%.1f %%  %.2f V  %.0f mA  %.2f W solar\\n\",\n"
        "                battery.stateOfCharge(), battery.packVoltage(),\n"
        "                battery.averageCurrent_mA(), battery.panelPower_W());\n"
        "  delay(1000);\n"
        "}")
    box = Table([[Preformatted(code, ST["code"])]], colWidths=[CONTENT_W])
    box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), GROUP_FILL),
                             ("BOX", (0, 0), (-1, -1), 0.4, RULE),
                             ("LEFTPADDING", (0, 0), (-1, -1), 8),
                             ("TOPPADDING", (0, 0), (-1, -1), 6),
                             ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    s.append(box)
    s.append(Spacer(1, 3 * mm))
    s.append(table(
        ["Call", "Returns"],
        [["stateOfCharge()", "State of charge, 0 to 100 %"],
         ["packVoltage(), cellVoltage()", "Volts. The pack value is both "
          "cells."],
         ["current_mA(), averageCurrent_mA()", "Battery current. Positive "
          "means charging."],
         ["remaining_mAh(), fullCapacity_mAh()", "Charge left, and what a "
          "full charge holds (learned over time)"],
         ["timeToEmpty_s(), timeToFull_s()", "Seconds until the 5 V output "
          "cuts off, or until the pack is full"],
         ["panelVoltage(), panelCurrent_mA(), panelPower_W()", "What the "
          "panel is delivering now"],
         ["solarEnergyToday_Wh()", "Energy harvested today"],
         ["setSocAlert(), setVoltageAlert(), setCurrentAlert(), "
          "setTemperatureAlert()", "Set the thresholds for the ALRT pin"]],
        [78, 96]))
    s.append(Spacer(1, 2 * mm))
    s.append(P("The examples are BasicReadings, AlertInterrupt, "
               "LowBatteryDeepSleep, SolarStats and WebDashboard. The library's "
               "README lists every call.", "small"))

    s.append(H2("Resolution and range of the readings"))
    s.append(table(
        ["Quantity", "Measured by", "Resolution", "Range"],
        [["Battery current", "MAX17261 across R10 (10 mΩ, 1 %)", "156.25 µA",
          "±5.12 A"],
         ["Battery capacity", "MAX17261", "0.5 mAh", ""],
         ["Cell voltage (average of the two cells)", "MAX17261", "78.125 µV",
          ""],
         ["Time to empty, time to full", "MAX17261", "5.625 s", ""],
         ["Temperature", "MAX17261 internal sensor", "1/256 °C",
          "Chip temperature, not pack temperature"],
         ["Panel current", "INA226 across R22 (10 mΩ, 1 %)", "250 µA",
          "0 to 8 A"],
         ["Panel voltage", "INA226, on the charger side of R22", "1.25 mV",
          "0 to 36 V"]],
        [56, 58, 24, 36]))
    s.append(Spacer(1, 2 * mm))
    s.append(P(
        "Test-plan limits against a multimeter: pack voltage within ±0.08 V, "
        "panel voltage within ±0.1 V, panel current within ±3 % or ±5 mA.",
        "small"))

    s.append(PageBreak())

    # ------------------------------------------------------- set-points ----
    s.append(H1("Changing the set-points"))
    s.append(table(
        ["Set-point", "Parts", "Equation", "As fitted"],
        [["Charge current", "R1", "I = 0.2 V / R1. Keep it at or below 2.5 A "
          "with the fitted parts.", "0.13 Ω: 1.54 A"],
         ["Charge voltage", "R2, R3", "V = 2.416 V × (1 + R2 / R3)",
          "24.9 kΩ, 10.5 kΩ: 8.15 V"],
         ["Maximum-power voltage", "R4, R5", "R4 = R5 × (V / 1.04 V − 1), where "
          "V is the set-point at the charger input, about 0.4 V below the "
          "panel terminal",
          "158 kΩ, 10 kΩ: 17.5 V"],
         ["5 V cut-off", "R17, R18", "On = 1.231 V × (1 + R17 / R18); off is "
          "8.1 % lower", "432 kΩ, 100 kΩ: 6.55 V, 6.02 V"]],
        [34, 18, 74, 48]))

    # ------------------------------------------------------ limitations ----
    s.append(H1("Known limitations of board revision v1.0"))
    s.extend(bullets([
        "<b>No battery temperature sensing.</b> The charger never stops for "
        "temperature. Charge only within the pack's rated range and rely on "
        "the pack's BMS.",
        "<b>No reverse-polarity protection</b> at J1 or J2.",
        "<b>No cell balancing</b> and no per-cell protection. The pack needs "
        "its own BMS.",
        "<b>The 3.3 V rail stays on below the cut-off.</b> The Qwiic sockets "
        "and the I²C pull-ups remain powered, and the pack keeps discharging "
        "at about 0.3 mA (estimated).",
        "<b>Qwiic pin 2 is tied to the 3.3 V rail.</b> A host with its own "
        "3.3 V on its Qwiic socket needs a cable without the red wire.",
        "<b>The load shares the battery node.</b> A load above about 0.15 A "
        "while the panel is producing can prevent the end of charge from "
        "being detected.",
        "<b>Little current margin near the cut-off.</b> The converter's "
        "current limit can be as low as 1.95 A, so plan on 1.8 A continuous.",
        "<b>Input surges.</b> D6 reduces the risk from spikes on long panel "
        "cables but cannot keep every surge below the charger IC's 30 V "
        "rating.",
        "<b>No test points.</b> Measure at J4 and on component pads.",
    ]))
    s.append(Spacer(1, 1.5 * mm))
    s.append(P("docs/NEXT_REVISION.md in the repository lists these items "
               "with the changes planned for the next revision.", "small"))

    s.append(H1("Related documents"))
    s.append(table(
        ["Document", "Contents"],
        [["docs/Solar2S_schematic.pdf", "Five-sheet schematic of the board as "
          "built"],
         ["docs/TEST_PLAN.md", "Bench test procedure with pass limits and a "
          "results sheet"],
         ["solar_2s_pcb/README.md", "Design notes, ordering, parts and "
          "bring-up"],
         ["Solar2S/README.md", "Library reference and examples"],
         ["docs/datasheets/", "Datasheets of every part on the board"]],
        [60, 114]))

    s.append(H1("Document history"))
    s.append(table(
        ["Revision", "Date", "Changes"],
        [[DOC_REV, DOC_DATE, f"First issue, for board revision {BOARD_REV}. "
          "All values calculated; none measured."]],
        [22, 34, 118]))
    return s


def main():
    register_fonts()
    make_styles()
    parts = load_board()

    # The picture goes in as a JPEG so the PDF stays small.
    img = PILImage.open(HERO).convert("RGBA")
    flat = PILImage.new("RGB", img.size, "white")
    flat.paste(img, mask=img.getchannel("A"))
    tmp = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False)
    tmp.close()
    flat.save(tmp.name, quality=90, optimize=True)

    doc = BaseDocTemplate(
        OUT, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN,
        title="Solar2S datasheet: 2S Li-ion solar charger with fuel gauge, "
              "solar power monitor and 5 V output",
        author="Solar2S project", subject=f"Board revision {BOARD_REV}",
        creator="gen_datasheet.py")
    pad = dict(leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    cover = Frame(MARGIN, 17 * mm, CONTENT_W, PAGE_H - 17 * mm - 36 * mm, **pad)
    normal = Frame(MARGIN, 17 * mm, CONTENT_W, PAGE_H - 17 * mm - 19 * mm, **pad)
    doc.addPageTemplates([PageTemplate("cover", [cover], onPage=cover_page),
                          PageTemplate("normal", [normal], onPage=normal_page)])
    try:
        doc.build(build_story(tmp.name, parts), canvasmaker=NumberedCanvas)
    finally:
        os.unlink(tmp.name)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
