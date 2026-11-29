r"""
digikey_lookup.py  -  find a DigiKey part number for every part in design.py.

WHAT IT DOES
  1. Collects every unique manufacturer part number (MPN) from design.PARTS.
  2. Asks the DigiKey Product Information API (v4) about each one.
  3. Saves the answers to scripts/digikey_parts.json.

design.py reads that JSON file, so the schematic, the PCB and fab/BOM.csv
all pick up a "DigiKey" field.  The build itself never talks to the internet;
only this script does, and you only run it again when parts change.

HOW TO RUN
  Get API keys at https://developer.digikey.com (create an "app" with the
  Product Information API enabled), then:

      export DIGIKEY_CLIENT_ID=...       # never commit these!
      export DIGIKEY_CLIENT_SECRET=...
      python3 scripts/digikey_lookup.py

HOW THE DIGIKEY API WORKS (OAuth2 "client credentials" flow)
  * POST client id + secret to /v1/oauth2/token  -> short-lived access token.
  * Every product request then sends two headers:
        Authorization: Bearer <token>
        X-DIGIKEY-Client-Id: <client id>
  * One DigiKey *product* comes in several packagings ("variations"), each
    with its own DigiKey part number: Cut Tape (-1-ND), Tape & Reel (-2-ND),
    Digi-Reel (-6-ND)...  For hobby quantities Cut Tape is what you want, so
    that's the one we pick.

PARTS DIGIKEY DOESN'T SELL
  Many of the cheap passives/LEDs were chosen from JLCPCB's (Chinese) stock and
  aren't sold by DigiKey.  For those, EQUIVALENTS below names a same-spec part
  that DigiKey does stock.  The BOM marks those lines "equivalent" so you know
  the DigiKey part is a substitute, not the exact MPN JLCPCB will place.
"""
import json, os, re, sys, time
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from design import PARTS

API = "https://api.digikey.com"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "digikey_parts.json")

# ALIASES: the SAME part, just spelled differently on DigiKey.
# (JST's "(LF)(SN)" suffix = lead-free/tin plating; DigiKey drops it.)
ALIASES = {
    "JST B2B-XH-A(LF)(SN) (mates with XHP-2 housing)": "B2B-XH-A",
    "JST SM04B-SRSS-TB(LF)(SN)":                        "SM04B-SRSS-TB",
}

# EQUIVALENTS: design.py MPN -> a DIFFERENT part DigiKey stocks with the same
# value, package and (equal or better) ratings.  Use these if you hand-build
# the board from a DigiKey order; JLCPCB assembly still uses the LCSC part.
EQUIVALENTS = {
    # --- 0603 1 % thick-film resistors (UNI-ROYAL / FOJAN -> YAGEO RC series)
    "UNI-ROYAL 0603WAF1002T5E": "RC0603FR-0710KL",     # 10k
    "UNI-ROYAL 0603WAF1003T5E": "RC0603FR-07100KL",    # 100k
    "UNI-ROYAL 0603WAF1200T5E": "RC0603FR-07120RL",    # 120R
    "UNI-ROYAL 0603WAF1583T5E": "RC0603FR-07158KL",    # 158k
    "UNI-ROYAL 0603WAF2003T5E": "RC0603FR-07200KL",    # 200k
    "UNI-ROYAL 0603WAF2201T5E": "RC0603FR-072K2L",     # 2.2k
    "UNI-ROYAL 0603WAF2492T5E": "RC0603FR-0724K9L",    # 24.9k
    "UNI-ROYAL 0603WAF4701T5E": "RC0603FR-074K7L",     # 4.7k
    "UNI-ROYAL 0603WAF4873T5E": "RC0603FR-07487KL",    # 487k
    "FOJAN FRC0603F4323TS":     "RC0603FR-07432KL",    # 432k
    # --- 0603 50 V ceramics (FH -> YAGEO)
    "FH 0603B471K500NT":  "CC0603KRX7R9BB471",         # 470pF X7R
    "FH 0603CG3R3C500NT": "CC0603CRNPO9BN3R3",         # 3.3pF C0G
    # --- 0.13 R 1 W 2512 charge-current sense.  Vishay WSL (75 ppm/°C) rather
    #     than a cheap 600 ppm/°C part: this resistor SETS the charge current.
    "UNI-ROYAL 25121WF130LT4E": "WSL2512R1300FEA",
    # --- 0603 indicator LEDs (Lite-On LTST-C191 series)
    "KENTO KT-0603R":       "LTST-C191KRKT",           # red
    "Gui guang GL0603UG01": "LTST-C191KGKT",           # green
    "Yongyu SZYY0603B":     "LTST-C191TBKT",           # blue
    # --- 40 V 5 A Schottky, SMC (DigiKey's generic "SS54"s are reel-only)
    "SS54 SMC (40V 5A)": "B540C-13-F",
    # --- AO4407A: design names the UMW second-source; DigiKey sells the
    #     original Alpha & Omega part, same pinout and ratings.
    "AO4407A (UMW) -30V -12A P-FET": "AO4407A",
    # --- 1x06 2.54 mm male header (breakaway strip, cut to 6)
    "XFCN PZ254V-11-06P": "PREC006SAAN-RC",
}

