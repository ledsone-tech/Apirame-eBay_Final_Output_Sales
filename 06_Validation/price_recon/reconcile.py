"""Full source -> dashboard reconciliation of BOS Healthy and BLOS Recommended Price (read-only).

Inputs (all saved evidence, nothing is fetched here):
  * dashboard basis  : 04_HTML_Report/data/price_snapshots/<day>.json + its raw source captures in
                       05_Evidence/price_sources/<day>/ (bos_balanceprice_feed, blos_ebay_<ch>, blos_screen_<ch>)
  * live re-capture  : 05_Evidence/price_sources/<day>/source_recon/ (bos_feed_live, bos_screen_transcription,
                       live_blos_api_<ch>, live_blos_screen_<ch>)  - from bos_screen.py / blos_live.py
  * rendered cells   : source_recon/dashboard_render_dump_<tag>.json.gz - from dashboard_dump.py (the page's own pRow())
Every expectation (BOS key, combo rule, BLOS channel, postage) is re-derived here from the approved rules, not read
from build.py, so a pipeline defect shows up as a mismatch.

    python reconcile.py [day] [tag]      (defaults: 2026-10-07 before)
Writes 06_Validation/reports/{bos,blos}_source_dashboard_reconciliation_<day>.{csv,md},
utharsika_price_reconciliation_<day>.csv, cl3tglapk_trace_<day>.md, price_source_reconciliation_<day>.json
"""
import collections, csv, gzip, json, os, re, sys
from decimal import Decimal, ROUND_HALF_UP

DAY = sys.argv[1] if len(sys.argv) > 1 else "2026-10-07"
TAG = sys.argv[2] if len(sys.argv) > 2 else "before"
BASE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EV = os.path.join(BASE, "05_Evidence", "price_sources", DAY)
RC = os.path.join(EV, "source_recon")
REP = os.path.join(BASE, "06_Validation", "reports")
SNAP = os.path.join(BASE, "04_HTML_Report", "data", "price_snapshots", DAY + ".json")
IDS = os.path.join(BASE, "04_HTML_Report", "data", "id_rows.json")
CHANNELS = ("ledsone", "electricalsone", "ledsonede", "huettenlampen", "electricalsone-de")
DE = {"ledsonede", "huettenlampen", "electricalsone-de"}
# approved BLOS mapping: real seller account (ss) x marketplace -> channel. Sunsone has no BLOS channel.
APPROVED = {("led_sone", "UK"): "ledsone", ("electricalsone", "UK"): "electricalsone",
            ("electricalsone", "Germany"): "electricalsone-de", ("huettenlampen", "Germany"): "huettenlampen",
            ("ledsonede", "Germany"): "ledsonede"}
FIRST_COMPONENT_CATS = {"lampshade", "wall plug"}      # approved: PH Sheet category of the eBay ID
SKU_ID = "CL3TGLAPK"
NUM = re.compile(r"^(?:C\$|[£€$])?(-?[\d,]+\.\d{2})")


def jz(p):
    return json.load(gzip.open(p) if p.endswith(".gz") else open(p, encoding="utf-8"))


def disp(v):
    """What the dashboard shows for a source value: Intl en-GB 2 dp on the JS number (shortest repr), half-expand."""
    return None if v is None else str(Decimal(repr(float(v))).quantize(Decimal("0.01"), ROUND_HALF_UP))


def cellnum(t):
    m = NUM.match(t or "")
    return m.group(1).replace(",", "") if m else None


def money(t):
    t = (t or "").replace(",", "").strip()
    return None if t in ("—", "-", "") else t.lstrip("£€")


def screen_map(rows):
    """{sku: (rec, rec_exc, carrier column text, postage I/N/None, rec currency symbol)} from transcribed BLOS screen rows.
    Postage = RECOMMENDED PRICE above REC PRICE (EXC POSTAGE); the screen's CARRIER CHARGE column then reads "Incl. in Price"."""
    out = {}
    for s, _h, e, v, _l, c in rows:
        rec, exc = money(v), money(e)
        post = None if rec is None or exc is None else ("I" if Decimal(rec) > Decimal(exc) else "N")
        out[s] = (rec, exc, c, post, v[:1] if rec else "")
    return out


