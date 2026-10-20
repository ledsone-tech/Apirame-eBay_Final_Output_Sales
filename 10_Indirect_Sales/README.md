# Indirect Sales Analysis — 25% ACoS Cap

Standalone dashboard for the Sponsored Products indirect-sales workflow
(`Indirect Sales Workflow – 25_ ACoS Cap (1).pdf`, @Utharsika, 16 Oct 2026).

**Deliverable:** `indirect-sales-analysis.html` — opens directly in a browser, no server,
no external requests, no credentials. 4.77 MB.

```
python extract_indirect.py     # read-only SELECTs -> data/indirect_dataset.json
python build_indirect.py       # template + dataset -> indirect-sales-analysis.html
python read_reports.py         # the uploaded Amazon console exports -> data/reports.json
python validate_indirect.py    # SQL reconciliation + page structure
python test_incoming.py        # Incoming Indirect Sales: classification + report-grain dedup
python test_incoming_ui.py     # Incoming Indirect Sales: real UI, headless Chrome
python test_upload_period.py   # the upload path, with a different reporting period
python test_no_reports.py      # no reports loaded -> no figures anywhere
```

`extract_indirect.py` reads `WLP_SOURCE_DB_URL` (ledsone warehouse, read-only `tech_user`).
Nothing in this folder writes to any database.

## Scope (user decision, 19 Oct 2026)

| | |
|---|---|
| Marketplace | UK (`market_place = 23`) |
| Accounts | LEDSone (`sub_source` 8) and DC Voltage (`sub_source` 6) |
| Campaign types | SP + SD. **SB excluded** — Amazon publishes no ad-level data for SB, so the whole campaign's spend lands on one arbitrary ASIN (`TABLE_ppc.md`, "Why SB is special"). Including it overstated one ASIN 1,114× in an earlier project. |
| Reporting window | 2026-09-01 → 2026-10-12 — the last 7 days dropped so attribution settles (PDF rule). Confirmed by the feed itself: 17 Oct 16,090 rows, 18 Oct 9,247, 19 Oct 2,839. |

**Account note.** The account dropdown supplied as the scope (Sunsone, Ledsone, Electricalsone,
Huttenlampen, ledsone uk de, ledsone de) is the **eBay** account list from the Final Output Sales
dashboard. Those accounts carry eBay listing IDs, not ASINs — `ppc_performance` shows them under
`source_name = 'EBAY'` with `ref_id` holding an item_id. The only UK accounts with ASIN-level
advertising data are `amazon Ledsone` and `amazon Dcvoltage`, so the dashboard covers both and
filters between them. Confirm this is what was meant.

## Data mapping

| PDF field | Schema.table | Column | Status |
|---|---|---|---|
| Campaign | `amazon_campaigns.campaigns` | `campaign_name` | FOUND |
| Ad Group | `amazon_campaigns.ad_groups` | `ad_group_name` | FOUND |
| Advertised ASIN | `amazon_campaigns.performance_data` | `asin` | FOUND |
| Advertising Spend | `amazon_campaigns.performance_data` | `spend` | FOUND |
| Orders / Sales | `amazon_campaigns.performance_data` | `total_orders`, `total_sales` | FOUND — **totals only** |
| Report Date | `amazon_campaigns.performance_data` | `date` | FOUND |
| Child ASIN / Units Ordered | `business_reports.amz_sales_and_traffic_by_asin` | `child_asin`, `units_ordered` | FOUND |
| Target ASIN list | `staff.ph_categories` + `ph_category_products` + `users` | `ref_id`, `category_name`, `username` | DERIVED |
| **Purchased ASIN** | — | — | **MISSING** |
| Attribution window | — | — | NEEDS VERIFICATION |

### The Purchased Product report is not in either database

This is the one blocker, and it is load-bearing: the direct/indirect split the workflow is named
after cannot be computed, and must not be estimated.

Negative evidence, all re-checked by `validate_indirect.py` on every run:

- **0 columns** in `order_management_copy` or `ledsone` match
  `purchased_asin | advertised_asin | same_sku | other_sku | other_asin | brand_halo`.
- No table named `purchas|halo|attribut` in either database is an ad-attribution fact (33 + 7 checked).
- `amazon_campaigns.ad_groups.extended_data` (jsonb) has no keys.
- `search_term_sku_data` is **advertised** grain, not purchased: 35,424 of 35,443 rows are ASINs
  already advertised in that ad group (0.05% noise). Tested as a derivation path and rejected.
- `keyword_performance_data` carries explicit `purchases_1d/7d/14d/30d` but **no ASIN column**, so
  it cannot substitute.
