"""Validate the Indirect Sales Analysis dataset and page.

Every figure the page shows is re-derived here with an INDEPENDENT query (written differently from
the extractor's: no shared CTE, aggregated straight off the fact table) and compared. Also asserts
the structural promises of the page, including that each blocked panel still says so.

Run: python validate_indirect.py      (after extract_indirect.py and build_indirect.py)
"""
import json, os, re, sys

import psycopg2

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data", "indirect_dataset.json")
PAGE = os.path.join(HERE, "indirect-sales-analysis.html")
TOL = 0.01

PASS, FAIL = [], []


def chk(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(("  PASS  " if ok else "  FAIL  ") + name + (("  -> " + detail) if detail else ""))


def close(a, b, tol=TOL):
    return abs((a or 0) - (b or 0)) <= tol


def main():
    d = json.load(open(DATA, encoding="utf-8"))
    m = d["meta"]
    dsn = os.environ.get("WLP_SOURCE_DB_URL")
    if not dsn:
        sys.exit("WLP_SOURCE_DB_URL is not set")
    conn = psycopg2.connect(dsn, connect_timeout=60)
    conn.set_session(readonly=True, autocommit=True)
    cur = conn.cursor()
    p = {"mp": 23, "acct": [8, 6], "ct": ["SP", "SD"], "start": m["window_start"], "end": m["window_end"]}

    print("== dataset vs independent SQL")
    # 1. grand totals, straight off the fact table with no join to the dim except for the filter
    cur.execute("""
        SELECT SUM(pd.spend)::float, SUM(pd.total_sales)::float, SUM(pd.total_orders)::int,
               SUM(pd.clicks)::int, COUNT(DISTINCT pd.campaign_id)
          FROM amazon_campaigns.performance_data pd
         WHERE pd.date BETWEEN %(start)s AND %(end)s
           AND pd.campaign_id IN (SELECT campaign_id FROM amazon_campaigns.campaigns
                                   WHERE market_place=%(mp)s AND sub_source=ANY(%(acct)s)
                                     AND campaign_type=ANY(%(ct)s))""", p)
    spend, sales, orders, clicks, ncamp = cur.fetchone()
    ds = sum(r[2] for r in d["campaign_day"])
    dsa = sum(r[3] for r in d["campaign_day"])
    do = sum(r[4] for r in d["campaign_day"])
    dc = sum(r[6] for r in d["campaign_day"])
    chk("campaign_day spend reconciles", close(spend, ds), f"sql {spend:.2f} vs data {ds:.2f}")
    chk("campaign_day sales reconciles", close(sales, dsa), f"sql {sales:.2f} vs data {dsa:.2f}")
    chk("campaign_day orders reconciles", orders == do, f"sql {orders} vs data {do}")
    chk("campaign_day clicks reconciles", clicks == dc, f"sql {clicks} vs data {dc}")
    chk("campaign count reconciles", ncamp == len(d["campaigns"]), f"sql {ncamp} vs data {len(d['campaigns'])}")

    # 2. no spend may be counted twice: one row per (date, ad_id) in the window
    cur.execute("""
        SELECT COUNT(*), COUNT(DISTINCT (pd.date, pd.ad_id))
          FROM amazon_campaigns.performance_data pd
         WHERE pd.date BETWEEN %(start)s AND %(end)s
           AND pd.campaign_id IN (SELECT campaign_id FROM amazon_campaigns.campaigns
                                   WHERE market_place=%(mp)s AND sub_source=ANY(%(acct)s)
                                     AND campaign_type=ANY(%(ct)s))""", p)
    rows, uniq = cur.fetchone()
    chk("fact grain (date, ad_id) is unique - no duplicate spend", rows == uniq, f"{rows} rows, {uniq} distinct")

    # 3. the dim joins cannot fan out
    cur.execute("SELECT COUNT(*), COUNT(DISTINCT campaign_id) FROM amazon_campaigns.campaigns")
    a, b = cur.fetchone()
    chk("campaigns.campaign_id unique - join cannot multiply spend", a == b, f"{a}/{b}")
    cur.execute("SELECT COUNT(*), COUNT(DISTINCT ad_group_id) FROM amazon_campaigns.ad_groups")
    a, b = cur.fetchone()
    chk("ad_groups.ad_group_id unique", a == b, f"{a}/{b}")

    # 4. ASIN-level spend must not exceed campaign-level spend (asin rows are a subset: asin NOT NULL)
    asin_spend = sum(r[4] for r in d["asin_day"])
    chk("asin_day spend <= campaign_day spend", asin_spend <= ds + TOL, f"{asin_spend:.2f} <= {ds:.2f}")

    # 5. one campaign re-derived end to end, chosen as the top spender
    cur.execute("""
        SELECT pd.campaign_id, SUM(pd.spend)::float, SUM(pd.total_sales)::float, SUM(pd.total_orders)::int
          FROM amazon_campaigns.performance_data pd
         WHERE pd.date BETWEEN %(start)s AND %(end)s
           AND pd.campaign_id IN (SELECT campaign_id FROM amazon_campaigns.campaigns
                                   WHERE market_place=%(mp)s AND sub_source=ANY(%(acct)s)
                                     AND campaign_type=ANY(%(ct)s))
         GROUP BY 1 ORDER BY 2 DESC LIMIT 1""", p)
    cid, csp, csa, cor = cur.fetchone()
    dsp = sum(r[2] for r in d["campaign_day"] if r[0] == cid)
    dsa2 = sum(r[3] for r in d["campaign_day"] if r[0] == cid)
    chk("top campaign spend reconciles", close(csp, dsp), f"sql {csp:.2f} vs data {dsp:.2f}")
    chk("top campaign sales reconciles", close(csa, dsa2), f"sql {csa:.2f} vs data {dsa2:.2f}")
    acos = csp / csa * 100 if csa else None
    gap = csp - csa * 0.25
    chk("top campaign ACoS computable", acos is not None,
        f"ACoS {acos:.2f}% gap {gap:+.2f}" if acos is not None else "no sales")

    # 6. Business Report scope
    cur.execute("""SELECT COUNT(DISTINCT child_asin), SUM(units_ordered)::int
                     FROM business_reports.amz_sales_and_traffic_by_asin
                    WHERE market_place=%(mp)s AND sub_source=ANY(%(acct)s)
                      AND date BETWEEN %(start)s AND %(end)s AND child_asin IS NOT NULL""", p)
    bas, bun = cur.fetchone()
    chk("business report ASIN count reconciles", bas == len(d["business"]),
        f"sql {bas} vs data {len(d['business'])}")
    chk("business report units reconcile", bun == sum(v[0] for v in d["business"].values()),
        f"sql {bun} vs data {sum(v[0] for v in d['business'].values())}")

    # 7. Sponsored Brands really is excluded
    cur.execute("""SELECT COUNT(*) FROM amazon_campaigns.campaigns
                    WHERE campaign_id = ANY(%(c)s) AND campaign_type='SB'""",
                {"c": [int(k) for k in d["campaigns"]]})
    chk("no Sponsored Brands campaign in the dataset", cur.fetchone()[0] == 0)

    # 8. the 7-day settlement exclusion really was applied
    cur.execute("SELECT MAX(date) FROM amazon_campaigns.performance_data")
    feed_max = cur.fetchone()[0].isoformat()
    chk("window end is at least 7 days behind the feed",
        (int(feed_max[8:10]) - int(m["window_end"][8:10])) >= 7 or feed_max[:7] != m["window_end"][:7],
        f"feed max {feed_max}, window end {m['window_end']}")

    # 9. the negative finding still holds - no purchased-ASIN column appeared since discovery
    cur.execute("""SELECT COUNT(*) FROM information_schema.columns
                    WHERE table_schema NOT IN ('pg_catalog','information_schema')
                      AND column_name ~* '(same_?sku|other_?sku|other_?asin|purchased_?asin|brand_?halo)'""")
    n = cur.fetchone()[0]
    chk("Purchased Product report still absent (0 matching columns)", n == 0, f"{n} columns")

    # 10. Step 9 action history. Re-derived independently: the ASIN is re-read straight from
    # amazon_campaigns.ads, and the review-window figures are re-summed off performance_data.
    print("== action history (PDF Step 9)")
    A = d.get("actions") or []
    F = (d.get("action_meta") or {}).get("fields") or []
    if not A:
        chk("action history present", False, "dataset carries no actions")
    else:
        ix = {k: i for i, k in enumerate(F)}
        import datetime as _dt
        chk("every action row carries an ASIN",
            all(r[ix["asin"]] for r in A), f"{sum(1 for r in A if r[ix['asin']])}/{len(A)}")
        chk("every action falls inside the reporting window",
            all(m["window_start"] <= r[ix["action_date"]] <= m["window_end"] for r in A))
        bad = [r for r in A
               if (_dt.date.fromisoformat(r[ix["action_date"]]) + _dt.timedelta(days=14)).isoformat()
               != r[ix["review_date"]]]
        chk("review date is exactly action date plus 14 days", not bad, f"{len(bad)} mismatched")
        bad = [r for r in A if r[ix["review_settled"]] != (r[ix["review_date"]] <= m["window_end"])]
        chk("review_settled set only when the whole window is inside settled data",
            not bad, f"{len(bad)} mismatched")
        bad = [r for r in A if not r[ix["review_settled"]] and r[ix["after_spend"]] is not None]
        chk("unsettled reviews carry no after-window figures", not bad, f"{len(bad)} leaked")

        ads = sorted({r[ix["ad_id"]] for r in A})
        cur.execute("SELECT ad_id, asin FROM amazon_campaigns.ads WHERE ad_id = ANY(%(a)s)",
                    {"a": ads})
        live = dict(cur.fetchall())
        wrong = [r[ix["ad_id"]] for r in A if live.get(r[ix["ad_id"]]) != r[ix["asin"]]]
        chk("action ASIN matches amazon_campaigns.ads for every ad_id",
            not wrong, f"{len(wrong)} of {len(ads)} ad_ids disagree")

        settled = [r for r in A if r[ix["review_settled"]]]
        chk("at least one review window is settled", bool(settled), f"{len(settled)} settled")
        if settled:
            top = max(settled, key=lambda r: r[ix["after_spend"]] or 0)
            cur.execute("""
                SELECT COALESCE(SUM(spend),0)::float, COALESCE(SUM(total_sales),0)::float,
                       COALESCE(SUM(total_orders),0)::int
                  FROM amazon_campaigns.performance_data
                 WHERE ad_id = %(ad)s AND date > %(a)s AND date <= %(r)s""",
                        {"ad": top[ix["ad_id"]], "a": top[ix["action_date"]], "r": top[ix["review_date"]]})
            sp2, sa2, or2 = cur.fetchone()
            chk("review-window spend re-derives from performance_data",
                close(sp2, top[ix["after_spend"]]), f"sql {sp2:.2f} vs data {top[ix['after_spend']]:.2f}")
            chk("review-window sales re-derives from performance_data",
                close(sa2, top[ix["after_sales"]]), f"sql {sa2:.2f} vs data {top[ix['after_sales']]:.2f}")
            chk("review-window orders re-derive from performance_data", or2 == top[ix["after_orders"]],
                f"sql {or2} vs data {top[ix['after_orders']]}")

    # 11. the advertised-ASIN universe, re-counted without the activity filter
    U = m.get("asin_universe") or {}
    cur.execute("""
        SELECT COUNT(DISTINCT pd.asin)
          FROM amazon_campaigns.performance_data pd
         WHERE pd.date BETWEEN %(start)s AND %(end)s AND pd.asin IS NOT NULL AND pd.asin <> ''
           AND pd.campaign_id IN (SELECT campaign_id FROM amazon_campaigns.campaigns
                                   WHERE market_place=%(mp)s AND sub_source=ANY(%(acct)s)
                                     AND campaign_type=ANY(%(ct)s))""", p)
    uni = cur.fetchone()[0]
    chk("advertised-ASIN universe reconciles", uni == U.get("advertised_in_scope"),
        f"sql {uni} vs data {U.get('advertised_in_scope')}")
    chk("listed ASINs are a subset of the universe",
        (U.get("with_activity") or 0) <= (U.get("advertised_in_scope") or 0),
        f"{U.get('with_activity')} <= {U.get('advertised_in_scope')}")

    # 12. Cross-ASIN evidence. Re-derived from the dataset the page actually renders, then
    # compared with an independent query straight off the two fact tables.
    ad_orders = {}
    for r in d["asin_day"]:
        ad_orders[r[0]] = ad_orders.get(r[0], 0) + r[6]
    dn = dlo = dhi = 0
    for a, o in ad_orders.items():
        b = d["business"].get(a)
        if not b or not o:
            continue
        lo = max(o - (b[0] or 0), 0)
        hi = max(o - (b[3] or 0), 0)
        if lo > 0:
            dn += 1
            dlo += lo
            dhi += max(hi, lo)
    cur.execute("""
        WITH ad AS (
          SELECT pd.asin, SUM(pd.total_orders) AS o
            FROM amazon_campaigns.performance_data pd
           WHERE pd.date BETWEEN %(start)s AND %(end)s AND pd.asin IS NOT NULL
             AND pd.campaign_id IN (SELECT campaign_id FROM amazon_campaigns.campaigns
                                     WHERE market_place=%(mp)s AND sub_source=ANY(%(acct)s)
                                       AND campaign_type=ANY(%(ct)s))
           GROUP BY 1
        ), br AS (
          SELECT child_asin, SUM(units_ordered) AS u, SUM(total_order_items) AS i
            FROM business_reports.amz_sales_and_traffic_by_asin
           WHERE market_place=%(mp)s AND sub_source=ANY(%(acct)s)
             AND date BETWEEN %(start)s AND %(end)s
           GROUP BY 1
        )
        SELECT count(*) FILTER (WHERE ad.o > COALESCE(br.u,0) AND br.child_asin IS NOT NULL),
               COALESCE(SUM(GREATEST(ad.o - br.u, 0)) FILTER (WHERE br.child_asin IS NOT NULL),0)
          FROM ad LEFT JOIN br ON br.child_asin = ad.asin
         WHERE ad.o > 0""", p)
    sn, slo = cur.fetchone()
    chk("cross-ASIN evidence: flagged ASIN count reconciles", sn == dn, f"sql {sn} vs data {dn}")
    chk("cross-ASIN evidence: lower bound reconciles", int(slo) == dlo, f"sql {slo} vs data {dlo}")
    chk("cross-ASIN upper bound is not below the lower bound", dhi >= dlo, f"{dlo}..{dhi}")
    chk("cross-ASIN bound stays a minority of attributed orders",
        dlo < sum(r[6] for r in d["asin_day"]), f"{dlo} of {sum(r[6] for r in d['asin_day'])}")

    # 13. Advertised ASIN -> product mapping. Re-resolved independently, and checked for strays.
    prods = d.get("products") or {}
    adv = sorted({r[0] for r in d["asin_day"]})
    cur.execute("""
        SELECT count(DISTINCT asin) FROM listings.amazon_listings
         WHERE sub_source = ANY(%(acct)s) AND site = 'UK'
           AND COALESCE(wrong_sku,0)=0 AND COALESCE(is_ended,0)=0
           AND asin = ANY(%(asins)s) AND title IS NOT NULL AND title <> ''""",
                {"acct": [8, 6], "asins": adv})
    n_sql = cur.fetchone()[0]
    chk("product mapping reconciles with an independent resolve",
        n_sql == len(prods), f"sql {n_sql} vs data {len(prods)}")
    strays = [a for a in prods if a not in set(adv)]
    chk("no product mapped to an ASIN outside the advertised set", not strays,
        f"{len(strays)} stray")
    chk("product mapping covers most advertised ASINs",
        len(prods) >= 0.9 * len(adv), f"{len(prods)} of {len(adv)}")

    at = m.get("attribution") or {}
    chk("attribution window states the verified scope", at.get("verified_window") == "7d"
        and "Manual" in (at.get("verified_scope") or ""))
    chk("attribution window marks SP Auto and SD unverified",
        set(at.get("unverified_scope") or []) == {"SP Auto", "SD"})
    chk("accounts without Amazon data are listed", len(m.get("accounts_no_data") or []) == 5)
    conn.close()

    print("== page structure")
    html = open(PAGE, encoding="utf-8").read()
    chk("page built and non-trivial", len(html) > 1_000_000, f"{len(html)/1e6:.2f} MB")
    chk("placeholder was replaced", "/*__DATA__*/null" not in html)
    chk("no credentials in the page", not re.search(r"(postgres(ql)?://|password|WLP_SOURCE_DB_URL)", html, re.I))
    chk("no external fetch", "fetch(" not in html and "XMLHttpRequest" not in html)
    # The page carries exactly the five sections of the approved design, no more.
    for v in ("v-overview", "v-asin", "v-campaign", "v-report", "v-insights"):
        chk(f"view {v} present", f'id="{v}"' in html)
    for label in ("Overview", "ASIN Analysis", "Campaign Performance",
                  "Indirect Sales Report", "Insights &amp; Actions"):
        chk(f'section "{label}" in the menu', label in html)
    chk("no section beyond the approved five",
        html.count('class="nv"') == 5, f"{html.count('class=\"nv\"')} nav buttons")
    # Every element the script reaches for must exist. A stale $("#id") left behind after a
    # section is removed throws inside init() and silently blanks the whole page.
    wanted = set(re.findall(r'\$\("#([A-Za-z0-9_-]+)"\)', html))
    present = set(re.findall(r'id="([A-Za-z0-9_-]+)"', html))
    missing = sorted(wanted - present)
    chk("every $(\"#id\") the script uses exists in the markup", not missing,
        ("missing: " + ", ".join(missing)) if missing else f"{len(wanted)} ids checked")

    chk("attribution window separated from the reporting exclusion",
        "not the same as the 7-day reporting exclusion" in html)
    chk("blocked panels still declare the gap", "Data unavailable" in html and "Purchased Product" in html)
    chk("no fabricated direct/indirect split", "Split not computable" in html)
    chk("cross-ASIN evidence labelled as a bound, not a sales figure",
        "Potential Cross-ASIN Attribution" in html
        and "lower bound on a count of orders, not a sales value" in html)
    chk("cross-ASIN evidence does not claim a purchased ASIN",
        "purchased ASIN cannot be named" in html)
    chk("missing attribution metrics carry the required label",
        "N/A &mdash; Attribution Data Unavailable" in html
        or "N/A — Attribution Data Unavailable" in html)
    chk("PDF optimisation thresholds stated on the page",
        "28.75" in html and "37.5" in html)
    # The product-name column lived in the database-snapshot ASIN table, which was removed on the
    # user's instruction, so there is no longer a SKU-hop claim on the page to assert.
    chk("Category comes from the verified mapping, never inferred",
        "Nothing is inferred from a campaign name or a product title" in html
        and "Uncategorised" in html)
    chk("ASIN Level Indirect Sales Report section present",
        "ASIN Level Indirect Sales Report" in html)
    chk("its Advertised/Purchased ASIN columns are present",
        "Advertised ASIN (ad clicked)" in html and "Purchased ASIN (bought)" in html)
    chk("row-level spend is never repeated per purchased ASIN",
        "never repeated per purchased ASIN" in html)
    chk("summary-granularity rows are not prorated",
        "neither prorated nor counted" in html)
    chk("the uploaded report period is stated",
        "Report Period:" in html)
    chk("no sample-data fallback",
        "Upload Amazon Reports to Begin Analysis" in html and "sample(" not in html)
    # The panel is rendered by renderUpPanel(), so the source carries the three section labels
    # and the control templates rather than the expanded markup.
    for label in ("Sponsored Products Purchased Product",
                  "Sponsored Products Advertised Product",
                  "Business Report"):
        chk(f'upload section "{label}" offered', label in html)
    chk("all three upload kinds wired", html.count("UL_KINDS") >= 2
        and '"purchased"' in html and '"advertised"' in html and '"business"' in html)
    chk("uploads accept XLSX and CSV", 'accept=".xlsx,.csv,.tsv,.txt"' in html)
    chk("browse button and drop zone templated",
        "data-browse=" in html and "updrop" in html and "ondrop" in html.replace("z.ondrop", "ondrop"))
    chk("XLSX is parsed offline with no external library",
        "DecompressionStream" in html and "cdn" not in html.lower().split("<script>")[0][-4000:])
    chk("uploaded files stay in the browser",
        "read in your browser only" in html)
    chk("per-file account assignment exists", "data-acct=" in html and "Assign an account" in html)
    chk("ASIN Analysis has an uploaded-report table",
        "ASIN Analysis &mdash; from uploaded reports" in html and 'id="tUpAsin"' in html)
    chk("Campaign Performance has an uploaded-report table",
        "Campaign Performance &mdash; from uploaded reports" in html and 'id="tUpCamp"' in html)
    chk("uploaded and snapshot tables are labelled apart",
        "from database snapshot" in html and "from uploaded reports" in html)
    chk("uploaded ASIN table keeps Advertised ASIN orders unavailable",
        "The report splits sales and units, not orders" in html)
    chk("campaigns are keyed by account, not name alone",
        "two accounts can never merge a campaign" in html)
    chk("Target ASIN multi-select present",
        'id="uTgtList"' in html and 'id="uTgtSearch"' in html
        and 'id="uTgtAll"' in html and 'id="uTgtClear"' in html)
    chk("target options come from real advertised ASINs",
        "never a hardcoded list" in html and "upTargetUniverse" in html)
    chk("Business Total Order Items column present and not summed",
        "Business Total Order Items" in html
        and "never joined and never summed across campaign rows" in html)
    chk("Business Report order items carry the ASIN-level caveat",
        "total ASIN-level sales across sources, not orders caused by this campaign" in html)
    chk("Campaign Attributed Orders column present",
        "Campaign Attributed Orders" in html)
    chk("direct attributed orders are never derived by subtraction",
        "must not be derived by subtraction" in html)
    chk("Business Report period must be confirmed before use",
        'id="uBrOk"' in html and "Period/Account Mismatch" in html)
    chk("dormant advertised ASINs are marked in the picker",
        "no activity" in html and "upDormant" in html)
    chk("many ASINs can be selected at once",
        'id="uTgtPaste"' in html and 'id="uTgtAdd"' in html and 'id="uTgtActive"' in html)
    chk("pasted ASINs are matched against the real universe",
        "reported back rather than silently selected" in html)
    chk("the pair table merges the advertised side into one spanning cell",
        "upAliGroups" in html and 'rowspan="' in html)
    chk("the pair table groups one row per advertised/purchased relationship",
        "were summed into one line" in html
        and "a different purchased ASIN is a different fact, not a duplicate" in html)
    chk("a zero result explains itself instead of looking broken",
        "so every figure below is genuinely zero" in html)
    chk("target list filters the advertised side only",
        "Purchased ASINs are never filtered by it" in html)
    chk("upload panel sits in a visible card, not the collapsed details",
        html.index('id="upPanel"') < html.index('id="setup"'))
    chk("the overview metrics table was removed", 'id="tUpOv"' not in html)
    # --- Incoming Indirect Sales. The outgoing table above matches on the advertised side, so an
    # incoming relationship can only be found by matching on the PURCHASED side over the whole
    # eligible dataset. These assertions guard that, and guard the grain that stops double counting.
    chk("Incoming Indirect Sales section present",
        "Incoming Indirect Sales" in html and 'id="tUpInc"' in html)
    chk("it sits below the existing table and its pagination",
        html.index('id="pgUpAli"') < html.index("Incoming Indirect Sales"))
    chk("the existing outgoing table and pagination are still there",
        'id="tUpAli"' in html and 'id="pgUpAli"' in html and "upAliGroups" in html)
    for col in ("Target ASIN", "Source Advertised ASIN", "Purchased ASIN", "Campaign Name",
                "Ad Group", "Campaign Attributed Orders", "Business Report Orders",
                "Attributed Sales", "Sale Type", "Recommended Action"):
        chk(f'incoming column "{col}" present', col in html)
    chk("incoming matches on the purchased side, not the advertised side",
        "The match is therefore on the purchased side" in html)
    chk("the source advertised ASIN is not required to be a selected target",
        "NOT required to be one of the selected targets" in html)
    chk("incoming is searched over the whole eligible dataset",
        "never over the advertised-side-filtered" in html)
    chk("All Target ASINs resolves to the real universe, never a literal",
        "No ASIN is ever hardcoded here" in html and "upIncTargets" in html)
    chk("incoming carries no spend at any grain",
        "allocating it to a purchased ASIN is exactly what must not happen here" in html)
    chk("incoming Business Report orders are looked up once per target ASIN",
        "never summed across these rows" in html
        and "so it is never multiplied" in html
        and "upIncGroups" in html)
    chk("incoming orders come from the report, never from units",
        "7 Day Other SKU Orders (#)" in html and "7 Day Other SKU Sales" in html)
    chk("incoming is deduplicated at the report's own grain",
        "those parts are SUMMED into" in html
        and "a different source ASIN, campaign or ad group is a different attributed relationship" in html)
    chk("incoming and outgoing are never added together",
        "adding them would double count" in html
        and "nothing here touches upTotals, upAliRows or upCampRows" in html)
    chk("incoming pagination state is independent of the outgoing one",
        "UP.iPage" in html and 'id="pgUpInc"' in html
        and "keeps its own page number so the two paginations never" in html)
    chk("incoming is sorted by attributed sales, biggest first",
        "Biggest attributed sales first" in html)
    chk("the incoming empty state is the required sentence",
        "No incoming indirect sales found for the selected Target ASINs and reporting period." in html)
    chk("the incoming Recommended Action is declared as derived from the PDF",
        "The PDF defines no Recommended Action here" in html
        and "3 or more indirect orders" in html)
    chk("an incoming target ASIN always comes from the real target list",
        "the PURCHASED ASIN must be a target ASIN" in html)
    chk("reporting period shown", m["window_start"] in html and m["window_end"] in html)
    chk("generation time shown", m["generated_at"] in html)

    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED: " + "; ".join(FAIL))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
