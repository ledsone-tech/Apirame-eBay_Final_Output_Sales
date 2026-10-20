"""Indirect Sales Analysis (25 percent ACoS cap) - read-only extract.

Scope (user decision 2026-10-19): UK marketplace only (market_place 23), Amazon accounts
LEDSone (sub_source 8) and DC Voltage (sub_source 6), Sponsored Products + Sponsored Display.

Sponsored Brands is EXCLUDED on purpose: Amazon publishes no ad-level data for SB, so the whole
campaign's spend lands on one arbitrary ASIN (skills pack TABLE_ppc.md, "Why SB is special").
Including it overstates individual ASINs by orders of magnitude.

Reporting window: the selected range, with the last 7 days dropped so attribution has settled
(PDF "Reports and inputs"). Effective end = min(selected end, today - 7 days). The feed itself
confirms the rule - 17 Oct carried 16,090 rows, 18 Oct 9,247, 19 Oct 2,839.

Sources (all SELECT only, ledsone warehouse via WLP_SOURCE_DB_URL):
  amazon_campaigns.performance_data   ad-level spend/sales/orders   grain (date, ad_id) - verified unique
  amazon_campaigns.campaigns          campaign dim                  campaign_id verified unique
  amazon_campaigns.ad_groups          ad group dim                  ad_group_id verified unique
  business_reports.amz_sales_and_traffic_by_asin   Business Report Units Ordered per child ASIN
  staff.ph_categories / ph_category_products / users   portfolio ownership of each ASIN

NOT AVAILABLE - the Sponsored Products Purchased Product report is not ingested anywhere in
either database, so Advertised-ASIN-vs-Purchased-ASIN cannot be computed. Every figure this
script writes is an advertised-ASIN figure. See the README for the full negative evidence.

Writes data/indirect_dataset.json. Never writes to any database.
"""
import datetime, json, os, sys
from urllib.parse import quote

import psycopg2

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "indirect_dataset.json")

MARKETPLACE = 23                      # UK
SITE = "UK"                           # listings.amazon_listings uses the site name, not the id
ACCOUNTS = {8: "LEDSone", 6: "DC Voltage"}
CAMPAIGN_TYPES = ("SP", "SD")         # SB excluded, see module docstring
ACOS_CAP = 25.0
SETTLE_DAYS = 7                       # attribution settlement exclusion
START = "2026-09-01"                  # matches the dashboard's September reporting period
REVIEW_DAYS = 14                      # PDF Step 9 review lag
ACTION_TYPES = ("ad_pause_logs", "ad_active_logs")   # ad grain, so the ASIN resolves

# Attribution window. Proven read-only against keyword_performance_data, which is the only table
# in the warehouse carrying explicit sales_1d/7d/14d/30d columns. It holds SP Manual rows only,
# so SP Auto and SD stay unverified rather than inheriting the result.
ATTRIBUTION = {
    "verified_window": "7d",
    "verified_scope": "SP Manual",
    "evidence": "56 of 56 discriminating campaign-days matched sales_7d and purchases_7d exactly; "
                "14d matched 0 and 30d matched 0, across sub_source 8 and 6 over May-Aug 2026",
    "unverified_scope": ["SP Auto", "SD"],
    "unverified_reason": "keyword_performance_data holds SP Manual rows only (BROAD/EXACT/PHRASE); "
                         "no SP Auto, SD or SB rows exist there, so no windowed metric can test them",
    "not_the_same_as": "the 7-day reporting exclusion, which is a data-settlement rule, not a metric",
}

# Cross-ASIN evidence. Where an advertised ASIN's attributed ad ORDERS exceed that same ASIN's own
# Business Report units, the surplus must be purchases of some other ASIN: every direct order of X
# contains at least one unit of X, and units_ordered counts all units of X sold from any source, so
# direct_orders(X) <= units_ordered(X). The surplus is therefore a genuine LOWER BOUND on indirect
# orders - but only a bound, and only a COUNT. It never names the purchased ASIN and says nothing
# about indirect sales value, so it can never fill the Purchased Product columns.
CROSS_ASIN = {
    "rule": "ad orders for an advertised ASIN minus that ASIN's own Business Report units",
    "is": "a lower bound on the number of orders that went to a different ASIN",
    "is_not": "a count of indirect sales, an other-ASIN share, or an ADD TARGET trigger",
    "never": "names the purchased ASIN, and carries no sales value",
    "sensitivities": [
        "ad rows are dated by click, Business Reports by order date; extending the Business "
        "Report window by 7 days to cover the conversion lag moves the total by about 10 percent",
        "ad orders are ORDERS while units_ordered are UNITS; using total_order_items instead "
        "raises the bound by about 12 percent, so the figure is a range, not a point",
    ],
    "cleared": [
        "no advertised ASIN with ad orders is missing a Business Report row, so there are no "
        "false positives from absent rows",
        "units_ordered_b2b never exceeds units_ordered and is a subset of it, so B2B is not "
        "double counted",
    ],
}

