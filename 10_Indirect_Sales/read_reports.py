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
  - every ad report by campaign name, re-verified 2026-10-21 over all eight of them. Each file's
    campaign names resolve to its own account and to no other, with nothing unresolved:

        LEDSone     SP advertised 212/212   SP purchased 144/144
                    SD advertised  12/12    SD purchased   3/3
        DC Voltage  SP advertised 128/128   SP purchased  86/86
                    SD advertised  18/18    SD purchased   2/2

    Both accounts now carry a full advertising side. Before 2026-10-21 only DC Voltage did, and
    "All Accounts" therefore meant DC Voltage advertising against two accounts' Business Reports.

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
    ("Sponsored_Display_Purchased_product_report.xlsx",      "sdpurchased", "DC Voltage"),
    ("Sponsored_Display_Advertised_product_report.xlsx",     "sdadvertised", "DC Voltage"),
    ("BusinessReport-19-10-2026 (1).csv",                    "business",  "DC Voltage"),
    # The LEDSone advertising side, added 2026-10-21. Ownership verified the same way as the
    # DC Voltage files and recorded in the docstring: 371 of 371 campaign names across these four
    # files resolve to sub_source 8 = LEDSone in amazon_campaigns.campaigns, none to DC Voltage.
    ("Led-Sponsored_Products_Purchased_product_report (5).xlsx",  "purchased",    "LEDSone"),
    ("Led-Sponsored_Products_Advertised_product_report (3).xlsx", "advertised",   "LEDSone"),
    ("led-Sponsored_Display_Purchased_product_report (1).xlsx",   "sdpurchased",  "LEDSone"),
    ("led-Sponsored_Display_Advertised_product_report (1).xlsx",  "sdadvertised", "LEDSone"),
    # The LEDSone Business Report was renamed in Downloads between 19 and 20 Oct 2026. Same export:
    # it holds the same 6,067 rows this project read before (11,269 total - 5,202 DC Voltage), it
    # overlaps the DC Voltage file on only 22 ASINs, and 50 of 50 sampled child ASINs are listed
    # under sub_source 8 = LEDSone in listings.amazon_listings. The old name is kept so an older
    # Downloads folder still resolves.
    ("Led-BusinessReport-19-10-2026.csv",                    "business",  "LEDSone"),
    ("BusinessReport-19-10-2026.csv",                        "business",  "LEDSone"),
]

# Alternate names for a report already listed above. One is expected to be absent, so it is only
# reported missing when its account still has no report of that type - otherwise every run would
# claim a missing file that nothing is waiting for.
ALIASES = {"BusinessReport-19-10-2026.csv"}

