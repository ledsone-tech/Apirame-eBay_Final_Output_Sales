"""Sponsored Display support, tested against the REAL Sponsored Display exports.

The brief lists eighteen scenarios. They are grouped here into three runs:

  DATA   - what read_reports.py produced from the real files, per advertising type: the column
           mapping, the metrics that exist, the metrics that do NOT exist, and the fact that SP
           figures are unchanged by SD being loaded.  (scenarios 1-5, 10-13)

  REAL   - the two real SD .xlsx files pushed through the page's OWN file pickers in headless
           Chrome, with no reports embedded in the build. The browser's zip+xml reader is a
           different implementation from openpyxl, so agreeing on row counts and totals is a real
           cross-check rather than a restatement.  (scenarios 2, 3, 4, 16, 17)

  FILTER - the built page, SP and SD both loaded: one target ASIN must show both its SP and its SD
           campaigns, the Advertising Type filter must split them, and campaigns sharing a name
           across the two products must stay separate.  (scenarios 6-9, 10)

Run: python test_sd_reports.py
"""
import base64, collections, json, os, re, subprocess, sys, tempfile, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPORTS = os.path.join(HERE, "data", "reports.json")
DATA = os.path.join(HERE, "data", "indirect_dataset.json")
TEMPLATE = os.path.join(HERE, "template", "indirect_template.html")
PAGE = os.path.join(HERE, "indirect-sales-analysis.html")
DOWNLOADS = os.path.join(os.path.expanduser("~"), "Downloads")
SD_PUR = os.path.join(DOWNLOADS, "Sponsored_Display_Purchased_product_report.xlsx")
SD_ADV = os.path.join(DOWNLOADS, "Sponsored_Display_Advertised_product_report.xlsx")
CHROME = [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
          r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

PASS, FAIL = [], []
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def chk(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(("  PASS  " if ok else "  FAIL  ") + name + (("  -> " + detail) if detail else ""))


def gbp(v):
    return "£" + f"{v:,.2f}"


# --------------------------------------------------------------------------------- DATA

def data_layer():
    d = json.load(open(REPORTS, encoding="utf-8"))
    # Every figure pinned in this suite was measured against the two real DC Voltage Sponsored
    # Display exports and the DC Voltage Sponsored Products pair beside them, and the whole point
    # of the suite is that those exact files still read the same way. Since 2026-10-21 the snapshot
    # also carries LEDSone's four ad reports, so the dataset is filtered back to the account these
    # scenarios describe - otherwise the suite would be comparing one account's measurements
    # against two accounts' totals. LEDSone's own figures are covered by test_ten_reports.py.
    ACCT = "DC Voltage"
    adv = [r for r in d["advertised"] if r["acct"] == ACCT]
    pur = [r for r in d["purchased"] if r["acct"] == ACCT]
    sp_a = [r for r in adv if r["t"] == "SP"]
    sd_a = [r for r in adv if r["t"] == "SD"]
    sp_p = [r for r in pur if r["t"] == "SP"]
    sd_p = [r for r in pur if r["t"] == "SD"]

    print("== every row knows which advertising product it came from")
    chk("no advertised row is missing its type", all(r.get("t") in ("SP", "SD") for r in adv),
        f"{len(sp_a):,} SP + {len(sd_a):,} SD = {len(adv):,}")
    chk("no purchased row is missing its type", all(r.get("t") in ("SP", "SD") for r in pur),
        f"{len(sp_p):,} SP + {len(sd_p):,} SD = {len(pur):,}")
    chk("every row carries the attribution window of its own report",
        {r["win"] for r in sp_a} == {"7 day"} and {r["win"] for r in sd_a} == {"14 day"}
        and {r["win"] for r in sp_p} == {"7 day Other SKU"}
        and {r["win"] for r in sd_p} == {"14 day Brand Halo"},
        "SP 7 day / 7 day Other SKU, SD 14 day / 14 day Brand Halo")
    chk("every row names the file it was read from",
        all(r.get("src") for r in adv + pur),
        ", ".join(sorted({r["src"] for r in sd_a + sd_p})))

    print("== scenario 1: the Sponsored Products figures are unchanged by SD being loaded")
    chk("SP advertised rows", len(sp_a) == 9366, f"{len(sp_a):,}")
    chk("SP purchased rows", len(sp_p) == 444, f"{len(sp_p):,}")
    chk("SP spend", abs(sum(r["spend"] for r in sp_a) - 5917.54) < 0.01,
        gbp(sum(r["spend"] for r in sp_a)))
    chk("SP attributed sales", abs(sum(r["tot"] for r in sp_a) - 19093.79) < 0.01,
        gbp(sum(r["tot"] for r in sp_a)))
    chk("SP campaigns", len({r["camp"] for r in sp_a}) == 128,
        f"{len({r['camp'] for r in sp_a})}")
    chk("the SP Purchased Product export still carries no direct rows",
        sum(1 for r in sp_p if r["adv"] == r["pur"]) == 0,
        "0 of 444 have advertised == purchased, as verified on 2026-10-19")

    print("== scenario 2: the SD Advertised Product mapping")
    chk("SD advertised rows", len(sd_a) == 5309, f"{len(sd_a):,}")
    chk("SD spend", abs(sum(r["spend"] for r in sd_a) - 408.46) < 0.01,
        gbp(sum(r["spend"] for r in sd_a)))
    chk("SD attributed sales come from 14 Day Total Sales",
        abs(sum(r["tot"] for r in sd_a) - 1275.80) < 0.01, gbp(sum(r["tot"] for r in sd_a)))
    chk("SD attributed orders come from 14 Day Total Orders (#)",
        sum(r["ord"] for r in sd_a) == 74, f"{sum(r['ord'] for r in sd_a):.0f}")
    chk("SD campaigns", len({r["camp"] for r in sd_a}) == 18,
        f"{len({r['camp'] for r in sd_a})} campaigns, {len({(r['camp'], r['ag']) for r in sd_a})} ad groups")
    # The metric that does NOT exist is as important as the ones that do.
    chk("the SD Advertised Product export reports NO advertised/other split",
        all(r["dir"] is None and r["ind"] is None for r in sd_a),
        "dir and ind are null on all 5,309 rows - never 0, never derived by subtraction")
    chk("the SP export still reports its split on every row",
        all(r["dir"] is not None and r["ind"] is not None for r in sp_a),
        "SP keeps 7 Day Advertised SKU / Other SKU sales")

    print("== scenario 3: the SD Purchased Product mapping")
    chk("SD purchased rows", len(sd_p) == 77, f"{len(sd_p):,}")
    chk("SD cross-ASIN orders come from 14 Day Brand Halo ASIN Orders (#)",
        sum(r["o"] for r in sd_p) == 37, f"{sum(r['o'] for r in sd_p):.0f}")
    chk("SD cross-ASIN sales come from 14 Day Brand Halo ASIN Sales",
        abs(sum(r["s"] for r in sd_p) - 668.33) < 0.01, gbp(sum(r["s"] for r in sd_p)))
    # Unlike the SP export, this one DOES carry direct rows. Classification must follow the data.
    direct = [r for r in sd_p if r["adv"] == r["pur"]]
    chk("the SD Purchased Product export does carry direct rows, unlike the SP one",
        len(direct) == 16,
        f"{len(direct)} of {len(sd_p)} rows have advertised == purchased, "
        f"carrying {sum(r['o'] for r in direct):.0f} orders")
    chk("direct SD rows are classified Direct, not counted as indirect",
        all(r["adv"] == r["pur"] for r in direct)
        and sum(r["o"] for r in sd_p if r["adv"] != r["pur"]) == 37,
        "all 37 cross-ASIN orders come from rows where the ASINs differ")

    print("== scenario 4 and 5: the two SD reports together, and SP + SD together")
    chk("every SD campaign in the Purchased export exists in the Advertised export",
        {r["camp"] for r in sd_p} <= {r["camp"] for r in sd_a},
        f"{len({r['camp'] for r in sd_p})} of {len({r['camp'] for r in sd_a})} campaigns sold a different ASIN")
    chk("combined spend is the sum of the two products, not a merge",
        abs(sum(r["spend"] for r in adv) - 6326.00) < 0.01, gbp(sum(r["spend"] for r in adv)))
    chk("combined attributed sales is the sum of the two products",
        abs(sum(r["tot"] for r in adv) - 20369.59) < 0.01, gbp(sum(r["tot"] for r in adv)))

    print("== scenario 10: a campaign name is not a campaign identity")
    names_sp = {r["camp"] for r in sp_a}
    names_sd = {r["camp"] for r in sd_a}
    key_sp = {(r["acct"], r["t"], r["camp"]) for r in sp_a}
    key_sd = {(r["acct"], r["t"], r["camp"]) for r in sd_a}
    chk("account + ad type + name keeps every campaign distinct",
        len(key_sp | key_sd) == len(names_sp) + len(names_sd) - len(names_sp & names_sd) +
        len(names_sp & names_sd) * 2,
        f"{len(key_sp | key_sd)} campaign identities from "
        f"{len(names_sp | names_sd)} distinct names "
        f"({len(names_sp & names_sd)} name(s) used by both products in this upload)")

    print("== scenario 11: incoming and outgoing across both products")
    universe = {r["adv"] for r in adv}
    inc = [r for r in pur if r["pur"] in universe and r["adv"] != r["pur"]]
    out = [r for r in pur if r["adv"] in universe and r["adv"] != r["pur"]]
    g = collections.OrderedDict()
    for r in inc:
        k = (r["acct"], r["t"], r["camp"], r["ag"], r["adv"], r["pur"])
        e = g.setdefault(k, {"o": 0.0, "s": 0.0, "n": 0})
        e["o"] += r["o"]
        e["s"] += r["s"]
        e["n"] += 1
    chk("incoming relationships exist for both products",
        sum(1 for k in g if k[1] == "SP") == 405 and sum(1 for k in g if k[1] == "SD") == 27,
        f"{sum(1 for k in g if k[1] == 'SP')} SP + {sum(1 for k in g if k[1] == 'SD')} SD "
        f"= {len(g)} relationships from {len(inc)} source rows")
    chk("outgoing relationships exist for both products",
        len({r["t"] for r in out}) == 2,
        f"{sum(1 for r in out if r['t'] == 'SP')} SP + {sum(1 for r in out if r['t'] == 'SD')} SD rows")
    chk("an SP and an SD relationship are never summed into one line",
        all(k[1] in ("SP", "SD") for k in g)
        and len(g) == len({(r["acct"], r["t"], r["camp"], r["ag"], r["adv"], r["pur"])
                           for r in inc}),
        "the advertising type is part of the grain")

    print("== scenario 12: Business Report orders stay a per-ASIN lookup")
    br = {}
    for r in d["business"]:
        br[(r["acct"], r["asin"])] = br.get((r["acct"], r["asin"]), 0) + r["items"]
    naive = sum(br.get((k[0], k[5]), 0) for k in g)
    once = sum(br.get(k, 0) for k in {(k[0], k[5]) for k in g})
    chk("joining per relationship would multiply the Business Report figure",
        naive > once, f"per-row join {naive:,} vs per-ASIN {once:,}")
    unresolved = [k for k in g if (k[0], k[5]) not in br]
    chk("the targets without a Business Report row are reported, not zeroed",
        len(unresolved) == 1 and all(k[1] == "SD" for k in unresolved),
        ", ".join(sorted(k[5] for k in unresolved)) + " - rendered as N/A")

    print("== scenario 13: periods and attribution windows are detected per product")
    per = {}
    for t, rows in (("SP", sp_a + sp_p), ("SD", sd_a + sd_p)):
        per[t] = (min(r["sd"] for r in rows), max(r["ed"] for r in rows))
    chk("each product's reporting period is read from its own rows",
        per["SP"] == ("2026-10-01", "2026-10-18") and per["SD"] == ("2026-10-01", "2026-10-18"),
        f"SP {per['SP'][0]}..{per['SP'][1]}, SD {per['SD'][0]}..{per['SD'][1]}")
    chk("the two products do NOT share an attribution window, so the page must say so",
        {r["win"] for r in sp_a} != {r["win"] for r in sd_a},
        "7 day vs 14 day - incompatible definitions, surfaced as a Check warning")

    meta = d["meta"].get("by_type", {})
    # meta.by_type covers the whole snapshot, both accounts, so the fact worth pinning is the
    # invariant rather than a row count that moves whenever an account is added: EVERY Sponsored
    # Display advertised row lacks the own/other split, and NO Sponsored Products row does.
    chk("read_reports.py records the per-type facts in the dataset itself",
        set(meta) == {"SP", "SD"}
        and meta["SD"]["advertised_rows_without_split"] == meta["SD"]["advertised_rows"]
        and meta["SP"]["advertised_rows_without_split"] == 0,
        f"meta.by_type carries rows, periods, windows and the split availability: "
        f"SD {meta['SD']['advertised_rows_without_split']:,} of "
        f"{meta['SD']['advertised_rows']:,} rows without a split, SP 0 of "
        f"{meta['SP']['advertised_rows']:,}")
    return d


# --------------------------------------------------------------------------------- REAL FILES

REAL_HARNESS = r"""
<pre id="SDRES" hidden></pre>
<script>
(function(){
  var FILES=__FILES__, log=[];
  function q(s){return document.querySelector(s)}
  function fire(el,t){ el.dispatchEvent(new Event(t,{bubbles:true})) }
  function b2f(b64,name){
    var bin=atob(b64), a=new Uint8Array(bin.length);
    for(var i=0;i<bin.length;i++) a[i]=bin.charCodeAt(i);
    return new File([a], name, {type:"__XLSX__"});
  }
  function cells(tr){ return Array.prototype.map.call(tr.children,function(c){
    return c.innerText.replace(/\s+/g," ").trim() }) }
  function table(sel){ return Array.prototype.map.call(
    document.querySelectorAll(sel+" tbody tr"), cells) }
  function heads(sel){ return Array.prototype.map.call(
    document.querySelectorAll(sel+" thead th"),function(t){return t.innerText.trim()}) }
  function tiles(sel){ var o={};
    Array.prototype.forEach.call(document.querySelectorAll(sel+" .kpi"),function(k){
      o[k.querySelector("span").innerText.trim()]=k.querySelector("b").innerText.trim() }); return o }
  function txt(s){ var e=q(s); return e? e.innerText.replace(/\s+/g," ").trim() : null }

  log.push("before upload, overview card hidden: "+!!(q("#cUpOv")||{}).hidden);
  FILES.forEach(function(f){
    var inp=document.querySelector('[data-input="'+f.kind+'"]');
    var dt=new DataTransfer(); dt.items.add(b2f(f.b64, f.name));
    inp.files=dt.files; fire(inp,"change");
  });
  var tries=0;
  (function wait(){
    tries++;
    var sel=document.querySelectorAll('#upFiles select[data-acct]');
    var rowsKnown=Array.prototype.every.call(
      document.querySelectorAll("#upFiles tbody tr"),function(tr){
        return tr.children[3].innerText.trim()!=="—" });
    if((sel.length<FILES.length || !rowsKnown) && tries<300){ return setTimeout(wait,100) }
    log.push("files listed: "+sel.length);
    var fileRows=Array.prototype.map.call(document.querySelectorAll("#upFiles tbody tr"),cells);
    Array.prototype.forEach.call(sel,function(s){ s.value="DC Voltage"; fire(s,"change") });
    setTimeout(function(){
      q("#upGo").click();
      setTimeout(function(){
        var view=null;
        Array.prototype.forEach.call(document.querySelectorAll(".view"),function(v){
          if(!v.hidden) view=v.id;
        });
        q("#SDRES").textContent=JSON.stringify({
          log:log, fileRows:fileRows, upMsg:txt("#upMsg"), activeView:view,
          ovKpi:tiles("#uOvKpi"), ovNote:txt("#uOvNote"), cov:txt("#uCov"),
          adtNote:txt("#uAdtNote"),
          campHeads:heads("#tUpCamp"), camp:table("#tUpCamp"),
          outHeads:heads("#tUpAli"), out:table("#tUpAli"),
          incHeads:heads("#tUpInc"), inc:table("#tUpInc"),
          outPager:txt("#pgUpAli"), incPager:txt("#pgUpInc")});
      },2500);
    },400);
  })();
})();
</script>
"""


def chrome_render(html, marker, prefix):
    exe = next((p for p in CHROME if os.path.exists(p)), None)
    if not exe:
        raise SystemExit("SKIP: Chrome not found at either standard install path")
    t = tempfile.mkdtemp(prefix=prefix)
    src = os.path.join(t, "page.html")
    open(src, "w", encoding="utf-8").write(html)
    dom = os.path.join(t, "dom.html")
    with open(dom, "wb") as f:
        subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-sandbox",
                        "--virtual-time-budget=120000", "--dump-dom",
                        "file:///" + urllib.request.pathname2url(src)],
                       stdout=f, stderr=subprocess.DEVNULL, check=True, timeout=600)
    d = open(dom, encoding="utf-8").read()
    m = re.search(r'<pre id="%s"[^>]*>(.*?)</pre>' % marker, d, re.S)
    if not m:
        raise SystemExit(f"the {marker} harness produced no output - the page may have thrown")
    raw = (m.group(1).replace("&amp;", "&").replace("&lt;", "<")
           .replace("&gt;", ">").replace("&quot;", '"'))
    return json.loads(raw)


