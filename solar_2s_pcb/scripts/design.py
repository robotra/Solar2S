r"""
design.py  -  Single source of truth for the Solar 2S Charger + Fuel Gauge + 5V board.

Every part on the board is listed once here, with:
  * the schematic symbol it uses   (lib:symbol)
  * the PCB footprint it uses      (lib:footprint)
  * a manufacturer part number     (MPN) for the BOM
  * a pin-number -> net-name map   (this IS the netlist)

Both the schematic generator (gen_sch.py) and the PCB generator (gen_pcb.py)
import this file, so the schematic and the board can never disagree.

----------------------------------------------------------------------------
BLOCK DIAGRAM
----------------------------------------------------------------------------

  12V panel --D1--> VCC_CHG --[CN3722 MPPT buck charger, 1.5 A]--> VBAT (8.32 V float)
                                                                   |
  2S Li-ion pack + --F1 (fuse)-------------------------------------+
  2S Li-ion pack - --BATN--[R_SENSE 10 mΩ]-- GND                    |
                         \__ MAX17261 fuel gauge (I2C 0x36) ___/    |
                                                                   +--> MCP1703 LDO --> 3V3 (gauge + I2C pull-ups)
                                                                   +--> LMR33620 buck --> +5V @ 2 A
                                                                        (EN divider = low-battery cutoff 6.0 V)

----------------------------------------------------------------------------
KEY DESIGN EQUATIONS (all from the manufacturers' datasheets)
----------------------------------------------------------------------------
CN3722 charger
  Charge current   I_CC  = 200 mV / R_CS            -> R_CS = 0.13 Ω  -> 1.54 A
                   (kept under the 2 A rating of the pack's balance/protection board)
  Float voltage    V_BAT = 2.416 V * (1 + R_top/R_bot) + I_FB * R_top
                         = 2.416 * (1 + 243k/100k) + 50 nA * 243k = 8.30 V  (4.15 V/cell)
                   Worst case (datasheet V_FB max 2.44 V, I_FB max 300 nA, 0.1 %
                   resistors): 8.45 V.  An earlier 487k/200k divider (1 %) could
                   reach ~8.6 V because I_FB * R_top is 6x larger - over the 8.40 V
                   limit for a 2S pack.
                   (slightly under 8.40 V on purpose: much longer cell life,
                    only ~5 % less capacity)
  MPPT setpoint    V_MPP = 1.04 V * (1 + R_top/R_bot)
                         = 1.04 * (1 + 158k/10k)                = 17.5 V
                   (typical "12 V" panels have Vmp = 17-18 V; change R_MPPT_TOP
                    if your panel's label says otherwise)

LMR33620 5 V buck
  V_OUT = 1.0 V * (1 + 100k/24.9k)                              = 5.02 V
  Enable / UVLO divider (EN threshold 1.231 V rising, 100 mV hysteresis)
    ON  = 1.231 * (1 + 432k/100k)                               = 6.55 V
    OFF = 6.55 * (1.131/1.231)                                  = 6.02 V  (3.0 V/cell)

MAX17261 fuel gauge (multi-cell mode)
  CELLX divider: R_bot = 200k, R_top = 500k*(N-1) + 300k = 800k for N = 2 cells
  (built from 499k + 301k, 0.1 % parts).  VCell register then reads per-cell voltage.
  Sense resistor 10 mΩ -> current LSB 156.25 µA, range ±5.12 A.
"""

# ---------------------------------------------------------------------------
# Net names (kept as constants so a typo is a Python error, not a silent bug)
# ---------------------------------------------------------------------------
GND      = "GND"        # system ground (load side of the sense resistor)
BATN     = "BATN"       # battery negative terminal (cell side of the sense resistor)
VSOL     = "VSOLAR"     # raw solar panel + (connector side of the solar shunt R22)
VSOL_S   = "VSOLAR_S"   # solar + after the INA226 shunt
VCC_CHG  = "VCC_CHG"    # solar after the reverse-blocking diode
VBAT     = "VBAT"       # battery + after the fuse: charger output and load input
VBAT_RAW = "VBAT_RAW"   # battery + before the fuse
V5       = "+5V"
V3       = "+3V3"
SDA, SCL, ALRT = "SDA", "SCL", "ALRT_N"

