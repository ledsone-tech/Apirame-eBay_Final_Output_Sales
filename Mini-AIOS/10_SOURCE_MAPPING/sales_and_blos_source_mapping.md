# Sales and BLOS/price source mapping

**Purpose:** One page mapping every dashboard field class to its source system, join keys and rules, as currently implemented.
**Requirement ID:** REQ-EFOS-D01
**Business question:** Where does each number on the EFOS dashboard come from, and on which keys do prices match SKUs?
**Owner/Reviewer:** Owner = execution worker (Claude). Reviewer = GPT — Pending confirmation.
**Status:** Documented from code inspection 2026-10-09 (`03_SQL/*.py`, `04_HTML_Report/build.py` headers, `05_Evidence/README.md`).

## 1. Sales source database

**order_management_copy** (PostgreSQL, via `DATABASE_URL` → 149.28.134.54:5435).
- `public.order_transaction`: Sales = SUM(order_total) on `source_name='EBAY' AND order_status='Completed'`; Orders = COUNT(DISTINCT order_id); Units = SUM(quantity); price×qty = SUM(item_price*quantity). Date field: `order_date` (timestamp; dashboard uses `::date`).
- `public.traffic_data` (`which_channel=2`): Views = SUM(click), Impressions = SUM(impression); date field `date`. Lags ~1–3 days.
- Ads: **ledsone** DB (`WLP_SOURCE_DB_URL`), `ebay_campaigns.listing_performance`, split Standard (COST_PER_SALE) | Advanced (ON_SITE), never summed.

## 2. Dashboard extraction process

`run_refresh.py` daily 08:00: extract_ph → extract (Sep LY/TY monthly) → validate_data → extract_daily (per-day, 1 Sep → latest Completed order date) → extract_prices (BOS+BLOS snapshot) → extract_listing_prices → build.py → 4 validators. Failure ⇒ automatic restore of the previous dashboard.

## 3. Order date and status fields

- Period windows: LY `2025-09-01..30`, TY `2026-09-01..30`; daily day-index 1–30 = Sep, 31+ = Oct (both years share the index).
- **Calendar Date To** = `MAX(order_date)::date` of **Completed** eBay orders (future-dated rows excluded). Non-Completed orders on the end date are reported as `end_open` ("last day incomplete at source") but never counted.
- Status values observed: Completed (counted), New / Hold / Refunded (excluded by rule).

## 4. BLOS input source (eBay recommended price)

- API: `blos.vercel.app/api/listing-channel-price?platform=ebay&channel=<ch>`, field `recommended_price`; channels `ledsone, electricalsone, sunsone, ledsonede, huettenlampen, electricalsone-de` (sunsone returns 0 rows — no BLOS channel; led_sone Germany-site listings have no channel).
- Screen: BLOS "SKU Price" table (Playwright, Show Packs on) — needed because the API leaves **combo SKUs** unpriced; the screen computes them.
- **Cell format since 2026-10-08:** when BLOS's live recalculation differs from the stored price the cell is two lines: `<live>⏎db:<stored>`. **The stored `db:` value is the dashboard's price** (equals API `recommended_price`). Parser: `money_cell()` in `03_SQL/extract_prices.py`; tests `06_Validation/test_money_cell.py` (18/18 on 2026-10-09).
- Guards: screen SKU set == API SKU set per channel; screen value == API value for every API-priced SKU; postage flag cross-checked against `carrier_incl_in_price`.
- BOS Healthy cost: supabase `balanceprice-net-feed`, `net_healthy_gbp`, sku_status ASSIGNED, key `seller_sku`.

## 5. `finalize rec price` source (PVC sheet) — rule v2, 2026-10-09

- Google Sheet `1yA8piHdGj-dvRzYu4WIXrdyExyyaha_ZxCbxLVC06OM`, tabs **abinaya** / **arudchelvi**, column "finalize rec price".
- Extractor: `03_SQL/extract_sheet_prices.py` → `04_HTML_Report/data/ebay_price_sheet_fill.json`. **Manual rerun only** (not a run_refresh step).
- Rule: the sheet value, **exact half-up to 2 dp** (the old nearest-x.x9 rounding is gone), is the eBay Price on channel **ledsone ONLY** — authoritative even where BLOS has its own price. All other channels (electricalsone, sunsone, DE channels) show BLOS. A UK-wide override was explicitly rejected. Source shown as hover tooltip only (no visible "PVC sheet" tag).
- Sheet balance also fills the "BLOS Balance Price (Healthy)" column on ledsone rows where BLOS has none.

## 6. SKU join keys

| Join | Keys | Notes |
|---|---|---|
| Orders → dashboard ID | ss_name + market_place + item_id (= "eBay ID" grain) | 14,890-ID set is never filtered |
| Price tab LY/TY rows | **eBay ID × SKU (grain B)** | per-day data from `daily_detail.json` "skus" |
| BLOS price → row | **exact SKU** within the row's channel (ss×mp → channel) | never borrow another channel's price; Sunsone always blank |
| BOS Healthy → row | seller_sku == SKU; combos (Lampshade/Wall plug, from the PH Sheet category block) use the FIRST component's Healthy; other combos blank | never summed |
| PVC sheet → row | exact SKU, ledsone channel only | 2-dp half-up |
| SKU for no-order IDs | `public.listing_data` (wrong_sku=0, `sku` col), tagged "from listing" | disagrees with order SKUs on some IDs — business decision open |
| Current eBay listing price | ledsone `ebay_listings`, wrong_sku=0; ended/conflicting = blank | current state only — never shown as a September price (no price history exists) |

## 7. Output dashboard fields

Final OutPut Sales tab: the 21 workbook columns (Account/Segment/PH filters, Date From/To calendar, Download Excel). Price & SKU Sales Analysis tab: Category, Sep 2026 Orders, LY/TY Price, BOS Balance Price, BLOS Balance Price (Healthy), eBay Price (BLOS or PVC-ledsone), postage status, Current eBay Listing Price; BLOS-priced rows listed first; ID+SKU frozen.

## 8. Known missing mappings (open)

- Sunsone (so_926407) eBay Price: no BLOS channel → blank by rule.
- led_sone Germany-site listings: no BLOS channel.
- "Other Lampshade" combos (21 rows): blank under the exact "Lampshade" rule — awaiting business decision.
- 4,009 IDs with no SKU in any source; listing_data/order SKU disagreement unresolved.
- Account label "ledsone uk de" = led_sone Germany: unconfirmed by the business; 2 Utharsika IDs overridden via `account_overrides.json` only.

**Known limitations:** reflects code as of 2026-10-09; rules changed twice this week (PVC v1→v2), so re-verify against `03_SQL/extract_sheet_prices.py` before relying on §5.
**Next action:** keep this file in sync when the implementation phase lands.
