# eBay Final Output Sales: September Comparison (evidence)

Built 2026-10-01. Deliverable: `04_HTML_Report/eBay_Final_Output_Sales_September_2026.html` (standalone, 4.05 MB, all data embedded).

## 1. Requirement (source of truth = `01_Requirements/Ebay.xlsx`)
- Sheets: **Workflow** (9 steps), **Segmentation** (A–D), **Root Cause Matrix** (7 causes), **Final OutPut Sales** (21-column template, filters Account and Segment). Workflow note: "Data on september".
- `Ebay - Final OutPut Sales.csv` is a CSV export of the last sheet only (same 21 columns, `xxxx` placeholder rows, no values).
- Period: LY = 1–30 Sep 2025, TY = 1–30 Sep 2026. Grain = **eBay ID** (Workflow: "Identify relevant eBay IDs", "Segment IDs").
- Undefined workbook expressions are flagged, never thresholded (user instruction 2026-10-01). The full rule register is in `04_HTML_Report/rules.py` (`RULES`) and in the report.

## 2. Existing-asset check
No existing "Final Output Sales" asset. Related assets were reused for method, not code: ELD multi-account model (account keys, no FX mixing), eBay PPC ACOS Monitor (Advanced campaign spend partly unattributed to listings), skill pack `TABLE_order_transaction / traffic_data / ppc / ph_segment` (revenue = Σ order_total on Completed; never sum ON_SITE + COST_PER_SALE). `analytics.ph_segment` was not used: the workbook defines Segment as A–D.

## 3. Sources (order_management_copy, read-only via DATABASE_URL)
| Field | Source |
|---|---|
| Sales, Orders, SKU, Price | `public.order_transaction` (source_name='EBAY', order_status='Completed') |
| Views, Impressions, CTR | `public.traffic_data` (which_channel=2; click = views) |
| Ad Impr/Clicks/Spend/Sales | `public.ppc_performance` record_type='ad' ⋈ `public.ppc` (campaign subtype) |
Account keys: Sunsone=so_926407, Ledsone=led_sone non-Germany, Electricalsone=electricalsone, Huttenlampen=huettenlampen, ledsone uk de=led_sone Germany marketplace, ledsone de=ledsonede.

## 4. Data quality (see `03_data_quality_profile.txt`)
- Joins: 1,482/1,483 TY order listings match traffic on (account, marketplace, item_id). 0 duplicate traffic, ad or campaign rows. 0 blank SKUs or eBay IDs.
- Traffic gaps: TY covers 1–29 Sep. LY: so_926407 16/30 days; huettenlampen and ledsonede 26/30; others 28/30.
- TY non-Completed lines (New 124, Hold 2) are excluded by the Completed rule.
- The PPC feed writes all-zero rows for idle ads (TY 27,227), so no ad row = not advertised = 0 ad sales (used for rule C).
- No currency column: values are per marketplace and never summed across marketplaces.
- Not in the source data: competitor price, listing-quality data, market demand.

## 5. Validation
- `06_Validation/validate_data.py`: **350/350** independent SQL-vs-report checks (Sales, listing Orders, Views, Organic Impressions, Ad Impr/Clicks/Spend/Sales per account × marketplace × period × strategy). Report: `06_Validation/reports/reconciliation.json`.
- `06_Validation/validate_html.py` (Playwright): **21/21**. Covers: exactly the 21 columns in workbook order; only the Account and Segment filters; every one of the 2,448 rows recomputed independently (all 21 columns, both ad strategies); page Sales totals = source SQL per account × marketplace × period; page Orders = source; every Segment and Account option; no JS errors/NaN; no horizontal scroll at 390 px. Report + screenshots in `06_Validation/reports/`.
- **Page scope (user, 2026-10-01): only the requirement output is shown.** That is the Final OutPut Sales table with the Account and Segment filters. Rows are the 2,448 eBay IDs with non-zero Step 1 Key Data. Account header rows are split by marketplace (currency). Ad columns show Standard and Advanced as separate lines, never summed. KPIs, summaries, workflow analysis, the rule register and data-quality notes are kept here and in `04_HTML_Report/rules.py` only, not on the page.

