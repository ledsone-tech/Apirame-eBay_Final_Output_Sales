# Database and parser evidence — 2026-10-09

**Purpose:** Primary evidence for REQ-EFOS-D01: the October 8 sales gap and the `extract_prices.py` BLOS parser failure.
**Requirement ID:** REQ-EFOS-D01
**Business question:** Is the Oct 8 gap a dashboard bug or a source problem, and is the parser fixed?
**Owner/Reviewer:** Owner = execution worker (Claude). Reviewer = GPT — Pending confirmation.
**Status:** Evidence captured; items marked VERIFIED only where a command was actually run today.

---

## Evidence E1 — Daily refresh failures (VERIFIED, log inspection)

- **Source system:** local pipeline logs.
- **Method:** read `logs/run_log.jsonl` + `logs/scheduled_run_output.txt`.
- **Findings:**
  - 2026-10-08 08:35 run: FAILED at step 1 `03_SQL/extract_ph.py` — `urllib.error.URLError: getaddrinfo failed` fetching the PH Google Sheet (DNS/network, not code). Dashboard restored to the 10-07 build.
  - 2026-10-09 09:02 run: extract_ph/extract/validate_data/extract_daily all PASSED; FAILED at `03_SQL/extract_prices.py`:
    `BLOS screen ledsonede: unparseable RECOMMENDED PRICE [('PHSF1AGTGB', '€15.49\ndb:€17.09'), ('PHSF1BMTBM', '€15.29\ndb:€16.89'), …]` — dashboard again restored to the 10-07 build.
  - Consequence: `04_HTML_Report/data/price_snapshots/` still ends at `2026-10-07.json` (VERIFIED by directory listing) and the published dashboard data predates Oct 8.

## Evidence E2 — October 8 sales gap is in the SOURCE database (VERIFIED, read-only SQL)

- **Source system:** order_management_copy (PostgreSQL via `DATABASE_URL`; resolved host 149.28.134.54:5435 — host printed by the script, credentials never echoed).
- **Method:** read-only psycopg2 session (`readonly=True`), scratchpad script `oct8_check.py`; production SS list `('so_926407','led_sone','electricalsone','huettenlampen','ledsonede')`, `source_name='EBAY'`.
- **Results (2026-10-09 morning):**

| Measure | Value |
|---|---|
| Latest **Completed** eBay order date | **2026-10-07** |
| Latest eBay order timestamp, any status | **2026-10-08 01:10:07** |
| Latest eBay traffic date (`traffic_data`, which_channel=2) | 2026-10-06 |

| Day | Status | Distinct orders | Rows |
|---|---|---|---|
| 2026-10-06 | Completed | 131 | 146 |
| 2026-10-06 | Refunded | 2 | 2 |
| 2026-10-07 | Completed | 47 | 50 |
| 2026-10-07 | Hold | 4 | 4 |
| 2026-10-07 | New | 109 | 120 |
| 2026-10-08 | New | **1** | 1 |

- **Interpretation:** Two sync symptoms, both upstream of this project:
  1. **Ingest stall:** only 1 eBay order row exists for all of Oct 8 (a normal day has ~130+ orders, cf. Oct 6); nothing ingested after 2026-10-08 01:10:07.
  2. **Status-progression stall:** Oct 7 still shows 109 New + 4 Hold against only 47 Completed — on a healthy day most progress to Completed. The dashboard counts **Completed only** (requirement rule), so even Oct 7 is understated at source.
- The dashboard's "Calendar Date To = latest Completed order date" logic is therefore working as designed; it reports 2026-10-07 because that IS the latest Completed date in the source.
- **This repo cannot fix E2.** The sync into order_management_copy is owned outside this project (OMS/sync team). Blocker recorded in `../07_HANDOVER`.

## Evidence E3 — Parser failure and fix state (VERIFIED code + unit test; live run NOT RUN)

- **Source system:** BLOS SKU Price screen (blos.vercel.app) via `03_SQL/extract_prices.py`.
- **Method:** code inspection + offline unit-test run.
- **Root cause:** since 2026-10-08 the BLOS screen renders TWO lines in a RECOMMENDED PRICE cell when its live recalculation differs from the stored price, e.g. `€15.49⏎db:€17.09`. The pre-fix `money_cell()` accepted only single-line money values and (correctly, by design) failed loudly instead of guessing.
- **Fix found in place** (file mtimes 2026-10-09 10:10, i.e. after the 09:02 failure, before this workbench): `money_cell()` now returns the **`db:` (stored) value** for two-line cells — the stored price is what the API returns as `recommended_price` (docstring: verified ledsonede, screen db:17.09 == API 17.09). Single-line behaviour unchanged; any other shape (lone `db:` line, 3 lines, non-money text) still returns False → loud failure, never silent 0.
- **Unit test run TODAY (VERIFIED):** `python 06_Validation/test_money_cell.py` → **18/18 PASS** (old single-line formats, 4 two-line variants incl. thousands separators and `db: ` with space, 5 malformed shapes all rejected).
- **NOT RUN:** a live `extract_prices.py` since the fix. The 09:02 failure is the only live contact with the new format; the fix has not yet produced a 2026-10-09 price snapshot. `05_Evidence/price_sources/2026-10-09/` holds only the pre-crash raw API captures.
- **Residual check that protects us:** the script still requires screen==API on every API-priced SKU and SKU-set equality per channel, so a wrong `db:` reading cannot pass silently.

## Evidence E4 — Credential file inspection (VERIFIED, read-only)

- **File:** `C:\Users\LED 222\Downloads\temp_user (1) 2.py` (accessible; older copies `temp_user.py`, `temp_user (1).py` beside it).
- **Findings (no secrets reproduced here):** psycopg2 script with hardcoded defaults: host **178.18.248.100**, port **5435**, dbname **order_management_copy**, user **postgres** (despite the "temp_user" filename), password hardcoded in plain text (NOT copied anywhere; file NOT placed under version control). Contains sample `CREATE TABLE tech_team_outputs.sample_table` + INSERT — **NOT executed**, per safety rules.
- **Discrepancy flagged:** production `DATABASE_URL` points at 149.28.134.54:5435 for the same database name. Whether 178.18.248.100 is a replica/old host is **NOT VERIFIED** (no connection was attempted to it).

## Evidence status summary

| ID | Claim | Status |
|---|---|---|
| E1 | 10-08/10-09 refreshes failed; dashboard auto-restored | VERIFIED |
| E2 | Oct 8 gap originates in source DB sync (ingest + status stall) | VERIFIED (query results above) |
| E3a | Parser root cause = new `db:` second line | VERIFIED (log + code) |
| E3b | Fix parses stored `db:` price; 18/18 unit tests | VERIFIED today |
| E3c | Fix works on a full live extract | **NOT RUN** |
| E4 | Credential file settings | VERIFIED (inspection only) |

## Outstanding gaps

1. Live `extract_prices.py` run post-fix (needs authorization — it writes a snapshot and evidence files).
2. Source sync recovery for Oct 8+ orders and Oct 7 status progression — external owner, **PENDING**.
3. Traffic lag (latest 2026-10-06) — consistent with the known ~1–3 day eBay traffic lag, severity unclear until orders resume.

**Known limitations:** E2 numbers are a point-in-time snapshot; rerun `../09_SQL/october_8_readonly_query_pack.sql` to refresh.
**Next action:** GPT review; then authorized live parser run once source sync is confirmed recovering.