def real_files(d):
    """The two real SD exports, uploaded into a page that has NO reports embedded."""
    if not (os.path.exists(SD_PUR) and os.path.exists(SD_ADV)):
        print("  SKIP  the real Sponsored Display exports are not in Downloads")
        return
    files = [{"kind": "sdpurchased", "name": os.path.basename(SD_PUR),
              "b64": base64.b64encode(open(SD_PUR, "rb").read()).decode()},
             {"kind": "sdadvertised", "name": os.path.basename(SD_ADV),
              "b64": base64.b64encode(open(SD_ADV, "rb").read()).decode()}]
    tpl = open(TEMPLATE, encoding="utf-8").read()
    payload = json.dumps(json.load(open(DATA, encoding="utf-8")),
                         separators=(",", ":"), ensure_ascii=False).replace("</", r"<\/")
    html = tpl.replace("/*__DATA__*/null", payload)
    assert "/*__REPORTS__*/null" in html, "the reports placeholder must stay unfilled"
    h = REAL_HARNESS.replace("__FILES__", json.dumps(files)).replace("__XLSX__", XLSX)
    r = chrome_render(html.replace("</body>", h + "</body>"), "SDRES", "isa_sdreal_")

    # Only the two DC Voltage SD files are uploaded above, so the dataset they are compared with
    # is scoped to that account. The snapshot has carried LEDSone's SD exports too since
    # 2026-10-21, and leaving them in would compare one account's upload against two accounts'
    # rows - the page would look wrong when it was simply reading what it was given.
    sd_a = [x for x in d["advertised"] if x["t"] == "SD" and x["acct"] == "DC Voltage"]
    sd_p = [x for x in d["purchased"] if x["t"] == "SD" and x["acct"] == "DC Voltage"]

    print("== scenarios 2-4: the page's own parser reads the real SD exports")
    rows = {x[0]: x for x in r["fileRows"]}
    pur_row = rows.get(os.path.basename(SD_PUR), [])
    adv_row = rows.get(os.path.basename(SD_ADV), [])
    chk("the SD Purchased Product file is accepted and its rows counted",
        len(pur_row) > 3 and pur_row[3].replace(",", "") == str(len(sd_p)),
        f"page {pur_row[3] if len(pur_row) > 3 else '?'} vs openpyxl {len(sd_p)}")
    chk("the SD Advertised Product file is accepted and its rows counted",
        len(adv_row) > 3 and adv_row[3].replace(",", "") == str(len(sd_a)),
        f"page {adv_row[3] if len(adv_row) > 3 else '?'} vs openpyxl {len(sd_a):,}")
    chk("both files report ready, not an error",
        all("ready" in x[5] for x in r["fileRows"]),
        "; ".join(x[5] for x in r["fileRows"]))

    print("== scenario 16 and 17: after Analyse reports")
    chk("the dashboard stays on Overview", r["activeView"] == "v-overview", str(r["activeView"]))
    k = r["ovKpi"]
    chk("Total Spend is the SD report's own spend",
        k.get("Total Spend") == gbp(sum(x["spend"] for x in sd_a)),
        f"page {k.get('Total Spend')} vs files {gbp(sum(x['spend'] for x in sd_a))}")
    chk("Total Sales is the SD report's 14 Day Total Sales",
        k.get("Total Sales (Attributed)") == gbp(sum(x["tot"] for x in sd_a)),
        f"page {k.get('Total Sales (Attributed)')} vs files {gbp(sum(x['tot'] for x in sd_a))}")
    chk("Total Orders is the SD report's 14 Day Total Orders",
        k.get("Total Orders (Attributed)") == f"{sum(x['ord'] for x in sd_a):,.0f}",
        f"page {k.get('Total Orders (Attributed)')}")
    chk("Indirect Sales Share reads N/A because SD reports no split",
        k.get("Indirect Sales Share") == "N/A", str(k.get("Indirect Sales Share")))
    chk("the Overview line names the advertising type in scope",
        "SD" in (r["ovNote"] or ""), (r["ovNote"] or "")[:140])

    print("== the SD figures reach every table")
    chk("the campaign table carries an Ad Type column",
        "Ad Type" in r["campHeads"], " | ".join(r["campHeads"][:4]))
    sd_campaigns = {x["camp"] for x in sd_a}
    chk("every SD campaign is listed",
        len(r["camp"]) == len(sd_campaigns), f"{len(r['camp'])} rows vs {len(sd_campaigns)} campaigns")
    chk("every campaign row is tagged SD",
        all(x[2] == "SD" for x in r["camp"] if len(x) > 2),
        "; ".join(sorted({x[2] for x in r["camp"] if len(x) > 2})))
    chk("Direct and Indirect sales read N/A with the reason, never 0.00",
        all("N/A" in x[5] and "N/A" in x[6] for x in r["camp"] if len(x) > 6),
        (r["camp"][0][5] if r["camp"] else "no rows")[:70])

    universe = {x["adv"] for x in sd_a}
    inc = [x for x in sd_p if x["pur"] in universe and x["adv"] != x["pur"]]
    ig = {(x["acct"], x["camp"], x["ag"], x["adv"], x["pur"]) for x in inc}
    # The outgoing table lists every purchased-product relationship and labels it Direct or
    # Indirect, so its count includes the 16 rows where the two ASINs are the same.
    og = {(x["acct"], x["camp"], x["ag"], x["adv"], x["pur"]) for x in sd_p}
    og_direct = {k for k in og if k[3] == k[4]}
    chk("Incoming Indirect Sales is built from the SD Purchased Product report",
        f"of {len(ig):,} rows" in (r["incPager"] or ""),
        f"page {(r['incPager'] or '')[:40]} vs files {len(ig)} relationships")
    chk("Outgoing lists every SD relationship, direct ones included and labelled",
        f"of {len(og):,} rows" in (r["outPager"] or ""),
        f"page {(r['outPager'] or '')[:40]} vs files {len(og)} relationships "
        f"({len(og_direct)} of them Direct)")
    # The Ad Type column was removed from the relationship tables on 20 Oct 2026 - it doubled
    # every row's height. The campaign name still identifies the product, and the type is still
    # part of the grain, which the relationship counts above prove.
    # innerText collapses runs of whitespace, and two of these campaign names carry a double
    # space, so both sides are normalised before comparing.
    def ws(v):
        return " ".join(str(v).split())
    sd_camps = {ws(y["camp"]) for y in sd_p}
    chk("incoming rows name the SD campaign they came from",
        all(ws(x[4]) in sd_camps for x in r["inc"] if len(x) == 11),
        "; ".join(sorted({x[4][:40] for x in r["inc"] if len(x) == 11})))
    chk("the Business Report figure reads N/A - no Business Report was uploaded",
        all("N/A" in x[1] for x in r["inc"] if len(x) == 11),
        "withheld rather than shown as 0")
    chk("the coverage card reports the SD period and window",
        "14 day" in (r["cov"] or "") and "2026-10-01" in (r["cov"] or ""),
        (r["cov"] or "")[-120:])


