"""Regression tests for extract_prices.money_cell: the BLOS screen price-cell parser.

Covers the original single-line format and the two-line format BLOS introduced on 2026-10-08
('€15.49\\ndb:€17.09' - live recalculation above, stored price below; the stored 'db:' value is the
dashboard's price, it equals the API recommended_price). Exit 1 on any failure.

    python test_money_cell.py
"""
import pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "03_SQL"))
from extract_prices import money_cell, money_top  # noqa: E402

CASES = [
    # --- old format: one line (unchanged behaviour) ---
    ("£12.49", "12.49"),
    ("€15.49", "15.49"),
    ("1,234.56", "1234.56"),          # thousands separator stripped
    ("0.99", "0.99"),
    ("—", None),                      # em dash = BLOS shows no price
    ("-", None),
    ("", None),
    ("abc", False),                   # junk must fail loudly, never become 0
    ("£12.49 extra", False),
    # --- new format (2026-10-08): live recalc + stored 'db:' price -> stored price wins ---
    ("€15.49\ndb:€17.09", "17.09"),
    ("£1.79\ndb:£1.81", "1.81"),
    ("€1,215.49\ndb:€1,317.09", "1317.09"),
    ("€15.49\ndb: €17.09", "17.09"),  # space after 'db:'
    # --- malformed multi-line: always loud, never a guess ---
    ("db:€17.09", False),             # 'db:' line alone (first line must be the money recalc)
    ("€15.49\n€17.09", False),        # second line without 'db:'
    ("abc\ndb:€17.09", False),        # first line not money
    ("€15.49\ndb:abc", False),
    ("€1\n€2\ndb:€3", False),         # three lines is an unknown format
]

# money_top = the displayed top line (postage derivation pairs top vs top - one BLOS calculation pass;
# 2026-10-09 electricalsone-de: rec '€6.49\ndb:€7.49' + exc '€6.49' must give N, matching API carrier_incl False)
TOP_CASES = [
    ("£12.49", "12.49"),
    ("—", None),
    ("", None),
    ("abc", False),
    ("€6.49\ndb:€7.49", "6.49"),      # top line, not the stored db: line
    ("€1,215.49\ndb:€1,317.09", "1215.49"),
]

fails = 0
for fn, cases in ((money_cell, CASES), (money_top, TOP_CASES)):
    for raw, want in cases:
        got = fn(raw)
        ok = got == want and type(got) is type(want)
        fails += not ok
        print(("PASS " if ok else "FAIL ") + f"{fn.__name__}({raw!r}) = {got!r}" + ("" if ok else f"  (want {want!r})"))
n = len(CASES) + len(TOP_CASES)
print(f"{n - fails}/{n} passed")
sys.exit(1 if fails else 0)
