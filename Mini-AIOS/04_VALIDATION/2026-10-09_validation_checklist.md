# Validation checklist — 2026-10-09

**Purpose:** Record what is proven, what failed, and what has deliberately not been run in the REQ-EFOS-D01 discovery phase.
**Requirement ID:** REQ-EFOS-D01
**Business question:** Which parts of the Oct-8/parser problem are verified, and what must the implementation phase still prove?
**Owner/Reviewer:** Owner = execution worker (Claude). Reviewer = GPT — Pending confirmation.
**Status:** Discovery-phase results below; implementation-phase tests all NOT RUN by design.
**Pass/fail criteria:** a row is PASS only if backed by a command run today or a verified file/log inspection, referenced in the Evidence column.

| # | Test | Result | Evidence |
|---|---|---|---|
| 1 | **October 8 sales availability** — Completed eBay orders for 2026-10-08 exist in `public.order_transaction` | **FAIL** — 0 Completed; exactly 1 order row all day (status New, 01:10:07). Failure is at the SOURCE, not the dashboard. | `../03_EVIDENCE` E2 |
| 2 | **Completed order status progression** — prior days' orders progress New→Completed normally | **FAIL** — Oct 7 stuck at 109 New + 4 Hold vs 47 Completed (Oct 6 reference: 131 Completed). | `../03_EVIDENCE` E2 |
| 3 | **Calendar Date To logic** — dashboard end date = latest **Completed** order date | **PASS** — `extract_daily.py` SQL_END takes MAX(order_date) of Completed only (code inspected); DB returns 2026-10-07, matching the dashboard's range end. Behaviour correct; data stale for external reasons. | `03_SQL/extract_daily.py` lines 44-45; `../03_EVIDENCE` E2 |
| 4 | **BLOS parser compatibility (unit)** — `money_cell()` handles single-line, two-line `db:` and malformed cells | **PASS** — `06_Validation/test_money_cell.py` run today: 18/18. | `../03_EVIDENCE` E3; test output in handover |
| 5 | **BLOS parser compatibility (live)** — full `extract_prices.py` succeeds post-fix and writes a 2026-10-09 snapshot | **NOT RUN** — writes snapshots/evidence; outside read-only authorization. Latest snapshot remains 2026-10-07.json (verified). | `../03_EVIDENCE` E3c |
| 6 | **SKU mapping** — Price-tab SKU joins follow the documented rules (exact SKU per channel; ID×SKU grain B; no borrowing across channels) | **NOT RUN** today — rules documented from code/evidence; last full check was `validate_price_tab.py` 54/54 on 2026-10-09 pre-failure work (log reference), not re-run here. | `../10_SOURCE_MAPPING`; `logs/val_validate_price_tab_2026-10-08.txt` |
| 7 | **Finalized recommended price source** — PVC sheet `finalize rec price` (exact 2 dp half-up) is authoritative on channel ledsone only; BLOS everywhere else | **NOT RUN** (rule documented, not re-executed); rule v2 of 2026-10-09 is in `extract_sheet_prices.py`/`build.py`, previously validated 54/54. | `../10_SOURCE_MAPPING` §5 |
| 8 | **Excel export** — Download Excel on the Final Output Sales tab works post-fix | **NOT RUN** — requires a rebuilt dashboard; deferred to implementation phase. | — |
| 9 | **Regression safety** — a failed refresh cannot leave a broken dashboard | **PASS** — `run_refresh.py` backup/restore inspected; proven live twice this week (10-08, 10-09 runs restored the 10-07 build automatically). | `logs/run_log.jsonl`; `logs/scheduled_run_output.txt` |
| 10 | **No production change during this phase** — DB readonly, no file in the pipeline modified | **PASS** — SQL session opened `readonly=True`; only new files under `Mini-AIOS/` were written. | `../03_EVIDENCE` E2 method; `../08_CLOSURE` |

## Implementation-phase exit tests (all NOT RUN, listed for the next prompt)

1. Live `extract_prices.py` → exit 0, snapshot `2026-10-09 (or later).json` written, screen==API checks green.
2. Full `run_refresh.py` → all 11 steps exit 0 (needs source DB sync recovered for meaningful Oct data).
3. Dashboard shows Oct 8 sales once (and only once) the source holds Completed Oct 8 orders.
4. `validate_price_tab.py` green including the PVC-ledsone-only rule checks.
5. Excel export spot-check.