# EFOS account filter labels that have no Amazon advertising data. Proven from
# mysql_raw_data.sub_source.ss_company joined to mysql_raw_data.source.
ACCOUNTS_NO_DATA = [
    {"label": "Sunsone", "ebay": "so_926407 (4)", "amazon": None,
     "state": "No Amazon seller account in the registry"},
    {"label": "Electricalsone", "ebay": "electricalsone (22)", "amazon": None,
     "state": "No Amazon seller account in the registry"},
    {"label": "Huttenlampen", "ebay": "huettenlampen (28)", "amazon": None,
     "state": "No Amazon seller account in the registry"},
    {"label": "ledsone de", "ebay": "ledsonede (27)", "amazon": "amazon Ledsonede (14)",
     "state": "Amazon account exists but carries no advertising rows"},
    {"label": "ledsone uk de", "ebay": "label not in the sub_source registry", "amazon": None,
     "state": "Unresolved label - not mapped, so no data is assigned"},
]


def ledsone_dsn():
    """Read-only ledsone warehouse DSN. Never printed."""
    d = os.environ.get("WLP_SOURCE_DB_URL")
    if not d:
        sys.exit("WLP_SOURCE_DB_URL is not set - cannot reach the ledsone warehouse")
    return d


def om_dsn():
    """Read-only order_management_copy DSN - the action log lives there, not in ledsone.
    DATABASE_URL points at order_management_copy on this machine. Never printed."""
    d = os.environ.get("DATABASE_URL")
    if not d:
        return None
    return d


def connect_om(dsn):
    """Connect to order_management_copy, falling back to the local tunnel.
    DATABASE_URL carries the public host, which is firewalled from here, while the same database
    is reachable on 127.0.0.1 at the same port. Returns None if neither route answers.
    The DSN is never printed in either branch."""
    from urllib.parse import urlsplit, urlunsplit
    attempts = [dsn]
    try:
        u = urlsplit(dsn)
        if u.hostname and u.hostname not in ("127.0.0.1", "localhost"):
            netloc = u.netloc.replace(u.hostname, "127.0.0.1", 1)
            attempts.append(urlunsplit((u.scheme, netloc, u.path, u.query, u.fragment)))
    except ValueError:
        pass
    for cand in attempts:
        try:
            c = psycopg2.connect(cand, connect_timeout=15)
            c.set_session(readonly=True, autocommit=True)
            return c
        except psycopg2.OperationalError:
            continue
    return None


def load_action_export():
    """Read data/action_log_raw.json, the read-only MCP export of the action log.
    Returns (rows, note) in the same column order the live SELECT yields, with the action date
    converted to a date object. Returns ([], note) when the export is absent - the page then
    says the history is unavailable rather than showing anything estimated."""
    p = os.path.join(HERE, "data", "action_log_raw.json")
    if not os.path.exists(p):
        return [], ("order_management_copy is unreachable from this machine and no MCP export "
                    "exists - run import_action_log.py; nothing was estimated"), []
    doc = json.load(open(p, encoding="utf-8"))
    rows = []
    for r in doc.get("rows") or []:
        r = list(r)
        r[7] = datetime.date.fromisoformat(r[7])
        rows.append(tuple(r))
    note = ("read via a read-only MCP SELECT export (" + str(doc.get("row_count")) +
            " rows); psycopg2 cannot reach order_management_copy from this machine")
    return rows, note, [list(b) for b in (doc.get("budget_counts") or [])]


def effective_end(selected_end=None):
    """The earlier of the selected end date and 7 complete days before today (PDF rule)."""
    cap = datetime.date.today() - datetime.timedelta(days=SETTLE_DAYS)
    if selected_end:
        sel = datetime.date.fromisoformat(selected_end)
        return min(sel, cap), (sel > cap)
    return cap, True


