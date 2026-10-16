"""Read-only: click every category tab on /balanceprice and transcribe every rendered row."""
import json, re, sys
from playwright.sync_api import sync_playwright

OUT = sys.argv[1]
URL = "https://cppc-sandbox-viewer.vercel.app/balanceprice"
JS = "ts=>ts.map(t=>({h:[...t.querySelectorAll('thead th')].map(x=>x.innerText.trim().split('\\n')[0]),r:[...t.querySelectorAll('tbody tr')].map(r=>[...r.cells].map(c=>c.innerText.trim()))}))"
res = {}
with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_context(viewport={"width": 1800, "height": 1200}).new_page()
    pg.goto(URL, wait_until="networkidle", timeout=120000)
    pg.wait_for_timeout(3000)
    cats = pg.eval_on_selector_all("button", "es=>es.map(e=>e.innerText.trim()).filter(t=>/^.+ \\d+$/.test(t))")
    for c in cats:
        name, n = re.match(r"^(.+) (\d+)$", c).groups()
        btn = [b for b in pg.query_selector_all("button") if b.inner_text().strip() == c][0]
        btn.click()
        pg.wait_for_timeout(1500)
        tables = pg.eval_on_selector_all("table", JS)
        rows = [r for t in tables for r in t["r"] if len(r) >= 8]
        res[name] = {"badge": int(n), "headers": tables[0]["h"] if tables else [], "rows": rows}
        if "CL3TGLAPK" in json.dumps(rows):
            loc = pg.get_by_text("CL3TGLAPK", exact=True).first
            loc.scroll_into_view_if_needed(timeout=5000); pg.wait_for_timeout(800)
            pg.screenshot(path=OUT + "_cl3tglapk.png")
    br.close()
json.dump(res, open(OUT + "_all.json", "w", encoding="utf-8"), ensure_ascii=False)
print({k: (v["badge"], len(v["rows"])) for k, v in res.items()})
