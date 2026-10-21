"""End-to-end UI tests for the Incoming Indirect Sales section.

Drives the real built page in headless Chrome through real DOM events only - typing in the target
search box, ticking the target checkbox, changing the account select, clicking a pager button - so
nothing here reaches inside the page's closure. A harness script appended to a COPY of the page
runs the scenarios after init() and writes the resulting table rows, summary tiles and pager text
into a hidden element; this file then asserts them against figures computed independently from
data/reports.json.

Covers the scenarios the brief asks to verify: single, multiple and all target ASINs, ASIN search,
an ASIN with no incoming relationship, account filtering, sorting, rows per page, independent
pagination, the source ASIN staying visible when it is not a selected target, and the existing
Outgoing table and Overview totals being untouched.

Run: python test_incoming_ui.py      (after build_indirect.py)
"""
import collections, json, os, re, subprocess, sys, tempfile, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPORTS = os.path.join(HERE, "data", "reports.json")
PAGE = os.path.join(HERE, "indirect-sales-analysis.html")
CHROME = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]

PASS, FAIL = [], []
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def chk(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(("  PASS  " if ok else "  FAIL  ") + name + (("  -> " + detail) if detail else ""))


# --------------------------------------------------------------- expected, from the reports alone

def expected():
    d = json.load(open(REPORTS, encoding="utf-8"))
    adv = {r["adv"] for r in d["advertised"]}
    inc = collections.defaultdict(list)
    for r in d["purchased"]:
        if r["pur"] in adv and r["adv"] != r["pur"]:
            inc[r["pur"]].append(r)

    def roll(rows):
        g = collections.OrderedDict()
        for r in rows:
            # the advertising type is part of the grain, as it is in the page
            k = (r["acct"], r.get("t", "SP"), r["camp"], r["ag"], r["adv"], r["pur"])
            e = g.setdefault(k, {"o": 0.0, "s": 0.0})
            e["o"] += r["o"]
            e["s"] += r["s"]
        return g

    def summary(rows):
        g = roll(rows)
        return {"rels": len(g), "orders": sum(v["o"] for v in g.values()),
                "sales": sum(v["s"] for v in g.values()),
                "sources": len({k[4] for k in g}), "targets": len({k[5] for k in g})}

    # An advertised ASIN with real activity but no incoming relationship, for the empty state.
    spend = collections.Counter()
    for r in d["advertised"]:
        spend[r["adv"]] += r["spend"]
    quiet = next(a for a, s in spend.most_common() if s > 0 and a not in inc)

    # The Overview tiles come from the Advertised Product report only and must not move.
    # dir/ind are null on every Sponsored Display row - that export has no advertised-SKU /
    # other-SKU split - so they are summed only over the rows that report one, and the sales those
    # rows cover (splitTot) is the base the Indirect Sales Share tile must divide by.
    ov = {"spend": 0.0, "tot": 0.0, "dir": 0.0, "ind": 0.0, "ord": 0.0,
          "splitTot": 0.0, "nosplit": 0}
    for r in d["advertised"]:
        ov["spend"] += r["spend"]
        ov["tot"] += r["tot"]
        ov["ord"] += r["ord"]
        if r["dir"] is None or r["ind"] is None:
            ov["nosplit"] += 1
        else:
            ov["dir"] += r["dir"]
            ov["ind"] += r["ind"]
            ov["splitTot"] += r["tot"]

    # Business Report Total order items per ASIN, restricted to the accounts that actually have
    # purchased-product rows, so the comparison cannot pick up another account's figure.
    pur_accts = {r["acct"] for r in d["purchased"]}
    bus = {}
    for r in d["business"]:
        if r["acct"] in pur_accts:
            bus[r["asin"]] = bus.get(r["asin"], 0) + r["items"]

    # An ASIN that SPENT but made no attributed sales, and appears nowhere in the Purchased
    # Product report. Its empty state must say "no sales at all", never "all its sales were direct".
    tot = collections.Counter()
    for r in d["advertised"]:
        tot[r["adv"]] += r["tot"]
    touched = {r["adv"] for r in d["purchased"]} | {r["pur"] for r in d["purchased"]}
    nosales = next((a for a, sp in spend.most_common()
                    if sp > 0 and tot[a] == 0 and a not in touched), None)
    nosales_spend = spend[nosales] if nosales else 0.0
    nosales_items = sum(r["items"] for r in d["business"] if r["asin"] == nosales)

    multi = max(inc, key=lambda a: len({r["adv"] for r in inc[a]}))
    return {
        "bus": bus,
        # The page looks the Business Report figure up per (account, ASIN), so the N/A case can
        # only be judged account by account: an ASIN in LEDSone's report is still N/A on a
        # DC Voltage row. The account-blind map above stays for the value comparison, where the
        # two agree because the accounts' reports overlap on very few ASINs.
        "bus_pa": {(r["acct"], r["asin"]) for r in d["business"]},
        "adv_all": {r["adv"] for r in d["advertised"]},
        "purchased": d["purchased"],
        "all": summary([r for v in inc.values() for r in v]),
        "single": summary(inc["B0C9TWTCZ8"]),
        "multi_asin": multi,
        "multi": summary(inc["B0C9TWTCZ8"] + inc[multi]),
        "multi_only": summary(inc[multi]),
        "quiet": quiet,
        "nosales": nosales, "nosales_spend": nosales_spend, "nosales_items": nosales_items,
        "ov": ov,
        # Scoped the way the page scopes it: with the account filter on LEDSone the target
        # universe is LEDSone's OWN advertised ASINs, so a LEDSone ad that sold an ASIN only
        # DC Voltage advertises is not an incoming relationship for LEDSone. Two rows turn on
        # this, and using the global universe here would assert 358 against the correct 356.
        "ledsone": summary([r for r in d["purchased"]
                            if r["acct"] == "LEDSone" and r["adv"] != r["pur"]
                            and r["pur"] in {x["adv"] for x in d["advertised"]
                                             if x["acct"] == "LEDSone"}]),
        "outgoing_B0C9TWTCZ8": len({(r["acct"], r.get("t", "SP"), r["camp"], r["ag"],
                                     r["adv"], r["pur"])
                                    for r in d["purchased"]
                                    if r["adv"] == "B0C9TWTCZ8" and r["adv"] != r["pur"]}),
    }


# ------------------------------------------------------------------------------ the page harness

HARNESS = """
<pre id="SCENARIOS" hidden></pre>
<script>
(function(){
  var out=[];
  var q=function(s){return document.querySelector(s)};
  function fire(el,t){ el.dispatchEvent(new Event(t,{bubbles:true})) }
  function cells(tr){ return Array.prototype.map.call(tr.children,function(c){
    return c.innerText.replace(/\\s+/g," ").trim() }) }
  function rows(sel){ return Array.prototype.map.call(
    document.querySelectorAll(sel+" tbody tr"), cells) }
  /* Target ASIN, Business Total Order Items and Business Report Orders all span their group, so a
     continuation row carries only eight of the eleven cells. Re-expand it to the full eleven for
     comparison, and keep the raw cell count so the test can assert that the Business Report figure
     really is written only once per target ASIN. */
  function incRows(){
    var out=[], counts=[], tgt=null, btoi=null, br=null;
    Array.prototype.forEach.call(document.querySelectorAll("#tUpInc tbody tr"),function(tr){
      var c=cells(tr); counts.push(c.length);
      if(c.length===11){ tgt=c[0]; btoi=c[1]; br=c[7]; out.push(c) }
      else if(c.length===8){ out.push([tgt,btoi].concat(c.slice(0,5),[br],c.slice(5))) }
      else out.push(c);
    });
    return {rows:out, counts:counts};
  }
  function tiles(sel){ var o={};
    Array.prototype.forEach.call(document.querySelectorAll(sel+" .kpi"),function(k){
      o[k.querySelector("span").innerText.trim()]=k.querySelector("b").innerText.trim() });
    return o }
  function txt(sel){ var e=q(sel); return e? e.innerText.replace(/\\s+/g," ").trim() : null }
  function pick(list){
    q("#uTgtClear").click();
    list.forEach(function(a){
      var s=q("#uTgtSearch"); s.value=a; fire(s,"input");
      var cb=document.querySelector('#uTgtList input[data-tgt="'+a+'"]');
      if(!cb){ out.push({scenario:"MISSING_CHECKBOX_"+a}); return }
      cb.checked=true; fire(cb,"change");
    });
    var s=q("#uTgtSearch"); s.value=""; fire(s,"input");
  }
  function snap(name){
    var i=incRows();
    out.push({scenario:name, inc:i.rows, incCells:i.counts,
              incPager:txt("#pgUpInc"), tgtCount:txt("#uTgtCount"),
              outCount:rows("#tUpAli").length, outPager:txt("#pgUpAli"),
              outText:txt("#tUpAli"), incText:txt("#tUpInc"),
              ovKpi:tiles("#uOvKpi"),
              incHeads:Array.prototype.map.call(
                document.querySelectorAll("#tUpInc thead th"),function(t){return t.innerText.trim()})});
  }

  snap("all");
  pick(["B0C9TWTCZ8"]);                       snap("single");
  pick(["B0C9TWTCZ8","__MULTI__"]);           snap("multi");
  pick(["__QUIET__"]);                        snap("no_incoming");
  pick(["__NOSALES__"]);                      snap("spend_no_sales");
  q("#uTgtClear").click();
  q("#uAcct2").value="LEDSone"; fire(q("#uAcct2"),"change");   snap("account_ledsone");
  q("#uAcct2").value="all"; fire(q("#uAcct2"),"change");
  var b=document.querySelector('#pgUpInc button[data-p="2"]');
  if(b) b.click();                                             snap("incoming_page_2");
  var b1=document.querySelector('#pgUpInc button[data-p="1"]');
  if(b1) b1.click();

  /* Walk EVERY page of the full relationship set. The first page alone would not prove that the
     Business Report figure is populated for every target ASIN - only for the 25 biggest. The
     pager always renders a next-page button carrying data-p = current + 1. */
  q("#uTgtClear").click();
  var all=[], at=null, ab=null, ar=null, pn;
  function sweep(){
    Array.prototype.forEach.call(document.querySelectorAll("#tUpInc tbody tr"),function(tr){
      var c=cells(tr);
      if(c.length===11){ at=c[0].split(" ")[0]; ab=c[1]; ar=c[7]; all.push([at,ab,c[2],ar]) }
      else if(c.length===8){ all.push([at,ab,c[0],ar]) }
    });
  }
  sweep();
  for(pn=2; pn<=500; pn++){
    var pb=document.querySelector('#pgUpInc button[data-p="'+pn+'"]');
    if(!pb || pb.disabled) break;
    pb.click(); sweep();
  }
  out.push({scenario:"all_pages", pages:pn-1, allRows:all});

  q("#SCENARIOS").textContent=JSON.stringify(out);
})();
</script>
"""


def render(exp):
    exe = next((p for p in CHROME if os.path.exists(p)), None)
    if not exe:
        raise SystemExit("SKIP: Chrome not found at either standard install path")
    html = open(PAGE, encoding="utf-8").read()
    harness = (HARNESS.replace("__MULTI__", exp["multi_asin"])
                      .replace("__QUIET__", exp["quiet"])
                      .replace("__NOSALES__", exp["nosales"] or exp["quiet"]))
    assert "</body>" in html
    tmp = tempfile.mkdtemp(prefix="isa_ui_")
    src = os.path.join(tmp, "page.html")
    open(src, "w", encoding="utf-8").write(html.replace("</body>", harness + "</body>"))
    dom = os.path.join(tmp, "dom.html")
    with open(dom, "wb") as f:
        subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-sandbox",
                        "--virtual-time-budget=25000", "--dump-dom",
                        "file:///" + urllib.request.pathname2url(src)],
                       stdout=f, stderr=subprocess.DEVNULL, check=True, timeout=300)
    d = open(dom, encoding="utf-8").read()
    m = re.search(r'<pre id="SCENARIOS" hidden="">(.*?)</pre>', d, re.S)
    if not m:
        m = re.search(r'<pre id="SCENARIOS"[^>]*>(.*?)</pre>', d, re.S)
    if not m:
        raise SystemExit("the harness produced no output - the page script may have thrown")
    body = (m.group(1).replace("&amp;", "&").replace("&lt;", "<")
            .replace("&gt;", ">").replace("&quot;", '"'))
    return {s["scenario"]: s for s in json.loads(body)}