- Neither skills pack nor `ledsone_postgresql_data_structure (1).xlsx` documents such a report;
  the workbook lists 5 Amazon tables, all present and all advertised-grain.

**Blocked:** Step 4 (direct/indirect split), Step 5 (top indirect ASINs), ASIN-table columns 2–6
and 8–9, and the "3+ indirect orders → ADD TARGET" rule. Each appears in the page as an explicit
`N/A` or a "Data unavailable" panel naming the cause. Nothing is estimated.

**To unblock:** ingest the Sponsored Products Purchased Product report into `amazon_campaigns`
on the same daily sync as `performance_data`. Every blocked panel then fills with no page change.

**One indirect signal does survive.** Where an ASIN's ad-attributed orders exceed its own Business
Report units ordered, some of those orders were placed on other ASINs. 245 of 2,611 advertised
ASINs showed this in September — the indirect sales are real and material, but the purchased ASIN
cannot be named.

## What the page delivers

| Section | Workflow steps | State |
|---|---|---|
| Indirect Sales Workflow | 1, 2, 3, 6, 7 | Live. KPIs, ACoS-vs-cap chart, campaign table with spend gap, cap status and one recommendation each |
| ASIN Analysis | ASIN table cols 1, 7, 9 | Live; cols 2–6 and 8 marked N/A |
| Campaign Performance | 6, 7 | Live |
| Purchased ASIN Data | 8 | Business Sales Validation live; the advertised→purchased pairing marked unavailable |
| Target ASIN List | 3 | Live, with portfolio owner and category |
| Insights & Actions | 7, 9 | Live; action log is a format only — no table exists to persist it |

### Incoming Indirect Sales (added 20 Oct 2026)

Sits under the existing **ASIN Level Indirect Sales Report** and its pagination, inside the same
Overview card. The table above matches `advertised_asin = target` — what a target ASIN's ads sold
on *other* products (outgoing). This one matches the other side: `purchased_asin = target` and
`advertised_asin ≠ purchased_asin` — orders of the target ASIN that some *other* product's ad
produced.

| | |
|---|---|
| Grain | one row per (account, campaign, ad group, source advertised ASIN, target ASIN). Source rows sharing that key are summed, so a relationship split across date spans is one line, not two. 359 source rows → 355 relationships on the current upload. |
| Target list | the real advertised-in-scope universe for the current account and category. An empty selection means *all*; single, multiple, paste and search all drive it. No ASIN is hardcoded. |
| Source ASIN | **not** required to be a selected target. The scan runs over the whole eligible Purchased Product dataset, not the advertised-side slice the outgoing table uses — filtering it there is what loses incoming relationships. |
| Orders / Sales | `7 Day Other SKU Orders (#)` and `7 Day Other SKU Sales`, as reported. `units_ordered` is never used as an order count. |
| Business Report figures | `Total order items` for the **purchased** (target) ASIN, looked up once per (account, ASIN) and rendered in a cell that spans its source rows. A per-row join would read 1,130 instead of 796. `N/A — Period/Account Mismatch` when the uploaded Business Report has no row for that ASIN in that account. It appears **twice** by request (20 Oct 2026): as **Business Total Order Items** beside the Target ASIN and again as **Business Report Orders** further along the row. Both cells render the same looked-up value and both span the group — the duplication is on screen only. |
| Spend | none, at any grain. Spend belongs to the advertised-product grain, so there is no spend column and no ACoS here. |
| Double counting | incoming is never added to the outgoing table, the Overview KPIs or any campaign ACoS — both read the same attributed relationships from opposite sides. `upTotals`, `upAliRows` and `upCampRows` are untouched. |
| Recommended Action | derived, and labelled as derived. The PDF defines no action at this grain, so the only rules that apply are step 7 ("check the other-ASIN orders before pausing any ASIN") and the 3-order line of **Add target**: ≥3 orders → *Keep source*, 1–2 → *Monitor*. |
| Filters | account, date range and category only — it follows the Target ASIN selection above. The summary tiles, the search box and the Campaign / Ad Group / Sort / Rows selects were **removed on request (20 Oct 2026)**, so the section is heading + table + pagination: 25 rows a page, ordered by attributed sales, with its own page number independent of the outgoing table's. The relationship count is still on screen, in the pager line. |

Verified on the current upload (DC Voltage, 2026-10-01 → 2026-10-18, all targets): **356** target
ASINs with incoming sales, **432** relationships (**405** Sponsored Products + **27** Sponsored
Display), **392** orders, **£8,019.80**, **293** unique source ASINs. Before the Sponsored Display
exports were added the same figures were 292 / 355 / 338 / £7,223.50 / 245, all Sponsored Products,
and those SP numbers are unchanged — the new rows are additional, never a restatement.
`B0C9TWTCZ8` finds exactly one incoming relationship, `B08WLZZC5C → B0C9TWTCZ8`, 1 order, £10.74,
while keeping its two SP outgoing records (`B08VGMKHT7`, `B0CB31J15F`) and gaining three SD ones
(`B093T3TR2Y`, `B0C7CJHCB3`, `B0DC477M3Q`).

