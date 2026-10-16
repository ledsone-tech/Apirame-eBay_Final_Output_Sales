# CAPABILITY: eBay sales data validation (EFOS)

**Purpose:** Register what the EFOS project can currently validate about eBay sales/price data, honestly scoped to what is proven.
**Requirement ID:** REQ-EFOS-D01
**Business question:** What validation power exists today, and under what conditions can it be reused?
**Owner/Reviewer:** Owner = execution worker (Claude). Reviewer = GPT — Pending confirmation.
**Status / maturity:** see table below — nothing claimed beyond evidence.

## Capability name

eBay Final Output Sales — data, parser and price validation.

## Business problem solved

Detects, with evidence, whether a missing day / wrong price on the dashboard is caused by (a) the source database sync, (b) the extraction pipeline, (c) the BLOS/BOS/PVC price sources, or (d) the HTML build — before anyone "fixes" the wrong layer.

## Current available functionality

| Component | What it proves | Maturity |
|---|---|---|
| `run_refresh.py` backup/restore + `logs/run_log.jsonl` | A failed refresh never ships a broken dashboard; full step-level failure history | **ACTIVE** (proven live 10-08, 10-09) |
| `06_Validation/validate_data.py` | 358 SQL-vs-report checks on sales/orders/views | ACTIVE (last green 10-09 09:03) |
| `06_Validation/test_money_cell.py` | BLOS price-cell parser incl. 2026-10-08 `db:` format | **TESTED offline** (18/18 today); live NOT RUN since fix |
| `06_Validation/validate_price_tab.py` | Price tab vs BOS/BLOS/PVC rules (54 checks) | ACTIVE as of 10-08/early 10-09 runs; must re-prove after next refresh |
| `validate_html.py` / `validate_ph.py` / `validate_main_daily.py` | Rendered page vs source per row/PH/date-range | ACTIVE (last green 10-07 full run) |
| Read-only source gap check (`Mini-AIOS/09_SQL` pack) | Ingest/status stall at order_management_copy | **NEW today**, used once (VERIFIED results in 03_EVIDENCE) |

## Required inputs

`DATABASE_URL` (order_management_copy, read-only use), `WLP_SOURCE_DB_URL` (ledsone), BLOS credentials via env/`product-page/.env` (live price checks only), Python 3.13 + psycopg2 + Playwright.

## Execution steps

Discovery: skill `../05_SKILLS/2026-10-09_EFOS_parser_and_data_validation_skill.md`. Full validation: `python run_refresh.py` (only when a refresh is authorized — it rewrites dashboard data on success).

## Evidence requirements

Each run leaves: `logs/run_log.jsonl` line, validator reports under `06_Validation/reports/`, raw price captures under `05_Evidence/price_sources/<date>/`. Investigation evidence goes to `Mini-AIOS/03_EVIDENCE/` with VERIFIED/NOT RUN labels.

## Reuse conditions

- Read-only DB sessions for investigations (`readonly=True`), always.
- Never bypass a loud parser failure by guessing a value; extend tests first.
- The source-gap check is only meaningful against the production `DATABASE_URL` host (149.28.134.54); the Downloads credential script points at a different, unverified host and must not be substituted.

## Known limitations

- No visibility into the upstream OMS→order_management_copy sync job (owner unknown to this repo — PENDING).
- Parser live-path (Playwright scrape) untested since the 10-09 10:10 fix.
- Traffic data lags orders by ~1–3 days; a missing *latest* traffic day is normal, a missing order day is not.

**Pass/fail criteria:** capability rows may move to ACTIVE only on a green live run recorded in `logs/run_log.jsonl`.
**Next action:** after the authorized implementation run, update the maturity column with the run-log line as evidence.
