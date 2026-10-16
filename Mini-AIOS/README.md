# Mini-AIOS Workbench — eBay Final Output Sales (EFOS)

**Purpose:** Governance workbench for REQ-EFOS-D01 (2026-10-09): investigate the missing October 8 eBay sales data, the `extract_prices.py` BLOS `db:€…` parser failure, and document the finalized recommended price source — read-only discovery and documentation only. The production fix is a separate, GPT-reviewed step.
**Requirement ID:** REQ-EFOS-D01
**Owner/Reviewer:** Owner = execution worker (Claude). Reviewer = GPT planner — Pending confirmation.
**Status:** DISCOVERY COMPLETE — awaiting GPT review before implementation.

## What this folder is (and is not)

This `Mini-AIOS/` folder holds **governance documents only** (requirement, discovery, evidence, validation, skill, capability, handover, closure, read-only SQL pack, source mapping). It contains **no code and no data**. The production pipeline, its data and its canonical evidence live in the parent project folders and are **not duplicated here** — documents here reference them by path.

> Note: `C:\Users\LED 222\eBay_Final_Output_Sales_September_2026` is a separate, older Mini-AIOS *copy* of this project (docs + file copies, last refreshed before 2026-10-07). It is NOT this workbench and was deliberately not modified.

## Folder map — Mini-AIOS ↔ existing canonical project assets

| Mini-AIOS folder | Contents here | Canonical / equivalent project asset (source of truth) |
|---|---|---|
| 00_REQUIREMENTS | Today's requirement REQ-EFOS-D01 | `01_Requirements/Ebay.xlsx` (original workbook requirement) |
| 01_DISCOVERY | Asset + source discovery for today | `05_Evidence/README.md` §1–§3 (original discovery, 2026-10-01) |
| 02_PROMPTS | The GPT task prompt + approved scope | — (new; no equivalent existed) |
| 03_EVIDENCE | Today's DB + parser evidence | `05_Evidence/` (canonical evidence store), `logs/` (run logs) |
| 04_VALIDATION | Today's validation checklist | `06_Validation/` (canonical validators + `reports/`) |
| 05_SKILLS | Investigation skill (DRAFT) | — (new) |
| 06_CAPABILITY | Capability record | — (new) |
| 07_HANDOVER | Handover note | — (new) |
| 08_CLOSURE | Daily summary (status OPEN) | — (new) |
| 09_SQL | Read-only Oct 7–9 query pack | `03_SQL/` (production extract scripts — never run from here) |
| 10_SOURCE_MAPPING | Sales + BLOS source mapping | `05_Evidence/README.md` §3, `04_HTML_Report/rules.py` |

## Reading order

1. `00_REQUIREMENTS/2026-10-09_REQ-EFOS-D01.md` — what was asked.
2. `01_DISCOVERY/2026-10-09_source_and_asset_discovery.md` — what exists.
3. `03_EVIDENCE/2026-10-09_database_and_parser_evidence.md` — what was found (the core findings).
4. `04_VALIDATION/2026-10-09_validation_checklist.md` — what passed / failed / was not run.
5. `07_HANDOVER/2026-10-09_handover.md` — where to pick up.

## Safety posture of this workbench

- Created with read-only discovery only: SELECT queries (session set `readonly=True`), file reads, and one offline unit-test run (`06_Validation/test_money_cell.py`, no network, no data writes).
- No production file was modified, moved or deleted. No DB record changed. No publish, no commit, no scheduled task touched.
- No credentials appear in any file here (see `03_EVIDENCE` — credential file inspected, settings summarized without secrets).

## Known limitations

- This workbench documents the state as of 2026-10-09; the parent project changes daily (08:00 scheduled refresh).
- Git: the project is NOT a git repository (verified 2026-10-09), so no hashes are available; closure records this.

**Next action:** GPT review of `03_EVIDENCE` + `04_VALIDATION`, then authorize the implementation step (live `extract_prices.py` rerun / refresh once the source DB sync resumes).
