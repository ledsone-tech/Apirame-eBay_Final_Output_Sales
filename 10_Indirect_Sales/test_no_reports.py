"""No Amazon reports loaded must mean NO figures anywhere on the page.

The PostgreSQL snapshot is still embedded in the build - the validator reconciles against it - but
it must never be shown as a stand-in for the console exports: its reporting period and its
definitions differ, so putting it under the same headings would show one period's money under
another period's dates.

This builds a page with the dataset injected but the reports placeholder left as null, renders it
in headless Chrome, walks all five views and asserts that every figure container shows an explicit
"no reports loaded" state rather than a number - and that the page throws no JavaScript doing it.

Run: python test_no_reports.py
"""
import json, os, re, subprocess, sys, tempfile, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "template", "indirect_template.html")
DATA = os.path.join(HERE, "data", "indirect_dataset.json")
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


HARNESS = r"""
<pre id="ND" hidden></pre>
<script>
(function(){
  function q(s){return document.querySelector(s)}
  function txt(s){ var e=q(s); return e? e.innerText.replace(/\s+/g," ").trim() : "(absent)" }
  var out={badge:txt("#exTag"), period:txt("#dateLbl"), kpis:txt("#kpis"),
           cap:txt("#capBody"), tbl:txt("#tbl"), sum:txt("#sum"), top:txt("#top"),
           insA:txt("#insA"), steps:txt("#steps"),
           cUpOvHidden:!!(document.getElementById("cUpOv")||{}).hidden};
  location.hash="report";
  setTimeout(function(){
    out.tPair=txt("#tPair"); out.uKpi=txt("#uKpi"); out.tAli=txt("#tAli");
    location.hash="campaign";
    setTimeout(function(){
      out.tCamp=txt("#tCamp");
      location.hash="insights";
      setTimeout(function(){
        out.insB=txt("#insB");
        out.jsError=window.__err||null;
        q("#ND").textContent=JSON.stringify(out);
      },250);
    },250);
  },250);
})();
</script>
"""
ERRHOOK = ('<script>window.__err=null;window.addEventListener("error",'
           'function(e){window.__err=String(e.message)});</script>')


def render():
    exe = next((p for p in CHROME if os.path.exists(p)), None)
    if not exe:
        raise SystemExit("SKIP: Chrome not found at either standard install path")
    tpl = open(TEMPLATE, encoding="utf-8").read()
    d = json.load(open(DATA, encoding="utf-8"))
    payload = json.dumps(d, separators=(",", ":"), ensure_ascii=False).replace("</", r"<\/")
    html = tpl.replace("/*__DATA__*/null", payload)      # reports/units deliberately left null
    assert "/*__REPORTS__*/null" in html, "the reports placeholder must stay unfilled"
    html = html.replace("<script>", ERRHOOK + "<script>", 1)
    t = tempfile.mkdtemp(prefix="isa_nd_")
    src = os.path.join(t, "page.html")
    open(src, "w", encoding="utf-8").write(html.replace("</body>", HARNESS + "</body>"))
    dom = os.path.join(t, "dom.html")
    with open(dom, "wb") as f:
        subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-sandbox",
                        "--virtual-time-budget=30000", "--dump-dom",
                        "file:///" + urllib.request.pathname2url(src)],
                       stdout=f, stderr=subprocess.DEVNULL, check=True, timeout=300)
    dd = open(dom, encoding="utf-8").read()
    m = re.search(r'<pre id="ND"[^>]*>(.*?)</pre>', dd, re.S)
    if not m:
        raise SystemExit("the harness produced no output - the page script may have thrown")
    b = (m.group(1).replace("&amp;", "&").replace("&lt;", "<")
         .replace("&gt;", ">").replace("&quot;", '"'))
    return json.loads(b)


# Any of these in a figure container means a number leaked through.
MONEY = re.compile(r"£\s?[\d,]+\.\d{2}")
PCT = re.compile(r"\d+\.\d+%")
NODATA = "No Amazon reports"


def main():
    r = render()
    chk("the page runs without a JavaScript error when no reports are loaded",
        r.get("jsError") is None, str(r.get("jsError")))

    chk("the header badge says no reports are loaded",
        r["badge"] == "No reports loaded", r["badge"])
    chk("the header shows no reporting period",
        r["period"].strip() in ("—", "-", ""), repr(r["period"]))
    chk("the KPI row is empty, not filled with snapshot totals",
        r["kpis"].strip() == "", repr(r["kpis"][:80]))
    chk("the uploaded-report Overview card is hidden", r["cUpOvHidden"] is True)
    chk("step 2 says no reports are loaded",
        "No reports loaded" in r["steps"], r["steps"][:120])

    for key, label in (("cap", "ACoS vs cap"), ("sum", "Direct vs Indirect"),
                       ("tbl", "Campaign ACoS and Spend Gap"), ("top", "Top ASINs"),
                       ("insA", "Key Insights (overview)"), ("insB", "Key Insights"),
                       ("tPair", "Business Sales Validation"), ("tCamp", "Campaign Performance")):
        v = r.get(key) or ""
        said = NODATA in v
        clean = not MONEY.search(v) and not PCT.search(v)
        chk(f'"{label}" states the empty reason and shows no figure',
            said and clean,
            ("money/percent leaked: " + (MONEY.search(v) or PCT.search(v)).group(0))
            if said and not clean else v[:90])

    chk("the uploaded-report KPI strip says nothing is loaded",
        NODATA in (r.get("uKpi") or ""), (r.get("uKpi") or "")[:70])
    chk("the pair table asks for an upload",
        "Upload Amazon Reports" in (r.get("tAli") or ""), (r.get("tAli") or "")[:70])

    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED: " + "; ".join(FAIL))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