81 purchased ASINs in the period are not on the target list, so they get no row — the PDF's
**Add target** rule is the one that covers them, and it is still unimplemented.

### Sponsored Display support (added 20 Oct 2026)

Two more upload sections — **4. Sponsored Display Purchased Product** and **5. Sponsored Display
Advertised Product** — sit in the same panel as the three Sponsored Products ones, with the same
picker, drag-and-drop, per-file account assignment, row count, validation and Remove.

**The column mapping was read off the real exports, not assumed from Sponsored Products.** The two
products do not share column names, metrics or attribution windows:

| | Sponsored Products | Sponsored Display |
|---|---|---|
| Purchased Product: orders / units / sales | `7 Day Other SKU Orders (#)` / `Units (#)` / `Sales` | `14 Day Brand Halo ASIN Orders (#)` / `Units (#)` / `Sales` |
| Advertised Product: total sales / orders / units | `7 Day Total Sales` / `Orders (#)` / `Units (#)` | `14 Day Total Sales` / `Orders (#)` / `Units (#)` |
| Advertised Product: own vs other split | `7 Day Advertised SKU Sales` and `7 Day Other SKU Sales` | **does not exist** — 34 columns, none of them a split |
| Campaign id | not in the export | not in the export |
| Rows with `advertised == purchased` | 0 of 444 | **16 of 77** |
| Row grain of the advertised export | campaign, ad group, ASIN, date span | the same **plus Advertised SKU** — 254 ASINs carry more than one SKU, and ignoring the SKU would collapse 351 genuine rows |

Consequences, all visible on the page rather than papered over:

- **Direct and Indirect sales are `N/A — Not provided by this report` for every SD campaign.** They
  are never derived by subtracting one side from the total. The Indirect Sales Share tile is
  computed over the sales that *do* report a split, and says so when SD is in scope.
- **SD rows are classified Direct or Indirect from the ASINs themselves**, which the SD Purchased
  Product export supports (unlike the SP one), so its 16 same-ASIN rows read Direct.
- **Campaign identity is `account + ad type + campaign name`**, because neither export carries a
  campaign id. A name used by both products is two campaigns: the warehouse holds a real example
  (`Cables`, SP and SD), and `test_sd_reports.py` proves the two never merge.
- **Attribution windows differ (7 day vs 14 day)**, so the coverage card carries a *Check* warning
  whenever both are shown together, and every Ad Type cell states its own window.
- Spend is allocated only within its own product: an SD campaign's spend is never shared out over
  orders a Sponsored Products campaign produced.

An **Advertising Type** filter — All (SP + SD) / SP / SD — sits under Category and in the report's
period card. It runs through one predicate (`upTypeOk`) used by every split the page takes, so the
Overview KPIs, ACoS vs cap, Campaign Performance, ASIN Analysis, Campaign ACoS and Spend Gap, both
indirect tables, the insights and the Target ASIN picker all narrow together. **Ad Type** columns
were added to Campaign Performance, Campaign ACoS and Spend Gap, ASIN Analysis and both indirect
tables.

Measured on the real exports (DC Voltage, 2026-10-01 → 2026-10-18):

| | Sponsored Products | Sponsored Display |
|---|---|---|
| Advertised rows / campaigns | 9,366 / 128 | 5,309 / **18** |
| Purchased rows | 444 | 77 |
| Spend | £5,917.54 | £408.46 |
| Attributed sales | £19,093.79 | £1,275.80 |
| Attributed orders | 877 | 74 |
| Cross-ASIN orders / sales | 415 / £8,640.80 | 37 / £668.33 |
| Advertised ASINs | 5,588 | 2,582 (1,752 advertised by both, so the picker lists 6,418 not 8,170) |

A searched Target ASIN now shows both products' campaigns: `B0C7KHBZW7` went from **4** campaigns
to **7** (4 SP + 3 SD), and the filter splits them 4 / 3.

**The upload path works for any period, not just the embedded one.** `read_reports.py` bakes the
current exports into the page, but the five file pickers under *Data and settings* rebuild the
whole dataset in the browser: the reporting period, the target universe, the accounts and both ASIN
tables all come from the uploaded files. `test_upload_period.py` proves it by driving the real file
inputs with synthetic exports for 2026-08-01..08-15 and reconciling every figure back to them.

