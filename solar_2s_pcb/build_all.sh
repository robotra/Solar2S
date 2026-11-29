#!/bin/sh
# Rebuild everything from scripts/design.py.  KiCad 7+ must be installed.
set -e
cd "$(dirname "$0")"
python3 scripts/gen_symbols.py
python3 scripts/gen_sch.py
python3 scripts/check_sch.py                 # schematic == design.py ?
/usr/bin/python3 scripts/gen_pcb.py          # placement
/usr/bin/python3 scripts/route.py zones      # power copper
/usr/bin/python3 scripts/router.py           # signal routing
/usr/bin/python3 scripts/route.py ground silk drc  # GND planes, stitching, DRC
