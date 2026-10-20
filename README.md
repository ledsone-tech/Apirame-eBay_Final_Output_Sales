# eBay Final Output Sales

A Python data pipeline that rebuilds the **eBay Final Output Sales** dashboard from the
warehouse every morning, validates it against independently written SQL, and only then
delivers it to the PH Dashboard and to Vercel production.

The output is a single self-contained HTML file: all data is injected into a template at
build time, so the page opens straight from the file system with no backend, no fetch and
no credentials in it.

```
                 order_management_copy  ─┐
                 ledsone (warehouse)    ─┤
                 BOS / BLOS price feeds ─┘
                            │  read-only SELECTs + HTTP GETs
                            ▼
            03_SQL/extract*.py ──► 04_HTML_Report/data/*.json
                            │
                            ▼
            04_HTML_Report/build.py  (template + dataset ──► one HTML file)
                            │
                            ▼
            06_Validation/validate*.py   (reconcile, then drive the real page
                            │             in headless Chromium)
                            ▼  all green
            09_Publish/publish_ph_task.py  ──► tech_team_outputs.ph_task
            08_Vercel_Deploy/publish.py    ──► Vercel production
```

If any step fails, the previous dashboard and its data files are **restored** from a
backup taken at the start of the run, so a failed run never leaves an unvalidated
dashboard in place.

---

## Repository layout

| Path | What it is |
|---|---|
| `run_refresh.py` | The orchestrator. Runs every step in order, guards the outputs, logs the run, then delivers. |
| `run_refresh_oct8_recovery.py` | One-off recovery runner kept for reference (8 Oct data gap). |
| `01_Requirements/` | The owner's workbook and CSV — the business rules the report is measured against. |
| `03_SQL/` | Extractors. Read-only SELECTs plus the BOS/BLOS price pulls. Write `04_HTML_Report/data/`. |
| `04_HTML_Report/` | `template/report_template.html` (the dashboard source: HTML, CSS, JS), `build.py`, `rules.py`. |
| `05_Evidence/` | Reconciliation dumps, data-quality profiles, PH mapping exports — evidence of what each run saw. |
| `06_Validation/` | Independent checks. `validate_data.py` re-derives the totals with different SQL; the `validate_*html/ph/price_tab/main_daily` scripts drive the built page in headless Chromium. |
| `07_Archive/` | Dated dashboard snapshots (untracked, ~217 MB on disk). |
| `08_Vercel_Deploy/` | Static publisher. Copies the built HTML to `public/index.html` and deploys to Vercel production. |
| `09_Publish/` | `publish_ph_task.py` — refreshes the EFOS rows in `tech_team_outputs.ph_task` in a single transaction. |
| `10_Indirect_Sales/` | Standalone Sponsored Products indirect-sales dashboard (25% ACoS cap workflow). Own README, own extract/build/validate scripts, own template. Additive — it does not touch the pipeline above. |
| `11_Indirect_Sales_App/` | Vercel static mirror of that dashboard. |
| `Mini-AIOS/` | Requirements, discovery, evidence, validation checklist, handover and closure paperwork. |
| `logs/` | `run_log.jsonl` (one line per run) and `scheduled_task.xml` (the Windows Task Scheduler definition — this one is tracked, it is configuration). |

---

## Setup

Python 3.13 (3.11+ works). From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m playwright install chromium
```

`playwright install chromium` is required — the validators and the BOS price screen drive a
real headless browser, not a parser.

### Environment

Nothing in this repository contains a credential. Every secret is read from the environment
at runtime and is never printed or written to disk.

| Variable | Used by | Purpose |
|---|---|---|
| `DATABASE_URL` | `03_SQL/`, `06_Validation/`, `09_Publish/` | `order_management_copy` — orders, traffic, listing SKUs, `ph_segment`. Read-only. |
| `NEW_DATABASE_URL` | `run_refresh.py` | Overrides the resolved `order_management_copy` DSN. The host moved; `run_refresh.py` otherwise resolves the live DSN from a credential file kept **outside** this tree. |
| `WLP_SOURCE_DB_URL` | `03_SQL/extract.py`, `10_Indirect_Sales/` | `ledsone` warehouse (read-only `tech_user`) — eBay ads, Amazon campaign performance, business reports. |
| `BLOS_USERNAME` / `BLOS_PASSWORD` | `03_SQL/extract_prices.py` | BLOS login for the recommended-price feed. Falls back to an existing `.env` outside this tree (`BLOS_ENV_FILE` overrides the path). |

Put them in a local `.env` / `.env.local` or in your user environment. `.env*` is gitignored
at every level in this repository.

---

## Running it

```powershell
# Full daily refresh: PH map, sales/traffic/ads, day-level detail, prices,
# build, every validation, then deliver to ph_task and Vercel.
python run_refresh.py