def main():
    snap = jz(SNAP)
    dump = jz(os.path.join(RC, f"dashboard_render_dump_{TAG}.json.gz"))
    ids = jz(IDS)
    ss = {(x["id"], x["mp"]): x["ss"] for x in ids}
    feed_snap = jz(os.path.join(EV, "bos_balanceprice_feed.json.gz"))
    feed_live = jz(os.path.join(RC, "bos_feed_live.json.gz"))
    scr = jz(os.path.join(RC, "bos_screen_transcription.json.gz"))
    assert dump["dT"] == DAY and dump["fetched"] == snap["fetched_at"], (dump["dT"], dump["fetched"], snap["fetched_at"])
    assert not dump["page_errors"], dump["page_errors"]

    # ---------------- BOS source inventory ----------------
    F = ["net_floor_gbp", "net_survive_gbp", "net_healthy_gbp", "net_thrive_gbp"]
    live_by = {r["seller_sku"]: r for r in feed_live["rows"]}
    scr_by = {}
    for cat, v in scr.items():
        for r in v["rows"]:
            scr_by[r[0].split("\n")[0]] = (cat, [x.split("\n")[0] for x in r[4:8]], [x for x in r[4:8] if "\n" in x])
    healthy = snap["bos"]["healthy"]                         # what the dashboard embeds (ASSIGNED only)
    assigned = {r["seller_sku"]: r for r in feed_snap["rows"] if r["sku_status"] == "ASSIGNED"}
    notset = {r["seller_sku"] for r in feed_snap["rows"] if r["sku_status"] != "ASSIGNED"}
    up = {k.strip().upper(): k for k in assigned}

    rows = dump["out"]          # [id, acct, mp, sku, rule, ch, cat, phs, bosKey, bosV, ebV, ebPost, bosCell, ebCell, post, ly, ty, tyo]
    bad_txt = [r for r in rows if any(t and re.search(r"undefined|NaN|Infinity", t) for t in (r[12], r[13], r[15], r[16], r[17]))]

    # dashboard-side BOS check, one result per eBay ID x SKU row
    bos_dash = []
    use = collections.defaultdict(lambda: collections.Counter())
    for r in rows:
        rid, acct, mp, sku, rule, ch, cat, phs, bk, bv, _ev, _ep, bcell = r[:13]
        fc = cat.lower() in FIRST_COMPONENT_CATS
        exp_rule = -1 if not sku else 0 if "+" not in sku else 1 if fc else 2
        exp_key = sku if exp_rule == 0 else sku.split("+", 1)[0] if exp_rule == 1 else None
        src = assigned[exp_key]["net_healthy_gbp"] if exp_key in assigned else None
        shown = cellnum(bcell)
        if exp_rule != rule or exp_key != bk:
            st = "RULE_MISMATCH"
        elif exp_rule == -1:
            st = "NO_SKU"
        elif exp_rule == 2:
            st = "COMBO_EXCLUDED_BLANK" if shown is None else "COMBO_EXCLUDED_BUT_SHOWN"
        elif src is None:
            st = "NO_SOURCE_BLANK" if shown is None else "DASH_VALUE_NO_SOURCE"
        elif shown is None:
            st = "SOURCE_FOUND_DASH_BLANK"
        else:
            st = "MATCH" if shown == disp(src) else "PRICE_MISMATCH"
        near = ""
        if st == "NO_SOURCE_BLANK":
            if exp_key.strip().upper() in up:
                near = "case/space variant of " + up[exp_key.strip().upper()]; st = "SKU_MATCHING_PROBLEM"
            elif exp_key in notset:
                near = "source row NOT_SET"
        live = live_by.get(exp_key) if exp_key else None
        live_h = live["net_healthy_gbp"] if live and live["sku_status"] == "ASSIGNED" else None
        bos_dash.append([rid, acct, mp, sku, exp_rule, exp_key or "", cat, "|".join(phs), src or "", disp(src) or "", shown or "",
                         st, near, live_h or "", "same" if (live_h or None) == (src or None) else "changed"])
        if exp_key:
            use[exp_key][st] += 1
        if exp_rule == 2:
            for i, comp in enumerate(sku.split("+")):
                use[comp]["IN_EXCLUDED_COMBO"] += 1
        if exp_rule == 1:
            for comp in sku.split("+")[1:]:
                use[comp]["NON_FIRST_COMPONENT"] += 1
    dash_skus = {r[3] for r in rows if r[3]}

    bos_src = []
    for r in feed_snap["rows"]:
        k = r["seller_sku"]
        s_cat, s_vals, s_notes = scr_by.get(k, ("", [None] * 4, []))
        exp_scr = ["£" + str(Decimal(r[f]).quantize(Decimal("0.01"), ROUND_HALF_UP)) if r[f] not in (None, "") else None for f in F]
        flt = ["£%.2f" % float(r[f]) if r[f] not in (None, "") else None for f in F]
        scr_ok = "same" if s_vals == exp_scr else "same value; screen rounds half-cent down (JS toFixed)" if s_vals == flt else "DIFFERENT"
        u = use.get(k, collections.Counter())
        direct = sum(n for st, n in u.items() if st not in ("IN_EXCLUDED_COMBO", "NON_FIRST_COMPONENT"))
        variants = sorted(s for s in dash_skus if s != k and "+" not in s and re.fullmatch(re.escape(k) + r"-I[A-Z]{2}", s))
        if r["sku_status"] != "ASSIGNED":
            cls, why = "F", "sku_status NOT_SET: no AIOS SKU yet (seller_sku is placeholder %s); cannot match any listing SKU" % k
            if k in dash_skus:
                cls, why = "E", "placeholder id appears as a dashboard SKU"
        elif r["net_healthy_gbp"] in (None, ""):
            cls, why = "D", "no Healthy value"
        elif direct:
            if u["SOURCE_FOUND_DASH_BLANK"] or u["DASH_VALUE_NO_SOURCE"] or u["RULE_MISMATCH"]:
                cls, why = "B", "dashboard blank/wrong on %d row(s)" % (u["SOURCE_FOUND_DASH_BLANK"] + u["DASH_VALUE_NO_SOURCE"] + u["RULE_MISMATCH"])
            elif u["PRICE_MISMATCH"]:
                cls, why = "B", "dashboard value differs on %d row(s)" % u["PRICE_MISMATCH"]
            else:
                cls, why = "A", "shown on %d eBay ID x SKU row(s)" % u["MATCH"]
        elif u["IN_EXCLUDED_COMBO"] or u["NON_FIRST_COMPONENT"]:
            cls, why = "C", "only inside combos the approved rule leaves blank (other-category combo: %d, non-first component: %d)" % (u["IN_EXCLUDED_COMBO"], u["NON_FIRST_COMPONENT"])
        elif k.strip().upper() in {s.strip().upper() for s in dash_skus}:
            cls, why = "E", "case/space variant in dashboard"
        else:
            cls, why = "C", "SKU not in dashboard universe (no eBay ID lists it)" + ("; marketplace-suffixed SKU(s) listed instead: " + ", ".join(variants[:4]) if variants else "")
        lv = live_by.get(k)
        bos_src.append([k, r["source_record_id"], r["sku_status"], r["category"], r["sale_pack_qty"]] + [r[f] for f in F] +
                       [s_cat] + s_vals + [scr_ok, " / ".join(s_notes), feed_snap.get("published_at"), snap["fetched_at"],
                        feed_live.get("published_at"), "same" if lv and all(lv[f] == r[f] for f in F) and lv["sku_status"] == r["sku_status"] else "CHANGED",
                        direct, u["MATCH"], u["SOURCE_FOUND_DASH_BLANK"], u["PRICE_MISMATCH"], u["IN_EXCLUDED_COMBO"], u["NON_FIRST_COMPONENT"],
                        cls, why])
    assert len(live_by) == len(feed_snap["rows"]) and set(live_by) == {r["seller_sku"] for r in feed_snap["rows"]}

    # ---------------- BLOS ----------------
    api_s, scr_s, api_l, scr_l = {}, {}, {}, {}
    for ch in CHANNELS:
        api_s[ch] = {r["sku"]: r for r in jz(os.path.join(EV, f"blos_ebay_{ch}.json.gz"))}
        scr_s[ch] = screen_map(jz(os.path.join(EV, f"blos_screen_{ch}.json.gz"))["rows"])
        api_l[ch] = {r["sku"]: r for r in jz(os.path.join(RC, f"live_blos_api_{ch}.json.gz"))}
        scr_l[ch] = screen_map(jz(os.path.join(RC, f"live_blos_screen_{ch}.json.gz"))["rows"])
    sun = jz(os.path.join(EV, "blos_ebay_sunsone.json.gz"))
    src_sum = {}
    for ch in CHANNELS:
        sm, am = scr_s[ch], api_s[ch]
        pr = {k: v for k, v in sm.items() if v[0] is not None}
        api_pr = {k for k, r in am.items() if r["recommended_price"] not in (None, "")}
        dis_p = [k for k in api_pr if pr.get(k) is None or Decimal(pr[k][0]) != Decimal(str(am[k]["recommended_price"]))]
        dis_post = [k for k in api_pr if (pr.get(k, (None,) * 4)[3] == "I") != bool(am[k].get("carrier_incl_in_price"))]
        scr_only = [k for k in pr if k not in api_pr]
        dis_post_scr_only = [k for k in scr_only if (pr[k][3] == "I") != bool(am[k].get("carrier_incl_in_price"))]
        exp_cur = "EUR" if ch in DE else "GBP"
        carrier_text_vs_post = sum(1 for v in pr.values() if (v[2] == "Incl. in Price") != (v[3] == "I"))
        src_sum[ch] = {"rows": len(sm), "api_rows": len(am), "unique_sku": len(set(sm)), "recommended_price": len(pr),
                       "api_recommended_price": len(api_pr), "screen_only_priced": len(scr_only), "dash_rec": len(sm) - len(pr),
                       "postage_included": sum(1 for v in pr.values() if v[3] == "I"),
                       "postage_not_included": sum(1 for v in pr.values() if v[3] == "N"),
                       "postage_unknown": sum(1 for v in pr.values() if v[3] is None),
                       "screen_vs_api_price_disagree": len(dis_p), "screen_vs_api_postage_disagree": len(dis_post),
                       "screen_only_postage_vs_api_flag_disagree": len(dis_post_scr_only),
                       "screen_only_postage_disagree_examples": dis_post_scr_only[:10],
                       "carrier_column_text_vs_postage_disagree": carrier_text_vs_post,
                       "api_unpriced_carrier_flag_values": dict(collections.Counter(str(r.get("carrier_incl_in_price")) for r in am.values() if r["recommended_price"] in (None, ""))),
                       "site_currency": sorted({(r["site"], r["currency"]) for r in am.values()}),
                       "api_currency_not_" + exp_cur: sum(1 for r in am.values() if r["currency"] != exp_cur),
                       "api_currency_not_" + exp_cur + "_priced": sum(1 for k, r in am.items() if r["currency"] != exp_cur and k in pr),
                       "screen_currency_symbols_priced": dict(collections.Counter(v[4] for v in pr.values())),
                       "live_rows": len(scr_l[ch]), "live_recommended_price": sum(1 for v in scr_l[ch].values() if v[0] is not None),
                       "live_price_changed_on_common": sum(1 for k, v in scr_l[ch].items() if k in sm and v[0] != sm[k][0]),
                       "live_added": len(set(scr_l[ch]) - set(sm)), "live_removed": len(set(sm) - set(scr_l[ch]))}
    blos_dash = []
    for r in rows:
        rid, acct, mp, sku, rule, ch, cat, phs = r[:8]
        ecell, post_shown = r[13], r[14]
        real = ss[(rid, mp)]
        exp_ch = APPROVED.get((real, mp))
        rec = exc = car = post = api_rec = api_flag = api_cur = None
        in_ch = False
        if not sku:
            st, why = "NO_SKU", "eBay ID has no SKU in the source data"
        elif exp_ch is None:
            st = "NO_CHANNEL"
            why = ("no Sunsone BLOS channel (API sunsone = %d rows)" % len(sun) if real == "so_926407" else
                   "BLOS has no channel for led_sone on the Germany site" if (real, mp) == ("led_sone", "Germany") else
                   "BLOS sites are UK/DE only; no channel for %s %s" % (real, mp))
            if ch not in (None, "sunsone") or (ch == "sunsone" and len(sun)):
                st, why = "CHANNEL_MISMATCH", "dashboard used channel %s" % ch
            elif cellnum(ecell) is not None:
                st, why = "DASH_VALUE_NO_CHANNEL", ecell
        elif ch != exp_ch:
            st, why = "CHANNEL_MISMATCH", "dashboard channel %s, approved %s" % (ch, exp_ch)
        else:
            in_ch = sku in scr_s[exp_ch]
            if in_ch:
                rec, exc, car, post, scur = scr_s[exp_ch][sku]
                a = api_s[exp_ch][sku]
                api_rec, api_flag, api_cur = a["recommended_price"], a.get("carrier_incl_in_price"), a["currency"]
            shown = cellnum(ecell)
            # the dashboard must show the symbol the BLOS screen shows for this row
            cur_ok = not shown or ecell.startswith(scur)
            if not in_ch:
                st, why = ("SKU_NOT_IN_CHANNEL", "SKU not listed in BLOS channel " + exp_ch) if shown is None else ("DASH_VALUE_NO_SOURCE", ecell)
            elif rec is None:
                st, why = ("BLOS_DASH", "BLOS shows — (no Recommended Price)") if shown is None else ("DASH_VALUE_NO_SOURCE", ecell)
            elif shown is None:
                st, why = "SOURCE_FOUND_DASH_BLANK", "BLOS Recommended Price %s not shown" % rec
            elif shown != disp(rec) or not cur_ok:
                st, why = "PRICE_MISMATCH", "dashboard %s, BLOS %s" % (ecell, rec)
            else:
                st, why = "MATCH", ""
            if st == "MATCH" and (post_shown or None) != post:
                st, why = "POSTAGE_MISMATCH", "dashboard postage %s, BLOS screen %s" % (post_shown, post)
        lrec = scr_l[exp_ch].get(sku, ("ABSENT",))[0] if exp_ch and sku else None
        live = "" if not (exp_ch and sku) else ("removed from BLOS since snapshot" if lrec == "ABSENT" and in_ch else
                                               "not listed" if lrec == "ABSENT" else "same" if lrec == rec else "changed: %s" % lrec)
        blos_dash.append([rid, acct, real, mp, sku, rule, cat, "|".join(phs), exp_ch or "", ch or "", "Y" if in_ch else "N",
                          rec or "", api_rec if api_rec is not None else "", exc or "", car or "",
                          "" if api_flag is None else str(bool(api_flag)), {"I": "Postage Included", "N": "Postage Not Included"}.get(post, ""),
                          ecell or "", {"I": "Postage Included", "N": "Postage Not Included"}.get(post_shown, ""), st, why, live,
                          api_cur or "", "" if api_flag is None or post is None or (post == "I") == bool(api_flag) else
                          "API flag %s but screen %s%s" % (bool(api_flag), "Included" if post == "I" else "Not Included",
                                                          " (API has no recommended_price for this SKU)" if api_rec in (None, "") else "")])

    # ---------------- write ----------------
    os.makedirs(REP, exist_ok=True)

    def wcsv(name, head, data):
        with open(os.path.join(REP, name), "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f); w.writerow(head); w.writerows(data)

    bos_src_head = ["seller_sku", "source_record_id", "sku_status", "category", "sale_pack_qty", "floor", "survive", "healthy", "thrive",
                    "screen_category", "screen_floor", "screen_survive", "screen_healthy", "screen_thrive", "screen_vs_feed", "screen_notes",
                    "feed_published_at", "dashboard_snapshot_fetched_at", "live_feed_published_at", "live_vs_snapshot",
                    "dash_rows_using_as_bos_key", "dash_rows_match", "dash_rows_source_found_blank", "dash_rows_price_mismatch",
                    "dash_rows_in_excluded_combo", "dash_rows_as_non_first_component", "class", "reason"]
    wcsv(f"bos_source_dashboard_reconciliation_{DAY}.csv", bos_src_head, bos_src)
    bos_dash_head = ["ebay_id", "account", "marketplace", "sku", "rule", "bos_key", "ph_category", "phs", "source_healthy",
                     "expected_display", "dashboard_display", "status", "note", "live_feed_healthy", "live_vs_snapshot"]
    wcsv(f"bos_dashboard_rows_{DAY}.csv", bos_dash_head, bos_dash)
    blos_head = ["ebay_id", "account", "seller_account", "marketplace", "sku", "bos_rule", "ph_category", "phs", "approved_channel",
                 "dashboard_channel", "sku_in_channel", "blos_screen_recommended_price", "blos_api_recommended_price",
                 "blos_rec_price_exc_postage", "blos_carrier_charge", "api_carrier_incl_in_price", "postage_from_screen",
                 "dashboard_ebay_price_cell", "dashboard_postage", "status", "reason", "live_blos_now", "api_currency",
                 "screen_vs_api_postage_note"]
    wcsv(f"blos_source_dashboard_reconciliation_{DAY}.csv", blos_head, blos_dash)

    ut_ids = {r[0] for r in rows if "utharsika" in r[7]}
    bd = {(x[0], x[2], x[3]): x for x in bos_dash}
    ut = []
    for b in blos_dash:
        if "utharsika" in b[7].split("|"):
            o = bd[(b[0], b[3], b[4])]
            ut.append(b[:5] + [b[6], o[4], o[5], o[8], o[10], o[11]] + b[8:12] + [b[16], b[17], b[18], b[19], b[20], b[21]])
    wcsv(f"utharsika_price_reconciliation_{DAY}.csv",
         ["ebay_id", "account", "seller_account", "marketplace", "sku", "ph_category", "bos_rule", "bos_key", "bos_source_healthy",
          "bos_dashboard", "bos_status", "approved_channel", "dashboard_channel", "sku_in_channel", "blos_recommended_price",
          "postage_from_screen", "dashboard_ebay_price_cell", "dashboard_postage", "blos_status", "blos_reason", "live_blos_now"], ut)

    C = lambda data, i: collections.Counter(x[i] for x in data)
    bos_st, blos_st, cls = C(bos_dash, 11), C(blos_dash, 19), C(bos_src, 26)
    summary = {
        "day": DAY, "dashboard_dates": dump["dates"], "snapshot_fetched_at": snap["fetched_at"], "bos_published_at": feed_snap.get("published_at"),
        "dashboard_rows": len(rows), "dashboard_ids": dump["ids"], "bad_text_cells": len(bad_txt),
        "dup_id_mp_sku": sum(1 for v in collections.Counter((r[0], r[2], r[3]) for r in rows if r[3]).values() if v > 1),
        "bos": {"source_rows": len(feed_snap["rows"]), "assigned": len(assigned), "not_set": len(notset),
                "assigned_with_healthy": sum(1 for r in assigned.values() if r["net_healthy_gbp"] not in (None, "")),
                "embedded_in_dashboard_snapshot": len(healthy), "screen_rows": len(scr_by),
                "screen_vs_feed": dict(C(bos_src, 14)), "class": dict(cls), "dashboard_row_status": dict(bos_st),
                "dashboard_applicable_rows": sum(n for k, n in bos_st.items() if k not in ("NO_SKU", "COMBO_EXCLUDED_BLANK", "COMBO_EXCLUDED_BUT_SHOWN")),
                "dashboard_applicable_skus": len({x[5] for x in bos_dash if x[4] in (0, 1)}),
                "dashboard_populated_rows": bos_st["MATCH"] + bos_st["PRICE_MISMATCH"] + bos_st["DASH_VALUE_NO_SOURCE"],
                "dashboard_populated_skus": len({x[5] for x in bos_dash if x[11] == "MATCH"}),
                "live_changed": sum(1 for x in bos_src if x[19] != "same")},
        "blos": {"channels": src_sum, "sunsone_api_rows": len(sun),
                 "source_rows": sum(v["rows"] for v in src_sum.values()), "unique_channel_sku": sum(v["unique_sku"] for v in src_sum.values()),
                 "recommended_price": sum(v["recommended_price"] for v in src_sum.values()),
                 "dashboard_row_status": dict(blos_st),
                 "dashboard_applicable_rows": sum(n for k, n in blos_st.items() if k not in ("NO_SKU", "NO_CHANNEL")),
                 "postage_shown": dict(C([b for b in blos_dash if b[19] == "MATCH"], 18)),
                 "no_channel_reason": dict(C([b for b in blos_dash if b[19] == "NO_CHANNEL"], 20)),
                 "match_rows_api_postage_flag_disagree": sum(1 for b in blos_dash if b[19] == "MATCH" and b[23]),
                 "match_rows_api_postage_flag_disagree_api_priced": sum(1 for b in blos_dash if b[19] == "MATCH" and b[23] and b[12] != ""),
                 "match_rows_de_api_currency_gbp": sum(1 for b in blos_dash if b[19] == "MATCH" and b[8] in DE and b[22] == "GBP"),
                 "live_status": dict(C([[("changed" if b[21].startswith("changed") else b[21])] for b in blos_dash], 0))},
        "utharsika": {"ids": len(ut_ids), "sku_rows": len(ut), "bos": dict(C(ut, 10)), "blos": dict(C(ut, 18)),
                      "no_channel_reason": dict(C([u for u in ut if u[18] == "NO_CHANNEL"], 19)),
                      "accounts": dict(C([[u[1] + " · " + u[3]] for u in ut], 0)),
                      "postage": dict(C([u for u in ut if u[18] == "MATCH"], 17)),
                      "live": dict(C([[("changed" if u[20].startswith("changed") else u[20])] for u in ut], 0))},
    }
    summary["bos"]["class_C_reason"] = dict(collections.Counter(
        ("not in dashboard universe" + ("; suffixed variant listed" if "suffixed" in x[27] else "")) if x[27].startswith("SKU not in") else "only inside rule-excluded combos"
        for x in bos_src if x[26] == "C"))
    summary["bos"]["screen_half_cent_rows_in_dashboard"] = [
        [x[0], x[7], x[12], sum(1 for b in bos_dash if b[5] == x[0] and b[11] == "MATCH")] for x in bos_src if x[14] != "same"
        and any(b[5] == x[0] for b in bos_dash)]
    # CL3TGLAPK trace data
    cl = {"source": next(r for r in feed_snap["rows"] if r["seller_sku"] == SKU_ID), "screen": scr_by.get(SKU_ID),
          "embedded": healthy.get(SKU_ID), "bos_rows": [x for x in bos_dash if x[5] == SKU_ID or x[3] == SKU_ID],
          "bos_combo_rows": [x for x in bos_dash if SKU_ID in x[3].split("+") and x[3] != SKU_ID],
          "blos_rows": [x for x in blos_dash if x[4] == SKU_ID]}
    summary["cl3tglapk"] = {"bos_rows": len(cl["bos_rows"]), "status": dict(collections.Counter(x[11] for x in cl["bos_rows"]))}
    json.dump({"summary": summary, "cl3tglapk": cl, "rule2_first_component_has_bos": sum(1 for x in bos_dash if x[4] == 2 and x[3].split("+")[0] in assigned),
               "other_lampshade_combos": [x[:4] + [x[3].split("+")[0], assigned.get(x[3].split("+")[0], {}).get("net_healthy_gbp")] for x in bos_dash if x[6] == "Other Lampshade" and x[4] == 2]},
              open(os.path.join(REP, f"price_source_reconciliation_{DAY}.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False, default=str)
    print(json.dumps(summary, indent=1, default=str))


if __name__ == "__main__":
    main()
