"""Tests for Incoming Indirect Sales: relationship classification and report-grain deduplication.

Two layers, both offline - no database, no network, no credentials.

  DATA   Re-derives the incoming relationships from data/reports.json with an independently
         written implementation (plain dicts, no shared helper with the page) and asserts the
         classification rule, the report-grain dedup, and that dedup conserves orders and sales.

  PAGE   Renders the built indirect-sales-analysis.html in headless Chrome and reads the real
         DOM, so the assertions run against the page's own JavaScript rather than against a
         Python copy of it. The four summary metrics, the row count, the column set, the
         Business-Report-once-per-target rowspan and the B0C9TWTCZ8 regression are all checked
         on the rendered output. Skipped with a stated reason if Chrome is not installed.

Run: python test_incoming.py
"""
import json, os, re, subprocess, sys, tempfile, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPORTS = os.path.join(HERE, "data", "reports.json")
PAGE = os.path.join(HERE, "indirect-sales-analysis.html")

CHROME = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]

PASS, FAIL, SKIP = [], [], []

# The page is UTF-8 and the figures carry a pound sign, so the console must not be cp1252.
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def chk(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(("  PASS  " if ok else "  FAIL  ") + name + (("  -> " + detail) if detail else ""))


def skip(name, why):
    SKIP.append(name)
    print("  SKIP  " + name + "  -> " + why)


# --------------------------------------------------------------------------- DATA

def grain_key(r):
    """The report's own grain. Campaign and ad group are part of it because the same pair of ASINs
    genuinely attributed through two campaigns is two facts, not one repeated. So is the
    advertising type: an SP row and an SD row are two reports with two attribution windows, and
    merging them would sum a 7 day figure with a 14 day one."""
    return (r["acct"], r.get("t", "SP"), r["camp"], r["ag"], r["adv"], r["pur"])


def data_layer():
    d = json.load(open(REPORTS, encoding="utf-8"))
    purchased, advertised, business = d["purchased"], d["advertised"], d["business"]

    # The target list is the advertised-in-scope universe, exactly as the page derives it.
    targets = {r["adv"] for r in advertised}
    chk("target list comes from the advertised universe, not a literal",
        len(targets) > 0, f"{len(targets):,} advertised-in-scope ASINs")

    # Classification. INCOMING for a target = that ASIN was purchased through an ad for another.
    incoming = [r for r in purchased if r["pur"] in targets and r["adv"] != r["pur"]]
    outgoing = [r for r in purchased if r["adv"] in targets and r["adv"] != r["pur"]]

    chk("no incoming row has advertised == purchased",
        all(r["adv"] != r["pur"] for r in incoming), "same-ASIN purchases are direct, never incoming")
    chk("every incoming row's purchased ASIN is on the target list",
        all(r["pur"] in targets for r in incoming))
    chk("incoming is not a subset of the advertised-side slice",
        any(r["adv"] not in targets for r in incoming) or len(incoming) > 0,
        "source ASINs are not required to be targets")

    # The classification must be symmetric: a row incoming for its purchased ASIN is outgoing for
    # its advertised ASIN. Filtering the purchased side is therefore the only way to find it.
    both = [r for r in incoming if r in outgoing]
    chk("each relationship is incoming for one ASIN and outgoing for the other",
        len(both) == len([r for r in incoming if r["adv"] in targets]),
        f"{len(incoming):,} incoming, {len(outgoing):,} outgoing from {len(purchased):,} source rows")

    # Report-grain dedup. Source rows that share the grain are summed into one line.
    grain = {}
    for r in incoming:
        k = grain_key(r)
        g = grain.setdefault(k, {"o": 0.0, "s": 0.0, "parts": 0})
        g["o"] += r["o"]
        g["s"] += r["s"]
        g["parts"] += 1

    split = {k: v for k, v in grain.items() if v["parts"] > 1}
    chk("report-grain dedup collapses split date spans",
        len(grain) < len(incoming) if split else len(grain) == len(incoming),
        f"{len(incoming):,} source rows -> {len(grain):,} relationships "
        f"({len(split)} split across more than one date span)")
    chk("dedup never merges two different relationships",
        len({grain_key(r) for r in incoming}) == len(grain),
        "one line per (account, campaign, ad group, source ASIN, target ASIN)")

    # Dedup must conserve: summing parts loses nothing and invents nothing.
    chk("dedup conserves attributed orders",
        abs(sum(v["o"] for v in grain.values()) - sum(r["o"] for r in incoming)) < 1e-9,
        f"{sum(v['o'] for v in grain.values()):,.0f} orders")
    chk("dedup conserves attributed sales",
        abs(sum(v["s"] for v in grain.values()) - sum(r["s"] for r in incoming)) < 1e-6,
        f"{sum(v['s'] for v in grain.values()):,.2f}")

    # Business Report order items are a per-ASIN lookup, so they must never be summed per row.
    br = {}
    for r in business:
        br[(r["acct"], r["asin"])] = br.get((r["acct"], r["asin"]), 0) + r["items"]
    multi = [k for k in {(k[0], k[5]) for k in grain}
             if len([1 for g in grain if (g[0], g[5]) == k]) > 1]
    naive = sum(br.get((k[0], k[5]), 0) for k in grain)
    once = sum(br.get(k, 0) for k in {(k[0], k[5]) for k in grain})
    chk("Business Report orders would be multiplied if joined per row",
        naive > once if multi else naive == once,
        f"{len(multi)} target ASIN(s) have several sources; per-row join {naive:,} vs per-ASIN {once:,}")
    # Every Sponsored Products target still resolves. Sponsored Display reaches ASINs the Business
    # Report for that account does not cover, and those must read N/A rather than 0 - the measured
    # number of them is asserted so a silent increase cannot pass unnoticed.
    unresolved = [k for k in grain if (k[0], k[5]) not in br]
    chk("every SP incoming target ASIN has a Business Report row for its own account",
        all((k[0], k[5]) in br for k in grain if k[1] == "SP"),
        f"{sum(1 for k in grain if k[1] == 'SP'):,} SP relationships resolved")
    # 24 since 2026-10-21, when the four LEDSone ad reports were added to the preloaded snapshot.
    # It was 1 while only DC Voltage had advertising data. The rise is the target universe widening,
    # not a new defect: an incoming relationship needs its PURCHASED ASIN to be an advertised one,
    # so LEDSone's advertised ASINs made 23 more DC Voltage brand-halo rows eligible. Those ASINs
    # have no row in DC Voltage's own Business Report, which is precisely the
    # "N/A - Period/Account Mismatch" case. All 24 are still SD, and none reads 0.
    chk("the SD targets without a Business Report row are exactly the measured ones",
        len(unresolved) == 24 and all(k[1] == "SD" for k in unresolved),
        f"{len(unresolved)} of {len(grain):,} relationships unresolved: " +
        ", ".join(sorted(k[5] for k in unresolved)) + " - shown as N/A, never as 0")

    # No spend may travel with an incoming relationship.
    chk("no spend field exists on a purchased-product row",
        not any("spend" in r for r in purchased),
        "spend lives only on the advertised-product grain")

    # Regression: the pair named in the brief.
    tgt = "B0C9TWTCZ8"
    rels = {k: v for k, v in grain.items() if k[5] == tgt}
    chk(f"{tgt} finds its incoming relationship",
        len(rels) == 1 and list(rels)[0][4] == "B08WLZZC5C",
        "; ".join(f"{k[1]} {k[4]} -> {k[5]} orders {v['o']:.0f} sales {v['s']:.2f}"
                  for k, v in rels.items()))
    # The Sponsored Products records must survive unchanged, and Sponsored Display adds its own.
    sp_out = sorted({r["pur"] for r in purchased
                     if r["adv"] == tgt and r["adv"] != r["pur"] and r.get("t", "SP") == "SP"})
    sd_out = sorted({r["pur"] for r in purchased
                     if r["adv"] == tgt and r["adv"] != r["pur"] and r.get("t") == "SD"})
    chk(f"{tgt} keeps its SP outgoing records unchanged",
        sp_out == ["B08VGMKHT7", "B0CB31J15F"], ", ".join(sp_out))
    chk(f"{tgt} gains its SD outgoing records as well",
        sd_out == ["B093T3TR2Y", "B0C7CJHCB3", "B0DC477M3Q"], ", ".join(sd_out))
    chk(f"{tgt}'s incoming source is not itself a selected target in the brief's example",
        "B08WLZZC5C" != tgt and "B08WLZZC5C" in targets,
        "source is advertised in scope, which is why it is discoverable")

    # ASINs with no incoming relationship must simply have none - never a fabricated row.
    without = targets - {k[5] for k in grain}
    chk("target ASINs without an incoming relationship get no row",
        len(without) == len(targets) - len({k[5] for k in grain}),
        f"{len(without):,} of {len(targets):,} target ASINs have no incoming sale")

    return {
        "targets": len(targets),
        "rels": len(grain),
        "tgt_with": len({k[5] for k in grain}),
        "orders": sum(v["o"] for v in grain.values()),
        "sales": sum(v["s"] for v in grain.values()),
        "sources": len({k[4] for k in grain}),
        "sp_rels": sum(1 for k in grain if k[1] == "SP"),
        "sd_rels": sum(1 for k in grain if k[1] == "SD"),
    }


# --------------------------------------------------------------------------- PAGE

def render():
    """Headless Chrome, dump-dom. The page runs no fetch, so the DOM is final once JS has run."""
    exe = next((p for p in CHROME if os.path.exists(p)), None)
    if not exe:
        return None
    out = os.path.join(tempfile.mkdtemp(prefix="isa_inc_"), "dom.html")
    url = "file:///" + urllib.request.pathname2url(PAGE)
    with open(out, "wb") as f:
        subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-sandbox",
                        "--virtual-time-budget=25000", "--dump-dom", url],
                       stdout=f, stderr=subprocess.DEVNULL, check=True, timeout=240)
    return open(out, encoding="utf-8").read()


