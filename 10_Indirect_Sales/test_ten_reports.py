"""The 10 preloaded Amazon reports, the ASIN Sale Type column and the CSV exports.

Covers the brief's 16 checks. Two Chrome runs:

  Part A  the page as it opens - no upload, no interaction. Every figure is recomputed here in
          Python straight from the ten .xlsx/.csv files in Downloads, by a second implementation
          of the classification rules, and compared with what the page rendered. Reading the same
          files with a different parser and different code is the point: a fixture agreeing with
          itself proves nothing.

  Part B  a synthetic upload, to prove the preloaded snapshot is REPLACED rather than merged, that
          the exports carry the filtered rows across every page, and that a campaign name starting
          with "=" cannot execute when the CSV is opened in a spreadsheet.

Run: python test_ten_reports.py        (after read_reports.py and build_indirect.py)
"""
import json, os, re, subprocess, sys, tempfile, urllib.request, warnings

warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import read_reports as R  # noqa: E402

PAGE = os.path.join(HERE, "indirect-sales-analysis.html")
DOWNLOADS = os.path.join(os.path.expanduser("~"), "Downloads")
CHROME = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]

# The ten files the brief names, with the account each belongs to.
WANT = [
    ("LEDSone", "sdadvertised", "led-Sponsored_Display_Advertised_product_report (1).xlsx"),
    ("LEDSone", "sdpurchased", "led-Sponsored_Display_Purchased_product_report (1).xlsx"),
    ("LEDSone", "purchased", "Led-Sponsored_Products_Purchased_product_report (5).xlsx"),
    ("LEDSone", "advertised", "Led-Sponsored_Products_Advertised_product_report (3).xlsx"),
    ("LEDSone", "business", "Led-BusinessReport-19-10-2026.csv"),
    ("DC Voltage", "sdadvertised", "Sponsored_Display_Advertised_product_report.xlsx"),
    ("DC Voltage", "sdpurchased", "Sponsored_Display_Purchased_product_report.xlsx"),
    ("DC Voltage", "purchased", "Sponsored_Products_Purchased_product_report (3).xlsx"),
    ("DC Voltage", "advertised", "Sponsored_Products_Advertised_product_report.xlsx"),
    ("DC Voltage", "business", "BusinessReport-19-10-2026 (1).csv"),
]