# A part is a dict. 'pins' maps symbol/footprint pin number -> net.
# None as a net = deliberately unconnected (gets a no-connect flag in the schematic).
PARTS = []

def part(ref, value, symbol, footprint, pins, mpn="", desc="", dnp=False, lcsc=""):
    """lcsc = JLCPCB/LCSC part number (e.g. 'C77905'); blank = let JLC's BOM tool
    match a generic resistor/capacitor by value + package."""
    PARTS.append(dict(ref=ref, value=value, symbol=symbol, footprint=footprint,
                      pins=pins, mpn=mpn, desc=desc, dnp=dnp, lcsc=lcsc))

# Shorthand footprints
R0603 = "Resistor_SMD:R_0603_1608Metric"
R2512 = "Resistor_SMD:R_2512_6332Metric"
C0603 = "Capacitor_SMD:C_0603_1608Metric"
C1206 = "Capacitor_SMD:C_1206_3216Metric"
C1210 = "Capacitor_SMD:C_1210_3225Metric"
LED0603 = "LED_SMD:LED_0603_1608Metric"
TB2   = "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal"

def R(ref, val, a, b, mpn="", fp=R0603, desc="", lcsc=""):
    part(ref, val, "Device:R", fp, {"1": a, "2": b}, mpn, desc or f"Resistor {val}", lcsc=lcsc)

def C(ref, val, a, b, mpn="", fp=C0603, desc="", lcsc=""):
    part(ref, val, "Device:C", fp, {"1": a, "2": b}, mpn, desc or f"Capacitor {val}", lcsc=lcsc)

# ===========================================================================
# 1. CONNECTORS
# ===========================================================================
part("J1", "SOLAR_IN", "Connector:Screw_Terminal_01x02", TB2,
     {"1": VSOL, "2": GND}, "Phoenix 1729128", "Solar panel input (12 V nominal, 28 V max)", lcsc="C7509570")
part("J2", "BATTERY_2S", "Connector_Generic:Conn_01x02",
     "Connector_JST:JST_XH_B2B-XH-A_1x02_P2.50mm_Vertical",
     {"1": VBAT_RAW, "2": BATN}, "JST B2B-XH-A(LF)(SN) (mates with XHP-2 housing)", lcsc="C158012", desc="2S Li-ion pack, JST XH 2-pin: pin 1 = +, pin 2 = - (pack must have its own protection BMS)")
part("J3", "5V_OUT", "Connector:Screw_Terminal_01x02", TB2,
     {"1": V5, "2": GND}, "Phoenix 1729128", "5 V / 2 A output", lcsc="C7509570")
part("J4", "HOST", "Connector_Generic:Conn_01x06",
     "Connector_PinHeader_2.54mm:PinHeader_1x06_P2.54mm_Vertical",
     {"1": V5, "2": GND, "3": V3, "4": SDA, "5": SCL, "6": ALRT},
     "XFCN PZ254V-11-06P", "Host header: 5V, GND, 3V3, SDA, SCL, ALERT", lcsc="C492405")
part("J5", "QWIIC", "Connector_Generic:Conn_01x04",
     "Connector_JST:JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal",
     {"1": GND, "2": V3, "3": SDA, "4": SCL},
     "JST SM04B-SRSS-TB(LF)(SN)", "Qwiic / STEMMA QT I2C connector (3.3 V)", lcsc="C160404")
part("J6", "QWIIC", "Connector_Generic:Conn_01x04",
     "Connector_JST:JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal",
     {"1": GND, "2": V3, "3": SDA, "4": SCL},
     "JST SM04B-SRSS-TB(LF)(SN)", "2nd Qwiic / STEMMA QT port, in parallel with J5 (daisy-chain)", lcsc="C160404")

# ===========================================================================
# 2. SOLAR MPPT CHARGER  (CN3722)
# ===========================================================================
part("D6", "SMBJ24A", "Device:D_Zener", "Diode_SMD:D_SMB",
     {"1": VSOL_S, "2": GND}, "SMBJ24A (24 V standoff, 600 W, unidirectional TVS; cathode to +)", lcsc="C5343588",
     desc="Surge clamp across the solar input (long panel cables pick up spikes)")
