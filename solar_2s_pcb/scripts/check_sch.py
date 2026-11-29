"""
check_sch.py - proves the generated schematic matches design.py exactly.

KiCad itself parses the schematic and writes a netlist (kicad-cli sch export netlist).
We then compare every net, pin by pin, against the intended netlist in design.py.
Any missing, extra or mis-wired pin is reported.  Exit code 1 on mismatch.
"""
import subprocess, re, sys, os
from design import nets, PARTS

PROJ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sch = os.path.join(PROJ, "solar_2s.kicad_sch")
net_out = os.path.join(PROJ, "build", "solar_2s.net")
os.makedirs(os.path.dirname(net_out), exist_ok=True)
subprocess.run(["kicad-cli", "sch", "export", "netlist", "-o", net_out, sch], check=True,
               capture_output=True)
txt = open(net_out).read()

kicad = {}
for m in re.finditer(r'\(net \(code "?\d+"?\) \(name "([^"]*)"\)(.*?)\)\s*(?=\(net |\)\s*\)\s*$)', txt, re.S):
    name = m.group(1).lstrip("/")
    nodes = set(re.findall(r'\(node \(ref "([^"]+)"\) \(pin "([^"]+)"\)', m.group(2)))
    nodes = {n for n in nodes if not n[0].startswith("#")}   # drop PWR_FLAG pseudo-parts
    if name.startswith("unconnected-") or name.startswith("Net-("):
        if nodes:
            kicad[name] = nodes
        continue
    kicad[name] = nodes

want = {n: set(c) for n, c in nets().items()}
bad = 0
for n, conns in want.items():
    got = kicad.get(n, set())
    if got != conns:
        bad += 1
        print(f"MISMATCH {n}: missing {conns - got}  extra {got - conns}")
for n, got in kicad.items():
    if n not in want and not n.startswith("unconnected-"):
        bad += 1
        print(f"UNEXPECTED NET {n}: {got}")
# every intended-unconnected pin should appear as unconnected (or not at all)
print(f"{len(want)} nets checked, {bad} problems")
sys.exit(1 if bad else 0)