PASS, FAIL = [], []
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def chk(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(("  PASS  " if ok else "  FAIL  ") + name + (("  -> " + detail) if detail else ""))


def near(a, b, tol=0.02):
    return a is not None and b is not None and abs(a - b) <= tol


# ----------------------------------------------------------------- the independent recomputation

def load_sources():
    """Read the ten files directly and rebuild, in Python, what the page should be showing."""
    adv, pur, bus = [], [], []
    for acct, kind, name in WANT:
        p = os.path.join(DOWNLOADS, name)
        if not os.path.exists(p):
            raise SystemExit(f"source file missing, cannot verify: {name}")
        rows = R.read_xlsx(p) if p.lower().endswith(".xlsx") else R.read_csv(p)
        spec = R.SPEC[kind]
        if spec.get("fam") == "advertised":
            for r in rows:
                a = r.get("Advertised ASIN")
                if not a:
                    continue
                adv.append({
                    "acct": acct, "t": spec["t"], "adv": str(a), "camp": str(r.get("Campaign Name") or ""),
                    "spend": R.money(r.get("Spend")), "tot": R.money(r.get(spec["tot"])),
                    "ord": int(R.money(r.get(spec["ord"]))),
                    "dir": None if spec["dir"] is None else R.money(r.get(spec["dir"])),
                    "ind": None if spec["ind"] is None else R.money(r.get(spec["ind"])),
                })
        elif spec.get("fam") == "purchased":
            for r in rows:
                a, q = r.get("Advertised ASIN"), r.get("Purchased ASIN")
                if not a or not q:
                    continue
                pur.append({
                    "acct": acct, "t": spec["t"], "adv": str(a), "pur": str(q),
                    "camp": str(r.get("Campaign Name") or ""),
                    "o": int(R.money(r.get(spec["o"]))), "s": R.money(r.get(spec["s"])),
                })
        else:
            for r in rows:
                a = r.get("(Child) ASIN")
                if a:
                    bus.append({"acct": acct, "asin": str(a),
                                "items": R.money(r.get("Total order items"))})
    return adv, pur, bus


def classify(ev):
    """The same rules as asinSaleType() in the page, written independently from them."""
    dirpos = indpos = anyna = anyknown = False
    zero = True
    for t in ("SP", "SD"):
        v = ev.get(t)
        if not v or (not v["rows"] and not v["pRows"]):
            continue
        if v["split"] > 0:
            if v["dir"] > 0:
                dirpos = True
            if v["ind"] > 0 or v["pInd"] > 0:
                indpos = True
            if v["tot"] > 0:
                zero = False
            anyknown = True
        elif v["pRows"] > 0:
            cov = v["tot"] - v["pDir"] - v["pInd"]
            if v["pDir"] > 0:
                dirpos = True
            if v["pInd"] > 0:
                indpos = True
            if v["tot"] > 0 or v["pDir"] > 0 or v["pInd"] > 0:
                zero = False
            if cov > 0.004:
                anyna = True
            anyknown = True
        elif v["tot"] > 0:
            zero = False
            anyna = True
        else:
            anyknown = True
    if not ev:
        return "N/A \u2014 No Advertising of Its Own"
    if not anyknown:
        return "N/A \u2014 Attribution Data Unavailable"
    if dirpos and indpos:
        return "Direct + Indirect"
    if dirpos:
        return "Direct Only"
    if indpos:
        return "Indirect Only"
    if zero:
        return "No Attributed Sales"
    return "N/A \u2014 Attribution Data Unavailable"


def build_expected(adv, pur):
    m = {}

    def get(a):
        return m.setdefault(a, {"spend": 0.0, "tot": 0.0, "dir": 0.0, "ind": 0.0, "ord": 0,
                                "out": 0, "inb": 0, "nosplit": 0, "ev": {}, "accts": set(),
                                "types": set()})

    def ev(e, t):
        return e["ev"].setdefault(t, {"rows": 0, "tot": 0.0, "dir": 0.0, "ind": 0.0, "split": 0,
                                      "nosplit": 0, "pDir": 0.0, "pInd": 0.0, "pRows": 0})

    for r in adv:
        e = get(r["adv"])
        e["accts"].add(r["acct"])
        e["types"].add(r["t"])
        v = ev(e, r["t"])
        v["rows"] += 1
        v["tot"] += r["tot"]
        e["spend"] += r["spend"]
        e["tot"] += r["tot"]
        e["ord"] += r["ord"]
        if r["dir"] is None or r["ind"] is None:
            e["nosplit"] += 1
            v["nosplit"] += 1
        else:
            e["dir"] += r["dir"]
            e["ind"] += r["ind"]
            v["split"] += 1
            v["dir"] += r["dir"]
            v["ind"] += r["ind"]
    for r in pur:
        o = get(r["adv"])
        o["types"].add(r["t"])
        ov = ev(o, r["t"])
        ov["pRows"] += 1
        if r["pur"] == r["adv"]:
            ov["pDir"] += r["s"]
            continue
        ov["pInd"] += r["s"]
        o["out"] += r["o"]
        e = get(r["pur"])
        e["accts"].add(r["acct"])
        e["inb"] += r["o"]
    rows = {a: e for a, e in m.items() if e["spend"] > 0 or e["inb"] > 0 or e["out"] > 0}
    tally = {}
    for a, e in rows.items():
        lbl = classify(e["ev"])
        tally[lbl] = tally.get(lbl, 0) + 1
    return rows, tally


# ------------------------------------------------------------------------------ chrome harnesses

def chrome(html, marker, prefix):
    exe = next((p for p in CHROME if os.path.exists(p)), None)
    if not exe:
        raise SystemExit("SKIP: Chrome not found at either standard install path")
    t = tempfile.mkdtemp(prefix=prefix)
    src = os.path.join(t, "page.html")
    open(src, "w", encoding="utf-8").write(html)
    dom = os.path.join(t, "dom.html")
    with open(dom, "wb") as f:
        subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-sandbox",
                        "--virtual-time-budget=240000", "--dump-dom",
                        "file:///" + urllib.request.pathname2url(src)],
                       stdout=f, stderr=subprocess.DEVNULL, check=True, timeout=900)
    d = open(dom, encoding="utf-8").read()
    mm = re.search(r'<pre id="%s"[^>]*>(.*?)</pre>' % marker, d, re.S)
    if not mm:
        raise SystemExit(f"harness {marker} produced no output - the page script may have thrown")
    b = (mm.group(1).replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
         .replace("&quot;", '"').replace("&#39;", "'"))
    return json.loads(b)