**Known limitations:** rows 6–7 lean on yesterday's validator runs; they must be re-proven after the next successful refresh.
**Next action:** GPT authorizes implementation; re-run this checklist and flip NOT RUN rows.

---

## Implementation-phase results (2026-10-09, appended after the authorized one-time refresh)

The owner authorized and personally executed `run_refresh_oct8_recovery.py` (full pipeline against the
up-to-date host `178.18.248.100:5435` from the owner's credential file, `DATABASE_URL` overridden for
that run only). Execution log: `../03_EVIDENCE/2026-10-09_refresh_run_output.log`; run-log line:
`../03_EVIDENCE/2026-10-09_run_log_final_line.json` (**status OK, 11/11 steps exit 0**).

| Checklist row | New result | Evidence |
|---|---|---|
| 1–2 (Oct 8 source data) | **RESOLVED via fresh host** — Oct 8: 41 Completed (+111 New/20 Hold/2 Inprogress, normal lag); configured replica 149.28.134.54 still stalled (blocker B1 stands) | refresh log step extract_daily: "1 Sep -> 2026-10-08 (38 days)" |
| 3 (Date To) | **PASS** — Date To = 2026-10-08, default range 1 Sep → 8 Oct | validate_main_daily 23/23, incl. "8 Oct 2026 vs 8 Oct 2025 == direct DB query" (TY £978.53 / 35 orders so far) |
| 4 (parser unit) | **PASS, extended** — 24/24 (`money_cell` + `money_top`); second screen quirk fixed: two-line rows take postage from API `carrier_incl_in_price` (screen shows only its live pass — proven with PHSF1AGTGB stored 14.09 carrier-incl vs live 7.59) | `06_Validation/reports/test_money_cell_results_2026-10-09.txt` |
| 5 (parser live) | **PASS** — extract_prices exit 0, snapshot `2026-10-09.json` written, screen==API and postage guards green on all 5 channels (17 two-line rows per DE channel) | refresh log |
| 6 (SKU mapping) | **PASS** — validate_price_tab 53/53 (54th = baseline identity check, self-skipped as INFO because the extract is newer than the 2026-10-02 baseline — by design) | `06_Validation/reports/price_tab_validation.json` |
| 7 (price rule) | **PASS** — PVC sheet authoritative on ledsone only (79 rows), never elsewhere; payload check: 168627398834 PCCO25WH5PK **£1.81** (PVC sheet) / PCCO20WH5PK £1.59; 267762469285 **£1.59** / £1.39 (BLOS electricalsone) | refresh log; payload verification in handover |
| 8 (Excel) | **PASS** — both tabs' downloads opened and value-exact in-run (20,583-row All-PHs export; main-tab range exports vs direct DB) | validate_price_tab + validate_main_daily logs |
| 9 (rollback) | **PASS again live** — the first recovery attempt (electricalsone-de postage guard) restored the dashboard automatically before the fix | `logs/run_log.jsonl` |
| 10 (no production change beyond scope) | **PASS** — files modified during the run = exactly the pipeline outputs + dated evidence + the two fixed scripts + Mini-AIOS docs; scheduler, stored DATABASE_URL, pricing rules, DB records untouched (all DB sessions `readonly=True`) | file-time sweep, this session |

All 5 implementation-phase exit tests listed above: **PASS**.

## Addendum: listing 164525233292 variation-SKU check (2026-10-09, later)

**NO BUG — dashboard correct, nothing modified.** All 5 variation SKUs with Oct Completed orders are in
the payload (ID has 55 SKU rows incl. 3 "Oct order" rows); per-SKU and listing totals equal the live OMS
exactly (6 orders / 6 units / £67.54, Oct 2–7, all within the Oct-8 cutoff); the "only 1" impression came
from a 5–8 Oct date-range selection (only LSFT220RR's Oct-7 order falls inside). OMS join verified:
`order_item_info.order_id → orders.id`. Full evidence: `../03_EVIDENCE/2026-10-09_listing_164525233292_variation_check.md`.
