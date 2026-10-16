# Discovery: October 8 data gap + BLOS screen parser fix (2026-10-09)

Working project: `C:\Users\LED 222\eBay_Final_Output_Sales`
Target dashboard: `04_HTML_Report\eBay_Final_Output_Sales_September_2026.html`

## 1. Database connection result

Connected **read-only** as instructed with the credentials from `Downloads\temp_user (1) 2.py`
(host `178.18.248.100`, port `5435`, db `order_management_copy`). No credentials were printed, logged
or written into any file; the sample CREATE TABLE / INSERT statements in that file were **not** executed.
This host was already known to the project: `06_Validation/abinaya_arudchelvi_sku_check.py` documents it as
"NEW = 178.18.248.100:5435 with the same credentials".

## 2. October 6–9 eBay order counts by status (queried 2026-10-09 ~10:3x IST)

| Date | Stalled host 149.28.134.54 ($DATABASE_URL, dashboard source) | Fresh host 178.18.248.100:5435 |
|---|---|---|
| Oct 6 | Completed 166, Refunded 2 | Completed 166, Refunded 2 |
| Oct 7 | **Completed 60**, New 131, Hold 4 (stale statuses) | **Completed 193**, Refunded 3 |
| Oct 8 | **1 order only** (New, 01:10) | **Completed 41**, New 111, Hold 20, Inprogress 2 |
| Oct 9 | — | New 4 |
| max order_date (any status) | 2026-10-08 01:10:07 | 2026-10-09 01:01:02 |
| max Completed order_date | 2026-10-07 12:35:03 | 2026-10-08 12:41:42 |

Cross-check (ledsone warehouse `order_management.orders`, live OMS): Oct 8 = 178 eBay orders
(43 Completed / 113 Inprogress / 21 Hold / 1 Refunded) — agrees with the fresh host, not the stalled one.

## 3. Root cause of missing October 8 data

The dashboard and its extraction pipeline are **working correctly**. The replica the pipeline reads
(`$DATABASE_URL` → 149.28.134.54) **stopped syncing at 2026-10-08 01:10** — it holds a single Oct 8 order
and stale Oct 7 statuses. The dashboard's Date To = latest *Completed* order in its source, hence 07/10.
Oct 8 Completed orders exist on the fresh host, so a one-time refresh against it recovers Oct 8 without
inventing or copying any records. **Blocker to raise with the DB owner: the 149.28.134.54 replica sync.**

## 4. extract_prices parser fix (BLOS screen change of 2026-10-08)

* Failure: the scheduled runs of 10-08/10-09 aborted with
  `BLOS screen ledsonede: unparseable RECOMMENDED PRICE [('PHSF1AGTGB', '€15.49\ndb:€17.09'), …]`.
* Cause: BLOS now renders **two lines** in a price cell when its live recalculation differs from the
  stored price. The old parser (`MONEY` regex on the whole cell) cannot match two lines and the extractor
  stops by design.
* Verified semantics (raw evidence `05_Evidence/price_sources/2026-10-09/blos_ebay_ledsonede.json.gz`):
  the **`db:` line is the stored recommended price and equals the API `recommended_price`**
  (PHSF1AGTGB screen `€15.49 / db:€17.09`, API `17.09`). The dashboard's defined source is the stored
  price, and the extractor's screen==API guard stays meaningful only with the `db:` value.
* Fix: new `money_cell()` in `03_SQL/extract_prices.py` — single-line cells unchanged; a two-line cell
  `<money>\ndb:<money>` returns the `db:` value; `—`/blank → None (blank, never 0); anything else returns
  False and the extractor aborts loudly (a bad cell can never silently become 0 or a wrong price).
  `06_Validation/validate_price_tab.py` (`raw_sources`) re-parses the saved screen evidence with the same
  function, so validation and extraction can never disagree.

### 4b. Amendment (first recovery run, 2026-10-09 ~12:0x IST)