PART_A = r"""
<pre id="PA" hidden></pre>
<script>
(function(){
  function q(s){return document.querySelector(s)}
  function txt(e){ return e? e.innerText.replace(/\s+/g," ").trim() : null }
  function rowsOf(sel){ return Array.prototype.map.call(document.querySelectorAll(sel+" tbody tr"),
    function(tr){ return Array.prototype.map.call(tr.children,
      function(c){ return c.innerText.replace(/\s+/g," ").trim() }) }) }
  var o={errs:[]};
  /* capture the CSV instead of downloading it */
  var CAP=[];
  var realCOU=URL.createObjectURL;
  URL.createObjectURL=function(b){ CAP.push(b); return "blob:captured" };
  HTMLAnchorElement.prototype.click=function(){};
  try{
    o.tag=txt(q("#exTag")); o.sub=txt(q("#subLine")); o.side=txt(q("#sideSrc"));
    o.period=txt(q("#uOvNote")); o.dateLbl=txt(q("#dateLbl"));
    o.kpi={}; document.querySelectorAll("#uOvKpi .kpi").forEach(function(k){
      o.kpi[k.querySelector("span").innerText.trim()]=k.querySelector("b").innerText.trim() });
    o.acct=(q("#uAcct")||{}).value; o.adt=(q("#uAdt")||{}).value;
    o.acctOpts=Array.prototype.map.call((q("#uAcct")||{options:[]}).options,function(x){return x.value});
    o.adtOpts=Array.prototype.map.call((q("#uAdt")||{options:[]}).options,function(x){return x.value});
    o.wf=txt(q("#wfList"));
    o.steps=txt(q("#steps"));

    /* ASIN Analysis: every page of the filtered set */
    var nav=document.querySelector('.side .nv[data-view="asin"]'); if(nav) nav.click();
    o.heads=Array.prototype.map.call(document.querySelectorAll("#tUpAsin thead th"),
      function(t){return t.textContent.replace(/\s+/g," ").trim()});
    var si=o.heads.indexOf("ASIN Sale Type");
    o.saleIdx=si; o.saleTip=(document.querySelectorAll("#tUpAsin thead th")[si]||{getAttribute:function(){return ""}}).getAttribute("title");
    var tally={}, seen=0, pages=0, partial=0, perAsin={};
    var g=0;
    while(g++<500){
      pages++;
      /* the tooltip of the first row carrying BOTH ad types, to prove each is stated apart */
      if(!o.mixTip){
        Array.prototype.forEach.call(document.querySelectorAll("#tUpAsin tbody tr"),function(tr){
          if(o.mixTip) return;
          var c=tr.children;
          if(c[2] && /SP/.test(c[2].innerText) && /SD/.test(c[2].innerText)){
            var sp=c[si].querySelector("span[title]");
            if(sp) o.mixTip=sp.getAttribute("title");
          }
        });
      }
      rowsOf("#tUpAsin").forEach(function(c){
        if(c.length<2) return;
        seen++;
        var v=c[si]||"";
        if(/ partial$/.test(v)){ partial++; v=v.replace(/ partial$/,"") }
        tally[v]=(tally[v]||0)+1;
        perAsin[c[0]]=v;
      });
      var nx=q('#pgUpAsin button[aria-label="Next page"]');
      if(!nx||nx.disabled) break;
      nx.click();
    }
    o.tally=tally; o.asinRows=seen; o.asinPages=pages; o.partial=partial;
    o.perAsin=perAsin;

    /* the ASIN export: all filtered rows, not the visible page */
    var b=q("#expAsin"); o.hasExpAsin=!!b;
    if(b){ b.click() }
    o.capCount=CAP.length;
    /* campaigns, for the SP/SD and account split */
    var nav2=document.querySelector('.side .nv[data-view="campaign"]'); if(nav2) nav2.click();
    o.campHeads=Array.prototype.map.call(document.querySelectorAll("#tUpCamp thead th"),
      function(t){return t.textContent.replace(/\s+/g," ").trim()});
    var ca={}, ct={}, crows=[];
    var ci=o.campHeads.indexOf("Account"), ti=o.campHeads.indexOf("Ad Type");
    rowsOf("#tUpCamp").forEach(function(c){
      ca[c[ci]]=(ca[c[ci]]||0)+1; ct[c[ti]]=(ct[c[ti]]||0)+1; crows.push(c) });
    o.campByAcct=ca; o.campByType=ct; o.campRows=crows.length; o.campSample=crows.slice(0,2);
    o.expButtons=["#expAsin","#expCamp","#expAli","#expInc","#expVal","#expAll"]
      .filter(function(s){ return !!q(s) });
  }catch(e){ o.errs.push(String(e)+" @ "+(e.stack||"").split("\n")[1]) }

  /* the captured CSV text, read asynchronously, then publish everything */
  function finish(){ q("#PA").textContent=JSON.stringify(o) }
  if(CAP.length && CAP[0].text){
    CAP[0].text().then(function(t){ o.csv=t; finish() }, function(e){ o.errs.push("csv read: "+e); finish() });
  } else { finish() }
})();
</script>
"""


