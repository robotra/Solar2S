r"""
check_stock.py  -  live LCSC stock and price for every part in design.py.

    python3 scripts/check_stock.py            # quantity for 1 board
    python3 scripts/check_stock.py 5          # quantity for 5 boards

For each LCSC part number it asks LCSC's public product endpoint how many are
in stock and what one costs, then flags any line where LCSC has fewer than
you need.  No API key needed.

NOTE: JLCPCB's assembly service keeps its OWN stock, separate from LCSC's
shop.  They're usually close, and JLC's "basic" parts (common resistors and
capacitors) are almost always available for assembly even when the LCSC shop
shows 0.  JLCPCB's BOM tool shows the real assembly stock when you order -
treat this script as an early warning.
"""
import os, re, sys, time
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from design import PARTS

UA = {"User-Agent": "Mozilla/5.0"}


def lcsc_info(code):
    """Return (model, stock, unit_price_usd, min_order) for one LCSC code."""
    r = requests.get("https://wmsc.lcsc.com/ftps/wm/product/detail",
                     params={"productCode": code}, headers=UA, timeout=30)
    r.raise_for_status()
    res = r.json().get("result") or {}
    prices = res.get("productPriceList") or [{}]
    return (res.get("productModel", "?"), res.get("stockNumber", 0) or 0,
            prices[0].get("usdPrice", 0) or 0, res.get("minBuyNumber", 1) or 1)


def refkey(r):
    m = re.match(r"([A-Z]+)(\d+)", r)
    return (m.group(1), int(m.group(2)))


def main():
    boards = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    by_code, no_code = {}, []
    for p in PARTS:
        if p["ref"].startswith("H"):           # mounting holes
            continue
        if p["lcsc"]:
            by_code.setdefault(p["lcsc"], []).append(p["ref"])
        else:
            no_code.append(p["ref"])

    low, total = [], 0.0
    print(f"{'LCSC':10} {'part':28} {'need':>5} {'stock':>9} {'$ each':>8}  refs")
    for code, refs in sorted(by_code.items(), key=lambda kv: refkey(min(kv[1], key=refkey))):
        need = len(refs) * boards
        try:
            model, stock, price, moq = lcsc_info(code)
        except Exception as e:
            model, stock, price, moq = f"lookup failed ({e.__class__.__name__})", 0, 0, 1
        flag = "  <-- LOW" if stock < need else ""
        if flag:
            low.append((code, model, need, stock))
        total += price * max(need, moq)
        print(f"{code:10} {model[:28]:28} {need:5d} {stock:9d} {price:8.4f}  "
              f"{','.join(sorted(refs, key=refkey))}{flag}")
        time.sleep(0.3)                         # be polite to LCSC

    print(f"\nParts cost for {boards} board(s) at LCSC single-piece prices "
          f"(respecting minimum order quantities): ~${total:.2f}")
    if no_code:
        print("No LCSC number:", ", ".join(no_code))
    if low:
        print("\nLOW STOCK at LCSC (check JLCPCB's BOM tool; basic parts often still assemble):")
        for code, model, need, stock in low:
            print(f"  {code} {model}: need {need}, LCSC has {stock}")
    else:
        print("\nAll parts in stock at LCSC.")


if __name__ == "__main__":
    main()