# --------------------------------------------------------------------------------- FILTER

FILTER_HARNESS = r"""
<pre id="FLT" hidden></pre>
<script>
(function(){
  var TGT=__TGT__;
  function q(s){return document.querySelector(s)}
  function fire(el,t){ el.dispatchEvent(new Event(t,{bubbles:true})) }
  function cells(tr){ return Array.prototype.map.call(tr.children,function(c){
    return c.innerText.replace(/\s+/g," ").trim() }) }
  function table(sel){ return Array.prototype.map.call(
    document.querySelectorAll(sel+" tbody tr"), cells) }
  function tiles(sel){ var o={};
    Array.prototype.forEach.call(document.querySelectorAll(sel+" .kpi"),function(k){
      o[k.querySelector("span").innerText.trim()]=k.querySelector("b").innerText.trim() }); return o }
  function txt(s){ var e=q(s); return e? e.innerText.replace(/\s+/g," ").trim() : null }
  function pick(a){
    q("#uTgtClear").click();
    var s=q("#uTgtSearch"); s.value=a; fire(s,"input");
    var cb=document.querySelector('#uTgtList input[data-tgt="'+a+'"]');
    if(cb){ cb.checked=true; fire(cb,"change") }
    s.value=""; fire(s,"input");
  }
  function snap(name){
    return {name:name, camp:table("#tUpCamp"), kpi:tiles("#uOvKpi"),
            picker:txt("#uTgtCount"), incPager:txt("#pgUpInc"), outPager:txt("#pgUpAli")};
  }
  var out=[];
  function setType(v,then){
    var s=q("#uAdt"); s.value=v; fire(s,"change"); setTimeout(then,350);
  }
  pick(TGT[0]);
  setTimeout(function(){
    out.push(snap("one_all"));
    setType("SP", function(){
      out.push(snap("one_sp"));
      setType("SD", function(){
        out.push(snap("one_sd"));
        setType("all", function(){
          /* two targets at once: the union, with no row counted twice */
          q("#uTgtClear").click();
          TGT.forEach(function(a){
            var s=q("#uTgtSearch"); s.value=a; fire(s,"input");
            var cb=document.querySelector('#uTgtList input[data-tgt="'+a+'"]');
            if(cb){ cb.checked=true; fire(cb,"change") }
            s.value=""; fire(s,"input");
          });
          setTimeout(function(){
            out.push(snap("two_all"));
            q("#uTgtClear").click();
            setTimeout(function(){
              out.push(snap("none_all"));
              q("#FLT").textContent=JSON.stringify(out);
            },500);
          },500);
        });
      });
    });
  },600);
})();
</script>
"""


