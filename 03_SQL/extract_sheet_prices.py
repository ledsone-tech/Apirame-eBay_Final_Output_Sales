"""PVC price sheet -> authoritative eBay Price for the SKUs it prices (read-only source).

Business decision 2026-10-09 (supersedes 2026-10-08 fill-only): the PVC price sheet
https://docs.google.com/spreadsheets/d/1yA8piHdGj-dvRzYu4WIXrdyExyyaha_ZxCbxLVC06OM (tabs abinaya, arudchelvi)
is Ledsone UK pricing. Wherever it has a valid "finalize rec price" for a SKU, the page shows that price - EXACT,
half-up to 2 dp, no x.x9 rounding - on channel `ledsone` ONLY, even where BLOS has its own Recommended Price.
Every other channel (electricalsone, sunsone, Germany) shows the BLOS Recommended Price.

Also carries the sheet balance price (healthy) per SKU, still shown only where BLOS has no must_reach_gbp on ledsone.
Writes 04_HTML_Report/data/ebay_price_sheet_fill.json and the raw xlsx to 05_Evidence/price_sources/<date>/.
"""
import datetime, io, json, os, urllib.request
from decimal import Decimal, ROUND_HALF_UP
import openpyxl

SHEET_ID = "1yA8piHdGj-dvRzYu4WIXrdyExyyaha_ZxCbxLVC06OM"
CHANNEL = "ledsone"
BASE = os.path.join(os.path.dirname(__file__), "..")
OUT = os.path.join(BASE, "04_HTML_Report", "data", "ebay_price_sheet_fill.json")
EV = os.path.join(BASE, "05_Evidence", "price_sources")
NEED = ("sku", "finalize rec price", "postage included in price")
BALANCE = ("balance price - healthy", "must_reach_gbp")   # the balance-price column (named differently per tab)


def exact2(v):
    """The sheet's finalize rec price exactly as the sheet shows it: half-up to 2 dp, never x.x9-rounded."""
    return v.quantize(Decimal("0.01"), ROUND_HALF_UP)


def main():
    url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=xlsx"
    raw = urllib.request.urlopen(url, timeout=120).read()
    day = datetime.date.today().isoformat()
    os.makedirs(os.path.join(EV, day), exist_ok=True)
    with open(os.path.join(EV, day, "pvc_price_sheet.xlsx"), "wb") as f:
        f.write(raw)
    wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True)
    prices, skipped = {}, []
    for tab in wb.sheetnames:
        rows = [r for r in wb[tab].iter_rows(values_only=True) if any(c not in (None, "", " ") for c in r)]
        if not rows:
            continue
        hdr = [str(h).strip().lower() if h is not None else "" for h in rows[0]]
        missing = [h for h in NEED if h not in hdr]
        if missing:
            raise SystemExit(f"sheet tab {tab!r}: columns {missing} not found - layout changed, stop")
        ix = {h: hdr.index(h) for h in NEED}
        bal = [hdr.index(h) for h in BALANCE if h in hdr]
        if len(bal) != 1:
            raise SystemExit(f"sheet tab {tab!r}: expected exactly one balance-price column of {BALANCE} - stop")
        for r in rows[1:]:
            sku = str(r[ix["sku"]]).strip() if r[ix["sku"]] not in (None, "") else ""
            fin, inc = r[ix["finalize rec price"]], str(r[ix["postage included in price"]] or "").strip().lower()
            if not sku or not isinstance(fin, (int, float)) or inc not in ("yes", "no"):
                skipped.append({"tab": tab, "row": r[:6]})
                continue
            if sku in prices and prices[sku]["tab"] != tab:
                raise SystemExit(f"SKU {sku} is in two tabs - ask the business which price applies")
            b = r[bal[0]]
            prices[sku] = {"price": str(exact2(Decimal(repr(fin)))), "postage": "I" if inc == "yes" else "N",
                           "balance": str(Decimal(repr(b)).quantize(Decimal("0.01"))) if isinstance(b, (int, float)) else None,
                           "finalize_rec_price": fin, "tab": tab}
    out = {"source": f"Google Sheet {SHEET_ID} (tabs {', '.join(wb.sheetnames)})", "read_at": datetime.datetime.now().isoformat(timespec="seconds"),
           "channel": CHANNEL, "rule": "authoritative eBay Price on channel ledsone only (the sheet is Ledsone UK pricing); every other channel shows BLOS",
           "rounding": "finalize rec price exact, half-up to 2 dp", "prices": prices, "skipped_rows": skipped}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, ensure_ascii=False, default=str)
    per_tab = {t: sum(p["tab"] == t for p in prices.values()) for t in wb.sheetnames}
    print(f"{len(prices)} sheet prices written {per_tab}; {len(skipped)} rows skipped")


if __name__ == "__main__":
    main()
