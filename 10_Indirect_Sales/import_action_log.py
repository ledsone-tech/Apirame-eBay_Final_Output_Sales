"""Import the Step 9 action history from MCP query exports into data/action_log_raw.json.

Why this script exists: order_management_copy (which holds public.ppc_etl_automation_log) is NOT
reachable with psycopg2 from this machine. DATABASE_URL carries the public host 149.28.134.54:5435,
which is firewalled, and the local 127.0.0.1:5435 tunnel answers only inside the MCP server
process. extract_indirect.py therefore degrades gracefully and omits the action history; this
script supplies the same rows from a read-only MCP SELECT instead, so nothing is estimated.

The export is produced by running this SELECT through the authorized read-only MCP connection,
once per 500-row page (LIMIT/OFFSET), and saving each JSON response:

  SELECT json_agg(json_build_array(record_id, parent_id, child_id, action_type, old_value,
           new_value, status, action_datetime::date::text, perf_primary_window,
           round(perf_primary_spend::numeric,2), round(perf_primary_sales::numeric,2),
           perf_primary_orders) ORDER BY id)::text AS j
  FROM (SELECT * FROM public.ppc_etl_automation_log
         WHERE source = 1 AND sub_source_id IN (8,6) AND marketplace_id = 23
           AND record_type = 'ad' AND action_type IN ('ad_pause_logs','ad_active_logs')
           AND action_datetime::date BETWEEN DATE '<start>' AND DATE '<end>'
         ORDER BY id LIMIT 500 OFFSET <n>) t

Campaign-level budget actions carry no ASIN, so they are stored as counts only. Pass them with
--budget '<json>' where the JSON is the json_agg output of the same query with
record_type <> 'ad' grouped by action_type and status.

Usage:  python import_action_log.py <mcp_response.json> [...] [--budget '<json>']

SELECT only. Writes one file inside this module. Never writes to any database.
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "action_log_raw.json")

FIELDS = ["ad_id", "campaign_id", "ad_group_id", "action_type", "old_value", "new_value",
          "status", "action_date", "before_window", "before_spend", "before_sales",
          "before_orders"]


def rows_from(path):
    """Pull the json_agg payload out of one saved MCP response."""
    doc = json.load(open(path, encoding="utf-8"))
    data = doc.get("data") or {}
    stmts = data.get("statements")
    recs = stmts[0].get("rows") if stmts else data.get("rows")
    out = []
    for r in recs or []:
        blob = r.get("j")
        if blob:
            out.extend(json.loads(blob))
    return out


def main():
    args = sys.argv[1:]
    budget = []
    if "--budget" in args:
        i = args.index("--budget")
        budget = json.loads(args[i + 1]) or []
        del args[i:i + 2]
    if not args:
        raise SystemExit(__doc__)
    rows = []
    for p in args:
        got = rows_from(p)
        print(f"  {os.path.basename(p)}  {len(got):,} rows")
        rows.extend(got)

    # Page boundaries can overlap if a page is re-exported; key on the whole row.
    seen, uniq = set(), []
    for r in rows:
        k = tuple(r)
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    dropped = len(rows) - len(uniq)

    payload = {
        "source": "order_management_copy.public.ppc_etl_automation_log",
        "route": "read-only MCP SELECT (psycopg2 cannot reach order_management_copy from here)",
        "filter": "source=1, sub_source_id IN (8,6), marketplace_id=23, record_type='ad', "
                  "action_type IN ('ad_pause_logs','ad_active_logs')",
        "fields": FIELDS,
        "row_count": len(uniq),
        "duplicate_rows_dropped": dropped,
        "budget_counts": budget,
        "rows": uniq,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(payload, f, separators=(",", ":"))
    print(f"wrote {OUT}  {len(uniq):,} unique rows ({dropped} duplicate rows dropped)")


if __name__ == "__main__":
    main()
