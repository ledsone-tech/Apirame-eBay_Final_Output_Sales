"""Test the in-browser upload path with a DIFFERENT reporting period than the embedded snapshot.

The page ships with the October uploads baked in. A user who uploads their own three exports for
any other period must get a dashboard driven entirely by those files. This test proves it without
touching the real reports: it generates synthetic exports for 2026-08-01..08-15 with synthetic
ASINs, so any figure the page then shows can only have come from them.

It drives the real file inputs in headless Chrome - constructing File objects, assigning the
account selects, clicking "Analyse reports" - so the whole upload path runs, not a Python copy of
it. It also starts from a stale target ASIN selected against the OLD dataset, because that is the
state a user is actually in when they upload a new report, and a stale selection that survives the
swap empties every table and makes the dashboard look broken.

Run: python test_upload_period.py      (after build_indirect.py)
"""
import base64, json, os, re, subprocess, sys, tempfile, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "indirect-sales-analysis.html")
CHROME = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]
STALE = "B0C9TWTCZ8"          # a target that exists in the embedded October data only
SD, ED = "2026-08-01", "2026-08-15"

PASS, FAIL = [], []
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def chk(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(("  PASS  " if ok else "  FAIL  ") + name + (("  -> " + detail) if detail else ""))


# --------------------------------------------------------------------------- synthetic exports

PUR_HDR = ["Start Date", "End Date", "Portfolio name", "Currency", "Campaign Name",
           "Ad Group Name", "Advertised SKU", "Advertised ASIN", "Purchased ASIN", "Targeting",
           "Match Type", "7 Day Other SKU Units (#)", "7 Day Other SKU Orders (#)",
           "7 Day Other SKU Sales"]
PUR = [
    # TGT1 receives from two different sources -> two relationships, one spanned BR cell
    [SD, ED, "PF", "GBP", "CAMP-ALPHA", "AG-A", "SKU-SRC1", "BTESTSRC001", "BTESTTGT001", "kw1", "EXACT", 3, 3, 90.00],
    [SD, ED, "PF", "GBP", "CAMP-BETA", "AG-B", "SKU-SRC2", "BTESTSRC002", "BTESTTGT001", "kw2", "BROAD", 1, 1, 25.50],
    # TGT2 receives from one source, split across two date spans -> must collapse to ONE row
    ["2026-08-01", "2026-08-07", "PF", "GBP", "CAMP-ALPHA", "AG-A", "SKU-SRC1", "BTESTSRC001", "BTESTTGT002", "kw1", "EXACT", 1, 1, 10.00],
    ["2026-08-08", "2026-08-15", "PF", "GBP", "CAMP-ALPHA", "AG-A", "SKU-SRC1", "BTESTSRC001", "BTESTTGT002", "kw1", "EXACT", 1, 1, 12.00],
    # TGT1's OWN ad sold a different product: outgoing for TGT1, never incoming for it
    [SD, ED, "PF", "GBP", "CAMP-GAMMA", "AG-C", "SKU-TGT1", "BTESTTGT001", "BTESTOTH009", "kw3", "EXACT", 1, 1, 7.00],
]
ADV_HDR = ["Start Date", "End Date", "Portfolio name", "Currency", "Campaign Name",
           "Ad Group Name", "Advertised SKU", "Advertised ASIN", "Impressions", "Clicks",
           "Spend", "7 Day Total Sales", "7 Day Advertised SKU Sales", "7 Day Other SKU Sales",
           "7 Day Total Orders (#)", "7 Day Total Units (#)",
           "7 Day Advertised SKU Units (#)", "7 Day Other SKU Units (#)"]
ADV = [
    [SD, ED, "PF", "GBP", "CAMP-ALPHA", "AG-A", "SKU-SRC1", "BTESTSRC001", 5000, 120, 60.00, 400.00, 288.00, 112.00, 20, 22, 17, 5],
    [SD, ED, "PF", "GBP", "CAMP-BETA", "AG-B", "SKU-SRC2", "BTESTSRC002", 3000, 80, 40.00, 200.00, 174.50, 25.50, 10, 11, 10, 1],
    [SD, ED, "PF", "GBP", "CAMP-GAMMA", "AG-C", "SKU-TGT1", "BTESTTGT001", 1000, 25, 15.00, 57.00, 50.00, 7.00, 4, 5, 4, 1],
    [SD, ED, "PF", "GBP", "CAMP-DELTA", "AG-D", "SKU-TGT2", "BTESTTGT002", 800, 10, 5.00, 0.00, 0.00, 0.00, 0, 0, 0, 0],
]
BUS_HDR = ["(Child) ASIN", "Title", "Sessions", "Ordered Product Sales", "Total order items"]
BUS = [
    ["BTESTTGT001", "Test target one", 900, "£1,234.56", 44],
    ["BTESTTGT002", "Test target two", 300, "£321.00", 9],
    ["BTESTSRC001", "Test source one", 700, "£999.00", 31],
    ["BTESTSRC002", "Test source two", 400, "£500.00", 17],
    ["BTESTOTH009", "Test other nine", 100, "£50.00", 3],
]

# What the page must show, derived here from the rows above rather than hardcoded.
EXP = {
    "spend": sum(r[10] for r in ADV),
    "sales": sum(r[11] for r in ADV),
    "orders": sum(r[14] for r in ADV),
    "ind": sum(r[13] for r in ADV),
    # incoming = purchased rows whose purchased ASIN is advertised, and differs from the advertised
    "rels": 3,          # TGT1 x2 sources, TGT2 x1 (two spans collapsed)
    "inc_orders": 3 + 1 + 2,
    "inc_sales": 90.00 + 25.50 + 22.00,
}


def build(dirpath):
    import openpyxl

    def xlsx(path, hdr, rows):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(hdr)
        for r in rows:
            ws.append(r)
        wb.save(path)
        wb.close()

    p = os.path.join(dirpath, "AUG_purchased.xlsx")
    a = os.path.join(dirpath, "AUG_advertised.xlsx")
    b = os.path.join(dirpath, "AUG_business.csv")
    xlsx(p, PUR_HDR, PUR)
    xlsx(a, ADV_HDR, ADV)
    with open(b, "w", encoding="utf-8-sig", newline="") as f:
        f.write(",".join(BUS_HDR) + "\n")
        for r in BUS:
            f.write(",".join('"%s"' % c for c in r) + "\n")
    return {
        "b64": {k: base64.b64encode(open(v, "rb").read()).decode()
                for k, v in (("purchased", p), ("advertised", a), ("business", b))},
        "names": {"purchased": "AUG_purchased.xlsx", "advertised": "AUG_advertised.xlsx",
                  "business": "AUG_business.csv"},
    }


# ------------------------------------------------------------------------------- the harness

HARNESS = r"""
<pre id="UPRES" hidden></pre>
<script>
(function(){
  var log=[], FILES=__FILES__, STALE=__STALE__;
  function q(s){return document.querySelector(s)}
  function fire(el,t){ el.dispatchEvent(new Event(t,{bubbles:true})) }
  function b2f(b64,name,type){
    var bin=atob(b64), a=new Uint8Array(bin.length);
    for(var i=0;i<bin.length;i++) a[i]=bin.charCodeAt(i);
    return new File([a], name, {type:type});
  }
  function cells(tr){ return Array.prototype.map.call(tr.children,function(c){
    return c.innerText.replace(/\s+/g," ").trim() }) }
  function table(sel){ return Array.prototype.map.call(
    document.querySelectorAll(sel+" tbody tr"), cells) }
  function tiles(sel){ var o={};
    Array.prototype.forEach.call(document.querySelectorAll(sel+" .kpi"),function(k){
      o[k.querySelector("span").innerText.trim()]=k.querySelector("b").innerText.trim() }); return o }
  function txt(s){ var e=q(s); return e? e.innerText.replace(/\s+/g," ").trim() : null }

  /* The state a user is really in when they upload: a target picked from the OLD dataset. */
  var ts=q("#uTgtSearch"); ts.value=STALE; fire(ts,"input");
  var cb=document.querySelector('#uTgtList input[data-tgt="'+STALE+'"]');
  if(cb){ cb.checked=true; fire(cb,"change") }
  ts.value=""; fire(ts,"input");
  log.push("stale selection before upload: "+txt("#uTgtCount"));
  log.push("period before upload: "+(txt("#uOvNote")||"").slice(0,60));

  [["purchased","application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"],
   ["advertised","application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"],
   ["business","text/csv"]].forEach(function(k){
    var inp=document.querySelector('[data-input="'+k[0]+'"]');
    var dt=new DataTransfer();
    dt.items.add(b2f(FILES.b64[k[0]], FILES.names[k[0]], k[1]));
    inp.files=dt.files;
    fire(inp,"change");
  });

  var tries=0;
  (function wait(){
    tries++;
    var sel=document.querySelectorAll('#upFiles select[data-acct]');
    if(sel.length<3 && tries<150){ return setTimeout(wait,100) }
    log.push("files listed: "+sel.length);
    Array.prototype.forEach.call(sel,function(s){ s.value="DC Voltage"; fire(s,"change") });
    setTimeout(function(){
      q("#upGo").click();
      setTimeout(function(){
        log.push("upMsg: "+txt("#upMsg"));
        location.hash="overview";
        setTimeout(function(){
          q("#UPRES").textContent=JSON.stringify({log:log,
            ovNote:txt("#uOvNote"), ovKpi:tiles("#uOvKpi"), tgtCount:txt("#uTgtCount"),
            upMsg:txt("#upMsg"), cov:txt("#uCov"),
            outgoing:table("#tUpAli"), incoming:table("#tUpInc"),
            outPager:txt("#pgUpAli"), incPager:txt("#pgUpInc")});
        },400);
      },600);
    },300);
  })();
})();
</script>
"""


def render(files):
    exe = next((p for p in CHROME if os.path.exists(p)), None)
    if not exe:
        raise SystemExit("SKIP: Chrome not found at either standard install path")
    h = (HARNESS.replace("__FILES__", json.dumps(files))
                .replace("__STALE__", json.dumps(STALE)))
    html = open(PAGE, encoding="utf-8").read()
    t = tempfile.mkdtemp(prefix="isa_upl_")
    src = os.path.join(t, "page.html")
    open(src, "w", encoding="utf-8").write(html.replace("</body>", h + "</body>"))
    dom = os.path.join(t, "dom.html")
    with open(dom, "wb") as f:
        subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-sandbox",
                        "--virtual-time-budget=60000", "--dump-dom",
                        "file:///" + urllib.request.pathname2url(src)],
                       stdout=f, stderr=subprocess.DEVNULL, check=True, timeout=400)
    d = open(dom, encoding="utf-8").read()
    m = re.search(r'<pre id="UPRES"[^>]*>(.*?)</pre>', d, re.S)
    if not m:
        raise SystemExit("the upload harness produced no output - the page script may have thrown")
    b = (m.group(1).replace("&amp;", "&").replace("&lt;", "<")
         .replace("&gt;", ">").replace("&quot;", '"'))
    return json.loads(b)


