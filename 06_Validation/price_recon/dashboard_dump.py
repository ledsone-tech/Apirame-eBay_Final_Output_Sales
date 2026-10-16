"""Open the built dashboard headlessly and dump, for EVERY Price-tab row, the payload values and the cells the page's own
pRow() renders (read-only; nothing is written to the project)."""
import json, sys
from playwright.sync_api import sync_playwright

SRC, OUT = sys.argv[1], sys.argv[2]
# scratch copy with the IIFE's helpers exposed (the project HTML is never modified)
h = open(SRC, encoding="utf-8").read()
assert h.count("})();\n</script>") == 1
h = h.replace("})();\n</script>", "window.__T={PROWS,pRow,bosKey,bosV,ebV,ebPost,$,PR,PD,DATA,ROWS};\n})();\n</script>")
HTML = OUT + ".probe.html"
open(HTML, "w", encoding="utf-8").write(h)
JS = r"""() => { const {PROWS,pRow,bosKey,bosV,ebV,ebPost,$,PR,PD,DATA,ROWS} = window.__T;
  const dT = $("pTo").value, t = document.createElement("table"), errs = [];
  const out = PROWS.map(p => {
    t.innerHTML = "<tbody>" + pRow(p, true, 0, 1) + "</tbody>";
    const cell = k => { const td = t.querySelector('td[data-k="' + k + '"]'); return td ? td.innerText.replace(/\s+/g, " ").trim() : null; };
    const pst = t.querySelector('td[data-k="eb"] .pst');
    return [p.r.id, p.r.acct, p.r.mp, p.sku, p.rule, p.ch, DATA.rows[p.i][12] || "", DATA.rows[p.i][10],
            bosKey(p), bosV(p, dT), ebV(p, dT), ebPost(p, dT), cell("bos"), cell("eb"), pst ? pst.dataset.post : null,
            cell("lyp"), cell("typ"), cell("tyo")];
  });
  return {dT, dates: PD, n: PROWS.length, ids: ROWS.length, out, fetched: PR.snaps[dT].fetched_at, bos_pub: PR.snaps[dT].bos_published_at};
}"""
with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto("file:///" + HTML.replace("\\", "/"), wait_until="load", timeout=180000)
    pg.wait_for_timeout(3000)
    res = pg.evaluate(JS)
    res["page_errors"] = errs
    br.close()
json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False)
print(res["dT"], res["dates"], "rows", res["n"], "ids", res["ids"], "errors", errs[:3])