## 6. Rebuild
```
python 03_SQL/extract_ph.py                # run from 03_SQL; PH map (Sheet + ledsone), see section 9
python 03_SQL/extract.py
python 06_Validation/validate_data.py      # must pass; build refuses on failures
python 03_SQL/extract_prices.py            # daily BOS / BLOS price snapshot (section 12)
python 04_HTML_Report/build.py
python 06_Validation/validate_html.py
python 06_Validation/validate_ph.py
python 06_Validation/validate_price_tab.py
```
All of the above in order: `python run_refresh.py` (or `--prices-only`).

## 7. Repair v4 (2026-10-01): data restoration + table UI
- **Root cause (v3 regression):** `build.py` embedded only the 2,448 IDs with non-zero Sales/Ad Sales. It dropped 12,442 IDs that carry real ad and traffic data: TY Ad Impressions Std 7,676,572 / Adv 2,485,418; TY Ad Clicks Std 6,362 / Adv 3,318; Ad Spend Adv TY 579.45, LY 1,324.12, Std LY 5.21; TY Views 47,452; advertised IDs Std TY 5,317. Impressions were never embedded. Sales, Orders and Ad Sales were unaffected (every dropped ID has 0 in all three). Evidence: `06_Validation/reports/field_audit_v3_before_repair.json`.
- **Fix:** all 14,890 IDs and LY/TY Impressions are embedded. `field_audit_v4_repaired.json` shows source = dataset = HTML on all 30 audited fields.
- **UI:** the 7 ad columns are split into Std | Adv sub-columns under a two-row sticky header. Account · Marketplace subtotal rows. eBay ID/SKU pinned. One-line SKU (+n, full list in tooltip). Impressions/CTR in the Views tooltip. Segment codes (A, C·Std, C·Adv, D, B/D?, None) with full workbook names in tooltip, legend and filter; every matching segment is kept. 100 rows/page. Default = all accounts, all segments. Fits 1920 px with no horizontal scroll; below that, the table scrolls inside its box with ID/SKU pinned.
- **Validation:** `validate_html.py` 21/21. Covers every row on every page (14,890 × 28 cells), all 21 subtotal rows reconciled to source SQL, all filter options and combinations, no broken values, and no JS errors.
- **Not filled:** SKU for 12,470 IDs with no Completed order. `public.listing_data` covers 8,461 of them, but it disagrees with order-data SKUs on IDs that have both (528 with no overlap), so it was not mixed in. Business decision pending.
- Baseline copies: `07_Archive/*__v3_before_repair.*`.

## 8. v5 (2026-10-01, user feedback): earlier layout restored + data for all IDs
- The user preferred the earlier (v3) look. The table is back to 21 columns with stacked Std/Adv lines per ad cell. A single "Not advertised" replaces paired dashes when neither ad type has a row. Account · Marketplace header rows show the ID count and LY/TY Sales.
- SKU for no-order IDs now comes from `public.listing_data` (wrong_sku=0, `sku` column) and is tagged "from listing": 8,461 of the 12,470. 4,009 IDs have no SKU in any source.
- One truncated line per SKU (max 2, "+N more", full list in tooltip). IDs sorted by sales, then views. Fits 1920 px.
- Why most rows show 0.00 / N/A: only 2,420 of the 14,890 IDs had a Completed order in either September. The rest are real views/ads-only listings.
- Validation: `validate_html.py` 19/19 (every row on every page; Σ rows = source SQL for every account × marketplace and metric). `field_audit_v5_final.json` all OK.

