"""Import the portfolio-owner assignment from the Master Amazon UK sheet into data/owners.json.

Source: the Google Sheet the owner assignment is maintained in, read through its public xlsx
export (the same unauthenticated export path other projects here use). Columns on the cycle tab are
headed "<Person> - <Category>" and the ASINs are listed down each column, so the owner of an ASIN
is the header of the column it appears in.

Why this is not taken from PostgreSQL. indirect_dataset.json already carries an owner per ASIN in
`portfolio[asin][1]`, but it is a cycle behind: it holds 875 ASINs for utharsika, every one of them
inside the sheet's *3rd* Cycle list, with none of the 4th Cycle reassignment. On the 4th Cycle tab
she holds 1,100 ASINs under four categories (Cable, Shade, Wall Plug, Wire Cage) rather than two,
and only 430 of those are the DB's 875. The sheet is the source the assignment is managed in, so
the sheet wins - and the tab is named in the output so the page can say which cycle it is showing.

Nothing is merged or guessed:
  - Owner labels are kept exactly as the sheet spells them. "Tharsika Jaf" and "Tharsika Jaffna"
    stay two entries even though they are probably one person, because deciding that would
    reassign someone's ASINs on an inference.
  - A column header with no " - " separator cannot be split into person and category, so it is
    recorded whole and flagged instead of being halved.
Both cases are listed in meta.flags and surfaced on the page.

Run: python read_owners.py                      (downloads the sheet)
     python read_owners.py path\to\book.xlsx    (reads a local export instead)
"""
import collections, datetime, json, os, re, sys, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "owners.json")
CACHE = os.path.join(HERE, "data", "owners_source.xlsx")

SHEET_ID = "1X2_ruF6uelZ0hvRwmok7mheNECt3tOJj1XOJl9dUWjk"
EXPORT = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=xlsx"
TAB = "Master Amazon UK 4th Cycle"      # the current cycle for Amazon UK
ASIN = re.compile(r"^B0[A-Z0-9]{8}$")


def fetch(path=None):
    """A local export if one is given, else the public export, else the last cached download."""
    if path:
        return path, f"local file {os.path.basename(path)}"
    try:
        req = urllib.request.Request(EXPORT, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=180) as r:
            data = r.read()
        if not data.startswith(b"PK"):
            raise ValueError("the export did not return an xlsx - is the sheet still shared?")
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        with open(CACHE, "wb") as f:
            f.write(data)
        return CACHE, "public xlsx export, downloaded " + datetime.date.today().isoformat()
    except Exception as e:
        if os.path.exists(CACHE):
            print(f"  download failed ({e}); using the cached export")
            return CACHE, "cached xlsx export (download failed on this run)"
        raise SystemExit(f"cannot read the sheet and no cache exists: {e}")


def main():
    import openpyxl

    path, origin = fetch(sys.argv[1] if len(sys.argv) > 1 else None)
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    if TAB not in wb.sheetnames:
        raise SystemExit(f"tab {TAB!r} is not in the workbook: {wb.sheetnames}")
    ws = wb[TAB]
    rows = list(ws.iter_rows(values_only=True))
    hdr = next((r for r in rows[:8] if r and sum(1 for c in r if c) > 2), None)
    if hdr is None:
        raise SystemExit("no header row found in the first 8 rows")
    start = rows.index(hdr) + 1
    cols = {j: str(h).strip() for j, h in enumerate(hdr) if h and str(h).strip()}

    flags = []
    parsed = {}
    for j, label in cols.items():
        # "Name - Category", tolerating the sheet's spacing variants ("Name- Cat", "Name -Cat").
        m = re.match(r"^(.*?)\s*-\s*(.*)$", label)
        if m and m.group(1).strip() and m.group(2).strip():
            parsed[j] = (m.group(1).strip(), m.group(2).strip())
        else:
            parsed[j] = (label, "")
            flags.append({"column": label,
                          "issue": "no ' - ' separator, so person and category cannot be split; "
                                   "the whole header is kept as the owner name"})

    owners = collections.defaultdict(lambda: collections.defaultdict(set))
    asin_owner = {}
    multi = []
    for r in rows[start:]:
        for j, (owner, cat) in parsed.items():
            if j >= len(r) or not r[j]:
                continue
            s = str(r[j]).strip()
            if not ASIN.match(s):
                continue
            owners[owner][cat].add(s)
            if s in asin_owner and asin_owner[s][0] != owner:
                multi.append((s, asin_owner[s][0], owner))
            else:
                asin_owner[s] = [owner, cat]
    wb.close()

    if multi:
        flags.append({"issue": f"{len(multi)} ASIN(s) appear under more than one owner; the first "
                               f"column wins", "examples": multi[:5]})

    # Owner names that differ only by a prefix are probably one person, but saying so would move
    # ASINs between people, so they are reported rather than merged.
    names = sorted(owners)
    for a in names:
        for b in names:
            if a != b and b.lower().startswith(a.lower()) and len(a) >= 6:
                flags.append({"issue": "two owner names look like variants of each other and are "
                                       "NOT merged", "names": [a, b],
                              "asins": [len(set().union(*owners[a].values())),
                                        len(set().union(*owners[b].values()))]})

    payload = {
        "meta": {
            "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "source": f"Google Sheet {SHEET_ID}",
            "origin": origin,
            "tab": TAB,
            "columns": len(cols),
            "owners": len(owners),
            "asins": len(asin_owner),
            "per_owner": {o: len(set().union(*c.values())) for o, c in sorted(owners.items())},
            "categories_per_owner": {o: sorted(c) for o, c in sorted(owners.items())},
            "flags": flags,
        },
        "asin": asin_owner,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(payload, f, separators=(",", ":"), ensure_ascii=False)

    print(f"wrote {OUT} ({os.path.getsize(OUT)/1e6:.2f} MB)")
    print(f"  {origin}; tab {TAB!r}")
    print(f"  {len(cols)} columns -> {len(owners)} owners, {len(asin_owner):,} ASINs")
    for o, n in sorted(payload["meta"]["per_owner"].items(), key=lambda x: -x[1]):
        print(f"    {o:24s} {n:6,d}  {', '.join(payload['meta']['categories_per_owner'][o])[:52]}")
    for fl in flags:
        print(f"  FLAG: {fl.get('issue')} {fl.get('column') or fl.get('names') or ''}")


if __name__ == "__main__":
    main()
