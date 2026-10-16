# SKILL (DRAFT): EFOS parser and data-gap investigation

**Purpose:** Repeatable method for diagnosing "missing day" and "price extract failed" incidents on the EFOS dashboard without touching production.
**Requirement ID:** REQ-EFOS-D01
**Business question:** How does anyone re-run today's investigation safely next time a day goes missing or the 08:00 refresh fails?
**Owner/Reviewer:** Owner = execution worker (Claude). Reviewer = GPT — Pending confirmation.
**Status:** **DRAFT** — method executed successfully once (2026-10-09); not yet validated across a second incident.

## Required inputs

- Read access to the project folder `C:\Users\LED 222\eBay_Final_Output_Sales`.
- `DATABASE_URL` env var (order_management_copy) — read-only use only; never echo it.
- Python 3.13 with psycopg2 (already used by the pipeline).

## Method (safe execution rules inline)

1. **Logs first, DB second.** Read `logs/run_log.jsonl` (one JSON line per refresh: status, failed_step, per-step exits) and `logs/scheduled_run_output.txt` (tracebacks). This alone distinguishes "refresh never ran", "refresh failed at step X", and "refresh succeeded but data is absent at source".
2. **Remember the restore behaviour:** `run_refresh.py` restores the previous dashboard on ANY failure — a stale dashboard usually means a failed step, not a build bug.
3. **Source check (read-only):** run `Mini-AIOS/09_SQL/october_8_readonly_query_pack.sql` (adjust dates) via a psycopg2 session opened with `readonly=True`. Compare: latest Completed order date, per-day status mix vs. a known-good day, latest traffic date. A fat "New/Hold" tail with few Completed = status-progression stall; near-zero rows for a day = ingest stall. Both are upstream (OMS sync), not fixable here.
4. **Parser check (offline):** `python 06_Validation/test_money_cell.py` (18 cases, no network). For a new unparseable format, take the exact failing tuples from the error message (it prints up to 5), add them as test cases FIRST, then amend `money_cell()` — it must keep returning False for anything not positively understood (never guess, never 0).
5. **Cross-checks you get for free:** `extract_prices.py` enforces screen==API per SKU and SKU-set equality per channel, so a parser change cannot silently corrupt prices.
6. **Evidence capture:** record query outputs and test results in `Mini-AIOS/03_EVIDENCE/` with VERIFIED / NOT RUN labels; raw price captures land in `05_Evidence/price_sources/<date>/` automatically on live runs.

## Evidence collection process

Every claim gets one of: VERIFIED (command run today, output recorded), NOT RUN, NOT VERIFIED, PENDING. Live-run claims require the snapshot file to exist (`04_HTML_Report/data/price_snapshots/<date>.json`).

## Limitations

- Cannot see or fix the upstream OMS→order_management_copy sync; findings stop at "stalled at source, timestamp T".
- Unit tests prove the parser function, not the Playwright scrape (selector drift, DNS flaps `getaddrinfo failed` are separate failure modes).
- DNS failures (10-08 extract_ph, intermittent BLOS API) look like code failures in logs; check the traceback for `getaddrinfo` before touching code.

## Validation requirements (to leave DRAFT)

Used end-to-end on a second incident by someone other than today's author, with the checklist in `../04_VALIDATION` re-filled, and the implementation phase confirming the diagnosis was correct.

## Reuse steps

Copy this file's Method section into the next incident's discovery doc; update dates/SQL; keep the Reuse → Extend → Merge → Create New order for any new artefacts.

**Known limitations:** single-incident experience; see above.
**Next action:** apply during the REQ-EFOS-D01 implementation phase and record whether the diagnosis held.