**The reports are the only data source.** Since 2026-10-20 the whole dashboard runs on them —
header period, the KPI row, the ACoS-vs-cap chart, the campaign table, Direct vs Indirect, Top
ASINs and the insights included, not just the sections labelled "from uploaded reports". The
PostgreSQL snapshot stays embedded (the validator reconciles against it) but is **never shown as a
stand-in**: with no reports loaded every figure container says so instead, because the snapshot's
period and definitions differ and showing it would put one period's money under another period's
dates. `test_no_reports.py` asserts no money or percentage leaks into any of the eight containers.

Two things the exports cannot supply, both labelled on the page rather than substituted silently:
the Business Report CSV has no `units_ordered` column, so validation falls back to **Total order
items** and the column header says so; and for the same reason the cross-ASIN *bound* is not shown
— the Incoming and Outgoing tables name the purchased ASIN outright, which is stronger anyway.

Fixed 2026-10-20 while testing that: a target ASIN selected against the *previous* upload used to
survive the swap, which filtered every table and KPI down to an ASIN the new period never
advertised — the dashboard read as broken when it was merely filtered to nothing. Selections that
still exist are kept, the rest are cleared, and the upload message says how many and why.

Thresholds are exactly the PDF's: Keep ≤25%, Monitor ≤28.75%, Optimise ≤37.5%, Investigate above
that or spend-with-no-sales. Spend gap = spend − (sales × cap). Zero-sales cases show N/A, never a
fabricated percentage. **Nothing changes a campaign** — no bid, no pause, no negative keyword.

## Tests

| Suite | What it covers | Result |
|---|---|---|
| `test_incoming.py` | incoming classification, report-grain dedup, the rendered table | 34/34 |
| `test_incoming_ui.py` | the real UI driven by events: every target, every page | 58/58 |
| `test_upload_period.py` | synthetic August exports through the real pickers | 19/19 |
| `test_no_reports.py` | nothing uploaded must mean no figures anywhere | 16/16 |
| `test_sd_reports.py` | Sponsored Display: the brief's 18 scenarios, against the **real** SD exports | 70/70 |
| `validate_indirect.py` | structure + reconciliation against PostgreSQL | 123/128 |

The five `validate_indirect.py` failures are pre-existing warehouse drift, not regressions: the
live SQL has moved on since `indirect_dataset.json` was frozen on 2026-10-19 14:57 (spend
£26,842.72 live vs £26,849.46 in the file).

`test_sd_reports.py` pushes the two real `.xlsx` exports through the page's own zip+XML reader in
headless Chrome and reconciles the result against what openpyxl read from the same files — two
different parsers agreeing on the real exports, rather than a synthetic fixture agreeing with
itself.

## Reconciliation

Totals are re-derived by a second, differently-written query straight off the fact table:

| | SQL | Dashboard |
|---|---|---|
| Spend | £26,850.35 | £26,850.35 |
| Attributed sales | £92,928.21 | £92,928.21 |
| Orders | 4,376 | 4,376 |
| Campaigns | 468 | 468 |
| Business Report ASINs / units | 14,444 / 13,312 | 14,444 / 13,312 |

Duplicate-spend prevention is proven, not assumed: `(date, ad_id)` is unique over the window
(516,582 rows = 516,582 distinct), and both dimension keys are unique
(`campaigns.campaign_id` 5,375/5,375, `ad_groups.ad_group_id` 15,020/15,020), so no join can
multiply spend.

## Not done

**The tab is not yet integrated into the Final Output Sales dashboard.** That dashboard publishes
daily at 08:00 to ph_task rows 2226-2228 and to Vercel production, so editing
`04_HTML_Report/template/report_template.html` risks a live regression and needs approval first.
Nothing under `04_HTML_Report/`, `03_SQL/`, `06_Validation/` or `run_refresh.py` has been touched —
this folder is additive only.

When approved, integration is: a third `<button data-tab>` at `report_template.html:171`, a
`<section id="tabIndirect" hidden>`, an extension to the toggle at line 534, plus
`extract_indirect.py` and `validate_indirect.py` added to the `FULL` list in `run_refresh.py`.

## Open questions

1. **Accounts** — confirm Amazon UK (LEDSone + DC Voltage) is the intended scope, given the dropdown shown was the eBay one.
2. **Target ASIN list** — "advertised in scope" is the working definition. Alternatives: all 11,399 portfolio ASINs, or the 147 `Special-%` ASINs.
3. **Attribution window** — `performance_data.total_sales` has no window suffix; the 7-day exclusion assumes a 7-day window. Worth confirming with the sync owner.
4. **Purchased Product report** — ingest it, or keep the blocked panels as they are?
5. **Action log** — approve a table for Step 9, or leave it as a format?
