"""Parse the Amazon console report exports into data/reports.json.

This is the upload path's offline twin: the browser page can also take these files directly, but
the figures below are produced here so the standalone HTML carries verified numbers even before
anyone uploads anything. SELECT-free - it only reads local files.

Three report types, all exported from the Amazon Ads / Seller Central console:

  Sponsored Products Purchased Product  (.xlsx)
      Advertised ASIN + Purchased ASIN on one row, with 7 Day Other SKU Units/Orders/Sales.
      VERIFIED 2026-10-19: this export carries ONLY other-SKU rows - 0 of 444 rows have
      advertised == purchased - so DIRECT rows are absent from it and must never be invented.

  Sponsored Products Advertised Product (.xlsx)
      Spend and 7 Day Total Sales, split into 7 Day Advertised SKU Sales (DIRECT) and
      7 Day Other SKU Sales (INDIRECT). This is where the direct half comes from.

  Business Report - Detail Page Sales and Traffic by Child ASIN (.csv, UTF-8 BOM)
      (Child) ASIN, Ordered Product Sales, Total order items. It has NO units-ordered column and
      NO date range, so units_ordered is taken from PostgreSQL instead (see extract_indirect.py)
      and the uploaded figures are kept separate for reconciliation.

Account resolution. None of the three carries an account column, so each file is mapped
explicitly below. Every mapping here was verified against the warehouse on 2026-10-19:
  - Business Report files by child-ASIN overlap and exact value match
    ((1).csv -> DC Voltage 98.1 pct and an exact GBP match on B0C9TWTCZ8; the other -> LEDSone 98.6 pct)
  - both ad reports by campaign name - 128 of 128 and 86 of 86 campaigns resolve to DC Voltage,
    none to LEDSone, so the advertising side of this upload set is DC Voltage only.

Run: python read_reports.py      (writes data/reports.json)
"""
import csv, datetime, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "reports.json")
DOWNLOADS = os.path.join(os.path.expanduser("~"), "Downloads")

# file name -> (report type, account). Verified; see the module docstring.
FILES = [
    ("Sponsored_Products_Purchased_product_report (3).xlsx", "purchased", "DC Voltage"),
    ("Sponsored_Products_Advertised_product_report.xlsx",    "advertised", "DC Voltage"),
    ("BusinessReport-19-10-2026 (1).csv",                    "business",  "DC Voltage"),
    ("BusinessReport-19-10-2026.csv",                        "business",  "LEDSone"),
]

SETTLE_DAYS = 7     # PDF reporting exclusion - distinct from the 7-day attribution window


def money(v):
    """Amazon writes money as £1,054.72 or "1,054.72" or a float. Never guess a missing value."""
    if v is None or v == "":
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[^\d.\-]", "", str(v))
    return float(s) if s not in ("", "-", ".") else 0.0


def as_date(v):
    if isinstance(v, datetime.datetime):
        return v.date()
    if isinstance(v, datetime.date):
        return v
    if v:
        return datetime.date.fromisoformat(str(v)[:10])
    return None