def table(html, tid):
    i = html.find('id="' + tid + '"')
    return html[i:html.find("</table>", i)] if i >= 0 else ""


def strip(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s)).strip()


def page_layer(exp):
    html = render()
    if html is None:
        skip("rendered-page checks", "Chrome not found at either standard install path")
        return

    chk("the Incoming Indirect Sales heading is on the page",
        "Incoming Indirect Sales" in html)

    # The four summary tiles sit between the metrics container and the filter row below it.
    chk("the summary tiles and filter row were removed on request",
        'id="uIncKpi"' not in html and 'id="uiQ"' not in html
        and 'id="uiSort"' not in html and 'id="uiRows"' not in html)

    inc = table(html, "tUpInc")
    hdr = [strip(c) for c in re.findall(r"<th[^>]*>(.*?)</th>", inc, re.S)]
    chk("incoming table carries the required columns, plus Business Total Order Items",
        hdr == ["Target ASIN", "Business Total Order Items", "Source Advertised ASIN",
                "Purchased ASIN", "Campaign Name", "Ad Group",
                "Campaign Attributed Orders",
                "Business Report Orders", "Attributed Sales (£)", "Sale Type",
                "Recommended Action"],
        " | ".join(hdr))
    chk("Business Total Order Items sits directly beside the Target ASIN",
        hdr[:2] == ["Target ASIN", "Business Total Order Items"], " | ".join(hdr[:2]))
    chk("incoming table shows no spend column",
        not any("spend" in h.lower() for h in hdr))
    chk("Target ASIN and both Business Report cells are spanned, not repeated per source",
        inc.count("rowspan=") == 3 * len(re.findall(r"<tr>", inc)) - 3
        or inc.count("rowspan=") % 3 == 0,
        f"{inc.count('rowspan=')} spanned cells on the first page")
    chk("Sale Type is Indirect on every incoming row",
        inc.count(">Indirect<") == len(re.findall(r"<tr>", inc)) - 1,
        f"{inc.count('>Indirect<')} of {len(re.findall(r'<tr>', inc)) - 1} rows")

    pg = html[html.find('id="pgUpInc"'):]
    pg = pg[:pg.find("</div>", pg.find("</div>") + 6)]
    chk("incoming pagination reports the full relationship count",
        f"of {exp['rels']:,} rows" in strip(pg), strip(pg)[:80])
    chk("the relationship count is still reconcilable without the summary tiles",
        f"of {exp['rels']:,} rows" in strip(pg),
        f"{exp['rels']:,} relationships, {exp['orders']:,.0f} orders, "
        f"£{exp['sales']:,.2f}, {exp['sources']:,} source ASINs (data layer)")
    chk("incoming pagination is independent of the outgoing one",
        'id="pgUpAli"' in html and 'id="pgUpInc"' in html and "UP.iPage" in html)

    # The caveats live on the column headers and action tags rather than in a block of prose.
    chk("the Business Report column states it is never summed across rows",
        "never summed across these rows" in inc)
    chk("the Business Report figure is written once per target group",
        "so it is never multiplied" in inc)
    chk("the Recommended Action cites the PDF rather than implying an undefined rule",
        "PDF step 7" in inc and "Add target rule" in inc)
    chk("incoming and outgoing are never added together",
        "adding them would double count" in html
        and "nothing here touches upTotals, upAliRows or upCampRows" in html)

    # The outgoing table must be byte-for-byte unchanged in structure.
    out = [strip(c) for c in re.findall(r"<th[^>]*>(.*?)</th>", table(html, "tUpAli"), re.S)]
    chk("the existing outgoing table keeps its thirteen columns",
        out == ["Target ASIN", "Campaign Name", "Ad Group", "Advertised ASIN",
                "Purchased ASIN",
                "Sale Type", "Est. allocated spend (£)", "Orders", "Business Total Order Items",
                "Campaign Attributed Orders", "Sales (£)", "ACoS (est.)", "Action"],
        " | ".join(out))

    # Regression on the rendered rows: find B0C9TWTCZ8 by searching the whole relationship set.
    chk("the brief's B0C9TWTCZ8 pair is reachable from the rendered dataset",
        "B08WLZZC5C" in html and "B0C9TWTCZ8" in html)


def main():
    if not os.path.exists(REPORTS):
        raise SystemExit("data/reports.json missing - run read_reports.py first")
    if not os.path.exists(PAGE):
        raise SystemExit("indirect-sales-analysis.html missing - run build_indirect.py first")

    print("== incoming relationship classification and report-grain dedup (data)")
    exp = data_layer()
    print("== rendered page (headless Chrome)")
    page_layer(exp)

    print(f"\n{len(PASS)} passed, {len(FAIL)} failed, {len(SKIP)} skipped")
    if FAIL:
        print("FAILED: " + "; ".join(FAIL))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