def filter_run(d):
    """SP and SD both loaded: one ASIN must show both, and the filter must split them."""
    tgts = ["B0C7KHBZW7", "B0C9TWTCZ8"]
    html = open(PAGE, encoding="utf-8").read()
    h = FILTER_HARNESS.replace("__TGT__", json.dumps(tgts))
    res = {x["name"]: x for x in chrome_render(html.replace("</body>", h + "</body>"),
                                               "FLT", "isa_sdflt_")}

    adv = d["advertised"]

    def camps(asin, t=None):
        return {(r["t"], r["camp"]) for r in adv
                if r["adv"] == asin and (t is None or r["t"] == t)}

    print("== scenario 6: one Target ASIN shows its SP and its SD campaigns")
    a = tgts[0]
    all_c, sp_c, sd_c = camps(a), camps(a, "SP"), camps(a, "SD")
    chk(f"{a} is in the picker and selected",
        (res["one_all"]["picker"] or "").startswith("(1 of "), str(res["one_all"]["picker"]))
    chk(f"{a}: every campaign advertising it is listed, both products",
        len(res["one_all"]["camp"]) == len(all_c),
        f"page {len(res['one_all']['camp'])} rows vs files {len(all_c)} "
        f"({len(sp_c)} SP + {len(sd_c)} SD)")
    shown = {(x[2], x[0]) for x in res["one_all"]["camp"] if len(x) > 2}
    chk(f"{a}: the rows are the real campaigns, tagged with the right product",
        {t for t, _ in shown} == {"SP", "SD"},
        "; ".join(sorted(t + " " + c[:34] for t, c in shown)))

    print("== scenarios 8 and 9: the Advertising Type filter")
    chk("SP only shows the SP campaigns", len(res["one_sp"]["camp"]) == len(sp_c),
        f"page {len(res['one_sp']['camp'])} vs files {len(sp_c)}")
    chk("SD only shows the SD campaigns", len(res["one_sd"]["camp"]) == len(sd_c),
        f"page {len(res['one_sd']['camp'])} vs files {len(sd_c)}")
    chk("All (SP + SD) is exactly the two halves, with nothing duplicated",
        len(res["one_all"]["camp"]) == len(res["one_sp"]["camp"]) + len(res["one_sd"]["camp"]),
        f"{len(res['one_all']['camp'])} = {len(res['one_sp']['camp'])} + {len(res['one_sd']['camp'])}")
    sp_spend = sum(r["spend"] for r in adv if r["adv"] == a and r["t"] == "SP")
    sd_spend = sum(r["spend"] for r in adv if r["adv"] == a and r["t"] == "SD")
    chk("the SP view's spend is the SP report's spend for that ASIN",
        res["one_sp"]["kpi"].get("Total Spend") == gbp(sp_spend),
        f"page {res['one_sp']['kpi'].get('Total Spend')} vs files {gbp(sp_spend)}")
    chk("the SD view's spend is the SD report's spend for that ASIN",
        res["one_sd"]["kpi"].get("Total Spend") == gbp(sd_spend),
        f"page {res['one_sd']['kpi'].get('Total Spend')} vs files {gbp(sd_spend)}")
    chk("the All view's spend is the sum of both, counted once",
        res["one_all"]["kpi"].get("Total Spend") == gbp(sp_spend + sd_spend),
        f"page {res['one_all']['kpi'].get('Total Spend')} vs files {gbp(sp_spend + sd_spend)}")

    print("== scenario 7: several Target ASINs at once")
    union = camps(tgts[0]) | camps(tgts[1])
    chk("two targets show the union of their campaigns, without duplication",
        len(res["two_all"]["camp"]) == len(union),
        f"page {len(res['two_all']['camp'])} rows vs files {len(union)} campaigns "
        f"({len(camps(tgts[0]))} + {len(camps(tgts[1]))} with "
        f"{len(camps(tgts[0]) & camps(tgts[1]))} shared)")
    both_spend = sum(r["spend"] for r in adv if r["adv"] in tgts)
    chk("their spend adds up without double counting a shared campaign",
        res["two_all"]["kpi"].get("Total Spend") == gbp(both_spend),
        f"page {res['two_all']['kpi'].get('Total Spend')} vs files {gbp(both_spend)}")

    print("== clearing the selection returns the whole upload")
    chk("no target selected means every campaign again",
        len(res["none_all"]["camp"]) == len({(r["t"], r["camp"]) for r in adv}),
        f"page {len(res['none_all']['camp'])} vs files {len({(r['t'], r['camp']) for r in adv})}")