# Parts DigiKey simply doesn't carry and that have no drop-in substitute.
# They get a note in the BOM instead of a DigiKey number.
NOT_AT_DIGIKEY = {
    "CN3722": "not sold by DigiKey - buy from LCSC (C77905) or AliExpress",
}


def clean_mpn(text):
    """design.py MPN fields are human-friendly, e.g.
         'UNI-ROYAL 0603WAF4873T5E'          -> '0603WAF4873T5E'
         'Bourns SRR1210-220M (22uH, 4.5 A)' -> 'SRR1210-220M'
         'AO4407A (UMW) -30V -12A P-FET'     -> 'AO4407A'
    Rule: drop ' (comments)', then take the first word that has a digit in it
    and is at least 4 characters long (manufacturer names have no digits)."""
    text = re.sub(r"\s\(.*?\)", "", text)
    for word in text.split():
        if any(ch.isdigit() for ch in word) and len(word) >= 4:
            return word
    return ""


def fix_url(u):
    """DigiKey sometimes gives protocol-relative links ('//mm.digikey.com/...')."""
    return "https:" + u if u.startswith("//") else u


def get_token(cid, secret):
    r = requests.post(f"{API}/v1/oauth2/token", timeout=30, data={
        "client_id": cid, "client_secret": secret, "grant_type": "client_credentials"})
    r.raise_for_status()
    return r.json()["access_token"]


def pick_variation(product):
    """Choose the DigiKey part number to buy: Cut Tape first, else whatever
    packaging is in stock, else the first one listed."""
    vs = product.get("ProductVariations") or []
    if not vs:
        return None
    def rank(v):
        pkg = (v.get("PackageType") or {}).get("Name", "")
        return (0 if "Cut Tape" in pkg else 1 if "Tube" in pkg or "Bulk" in pkg or "Tray" in pkg else 2,
                -(v.get("QuantityAvailableforPackageType") or 0))
    return sorted(vs, key=rank)[0]


def lookup(session, mpn):
    """Return the DigiKey product whose manufacturer part number matches mpn
    exactly (ignoring case), or None."""
    r = session.post(f"{API}/products/v4/search/keyword", timeout=30,
                     json={"Keywords": mpn, "Limit": 10})
    if r.status_code == 429:                      # rate limited: wait and retry once
        time.sleep(int(r.headers.get("Retry-After", "5")))
        r = session.post(f"{API}/products/v4/search/keyword", timeout=30,
                         json={"Keywords": mpn, "Limit": 10})
    r.raise_for_status()
    data = r.json()
    candidates = list(data.get("ExactMatches") or []) + list(data.get("Products") or [])
    for p in candidates:
        if p.get("ManufacturerProductNumber", "").upper() == mpn.upper():
            return p
    return None


def main():
    cid = os.environ.get("DIGIKEY_CLIENT_ID")
    secret = os.environ.get("DIGIKEY_CLIENT_SECRET")
    if not cid or not secret:
        sys.exit("Set DIGIKEY_CLIENT_ID and DIGIKEY_CLIENT_SECRET first (see top of this file).")

    s = requests.Session()
    s.headers.update({"Authorization": f"Bearer {get_token(cid, secret)}",
                      "X-DIGIKEY-Client-Id": cid,
                      "X-DIGIKEY-Locale-Currency": "USD"})

    mpns = sorted({p["mpn"] for p in PARTS if p["mpn"]})
    results = {}
    for field in mpns:
        if field in NOT_AT_DIGIKEY:
            print(f"  {'(none)':28s} {field}   [{NOT_AT_DIGIKEY[field]}]")
            results[field] = {"digikey": "", "note": NOT_AT_DIGIKEY[field]}
            continue
        equiv = field in EQUIVALENTS
        mpn = EQUIVALENTS.get(field) or ALIASES.get(field) or clean_mpn(field)
        prod = lookup(s, mpn) if mpn else None
        var = pick_variation(prod) if prod else None
        if not var:
            print(f"  NOT FOUND  {field!r}  (searched {mpn!r})")
            results[field] = {"digikey": "", "note": f"not found (searched {mpn})"}
            continue
        entry = {
            "digikey": var["DigiKeyProductNumber"],
            "manufacturer": (prod.get("Manufacturer") or {}).get("Name", ""),
            "mpn": prod["ManufacturerProductNumber"],
            "package": (var.get("PackageType") or {}).get("Name", ""),
            "stock": prod.get("QuantityAvailable", 0),
            "unit_price_usd": prod.get("UnitPrice", 0),
            "datasheet": fix_url(prod.get("DatasheetUrl", "")),   # used by fetch_datasheets.py
            "equivalent": equiv,           # True = substitute, not the exact design.py MPN
        }
        results[field] = entry
        print(f"  {entry['digikey']:28s} {field}" + ("   [equivalent]" if equiv else ""))

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False, sort_keys=True)
    missing = [k for k, v in results.items() if not v["digikey"] and k not in NOT_AT_DIGIKEY]
    found = sum(1 for v in results.values() if v["digikey"])
    print(f"\n{found}/{len(results)} have a DigiKey part number -> {os.path.relpath(OUT)}")
    if missing:
        print("Add these to EQUIVALENTS and re-run:", *missing, sep="\n  ")


if __name__ == "__main__":
    main()
