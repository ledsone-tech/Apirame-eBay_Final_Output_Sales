# Indirect Sales Analysis — 25% ACoS Cap

Standalone dashboard for the Sponsored Products indirect-sales workflow
(`Indirect Sales Workflow – 25_ ACoS Cap (1).pdf`, @Utharsika, 16 Oct 2026).

**Deliverable:** `indirect-sales-analysis.html` — opens directly in a browser, no server,
no external requests, no credentials. 15.42 MB.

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
| Reporting window | 2026-09-01 → 2026-10-14 — the last 7 days dropped so attribution settles (PDF rule), so the end date moves with the extraction date. Snapshot re-extracted 2026-10-21; the 19 Oct extraction ended 2026-10-12. The rule is confirmed by the feed itself: on 19 Oct it held 16,090 rows for 17 Oct, 9,247 for 18 Oct and 2,839 for 19 Oct. |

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

Verified on the preloaded ten-report snapshot (both accounts, 2026-10-01 → 2026-10-18, all
targets): **662** target ASINs with incoming sales, **812** relationships, **718** orders,
**£15,724.70**, **547** unique source ASINs. With DC Voltage's five files alone the same figures
were 356 / 432 / 392 / £8,019.80 / 293, and before the Sponsored Display exports 292 / 355 / 338 /
£7,223.50 / 245 — each addition is additional rows, never a restatement of the earlier ones.

Filtering to one account re-scopes the target universe to that account's own advertised ASINs, so
LEDSone shows **356** of its 358 purchased-side relationships: the other two bought an ASIN only
DC Voltage advertises, which is not a LEDSone target. Adding LEDSone's ad reports also widened the
global target universe, which is why the targets with no Business Report row for their own account
went from 1 to **24** — all Sponsored Display, all shown as `N/A — Period/Account Mismatch`.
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
were added to Campaign Performance, Campaign ACoS and Spend Gap, and ASIN Analysis. The two
indirect tables were given one too and then had it **removed the same day (20 Oct 2026)**: the tag
plus its attribution window made every row double height. The type is still part of their grain,
so SP and SD relationships never merge — it is carried in the campaign cell's tooltip
("Sponsored Products – 7 day Other SKU", "Sponsored Display – 14 day Brand Halo") and in the
campaign name, rather than in a column of its own.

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

## The preloaded ten-report snapshot (21 Oct 2026)

The page now opens on the real combined LEDSone + DC Voltage analysis with nothing to upload.
`read_reports.py` bakes ten console exports into `data/reports.json`, and `meta.source` is
`"preloaded"` so the page can tell that snapshot apart from one a viewer assembles in the browser.

| Account | SP advertised | SP purchased | SD advertised | SD purchased | Business Report |
|---|---|---|---|---|---|
| LEDSone | 3,122 | 530 | 768 | 19 | 6,067 |
| DC Voltage | 9,366 | 444 | 5,309 | 77 | 5,202 |

All ten are GBP and cover **2026-10-01 → 2026-10-18**. Combined: spend **£12,873.57**, attributed
sales **£41,679.50**, **1,936** orders, **370** campaigns (LEDSone 224, DC Voltage 146; SP 340,
SD 30), **3,931** ASINs in ASIN Analysis.

**Account ownership is verified, not assumed.** All 605 campaign names across the eight ad exports
resolve in `amazon_campaigns.campaigns` to their own account's `sub_source` and to no other:
LEDSone 212/212 SP advertised, 144/144 SP purchased, 12/12 SD advertised, 3/3 SD purchased;
DC Voltage 128/128, 86/86, 18/18, 2/2. Nothing unresolved, no crossover.

**Uploads replace, never merge.** A viewer's own exports overwrite `RP` outright — `meta.source`
flips to `"upload"`, the badge reads *Your uploaded reports*, the sidebar counts their files, and
the preloaded figures disappear rather than blending. `test_ten_reports.py` proves the combined
£12,873.57 is gone after a 3-file upload and that only the uploaded account remains selectable.

Two label corrections went with it, because they had become false: the sidebar note claiming *the
Purchased Product report is not ingested* (it is — 1,070 rows), and the workflow list calling the
direct/indirect split **Blocked**. The header badge, subtitle and sidebar are now generated from
the active dataset and say *preloaded snapshot*, never *live*.

### ASIN Sale Type

A column in ASIN Analysis, immediately after **Ad Type**. It classifies exactly one relationship
and says so in its tooltip: **the sales an ASIN's own advertisements produced** — Direct where the
purchased ASIN is that ASIN, Indirect where it is a different one. The orders *other* ASINs' ads
brought to it are a separate relationship and stay out of the verdict; they are the *Other ASIN
orders* column and the Incoming Indirect Sales table.

Each advertising product is judged on the evidence it actually reports, then combined:

| | Direct evidence | Indirect evidence |
|---|---|---|
| SP | `7 Day Advertised SKU Sales` from the Advertised Product export | `7 Day Other SKU Sales`, corroborated by its purchased rows |
| SD | same-ASIN rows in the Purchased Product export (the Advertised one has **no** split) | different-ASIN rows in the same export |

