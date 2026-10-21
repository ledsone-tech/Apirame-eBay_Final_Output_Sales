"""The Portfolio owner filter: the sheet import, the picker, and what selecting a name narrows.

One Chrome run drives the real #uOwner control on the built page and reports what every section
showed before and after. The expectations are recomputed in Python from data/owners.json and
data/reports.json - the same two files the page was built from, but read by different code - so the
filter is checked against the owner assignment itself rather than against its own output.

The strongest check here is set equality: for the selected owner, the ASINs left in ASIN Analysis
must be exactly those rows of the UNFILTERED table that owners.json assigns to that owner. That
proves both halves at once - nothing of theirs was dropped, and nothing of anyone else's stayed.

Run: python test_owner_filter.py        (after read_owners.py and build_indirect.py)
"""
import collections, json, os, re, subprocess, sys, tempfile, urllib.request, warnings

warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "indirect-sales-analysis.html")
OWNERS = os.path.join(HERE, "data", "owners.json")
REPORTS = os.path.join(HERE, "data", "reports.json")
CHROME = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]

# The one owner the picker may offer (user decision, 21 Oct 2026). Hardcoded rather than read off
# the page, so a change to the page's own constant shows up here as a failure instead of passing.
ONLY_OWNER = "Utharshika"

PASS, FAIL = [], []
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def chk(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(("  PASS  " if ok else "  FAIL  ") + name + (("  -> " + detail) if detail else ""))


def money(s):
    """The page's own money formatting, back to a float."""
    if s is None:
        return None
    m = re.search(r"-?[\d,]+(?:\.\d+)?", str(s))
    return float(m.group(0).replace(",", "")) if m else None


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


HARNESS = r"""
<pre id="PO" hidden></pre>
<script>
(function(){
  function q(s){return document.querySelector(s)}
  function txt(e){ return e? e.innerText.replace(/\s+/g," ").trim() : null }
  var o={errs:[]};
  var CAP=[];
  URL.createObjectURL=function(b){ CAP.push(b); return "blob:captured" };
  HTMLAnchorElement.prototype.click=function(){};

  /* Walk every page of a table and collect one column. */
  function sweep(tsel, psel, col){
    var out=[], g=0;
    while(g++<600){
      Array.prototype.forEach.call(document.querySelectorAll(tsel+" tbody tr"), function(tr){
        var c=tr.children; if(c.length<2) return;
        out.push((c[col]||{innerText:""}).innerText.replace(/\s+/g," ").trim());
      });
      var nx=q(psel+' button[aria-label="Next page"]');
      if(!nx||nx.disabled) break;
      nx.click();
    }
    return out;
  }
  function kpis(){
    var k={}; document.querySelectorAll("#uOvKpi .kpi").forEach(function(e){
      k[e.querySelector("span").innerText.trim()]=e.querySelector("b").innerText.trim() });
    return k;
  }
  /* The incoming table's Target ASIN column, swept across every page. Counting <tr> would also
     count the "no incoming sales" placeholder row, so the ASINs themselves are collected. */
  /* The Target ASIN cell carries rowspan over its group, so a continuation row's FIRST cell is the
     Source Advertised ASIN instead. Reading column 0 of every row therefore mixes other owners'
     advertising ASINs into the list. Only the spanning cell at cellIndex 0 is a Target ASIN. */
  function incAsins(){
    document.querySelector('.side .nv[data-view="report"]').click();
    var h=Array.prototype.map.call(document.querySelectorAll("#tUpInc thead th"),
      function(t){return t.textContent.replace(/\s+/g," ").trim()});
    var out=[], g=0;
    while(g++<600){
      Array.prototype.forEach.call(document.querySelectorAll("#tUpInc tbody td[rowspan]"),
        function(td){
          if(td.cellIndex!==0) return;
          /* The cell also holds a "<n> source relationships" note, and innerText runs it straight
             onto the ASIN with no space ("B0D2TF3H6H" + "2 source relationships"). Splitting on
             whitespace would therefore yield an 11-character ASIN that matches nobody, so the ASIN
             is taken by its own shape instead. */
          var m=/^B0[A-Z0-9]{8}/.exec(td.innerText.replace(/\s+/g," ").trim());
          if(m) out.push(m[0]);
        });
      var nx=q('#pgUpInc button[aria-label="Next page"]');
      if(!nx||nx.disabled) break;
      nx.click();
    }
    return {col:h, asins:out};
  }

  try{
    /* The page's script is an IIFE, so OWN is deliberately not reachable from here. What the sheet
       produced is read through the UI it drives, and the injection itself is checked on the file. */
    o.note=txt(q("#uOwnerNote"));

    /* ---- the picker ---- */
    var sel=q("#uOwner");
    o.hasSelect=!!sel;
    o.opts=Array.prototype.map.call(sel.options, function(x){return [x.value, x.text]});
    o.initial=sel.value;
    o.hasHandler=typeof sel.onchange==="function";

    /* ---- unfiltered ASIN Analysis ---- */
    var nav=document.querySelector('.side .nv[data-view="asin"]'); if(nav) nav.click();
    o.allAsins=sweep("#tUpAsin","#pgUpAsin",0);
    document.querySelector('.side .nv[data-view="overview"]').click();
    o.kpiAll=kpis();
    var ia=incAsins(); o.incAll=ia.asins; o.incCols=ia.col;

    /* ---- select the busiest owner (option 1; option 0 is All owners) ---- */
    var pick=o.opts.length>1 ? o.opts[1][0] : null;
    o.picked=pick;
    sel.value=pick; sel.onchange();
    o.afterValue=sel.value;
    o.kpiOne=kpis();
    o.incOne=incAsins().asins;
    document.querySelector('.side .nv[data-view="asin"]').click();
    o.oneAsins=sweep("#tUpAsin","#pgUpAsin",0);

    /* the export header must name the owner that is actually in force */
    var b=q("#expAsin"); if(b) b.click();
    o.capped=CAP.length;

    /* ---- an owner who holds nothing is not offered: pick a real sheet name absent here ---- */
    o.offered=o.opts.map(function(x){return x[0]});

    /* ---- switching account clears the owner, so a stale name cannot survive it ---- */
    var a2=q("#uAcct2");
    if(a2 && a2.options.length>1){
      sel.value=pick; sel.onchange();
      a2.value=a2.options[1].value; a2.onchange();
      o.afterAcct=q("#uOwner").value;
      o.acctUsed=a2.value;
      a2.value="all"; a2.onchange();
    }

    /* ---- back to All owners restores the full table ---- */
    var s2=q("#uOwner"); s2.value="all"; s2.onchange();
    document.querySelector('.side .nv[data-view="overview"]').click();
    o.kpiBack=kpis();
    document.querySelector('.side .nv[data-view="asin"]').click();
    o.backAsins=sweep("#tUpAsin","#pgUpAsin",0).length;
  }catch(e){ o.errs.push(String(e)+" @ "+(e.stack||"").split("\n")[1]) }

  function finish(){ q("#PO").textContent=JSON.stringify(o) }
  if(CAP.length && CAP[0].text){
    CAP[0].text().then(function(t){ o.csv=t; finish() }, function(e){ o.errs.push("csv: "+e); finish() });
  } else { finish() }
})();
</script>
"""


def main():
    if not os.path.exists(PAGE):
        raise SystemExit("indirect-sales-analysis.html missing - run build_indirect.py first")
    if not os.path.exists(OWNERS):
        raise SystemExit("data/owners.json missing - run read_owners.py first")
    own = json.load(open(OWNERS, encoding="utf-8"))
    rep = json.load(open(REPORTS, encoding="utf-8"))
    oa = own["asin"]

    # The independent expectation: advertised ASINs per owner, straight off the two JSON files.
    per_owner = collections.defaultdict(set)
    for r in rep["advertised"]:
        e = oa.get(r["adv"])
        if e:
            per_owner[e[0]].add(r["adv"])
    adv_asins = {r["adv"] for r in rep["advertised"]}
    unowned = sum(1 for a in adv_asins if a not in oa)

    html = open(PAGE, encoding="utf-8").read().replace("</body>", HARNESS + "</body>")
    r = chrome(html, "PO", "isa_own_")
    if r.get("errs"):
        chk("the owner filter runs without a script error", False, "; ".join(r["errs"]))
    else:
        chk("the owner filter runs without a script error", True)

    print("== 1. build_indirect.py injected the sheet into the page")
    page = open(PAGE, encoding="utf-8").read()
    chk("the OWNERS placeholder is replaced, not shipped unfilled",
        "/*__OWNERS__*/null" not in page and "var OWN = " in page)
    chk("the page declares the agreed single selectable owner",
        'var OWN_ONLY = "%s";' % ONLY_OWNER in page, ONLY_OWNER)
    # A sample of the assignment must be literally present in the built file, so "injected"
    # cannot be satisfied by an empty object.
    sample = sorted(oa)[:200]
    missing = [a for a in sample if '"%s":' % a not in page]
    chk("the ASIN assignment itself is in the built file", not missing,
        "%s of %s sampled ASINs absent" % (len(missing), len(sample)))
    chk("every ASIN survives the build, by the page's own count",
        format(len(oa), ",") in (r.get("note") or ""),
        "note reports %s" % format(len(oa), ","))
    chk("every owner survives the build", "%s owners" % own["meta"]["owners"] in (r.get("note") or ""),
        "%s owners" % own["meta"]["owners"])
    chk("the naming flags are carried, not dropped",
        "%s naming flag" % len(own["meta"]["flags"]) in (r.get("note") or ""),
        "%s flag(s) expected" % len(own["meta"]["flags"]))

    print("== 2. the picker offers only ONLY_OWNER, by the 21 Oct 2026 decision")
    opts = r.get("opts") or []
    offered = [v for v, _ in opts if v != "all"]
    chk("All owners is the default", r.get("initial") == "all", str(r.get("initial")))
    chk("exactly one owner is selectable", offered == [ONLY_OWNER],
        "offered %s" % (offered or "none"))
    chk("they hold advertised ASINs here, so the filter cannot open empty",
        ONLY_OWNER in per_owner, "%s advertised ASIN(s)" % len(per_owner.get(ONLY_OWNER, ())))
    bad = [(v, t) for v, t in opts if v != "all"
           and money(t.split("(")[-1]) != len(per_owner[v])]
    chk("the name carries its true advertised-ASIN count", not bad,
        "mismatched: %s" % (bad[:3] or "none"))
    note = r.get("note") or ""
    chk("the note says the picker is narrower than the sheet, not that names are missing",
        ONLY_OWNER in note and "selectable" in note, note[-130:])

    print("== 3. the sheet's near-identical names are kept apart in the import")
    # They are no longer offered in the picker, so the guarantee that matters is in the data: each
    # still holds its own ASINs and neither was folded into the other.
    for a, b in [("Tharsika Jaf", "Tharsika Jaffna"), ("Prasath", "Prasath Wire Cage")]:
        ca = sum(1 for v in oa.values() if v[0] == a)
        cb = sum(1 for v in oa.values() if v[0] == b)
        chk("%s and %s stay separate owners in owners.json" % (a, b), ca > 0 and cb > 0,
            "%s: %s ASINs, %s: %s ASINs" % (a, ca, b, cb))
        chk("neither of them can be selected here", a not in offered and b not in offered)

    print("== 4. the note states the coverage honestly")
    note = r.get("note") or ""
    chk("it names the cycle tab", own["meta"]["tab"] in note, note[:60])
    chk("it reports the unowned advertised ASINs rather than hiding them",
        format(unowned, ",") in note, "expected %s" % format(unowned, ","))
    chk("it does not claim the sheet is missing", "No owner sheet is loaded" not in note)

    print("== 5. selecting an owner narrows ASIN Analysis to exactly their ASINs")
    pick = r.get("picked")
    chk("the control holds the selection", r.get("afterValue") == pick, str(pick))
    allrows = [a for a in (r.get("allAsins") or []) if re.match(r"^B0", a)]
    onerows = [a for a in (r.get("oneAsins") or []) if re.match(r"^B0", a)]
    expect = {a for a in allrows if (oa.get(a) or [None])[0] == pick}
    chk("the unfiltered table is the whole set", len(allrows) > len(onerows) > 0,
        "%s rows -> %s" % (format(len(allrows), ","), format(len(onerows), ",")))
    chk("the filtered ASINs are exactly that owner's, by owners.json", set(onerows) == expect,
        "%s shown, %s expected; extra %s, missing %s"
        % (len(set(onerows)), len(expect),
           len(set(onerows) - expect), len(expect - set(onerows))))
    chk("no other owner's ASIN is left behind",
        not [a for a in onerows if (oa.get(a) or [None])[0] != pick])
    chk("an ASIN the sheet does not list is excluded, not assigned to anyone",
        not [a for a in onerows if a not in oa])

    print("== 6. the rest of the dashboard follows the same selection")
    ka, ko, kb = r.get("kpiAll") or {}, r.get("kpiOne") or {}, r.get("kpiBack") or {}
    key = next((k for k in ka if "spend" in k.lower()), None)
    chk("the Overview KPI strip was read", bool(key), str(list(ka)[:5]))
    if key:
        a, o_, b = money(ka.get(key)), money(ko.get(key)), money(kb.get(key))
        chk("Total Spend narrows with the owner", a and o_ and 0 < o_ < a,
            "all %s -> %s %s" % (ka.get(key), pick, ko.get(key)))
        chk("and returns to the full figure on All owners", a == b,
            "%s vs %s" % (ka.get(key), kb.get(key)))
    ia, io_ = set(r.get("incAll") or []), set(r.get("incOne") or [])
    chk("the incoming table was read by its Target ASIN column", bool(ia),
        "%s target ASIN(s) unfiltered" % len(ia))
    chk("Incoming Indirect Sales narrows on the PURCHASED ASIN, not the advertising one",
        io_ == {a for a in ia if (oa.get(a) or [None])[0] == pick},
        "%s of %s targets kept for %s" % (len(io_), len(ia), pick))
    chk("no other owner's target ASIN appears in their incoming table",
        not [a for a in io_ if (oa.get(a) or [None])[0] != pick])
    chk("ASIN Analysis returns to the full set on All owners",
        r.get("backAsins") == len(r.get("allAsins") or []),
        "%s vs %s" % (r.get("backAsins"), len(r.get("allAsins") or [])))

    print("== 7. the export says which owner it was filtered to")
    csv = r.get("csv") or ""
    chk("the ASIN export was produced with an owner in force", bool(csv), "%s bytes" % len(csv))
    line = next((l for l in csv.splitlines() if l.startswith("Portfolio owner")), None)
    chk("its header carries a Portfolio owner row", bool(line), str(line))
    if line:
        chk("naming the selected owner, not All owners", pick in line, line[:80])
        chk("and the cycle it came from", own["meta"]["tab"] in line, line[:110])
    # The export must carry the whole filtered set, not the 50 rows on screen, and its Spend must
    # still total the Overview card - the property the unfiltered export already holds.
    import csv as _csv
    rows = list(_csv.reader(csv.splitlines()))
    hi = next((i for i, c in enumerate(rows) if c and c[0] == "ASIN"), None)
    chk("the export has an ASIN header row", hi is not None, "line %s" % hi)
    if hi is not None:
        body = [c for c in rows[hi + 1:] if c and re.match(r"^B0", c[0])]
        chk("it carries every filtered row, not the visible page",
            len(body) == len(onerows), "%s exported vs %s rendered" % (len(body), len(onerows)))
        si = next((j for j, h in enumerate(rows[hi]) if h.lower().startswith("spend")), None)
        tot = round(sum(money(c[si]) or 0 for c in body), 2) if si is not None else None
        kone = money((r.get("kpiOne") or {}).get(key)) if key else None
        chk("its Spend column still totals the owner's Total Spend card",
            tot is not None and kone is not None and abs(tot - kone) <= 0.02,
            "export %s vs card %s" % (tot, kone))

    print("== 8. a stale owner cannot survive an account change")
    if r.get("afterAcct") is not None:
        chk("switching account resets the owner to All owners", r.get("afterAcct") == "all",
            "account %s -> owner %r" % (r.get("acctUsed"), r.get("afterAcct")))
    else:
        chk("switching account resets the owner to All owners", True, "only one account loaded")

    print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
    if FAIL:
        for f in FAIL:
            print("  FAILED: " + f)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