part("D1", "SS54", "Device:D_Schottky", "Diode_SMD:D_SMC",
     {"1": VCC_CHG, "2": VSOL_S}, "SS54 SMC (40V 5A)", "Reverse-polarity / night back-feed block", lcsc="C5204950")

# ---- Solar power monitor (INA226 @ 0x40): panel volts, amps, watts ----------
R("R22", "10m 1%", VSOL, VSOL_S, "Vishay WSL2512R0100FEA", R2512,
  "Solar current shunt for U5 (10 mΩ: 250 µA resolution, 8 A range)", lcsc="C844901")
part("U5", "INA226", "Sensor_Energy:INA226", "Package_SO:VSSOP-10_3x3mm_P0.5mm",
     {"1": GND, "2": GND,           # A1 = A0 = GND  -> I2C address 0x40
      "3": None,                    # ALERT unused
      "4": SDA, "5": SCL, "6": V3, "7": GND,
      "8": VSOL_S,                  # VBUS: panel voltage
      "9": VSOL_S, "10": VSOL},     # IN- / IN+ across R22
     "INA226AIDGSR", "Solar panel voltage/current/power monitor, I2C 0x40", lcsc="C49851")
C("C24", "100nF", V3, GND, "YAGEO CC0603KRX7R9BB104", desc="INA226 supply bypass", lcsc="C14663")
C("C1", "10uF 50V", VCC_CHG, GND, "GRM32ER71H106KA12L", C1210, "Charger input bulk", lcsc="C77102")
C("C2", "10uF 50V", VCC_CHG, GND, "GRM32ER71H106KA12L", C1210, "Charger input bulk", lcsc="C77102")
C("C3", "100nF 50V", VCC_CHG, GND, "YAGEO CC0603KRX7R9BB104", lcsc="C14663")

part("U1", "CN3722", "solar2s:CN3722", "Package_SO:TSSOP-16_4.4x5mm_P0.65mm",
     {"1": "CHG_VG", "2": GND, "3": GND, "4": "CHRG_N", "5": "DONE_N",
      "6": "CHG_TEMP", "7": "CHG_MPPT", "8": "CHG_COM1", "9": "CHG_COM2",
      "10": "CHG_FB", "11": "CHG_COM3", "12": None, "13": "CHG_CSP",
      "14": VBAT, "15": VCC_CHG, "16": "CHG_DRV"},
     "CN3722", "MPPT solar Li-ion charge controller, TSSOP-16", lcsc="C77905")
C("C4", "100nF 50V", "CHG_VG", VCC_CHG, "YAGEO CC0603KRX7R9BB104", desc="Gate-driver supply (VG to VCC)", lcsc="C14663")

part("Q1", "AO4407A", "solar2s:PMOS_SO8", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
     {"1": VCC_CHG, "2": VCC_CHG, "3": VCC_CHG, "4": "CHG_DRV",
      "5": "CHG_SW", "6": "CHG_SW", "7": "CHG_SW", "8": "CHG_SW"},
     "AO4407A (UMW) -30V -12A P-FET", "Charger high-side switch", lcsc="C2841482")
part("D2", "SS54", "Device:D_Schottky", "Diode_SMD:D_SMC",
     {"1": "CHG_SW", "2": GND}, "SS54 SMC (40V 5A)", "Charger freewheel diode", lcsc="C5204950")
part("L1", "33uH", "Device:L", "Inductor_SMD:L_Bourns_SRR1210A",
     {"1": "CHG_SW", "2": "CHG_CSP"}, "Bourns SRR1210-330M (33uH, Isat 3.7 A)",
     "Charger inductor (datasheet: 20-30 uH at 1.5-2 A; 33 uH keeps ripple ~0.5 A)", lcsc="C3224641")
R("R1", "0.13R 1W", "CHG_CSP", VBAT, "UNI-ROYAL 25121WF130LT4E", R2512, "Charge-current sense (1.54 A)", lcsc="C620836")
C("C5", "10uF 50V", VBAT, GND, "GRM31CR61H106KA12L", C1206, "Charger output", lcsc="C77092")
C("C6", "10uF 50V", VBAT, GND, "GRM31CR61H106KA12L", C1206, "Charger output", lcsc="C77092")