On the current snapshot: **Direct + Indirect 221**, **Direct Only 333**, **Indirect Only 368**,
**No Attributed Sales 2,831**, **N/A 178** (15 *Attribution Data Unavailable*, 163 *No Advertising
of Its Own*), with **23** rows marked *partial*.

Three deliberate refusals to guess:

- Absence of an SD purchased row is never read as zero. Where an SD ASIN's sales exceed what its
  brand-halo rows explain, the gap is stated in the tooltip and the row is marked *partial*.
- The 15 `N/A — Attribution Data Unavailable` rows all have real attributed sales (e.g. `B09V8B973P`,
  £31.57) whose brand-halo row reports £0.00 — so neither "no sales" nor any split would be true.
- An ASIN that ran no ads of its own reads `N/A — No Advertising of Its Own`, not *No Attributed
  Sales*: it did sell, just through someone else's ad.

A defect was fixed alongside it. `upAsinRows` had been counting the SD exports' 21 same-ASIN rows
as cross-ASIN on both sides — inflating *Orders its ads brought on other ASINs* and *Other ASIN
orders*. `upIncSplit` had always excluded them, so the two tables now agree.

### CSV export

Six buttons: ASIN Analysis, Campaign Performance, Indirect Sales Report, Incoming Indirect Sales,
Business Sales Validation, and All Analysis (every table as labelled sections of one file). Each
builds from the same row builder the table renders from, so the export is the whole **filtered**
set across every page — 3,931 ASIN rows, not the 50 on screen — and its Spend column totals the
dashboard's Total Spend exactly.

Every file opens with a header block naming the data source and snapshot time, report period,
selected window, account, advertising type, category, target ASINs, currency, ACoS cap and the
per-file source coverage. Three rules hold in the data:

- A value no report defines is written as its `N/A - ...` text, never as 0.
- Cells starting `=`, `+`, `-`, `@`, tab or CR are prefixed with an apostrophe, so an Amazon
  campaign name cannot execute as a formula. Tested with a real `=SUM(1+1)*cmd|…` campaign name.
- Money and percentages are bare numbers; the currency is named once in the header.

**XLSX is deliberately not offered.** A real `.xlsx` needs a ZIP writer, and this page is a single
self-contained file that makes no external requests — bundling one would cost more than it buys,
since CSV opens directly in Excel. The brief asked for XLSX only "when a tested offline or bundled
export library is available"; none is.

### Portfolio owner filter (21 Oct 2026)

A sidebar picker holding the ASIN-to-person assignment from the **Master Amazon UK 4th Cycle** tab
of the sheet that assignment is maintained in. `read_owners.py` imports it to `data/owners.json`
through the sheet's public xlsx export; `build_indirect.py` injects it at `/*__OWNERS__*/`.

**Why not from PostgreSQL.** `indirect_dataset.json` already carries an owner per ASIN in
`portfolio[asin][1]`, but it is a cycle behind: it holds 875 ASINs for utharsika, every one inside
the sheet's *3rd* Cycle list. On the 4th Cycle tab she holds 1,100 under four categories, and only
430 of the DB's 875 are among them. The sheet is where the assignment is managed, so the sheet
wins — and the tab is named on the page, so a viewer can see which cycle they are looking at.

88 columns resolve to **24 owners over 10,857 ASINs**. **2,946 of the 8,578 advertised ASINs are
not on the sheet**; the note says so, and they are excluded by an owner filter rather than assigned
to anyone.

**Only Utharshika is selectable** (user decision, 21 Oct 2026) — `OWN_ONLY` at
`indirect_template.html:433`, with the count of her advertised ASINs beside the name (677) so the
filter can never open empty. All 24 owners are still imported and that is the point: every ASIN's
owner remains known, so another owner's ASIN is *excluded* when the filter is on instead of being
counted as hers. The note states the restriction, so a name missing from the picker reads as a
decision rather than as an import that failed to find it. Setting `OWN_ONLY` to `null` offers every
owner again, busiest first.

**Nothing is merged.** `Tharsika Jaf` (231) and `Tharsika Jaffna` (44) stay two entries, as do
`Prasath` (577) and `Prasath Wire Cage` (167) — the latter having no `" - "` separator to split on.
All three cases are recorded in `meta.flags` and surfaced in the sidebar note, because deciding
they are one person would reassign someone's ASINs on an inference.

Three different grains carry the filter, which is where the care is needed:

| Section | Filtered on |
|---|---|
| Overview cards, Campaign Performance, outgoing Indirect Sales Report | the ASIN whose **ad spent the money** |
| Incoming Indirect Sales | the **purchased** ASIN — "what sold for this owner" |
| ASIN Analysis | the **row's own** ASIN |

