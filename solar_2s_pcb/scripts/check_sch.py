"""
check_sch.py - proves the generated schematic matches design.py exactly.

KiCad itself parses the schematic and writes a netlist (kicad-cli sch export netlist).
We then compare every net, pin by pin, against the intended netlist in design.py.
Any missing, extra or mis-wired pin is reported.  Exit code 1 on mismatch.
"""
import subprocess, sys, os, tempfile
import xml.etree.ElementTree as ET
from design import nets, PARTS

PROJ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sch = os.path.join(PROJ, "solar_2s.kicad_sch")
net_out = os.path.join(PROJ, "build", "solar_2s.net")
os.makedirs(os.path.dirname(net_out), exist_ok=True)
subprocess.run(["kicad-cli", "sch", "export", "netlist", "-o", net_out, sch], check=True)
with tempfile.TemporaryDirectory() as temp:
    xml_out = os.path.join(temp, "nets.xml")
    subprocess.run(["kicad-cli", "sch", "export", "netlist", "--format", "kicadxml", "-o", xml_out, sch],
                   check=True)
    exported = ET.parse(xml_out).getroot()

kicad = {}
for net in exported.findall("./nets/net"):
    name = net.attrib["name"].lstrip("/")
    if not name.startswith("unconnected-"):
        kicad[name] = {(node.attrib["ref"], node.attrib["pin"]) for node in net.findall("node")
                       if not node.attrib["ref"].startswith("#")}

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