## 9. v9 (2026-10-02): PH filter (30 PHs)
- **Sources (both used, combined):** Google Sheet `1X2_ruF6…` tab "Master Sheet Ebay 4th Cycle" (public xlsx export, snapshot in `ph_mapping/source/`) and ledsone `staff.ph_categories` → `staff.ph_category_products` (source_id=2) → `staff.users`. The order_management_copy tables `public.ph_categories` / `ph_cate_products` are an exact copy (checked on every run).
- **User decisions (2026-10-02):** use both sources; dropdown = the 30 DB PHs (`staff.users.username`); an ID with two PHs shows under both; Sheet names resolve to the DB user (Paulroshan→paulr, Tharsiga Jaf→Tharsika(jaffna), Tharshika Nell→Tharsiga(nelli), Illakiya/Ilakkiya→Illakkiya); IDs with no PH stay under "Unassigned (no PH)".
- **Result:** 3,299 mapped eBay IDs (MATCH 2,736 · Sheet only 483 · DB only 385 PH/ID pairs); 302 IDs have 2 PHs. Akalika, Dilakshiga, Ramsika and thanusha have no eBay ID in either source (0 rows). 50 mapped IDs have no September data in the 5 extracted accounts and so are not in the report (`ph_mapping/04_mapped_ids_not_in_report.csv`). All PHs = 3,250 rows; Unassigned = 11,652; together = all 14,902 (nothing dropped).
- **Metrics unchanged:** `dataset.json` was not re-extracted; PH is only a tag on each eBay ID row (`a[10]`), so the grain stays one row per eBay ID.
- **Evidence (`ph_mapping/`):** 00 summary · 01 Sheet mapping (+01b invalid cells) · 02 DB mapping (+02b the 30 PH users) · 03 PH/ID reconciliation · 04 coverage exclusions · 05 KPI reconciliation per PH × account × marketplace · 06 ID counts per PH.
- **Validation:** `06_Validation/validate_ph.py` 43/43 (each of the 30 PHs + All + Unassigned: expected ID set = shown, no duplicates, no cross-PH rows, every row recomputed, header totals and KPI sums reconcile; PH × Account/Segment/Search combinations). `validate_html.py` 22/22. Reports: `reports/ph_validation.json`, `reports/html_validation.json`, `reports/screenshot_ph_filter.png`.
- Baseline copies: `07_Archive/*__v8_before_ph.*`.

## 10. v10 (2026-10-02): Google Sheet is the PH source of truth
- **User decision (2026-10-02):** PH ownership = Google Sheet "Master Sheet Ebay 4th Cycle" only. Replaces section 9's "use both sources". The ledsone staff PH tables still supply the 30-PH dropdown and name resolution, and DB pairs stay in `03_reconciliation_ph_id.csv` (`used_in_dashboard`=0) as evidence only.
- Trigger: eBay ID 163603334030 is under Tharshana in the Sheet but under Nithushana + utharsika in the DB (older-cycle assignments); it now shows Tharshana only.
- **Result:** 3,219 mapped IDs, 0 multi-PH IDs. All PHs = 3,170 rows, Unassigned = 11,742. PHs with 0 IDs: Akalika, Dilakshiga, Nithushana, preethi, Ramsika, thanusha, Thojika (Nithushana/preethi/Thojika held DB-only IDs).
- Changed: `03_SQL/extract_ph.py` (mapping), `06_Validation/validate_ph.py` (expected sets; multi-PH spot test skipped when none exist), `06_Validation/validate_full_ph.py` (official ownership). Validation: PH 43/43, HTML 22/22, full live PASS (0 field mismatches, 0 cross-PH). Baseline: `07_Archive/pre_sheet_only_2026-10-02/`.

## 11. v11 (2026-10-07): 2-ID account display override (Utharsika)
- **Business decision (2026-10-07):** eBay IDs 163881546600 and 165540657165 are displayed under account "ledsone uk de" (= Sheet "LEDSone UK Reg Germany"). That is where the PH Sheet lists them (Utharsika - Lampshade, col 59, rows 19/18). The eBay data classifies both as led_sone UK-site listings (ebay.co.uk, GBP).
- **Scope:** these 2 IDs only, listed in `04_HTML_Report/data/account_overrides.json`. The other Sheet-column vs data-account differences are deliberately not overridden (`reports/full_ph_data_validation.json` -> `sheet_vs_dashboard_account_differences`, now 36).
- **What changes:** only the row's account group. Marketplace stays UK, so the 2 rows form the group "ledsone uk de · UK" in GBP and are never added to the EUR "ledsone uk de · Germany" subtotal. PH owner (utharsika), segments and every value are unchanged. `dataset.json`/`id_rows.json` are not modified, and no data was re-extracted.
- **Where:** `04_HTML_Report/build.py` applies the file (it asserts each ID exists exactly once in Ledsone · UK). `06_Validation/validate_html.py` `acct_override()`/`expected_ids()` and `06_Validation/validate_full_ph.py` `get()` apply the same file independently.
- **Result:** Utharsika: Ledsone · UK 89 -> 87, ledsone uk de 14 -> 16 (Germany 14 + UK 2) = the Sheet's 87 / 16. PH map refreshed from the live Sheet: 3,219 IDs, 0 changes.
- **Validation:** HTML 22/22, PH 43/43. Full live: all ownership, coverage, duplicate, cross-PH and rendering checks pass, and dashboard == build snapshot. It reports FAIL only on the 3 "== live source" criteria: 5,132 cells, all SOURCE_DRIFT (late eBay ad/sales updates since the 2026-10-02 extract), none on the 2 override IDs. Baseline: `07_Archive/pre_account_override_2026-10-07/`.