SCOPE = """
  FROM amazon_campaigns.performance_data pd
  JOIN amazon_campaigns.campaigns ca ON ca.campaign_id = pd.campaign_id
 WHERE ca.market_place = %(mp)s
   AND ca.sub_source = ANY(%(acct)s)
   AND ca.campaign_type = ANY(%(ct)s)
   AND pd.date BETWEEN %(start)s AND %(end)s
"""

# Campaign x day - drives the date-range filter and every Step 6 figure.
# Each performance_data row is counted once; (date, ad_id) is unique so no spend can be doubled.
SQL_CAMPAIGN_DAY = f"""
SELECT ca.campaign_id, pd.date,
       SUM(pd.spend)::float, SUM(pd.total_sales)::float,
       SUM(pd.total_orders)::int, SUM(pd.total_units)::int,
       SUM(pd.clicks)::int, SUM(pd.impressions)::int
{SCOPE}
GROUP BY 1, 2
"""

SQL_CAMPAIGNS = f"""
SELECT ca.campaign_id, MAX(ca.campaign_name), MAX(ca.campaign_type), MAX(ca.sub_source),
       MAX(ca.state), MAX(ca.targeting_type)
{SCOPE}
GROUP BY 1
"""

# ASIN x day, advertised-ASIN grain. Carries ad_group so the ad-group filter is exact.
SQL_ASIN_DAY = f"""
SELECT pd.asin, pd.date, ca.campaign_id, pd.ad_group_id,
       SUM(pd.spend)::float, SUM(pd.total_sales)::float,
       SUM(pd.total_orders)::int, SUM(pd.total_units)::int, SUM(pd.clicks)::int
{SCOPE}
   AND pd.asin IS NOT NULL
   AND (pd.spend > 0 OR pd.total_orders > 0 OR pd.clicks > 0)
GROUP BY 1, 2, 3, 4
"""

# Every advertised-ASIN record in scope, including ads that drew no impression, click or spend.
# SQL_ASIN_DAY deliberately keeps only ASINs with activity; this count exposes the difference so
# the target-list definition is a visible choice rather than a silent narrowing.
SQL_ASIN_UNIVERSE = f"""
SELECT COUNT(DISTINCT pd.asin)
{SCOPE}
   AND pd.asin IS NOT NULL AND pd.asin <> ''
"""

SQL_AD_GROUPS = """
SELECT ag.ad_group_id, ag.ad_group_name, ag.campaign_id
  FROM amazon_campaigns.ad_groups ag
 WHERE ag.campaign_id = ANY(%(cids)s)
"""

# Business Report, Step 8. Scoped to the same accounts, marketplace and window.
SQL_BUSINESS = """
SELECT child_asin,
       SUM(units_ordered)::int,
       SUM(ordered_product_sales)::float,
       SUM(sessions)::int,
       SUM(total_order_items)::int,
       MIN(date), MAX(date)
  FROM business_reports.amz_sales_and_traffic_by_asin
 WHERE market_place = %(mp)s
   AND sub_source = ANY(%(acct)s)
   AND date BETWEEN %(start)s AND %(end)s
   AND child_asin IS NOT NULL
GROUP BY 1
"""

# Advertised ASIN to product. Resolved straight off the ASIN, NOT through the SKU: ads.ad_id
# carries one asin and ad_id is unique, so ad_id -> asin is 1:1 and unambiguous, whereas routing
# through listing_sku introduces ambiguity that does not exist in the direct path - 8,355 of
# 42,857 SKUs (19.5 percent) map to more than one ASIN, and scoping to UK plus these accounts only
# narrows that to 16.95 percent, because the duplicates are different listings of the same product.
# DISTINCT ON with an explicit ORDER BY makes the title pick deterministic for the 5.28 percent of
# ASINs carrying more than one title.
SQL_PRODUCT = """
SELECT DISTINCT ON (l.asin) l.asin, l.title, l.sku, l.fulfilment
  FROM listings.amazon_listings l
 WHERE l.sub_source = ANY(%(acct)s)
   AND l.site = %(site)s
   AND COALESCE(l.wrong_sku, 0) = 0
   AND COALESCE(l.is_ended, 0) = 0
   AND l.asin = ANY(%(asins)s)
   AND l.title IS NOT NULL AND l.title <> ''
 ORDER BY l.asin, l.updated_at DESC NULLS LAST, l.sku
"""

# Portfolio ownership of each ASIN - the only ASIN-to-owner list in the warehouse.
SQL_PORTFOLIO = """
SELECT p.ref_id, MAX(c.category_name), MAX(COALESCE(u.username, u.first_name))
  FROM staff.ph_category_products p
  JOIN staff.ph_categories c ON c.id = p.ph_category_id
  LEFT JOIN staff.users u ON u.id = c.user_id
 WHERE p.source_id = 1
   AND p.ref_id = ANY(%(asins)s)
GROUP BY 1
"""


