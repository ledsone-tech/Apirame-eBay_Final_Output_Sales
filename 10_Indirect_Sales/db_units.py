"""Pull Business Units Ordered from PostgreSQL into data/db_units.json.

The uploaded Business Report CSV has no units-ordered column and no date range, so the real
units_ordered is read from business_reports.amz_sales_and_traffic_by_asin, which does carry
units_ordered, ordered_product_sales, total_order_items, date, sub_source and market_place.
Browser JavaScript cannot reach PostgreSQL, so this snapshot is what the standalone HTML uses,
and it is labelled as PostgreSQL data in the UI, never merged into the uploaded figures.

Rows are aggregated per (account, child_asin) inside each window BEFORE anything joins them to
advertising data, so no ASIN can contribute its units twice.

SELECT only. Run: python db_units.py
"""
import datetime, json, os, sys

import psycopg2

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "db_units.json")
MARKETPLACE = 23
ACCOUNTS = {8: "LEDSone", 6: "DC Voltage"}
SETTLE_DAYS = 7

SQL = """
SELECT sub_source, child_asin,
       SUM(units_ordered)::int        AS units_ordered,
       SUM(total_order_items)::int    AS order_items,
       SUM(ordered_product_sales)::float AS sales,
       COUNT(DISTINCT date)           AS days
  FROM business_reports.amz_sales_and_traffic_by_asin
 WHERE market_place = %(mp)s
   AND sub_source = ANY(%(acct)s)
   AND date BETWEEN %(start)s AND %(end)s
   AND child_asin IS NOT NULL
 GROUP BY 1, 2
"""


def completed_window(days, today=None):
    today = today or datetime.date.today()
    end = today - datetime.timedelta(days=SETTLE_DAYS + 1)
    return end - datetime.timedelta(days=days - 1), end


def main():
    dsn = os.environ.get("WLP_SOURCE_DB_URL")
    if not dsn:
        sys.exit("WLP_SOURCE_DB_URL is not set - cannot reach the ledsone warehouse")
    conn = psycopg2.connect(dsn, connect_timeout=60)
    conn.set_session(readonly=True, autocommit=True)
    cur = conn.cursor()

    out = {"generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
           "source": "ledsone.business_reports.amz_sales_and_traffic_by_asin",
           "marketplace": "UK (23)", "windows": {}}
    for d in (7, 14):
        a, b = completed_window(d)
        cur.execute(SQL, {"mp": MARKETPLACE, "acct": list(ACCOUNTS),
                          "start": a.isoformat(), "end": b.isoformat()})
        rows = cur.fetchall()
        per = {}
        for ss, asin, u, oi, s, days in rows:
            per.setdefault(ACCOUNTS[ss], {})[asin] = [u or 0, oi or 0, round(s or 0, 2)]
        tot = {acct: [sum(v[0] for v in m.values()), sum(v[1] for v in m.values()),
                      round(sum(v[2] for v in m.values()), 2), len(m)]
               for acct, m in per.items()}
        out["windows"][str(d)] = {"start": a.isoformat(), "end": b.isoformat(),
                                  "by_account": per, "totals": tot}
        print(f"  last {d:>2} completed days {a} .. {b}")
        for acct, t in sorted(tot.items()):
            print(f"      {acct:<11} {t[3]:>6,} ASINs  units_ordered {t[0]:>7,}  "
                  f"order_items {t[1]:>7,}  sales {t[2]:>12,.2f}")
    conn.close()

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"wrote {OUT} ({os.path.getsize(OUT)/1e6:.2f} MB)")


if __name__ == "__main__":
    main()
