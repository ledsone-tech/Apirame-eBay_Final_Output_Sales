"""Build the standalone indirect-sales-analysis.html from data/indirect_dataset.json.

Same pattern as 04_HTML_Report/build.py: the template carries one /*__DATA__*/null placeholder and
the whole verified dataset is injected into it, so the page opens straight from the file system with
no backend, no fetch and no credentials.

Run order: extract_indirect.py -> this -> validate_indirect.py
"""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data", "indirect_dataset.json")
TEMPLATE = os.path.join(HERE, "template", "indirect_template.html")
OUT = os.path.join(HERE, "indirect-sales-analysis.html")


def _load(path):
    """Optional side-car dataset. Absent is a valid state, not an error."""
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    if not os.path.exists(DATA):
        raise SystemExit("indirect_dataset.json missing - run extract_indirect.py first")
    d = json.load(open(DATA, encoding="utf-8"))

    # The page must never be built from a dataset that claims data it does not hold.
    m = d["meta"]
    assert m["window_start"] <= m["window_end"], (m["window_start"], m["window_end"])
    assert d["campaign_day"] and d["asin_day"], "dataset carries no facts"
    assert m["unavailable"]["report"], "the unavailable-report note must survive into the page"

    # The uploaded-report mode. Both files are optional: without them the page still opens in
    # database-snapshot mode, so a missing export can never blank the dashboard.
    reports = _load(os.path.join(HERE, "data", "reports.json"))
    units = _load(os.path.join(HERE, "data", "db_units.json"))
    if reports:
        m = reports["meta"]
        print(f"  reports: {len(reports['purchased']):,} purchased, "
              f"{len(reports['advertised']):,} advertised, {len(reports['business']):,} business; "
              f"native {m['coverage']['native_period']['start']}..{m['coverage']['native_period']['end']}; "
              f"sliceable={m['coverage']['uploads_sliceable_by_date']}")

    payload = json.dumps(d, separators=(",", ":"), ensure_ascii=False).replace("</", r"<\/")
    rpayload = json.dumps(reports, separators=(",", ":"), ensure_ascii=False).replace("</", r"<\/")
    upayload = json.dumps(units, separators=(",", ":"), ensure_ascii=False).replace("</", r"<\/")
    html = open(TEMPLATE, encoding="utf-8").read()
    assert html.count("/*__DATA__*/null") == 1
    html = html.replace("/*__DATA__*/null", payload)
    if "/*__REPORTS__*/null" in html:
        html = html.replace("/*__REPORTS__*/null", rpayload)
        html = html.replace("/*__UNITS__*/null", upayload)
    open(OUT, "w", encoding="utf-8").write(html)
    print(f"wrote {OUT} ({os.path.getsize(OUT)/1e6:.2f} MB, "
          f"{len(d['campaigns'])} campaigns, {len({r[0] for r in d['asin_day']})} ASINs)")


if __name__ == "__main__":
    main()
