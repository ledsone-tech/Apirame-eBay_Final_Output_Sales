"""SKU list per PH (eBay ID + SKU only), unique SKUs, "-IDE" suffix removed (read-only; dashboard data files).

    python export_ph_sku_list.py <out.xlsx> <PH> [<PH> ...]
SKUs per eBay ID = exactly the Price & SKU tab rows: order SKUs (Sep 2025/2026), else listing SKUs, plus SKUs sold only on the
October days (daily_detail.json). "-IDE" (Germany SKU suffix) is removed from each SKU / combo component; then each SKU is
kept once per PH, and the eBay ID column lists every eBay ID of that PH carrying it (comma-separated).
"""
import json, os, re, sys
import openpyxl
from openpyxl.styles import Font

D = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "04_HTML_Report", "data")
out, phs = sys.argv[1], sys.argv[2:]
ids = json.load(open(os.path.join(D, "id_rows.json"), encoding="utf-8"))
phm = json.load(open(os.path.join(D, "ph_map.json"), encoding="utf-8"))["map"]
dsk = json.load(open(os.path.join(D, "daily_detail.json"), encoding="utf-8"))["skus"]
strip = lambda s: re.sub(r"-IDE(?=\+|$)", "", s.strip())
wb = openpyxl.Workbook(); wb.remove(wb.active)
for ph in phs:
    sku_ids, n_raw, n_ide = {}, 0, 0
    for x in ids:
        if ph not in phm.get(x["id"], []):
            continue
        base = x["skus"] or x["lsku"] or []
        for s in base + sorted(k for k in dsk.get(f'{x["id"]}|{x["mp"]}', {}) if k and k not in base):
            n_raw += 1; n_ide += "-IDE" in s
            t = strip(s)
            ids_ = sku_ids.setdefault(t, [])
            if x["id"] not in ids_:
                ids_.append(x["id"])
    ws = wb.create_sheet(ph[:31])
    ws.append(["eBay ID", "SKU"]); ws["A1"].font = ws["B1"].font = Font(bold=True)
    for sku in sorted(sku_ids):
        ws.append([", ".join(sku_ids[sku]), sku])
    ws.freeze_panes = "A2"; ws.column_dimensions["A"].width = 40; ws.column_dimensions["B"].width = 45
    assert len({r[1].value for r in ws.iter_rows(min_row=2)}) == ws.max_row - 1          # SKUs unique
    assert not any("-IDE" in r[1].value for r in ws.iter_rows(min_row=2))                  # no -IDE left
    print(f"{ph}: {len({i for v in sku_ids.values() for i in v})} eBay IDs, {n_raw} ID x SKU rows ({n_ide} with -IDE) -> {len(sku_ids)} unique SKUs")
wb.save(out)
print("saved", out)
