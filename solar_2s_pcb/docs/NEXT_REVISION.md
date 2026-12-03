# Next board revision: open items

The current revision has been released to production, so these items were not
changed on it. Each one is a candidate for the next revision. None of them stops
the released board from working within its stated limits.

## Hardware

| Item | What happens now | Possible fix |
|---|---|---|
| Panel connected backwards (J1) | The input TVS conducts in the forward direction and holds the panel node at about −0.8 V. The INA226 (U5) inputs and VBUS are then below their −0.3 V absolute maximum, so U5 is likely damaged. | Put the reverse-blocking diode ahead of the INA226 shunt, or add a series P-FET at the panel input. |
| Battery connected backwards (J2) | Nothing blocks reverse current from the pack. | Reverse-battery P-FET (ideal-diode style) after F1. |
| 3.3 V rail after the 6.0 V cut-off | The 5 V output turns off, but the 3.3 V rail, the Qwiic ports (J5, J6) and the I2C pull-ups stay powered from the pack. A host attached to the pull-ups can be back-powered, and the pack keeps discharging. | Switch the 3.3 V loads with the same enable as the 5 V output, or add a load switch for the Qwiic ports. |
| 3.3 V budget | The MCP1703 (U3) supplies at most 250 mA, shared by the gauge, the INA226 and anything on the Qwiic ports. | State the Qwiic current limit in the README, or use a larger LDO. |

## Fabrication files

| Item | Detail |
|---|---|
| Released files vs. `export_fab.py` | The production order used `fab/solar-2s-8147-BOM.csv` and `fab/solar-2s-8147-CPL.csv`, which cover only the SMT parts. `export_fab.py` writes `fab/BOM.csv` and `fab/CPL.csv` instead, with all connectors and with Seeed and DigiKey columns, plus a Seeed CPL zip. For the next release, produce the order files with `export_fab.py`, or record how the 8147 files were made, so the release can be reproduced. The READMEs currently point at the 8147 files. |
| JLC rotation for U5 | U5's footprint changed from VSSOP-10 to TSSOP-10_3x3mm. The `C49851` correction in `export_fab.py` was worked out for the old footprint and should be checked again against the LCSC footprint drawing. |
| JLC rotation for J7 | The `C131337` correction `(0, 1.00, 0)` in `export_fab.py` has not been checked against the LCSC footprint drawing. |

## After the boards arrive

Record anything found during [TEST_PLAN.md](TEST_PLAN.md) here, so the next
revision starts from measured results.