R("R2", "243k 0.1%", VBAT, "CHG_FB", desc="Float-voltage divider top (8.30 V)", mpn="YAGEO RT0603BRD07243KL", lcsc="C861248")
R("R3", "100k 0.1%", "CHG_FB", GND, desc="Float-voltage divider bottom", mpn="YAGEO RT0603BRD07100KL", lcsc="C122538")
C("C7", "3.3pF", VBAT, "CHG_FB", desc="FB feed-forward (datasheet: 8 x R3/R2 pF = 3.3 pF)", mpn="FH 0603CG3R3C500NT", lcsc="C1660")
R("R4", "158k 1%", VCC_CHG, "CHG_MPPT", desc="MPPT divider top (17.5 V panel Vmp)", mpn="UNI-ROYAL 0603WAF1583T5E", lcsc="C22883")
R("R5", "10k 1%", "CHG_MPPT", GND, desc="MPPT divider bottom", mpn="YAGEO RC0603FR-0710KL", lcsc="C98220")
C("C8", "470pF", "CHG_COM1", GND, desc="Loop compensation 1", mpn="FH 0603B471K500NT", lcsc="C1620")
R("R6", "120R", "CHG_COM2", "CHG_COM2_RC", desc="Loop compensation 2", mpn="UNI-ROYAL 0603WAF1200T5E", lcsc="C22787")
C("C9", "220nF", "CHG_COM2_RC", GND, desc="Loop compensation 2", mpn="CL10B224KB8NNNC", lcsc="C64705")
C("C10", "100nF", "CHG_COM3", GND, desc="Loop compensation 3", mpn="YAGEO CC0603KRX7R9BB104", lcsc="C14663")
R("R7", "10k", "CHG_TEMP", GND, desc="TEMP pin: 10k fixed (swap for 10k NTC on the pack to enable temp. cutoff)", mpn="YAGEO RC0603FR-0710KL", lcsc="C98220")

R("R8", "10k", VCC_CHG, "LED_CHG_A", desc="CHARGING LED resistor (~2 mA, <= 40 mW at 22 V)", mpn="YAGEO RC0603FR-0710KL", lcsc="C98220")
part("D3", "RED", "Device:LED", LED0603, {"1": "CHRG_N", "2": "LED_CHG_A"},
     "KENTO KT-0603R", "Lit while charging", lcsc="C2286")
R("R9", "10k", VCC_CHG, "LED_DONE_A", desc="DONE LED resistor (~2 mA, <= 40 mW at 22 V)", mpn="YAGEO RC0603FR-0710KL", lcsc="C98220")
part("D4", "GREEN", "Device:LED", LED0603, {"1": "DONE_N", "2": "LED_DONE_A"},
     "Gui guang GL0603UG01", "Lit when charge complete", lcsc="C51933293")

# ===========================================================================
# 3. BATTERY PATH + FUEL GAUGE (MAX17261, low-side sensing)
# ===========================================================================
part("F1", "7A", "Device:Fuse", "Fuse:Fuse_Littelfuse-NANO2-451_453",
     {"1": VBAT_RAW, "2": VBAT}, "Littelfuse 0451007.MRL (7 A very fast, 2410)",
     "Battery fuse", lcsc="C99548")
R("R10", "10m 1%", BATN, GND, "Vishay WSL2512R0100FEA", R2512, "Fuel-gauge current sense (10 mΩ)", lcsc="C844901")

part("U2", "MAX17261", "Battery_Management:MAX17261xxTD",
     "Package_DFN_QFN:TDFN-14-1EP_3x3mm_P0.4mm_EP1.78x2.35mm",
     {"1": V3,            # TH tied to BATT pin: use internal temperature sensor
      "2": None, "3": None, "4": None, "5": None,   # NC pins + SW (divider FET drive, unused)
      "6": V3,            # BATT = IC supply 3-5 V (from LDO in multi-cell mode)
      "7": GND,           # CSN  -> system side of sense resistor
      "8": BATN,          # GND  -> cell negative
      "9": BATN,          # CSPL -> cell side of sense resistor
      "10": "GAUGE_CELLX",
      "11": "GAUGE_REG",
      "12": ALRT, "13": SDA, "14": SCL,
      "15": BATN},        # exposed pad = GND
     "MAX17261METD+", "ModelGauge m5 EZ multi-cell fuel gauge, I2C addr 0x36", lcsc="C7457893")
