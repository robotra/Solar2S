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

   12V panel --D6 (TVS)--Q2 (reverse block)--R22--> VCC_CHG --[CN3722 MPPT buck charger, 1.5 A]--> VBAT (8.15 V CV)
                                                    (Q1 -> D1 -> L1 -> R1, D1 as in CN3722 Fig. 1)
                                                                   |
  2S Li-ion pack + --F1 (4 A)--Q3 (reverse block, Q4 senses the pack side)--+
  2S Li-ion pack - --BATN--[R_SENSE 10 mΩ]-- GND                    |
                         \__ MAX17261 fuel gauge (I2C 0x36) ___/    |
                                                                   +--> MCP1703 LDO --> +3V3_GAUGE (gauge only, always on)
                                                                   +--> LMR33620 buck --> +5V @ 2 A
                                                                        (EN divider = low-battery cutoff 6.0 V)
                                                                        +--> AP2114HA LDO --> +3V3 (INA226, I2C pull-ups,
                                                                             J4; Qwiic through JP1), off with the 5 V

----------------------------------------------------------------------------
KEY DESIGN EQUATIONS (all from the manufacturers' datasheets)
----------------------------------------------------------------------------
CN3722 charger
  Charge current   I_CC  = 200 mV / R_CS            -> R_CS = 0.13 Ω  -> 1.54 A
                   (kept under the 2 A rating of the pack's balance/protection board)
  Float voltage    V_BAT = 2.416 V * (1 + R_top/R_bot) + I_FB * R_top
                         = 2.416 * (1 + 100k/42.2k) + 50 nA * 100k = 8.146 V
                   Upper bound (R2, R3 0.1 %, datasheet V_FB max 2.44 V, I_FB max 300 nA):
                     2.44 * (1 + 100k * 1.001 / (42.2k * 0.999)) + 300 nA * 100k * 1.001 = 8.264 V
                   Lower bound: 2.392 * (1 + 100k * 0.999 / (42.2k * 1.001))         = 8.049 V
                   Divider current: 57 µA at 8.15 V, 42 µA at 6 V (v1's 35.4k divider took ~170 µA)
  Feed-forward     C7 = 8 * (R3/R2) pF = 3.4 pF   -> 3.3 pF
  Battery NTC      TEMP pull-up 55 µA; charging pauses above 1.61 V (cold, ~32k, ~0 C) and
                   below 0.175 V (hot, ~3.5k, ~50 C).  Open or shorted sensor -> no charging.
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

Reverse-polarity P-FETs
  Q2 panel   PMV100EPA, -60 V, 130 mΩ max at -10 V, drain to J1.  The body diode conducts first,
             then the gate (pulled to GND by R23) turns the channel on.  A reversed panel leaves
             Vgs = 0, so Q2 stays off.  D7 (12 V) clamps Vgs below its ±20 V rating on a 22 V
             open-circuit panel; R23 limits the zener current to ~0.1 mA.
             D6 (SMBJ24CA, bidirectional) sits at J1, ahead of Q2: it clamps cable surges of
             either polarity to 38.9 V, inside Q2's 60 V, and a reversed 22 V panel is below
             its 24 V stand-off, so it doesn't conduct.
  Q3 pack    AO4407A, -30 V, < 14.7 mΩ at -4.5 V, drain to the pack, source to VBAT.
             The gate is NOT simply tied to GND: the charger can power VBAT on its own, and a
             gate at GND would then turn Q3 on into a reversed pack (simulated: VBAT pulled to
             about -6 V for a moment, then about 2 W in Q3 for as long as the sun shines).
             Instead R24 (1 MΩ, gate to source) holds Q3 off, and Q4 (2N7002) pulls the gate
             to GND only while the pack side of Q3 is above Q4's threshold (1-2.5 V).
               correct pack   body diode -> VBAT, Q4 on -> Q3 on, |Vgs| = pack voltage (< 25 V)
               reversed pack  Q4 off -> Q3 off; it blocks pack + charger = 16.6 V (rated 30 V)
               no pack / BMS  R27 (10 kΩ, VBAT to the pack side) lets the charger lift the pack
               locked out     terminal, so Q4 and Q3 turn on and the charger can wake the BMS
             A reversed pack draws 0.7 mA through R27 (1.7 mA with the charger running);
             D2 holds VBAT at about -0.2 V in the dark, inside every part's -0.3 V limit.
             Extra battery drain in normal use: VBAT / R24 = 6-8 µA.

Battery fuse
  F1 4 A very fast (Littelfuse 0451004.MRL).  The J2 contacts are rated 3 A and the largest
  battery current is about 1.9 A (10 W out at 6.0 V in, 90 %); with the usual 75 % derating
  a 4 A fuse carries 3 A.  Its melting I²t (3.15 A²s) is far above the plug-in inrush
  (< 0.1 A²s into ~40 µF).

3.3 V rails
  +3V3_GAUGE  MCP1703 from VBAT, gauge only (~20 µA): keeps the gauge tracking below the cutoff.
  +3V3        AP2114HA from +5V: 1 A part, ~300 mA continuous budget (SOT-223, 1.7 V drop);
              it switches off with the 5 V cutoff, so the pull-ups can't back-power a host.
              The other way round, a host with its own supply and pull-ups feeds a little current
              into the dead +3V3 through R14-R16: the bus is not usable while the 5 V is off.
              R28 (1 kΩ) in U5's SCL line covers the INA226's SCL limit of VS + 0.3 V for that case.

Battery drain with the 5 V off (estimate from datasheet typicals, at 6.0 V, 25 °C)
  R2+R3 42 µA, U4 standby 24 µA (EN sits above its 1 V LDO threshold), R17+R18 11 µA,
  U1 BAT/CSP pins ~10 µA, R24 6 µA, CELLX divider 6 µA, U2 5-15 µA, U3 2 µA  = about 0.11 mA,
  plus the reverse leakage of D1 and D2 (not specified at this voltage; tens of µA at 25 °C,
  doubling about every 10 °C).  Call it 0.15 mA.  v1: about 0.3 mA.
"""

# ---------------------------------------------------------------------------
# Net names (kept as constants so a typo is a Python error, not a silent bug)
# ---------------------------------------------------------------------------
GND      = "GND"        # system ground (load side of the sense resistor)
BATN     = "BATN"       # battery negative terminal (cell side of the sense resistor)
VSOL_IN  = "VSOLAR_IN"  # raw solar panel + at J1 (before the reverse-blocking FET Q2)
VSOL     = "VSOLAR"     # solar + after Q2 (connector side of the solar shunt R22)
VCC_CHG  = "VCC_CHG"    # solar + after the INA226 shunt: charger input
VBAT     = "VBAT"       # battery + after the fuse and Q3: charger output and load input
VBAT_F   = "VBAT_F"     # battery + between the fuse and the reverse-blocking FET Q3
VBAT_RAW = "VBAT_RAW"   # battery + before the fuse
V5       = "+5V"
V3       = "+3V3"       # switched 3.3 V: on only while the 5 V output is on
V3G      = "+3V3_GAUGE" # always-on 3.3 V for the fuel gauge
QWIIC_V  = "QWIIC_3V3"  # Qwiic pin 2 (J5, J6): joined to +3V3 only when JP1 is closed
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
SJ_OPEN    = "Jumper:SolderJumper-2_P1.3mm_Open_RoundedPad1.0x1.5mm"
SJ_BRIDGED = "Jumper:SolderJumper-2_P1.3mm_Bridged_RoundedPad1.0x1.5mm"

def R(ref, val, a, b, mpn="", fp=R0603, desc="", lcsc=""):
    part(ref, val, "Device:R", fp, {"1": a, "2": b}, mpn, desc or f"Resistor {val}", lcsc=lcsc)

def C(ref, val, a, b, mpn="", fp=C0603, desc="", lcsc=""):
    part(ref, val, "Device:C", fp, {"1": a, "2": b}, mpn, desc or f"Capacitor {val}", lcsc=lcsc)

# ===========================================================================
# 1. CONNECTORS
# ===========================================================================
part("J1", "SOLAR_IN", "Connector:Screw_Terminal_01x02", TB2,
     {"1": VSOL_IN, "2": GND}, "Phoenix 1729128", "Solar panel input (12 V nominal panel, open-circuit voltage 22 V max)", lcsc="C7509570")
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
     {"1": GND, "2": QWIIC_V, "3": SDA, "4": SCL},
     "JST SM04B-SRSS-TB(LF)(SN)", "Qwiic / STEMMA QT I2C connector (3.3 V)", lcsc="C160404")
part("J6", "QWIIC", "Connector_Generic:Conn_01x04",
     "Connector_JST:JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal",
     {"1": GND, "2": QWIIC_V, "3": SDA, "4": SCL},
     "JST SM04B-SRSS-TB(LF)(SN)", "2nd Qwiic / STEMMA QT port, in parallel with J5 (daisy-chain)", lcsc="C160404")
# Qwiic pin 2 passes power between J5 and J6 but reaches the board's +3V3 only through JP1.
# Open (default): a host that powers its own Qwiic port isn't tied to this board's regulator.
# Close it only to power Qwiic sensors from the board.
part("JP1", "QWIIC_PWR", "Jumper:SolderJumper_2_Open", SJ_OPEN,
     {"1": QWIIC_V, "2": V3}, "", "Solder jumper, open by default: close to power the Qwiic ports from +3V3")
part("J7", "PACK_NTC", "Connector_Generic:Conn_01x02",
     "Connector_JST:JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical",
     {"1": "CHG_TEMP", "2": GND}, "JST B2B-PH-K-S(LF)(SN)",
     "Pack-mounted 10k NTC at 25 C (B = 3380-3950), JST PH so the XH battery plug can't fit; cut JP2 when used",
     lcsc="C131337")

# ===========================================================================
# 2. SOLAR MPPT CHARGER  (CN3722)
# ===========================================================================
# ---- Reverse-polarity block for the panel (Q2): P-FET, drain to J1 ---------
# Forward panel: the body diode lifts the source, the gate sits at GND through R23, the
# channel turns on (D7 holds Vgs to -12 V).  Reversed panel: the source can't rise, Vgs = 0,
# Q2 stays off and nothing behind it (INA226, TVS, charger) sees negative voltage.
part("Q2", "PMV100EPA", "solar2s:PMOS_SOT23", "Package_TO_SOT_SMD:SOT-23",
     {"1": "SOL_G", "2": VSOL, "3": VSOL_IN},
     "Nexperia PMV100EPAR (-60 V, -2.2 A, 130 mΩ)", "Panel reverse-polarity block", lcsc="C3290636")
part("D7", "12V", "Device:D_Zener", "Diode_SMD:D_SOD-123",
     {"1": VSOL, "2": "SOL_G"}, "Diodes MMSZ5242B-7-F (12 V, 370 mW)",
     "Q2 gate clamp: keeps Vgs inside +-20 V on a 22 V panel and during surges", lcsc="C500776")
R("R23", "100k", "SOL_G", GND, "UNI-ROYAL 0603WAF1003T5E", desc="Q2 gate pull-down (zener current ~0.1 mA)", lcsc="C25803")

# D6 is bidirectional and sits at the connector, ahead of Q2: surge current never passes through
# the SOT-23 FET, Q2 only ever sees the clamped voltage (38.9 V max, rated 60 V), and a reversed
# 22 V panel stays below the 24 V stand-off instead of forward-biasing the TVS.
part("D6", "SMBJ24CA", "Device:D_TVS", "Diode_SMD:D_SMB",
     {"1": VSOL_IN, "2": GND}, "SETsafe SMBJ24CA (24 V standoff, 600 W, bidirectional TVS)", lcsc="C3010002",
     desc="Surge clamp at the panel connector, either polarity (long panel cables pick up spikes)")

# ---- Solar power monitor (INA226 @ 0x40): panel volts, amps, watts ----------
R("R22", "10m 1%", VSOL, VCC_CHG, "Vishay WSL2512R0100FEA", R2512,
  "Solar current shunt for U5 (10 mΩ: 250 µA resolution, 8 A range)", lcsc="C844901")
part("U5", "INA226", "Sensor_Energy:INA226", "Package_SO:TSSOP-10_3x3mm_P0.5mm",
     {"1": GND, "2": GND,           # A1 = A0 = GND  -> I2C address 0x40
      "3": None,                    # ALERT unused
      "4": SDA, "5": "INA_SCL",     # SCL through R28 (see below)
      "6": V3, "7": GND,
      "8": VCC_CHG,                 # VBUS: panel voltage
      "9": VCC_CHG, "10": VSOL},    # IN- / IN+ across R22
     "INA226AIDGSR", "Solar panel voltage/current/power monitor, I2C 0x40 (powered only while the 5 V is on)", lcsc="C49851")
C("C24", "100nF 50V", V3, GND, "YAGEO CC0603KRX7R9BB104", desc="INA226 supply bypass", lcsc="C14663")
# INA226 absolute maximum on SCL is VS + 0.3 V (SDA is 6 V whatever VS is).  U5's supply is off while
# the 5 V is off, so a host that keeps SCL high then pushes current into U5's input clamp.  R28 holds
# that below the 5 mA input-current limit even if SCL is driven hard (3.3 mA at 3.3 V).  SCL is an
# input only on the INA226 and takes < 1 µA, so R28 doesn't shift its logic levels.
R("R28", "1k", SCL, "INA_SCL", "UNI-ROYAL 0603WAF1001T5E",
  desc="Limits the current into U5's SCL clamp while U5 is unpowered", lcsc="C21190")
C("C1", "10uF 50V", VCC_CHG, GND, "GRM32ER71H106KA12L", C1210, "Charger input bulk", lcsc="C77102")
C("C2", "10uF 50V", VCC_CHG, GND, "GRM32ER71H106KA12L", C1210, "Charger input bulk", lcsc="C77102")
C("C3", "100nF 50V", VCC_CHG, GND, "YAGEO CC0603KRX7R9BB104", lcsc="C14663")
R("R25", "20k", VCC_CHG, GND, "UNI-ROYAL 0603WAF2002T5E",
  desc="Input bleed (CN3722 datasheet: ~20k drains D1's reverse leakage so VCC_CHG stays low at night)", lcsc="C4184")

part("U1", "CN3722", "solar2s:CN3722", "Package_SO:TSSOP-16_4.4x5mm_P0.65mm",
     {"1": "CHG_VG", "2": GND, "3": GND, "4": "CHRG_N", "5": "DONE_N",
      "6": "CHG_TEMP", "7": "CHG_MPPT", "8": "CHG_COM1", "9": "CHG_COM2",
      "10": "CHG_FB", "11": "CHG_COM3", "12": None, "13": "CHG_CSP_SENSE",
      "14": "CHG_BAT_SENSE", "15": VCC_CHG, "16": "CHG_DRV"},
     "CN3722", "MPPT solar Li-ion charge controller, TSSOP-16", lcsc="C77905")
C("C4", "100nF 50V", "CHG_VG", VCC_CHG, "YAGEO CC0603KRX7R9BB104", desc="Gate-driver supply (VG to VCC)", lcsc="C14663")

part("Q1", "AO4407A", "solar2s:PMOS_SO8", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
     {"1": VCC_CHG, "2": VCC_CHG, "3": VCC_CHG, "4": "CHG_DRV",
      "5": "CHG_QD", "6": "CHG_QD", "7": "CHG_QD", "8": "CHG_QD"},
     "AO4407A (UMW) -30V -12A P-FET", "Charger high-side switch", lcsc="C2841482")
# D1 sits between Q1's drain and the L1/D2 node, as in the CN3722 datasheet's Figure 1.
# With no sun it blocks the pack (through L1) from reaching Q1's body diode, so VCC_CHG,
# R4/R5 and U1's VCC fall to 0 V instead of being held up by the battery.
part("D1", "SS54", "Device:D_Schottky", "Diode_SMD:D_SMC",
     {"1": "CHG_SW", "2": "CHG_QD"}, "SS54 SMC (40V 5A)", "Night back-feed block (Q1 drain -> L1)", lcsc="C5204950")
part("D2", "SS54", "Device:D_Schottky", "Diode_SMD:D_SMC",
     {"1": "CHG_SW", "2": GND}, "SS54 SMC (40V 5A)", "Charger freewheel diode", lcsc="C5204950")
part("L1", "33uH", "Device:L", "Inductor_SMD:L_Bourns_SRR1210A",
     {"1": "CHG_SW", "2": "CHG_CSP"}, "Bourns SRR1210-330M (33uH, Isat 3.7 A)",
     "Charger inductor (datasheet: 20-30 uH at 1.5-2 A; 33 uH keeps ripple ~0.5 A)", lcsc="C3224641")
# Kelvin shunt: U1's CSP/BAT pins sense at R1's lands (pads 3, 4), not through the pours.
part("R1", "0.13R 1W", "solar2s:Shunt_Kelvin", "solar2s:R_2512_Kelvin",
     {"1": "CHG_CSP", "2": VBAT, "3": "CHG_CSP_SENSE", "4": "CHG_BAT_SENSE"},
     "UNI-ROYAL 25121WF130LT4E", "Charge-current shunt (1.54 A), Kelvin takeoffs at the lands", lcsc="C620836")
C("C5", "10uF 50V", VBAT, GND, "GRM31CR61H106KA12L", C1206, "Charger output", lcsc="C77092")
C("C6", "10uF 50V", VBAT, GND, "GRM31CR61H106KA12L", C1206, "Charger output", lcsc="C77092")

R("R2", "100k 0.1%", VBAT, "CHG_FB", desc="Charge-voltage divider top (8.15 V nominal)", mpn="YAGEO RT0603BRD07100KL", lcsc="C122538")
R("R3", "42.2k 0.1%", "CHG_FB", GND, desc="Charge-voltage divider bottom", mpn="YAGEO RT0603BRE0742K2L", lcsc="C849753")
C("C7", "3.3pF", VBAT, "CHG_FB", desc="FB feed-forward (datasheet: 8 x R3/R2 pF = 3.4 pF)", mpn="FH 0603CG3R3C500NT", lcsc="C1660")
R("R4", "158k 1%", VCC_CHG, "CHG_MPPT", desc="MPPT divider top (17.5 V panel Vmp)", mpn="UNI-ROYAL 0603WAF1583T5E", lcsc="C22883")
R("R5", "10k 1%", "CHG_MPPT", GND, desc="MPPT divider bottom", mpn="UNI-ROYAL 0603WAF1002T5E", lcsc="C25804")
C("C8", "470pF", "CHG_COM1", GND, desc="Loop compensation 1", mpn="FH 0603B471K500NT", lcsc="C1620")
R("R6", "120R", "CHG_COM2", "CHG_COM2_RC", desc="Loop compensation 2", mpn="UNI-ROYAL 0603WAF1200T5E", lcsc="C22787")
C("C9", "220nF 50V", "CHG_COM2_RC", GND, desc="Loop compensation 2", mpn="CL10B224KB8NNNC", lcsc="C64705")
C("C10", "100nF 50V", "CHG_COM3", GND, desc="Loop compensation 3", mpn="YAGEO CC0603KRX7R9BB104", lcsc="C14663")
# Battery temperature: a pack NTC on J7, or the fixed 10k R7 through JP2 (bridged as shipped).
# Cut JP2 when an NTC is plugged into J7: in parallel with R7 the pin can never reach the
# cold threshold (29k needed, 10k at most), so the 0 C cut-off would be lost.
# With JP2 cut and nothing on J7, TEMP floats high and charging stays off: fail-safe.
R("R7", "10k 1%", "CHG_TEMP", "TEMP_FIXED", desc="TEMP pin: fixed 10k (reads as 25 C) for packs without an NTC; in circuit while JP2 is bridged", mpn="UNI-ROYAL 0603WAF1002T5E", lcsc="C25804")
part("JP2", "NO_NTC", "Jumper:SolderJumper_2_Bridged", SJ_BRIDGED,
     {"1": "TEMP_FIXED", "2": GND}, "", "Solder jumper, bridged by default: cut it when a pack NTC is plugged into J7")

R("R8", "10k 1%", VCC_CHG, "LED_CHG_A", desc="CHARGING LED resistor (~2 mA, <= 40 mW at 22 V)", mpn="UNI-ROYAL 0603WAF1002T5E", lcsc="C25804")
part("D3", "RED", "Device:LED", LED0603, {"1": "CHRG_N", "2": "LED_CHG_A"},
     "KENTO KT-0603R", "Lit while charging", lcsc="C2286")
R("R9", "10k 1%", VCC_CHG, "LED_DONE_A", desc="DONE LED resistor (~2 mA, <= 40 mW at 22 V)", mpn="UNI-ROYAL 0603WAF1002T5E", lcsc="C25804")
part("D4", "GREEN", "Device:LED", LED0603, {"1": "DONE_N", "2": "LED_DONE_A"},
     "Gui guang GL0603UG01", "Lit when charge complete", lcsc="C51933293")

# ===========================================================================
# 3. BATTERY PATH + FUEL GAUGE (MAX17261, low-side sensing)
# ===========================================================================
part("F1", "4A", "Device:Fuse", "Fuse:Fuse_Littelfuse-NANO2-451_453",
     {"1": VBAT_RAW, "2": VBAT_F}, "Littelfuse 0451004.MRL (4 A very fast, 2410)",
     "Battery fuse (J2 contacts are rated 3 A; largest battery current ~1.9 A)", lcsc="C27515")
# Reverse-battery block (Q3): drain to the pack, source to VBAT.  R24 holds the gate at the
# source (off).  Q4 pulls the gate to GND, turning Q3 on, only while the pack side (VBAT_F)
# is positive.  Current then flows both ways through the channel, so charging is unaffected.
# A reversed pack keeps Q4 off, so Q3 stays off even when the charger is powering VBAT.
# R27 lets the charger raise the pack terminal when no pack drives it (BMS locked out).
part("Q3", "AO4407A", "solar2s:PMOS_SO8", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
     {"1": VBAT, "2": VBAT, "3": VBAT, "4": "BAT_G",
      "5": VBAT_F, "6": VBAT_F, "7": VBAT_F, "8": VBAT_F},
     "AO4407A (UMW) -30V -12A P-FET", "Battery reverse-polarity block (< 14.7 mΩ at Vgs = -4.5 V)", lcsc="C2841482")
R("R24", "1M", "BAT_G", VBAT, "UNI-ROYAL 0603WAF1004T5E", desc="Q3 gate-to-source: holds Q3 off unless Q4 is on (8 µA from the pack)", lcsc="C22935")
part("Q4", "2N7002", "solar2s:NMOS_SOT23", "Package_TO_SOT_SMD:SOT-23",
     {"1": "BAT_DET", "2": GND, "3": "BAT_G"}, "JSCJ 2N7002 (60 V N-FET, Vgs +-20 V, Vth 1-2.5 V)",
     "Pack polarity sense: on only while the pack side of Q3 is positive", lcsc="C8545")
R("R26", "100k", VBAT_F, "BAT_DET", "UNI-ROYAL 0603WAF1003T5E", desc="Q4 gate series resistor", lcsc="C25803")
R("R27", "10k 1%", VBAT, VBAT_F, "UNI-ROYAL 0603WAF1002T5E",
  desc="Lets the charger lift the pack terminal when no pack drives it (wakes a locked-out BMS); 28 mW with a reversed pack", lcsc="C25804")
R("R10", "10m 1%", BATN, GND, "Vishay WSL2512R0100FEA", R2512, "Fuel-gauge current sense (10 mΩ)", lcsc="C844901")

part("U2", "MAX17261", "Battery_Management:MAX17261xxTD",
     "Package_DFN_QFN:TDFN-14-1EP_3x3mm_P0.4mm_EP1.78x2.35mm",
     {"1": V3G,           # TH tied to BATT pin: use internal temperature sensor
      "2": None, "3": None, "4": None, "5": None,   # NC pins + SW (divider FET drive, unused)
      "6": V3G,           # BATT = IC supply 3-5 V (always-on LDO U3 in multi-cell mode)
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
C("C12", "1uF 25V", V3G, BATN, desc="Gauge BATT-pin bypass", mpn="CL10A105KB8NNNC", lcsc="C15849")
R("R14", "4.7k", SDA, V3, desc="I2C pull-up", mpn="UNI-ROYAL 0603WAF4701T5E", lcsc="C23162")
R("R15", "4.7k", SCL, V3, desc="I2C pull-up", mpn="UNI-ROYAL 0603WAF4701T5E", lcsc="C23162")
R("R16", "10k 1%", ALRT, V3, desc="ALERT pull-up", mpn="UNI-ROYAL 0603WAF1002T5E", lcsc="C25804")

# Always-on 3.3 V for the gauge only (MCP1703A: 16 V max input, 2 µA quiescent).
# Nothing else is on this rail, so it never feeds a host or the I2C pull-ups.
part("U3", "MCP1703A-3302", "Regulator_Linear:MCP1703Ax-330xxTT", "Package_TO_SOT_SMD:SOT-23",
     {"1": GND, "2": V3G, "3": VBAT}, "MCP1703AT-3302E/CB", "Always-on 3.3 V LDO for the fuel gauge", lcsc="C144183")
C("C13", "1uF 25V", VBAT, GND, "CL10A105KB8NNNC", desc="LDO input", lcsc="C15849")
C("C14", "1uF 25V", V3G, GND, "CL10A105KB8NNNC", desc="LDO output", lcsc="C15849")

# ===========================================================================
# 4. 5 V / 2 A BUCK (LMR33620A, 400 kHz) - 2 A part keeps battery draw < 2 A for the BMS
# ===========================================================================
part("U4", "LMR33620ADDA", "Regulator_Switching:LMR33620ADDA",
     "solar2s:HSOP-8_ThermalVias_Outside_Paste",   # vias tented, outside the EP paste/mask opening
     {"1": GND, "2": VBAT, "3": "BUCK_EN", "4": None, "5": "BUCK_FB",
      "6": "BUCK_VCC", "7": "BUCK_BOOT", "8": "BUCK_SW", "9": GND},
     "LMR33620ADDAR", "36 V 2 A synchronous buck, 98 % max duty", lcsc="C2071694")
C("C15", "10uF 50V", VBAT, GND, "GRM32ER71H106KA12L", C1210, "Buck input", lcsc="C77102")
C("C16", "10uF 50V", VBAT, GND, "GRM32ER71H106KA12L", C1210, "Buck input", lcsc="C77102")
C("C17", "220nF 50V", VBAT, GND, "CL10B224KB8NNNC", desc="Buck input HF bypass (place at pin 2)", lcsc="C64705")
R("R17", "432k 1%", VBAT, "BUCK_EN", desc="Low-battery cutoff divider top", mpn="FOJAN FRC0603F4323TS", lcsc="C2933222")
R("R18", "100k 1%", "BUCK_EN", GND, desc="Low-battery cutoff divider bottom (ON 6.55 V / OFF 6.02 V)", mpn="UNI-ROYAL 0603WAF1003T5E", lcsc="C25803")
C("C18", "100nF 50V", "BUCK_BOOT", "BUCK_SW", desc="Bootstrap", mpn="YAGEO CC0603KRX7R9BB104", lcsc="C14663")
C("C19", "1uF 25V", "BUCK_VCC", GND, desc="Internal LDO bypass", mpn="CL10A105KB8NNNC", lcsc="C15849")
part("L2", "10uH", "Device:L", "Inductor_SMD:L_Bourns_SRR1210A",
     {"1": "BUCK_SW", "2": V5}, "Bourns SRR1210-100M (10uH, Isat 6.5 A)",
     "Buck inductor (TI: >= 4.5 uH, Isat > 4 A current limit)", lcsc="C1329583")
R("R19", "100k 1%", V5, "BUCK_FB", desc="Vout divider top", mpn="UNI-ROYAL 0603WAF1003T5E", lcsc="C25803")
R("R20", "24.9k 1%", "BUCK_FB", GND, desc="Vout divider bottom (5.02 V)", mpn="UNI-ROYAL 0603WAF2492T5E", lcsc="C25962")
C("C20", "22uF 25V", V5, GND, "Samsung CL32A226KAJNNNE", C1210, "Buck output", lcsc="C52306")
C("C21", "22uF 25V", V5, GND, "Samsung CL32A226KAJNNNE", C1210, "Buck output", lcsc="C52306")
C("C22", "22uF 25V", V5, GND, "Samsung CL32A226KAJNNNE", C1210, "Buck output", lcsc="C52306")
C("C25", "22uF 25V", V5, GND, "Samsung CL32A226KAJNNNE", C1210, "Buck output (TI: 4 x 22 uF for 5 V / 400 kHz)", lcsc="C52306")
C("C23", "100nF 50V", V5, GND, desc="Output HF bypass", mpn="YAGEO CC0603KRX7R9BB104", lcsc="C14663")
# Switched 3.3 V from the 5 V output (AP2114HA: 1 A, 65 µA quiescent, SOT-223 pin 1 = VIN,
# pin 2/tab = GND, pin 3 = VOUT).  Off whenever the 5 V is off (low-battery cutoff).
part("U6", "AP2114HA-3.3", "solar2s:LDO_SOT223_IGO", "Package_TO_SOT_SMD:SOT-223-3_TabPin2",
     {"1": V5, "2": GND, "3": V3}, "Diodes AP2114HA-3.3TRG1",
     "Switched 3.3 V for INA226, I2C pull-ups, J4 and (via JP1) Qwiic; ~300 mA continuous", lcsc="C460314")
C("C26", "10uF 50V", V5, GND, "GRM31CR61H106KA12L", C1206, "U6 input (datasheet: 4.7 uF ceramic)", lcsc="C77092")
C("C27", "10uF 50V", V3, GND, "GRM31CR61H106KA12L", C1206, "U6 output (datasheet: 4.7 uF ceramic)", lcsc="C77092")
R("R21", "2.2k", V5, "LED_PWR_A", desc="5V-on LED resistor", mpn="UNI-ROYAL 0603WAF2201T5E", lcsc="C4190")
part("D5", "BLUE", "Device:LED", LED0603, {"1": GND, "2": "LED_PWR_A"}, "Yongyu SZYY0603B", "5 V output on", lcsc="C434421")

# Test points (bare 1.5 mm pads, nothing to assemble)
for _i, (_net, _what) in enumerate(((GND, "ground"), (VCC_CHG, "charger input"), (VBAT, "battery rail"),
                                    (V5, "5 V output"), (V3, "switched 3.3 V"), (V3G, "gauge 3.3 V")), 1):
    part(f"TP{_i}", _net.lstrip("+"), "Connector:TestPoint", "TestPoint:TestPoint_Pad_D1.5mm", {"1": _net},
         "", f"Test point: {_what}")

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
POWER_NETS = [GND, BATN, VSOL_IN, VSOL, VCC_CHG, VBAT, VBAT_F, VBAT_RAW, V5, "CHG_QD", "CHG_SW", "CHG_CSP", "BUCK_SW"]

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