# New price snapshot + rebuild + validations only. No sales re-extract.
python run_refresh.py --prices-only
```

Each step must exit 0 before the next one starts. Every run appends one JSON line to
`logs/run_log.jsonl` with status `OK`, `FAILED` or `PUBLISH_FAILED`. `run_refresh.py` never
commits to Git.

A `PUBLISH_FAILED` run is **not** a bad dashboard — the HTML passed every validation and is
kept; only delivery failed. Both publishers are idempotent, so the next run retries.

### Scheduled

Daily at **08:00** by the Windows task `EFOS_Daily_Final_Output_Sales_Refresh`
(`logs/scheduled_task.xml`). Delivery targets: `tech_team_outputs.ph_task` rows **2226-2228**
(one per `ph_priors` recipient) and Vercel production.

### Individual steps

```powershell
cd 03_SQL        ; python extract_ph.py ; python extract.py ; python extract_daily.py
cd 03_SQL        ; python extract_prices.py ; python extract_listing_prices.py
cd 04_HTML_Report; python build.py
cd 06_Validation ; python validate_data.py ; python validate_html.py ; python validate_ph.py
cd 06_Validation ; python validate_price_tab.py ; python validate_main_daily.py
cd 09_Publish    ; python publish_ph_task.py
cd 08_Vercel_Deploy; python publish.py            # --stage to copy without deploying
```

Scripts resolve their own paths, but they expect to be run from their own folder.

### Indirect Sales (10_Indirect_Sales)

A separate dashboard with its own run order — see `10_Indirect_Sales/README.md` for the
scope decisions, the data mapping and the one open blocker (the Sponsored Products
*Purchased Product* report is not in either database, so the direct/indirect split is
computed from uploaded exports rather than estimated).

```powershell
cd 10_Indirect_Sales
python extract_indirect.py     # read-only SELECTs      -> data/indirect_dataset.json
python read_reports.py         # uploaded Amazon exports -> data/reports.json
python db_units.py             # business-report units   -> data/db_units.json
python build_indirect.py       # template + data         -> indirect-sales-analysis.html
python validate_indirect.py    # SQL reconciliation + page structure
python test_incoming.py ; python test_incoming_ui.py ; python test_upload_period.py
```

---

## Safety properties

These are deliberate and tested, not conventions:

- **Read-only on every source.** The extractors and validators issue `SELECT` only. Nothing in
  `03_SQL/`, `06_Validation/` or `10_Indirect_Sales/` writes to any database.
- **`publish_ph_task.py` is `UPDATE`-only.** It never `INSERT`s, `DELETE`s, `DROP`s or
  `TRUNCATE`s. Rows are found by `project_code = 'EFOS'`; if the expected number is not there
  the run aborts loudly rather than creating anything. Every row *not* carrying that
  `project_code` is fingerprinted before and after, and if one moves the whole transaction
  rolls back. The row-count guard is scoped to the project code, because `ph_task` is written
  by other projects continuously.
- **The build is reversible.** Guarded outputs are backed up before the run and restored on
  any failure.
- **Validation is independent.** `validate_data.py` re-derives the totals with separately
  written SQL straight off the fact tables rather than re-reading the dataset it is checking.
- **No credentials reach the artefact.** `validate_indirect.py` asserts the built page
  contains no DSN, password or variable name.

---

## What is not in Git

Generated and bulky artefacts are excluded (`.gitignore`) because the pipeline is the source
of truth and can reproduce every one of them:

- the built dashboards (14 MB + 9.8 MB, rebuilt daily) and their data payloads (29 MB);
- `07_Archive/` dated snapshots (~217 MB) and the raw PH/price pulls (~78 MB);
- validator report output and screenshots;
- run logs (`logs/scheduled_task.xml` is tracked — it is configuration);
- `.env*`, `.vercel/`, `__pycache__/`.

What is tracked is the source: the Python, the HTML templates, the SQL, the requirements
workbook, the evidence notes and the paperwork.

---

## Deployment

| Target | Where |
|---|---|
| PH Dashboard | `tech_team_outputs.ph_task` rows 2226-2228 |
| Vercel (public, static) | `ebay-final-output-sales.vercel.app` |

Only `public/index.html` and `vercel.json` are uploaded (`.vercelignore`); `index.html` is a
byte-for-byte copy of the validated report. The deploy runs from a temporary copy outside the
Git working tree.
