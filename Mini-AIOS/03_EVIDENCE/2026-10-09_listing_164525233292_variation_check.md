# Evidence: multi-variation listing 164525233292 — dashboard vs live OMS (2026-10-09)

**Verdict: NO BUG. The dashboard is correct; no file was modified for this investigation.**

## 1. Join verification (live OMS, read-only)

`order_management.order_item_info.order_id` references **`orders.id`** (surrogate key), not `orders.order_id`:
for item_id 164525233292, `o.id = i.order_id` joins 1,869 rows; `o.order_id::text = i.order_id::text` matches
only 172 (coincidental numeric overlap). All queries below use `o.id = i.order_id`.

## 2. Live OMS, October 2026, status = Completed, by variation SKU

```sql
SELECT i.item_sku, COUNT(DISTINCT o.order_id) orders, SUM(i.item_quantity::numeric) units,
       ROUND(SUM(i.item_price::numeric*i.item_quantity::numeric),2) sales,
       MIN(o.order_date)::date f, MAX(o.order_date)::date l
FROM order_management.order_item_info i
JOIN order_management.orders o ON o.id = i.order_id
WHERE i.item_id='164525233292' AND o.status='Completed'
  AND o.order_date >= '2026-10-01' AND o.order_date < '2026-11-01'
GROUP BY 1;
```

| SKU | Orders | Units | Sales | Date |
|---|--:|--:|--:|---|
| LSCY210BG+RPR44WH | 2 | 2 | 19.98 | Oct 3 + Oct 4 |
| LSCY290RE+RPR44WH | 1 | 1 | 10.99 | Oct 3 |
| LSDO210GY+RPR44WH | 1 | 1 | 10.99 | Oct 3 |
| LSDO300WH+RPR44WH | 1 | 1 | 14.59 | Oct 2 |
| LSFT220RR+RPR44WH | 1 | 1 | 10.99 | Oct 7 |
| **Total** | **6** | **6** | **67.54** | Oct 2–7 |

Matches the task's OMS reference exactly. All six orders fall on Oct 2–7, i.e. **inside** the dashboard's
data cutoff (Date To = 2026-10-08, build of 2026-10-09 10:30 from the fresh host).

## 3. What the dashboard payload holds for this eBay ID (not "one row")

The ID has **55 SKU rows** on the Price & SKU tab: 52 variation SKUs with Sep-window orders + 3 "Oct order"
rows (LSCY290BM, **LSCY290RE**, LSDO210BM — SKUs whose only Completed orders fall on October days).
Day-level data (day index 31 = 1 Oct): LSCY210BG days 33+34, LSCY290RE day 33, LSDO210GY day 33,
LSDO300WH day 32, LSFT220RR day 37 — all five reference SKUs present with exactly the OMS orders.
Main-table day data for the ID, 1–8 Oct 2026: **£67.54 / 6 orders** (LY same days 2025: £226.79 / 14).
No sibling-variation filtering exists anywhere in extract/build (grain = eBay ID × SKU, all SKUs kept).

## 4. Root cause of the "only 1" impression

"SKU with Sales" is the **distinct-order count for the selected sales date range**, per SKU row.
LSFT220RR+RPR44WH genuinely has exactly **1** TY order (Oct 7) — correct, as the task itself states.
With the Price-tab calendar at **5–8 October**, the other four SKUs' orders (Oct 2–4) fall outside the
range, so their rows correctly show 0 for that selection (and a SKU search for "LSFT220RR" hides the
sibling rows entirely). Over any range covering 1–8 Oct, all five SKUs show their orders and the listing
totals £67.54 / 6. The difference is **date-range selection, not missing data**.

## 5. Validation

- PASS: all 5 variation SKUs present in extracted data and payload (§3).
- PASS: per-SKU orders/units/sales == live OMS (§2 vs §3).
- PASS: listing-level 1–8 Oct total £67.54 / 6 orders, no double counting (main-table day data).
- PASS: all 6 orders Completed and within the cutoff.
- PASS: no row merges LSFT220RR with sibling SKUs; one row per eBay ID × SKU preserved.
- PH / category / date / Excel behaviour: unchanged — nothing was modified; the 2026-10-09 refresh run's
  validators (22/22, 43/43, 53/53, 23/23) already covered these on this exact build.

**Files modified: none. Remaining issues: none for this listing.** (The separate open blocker B1 —
stalled replica 149.28.134.54 — still applies to tomorrow's scheduled run; see 07_HANDOVER.)