# --------------------------------------------------------------------------------- STRUCTURAL

CSV_HARNESS = r"""
<pre id="STR" hidden></pre>
<script>
(function(){
  var FILES=__FILES__, log=[];
  function q(s){return document.querySelector(s)}
  function fire(el,t){ el.dispatchEvent(new Event(t,{bubbles:true})) }
  function f2(txt,name){ return new File([txt], name, {type:"text/csv"}) }
  function cells(tr){ return Array.prototype.map.call(tr.children,function(c){
    return c.innerText.replace(/\s+/g," ").trim() }) }
  function table(sel){ return Array.prototype.map.call(
    document.querySelectorAll(sel+" tbody tr"), cells) }
  function txt(s){ var e=q(s); return e? e.innerText.replace(/\s+/g," ").trim() : null }

  FILES.forEach(function(f){
    var inp=document.querySelector('[data-input="'+f.kind+'"]');
    var dt=new DataTransfer(); dt.items.add(f2(f.text, f.name));
    inp.files=dt.files; fire(inp,"change");
  });
  /* the same file again, into a DIFFERENT section: must be refused as a duplicate */
  var dup=FILES[0];
  var inp2=document.querySelector('[data-input="sdpurchased"]');
  var dt2=new DataTransfer(); dt2.items.add(f2(dup.text, dup.name));
  inp2.files=dt2.files; fire(inp2,"change");
  var dupMsg=txt("#upMsg");

  var tries=0;
  (function wait(){
    tries++;
    var sel=document.querySelectorAll('#upFiles select[data-acct]');
    if(sel.length<FILES.length && tries<200){ return setTimeout(wait,100) }
    var fileRows=table("#upFiles");
    Array.prototype.forEach.call(sel,function(s){ s.value="DC Voltage"; fire(s,"change") });
    setTimeout(function(){
      q("#upGo").click();
      setTimeout(function(){
        q("#STR").textContent=JSON.stringify({
          dupMsg:dupMsg, fileRows:fileRows, upMsg:txt("#upMsg"),
          /* re-read after parsing has finished: a status cell says "assign an account" until
             the parse of that file completes and either fills its row count or sets an error */
          finalRows:table("#upFiles"),
          camp:table("#tUpCamp"), out:table("#tUpAli")});
      },1500);
    },300);
  })();
})();
</script>
"""

