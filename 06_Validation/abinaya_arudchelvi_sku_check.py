"""Read-only: Abinayaa / Arudchelvi  PH -> eBay ID -> SKU -> BLOS (blos.listing_channel_price_v1), OLD vs NEW server.

PH ownership: 04_HTML_Report/data/ph_map.json (approved mapping; Google Sheet "Master Sheet Ebay 4th Cycle" = source of truth,
cross-checked with ledsone staff.ph_categories / ph_category_products; validated against the live Sheet 2026-10-08).
eBay ID -> SKU: public.listing_data (which_channel=2, wrong_sku=0, non-blank sku) + public.order_transaction SKUs of eBay orders
since 2025-09-01 (any status), both on order_management_copy of each server.
Servers: OLD = DATABASE_URL (149.28.134.54:5435); NEW = 178.18.248.100:5435 with the same credentials, or NEW_DATABASE_URL.
Every session is read-only. Writes evidence to 06_Validation/reports/abinaya_arudchelvi_*_<date>.*
"""
import csv, datetime, json, os, pathlib
from collections import defaultdict
from urllib.parse import urlparse
import psycopg2

B = pathlib.Path(__file__).resolve().parent.parent
REP = B / "06_Validation" / "reports"
DAY = "2026-10-08"
PHS = ("Abinayaa", "Arudchelvi")
SS = ("so_926407", "led_sone", "electricalsone", "huettenlampen", "ledsonede")
# BLOS eBay channel by seller account x marketplace (same rule as the dashboard Price & SKU tab, build.CHANNEL)
CHANNEL = {("led_sone", "UK"): "ledsone", ("electricalsone", "UK"): "electricalsone", ("so_926407", "UK"): "sunsone",
           ("huettenlampen", "Germany"): "huettenlampen", ("ledsonede", "Germany"): "ledsonede", ("electricalsone", "Germany"): "electricalsone-de"}


def connect(which):
    u = urlparse(os.environ["DATABASE_URL"])
    if which == "OLD":
        kw = dict(host=u.hostname, port=u.port, dbname=u.path.lstrip("/"), user=u.username, password=u.password)
    elif os.environ.get("NEW_DATABASE_URL"):
        n = urlparse(os.environ["NEW_DATABASE_URL"]); kw = dict(host=n.hostname, port=n.port, dbname=n.path.lstrip("/"), user=n.username, password=n.password)
    else:
        kw = dict(host="178.18.248.100", port=5435, dbname="order_management_copy", user=u.username, password=u.password)
    try:
        c = psycopg2.connect(connect_timeout=15, **kw); c.set_session(readonly=True, autocommit=True)
        cur = c.cursor(); cur.execute("select current_database(), now()"); db, now = cur.fetchone()
        return c, {"host": kw["host"], "port": kw["port"], "db": db, "connected": True, "server_now": str(now)}
    except Exception as e:
        return None, {"host": kw["host"], "port": kw["port"], "db": kw["dbname"], "connected": False, "error": str(e).strip().splitlines()[-1][:300]}


def server_data(c, ids):
    cur = c.cursor()
    cur.execute("""SELECT ref_id, sku, sub_source_name, market_place, is_ended, is_deleted, updated_at FROM public.listing_data
                   WHERE which_channel=2 AND wrong_sku=0 AND sub_source_name IN %s AND ref_id = ANY(%s)""", (SS, ids))
    lst = cur.fetchall()
    cur.execute("""SELECT item_id, sku, ss_name, market_place, COUNT(DISTINCT order_id), MAX(order_date) FROM public.order_transaction
                   WHERE source_name='EBAY' AND ss_name IN %s AND item_id = ANY(%s) AND order_date >= '2025-09-01' GROUP BY 1,2,3,4""", (SS, ids))
    ords = cur.fetchall()
    cur.execute("""SELECT sku, channel, recommended_price::text, updated_at, site, currency, status FROM blos.listing_channel_price_v1 WHERE platform='ebay'""")
    blos = defaultdict(dict)
    for sku, ch, rp, upd, site, curr, st in cur.fetchall():
        blos[sku][ch] = {"recommended_price": rp, "updated_at": str(upd) if upd else None, "site": site, "currency": curr, "status": st}
    cur.execute("SELECT MAX(updated_at) FROM blos.listing_channel_price_v1 WHERE platform='ebay'"); bmax = str(cur.fetchone()[0])
    return lst, ords, blos, bmax


