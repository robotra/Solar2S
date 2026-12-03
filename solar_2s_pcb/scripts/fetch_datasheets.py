r"""
fetch_datasheets.py  -  download a datasheet PDF for every part on the board.

Two sets, because the board can be built two ways:

  docs/datasheets/lcsc/      (at the repository root) the parts JLCPCB actually places (from the BOM's
                             "LCSC Part #" column), downloaded from LCSC.
                             -> use these for the JLCPCB-assembled board.
  docs/datasheets/digikey/   the parts on the DigiKey order (digikey_parts.json),
                             downloaded from the links DigiKey's API gave.
                             Where DigiKey sells a substitute, this is the
                             substitute's datasheet.

It also writes docs/datasheets/README.md, a table of which file belongs to
which reference designators.

    python3 scripts/fetch_datasheets.py

No API keys needed: LCSC's product endpoint is public, and the DigiKey links
were saved by digikey_lookup.py.  Files already downloaded are skipped, so
re-running only fetches what's new.
"""
import json, os, re, sys, time
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from design import PARTS

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.abspath(os.path.join(HERE, "..", "..", "docs", "datasheets"))   # repository-root docs/
DK_JSON = os.path.join(HERE, "digikey_parts.json")

# A normal browser User-Agent: several manufacturer sites refuse "python-requests".
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"}


# Some links DigiKey gives are product WEB PAGES, not PDFs.  These point
# straight at the PDF instead (keyed by manufacturer part number).
URL_FIXES = {
    "AO4407A":       "https://www.aosmd.com/res/datasheets/AO4407A.pdf",
    "INA226AIDGSR":  "https://www.ti.com/lit/ds/symlink/ina226.pdf",
    "LMR33620ADDAR": "https://www.ti.com/lit/ds/symlink/lmr33620.pdf",
}


def safe_name(text):
    """Turn a part number into a safe file name: 'MAX17261METD+' -> 'MAX17261METD+',
    'B2B-XH-A(LF)(SN)' -> 'B2B-XH-A_LF__SN_', 'MCP1703AT-3302E/CB' -> 'MCP1703AT-3302E_CB'."""
    return re.sub(r"[^A-Za-z0-9.+-]", "_", text)


def refkey(r):
    m = re.match(r"([A-Z]+)(\d+)", r)
    return (m.group(1), int(m.group(2)))


def download(url, path):
    """Fetch url into path.  Returns 'ok', 'cached' or an error message.
    Checks the first bytes are '%PDF' so an error web page is never saved
    as if it were a datasheet."""
    if os.path.exists(path):
        return "cached"
    try:
        r = requests.get(url, headers=UA, timeout=60, allow_redirects=True)
    except requests.RequestException as e:
        return f"error: {e.__class__.__name__}"
    if r.status_code != 200:
        return f"HTTP {r.status_code}"
    if not r.content.startswith(b"%PDF"):
        return "not a PDF (link points to a web page)"
    with open(path, "wb") as f:
        f.write(r.content)
    return "ok"


def lcsc_pdf_url(code):
    """Ask LCSC's public product endpoint for a part's datasheet link."""
    r = requests.get("https://wmsc.lcsc.com/ftps/wm/product/detail",
                     params={"productCode": code}, headers=UA, timeout=30)
    r.raise_for_status()
    res = r.json().get("result") or {}
    return res.get("pdfUrl") or "", res.get("productModel") or ""


def main():
    # Group reference designators by part, skipping mounting holes.
    parts = [p for p in PARTS if not p["ref"].startswith("H")]
    index = []          # rows for the README table

    # ---------------- 1. LCSC (what JLCPCB places) ----------------
    out = os.path.join(DOCS, "lcsc"); os.makedirs(out, exist_ok=True)
    by_lcsc = {}
    for p in parts:
        if p["lcsc"]:
            by_lcsc.setdefault(p["lcsc"], []).append(p["ref"])
    print(f"LCSC: {len(by_lcsc)} parts")
    for code, refs in sorted(by_lcsc.items(), key=lambda kv: refkey(min(kv[1], key=refkey))):
        try:
            url, model = lcsc_pdf_url(code)
            status = "" if url else "LCSC has no datasheet"
        except Exception as e:
            url, model, status = "", "", f"lookup failed: {e.__class__.__name__}"
        fname = f"{code}_{safe_name(model or code)}.pdf"
        if url:
            status = download(url, os.path.join(out, fname))
        print(f"  {status:10.10s} {fname}")
        index.append(("LCSC", ", ".join(sorted(refs, key=refkey)), f"{code} {model}",
                      f"lcsc/{fname}" if status in ("ok", "cached") else "", status))
        time.sleep(0.5)          # be polite to LCSC's servers

    # ---------------- 2. DigiKey (what you'd hand-build from) ----------------
    out = os.path.join(DOCS, "digikey"); os.makedirs(out, exist_ok=True)
    dk = json.load(open(DK_JSON, encoding="utf-8"))
    by_url = {}         # one download per URL: ten YAGEO resistors share one PDF
    for p in parts:
        e = dk.get(p["mpn"], {})
        url = URL_FIXES.get(e.get("mpn", "")) or e.get("datasheet")
        if url:
            g = by_url.setdefault(url, {"mpns": [], "refs": []})
            if e["mpn"] not in g["mpns"]:
                g["mpns"].append(e["mpn"])
            g["refs"].append(p["ref"])
    print(f"DigiKey: {len(by_url)} distinct datasheets")
    for url, g in sorted(by_url.items(), key=lambda kv: refkey(min(kv[1]["refs"], key=refkey))):
        fname = safe_name(g["mpns"][0]) + ".pdf"
        status = download(url, os.path.join(out, fname))
        print(f"  {status:10.10s} {fname}")
        index.append(("DigiKey", ", ".join(sorted(g["refs"], key=refkey)), ", ".join(g["mpns"]),
                      f"digikey/{fname}" if status in ("ok", "cached") else url, status))

    # ---------------- 3. index ----------------
    with open(os.path.join(DOCS, "README.md"), "w", encoding="utf-8") as f:
        f.write("# Datasheets\n\nGenerated by `scripts/fetch_datasheets.py`.\n\n"
                "- `lcsc/` holds the parts JLCPCB places on the assembled board.\n"
                "- `digikey/` holds the parts on a DigiKey order. Some are same-spec substitutes; "
                "see the BOM's DigiKey Note column.\n\n"
                "| Source | Refs | Part | File |\n|---|---|---|---|\n")
        for src, refs, part, link, status in index:
            if link.startswith("http"):
                cell = f"[open on maker's site]({link}) (site blocked the script; works in a browser)"
            elif link:
                cell = f"[{os.path.basename(link)}]({link})"
            else:
                cell = f"missing ({status})"
            f.write(f"| {src} | {refs} | {part} | {cell} |\n")
    bad = [r for r in index if r[4] not in ("ok", "cached")]
    print(f"\n{len(index) - len(bad)}/{len(index)} downloaded -> {os.path.relpath(DOCS)}")
    for r in bad:
        print(f"  FAILED {r[0]} {r[2]}: {r[4]}")


if __name__ == "__main__":
    main()