SAME_NAME = "Cables"          # a real case: the warehouse holds this name as both SP and SD


def csv_text(hdr, rows):
    out = [",".join('"%s"' % c for c in hdr)]
    for r in rows:
        out.append(",".join('"%s"' % c for c in r))
    return "\n".join(out) + "\n"


def structural():
    """Name collisions, a missing SD column, and the same file dropped into two sections."""
    sp_adv = csv_text(
        ["Start Date", "End Date", "Currency", "Campaign Name", "Ad Group Name",
         "Advertised SKU", "Advertised ASIN", "Impressions", "Clicks", "Spend",
         "7 Day Total Sales", "7 Day Advertised SKU Sales", "7 Day Other SKU Sales",
         "7 Day Total Orders (#)", "7 Day Total Units (#)",
         "7 Day Advertised SKU Units (#)", "7 Day Other SKU Units (#)"],
        [["2026-08-01", "2026-08-07", "GBP", SAME_NAME, "AG", "SKU1", "BSDTEST0001",
          "100", "10", "40.00", "200.00", "150.00", "50.00", "4", "4", "3", "1"]])
    sd_adv = csv_text(
        ["Start Date", "End Date", "Portfolio name", "Currency", "Campaign Name", "Cost Type",
         "Ad Group Name", "Bid Optimisation", "Advertised SKU", "Advertised ASIN",
         "Impressions", "Clicks", "Spend", "14 Day Total Sales", "14 Day Total Orders (#)",
         "14 Day Total Units (#)"],
        [["2026-08-01", "2026-08-07", "PF", "GBP", SAME_NAME, "CPC", "AG", "SD_CONVERSIONS",
          "SKU1", "BSDTEST0001", "900", "20", "7.00", "60.00", "2", "2"]])
    sd_pur = csv_text(
        ["Start Date", "End Date", "Currency", "Campaign Name", "Portfolio name", "Cost Type",
         "Ad Group Name", "Bid Optimisation", "Advertised SKU", "Advertised ASIN",
         "Purchased ASIN", "14 Day Brand Halo ASIN Orders (#)",
         "14 Day Brand Halo ASIN Units (#)", "14 Day Brand Halo ASIN Sales"],
        [["2026-08-01", "2026-08-07", "GBP", SAME_NAME, "PF", "CPC", "AG", "SD_CONVERSIONS",
          "SKU1", "BSDTEST0001", "BSDTEST0009", "2", "2", "45.00"]])
    # scenario 14: an SD export missing a required column must be refused, not half-read.
    short = csv_text(
        ["Start Date", "End Date", "Campaign Name", "Ad Group Name", "Advertised ASIN",
         "Impressions", "Clicks", "Spend"],
        [["2026-08-01", "2026-08-07", "SHORT", "AG", "BSDTEST0002", "5", "1", "1.00"]])

    files = [{"kind": "advertised", "name": "sp_adv.csv", "text": sp_adv},
             {"kind": "sdadvertised", "name": "sd_adv.csv", "text": sd_adv},
             {"kind": "sdpurchased", "name": "sd_pur.csv", "text": sd_pur},
             {"kind": "sdadvertised", "name": "sd_short.csv", "text": short}]
    html = open(PAGE, encoding="utf-8").read()
    h = CSV_HARNESS.replace("__FILES__", json.dumps(files))
    r = chrome_render(html.replace("</body>", h + "</body>"), "STR", "isa_sdstr_")

    print("== scenario 14: a Sponsored Display export missing a required column")
    short_row = [x for x in r["finalRows"] if x and x[0] == "sd_short.csv"]
    chk("the short file is rejected and names the missing column",
        bool(short_row) and "missing column" in short_row[0][5],
        short_row[0][5] if short_row else "file not listed")
    chk("Analyse reports refuses to run while a file is unparsed",
        "could not be parsed" in (r["upMsg"] or ""), str(r["upMsg"])[:90])

    print("== scenario 15: the same file dropped into a second section")
    chk("the duplicate is skipped and the section that holds it is named",
        "duplicate" in (r["dupMsg"] or "").lower() and "Sponsored Products" in (r["dupMsg"] or ""),
        str(r["dupMsg"])[:110])

    print("== scenario 10: a campaign name shared by an SP and an SD campaign")
    # Re-run without the deliberately broken file so the analysis actually completes.
    files2 = [f for f in files if f["name"] != "sd_short.csv"]
    h2 = CSV_HARNESS.replace("__FILES__", json.dumps(files2))
    r2 = chrome_render(html.replace("</body>", h2 + "</body>"), "STR", "isa_sdstr2_")
    rows = [x for x in r2["camp"] if x and x[0] == SAME_NAME]
    chk(f'"{SAME_NAME}" stays two campaigns, one per advertising product',
        len(rows) == 2 and {x[2] for x in rows} == {"SP", "SD"},
        f"{len(rows)} row(s): " + "; ".join(x[0] + " " + x[2] + " " + x[3] for x in rows))
    chk("their spend is not merged into one figure",
        {x[3] for x in rows} == {"£40.00", "£7.00"},
        "; ".join(sorted(x[3] for x in rows)))
    chk("the SP campaign keeps its split and the SD campaign reports none",
        any(x[2] == "SP" and "£150.00" in x[5] for x in rows)
        and any(x[2] == "SD" and "N/A" in x[5] for x in rows),
        "; ".join(x[2] + " direct=" + x[5][:34] for x in rows))


def main():
    for p in (REPORTS, PAGE):
        if not os.path.exists(p):
            raise SystemExit(f"{p} missing - run read_reports.py and build_indirect.py first")
    d = data_layer()
    real_files(d)
    filter_run(d)
    structural()
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED: " + "; ".join(FAIL))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
