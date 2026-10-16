# Source and asset discovery — 2026-10-09

**Purpose:** Record what already exists in the EFOS project before creating anything, per the Reuse → Extend → Merge → Create New order.
**Requirement ID:** REQ-EFOS-D01
**Business question:** Which existing assets answer today's investigation, and where is duplication a risk?
**Owner/Reviewer:** Owner = execution worker (Claude). Reviewer = GPT — Pending confirmation.
**Status:** COMPLETE (point-in-time snapshot, 2026-10-09 morning).

## 1. Existing files and scripts (inspected)

```
eBay_Final_Output_Sales/
├── run_refresh.py                  # daily orchestrator: backup → steps → restore-on-failure; logs/run_log.jsonl
├── 01_Requirements/                # Ebay.xlsx (canonical requirement workbook) + CSV export
├── 03_SQL/
│   ├── extract.py                  # Sep LY/TY sales/traffic/ads → data/dataset.json (order_management_copy + ledsone)
│   ├── extract_daily.py            # day-level data 1 Sep → latest Completed order date → daily_detail.json
│   ├── extract_prices.py           # BOS feed + BLOS API + BLOS screen scrape → price_snapshots/<date>.json  ← PARSER UNDER INVESTIGATION
│   ├── extract_sheet_prices.py     # PVC sheet "finalize rec price" → data/ebay_price_sheet_fill.json (manual rerun)
│   ├── extract_listing_prices.py   # current eBay listing price (ledsone ebay_listings)
│   ├── extract_ph.py               # PH ownership from Google Sheet "Master Sheet Ebay 4th Cycle" + DB reconciliation
│   └── perm_check.py
├── 04_HTML_Report/  build.py, rules.py, data/, template/, eBay_Final_Output_Sales_September_2026.html (12.4 MB)
├── 05_Evidence/     README.md (canonical build/evidence log §1–§15+), price_sources/<date>/, ph_mapping/, exports/
├── 06_Validation/   validate_data/html/ph/full_ph/price_tab/main_daily.py, test_money_cell.py (NEW 10:10 today), price_recon/, reports/
├── 07_Archive/      dated pre-change backups incl. pre_sheet_authoritative_2026-10-09, pre_oct8_recovery_2026-10-09
└── logs/            run_log.jsonl, scheduled_run_output.txt, scheduled_task.xml, val_*.txt
```

## 2. Existing dashboard generation process

`run_refresh.py` (scheduled 08:00, Windows task `EFOS_Daily_Final_Output_Sales_Refresh`) runs, in order: extract_ph → extract → validate_data → extract_daily → extract_prices → extract_listing_prices → build → validate_html → validate_ph → validate_price_tab → validate_main_daily. Any failure restores the guarded outputs (dashboard HTML + data JSONs) from a pre-run backup — **a failed step means the dashboard silently stays on yesterday's data**, which is exactly what happened on 10-08 and 10-09.

## 3. Relevant PostgreSQL source information

- Sales/orders/traffic: **order_management_copy** via `DATABASE_URL` env var → verified today to resolve to host 149.28.134.54:5435 (host/db printed by a read-only script; credentials never echoed).
- Ads/listing prices: **ledsone** via `WLP_SOURCE_DB_URL`.
- Key tables (names taken from working production SQL in `03_SQL/`): `public.order_transaction` (ss_name, market_place, item_id, sku, order_date, order_status, order_total, order_id, quantity, item_price, source_name), `public.traffic_data` (sub_source_name, market_place, ref_id, date, click, impression, which_channel).
- Credential file `temp_user (1) 2.py` found at `C:\Users\LED 222\Downloads\temp_user (1) 2.py` (plus older copies `temp_user.py`, `temp_user (1).py` in Downloads). Inspected read-only; see `../03_EVIDENCE` §4. Its sample CREATE TABLE / INSERT SQL was NOT executed; file left where it is, not version-controlled.

## 4. Existing BLOS price extraction logic

`03_SQL/extract_prices.py`: logs into BLOS, pulls `/api/listing-channel-price` per channel (6 channels), then scrapes the BLOS "SKU Price" screen with Playwright (Show Packs on) because the API leaves combo SKUs unpriced. `money_cell()` parses each RECOMMENDED PRICE cell; the screen value must equal the API `recommended_price` wherever both exist, else the script exits loudly. Raw responses are archived per day under `05_Evidence/price_sources/<date>/`.

## 5. Asset reuse opportunities (applied)

| Need | Reused asset |
|---|---|
| Requirement baseline | `01_Requirements/Ebay.xlsx` + `05_Evidence/README.md` §1 — referenced, not copied |
| Evidence store | `05_Evidence/` + `logs/` — today's findings reference them by path |
| Validation harness | `06_Validation/` validators + the brand-new `test_money_cell.py` (run today: 18/18 PASS) |
| Oct 7–9 SQL | Column/table names taken from proven production SQL in `extract.py` / `extract_daily.py` — nothing invented |
| Backups | `07_Archive/` convention already covers pre-change snapshots |

## 6. Duplicate-risk assessment

- **High risk avoided:** `C:\Users\LED 222\eBay_Final_Output_Sales_September_2026` is an older Mini-AIOS copy of this project (stale since before 2026-10-07). Creating "Mini-AIOS" content there, or copying its docs here, would fork the truth. This workbench lives inside the live project and only references the copy.
- `05_Evidence/README.md` is the canonical build log — today's evidence file does NOT restate it; it adds only 2026-10-09 findings.
- No existing 02_PROMPTS / skills / capability / handover / closure structure existed in this project → created new (no merge conflict).
- No file was overwritten; all 13 workbench files are new paths under `Mini-AIOS/`.

## 7. Prior work discovered on today's two issues

- `logs/run_log.jsonl`: 10-08 run FAILED at `extract_ph.py` (DNS: `getaddrinfo failed` fetching the Google Sheet); 10-09 09:02 run FAILED at `extract_prices.py` (unparseable `db:€…` cells on ledsonede).
- `extract_prices.py` was already patched at **10:10 today** (money_cell two-line handling, docstring dated, "verified ledsonede 2026-10-09") together with `06_Validation/test_money_cell.py` (10:10:40) and a `validate_price_tab.py` touch (10:10:24). An archive `07_Archive/pre_oct8_recovery_2026-10-09` exists — recovery work had already begun before this workbench.
- `05_Evidence/price_sources/2026-10-09/` holds partial raw captures from the failed run (API responses saved before the screen scrape aborted).

## 8. Unverified assumptions (open)

1. **NOT VERIFIED:** that the patched `money_cell()` survives a full live `extract_prices.py` run (unit tests only).
2. **NOT VERIFIED:** who/what stalled the order sync into order_management_copy after 2026-10-08 01:10:07 — outside this repo's visibility.
3. **NOT VERIFIED:** whether the second host in the credential file (178.18.248.100:5435, same db name `order_management_copy`) is a replica, an old host, or unrelated; production `DATABASE_URL` points at 149.28.134.54.
4. **PENDING:** whether BLOS will render `db:` lines on channels other than ledsonede.

**Known limitations:** directory listing excluded bulk data dirs (data/, price_sources contents) by design; sizes as of this morning.
**Next action:** read `../03_EVIDENCE/2026-10-09_database_and_parser_evidence.md`.