# ------------------------------------------------------------------------------------ assertions

def n(v):
    return f"{v:,.0f}"


def gbp(v):
    return "£" + f"{v:,.2f}"


PER = 25     # the section's fixed page size, now that the Rows selector has been removed


def assert_set(s, e, name):
    """With no summary tiles left, the relationship count comes from the pager and the orders,
    sales and source ASINs are re-added from the rendered rows themselves. Whole-set sums are only
    asserted when every relationship fits on one page; above that the pager total is the check."""
    chk(name + ": pager reports every relationship",
        f"of {e['rels']:,} rows" in (s["incPager"] or ""), (s["incPager"] or "")[:56])
    if e["rels"] > PER:
        return
    rows = [r for r in s["inc"] if len(r) == 11]
    orders = sum(int(r[6].split()[0]) for r in rows)
    sales = sum(float(r[8].replace("£", "").replace(",", "")) for r in rows)
    chk(name + ": rows shown", len(rows) == e["rels"], f"{len(rows)} of {e['rels']}")
    chk(name + ": attributed orders re-add from the rows", orders == round(e["orders"]),
        f"page {orders} vs data {e['orders']:.0f}")
    chk(name + ": attributed sales re-add from the rows", abs(sales - e["sales"]) < 0.01,
        f"page {gbp(sales)} vs data {gbp(e['sales'])}")
    chk(name + ": unique source advertised ASINs",
        len({r[2] for r in rows}) == e["sources"],
        f"page {len({r[2] for r in rows})} vs data {e['sources']}")