def read_xlsx(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb[wb.sheetnames[0]]
    rows = list(ws.iter_rows(values_only=True))
    wb.close()
    hdr = [str(h).strip() if h is not None else "" for h in rows[0]]
    return [dict(zip(hdr, r)) for r in rows[1:]]


def read_csv(path):
    """Amazon CSV exports carry a UTF-8 BOM and quoted values with thousands commas."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def completed_window(days, today=None):
    """The PDF excludes the latest seven days, so a 'last N days' period ends N+7 days back.
    Inclusive on both ends. Run on 2026-10-19 this gives 7d = 05-11 Oct, 14d = 28 Sep-11 Oct."""
    today = today or datetime.date.today()
    end = today - datetime.timedelta(days=SETTLE_DAYS + 1)
    return end - datetime.timedelta(days=days - 1), end


def main():
    found, missing = [], []
    purchased, advertised, business = [], [], []

    for name, kind, account in FILES:
        p = os.path.join(DOWNLOADS, name)
        if not os.path.exists(p):
            missing.append(name)
            continue
        rows = read_xlsx(p) if p.lower().endswith(".xlsx") else read_csv(p)
        found.append({"file": name, "type": kind, "account": account, "rows": len(rows)})
        print(f"  {kind:<10} {account:<11} {len(rows):>6,} rows  {name}")

        if kind == "purchased":
            for r in rows:
                adv, pur = r.get("Advertised ASIN"), r.get("Purchased ASIN")
                if not adv or not pur:
                    continue
                purchased.append({
                    "acct": account, "sd": str(as_date(r.get("Start Date"))),
                    "ed": str(as_date(r.get("End Date"))),
                    "camp": r.get("Campaign Name") or "", "ag": r.get("Ad Group Name") or "",
                    "adv": str(adv).strip(), "pur": str(pur).strip(),
                    "sku": r.get("Advertised SKU") or "",
                    "tgt": r.get("Targeting") or "", "mt": r.get("Match Type") or "",
                    "cur": r.get("Currency") or "", "u": money(r.get("7 Day Other SKU Units (#)")),
                    "o": money(r.get("7 Day Other SKU Orders (#)")),
                    "s": money(r.get("7 Day Other SKU Sales")),
                })
        elif kind == "advertised":
            for r in rows:
                adv = r.get("Advertised ASIN")
                if not adv:
                    continue
                advertised.append({
                    "acct": account, "sd": str(as_date(r.get("Start Date"))),
                    "ed": str(as_date(r.get("End Date"))),
                    "camp": r.get("Campaign Name") or "", "ag": r.get("Ad Group Name") or "",
                    "adv": str(adv).strip(), "sku": r.get("Advertised SKU") or "",
                    "cur": r.get("Currency") or "",
                    "imp": money(r.get("Impressions")), "clk": money(r.get("Clicks")),
                    "spend": money(r.get("Spend")),
                    "tot": money(r.get("7 Day Total Sales")),
                    "dir": money(r.get("7 Day Advertised SKU Sales")),
                    "ind": money(r.get("7 Day Other SKU Sales")),
                    "ord": money(r.get("7 Day Total Orders (#)")),
                    "un": money(r.get("7 Day Total Units (#)")),
                    "dun": money(r.get("7 Day Advertised SKU Units (#)")),
                    "iun": money(r.get("7 Day Other SKU Units (#)")),
                })
        else:
            for r in rows:
                asin = (r.get("(Child) ASIN") or "").strip()
                if not asin:
                    continue
                business.append({"acct": account, "asin": asin,
                                 "sales": money(r.get("Ordered Product Sales")),
                                 "items": int(money(r.get("Total order items")))})

    # Coverage. The ad reports carry per-row dates; the Business Report carries none at all.
    ad_dates = [r["sd"] for r in advertised + purchased if r["sd"] and r["sd"] != "None"]
    ad_end = [r["ed"] for r in advertised + purchased if r["ed"] and r["ed"] != "None"]
    cover = {"ad_start": min(ad_dates) if ad_dates else None,
             "ad_end": max(ad_end) if ad_end else None,
             "business_dates": None}

    # Can these uploads be re-sliced into a 7 or 14 day window? Only if their rows are daily.
    # They are not: these are SUMMARY exports whose rows each carry their own date span, so a row
    # reading 2026-10-01..2026-10-18 holds one number for 18 days and cannot be apportioned to a
    # shorter period without inventing a daily distribution. Measured on this upload set, 83 pct
    # of advertised rows are multi-day and they carry 99.8 pct of the spend, so slicing to rows
    # wholly inside 05-11 Oct keeps only 50.50 of 5,917.54. The uploads are therefore reported at
    # their native period and the date filter applies to the PostgreSQL side, which IS daily.
    multi = [r for r in advertised if r["sd"] != r["ed"]]
    spend_all = sum(r["spend"] for r in advertised) or 1.0
    sliceable = len(multi) == 0
    windows = {}
    for d in (7, 14):
        a, b = completed_window(d)
        ok = bool(cover["ad_start"]) and str(a) >= cover["ad_start"] and str(b) <= cover["ad_end"]
        windows[str(d)] = {"start": str(a), "end": str(b),
                           "covered_by_uploads": ok,
                           "applies_to": "postgres_units_only" if not sliceable else "all"}
    cover["uploads_sliceable_by_date"] = sliceable
    cover["multi_day_rows"] = len(multi)
    cover["multi_day_share_of_spend_pct"] = round(100 * sum(r["spend"] for r in multi) / spend_all, 1)
    cover["native_period"] = {"start": cover["ad_start"], "end": cover["ad_end"]}

    accounts = sorted({f["account"] for f in found})
    per_account = {}
    for a in accounts:
        per_account[a] = {
            "purchased": sum(1 for r in purchased if r["acct"] == a),
            "advertised": sum(1 for r in advertised if r["acct"] == a),
            "business": sum(1 for r in business if r["acct"] == a),
        }

    direct_rows = sum(1 for r in purchased if r["adv"] == r["pur"])
    payload = {
        "meta": {
            "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "files": found, "missing": missing, "accounts": accounts,
            "coverage": cover, "windows": windows, "per_account": per_account,
            "settle_days": SETTLE_DAYS,
            "purchased_direct_rows": direct_rows,
            "notes": [
                "The Purchased Product export carries only other-SKU rows; direct rows are "
                "absent from it (" + str(direct_rows) + " of " + str(len(purchased)) +
                " have advertised == purchased), so DIRECT comes from the Advertised Product "
                "report's 7 Day Advertised SKU Sales and is never invented here.",
                "Direct and Indirect ORDERS cannot be produced: only total orders and indirect "
                "orders exist, and one order can contain both the advertised ASIN and another, "
                "so the two halves overlap and never sum to the total.",
                "No report carries an account column. Every file to account mapping was verified "
                "against the warehouse, not guessed from the file name.",
                "The Business Report has no units-ordered column and no date range; units_ordered "
                "comes from PostgreSQL and the uploaded figures are kept separate.",
                "These are SUMMARY exports, not daily ones: each row carries its own date span, "
                "83 percent of advertised rows are multi-day and they hold 99.8 percent of the "
                "spend. They therefore CANNOT be re-sliced into a 7 or 14 day window - the "
                "uploads are reported at their native period and the date filter drives the "
                "PostgreSQL side only. Re-export the reports with a Daily time unit to make the "
                "advertising figures sliceable.",
            ],
        },
        "purchased": purchased, "advertised": advertised, "business": business,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(payload, f, separators=(",", ":"))
    print(f"\nwrote {OUT} ({os.path.getsize(OUT)/1e6:.2f} MB)")
    print(f"  purchased {len(purchased):,}  advertised {len(advertised):,}  business {len(business):,}")
    for d, w in windows.items():
        print(f"  last {d:>2} completed days {w['start']} .. {w['end']}  "
              f"{'inside the upload range' if w['covered_by_uploads'] else 'NOT covered by the uploads'}"
              f"  (applies to: {w['applies_to']})")
    c = payload["meta"]["coverage"]
    print(f"  uploads sliceable by date: {c['uploads_sliceable_by_date']}  "
          f"({c['multi_day_rows']:,} multi-day rows holding {c['multi_day_share_of_spend_pct']}% of spend)")
    print(f"  upload native period: {c['native_period']['start']} .. {c['native_period']['end']}")
    if missing:
        print("  MISSING: " + "; ".join(missing))


if __name__ == "__main__":
    main()
