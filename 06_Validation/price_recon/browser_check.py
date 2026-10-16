"""Real-browser check of the unmodified dashboard's Price & SKU tab (read-only): CL3TGLAPK under each PH view, the full
Utharsika view (every page), currency/undefined/NaN scan, screenshots.   python browser_check.py <html> <out_prefix>"""
import json, re, sys
from playwright.sync_api import sync_playwright

HTML, OUT = sys.argv[1], sys.argv[2]
res = {}
with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_context(viewport={"width": 1700, "height": 1000}).new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("console", lambda m: errs.append("console " + m.text) if m.type == "error" else None)
    pg.goto("file:///" + HTML.replace("\\", "/"), wait_until="load", timeout=180000)
    pg.wait_for_timeout(2500)
    pg.click("#tabBtnPrice"); pg.wait_for_timeout(1500)
    rows = lambda: pg.eval_on_selector_all("#pt tbody tr", "rs=>rs.map(r=>({id:r.dataset.id,sku:r.dataset.sku,acct:r.dataset.acct,mp:r.dataset.mp,"
                                           "bos:(r.querySelector('td[data-k=bos]')||{}).innerText,eb:(r.querySelector('td[data-k=eb]')||{}).innerText}))")
    # CL3TGLAPK under All PHs, Unassigned, and each PH that owns one of its IDs
    pg.fill("#pSku", "CL3TGLAPK"); pg.wait_for_timeout(800)
    views = {}
    for label, val in [("All PHs", ""), ("Unassigned", "__none__"), ("Jasmini", "Jasmini")]:
        pg.select_option("#pPh", val); pg.wait_for_timeout(800)
        views[label] = [r for r in rows() if r["sku"] == "CL3TGLAPK"]
        pg.screenshot(path=f"{OUT}_cl3tglapk_{label.replace(' ', '_')}.png")
    res["cl3tglapk"] = views
    # Utharsika: all pages at the largest page size
    pg.fill("#pSku", ""); pg.select_option("#pPh", "utharsika"); pg.wait_for_timeout(800)
    sizes = pg.eval_on_selector_all("#ppSize option", "o=>o.map(x=>x.value)")
    pg.select_option("#ppSize", max(sizes, key=int)); pg.wait_for_timeout(800)
    ut = []
    while True:
        ut += rows()
        if pg.is_disabled("#ppNext"):
            break
        pg.click("#ppNext"); pg.wait_for_timeout(500)
    pg.click("#ppFirst"); pg.wait_for_timeout(500)
    pg.screenshot(path=f"{OUT}_utharsika_price_tab.png")
    res["utharsika_rows"] = ut
    res["utharsika_count_text"] = pg.inner_text("#pCount")
    body = pg.inner_text("#tabPrice")
    res["bad_tokens"] = re.findall(r"undefined|NaN|Infinity", body)
    # main tab sanity: switch back, table renders
    pg.click("#tabBtnMain"); pg.wait_for_timeout(800)
    res["main_rows_rendered"] = pg.eval_on_selector_all("#t tbody tr", "r=>r.length") if pg.query_selector("#t") else None
    res["page_errors"] = errs
    br.close()
json.dump(res, open(OUT + "_browser_check.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
eb = [r for r in res["utharsika_rows"] if re.search(r"\d", r["eb"] or "")]
print("CL3TGLAPK", {k: [(r["id"], r["bos"]) for r in v] for k, v in res["cl3tglapk"].items()})
print("utharsika rows", len(res["utharsika_rows"]), "ids", len({r["id"] for r in res["utharsika_rows"]}), "eb populated", len(eb),
      "bos populated", sum(1 for r in res["utharsika_rows"] if re.search(r"\d", r["bos"] or "")), "|", res["utharsika_count_text"])
print("bad tokens", res["bad_tokens"][:5], "errors", errs[:5], "main rows", res["main_rows_rendered"])