The first run with the parser fix got further and proved the data path (extract_daily reached
**1 Sep → 2026-10-08, 38 days** from the fresh host), then stopped on the NEXT guard:
`BLOS electricalsone-de: postage status from screen columns disagrees with API carrier_incl_in_price`.
Cause: on a two-line cell the screen shows only its LIVE calculation pass (e.g. rec `€6.49\ndb:€7.49`,
exc `€6.49`); comparing the STORED price (db:/API) against the live exc fabricates "Included", and the
stored pair is simply not on the screen (PHSF1AGTGB: stored 14.09 carrier-included per API, live pass
7.59 without). Final rule, in both extractor and validator: single-line rows keep the screen restatement
+ guard unchanged; **two-line rows take the API `carrier_incl_in_price` as the stored price's postage
status and are excluded from the screen guard**. Offline replay of both guards over all 5 channels'
saved 2026-10-09 evidence (1,808 rows each, 17 two-line rows on each DE channel): **ALL PASS**.
run_refresh's rollback worked as designed on the failed run (dashboard restored automatically).

## 5. Regression tests

`06_Validation/test_money_cell.py` — **18/18 PASS** (run 2026-10-09): old single-line formats
(`£12.49`, `€15.49`, `1,234.56`, `0.99`, `—`, `-`, blank), junk (`abc`, trailing text), new two-line
format (`€15.49\ndb:€17.09` → `17.09`, with thousands separators and `db: ` spacing variants), and all
malformed multi-line shapes → loud failure (lone `db:` line, missing `db:` prefix, non-money lines,
three lines).

## 6. eBay Price rule (decided by the owner, 2026-10-09)

The PVC price sheet (`1yA8piHdGj-dvRzYu4WIXrdyExyyaha_ZxCbxLVC06OM`, tabs abinaya/arudchelvi) is
**Ledsone UK pricing**: on channel `ledsone`, the sheet's `finalize rec price` (exact, half-up 2 dp —
no x.x9 rounding) is the eBay Price for every SKU the sheet prices, even where BLOS has its own price;
ledsone SKUs not in the sheet show BLOS. **Every other account/channel shows the BLOS
`listing-channel-price` Recommended Price only.**
Consequence for the known test SKU PCCO25WH5PK: `168627398834` (Ledsone UK) = **£1.81** (sheet);
`267762469285` (Electricalsone UK) = **£1.59** (BLOS electricalsone, confirmed in the 2026-10-09 API
evidence). The earlier task note "£1.81 for both IDs" was superseded by this owner decision; displaying
1.81 on electricalsone would require a new rule change (not implemented).

## 7. Backups taken before changes

* `07_Archive\pre_sheet_authoritative_2026-10-09\` — HTML + build.py + template + extract_sheet_prices.py
  + validate_price_tab.py + ebay_price_sheet_fill.json (before the price-rule change).
* `07_Archive\pre_oct8_recovery_2026-10-09\` — extract_prices.py + validate_price_tab.py + current HTML
  (before the parser fix).
* `run_refresh.py` additionally backs up and auto-restores the dashboard + data files on any failed step.

## 8. One-time refresh plan (approved scope)

`scratchpad\run_refresh_newhost.py`: reads the credentials from `temp_user (1) 2.py` at runtime, sets
`DATABASE_URL` to the fresh host **in the child process environment only**, and runs the standard
`run_refresh.py` (full). No change to the stored user environment, the scheduler task
`EFOS_Daily_Final_Output_Sales_Refresh`, `.env` files, Git or the Hub. All DB sessions are opened
`readonly=True` (server-enforced). Not yet executed — the agent sandbox blocks it, so the owner runs it.

## 9. Pending decisions / blockers

1. **Replica sync** (149.28.134.54 stalled since Oct 8 01:10) — for the DB owner; until fixed, the 08:00
   scheduled run rebuilds from stale data (it will "succeed" with old numbers).
2. If the stall persists: approve pointing the stored `DATABASE_URL` at 178.18.248.100:5435 — NOT done.
3. Electricalsone/other accounts stay on BLOS prices (owner decision above) — revisit only if the
   business wants the sheet to cover other accounts.
4. Hub push of the refreshed dashboard — needs owner approval (not done in this task).
