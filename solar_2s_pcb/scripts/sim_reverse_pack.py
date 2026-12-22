#!/usr/bin/env python3
r"""
sim_reverse_pack.py  -  ngspice check of the board v2 pack reverse-polarity circuit (Q3, Q4, R24, R26, R27).

It compares two ways of driving Q3's gate, each with a correct pack, a reversed pack, a pack whose
BMS has locked out, and no pack, with and without the charger running:

  simple   Q3's gate goes to GND through 100 kΩ. This is the textbook circuit. It fails here because
           the charger can power VBAT on its own: Q3 then turns on into a reversed pack.
  sensed   The circuit in design.py. R24 (1 MΩ) holds Q3 off, and Q4 pulls the gate low only while
           the pack side of Q3 is positive. R27 (10 kΩ) lets the charger lift the pack terminal.

    python3 scripts/sim_reverse_pack.py                    # all 14 cases, about 15 minutes
    python3 scripts/sim_reverse_pack.py sensed             # only the cases whose name contains "sensed"
    python3 scripts/sim_reverse_pack.py rev_sunlater       # the case that shows the difference

It needs ngspice on the PATH. Without it the decks are still written to build/sim/, and can be run
in a container, for example:

    docker run --rm -v "<repo>/solar_2s_pcb:/w" -w /w python:3.12-slim-bookworm sh -c \
        "apt-get update -q && apt-get install -y -q ngspice && python3 scripts/sim_reverse_pack.py"

What the model is, and is not:
  * The FETs are first-order (LEVEL 1) models set to the datasheet threshold and on-resistance, with
    the gate capacitances added as fixed capacitors. Switching edges are indicative only.
  * The charger is a current source that follows the CN3722's set-points (0.23 A below 5.43 V,
    1.54 A up to 8.15 V), not a switching model. D2, L1 and R1 are in place because they set what
    happens when VBAT is pulled below ground.
  * The pack is a voltage source with 0.15 Ω. The locked-out pack passes charge current only.
So the results show which way each node goes and roughly how far. They are not measurements.
"""
import os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "build", "sim")

COMMON = """
* board side
Cvbat vbat 0 40u ic={vb0}
Rload vbat 0 50k
D2 0 sw DSCH
L1 sw csp 33u ic=0
R1 csp vbat 0.13
Dsub 0 vbat DSI
* charger: trickle 0.23 A below 5.43 V, 1.54 A up to 8.15 V
Bchg 0 vbat I = {sun} * (V(vbat) < 5.43 ? 0.23 : 1.54) * (V(vbat) > 8.15 ? 0 : (V(vbat) > 8.10 ? (8.15 - V(vbat)) / 0.05 : 1))
* fuse F1 (4 A, 16 mOhm), current probe, gauge shunt
Rf vraw vf1 16m
Vis vf1 vbf 0
R10 batn 0 10m
.model DSCH D(IS=2u N=1.05 RS=0.03 CJO=300p)
.model DSI  D(IS=1e-14 N=1 RS=1)
.model PFET PMOS(LEVEL=1 VTO=-1.8 KP=31 IS=1e-12 RD=3m RS=3m)
.model NFET NMOS(LEVEL=1 VTO=1.6 KP=0.2 IS=1e-13)
.model SWM SW(VT=0.5 VH=0.1 RON=1m ROFF=1G)
Vplug plug 0 PWL(0 0 {tplug} 0 {tplug2} 1)
"""
PACK = {
    "ok":   "Vp vcell batn DC 7.4\nRp vcell vp1 0.15\nSp vp1 vraw plug 0 SWM\n",
    "rev":  "Vp batn vcell DC 7.4\nRp vcell vp1 0.15\nSp vp1 vraw plug 0 SWM\n",
    # BMS in under-voltage lock-out: cells at 5.0 V, only charge current can flow,
    # terminal pulled to 0 V by 300 k
    "uvp":  "Vp vcell batn DC 5.0\nRp vcell vp1 0.15\nDbms vp2 vp1 DSI2\nSp vp2 vraw plug 0 SWM\n"
            "Rvmd vraw batn 300k\n.model DSI2 D(IS=1e-9 N=1 RS=0.05)\n",
    "none": "Rnone vraw batn 1G\n",
}
PROT = {
    "simple": "M3 vbf bg vbat vbat PFET\nCgs3 bg vbat 1.75n\nCgd3 bg vbf 300p\nR24 bg 0 100k\n",
    "sensed": "M3 vbf bg vbat vbat PFET\nCgs3 bg vbat 1.75n\nCgd3 bg vbf 300p\nR24 bg vbat 1Meg\n"
              "M4 bg bdet 0 0 NFET\nCgs4 bdet 0 30p\nCgd4 bg bdet 5p\nR26 vbf bdet 100k\nR27 vbat vbf 10k\n",
}
# name suffix: (pack, charger running, VBAT before the pack is plugged in, what it is)
SCENES = {
    "ok_dark":      ("ok", 0, 0.0, "correct pack, no sun"),
    "ok_sunfirst":  ("ok", 1, 8.1, "correct pack plugged in while charging"),
    "rev_dark":     ("rev", 0, 0.0, "reversed pack, no sun"),
    "rev_sunfirst": ("rev", 1, 8.1, "reversed pack plugged in while charging"),
    "rev_sunlater": ("rev", 1, 0.0, "reversed pack, then sun"),
    "uvp_sun":      ("uvp", 1, 0.0, "locked-out pack, sun"),
    "none_sun":     ("none", 1, 0.0, "no pack, sun"),
}
MEAS = ("vbat_min", "vbat_end", "vgs3_end", "ipack_end", "pq3_avg_last", "i2t")