def part_a(adv, pur, bus, exp_rows, exp_tally):
    html = open(PAGE, encoding="utf-8").read().replace("</body>", PART_A + "</body>")
    r = chrome(html, "PA", "isa_ten_a_")
    if r.get("errs"):
        chk("the page runs without a script error", False, "; ".join(r["errs"]))
        return r
    chk("the page runs without a script error", True)

    meta = json.load(open(os.path.join(HERE, "data", "reports.json"), encoding="utf-8"))["meta"]

    print("== 1. all ten named reports are detected")
    names = {f["file"] for f in meta["files"]}
    chk("reports.json holds exactly the ten named files",
        len(meta["files"]) == 10 and names == {w[2] for w in WANT},
        f"{len(meta['files'])} files; missing from snapshot: "
        f"{sorted({w[2] for w in WANT} - names) or 'none'}")
    chk("no file is recorded as missing", meta["missing"] == [], str(meta["missing"]))

    print("== 2. account ownership is correct")
    byacct = {}
    for f in meta["files"]:
        byacct.setdefault(f["account"], set()).add(f["type"])
    chk("both accounts carry all five report types",
        byacct.get("LEDSone") == byacct.get("DC Voltage") ==
        {"purchased", "advertised", "sdpurchased", "sdadvertised", "business"},
        str({k: sorted(v) for k, v in byacct.items()}))
    for acct, kind, name in WANT:
        got = [f for f in meta["files"] if f["file"] == name]
        chk(f"{name[:46]:46s} -> {acct}", bool(got) and got[0]["account"] == acct,
            got[0]["account"] if got else "absent")

    print("== 3. Sponsored Products and Sponsored Display stay separate")
    sp_adv = [r_ for r_ in adv if r_["t"] == "SP"]
    sd_adv = [r_ for r_ in adv if r_["t"] == "SD"]
    chk("both ad types are loaded", bool(sp_adv) and bool(sd_adv),
        f"{len(sp_adv):,} SP and {len(sd_adv):,} SD advertised rows")
    want_camp = len({(r_["acct"], r_["t"], r_["camp"]) for r_ in adv})
    chk("campaign identity is account + ad type + name",
        r["campRows"] == want_camp, f"page {r['campRows']} vs sources {want_camp}")
    by_t = {}
    for r_ in adv:
        by_t[r_["t"]] = by_t.get(r_["t"], set())
        by_t[r_["t"]].add((r_["acct"], r_["camp"]))
    chk("the page splits campaigns by ad type exactly as the sources do",
        r["campByType"].get("SP") == len(by_t["SP"]) and r["campByType"].get("SD") == len(by_t["SD"]),
        f"page {r['campByType']} vs sources SP {len(by_t['SP'])}, SD {len(by_t['SD'])}")
    acct_c = {}
    for r_ in adv:
        acct_c[r_["acct"]] = acct_c.get(r_["acct"], set())
        acct_c[r_["acct"]].add((r_["t"], r_["camp"]))
    chk("campaigns are split by account exactly as the sources are",
        all(r["campByAcct"].get(a) == len(s) for a, s in acct_c.items()),
        f"page {r['campByAcct']} vs sources "
        f"{ {a: len(s) for a, s in acct_c.items()} }")

    print("== 4. date coverage is stated, and the differing windows are flagged")
    np_ = meta["coverage"]["native_period"]
    chk("the snapshot period is the sources' own period",
        np_["start"] == "2026-10-01" and np_["end"] == "2026-10-18",
        f"{np_['start']} .. {np_['end']}")
    chk("the header shows that period", r["dateLbl"] == f"{np_['start']} → {np_['end']}",
        str(r["dateLbl"]))
    html_txt = open(PAGE, encoding="utf-8").read()
    chk("both attribution windows are named on the page, never merged into one",
        "7 day Other SKU" in html_txt and "14 day Brand Halo" in html_txt)
    chk("a row advertised by both products states each product's evidence separately",
        r.get("mixTip") and "SP:" in r["mixTip"] and "SD:" in r["mixTip"],
        (r.get("mixTip") or "(no SP+SD row found)")[:150])

    print("== 5. the dashboard opens on the combined data, All Accounts, SP + SD")
    chk("Account defaults to All Accounts", r["acct"] == "all", str(r["acct"]))
    chk("Advertising Type defaults to All (SP + SD)", r["adt"] == "all", str(r["adt"]))
    chk("both accounts are selectable",
        set(r["acctOpts"]) == {"all", "LEDSone", "DC Voltage"}, str(r["acctOpts"]))
    chk("both ad types are selectable", set(r["adtOpts"]) == {"all", "SP", "SD"}, str(r["adtOpts"]))
    spend = sum(r_["spend"] for r_ in adv)
    sales = sum(r_["tot"] for r_ in adv)
    orders = sum(r_["ord"] for r_ in adv)
    sp_tot = sum(r_["tot"] for r_ in sp_adv)
    sp_ind = sum(r_["ind"] or 0 for r_ in sp_adv)
    gbp = lambda v: "£" + f"{v:,.2f}"                                           # noqa: E731
    chk("Total Spend is the sum of all four advertised exports",
        r["kpi"].get("Total Spend") == gbp(spend),
        f"page {r['kpi'].get('Total Spend')} vs sources {gbp(spend)}")
    chk("Total Sales (Attributed) is the sum of all four advertised exports",
        r["kpi"].get("Total Sales (Attributed)") == gbp(sales),
        f"page {r['kpi'].get('Total Sales (Attributed)')} vs sources {gbp(sales)}")
    chk("Total Orders (Attributed) is the sum of all four advertised exports",
        r["kpi"].get("Total Orders (Attributed)") == f"{orders:,}",
        f"page {r['kpi'].get('Total Orders (Attributed)')} vs sources {orders:,}")
    chk("Overall ACoS is spend / sales on those same rows",
        r["kpi"].get("Overall ACoS") == f"{spend / sales * 100:.2f}%",
        f"page {r['kpi'].get('Overall ACoS')} vs sources {spend / sales * 100:.2f}%")
    chk("Indirect Sales Share is computed over the SP sales that report a split",
        r["kpi"].get("Indirect Sales Share") == f"{100 * sp_ind / sp_tot:.1f}%",
        f"page {r['kpi'].get('Indirect Sales Share')} vs sources "
        f"{100 * sp_ind / sp_tot:.1f}% ({gbp(sp_ind)} of {gbp(sp_tot)})")

    print("== 6/7/8. ASIN Sale Type, recomputed independently from the ten files")
    chk("the column sits immediately after Ad Type",
        r["heads"][:4] == ["ASIN", "Account", "Ad Type", "ASIN Sale Type"], str(r["heads"][:5]))
    chk("every other ASIN Analysis column is preserved",
        r["heads"][4:] == ["Advertised ASIN orders", "Other ASIN orders",
                           "Other ASIN share (sales)", "Top advertised ASIN behind it",
                           "Orders its ads brought on other ASINs", "Spend (£)",
                           "Direct sales (£)", "Indirect sales (£)", "ACoS (own sales)",
                           "ACoS (all sales)"], str(r["heads"][4:]))
    chk("the tooltip states which relationship is classified",
        "OWN advertisements" in (r["saleTip"] or "") and
        "not part of this verdict" in (r["saleTip"] or ""), (r["saleTip"] or "")[:70] + "...")
    chk("the page classifies the same number of ASINs as the sources do",
        r["asinRows"] == len(exp_rows), f"page {r['asinRows']:,} vs sources {len(exp_rows):,}")
    chk("every class count matches the independent recomputation",
        r["tally"] == exp_tally, f"page {r['tally']} vs sources {exp_tally}")
    mism = [a for a, lbl in r["perAsin"].items()
            if a in exp_rows and classify(exp_rows[a]["ev"]) != lbl]
    chk("no single ASIN is classified differently", not mism,
        f"{len(mism)} mismatch(es)" + (f": {mism[:4]}" if mism else ""))
    both = [a for a, e in exp_rows.items() if classify(e["ev"]) == "Direct + Indirect"]
    chk("an ASIN with both direct and indirect sales reads Direct + Indirect",
        bool(both) and r["perAsin"].get(both[0]) == "Direct + Indirect",
        f"{len(both)} such ASIN(s), e.g. {both[0] if both else '-'}")
    nas = [a for a, e in exp_rows.items()
           if classify(e["ev"]) == "N/A \u2014 Attribution Data Unavailable"]
    chk("N/A is shown where the split is not evidenced, not a zero",
        bool(nas) and r["perAsin"].get(nas[0], "").startswith("N/A"),
        f"{len(nas)} ASIN(s), e.g. {nas[0] if nas else '-'}")
    if nas:
        # The invariant that makes N/A the only honest answer for these rows: the ASIN HAS
        # attributed sales, so "No Attributed Sales" would be false, and no ad type evidences a
        # direct or an indirect sale, so any split would be invented. Every one of these is an SD
        # ASIN whose brand-halo row reports 0.00, leaving its whole sales figure unexplained.
        bad = []
        for a in nas:
            e = exp_rows[a]
            has_sales = e["tot"] > 0
            no_ev = all(v["dir"] <= 0 and v["ind"] <= 0 and v["pDir"] <= 0 and v["pInd"] <= 0
                        for v in e["ev"].values())
            if not (has_sales and no_ev):
                bad.append(a)
        e0 = exp_rows[nas[0]]
        chk("every N/A row has attributed sales but no evidenced split, so neither zero nor a "
            "split would be true", not bad,
            f"{len(nas)} row(s) checked, e.g. {nas[0]} with {gbp(e0['tot'])} of sales and no "
            f"direct or indirect evidence" + (f"; offenders {bad[:3]}" if bad else ""))
    chk("partial coverage is marked where one ad type cannot be split",
        r["partial"] > 0, f"{r['partial']} row(s) marked partial")

    print("== 10/11. the CSV export carries the whole filtered set")
    chk("all six export buttons are present",
        len(r["expButtons"]) == 6, str(r["expButtons"]))
    csv = r.get("csv") or ""
    chk("clicking Export ASIN Analysis produces a CSV", bool(csv), f"{len(csv):,} bytes")
    if csv:
        lines = [ln for ln in csv.split("\r\n") if ln != ""]
        hdr_i = next(i for i, ln in enumerate(lines) if ln.startswith("ASIN,Account,"))
        body = lines[hdr_i + 1:]
        chk("the export holds every filtered row, not just the visible page",
            len(body) == r["asinRows"] == len(exp_rows),
            f"csv {len(body):,}, table {r['asinRows']:,}, sources {len(exp_rows):,}")
        chk("the export includes the ASIN Sale Type column and its evidence",
            "ASIN Sale Type,ASIN Sale Type evidence" in lines[hdr_i], lines[hdr_i][:80])
        for fld in ("Report period", "Account", "Advertising type", "Currency", "Source coverage"):
            chk(f"the export header carries {fld}", any(ln.startswith(fld + ",") for ln in lines))
        chk("the export names the data source as a snapshot, not a live connection",
            any("Preloaded Amazon report snapshot" in ln for ln in lines) and
            not any("Live" in ln for ln in lines[:hdr_i]))
        spend_i = lines[hdr_i].split(",").index("Spend")
        tot = 0.0
        nas_in_csv = 0
        for ln in body:
            cells = next(__import__("csv").reader([ln]))
            try:
                tot += float(cells[spend_i])
            except ValueError:
                pass
            if any(c.startswith("N/A") for c in cells):
                nas_in_csv += 1
        chk("the exported Spend column totals the dashboard's Total Spend",
            near(tot, spend, 0.05), f"csv {gbp(tot)} vs KPI {gbp(spend)}")
        chk("unreported values are exported as N/A text, never as 0",
            nas_in_csv == len(body), f"{nas_in_csv:,} of {len(body):,} rows carry an N/A cell")

    print("== 7. stale labels are gone")
    chk("the badge no longer claims live database data",
        r["tag"] == "Preloaded Amazon reports", str(r["tag"]))
    chk("the subtitle names the accounts, both ad types, the period and the read time",
        all(s in (r["sub"] or "") for s in ("LEDSone", "DC Voltage", "SP", "SD",
                                            "2026-10-01", "preloaded")), (r["sub"] or "")[:120])
    chk("the sidebar no longer says the Purchased Product report is not ingested",
        "not ingested" not in (r["side"] or "") and "10 preloaded" in (r["side"] or ""),
        (r["side"] or "")[:100])
    chk("the workflow list no longer calls the split blocked",
        "Blocked" not in (r["wf"] or ""), (r["wf"] or "")[:90])
    chk("nothing on the page calls a preloaded snapshot live",
        "Live DB data" not in (r["sub"] or "") + (r["side"] or "") + (r["tag"] or ""))
    return r