# Step 9 action history. order_management_copy.public.ppc_etl_automation_log is the only existing
# action store. record_id is the ad_id, parent_id the campaign_id, child_id the ad_group_id -
# verified by resolving sampled ad_ids back to amazon_campaigns.ads with matching ad_group_id.
# It records executed bid/budget/pause actions, so it has no review date and no outcome field.
SQL_ACTIONS = """
SELECT record_id, parent_id, child_id, action_type, old_value, new_value, status,
       action_datetime::date,
       perf_primary_window, perf_primary_spend, perf_primary_sales, perf_primary_orders
  FROM public.ppc_etl_automation_log
 WHERE source = 1
   AND sub_source_id = ANY(%(acct)s)
   AND marketplace_id = %(mp)s
   AND record_type = 'ad'
   AND action_type = ANY(%(atypes)s)
   AND action_datetime::date BETWEEN %(start)s AND %(end)s
"""

# Campaign-level budget actions are counted but not listed: they carry no ASIN, and at this volume
# they would bury the ad-level rows that the PDF review is actually about.
SQL_BUDGET_ACTION_COUNT = """
SELECT action_type, status, count(*)
  FROM public.ppc_etl_automation_log
 WHERE source = 1
   AND sub_source_id = ANY(%(acct)s)
   AND marketplace_id = %(mp)s
   AND record_type <> 'ad'
   AND action_datetime::date BETWEEN %(start)s AND %(end)s
GROUP BY 1, 2
"""

SQL_ACTION_ADS = """
SELECT ad_id, asin, listing_sku, state
  FROM amazon_campaigns.ads
 WHERE ad_id = ANY(%(ads)s)
"""

# Post-action performance for the 14-day review. Filtered on campaign_id because that column is
# indexed and ad_id is not; the ad_id is then matched in Python.
SQL_ACTION_PERF = """
SELECT pd.ad_id, pd.date, SUM(pd.spend)::float, SUM(pd.total_sales)::float,
       SUM(pd.total_orders)::int
  FROM amazon_campaigns.performance_data pd
 WHERE pd.campaign_id = ANY(%(cids)s)
   AND pd.date BETWEEN %(start)s AND %(end)s
GROUP BY 1, 2
"""


def recommendation(acos, spend, sales):
    """PDF decision rules for a 25 percent cap. Returns (action, reason)."""
    if spend > 0 and sales == 0:
        return "INVESTIGATE", "Spend with no attributed sales"
    if sales == 0:
        return "NO ACTIVITY", "No spend and no sales in the period"
    if acos <= 25.0:
        return "KEEP", "At or below the 25 percent cap"
    if acos <= 28.75:
        return "MONITOR", "Watch for 7 days; do not raise bids"
    if acos <= 37.5:
        return "OPTIMISE", "Lower bids on weak targets, add negative keywords, check the listing"
    return "INVESTIGATE", "Review search terms and targets"