def gbp(v):
    return "£" + f"{v:,.2f}"


def main():
    if not os.path.exists(PAGE):
        raise SystemExit("indirect-sales-analysis.html missing - run build_indirect.py first")
    tmp = tempfile.mkdtemp(prefix="isa_aug_")
    r = render(build(tmp))
    for line in r["log"]:
        print("    . " + line)

    print("== the uploaded files drive the period, not the embedded snapshot")
    chk("report period comes from the uploaded files",
        f"{SD} – {ED}" in (r["ovNote"] or "") or f"{SD} &ndash; {ED}" in (r["ovNote"] or ""),
        (r["ovNote"] or "")[:90])
    chk("the embedded October period is gone",
        "2026-10-01" not in (r["ovNote"] or ""), (r["ovNote"] or "")[:60])
    chk("every uploaded row was read",
        all(s in (r["cov"] or "") for s in ("DC Voltage", str(len(PUR)))),
        f"{len(PUR)} purchased, {len(ADV)} advertised, {len(BUS)} business")

    print("== a stale target selection is dropped, not left filtering everything to nothing")
    chk("the stale target was cleared",
        "previously selected target ASIN(s) are not advertised" in (r["upMsg"] or ""),
        (r["upMsg"] or "")[:150])
    chk("the picker no longer reports a selection",
        "selected" not in (r["tgtCount"] or ""), str(r["tgtCount"]))

    print("== Overview totals re-derive from the uploaded Advertised Product report")
    ov = r["ovKpi"]
    chk("total spend", ov.get("Total Spend") == gbp(EXP["spend"]),
        f"page {ov.get('Total Spend')} vs files {gbp(EXP['spend'])}")
    chk("total attributed sales", ov.get("Total Sales (Attributed)") == gbp(EXP["sales"]),
        f"page {ov.get('Total Sales (Attributed)')} vs files {gbp(EXP['sales'])}")
    chk("total attributed orders", ov.get("Total Orders (Attributed)") == f"{EXP['orders']:,}",
        f"page {ov.get('Total Orders (Attributed)')} vs files {EXP['orders']}")
    chk("overall ACoS", ov.get("Overall ACoS") == f"{100*EXP['spend']/EXP['sales']:.2f}%",
        f"page {ov.get('Overall ACoS')}")

    print("== Incoming Indirect Sales is built from the uploaded Purchased Product report")
    # 11 cells on a group-leading row, 8 on a continuation row: Target ASIN, Business Total
    # Order Items and Business Report Orders span the group.
    inc = [x for x in r["incoming"] if len(x) in (8, 11)]
    full = [x for x in inc if len(x) == 11]
    cont = [x for x in inc if len(x) == 8]
    chk("one row per relationship, date spans collapsed",
        len(inc) == EXP["rels"], f"{len(inc)} rows vs {EXP['rels']} relationships")
    chk("pagination reports the same count",
        f"of {EXP['rels']:,} rows" in (r["incPager"] or ""), (r["incPager"] or "")[:40])
    orders = sum(int(x[6 if len(x) == 11 else 4].split()[0]) for x in inc)
    sales = sum(float(x[8 if len(x) == 11 else 5].replace("£", "").replace(",", "")) for x in inc)
    chk("incoming attributed orders", orders == EXP["inc_orders"],
        f"page {orders} vs files {EXP['inc_orders']}")
    chk("incoming attributed sales", abs(sales - EXP["inc_sales"]) < 0.01,
        f"page {gbp(sales)} vs files {gbp(EXP['inc_sales'])}")
    chk("the two-source target spans its Business Report figure once",
        len(full) == 2 and len(cont) == 1,
        f"{len(full)} full rows, {len(cont)} continuation rows")
    chk("the spanned Business Report figure is the target's own",
        any(x[0].split()[0] == "BTESTTGT001" and x[1] == "44" for x in full)
        and any(x[0].split()[0] == "BTESTTGT002" and x[1] == "9" for x in full),
        "; ".join(x[0].split()[0] + "=" + x[1] for x in full))
    chk("the split date spans were summed, and marked as summed",
        any("●" in x[6] or "2" == x[6].split()[0] for x in full
            if x[0].split()[0] == "BTESTTGT002"),
        "; ".join(x[6] for x in full))

    print("== an ASIN's own outgoing sale never becomes its own incoming")
    srcs = set()
    for x in inc:
        srcs.add(x[2] if len(x) == 11 else x[0])
    chk("BTESTTGT001 is not listed as a source for itself",
        not any((x[0].split()[0] == "BTESTTGT001" and
                 (x[2] if len(x) == 11 else x[0]) == "BTESTTGT001") for x in full),
        "sources seen: " + ", ".join(sorted(srcs)))
    chk("its outgoing sale to BTESTOTH009 is in the outgoing table instead",
        any("BTESTOTH009" in " ".join(x) for x in r["outgoing"]),
        f"{len(r['outgoing'])} outgoing rows")
    chk("BTESTOTH009 gets no incoming row - it is not an advertised target",
        not any("BTESTOTH009" in " ".join(x) for x in inc))

    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED: " + "; ".join(FAIL))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