PART_B = r"""
<pre id="PB" hidden></pre>
<script>
(function(){
  function q(s){return document.querySelector(s)}
  function fire(el,t){ el.dispatchEvent(new Event(t,{bubbles:true})) }
  function txt(e){ return e? e.innerText.replace(/\s+/g," ").trim() : null }
  function rowsOf(sel){ return Array.prototype.map.call(document.querySelectorAll(sel+" tbody tr"),
    function(tr){ return Array.prototype.map.call(tr.children,
      function(c){ return c.innerText.replace(/\s+/g," ").trim() }) }) }
  var FILES=__FILES__, o={errs:[], log:[]};
  var CAP=[];
  URL.createObjectURL=function(b){ CAP.push(b); return "blob:captured" };
  HTMLAnchorElement.prototype.click=function(){};

  o.before={tag:txt(q("#exTag")), files:(RP_FILES_PLACEHOLDER)};
  FILES.forEach(function(f){
    var inp=document.querySelector('[data-input="'+f.kind+'"]');
    if(!inp){ o.errs.push("no input for "+f.kind); return }
    var dt=new DataTransfer();
    dt.items.add(new File([f.text], f.name, {type:"text/csv"}));
    inp.files=dt.files; fire(inp,"change");
  });
  var tries=0;
  (function wait(){
    tries++;
    var sel=document.querySelectorAll('#upFiles select[data-acct]');
    if(sel.length<FILES.length && tries<200){ return setTimeout(wait,100) }
    o.log.push("files listed: "+sel.length);
    Array.prototype.forEach.call(sel,function(s){ s.value="LEDSone"; fire(s,"change") });
    setTimeout(function(){
      o.viewBefore=(document.querySelector('.side .nv[aria-current="page"]')||{dataset:{}}).dataset.view;
      q("#upGo").click();
      setTimeout(function(){
        o.viewAfter=(document.querySelector('.side .nv[aria-current="page"]')||{dataset:{}}).dataset.view;
        o.visible=Array.prototype.filter.call(document.querySelectorAll(".view"),
          function(e){return !e.hidden}).map(function(e){return e.id});
        o.tag=txt(q("#exTag")); o.sub=txt(q("#subLine")); o.side=txt(q("#sideSrc"));
        o.period=txt(q("#uOvNote"));
        o.kpi={}; document.querySelectorAll("#uOvKpi .kpi").forEach(function(k){
          o.kpi[k.querySelector("span").innerText.trim()]=k.querySelector("b").innerText.trim() });
        o.acctOpts=Array.prototype.map.call((q("#uAcct")||{options:[]}).options,function(x){return x.value});
        /* ASIN rows now come only from the uploaded files */
        var nav=document.querySelector('.side .nv[data-view="asin"]'); if(nav) nav.click();
        o.asinRows=rowsOf("#tUpAsin");
        var heads=Array.prototype.map.call(document.querySelectorAll("#tUpAsin thead th"),
          function(t){return t.textContent.replace(/\s+/g," ").trim()});
        o.saleIdx=heads.indexOf("ASIN Sale Type");
        /* export the campaign table, whose campaign name begins with "=" */
        var nav2=document.querySelector('.side .nv[data-view="campaign"]'); if(nav2) nav2.click();
        o.campRows=rowsOf("#tUpCamp");
        q("#expCamp").click();
        setTimeout(function(){
          function done(){ q("#PB").textContent=JSON.stringify(o) }
          if(CAP.length && CAP[CAP.length-1].text){
            CAP[CAP.length-1].text().then(function(t){ o.csv=t; done() },
              function(e){ o.errs.push("csv: "+e); done() });
          } else { o.errs.push("no blob captured"); done() }
        },300);
      },900);
    },400);
  })();
})();
</script>
"""