The third was a defect, found by `test_owner_filter.py` and fixed. `upSplit()` filtered the source
rows on the advertising ASIN, but a row of ASIN Analysis is keyed by the ASIN it is *about*, and
for a purchased row that is the ASIN which **sold**. Selecting Utharshika therefore returned 514
rows: 73 were other owners' ASINs that her ads had sold, while 15 of her own — the ones that only
ever sold through someone else's ad — were missing. `upSplit` now takes an `anyOwner` flag that
ASIN Analysis alone passes, and re-applies the owner test on each row's own ASIN, exactly as
`upIncSplit` already did. The table now returns **456**, which set-equals her ASINs in it.

Two smaller rules: the CSV header carries a `Portfolio owner` line naming the owner *and* the cycle
it came from, and changing account resets the owner, because a name holding nothing in the newly
selected account would otherwise empty every table.

## Tests

| Suite | What it covers | Result |
|---|---|---|
| `test_ten_reports.py` | the ten preloaded reports, ASIN Sale Type and the CSV exports | 75/75 |
| `test_owner_filter.py` | the owner sheet, the picker, and what selecting a name narrows | 39/39 |
| `test_incoming.py` | incoming classification, report-grain dedup, the rendered table | 34/34 |
| `test_incoming_ui.py` | the real UI driven by events: every target, every page | 55/55 |
| `test_upload_period.py` | synthetic August exports through the real pickers | 19/19 |
| `test_no_reports.py` | nothing uploaded must mean no figures anywhere | 16/16 |
| `test_sd_reports.py` | Sponsored Display: the brief's 18 scenarios, against the **real** SD exports | 70/70 |
| `validate_indirect.py` | structure + reconciliation against PostgreSQL | 128/128 |

`validate_indirect.py` reconciles the embedded snapshot against live SQL, so it fails by design
once the warehouse restates a day the frozen file already holds. On 2026-10-21 it reported 8 such
failures against the 19 Oct snapshot (spend £26,836.24 live vs £26,849.46 in the file, and seven
more of the same kind). Re-running `extract_indirect.py` — read-only, as always — cleared all 8.
A drift failure is the expected state of a stale snapshot, not a defect in the page: the fix is
always a re-extract, never an edit to the figures.

`test_sd_reports.py` pushes the two real `.xlsx` exports through the page's own zip+XML reader in
headless Chrome and reconciles the result against what openpyxl read from the same files — two
different parsers agreeing on the real exports, rather than a synthetic fixture agreeing with
itself.

## Reconciliation

Totals are re-derived by a second, differently-written query straight off the fact table:

| | SQL | Dashboard |
|---|---|---|
| Spend | £27,997.79 | £27,997.79 |
| Attributed sales | £97,530.99 | £97,530.99 |
| Orders | 4,595 | 4,595 |
| Campaigns | 470 | 470 |
| Business Report ASINs / units | 14,665 / 13,959 | 14,665 / 13,959 |

On the 2026-10-21 snapshot (2026-09-01 → 2026-10-14). Both columns move together on every
re-extract — what is being proven is that they agree, not the particular figures.

Duplicate-spend prevention is proven, not assumed: `(date, ad_id)` is unique over the window
(516,582 rows = 516,582 distinct, measured on the 2026-09-01 → 2026-10-12 window), and both
dimension keys are unique
(`campaigns.campaign_id` 5,375/5,375, `ad_groups.ad_group_id` 15,020/15,020), so no join can
multiply spend.

## Deployment (`11_Indirect_Sales_App`)

Published to the Vercel project `indirect-sales-analysis` (`prj_mKwiJk5Ui0yJRaPdeCkjFkNBjecG`,
team `apiramedigit-labs-projects`, account `apiramedigit@gmail.com`, **Hobby** plan).

| | |
|---|---|
| Production | <https://indirect-sales-analysis.vercel.app/> — `/` serves the dashboard itself, so `/#overview` opens it directly |
| Build step | `cp 10_Indirect_Sales/indirect-sales-analysis.html` over **both** `public/index.html` and `public/dashboard.html`, so `/` and `/dashboard` are the same verified file |
| Protection | Vercel Authentication, `ssoProtection.deploymentType = "all"` (21 Oct 2026) |

**The project's Root Directory is `11_Indirect_Sales_App`, so `vercel deploy` must run from the
directory ABOVE it.** Run inside `11_Indirect_Sales_App/` it fails with *Root Directory
"11_Indirect_Sales_App" does not exist* — the CLI uploads the cwd and then looks for that folder
inside it. Deploy from the repository root, or from a staging directory holding `.vercel/` beside
an `11_Indirect_Sales_App/` copy.

**Why `deploymentType: "all"` matters.** It was `all_except_custom_domains` ("Standard
Protection"), which exempts project domains: the generated production URL was protected but
`indirect-sales-analysis.vercel.app` served the whole dashboard — commercial advertising data — to
anonymous requests. `"all"` closes that. Verify with an unauthenticated request, which must be a
302 to `vercel.com/sso-api`, not a 200.

On Hobby this means **only the owner account can open it** — a Hobby team takes no members. For
anyone else the choices are the automation bypass token (a secret link, so shared deliberately and
never published) or a Pro upgrade, which also unlocks Password Protection and shareable links.
Authenticated checks from the CLI use `vercel curl <url>`; plain `curl` sees only the login
redirect.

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