R("R11", "499k 0.1%", VBAT, "GAUGE_DIV", desc="CELLX divider top part A", mpn="YAGEO RT0603BRD07499KL", lcsc="C515607")
R("R12", "301k 0.1%", "GAUGE_DIV", "GAUGE_CELLX", desc="CELLX divider top part B (total 800k)", mpn="YAGEO RT0603BRD07301KL", lcsc="C861309")
R("R13", "200k 0.1%", "GAUGE_CELLX", BATN, desc="CELLX divider bottom", mpn="YAGEO RT0603BRD07200KL", lcsc="C728585")
C("C11", "470nF", "GAUGE_REG", BATN, desc="Gauge internal 1.8 V regulator bypass", mpn="CL10B474KA8NNNC", lcsc="C1623")
C("C12", "1uF", V3, BATN, desc="Gauge BATT-pin bypass", mpn="CL10A105KB8NNNC", lcsc="C15849")
R("R14", "4.7k", SDA, V3, desc="I2C pull-up", mpn="UNI-ROYAL 0603WAF4701T5E", lcsc="C23162")
R("R15", "4.7k", SCL, V3, desc="I2C pull-up", mpn="UNI-ROYAL 0603WAF4701T5E", lcsc="C23162")
R("R16", "10k", ALRT, V3, desc="ALERT pull-up", mpn="YAGEO RC0603FR-0710KL", lcsc="C98220")

# 3.3 V LDO (MCP1703A: 16 V max input, 2 µA quiescent)
part("U3", "MCP1703A-3302", "Regulator_Linear:MCP1703Ax-330xxTT", "Package_TO_SOT_SMD:SOT-23",
     {"1": GND, "2": V3, "3": VBAT}, "MCP1703AT-3302E/CB", "3.3 V LDO for gauge and I2C", lcsc="C144183")
C("C13", "1uF 25V", VBAT, GND, "CL10A105KB8NNNC", desc="LDO input", lcsc="C15849")
C("C14", "1uF", V3, GND, "CL10A105KB8NNNC", desc="LDO output", lcsc="C15849")

# ===========================================================================
# 4. 5 V / 2 A BUCK (LMR33620A, 400 kHz) - 2 A part keeps battery draw < 2 A for the BMS
# ===========================================================================
part("U4", "LMR33620ADDA", "Regulator_Switching:LMR33620ADDA",
     "Package_SO:Texas_HSOP-8-1EP_3.9x4.9mm_P1.27mm_ThermalVias",
     {"1": GND, "2": VBAT, "3": "BUCK_EN", "4": None, "5": "BUCK_FB",
      "6": "BUCK_VCC", "7": "BUCK_BOOT", "8": "BUCK_SW", "9": GND},
     "LMR33620ADDAR", "36 V 2 A synchronous buck, 98 % max duty", lcsc="C2071694")
C("C15", "10uF 50V", VBAT, GND, "GRM32ER71H106KA12L", C1210, "Buck input", lcsc="C77102")
C("C16", "10uF 50V", VBAT, GND, "GRM32ER71H106KA12L", C1210, "Buck input", lcsc="C77102")
C("C17", "220nF 50V", VBAT, GND, "CL10B224KB8NNNC", desc="Buck input HF bypass (place at pin 2)", lcsc="C64705")
R("R17", "432k 1%", VBAT, "BUCK_EN", desc="Low-battery cutoff divider top", mpn="FOJAN FRC0603F4323TS", lcsc="C2933222")
R("R18", "100k 1%", "BUCK_EN", GND, desc="Low-battery cutoff divider bottom (ON 6.55 V / OFF 6.02 V)", mpn="UNI-ROYAL 0603WAF1003T5E", lcsc="C25803")
C("C18", "100nF", "BUCK_BOOT", "BUCK_SW", desc="Bootstrap", mpn="YAGEO CC0603KRX7R9BB104", lcsc="C14663")
C("C19", "1uF 16V", "BUCK_VCC", GND, desc="Internal LDO bypass", mpn="CL10A105KB8NNNC", lcsc="C15849")
part("L2", "10uH", "Device:L", "Inductor_SMD:L_Bourns_SRR1210A",
     {"1": "BUCK_SW", "2": V5}, "Bourns SRR1210-100M (10uH, Isat 6.5 A)",
     "Buck inductor (TI: >= 4.5 uH, Isat > 4 A current limit)", lcsc="C1329583")