# One advertised and one purchased row, both under a campaign whose name is a spreadsheet formula.
EVIL = "=SUM(1+1)*cmd|' /c calc'!A1"
B_PERIOD = ("2026-08-03", "2026-08-09")


def csv_text(hdr, rows):
    out = [",".join('"%s"' % c for c in hdr)]
    for r_ in rows:
        out.append(",".join('"%s"' % c for c in r_))
    return "\n".join(out) + "\n"


def part_b():
    sd, ed = B_PERIOD
    adv = csv_text(
        ["Start Date", "End Date", "Portfolio name", "Currency", "Campaign Name", "Ad Group Name",
         "Advertised SKU", "Advertised ASIN", "Impressions", "Clicks", "Spend", "7 Day Total Sales",
         "7 Day Advertised SKU Sales", "7 Day Other SKU Sales", "7 Day Total Orders (#)",
         "7 Day Total Units (#)", "7 Day Advertised SKU Units (#)", "7 Day Other SKU Units (#)"],
        [[sd, ed, "PF", "GBP", EVIL, "AG-1", "SKU-A", "BUPLOAD0001", 100, 10, 20.00, 120.00,
          90.00, 30.00, 6, 6, 4, 2],
         [sd, ed, "PF", "GBP", "PLAIN-CAMP", "AG-2", "SKU-B", "BUPLOAD0002", 50, 5, 10.00, 0.00,
          0.00, 0.00, 0, 0, 0, 0]])
    pur = csv_text(
        ["Start Date", "End Date", "Portfolio name", "Currency", "Campaign Name", "Ad Group Name",
         "Advertised SKU", "Advertised ASIN", "Purchased ASIN", "Targeting", "Match Type",
         "7 Day Other SKU Units (#)", "7 Day Other SKU Orders (#)", "7 Day Other SKU Sales"],
        [[sd, ed, "PF", "GBP", EVIL, "AG-1", "SKU-A", "BUPLOAD0001", "BUPLOAD0002", "kw", "EXACT",
          2, 2, 30.00]])
    bus = csv_text(["(Child) ASIN", "Title", "Sessions", "Ordered Product Sales",
                    "Total order items"],
                   [["BUPLOAD0001", "Uploaded one", 10, "£100.00", 5],
                    ["BUPLOAD0002", "Uploaded two", 5, "£50.00", 3]])
    files = [{"kind": "advertised", "name": "UP_adv.csv", "text": adv},
             {"kind": "purchased", "name": "UP_pur.csv", "text": pur},
             {"kind": "business", "name": "UP_bus.csv", "text": bus}]
    html = (open(PAGE, encoding="utf-8").read()
            .replace("</body>", PART_B.replace("__FILES__", json.dumps(files))
                     .replace("(RP_FILES_PLACEHOLDER)", "10") + "</body>"))
    r = chrome(html, "PB", "isa_ten_b_")
    for ln in r.get("log", []):
        print("    . " + ln)
    if r.get("errs"):
        chk("the upload path runs without error", False, "; ".join(r["errs"]))
    else:
        chk("the upload path runs without error", True)

    print("== 12. uploading replacement reports switches every section over")
    chk("the period follows the uploaded files",
        B_PERIOD[0] in (r["period"] or "") and B_PERIOD[1] in (r["period"] or ""),
        (r["period"] or "")[:90])
    chk("the preloaded October period is gone", "2026-10" not in (r["period"] or ""),
        (r["period"] or "")[:60])
    chk("Total Spend is the uploaded files' spend only", r["kpi"].get("Total Spend") == "£30.00",
        str(r["kpi"].get("Total Spend")))
    chk("Total Sales is the uploaded files' sales only",
        r["kpi"].get("Total Sales (Attributed)") == "£120.00",
        str(r["kpi"].get("Total Sales (Attributed)")))
    chk("the preloaded snapshot is replaced, never merged",
        r["kpi"].get("Total Spend") != "£12,873.57" and set(r["acctOpts"]) == {"all", "LEDSone"},
        f"accounts now {r['acctOpts']}")
    chk("the badge switches to the uploaded source",
        r["tag"] == "Your uploaded reports", str(r["tag"]))
    chk("the sidebar names the uploaded files, not the preloaded ones",
        "3 uploaded Amazon reports" in (r["side"] or ""), (r["side"] or "")[:90])

    print("== 13. Analyse reports leaves the viewer on Overview")
    chk("the page was on Overview before the click", r.get("viewBefore") == "overview",
        str(r.get("viewBefore")))
    chk("the page is still on Overview after the click", r.get("viewAfter") == "overview",
        str(r.get("viewAfter")))
    chk("only the Overview section is visible", r.get("visible") == ["v-overview"],
        str(r.get("visible")))

    print("== 6. the uploaded rows classify correctly")
    si = r["saleIdx"]
    by = {row[0]: row[si].replace(" partial", "") for row in r["asinRows"] if len(row) > si}
    chk("an ASIN whose own ads sold itself and another product reads Direct + Indirect",
        by.get("BUPLOAD0001") == "Direct + Indirect", f"BUPLOAD0001 -> {by.get('BUPLOAD0001')}")
    chk("an ASIN with spend and no attributed sales reads No Attributed Sales",
        by.get("BUPLOAD0002") == "No Attributed Sales", f"BUPLOAD0002 -> {by.get('BUPLOAD0002')}")

    print("== 5. CSV formula injection is neutralised")
    csv = r.get("csv") or ""
    chk("the campaign export was produced", bool(csv), f"{len(csv):,} bytes")
    if csv:
        import csv as _csv
        rows = list(_csv.reader(csv.split("\r\n")))
        evil = [c for row in rows for c in row if "SUM(1+1)" in c]
        chk("the formula-shaped campaign name is exported", bool(evil), str(evil[:1]))
        chk("it cannot execute: the cell is prefixed with an apostrophe",
            bool(evil) and all(c.startswith("'=") for c in evil), str(evil[:1]))
        chk("the plain campaign name is untouched",
            any(c == "PLAIN-CAMP" for row in rows for c in row))
    return r


def main():
    if not os.path.exists(PAGE):
        raise SystemExit("indirect-sales-analysis.html missing - run build_indirect.py first")
    print("reading the ten source files...")
    adv, pur, bus = load_sources()
    exp_rows, exp_tally = build_expected(adv, pur)
    print(f"  {len(adv):,} advertised rows, {len(pur):,} purchased rows, {len(bus):,} business rows")
    print(f"  {len(exp_rows):,} ASINs expected in ASIN Analysis: {exp_tally}\n")
    part_a(adv, pur, bus, exp_rows, exp_tally)
    print()
    part_b()
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED: " + "; ".join(FAIL))
        sys.exit(1)


if __name__ == "__main__":
    main()