def main():
    pm = json.load(open(B / "04_HTML_Report/data/ph_map.json", encoding="utf-8"))
    owners = {i: v for i, v in pm["map"].items() if any(p in v for p in PHS)}
    ids = sorted(owners)
    per_ph_meta = {x["ph"]: x for x in pm["meta"]["per_ph"] if x["ph"] in PHS}
    old, oinfo = connect("OLD"); new, ninfo = connect("NEW")
    print("OLD:", oinfo); print("NEW:", ninfo)
    if old is None:
        raise SystemExit("OLD server not reachable")
    o_lst, o_ord, o_blos, o_bmax = server_data(old, ids); old.close()
    n = server_data(new, ids) if new else None
    if new: new.close()
    # eBay ID -> SKU (OLD server = the mapping source while NEW is unreachable; NEW listing SKUs compared when available)
    rows = {}
    def add(src_rows, kind, server):
        for r in src_rows:
            i, sku, ss, mp = r[0], r[1], r[2], r[3]
            k = (i, sku if sku is not None else "", ss, mp)
            e = rows.setdefault(k, {"sources": set(), "servers": set(), "ended": None, "orders": 0})
            e["sources"].add(kind); e["servers"].add(server)
            if kind == "listing_data": e["ended"] = bool(r[4])
            else: e["orders"] = max(e["orders"], r[4])
    add(o_lst, "listing_data", "OLD"); add(o_ord, "order_transaction", "OLD")
    if n:
        add(n[0], "listing_data", "NEW"); add(n[1], "order_transaction", "NEW")
    out = []
    for (i, sku, ss, mp), e in sorted(rows.items()):
        phs = [p for p in owners[i] if p in PHS]
        ch = CHANNEL.get((ss, mp))
        s = sku.strip()
        ob = o_blos.get(s, {}); nb = n[2].get(s, {}) if n else {}
        def st(b):
            if not b: return "C: no SKU row"
            x = b.get(ch) if ch else None
            if x is None: return "row only in other eBay channel(s): " + ",".join(sorted(b))
            return "A: row + price" if x["recommended_price"] not in (None, "") else "B: row, blank price"
        oc = ob.get(ch, {}) if ch else {}; nc = nb.get(ch, {}) if ch else {}
        out.append({"ph": " + ".join(phs), "multi_ph": "MULTI-PH" if len(owners[i]) > 1 else "", "ebay_id": i, "sku": sku,
                    "account": ss, "marketplace": mp, "sku_source": "+".join(sorted(e["sources"])), "listing_ended": e["ended"],
                    "orders_since_2025_09": e["orders"], "blos_channel": ch or "no BLOS channel for this account x marketplace",
                    "ide": "IDE" if "IDE" in sku.upper() else "", "invalid_sku": "BLANK/INVALID" if not s or s != sku or " " in s else "",
                    "old_blos_status": st(ob), "old_recommended_price": oc.get("recommended_price"), "old_updated_at": oc.get("updated_at"),
                    "old_any_ebay_channel": ",".join(sorted(ob)),
                    "new_blos_status": st(nb) if n else "NOT VERIFIED - NEW server not accessible",
                    "new_recommended_price": nc.get("recommended_price") if n else None, "new_updated_at": nc.get("updated_at") if n else None,
                    "new_any_ebay_channel": ",".join(sorted(nb)) if n else None})
    # counts
    def counts(rs, ph_ids):
        skus = {r["sku"] for r in rs if r["sku"].strip()}
        a = {r["sku"] for r in rs if r["old_blos_status"].startswith("A")}
        b = {r["sku"] for r in rs if r["old_blos_status"].startswith("B")}
        c_ = {r["sku"] for r in rs if r["sku"].strip() and not r["old_blos_status"].startswith(("A", "B"))}
        return {"official_ebay_ids": len(ph_ids), "ebay_ids_with_sku": len({r["ebay_id"] for r in rs if r["sku"].strip()}),
                "unique_skus": len(skus), "OLD_blos_row_in_channel": len(a | b), "OLD_blos_missing_in_channel": len(c_ - a - b),
                "OLD_price_populated": len(a), "OLD_price_blank": len(b - a), "ide_skus": len({r["sku"] for r in rs if r["ide"]}),
                "blank_invalid_skus": len({r["sku"] for r in rs if r["invalid_sku"]}),
                "NEW": "NOT VERIFIED - server not accessible" if not n else "see rows"}
    summ = {}
    for p in PHS:
        pid = [i for i in ids if p in owners[i]]
        summ[p] = counts([r for r in out if p in r["ph"].split(" + ")], pid)
    allskus = defaultdict(lambda: {"ebay_ids": set(), "phs": set()})
    for r in out:
        if r["sku"].strip():
            allskus[r["sku"]]["ebay_ids"].add(r["ebay_id"]); allskus[r["sku"]]["phs"].update(r["ph"].split(" + "))
    summ["Combined"] = {"unique_skus": len(allskus), "skus_on_multiple_ebay_ids": sum(1 for v in allskus.values() if len(v["ebay_ids"]) > 1),
                        "skus_in_both_phs": sum(1 for v in allskus.values() if len(v["phs"]) > 1),
                        "ide_skus": sum(1 for s in allskus if "IDE" in s.upper()),
                        "OLD_only": None if not n else 0, "NEW_only": None if not n else 0, "both": None if not n else 0,
                        "NEW": "NOT VERIFIED - server not accessible" if not n else "see rows"}
    meta = {"generated": datetime.datetime.now().isoformat(timespec="seconds"), "read_only": True, "ph_source": {
        "file": "04_HTML_Report/data/ph_map.json", "generated_at": pm["meta"]["generated_at"], "sheet": pm["meta"]["sheet"]["tab"],
        "sheet_id": pm["meta"]["sheet"]["id"], "db_cross_check": pm["meta"]["db"]["source"], "per_ph": per_ph_meta},
        "servers": {"OLD": oinfo, "NEW": ninfo}, "old_blos_ebay_max_updated_at": o_bmax, "new_blos_ebay_max_updated_at": n[3] if n else None,
        "ebay_ids": {p: [i for i in ids if p in owners[i]] for p in PHS}, "multi_ph_ids": [i for i in ids if len(owners[i]) > 1],
        "counts": summ}
    REP.mkdir(exist_ok=True)
    json.dump({"meta": meta, "rows": out}, open(REP / f"abinaya_arudchelvi_new_server_sku_check_{DAY}.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False, default=str)
    with open(REP / f"abinaya_arudchelvi_new_server_sku_check_{DAY}.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys())); w.writeheader(); w.writerows(out)
    with open(REP / f"abinaya_arudchelvi_old_vs_new_blos_check_{DAY}.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(["ph", "sku", "ebay_ids", "blos_channel", "old_exists", "new_exists", "old_recommended_price", "new_recommended_price", "old_updated_at", "new_updated_at", "comparison"])
        seen = set()
        for r in out:
            if not r["sku"].strip() or (r["sku"], r["blos_channel"]) in seen: continue
            seen.add((r["sku"], r["blos_channel"]))
            oe = r["old_blos_status"][:1] in ("A", "B")
            ne = None if not n else r["new_blos_status"][:1] in ("A", "B")
            cmpv = "NOT VERIFIED (NEW not accessible)" if not n else ("OLD only" if oe and not ne else "NEW only" if ne and not oe else "neither" if not oe else
                                                                     "same price" if r["old_recommended_price"] == r["new_recommended_price"] else "price differs")
            w.writerow([r["ph"], r["sku"], ";".join(sorted(allskus[r["sku"]]["ebay_ids"])), r["blos_channel"], oe, "NOT VERIFIED" if ne is None else ne,
                        r["old_recommended_price"], r["new_recommended_price"], r["old_updated_at"], r["new_updated_at"], cmpv])
    print(json.dumps(meta["counts"], indent=1, default=str))
    return meta, out


if __name__ == "__main__":
    main()