## 12. v12 (2026-10-07): "Price & SKU Sales Analysis" tab
- **New tab** in the same page, next to "Final Output Sales". One row per existing eBay ID × SKU (order SKUs, else listing SKUs, exactly as on the main table). No derived or component rows. The eBay ID is shown on the first SKU row only. Columns: Ebay Ids | SKU | Last Year Price | This Year Price | Bos Balance Price (Healthy) | Ebay Price(Calculate with bos price to our ebay price) | sku with Sales.
- **LY / TY Price** were removed from the main table (now 19 columns) and moved here, per SKU. The formula is unchanged: Σ(item price × qty) ÷ Σ units of that SKU's Completed orders. The underlying data is untouched; summing the SKU rows reproduces every former ID-level value exactly.
- **Bos Balance Price (Healthy)** = `net_healthy_gbp` (ASSIGNED rows) from the BOS Balance Price feed behind https://cppc-sandbox-viewer.vercel.app/balanceprice (public supabase function `balanceprice-net-feed`).
  - Business rule (user, 2026-10-07): single SKU → its own SKU.
  - Combo ("+") on an eBay ID whose PH Sheet category is **Lampshade** or **Wall plug** → the Healthy price of the FIRST component, shown on the combo row. Category = the "PH - Category" block in "Master Sheet Ebay 4th Cycle" (`ph_mapping/01_sheet_mapping.csv`); neither price source has a Wall plug category.
  - Every other combo stays blank. Nothing is summed. The page shows 2 decimals; the exact source value is in the tooltip and in the Excel cell.
- **Ebay Price** = BLOS `recommended_price` (`/api/listing-channel-price?platform=ebay&channel=…`, signed in with BLOS_USERNAME/BLOS_PASSWORD from the environment or `~/product-page/.env`; never printed or stored). Exact SKU only.
  - Channel by real seller account × marketplace: led_sone UK → ledsone, electricalsone UK → electricalsone, so_926407 UK → sunsone (0 rows today), huettenlampen DE → huettenlampen, ledsonede DE → ledsonede.
  - led_sone Germany-site and electricalsone Germany-site listings have no channel → blank.
- **sku with Sales** = Yes when the SKU has a Completed eBay order in Sep 2025 or Sep 2026 (existing sales data), else No. Blank when the ID has no SKU.
- **Daily snapshots:** `03_SQL/extract_prices.py` writes `04_HTML_Report/data/price_snapshots/<date>.json`, plus raw responses in `price_sources/<date>/`. Date From / Date To use stored snapshots only. History starts 2026-10-07 and is never back-filled; earlier dates read "Not Available".
- **Excel:** "Download Excel" exports the filtered rows (PH, searches, sort, To date) as .xlsx, sheet "Price & SKU Sales Analysis", 7 columns, ID once per ID, header frozen. It is written in the browser; no external library.
- **Refresh:** `python run_refresh.py` (full) or `python run_refresh.py --prices-only`. Every step must pass, ending with validate_html, validate_ph and validate_price_tab. Nothing is published.
- **Validation:** `06_Validation/validate_price_tab.py` → `reports/price_tab_validation.json`. It recomputes from dataset.json, the raw source evidence and the Sheet categories, then drives Chromium: every row of All PHs + Unassigned, every PH, searches, sort, date comparison (test copy), Excel downloads, credential scan, and regression vs `07_Archive/pre_price_tab_2026-10-07/`.
- **Correction (2026-10-07, same day): coverage investigation.**
  - **LY/TY Price and sku with Sales are now per seller account × marketplace × SKU across ALL eBay IDs.** Previously they were per eBay ID × SKU, so 71,083 listing-SKU rows (IDs with no order of their own) were blank even when the same SKU sold through another listing.
    - A SKU sold on only one ID keeps exactly the same value as before.
  - **Ebay Price now comes from the BLOS SKU Price screen's RECOMMENDED PRICE column**, read headlessly with Show Packs on; nothing on the screen is edited.
    - The API's `recommended_price` is empty for combos (1 of 81 per channel), but the screen prices any combo whose components have a Healthy cost. The screen and API values are equal for every SKU the API prices; the extractor stops if they ever differ. Raw screen tables: `price_sources/<date>/blos_screen_<channel>.json.gz`.
    - Added the BLOS channel `electricalsone-de` for Electricalsone Germany-site listings.
  - **Genuinely unavailable (left blank):**
    - BLOS has no Sunsone channel and no channel for led_sone Germany-site listings.
    - Some SKUs aren't listed in their BLOS channel.
    - Some SKUs show "—" on BLOS itself (missing component Healthy cost).
    - The BOS feed has only 334 SKUs (307 of its 641 rows are PENDING with no SKU yet). Matching is exact, and case- or space-insensitive matching finds no more.
  - **Utharsika row-level evidence:** `price_sources/<date>/utharsika_reconciliation.csv` (source value, lookup key and blank reason per row).