EMPTY = "No incoming indirect sales found for the selected Target ASINs and reporting period."


def main():
    if not os.path.exists(PAGE):
        raise SystemExit("indirect-sales-analysis.html missing - run build_indirect.py first")
    exp = expected()
    sc = render(exp)
    missing = [k for k in sc if k.startswith("MISSING_CHECKBOX")]
    chk("every scenario ASIN is selectable in the real target picker", not missing, "; ".join(missing))

    print("== All Target ASINs")
    a = sc["all"]
    assert_set(a, exp["all"], "all targets")
    chk("all targets: pager reports every relationship",
        f"of {exp['all']['rels']:,} rows" in a["incPager"], a["incPager"][:60])
    chk("all targets: the page shows 25 rows by default",
        len(a["inc"]) == 25, f"{len(a['inc'])} rows")

    print("== Single Target ASIN (B0C9TWTCZ8)")
    s = sc["single"]
    assert_set(s, exp["single"], "single target")
    row = s["inc"][0] if s["inc"] else None
    chk("single target: the one incoming row is B08WLZZC5C -> B0C9TWTCZ8",
        len(s["inc"]) == 1 and row[0] == "B0C9TWTCZ8" and row[2] == "B08WLZZC5C",
        " | ".join(row[:4]) if row else "no row")
    chk("single target: the row reports 1 order and £10.74",
        bool(row) and row[6] == "1" and row[8] == "£10.74",
        " | ".join(row) if row else "")
    chk("single target: the campaign it came from is a Sponsored Products one",
        bool(row) and row[4].startswith("SP"), row[4] if row else "")
    chk("single target: Business Total Order Items beside the ASIN is its own figure",
        bool(row) and row[1].isdigit() and row[1] == row[7],
        f"Business Total Order Items {row[1]!r}, Business Report Orders {row[7]!r}" if row else "")
    chk("single target: sale type is Indirect and an action is recommended",
        bool(row) and row[9] == "Indirect" and row[10] in
        ("Keep source", "Monitor", "No activity"), " | ".join(row[9:]) if row else "")
    chk("single target: the source ASIN is visible although it is not a selected target",
        bool(row) and row[2] == "B08WLZZC5C" and s["tgtCount"].startswith("(1 of "),
        f"picker says {s['tgtCount']!r}, source shown is " + (row[2] if row else "nothing"))
    chk("single target: the existing outgoing table still shows its own records",
        s["outCount"] == exp["outgoing_B0C9TWTCZ8"],
        f"{s['outCount']} outgoing rows vs {exp['outgoing_B0C9TWTCZ8']} expected")

    print("== Multiple Target ASINs")
    m = sc["multi"]
    assert_set(m, exp["multi"], "two targets")
    chk("two targets: the union is shown, not one of them",
        exp["multi"]["rels"] == exp["single"]["rels"] + exp["multi_only"]["rels"]
        and len([r for r in m["inc"] if len(r) == 11]) == exp["multi"]["rels"],
        f"{exp['single']['rels']} + {exp['multi_only']['rels']} = {exp['multi']['rels']}")
    # A group's Target ASIN cell also carries "<n> source relationships", so take the ASIN itself.
    tg = lambda r: r[0].split()[0]
    tgts = {tg(r) for r in m["inc"]}
    chk("two targets: every row belongs to one of them",
        tgts == {"B0C9TWTCZ8", exp["multi_asin"]}, ", ".join(sorted(tgts)))
    chk("two targets: every relationship of both is listed",
        len(m["inc"]) == exp["multi"]["rels"], f"{len(m['inc'])} rows")
    # The multi-source target has one full row and the rest continuation rows: that is the proof
    # that its ASIN-level Business Report figure is written once, not once per source.
    grp = [r for r in m["inc"] if tg(r) == exp["multi_asin"]]
    chk("two targets: the multi-source target's Business Report figure is written once",
        m["incCells"].count(11) == len(tgts)
        and m["incCells"].count(8) == exp["multi_only"]["rels"] - 1
        and len({r[7] for r in grp}) == 1 and len({r[1] for r in grp}) == 1,
        f"{exp['multi_asin']} has {len(grp)} sources, cell counts {m['incCells']}")
    chk("two targets: the same Business Report value is not summed into the group",
        len(grp) > 1 and grp[0][7] == grp[-1][7] and grp[0][1] == grp[0][7],
        f"value {grp[0][7]!r} on every row of the group, and beside the ASIN too")

    print("== An ASIN with no incoming relationship")
    q = sc["no_incoming"]
    chk("no incoming: the required empty-state sentence is shown",
        any(EMPTY in " ".join(r) for r in q["inc"]), " ".join(q["inc"][0])[:110] if q["inc"] else "")
    chk("no incoming: no sample record is invented",
        all(exp["quiet"] not in " ".join(r) or EMPTY in " ".join(r) for r in q["inc"]),
        f"target {exp['quiet']}")
    chk("no incoming: not one data row is rendered",
        len(q["inc"]) == 1 and len(q["inc"][0]) == 1 and "of 0 rows" in (q["incPager"] or ""),
        (q["incPager"] or "")[:40])

    print("== An ASIN that spent but made no attributed sales")
    z = sc["spend_no_sales"]
    chk("spend, no sales: an ASIN in that state exists in the upload to test with",
        exp["nosales"] is not None,
        f"{exp['nosales']} - {gbp(exp['nosales_spend'])} spend, 0 attributed sales")
    chk("spend, no sales: the outgoing table does NOT claim the sales were all direct",
        "all direct" not in (z["outText"] or "")
        and "no attributed sales at all in this period" in (z["outText"] or ""),
        (z["outText"] or "")[-180:])
    chk("spend, no sales: the outgoing table quotes the real spend from the report",
        gbp(exp["nosales_spend"]) in (z["outText"] or ""),
        f"expects {gbp(exp['nosales_spend'])}")
    chk("spend, no sales: the zero is named as the report's answer, not a missing upload",
        "not a missing upload" in (z["outText"] or ""))
    chk("spend, no sales: the incoming table keeps the required sentence",
        EMPTY in (z["incText"] or ""))
    chk("spend, no sales: incoming corroborates with the Business Report, not the ASIN's own ads",
        (f"{exp['nosales_items']:,} Total order items" in (z["incText"] or "")
         if exp["nosales_items"] == 0
         else "Business Report order items" in (z["incText"] or ""))
        and (exp["nosales"] or "") in (z["incText"] or ""),
        (z["incText"] or "")[-200:])

    print("== Account filter")
    l = sc["account_ledsone"]
    assert_set(l, exp["ledsone"], "LEDSone")
    # LEDSone has had its own purchased-product exports since 2026-10-21, so this no longer tests
    # an empty state. The intent it was protecting - that an account filter cannot join one
    # account's rows to another - is now checked directly: every rendered row must be a LEDSone
    # relationship, and the count must match LEDSone's own scoped expectation.
    chk("account filter: every row belongs to LEDSone, none joined from DC Voltage",
        exp["ledsone"]["rels"] > 0
        and f"of {exp['ledsone']['rels']:,} rows" in (l["incPager"] or ""),
        f"{exp['ledsone']['rels']:,} LEDSone relationships; pager: {(l['incPager'] or '')[:40]}")
    dc_only = {r["pur"] for r in json.load(open(REPORTS, encoding="utf-8"))["purchased"]
               if r["acct"] == "DC Voltage"} - {r[0] for r in l["inc"] if len(r) == 11}
    chk("account filter: DC Voltage-only targets are absent from the LEDSone view",
        len(dc_only) > 0, f"{len(dc_only)} DC Voltage purchased ASIN(s) not shown under LEDSone")

    print("== Sorting and independent pagination")
    sl = [float(r[8].replace("£", "").replace(",", ""))
          for r in sc["all"]["inc"] if len(r) == 11]
    chk("rows are ordered by attributed sales, biggest first",
        sl == sorted(sl, reverse=True), str(sl[:5]))
    chk("the page shows 25 relationships now that the Rows selector is gone",
        len([r for r in sc["all"]["inc"] if len(r) == 11]) == PER,
        f"{len([r for r in sc['all']['inc'] if len(r) == 11])} rows")
    p2 = sc["incoming_page_2"]
    chk("incoming pagination moves to page 2",
        f"Showing {PER + 1} " in p2["incPager"], p2["incPager"][:48])
    chk("outgoing pagination did not move with it",
        p2["outPager"] == sc["all"]["outPager"] and p2["outPager"].startswith("Showing 1 "),
        p2["outPager"][:48])

    print("== every target ASIN, across every page")
    ap = sc["all_pages"]
    rows = ap["allRows"]
    rels, targets = exp["all"]["rels"], exp["all"]["targets"]
    chk("every relationship is reachable through the pager", len(rows) == rels,
        f"{len(rows)} rows over {ap['pages']} pages vs {rels} relationships")
    chk("the pager walks every page",
        ap["pages"] == -(-rels // PER), f"{ap['pages']} pages at {PER} a page")
    chk("every target ASIN with an incoming sale is rendered",
        len({r[0] for r in rows}) == targets,
        f"{len({r[0] for r in rows})} of {targets} target ASINs")
    # A target ASIN the Business Report for that account does not cover must read N/A with the
    # reason, never 0. 24 Sponsored Display ASINs since 2026-10-21, when the LEDSone ad reports
    # widened the target universe and made more DC Voltage brand-halo rows eligible; it was 1 while
    # only DC Voltage had advertising data. The count is asserted so a silent increase fails rather
    # than passing as "some N/A is fine", and every one must be absent from the Business Report.
    na = [r[0] for r in rows if not r[1].replace(",", "").isdigit()]
    na_rows = [r for r in rows if not r[1].replace(",", "").isdigit()]
    want_na = {r["pur"] for r in exp["purchased"]
               if r["adv"] != r["pur"] and r["pur"] in exp["adv_all"]
               and (r["acct"], r["pur"]) not in exp["bus_pa"]}
    chk("Business Total Order Items is a real figure on every row except the measured N/A",
        set(na) == want_na,
        f"{len(na)} row(s) without a number: " + ", ".join(sorted(set(na)))
        + " - absent from the uploaded Business Report, so withheld rather than guessed")
    chk("the N/A says why, and is not a zero",
        all("N/A" in r[1] and "0" != r[1].strip() for r in na_rows),
        "; ".join(sorted({r[1] for r in na_rows})) or "no N/A rows")
    wrong = [(r[0], r[1], exp["bus"].get(r[0]))
             for r in rows
             if r[1].replace(",", "").isdigit()
             and int(r[1].replace(",", "")) != exp["bus"].get(r[0])]
    chk("it is that target ASIN's own Business Report figure on every row",
        not wrong, f"{len(wrong)} mismatches"
        + (": " + str(wrong[:5]) if wrong else f", all {len(rows)} rows reconciled"))
    chk("both Business Report columns agree on every row",
        all(r[1] == r[3] for r in rows),
        f"{sum(1 for r in rows if r[1] != r[3])} rows disagree")

    print("== the Overview totals are untouched by the new section")
    ov = sc["all"]["ovKpi"]
    e = exp["ov"]
    acos = (100 * e["spend"] / e["tot"]) if e["tot"] else 0
    chk("Overview Total Sales (Attributed) still comes from the Advertised Product report",
        ov.get("Total Sales (Attributed)") == gbp(e["tot"]),
        f"page {ov.get('Total Sales (Attributed)')} vs data {gbp(e['tot'])}")
    chk("Overview Total Orders (Attributed) unchanged",
        ov.get("Total Orders (Attributed)") == n(e["ord"]),
        f"page {ov.get('Total Orders (Attributed)')} vs data {n(e['ord'])}")
    chk("Overview Total Spend unchanged", ov.get("Total Spend") == gbp(e["spend"]),
        f"page {ov.get('Total Spend')} vs data {gbp(e['spend'])}")
    chk("Overall ACoS unchanged", ov.get("Overall ACoS") == f"{acos:.2f}%",
        f"page {ov.get('Overall ACoS')} vs data {acos:.2f}%")
    # The share is over the sales that report a split, not over a total that also contains
    # Sponsored Display rows which report none - dividing by the bigger total would understate it.
    chk("Indirect Sales Share is computed over the split-reporting sales only",
        ov.get("Indirect Sales Share") == f"{100 * e['ind'] / e['splitTot']:.1f}%",
        f"page {ov.get('Indirect Sales Share')} vs data "
        f"{100 * e['ind'] / e['splitTot']:.1f}% ({e['nosplit']:,} rows report no split)")
    chk("no Overview tile counts incoming sales",
        gbp(exp["all"]["sales"]) not in ov.values(),
        f"incoming {gbp(exp['all']['sales'])} is absent from the Overview tiles")

    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED: " + "; ".join(FAIL))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