def deck(name, prot, pack, sun, vb0, tplug=1e-3, tstop=0.4):
    t = tstop * 0.999
    return (f"* {name}\n" + COMMON.format(sun=sun, vb0=vb0, tplug=tplug, tplug2=tplug + 1e-6)
            + PACK[pack] + PROT[prot] + f"""
.tran 2u {tstop} uic
.control
set noaskquit
run
let ip = vis#branch
let pq3 = (v(vbat)-v(vbf))*(-ip)
let vgs3 = v(bg)-v(vbat)
let ip2 = ip*ip
meas tran vbat_min min v(vbat)
meas tran vbat_end find v(vbat) at={t}
meas tran vgs3_end find vgs3 at={t}
meas tran ipack_end find ip at={t}
meas tran pq3_avg_last avg pq3 from={tstop * 0.8} to={t}
meas tran i2t integ ip2 from=0 to={t}
quit
.endc
.end
""")


def main():
    want = sys.argv[1:]
    os.makedirs(OUT, exist_ok=True)
    cases = [(f"{prot}_{sc}", prot, sc) for prot in PROT for sc in SCENES]
    if want:
        cases = [c for c in cases if any(w in c[0] for w in want)]
    for name, prot, sc in cases:
        pack, sun, vb0, _ = SCENES[sc]
        with open(os.path.join(OUT, name + ".cir"), "w", newline="\n") as fo:
            fo.write(deck(name, prot, pack, sun, vb0))
    print(f"{len(cases)} decks written to {os.path.relpath(OUT)}")
    ng = shutil.which("ngspice")
    if not ng:
        print("ngspice not found: decks written, nothing simulated (see the docstring for a container command)")
        return 1
    print("I(J2) is the current from J2 pin 1 into the board. Negative charges a correct pack; with a reversed pack")
    print("a negative current is the pack discharging. P is the heat in Q3 plus R27, averaged over the last 80 ms.")
    print(f"{'case':22} {'scenario':40} {'VBAT min':>9} {'VBAT end':>9} {'Vgs Q3':>8} {'I(J2)':>10} {'P(Q3+R27)':>9} {'fuse i2t':>10}")
    bad = 0
    for name, prot, sc in cases:
        r = subprocess.run([ng, "-b", name + ".cir"], cwd=OUT, capture_output=True, text=True)
        got = {}
        for ln in (r.stdout + r.stderr).splitlines():
            m = re.match(r"\s*(\w+)\s*=\s*([-+0-9.eE]+)", ln)
            if m and m.group(1) in MEAS:
                got[m.group(1)] = float(m.group(2))
        if len(got) < len(MEAS):
            bad += 1
            print(f"{name:22} FAILED: ngspice gave no result (run it by hand in {os.path.relpath(OUT)})")
            continue
        print(f"{name:22} {SCENES[sc][3]:40} {got['vbat_min']:8.2f}V {got['vbat_end']:8.2f}V {got['vgs3_end']:7.2f}V "
              f"{got['ipack_end'] * 1e3:8.2f}mA {got['pq3_avg_last']:8.3f}W {got['i2t']:8.4f}A²s")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
