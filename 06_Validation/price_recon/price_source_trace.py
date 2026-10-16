"""Price source trace for one eBay listing (read-only): every listing variation SKU vs the Price & SKU tab.

    python price_source_trace.py <ebay_id> [<dashboard dump json.gz>]
Sources: order_management_copy public.order_transaction (Completed eBay orders, Sep 2025 / Sep 2026: historical sold price
= SUM(item_price x qty) / SUM(qty)), ledsone listings.ebay_listings (CURRENT listing variation price; no price history is
stored anywhere for eBay), and the rendered dashboard cells (dashboard_dump.py). Writes reports/price_source_trace_<today>.csv.
"""
import csv, datetime, gzip, json, os, pathlib, sys
from decimal import Decimal, ROUND_HALF_UP
import psycopg2

BASE = pathlib.Path(__file__).resolve().parents[2]
ID = sys.argv[1]
DUMP = sys.argv[2] if len(sys.argv) > 2 else None


def q(dsn, sql, args):
    c = psycopg2.connect(dsn); c.set_session(readonly=True, autocommit=True); cur = c.cursor(); cur.execute(sql, args)
    r = cur.fetchall(); c.close(); return r


omc = q(os.environ["DATABASE_URL"], """SELECT CASE WHEN order_date < '2026-01-01' THEN 'LY' ELSE 'TY' END, sku,
        SUM(item_price * quantity)::numeric, SUM(quantity)::numeric, COUNT(DISTINCT order_id)
        FROM public.order_transaction WHERE source_name='EBAY' AND order_status='Completed' AND item_id=%s
        AND ((order_date >= '2025-09-01' AND order_date < '2025-10-01') OR (order_date >= '2026-09-01' AND order_date < '2026-10-01'))
        GROUP BY 1, 2""", (ID,))
sold = {(p, s): (pxq, u, o) for p, s, pxq, u, o in omc}
lst = q(os.environ["WLP_SOURCE_DB_URL"], """SELECT sku, price, currency, quantity, updated_at::date FROM listings.ebay_listings
        WHERE item_id=%s AND is_child=1 ORDER BY sku""", (ID,))
dash = {}
if DUMP:
    for r in json.load(gzip.open(DUMP) if DUMP.endswith(".gz") else open(DUMP, encoding="utf-8"))["out"]:
        if r[0] == ID:
            dash[r[3]] = {"ly": r[15], "ty": r[16], "tyo": r[17], "acct": r[1], "mp": r[2]}
skus = sorted({s for s, *_ in lst} | set(dash) | {s for _, s in sold})
f2 = lambda pxq, u: str((pxq / u).quantize(Decimal("0.01"), ROUND_HALF_UP)) if u else ""
rows = []
for s in skus:
    li = next((x for x in lst if x[0] == s), None)
    ly, ty = sold.get(("LY", s)), sold.get(("TY", s))
    d = dash.get(s)
    ty_src = f2(ty[0], ty[1]) if ty else ""
    ly_src = f2(ly[0], ly[1]) if ly else ""
    shown_ty = (d["ty"] or "").lstrip("£€$") if d else None
    shown_ly = (d["ly"] or "").lstrip("£€$") if d else None
    if d is None:
        status = "NOT A DASHBOARD ROW"
        reason = ("G: listing variation with no Completed order in Sep 2025 or Sep 2026; the eBay ID has order SKUs, so the Price tab "
                  "lists those (grain rule: order SKUs, else listing SKUs). No September price exists in any source; the current "
                  "listing price is not a historical price") if not (ly or ty) else "E: sold but not a dashboard row - CHECK"
    else:
        ok = shown_ty == ty_src and shown_ly == ly_src
        status = "MATCH" if ok else "MISMATCH"
        reason = "" if ty else "A: no Completed order of this SKU on this eBay ID in Sep 2026 (This Year Price blank, never 0)"
        if ok and not ly:
            reason += ("; " if reason else "") + "A: no Completed order in Sep 2025 (Last Year Price blank)"
    rows.append([ID, s, ty_src, int(ty[1]) if ty else "", ly_src, int(ly[1]) if ly else "",
                 "Completed eBay orders: SUM(item_price x qty) / SUM(qty)", "order_management_copy.public.order_transaction",
                 li[1] if li else "", li[2] if li else "", li[4] if li else "", "ledsone.listings.ebay_listings (current price only; no history)",
                 "" if d is None else d["ty"], "" if d is None else d["ly"], "" if d is None else d["tyo"], status, reason])
out = BASE / "06_Validation" / "reports" / f"price_source_trace_{datetime.date.today().isoformat()}.csv"
with open(out, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["ebay_id", "sku", "sep2026_sold_price (source)", "sep2026_units", "sep2025_sold_price (source)", "sep2025_units",
                "source type", "source table", "current_listing_price", "currency", "listing_price_synced", "listing price table",
                "dashboard_this_year_price", "dashboard_last_year_price", "dashboard_sep2026_orders", "match_status", "blank_reason"])
    w.writerows(rows)
from collections import Counter
print(out, len(rows), Counter(r[15] for r in rows))