# Column names per report type, read off the real exports on 2026-10-20. SP and SD do not share
# them: SP attributes over 7 days and splits advertised-SKU from other-SKU sales, SD attributes
# over 14 days and calls the cross-ASIN side "Brand Halo". The SD Advertised Product export has
# NO own/other split at all - those four entries are None, which travels into the JSON as null
# and means "not provided by this report", never 0.
SPEC = {
    "purchased": {
        "t": "SP", "fam": "purchased", "win": "7 day Other SKU",
        "o": "7 Day Other SKU Orders (#)", "u": "7 Day Other SKU Units (#)",
        "s": "7 Day Other SKU Sales",
    },
    "sdpurchased": {
        "t": "SD", "fam": "purchased", "win": "14 day Brand Halo",
        "o": "14 Day Brand Halo ASIN Orders (#)", "u": "14 Day Brand Halo ASIN Units (#)",
        "s": "14 Day Brand Halo ASIN Sales",
    },
    "advertised": {
        "t": "SP", "fam": "advertised", "win": "7 day",
        "tot": "7 Day Total Sales", "ord": "7 Day Total Orders (#)",
        "un": "7 Day Total Units (#)", "dir": "7 Day Advertised SKU Sales",
        "ind": "7 Day Other SKU Sales", "dun": "7 Day Advertised SKU Units (#)",
        "iun": "7 Day Other SKU Units (#)",
    },
    "sdadvertised": {
        "t": "SD", "fam": "advertised", "win": "14 day",
        "tot": "14 Day Total Sales", "ord": "14 Day Total Orders (#)",
        "un": "14 Day Total Units (#)", "dir": None, "ind": None, "dun": None, "iun": None,
    },
    "business": {"fam": "business"},
}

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

    loaded = set()
    for name, kind, account in FILES:
        p = os.path.join(DOWNLOADS, name)
        if not os.path.exists(p):
            if name not in ALIASES or (kind, account) not in loaded:
                missing.append(name)
            continue
        if name in ALIASES and (kind, account) in loaded:
            continue
        loaded.add((kind, account))
        rows = read_xlsx(p) if p.lower().endswith(".xlsx") else read_csv(p)
        found.append({"file": name, "type": kind, "account": account, "rows": len(rows)})
        print(f"  {kind:<10} {account:<11} {len(rows):>6,} rows  {name}")

        spec = SPEC[kind]

        def opt(row, col):
            """A metric this report does not define stays None - money() would make it 0.0, and a
            0 reads as a measurement rather than as a column the export never had."""
            return None if col is None else money(row.get(col))

        if spec["fam"] == "purchased":
            for r in rows:
                adv, pur = r.get("Advertised ASIN"), r.get("Purchased ASIN")
                if not adv or not pur:
                    continue
                purchased.append({
                    "acct": account, "t": spec["t"], "win": spec["win"],
                    "src": name,
                    "sd": str(as_date(r.get("Start Date"))),
                    "ed": str(as_date(r.get("End Date"))),
                    "camp": r.get("Campaign Name") or "", "ag": r.get("Ad Group Name") or "",
                    "adv": str(adv).strip(), "pur": str(pur).strip(),
                    "sku": r.get("Advertised SKU") or "",
                    "tgt": r.get("Targeting") or "", "mt": r.get("Match Type") or "",
                    "pf": r.get("Portfolio name") or "",
                    "cur": r.get("Currency") or "", "u": money(r.get(spec["u"])),
                    "o": money(r.get(spec["o"])),
                    "s": money(r.get(spec["s"])),
                })
        elif spec["fam"] == "advertised":
            for r in rows:
                adv = r.get("Advertised ASIN")
                if not adv:
                    continue
                advertised.append({
                    "acct": account, "t": spec["t"], "win": spec["win"],
                    "src": name,
                    "sd": str(as_date(r.get("Start Date"))),
                    "ed": str(as_date(r.get("End Date"))),
                    "camp": r.get("Campaign Name") or "", "ag": r.get("Ad Group Name") or "",
                    "adv": str(adv).strip(), "sku": r.get("Advertised SKU") or "",
                    "pf": r.get("Portfolio name") or "",
                    "cur": r.get("Currency") or "",
                    "imp": money(r.get("Impressions")), "clk": money(r.get("Clicks")),
                    "spend": money(r.get("Spend")),
                    "tot": money(r.get(spec["tot"])),
                    "dir": opt(r, spec["dir"]),
                    "ind": opt(r, spec["ind"]),
                    "ord": money(r.get(spec["ord"])),
                    "un": money(r.get(spec["un"])),
                    "dun": opt(r, spec["dun"]),
                    "iun": opt(r, spec["iun"]),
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

    # Per advertising type, because the two behave differently and neither fact may be stated of
    # the other. Measured on this upload set, not assumed.
    by_type = {}
    for t in ("SP", "SD"):
        tp = [r for r in purchased if r.get("t") == t]
        ta = [r for r in advertised if r.get("t") == t]
        if not tp and not ta:
            continue
        sds = [r["sd"] for r in tp + ta if r["sd"] and r["sd"] != "None"]
        eds = [r["ed"] for r in tp + ta if r["ed"] and r["ed"] != "None"]
        by_type[t] = {
            "purchased_rows": len(tp), "advertised_rows": len(ta),
            "purchased_window": (tp[0]["win"] if tp else None),
            "advertised_window": (ta[0]["win"] if ta else None),
            "period": {"start": min(sds) if sds else None, "end": max(eds) if eds else None},
            "purchased_direct_rows": sum(1 for r in tp if r["adv"] == r["pur"]),
            "advertised_rows_without_split": sum(1 for r in ta if r["dir"] is None),
            "campaigns": len({(r["acct"], r["camp"]) for r in ta}),
            "spend": round(sum(r["spend"] for r in ta), 2),
            "attributed_sales": round(sum(r["tot"] for r in ta), 2),
            "cross_asin_orders": sum(r["o"] for r in tp if r["adv"] != r["pur"]),
            "cross_asin_sales": round(sum(r["s"] for r in tp if r["adv"] != r["pur"]), 2),
        }

    payload = {
        "meta": {
            "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
            # Marks this payload as the snapshot baked into the page at build time, as opposed to
            # one the viewer assembled from their own files in the browser. The page labels the two
            # differently and never mixes them, so the distinction has to travel with the data.
            "source": "preloaded",
            "files": found, "missing": missing, "accounts": accounts,
            "coverage": cover, "windows": windows, "per_account": per_account,
            "settle_days": SETTLE_DAYS,
            "purchased_direct_rows": direct_rows,
            "by_type": by_type,
            "notes": [
                "The Sponsored Products Purchased Product export carries only other-SKU rows, so "
                "its direct rows are absent and DIRECT comes from the Advertised Product report's "
                "7 Day Advertised SKU Sales, never invented. The Sponsored Display Purchased "
                "Product export is different - it DOES carry rows where advertised == purchased - "
                "so each type's direct row count is reported separately in by_type rather than as "
                "one figure (" + str(direct_rows) + " of " + str(len(purchased)) + " overall).",
                "Sponsored Display reports a 14 day attribution window and no advertised-SKU / "
                "other-SKU split, so its direct and indirect SALES are not derivable. Those "
                "fields are null, not 0, and the dashboard shows N/A rather than subtracting one "
                "side from the other.",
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