- **Final decision (user, 2026-10-07): LY/TY Price grain = eBay ID × SKU (B)**, the original LY/TY Price logic. The interim account × marketplace × SKU aggregation is withdrawn.
  - The price is Σ(item price × qty) ÷ Σ qty of that listing's own Completed orders, 1–30 Sep 2025 / 1–30 Sep 2026. It is computed in the build in exact decimals and rounded half-up to 2 dp (e.g. 340.02 ÷ 12 = 28.335 → 28.34; the browser's float division showed 28.33).
  - sku with Sales follows the same grain.
  - Sunsone eBay Price stays blank (no BLOS channel; other channels' prices are not used).
- **Read-only diagnostic (2026-10-07):** against the ledsone order system, all 3,994 Sep 2025 and 3,236 Sep 2026 Completed eBay ID × SKU pairs carry a price in the dashboard (0 unexpected blanks).
  - 4 extra TY pairs in the dashboard are orders that ledsone now shows as Refunded / In progress (source drift since the 2 Oct extract).
  - Utharsika row-level proof: `price_sources/2026-10-07/utharsika_price_full_reconciliation.csv`.

## 13. v13 (2026-10-07): daily comparison on Final Output Sales; Price tab Category + Sep Orders + redesign
- **Final Output Sales:** Date From / Date To and a separate "Daily comparison (data snapshots)" card.
  - `build.py` writes one snapshot per extract date to `04_HTML_Report/data/main_snapshots/<date>.json`: per eBay ID × marketplace, LY/TY Sales, LY/TY listing Orders and LY/TY Views as extracted that day.
  - Seeded from the two real extracts: 2026-10-01 (`07_Archive/pre_refresh_2026-10-02/dataset.json`) and 2026-10-02 (current). Earlier dates: Not Available.
  - The LY vs TY table is unchanged and always shows the latest extract.
  - "Download Excel" exports the filtered table (PH / Account / Segment / search) and, when two different dates are selected, a "Daily comparison" sheet.
- **Price & SKU Sales Analysis:**
  - **Category** = the PH Sheet category block of the eBay ID; blank for Unassigned IDs.
  - "sku with Sales" (Yes/No) is replaced by **Sep 2025 Orders** and **Sep 2026 Orders**: distinct Completed orders of that eBay ID × SKU (orders, not units). Two columns, so the period is never ambiguous.
  - Redesigned table: currency-formatted prices (marketplace currency; BOS in GBP; BLOS channel currency), grouped/shaded by eBay ID, eBay ID column frozen left and header frozen top.
  - Price, BOS, BLOS and PH logic unchanged; all data is byte-identical to the previous build.
- **Validation:**
  - New `06_Validation/validate_main_daily.py` (in `run_refresh.py`).
  - `validate_price_tab.py` updated for the new columns, currency, Sep Orders and the sticky column/header.
  - `validate_html.py`: filter labels include the dates.
  - Baseline: `07_Archive/pre_daily_compare_2026-10-07/`.
- **v13.1 (2026-10-07):** the Price & SKU table now uses the Final Output Sales table styling (global table rules; only the frozen eBay ID column and group separator are tab-specific). Its order column is **Sep 2026 Orders** only (distinct Completed orders of the eBay ID × SKU in 1–30 Sep 2026); Sep 2025 Orders is removed. Columns: eBay ID | SKU | Category | Last Year Price | This Year Price | BOS Balance Price (Healthy) | eBay Price | Sep 2026 Orders. Validation: price tab 45/45, HTML 22/22, PH 43/43, main daily 10/10.
