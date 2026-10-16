-- =====================================================================
-- October 8 read-only query pack (REQ-EFOS-D01, 2026-10-09)
-- Target: order_management_copy (DATABASE_URL -> 149.28.134.54:5435)
-- SELECT only. Run in a read-only session:  SET default_transaction_read_only = on;
-- Table/column names are taken from the working production SQL in
-- 03_SQL/extract.py and 03_SQL/extract_daily.py - nothing invented.
-- The 5 eBay sub-sources are the production SS list from extract.py.
-- Executed 2026-10-09 (results in Mini-AIOS/03_EVIDENCE, Evidence E2).
-- =====================================================================

-- Q1. Latest COMPLETED eBay order date (drives the dashboard's Calendar "Date To")
SELECT MAX(order_date)::date AS latest_completed_order_date
FROM public.order_transaction
WHERE source_name = 'EBAY'
  AND order_status = 'Completed'
  AND ss_name IN ('so_926407','led_sone','electricalsone','huettenlampen','ledsonede')
  AND order_date < CURRENT_DATE + 1;          -- ignore future-dated rows (same guard as extract_daily.py)
-- Result 2026-10-09: 2026-10-07

-- Q2. Latest eBay order timestamp of ANY status = when the sync last ingested anything
SELECT MAX(order_date) AS latest_ingested_order_ts
FROM public.order_transaction
WHERE source_name = 'EBAY'
  AND ss_name IN ('so_926407','led_sone','electricalsone','huettenlampen','ledsonede')
  AND order_date < CURRENT_DATE + 1;
-- Result 2026-10-09: 2026-10-08 01:10:07  <- ingest stall marker

-- Q3. Oct 6-9 orders by day and status (distinct orders + line rows)
--     Healthy reference day Oct 6: ~131 Completed. A fat New/Hold tail on a past
--     day means the status-progression sync is stalled too.
SELECT order_date::date              AS order_day,
       order_status,
       COUNT(DISTINCT order_id)      AS distinct_orders,
       COUNT(*)                      AS line_rows,
       SUM(COALESCE(order_total,0))::numeric(14,2) AS order_total_sum
FROM public.order_transaction
WHERE source_name = 'EBAY'
  AND ss_name IN ('so_926407','led_sone','electricalsone','huettenlampen','ledsonede')
  AND order_date >= DATE '2026-10-06'
  AND order_date <  DATE '2026-10-10'
GROUP BY 1, 2
ORDER BY 1, 2;
-- Result 2026-10-09: 10-06 Completed 131 / Refunded 2; 10-07 Completed 47, Hold 4, New 109; 10-08 New 1 only.

-- Q4. Per-account view of the gap (which sub-sources stopped syncing)
SELECT ss_name,
       MAX(order_date)                                                        AS latest_any_status,
       MAX(order_date) FILTER (WHERE order_status = 'Completed')              AS latest_completed
FROM public.order_transaction
WHERE source_name = 'EBAY'
  AND ss_name IN ('so_926407','led_sone','electricalsone','huettenlampen','ledsonede')
  AND order_date < CURRENT_DATE + 1
GROUP BY 1
ORDER BY 1;

-- Q5. Latest eBay traffic date (traffic normally lags orders by ~1-3 days)
SELECT MAX(date)::date AS latest_traffic_date
FROM public.traffic_data
WHERE which_channel = 2   -- eBay
  AND sub_source_name IN ('so_926407','led_sone','electricalsone','huettenlampen','ledsonede')
  AND date < CURRENT_DATE + 1;
-- Result 2026-10-09: 2026-10-06

-- Q6. Recovery watch: rerun Q2 + Q3. Recovery = Q2 advances past 2026-10-08 01:10
--     AND Oct 7/8 "New" counts drain into "Completed".