R("R19", "100k 1%", V5, "BUCK_FB", desc="Vout divider top", mpn="UNI-ROYAL 0603WAF1003T5E", lcsc="C25803")
R("R20", "24.9k 1%", "BUCK_FB", GND, desc="Vout divider bottom (5.02 V)", mpn="UNI-ROYAL 0603WAF2492T5E", lcsc="C25962")
C("C20", "22uF 25V", V5, GND, "Samsung CL32A226KAJNNNE", C1210, "Buck output", lcsc="C52306")
C("C21", "22uF 25V", V5, GND, "Samsung CL32A226KAJNNNE", C1210, "Buck output", lcsc="C52306")
C("C22", "22uF 25V", V5, GND, "Samsung CL32A226KAJNNNE", C1210, "Buck output", lcsc="C52306")
C("C25", "22uF 25V", V5, GND, "Samsung CL32A226KAJNNNE", C1210, "Buck output (TI: 4 x 22 uF for 5 V / 400 kHz)", lcsc="C52306")
C("C23", "100nF", V5, GND, desc="Output HF bypass", mpn="YAGEO CC0603KRX7R9BB104", lcsc="C14663")
R("R21", "2.2k", V5, "LED_PWR_A", desc="5V-on LED resistor", mpn="UNI-ROYAL 0603WAF2201T5E", lcsc="C4190")
part("D5", "BLUE", "Device:LED", LED0603, {"1": GND, "2": "LED_PWR_A"}, "Yongyu SZYY0603B", "5 V output on", lcsc="C434421")

# Mounting holes (M3) - no nets
for i in range(1, 5):
    part(f"H{i}", "M3", "Mechanical:MountingHole", "MountingHole:MountingHole_3.2mm_M3", {},
         "", "M3 mounting hole")

# ---------------------------------------------------------------------------
# DigiKey part numbers
# ---------------------------------------------------------------------------
# digikey_parts.json is written by digikey_lookup.py (which talks to the
# DigiKey API).  Keeping the answers in a file means the normal build works
# offline and needs no API keys.  Each part gets:
#   p["digikey"]        e.g. "296-29034-1-ND" ("" if DigiKey doesn't sell it)
#   p["digikey_equiv"]  True when that number is a same-spec SUBSTITUTE for the
#                       design's MPN (e.g. a YAGEO resistor for a UNI-ROYAL one)
#   p["digikey_mpn"]    the manufacturer part number DigiKey's listing is for
#   p["digikey_note"]   why there's no number, if there isn't one
import json as _json, os as _os
_DK_FILE = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "digikey_parts.json")
_dk = _json.load(open(_DK_FILE, encoding="utf-8")) if _os.path.exists(_DK_FILE) else {}
for _p in PARTS:
    _e = _dk.get(_p["mpn"], {})
    _p["digikey"] = _e.get("digikey", "")
    _p["digikey_equiv"] = _e.get("equivalent", False)
    _p["digikey_mpn"] = _e.get("mpn", "")
    _p["digikey_note"] = _e.get("note", "")

# ---------------------------------------------------------------------------
# Net classes: wide copper for anything carrying amps
# ---------------------------------------------------------------------------
POWER_NETS = [GND, BATN, VSOL, VSOL_S, VCC_CHG, VBAT, VBAT_RAW, V5, "CHG_SW", "CHG_CSP", "BUCK_SW"]

def nets():
    """Return {net: [(ref, pin), ...]} built from the part list."""
    out = {}
    for p in PARTS:
        for pin, n in p["pins"].items():
            if n is not None:
                out.setdefault(n, []).append((p["ref"], pin))
    return out

if __name__ == "__main__":
    # Quick sanity report: every net must touch at least 2 pins.
    for n, conns in sorted(nets().items()):
        flag = "" if len(conns) > 1 else "   <-- ONLY ONE CONNECTION!"
        print(f"{n:14s} {len(conns):2d}  {conns}{flag}")
    print(len(PARTS), "parts")