def main():
    end, capped = effective_end(sys.argv[1] if len(sys.argv) > 1 else None)
    end = end.isoformat()
    params = {"mp": MARKETPLACE, "acct": list(ACCOUNTS), "ct": list(CAMPAIGN_TYPES),
              "start": START, "end": end}
    print(f"window {START} .. {end} (last {SETTLE_DAYS} days excluded for attribution settlement)")

    conn = psycopg2.connect(ledsone_dsn(), connect_timeout=60)
    conn.set_session(readonly=True, autocommit=True)
    cur = conn.cursor()

    cur.execute(SQL_CAMPAIGNS, params)
    campaigns = {r[0]: {"name": r[1], "type": r[2], "acct": ACCOUNTS[r[3]],
                        "state": r[4], "targeting": r[5]} for r in cur.fetchall()}
    print(f"  campaigns          {len(campaigns):,}")

    cur.execute(SQL_CAMPAIGN_DAY, params)
    camp_day = [[r[0], r[1].isoformat(), r[2], r[3], r[4], r[5], r[6], r[7]] for r in cur.fetchall()]
    print(f"  campaign x day     {len(camp_day):,}")

    cur.execute(SQL_ASIN_DAY, params)
    asin_day = [[r[0], r[1].isoformat(), r[2], r[3], r[4], r[5], r[6], r[7], r[8]] for r in cur.fetchall()]
    print(f"  asin x day         {len(asin_day):,}")

    cur.execute(SQL_ASIN_UNIVERSE, params)
    asin_universe = int(cur.fetchone()[0] or 0)
    print(f"  advertised ASINs   {asin_universe:,} in scope "
          f"({len({r[0] for r in asin_day}):,} with impressions, clicks or spend)")

    cur.execute(SQL_AD_GROUPS, {"cids": list(campaigns)})
    ad_groups = {r[0]: r[1] for r in cur.fetchall()}
    print(f"  ad groups          {len(ad_groups):,}")

    cur.execute(SQL_BUSINESS, params)
    business = {r[0]: [r[1], r[2], r[3], r[4]] for r in cur.fetchall()}
    br_dates = None
    cur.execute(f"SELECT MIN(date), MAX(date) FROM business_reports.amz_sales_and_traffic_by_asin "
                f"WHERE market_place = %(mp)s AND sub_source = ANY(%(acct)s) "
                f"AND date BETWEEN %(start)s AND %(end)s", params)
    lo, hi = cur.fetchone()
    br_dates = [lo.isoformat() if lo else None, hi.isoformat() if hi else None]
    print(f"  business report    {len(business):,} ASINs, {br_dates[0]} .. {br_dates[1]}")

    asins = sorted({r[0] for r in asin_day})
    cur.execute(SQL_PORTFOLIO, {"asins": asins})
    portfolio = {r[0]: [r[1], r[2]] for r in cur.fetchall()}
    print(f"  portfolio owners   {len(portfolio):,} of {len(asins):,} advertised ASINs")

    cur.execute(SQL_PRODUCT, {"acct": list(ACCOUNTS), "site": SITE, "asins": asins})
    products = {r[0]: [r[1], r[2], r[3]] for r in cur.fetchall()}
    print(f"  product titles     {len(products):,} of {len(asins):,} advertised ASINs resolved")

    # Step 9 action history. Lives in order_management_copy, so it needs its own connection;
    # the ledsone connection stays open because the ASIN and the review-window performance
    # both come from ledsone.
    actions, budget_actions, action_note = [], [], None
    omd = om_dsn()
    if not omd:
        action_note = "DATABASE_URL is not set - action history could not be read"
        print("  action log         SKIPPED (DATABASE_URL not set)")
    else:
        aparams = {"acct": list(ACCOUNTS), "mp": MARKETPLACE,
                   "atypes": list(ACTION_TYPES), "start": START, "end": end}
        oc = connect_om(omd)
        if oc is None:
            # order_management_copy answers only inside the MCP server process. Fall back to the
            # read-only MCP export produced by import_action_log.py; the row shape is identical.
            raw, action_note, budget_actions = load_action_export()
            print(f"  action log         {len(raw):,} ad-level actions (from MCP export)")
        else:
            ocur = oc.cursor()
            ocur.execute(SQL_ACTIONS, aparams)
            raw = ocur.fetchall()
            ocur.execute(SQL_BUDGET_ACTION_COUNT, aparams)
            budget_actions = [[r[0], r[1], int(r[2])] for r in ocur.fetchall()]
            oc.close()
            print(f"  action log         {len(raw):,} ad-level actions")

        ad_ids = sorted({r[0] for r in raw if r[0]})
        cids = sorted({int(r[1]) for r in raw if r[1] and str(r[1]).isdigit()})
        cur.execute(SQL_ACTION_ADS, {"ads": ad_ids})
        admap = {r[0]: r[1] for r in cur.fetchall()}
        perf = {}
        if cids:
            cur.execute(SQL_ACTION_PERF, {"cids": cids, "start": START, "end": end})
            for ad_id, d, sp, sa, od in cur.fetchall():
                perf.setdefault(ad_id, []).append((d, sp, sa, od))
        print(f"  action ASINs       {len(admap):,} of {len(ad_ids):,} ad_ids resolved")

        end_d = datetime.date.fromisoformat(end)
        for rec, pid, agid, atype, oldv, newv, status, adate, ppw, pps, ppsa, ppo in raw:
            review = adate + datetime.timedelta(days=REVIEW_DAYS)
            settled = review <= end_d        # only then is the whole review window inside settled data
            asp, asa, aor = 0.0, 0.0, 0
            if settled:
                for d, sp, sa, od in perf.get(rec, ()):
                    if adate < d <= review:
                        asp += sp or 0.0
                        asa += sa or 0.0
                        aor += od or 0
            actions.append([rec, str(pid) if pid else None, str(agid) if agid else None,
                            admap.get(rec), atype, adate.isoformat(), status, oldv, newv,
                            ppw, float(pps or 0), float(ppsa or 0), int(ppo or 0),
                            review.isoformat(), settled,
                            round(asp, 2) if settled else None,
                            round(asa, 2) if settled else None,
                            aor if settled else None])

    conn.close()

    payload = {
        "meta": {
            "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "window_start": START,
            "window_end": end,
            "settle_days": SETTLE_DAYS,
            "end_capped_by_settlement": capped,
            "marketplace": "UK",
            "accounts": list(ACCOUNTS.values()),
            "campaign_types": list(CAMPAIGN_TYPES),
            "acos_cap": ACOS_CAP,
            "attribution": ATTRIBUTION,
            "cross_asin": CROSS_ASIN,
            "product_mapping": {
                "path": "ad_id -> asin -> product (title, sku, fulfilment)",
                "why_not_sku": "ad_id is unique and carries exactly one asin, so ad_id to asin is "
                               "1:1. Resolving the product through listing_sku instead would add "
                               "ambiguity that the direct path does not have: 8,355 of 42,857 SKUs "
                               "(19.5 percent) map to more than one ASIN, up to 7, and scoping to "
                               "this marketplace and these accounts only narrows it to 16.95 "
                               "percent with up to 3. Those extra ASINs are other listings of the "
                               "same product, never a purchased ASIN.",
                "scope": "sub_source 8 and 6, site UK, active listings, wrong_sku excluded",
                "title_tie_break": "DISTINCT ON (asin) ORDER BY updated_at DESC, sku - needed for "
                                   "the 5.28 percent of ASINs carrying more than one title",
            },
            "asin_universe": {
                "advertised_in_scope": asin_universe,
                "with_activity": len({r[0] for r in asin_day}),
                "note": "Target ASINs = all advertised ASINs in scope. The table lists the ASINs "
                        "with at least one impression, click or unit of spend in the period; the "
                        "remainder are advertised records that drew no activity at all.",
            },
            "accounts_no_data": ACCOUNTS_NO_DATA,
            "business_report_dates": br_dates,
            "source_db": "ledsone",
            "sources": [
                "amazon_campaigns.performance_data",
                "amazon_campaigns.campaigns",
                "amazon_campaigns.ad_groups",
                "business_reports.amz_sales_and_traffic_by_asin",
                "staff.ph_categories + ph_category_products + users",
                "amazon_campaigns.ads (ad_id to ASIN for the action log)",
                "order_management_copy.public.ppc_etl_automation_log (Step 9 action history)",
            ],
            "unavailable": {
                "report": "Sponsored Products Purchased Product",
                "blocks": ["Direct vs Indirect split (Step 4)",
                           "Top Indirect Sales ASINs (Step 5)",
                           "ASIN table columns 2-6 and 8-9"],
                "evidence": "No column matching purchased/advertised ASIN, same_sku, other_sku, "
                            "other_asin or brand_halo exists in order_management_copy or ledsone "
                            "(0 matches). search_term_sku_data is advertised grain (35,424 of "
                            "35,443 rows are ASINs already advertised in that ad group).",
            },
        },
        "campaigns": campaigns,
        "ad_groups": ad_groups,
        "campaign_day": camp_day,
        "asin_day": asin_day,
        "business": business,
        "portfolio": portfolio,
        "products": products,
        "actions": actions,
        "action_meta": {
            "source": "order_management_copy.public.ppc_etl_automation_log",
            "fields": ["ad_id", "campaign_id", "ad_group_id", "asin", "action_type",
                       "action_date", "status", "old_value", "new_value",
                       "before_window", "before_spend", "before_sales", "before_orders",
                       "review_date", "review_settled", "after_spend", "after_sales",
                       "after_orders"],
            "review_days": REVIEW_DAYS,
            "ad_level_rows": len(actions),
            "budget_level_counts": budget_actions,
            "note": action_note,
            "status_meaning": "status is the Amazon API execution result, not a business outcome",
            "gaps": ["no review_date column - the review date shown is computed as action date "
                     "plus 14 days", "no outcome column - outcome is shown as Not recorded",
                     "no recommended-action column - only executed actions are stored",
                     "campaign-level budget actions carry no ASIN, so they are counted only"],
        },
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(payload, f, separators=(",", ":"))
    print(f"wrote {OUT} ({os.path.getsize(OUT)/1e6:.2f} MB)")


if __name__ == "__main__":
    main()
