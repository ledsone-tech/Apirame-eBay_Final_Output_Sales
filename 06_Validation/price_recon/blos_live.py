"""Read-only live BLOS pull (API all fields + SKU Price screen) into the scratchpad. Reuses extract_prices.py functions;
writes NO project snapshot. Credentials are read inside extract_prices.blos_creds and never printed."""
import gzip, http.cookiejar, json, os, sys, urllib.request
sys.path.insert(0, r"C:\Users\LED 222\eBay_Final_Output_Sales\03_SQL")
import extract_prices as ep

OUT = sys.argv[1]
os.makedirs(OUT, exist_ok=True)
cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
u, p = ep.blos_creds()
ep.get(op, ep.BLOS + "/api/auth/login", json.dumps({"username": u, "password": p}).encode())
assert any(c.name == "session" for c in cj), "no session"
api_n = {}
for ch in ep.CHANNELS:
    raw = ep.get(op, f"{ep.BLOS}/api/listing-channel-price?platform=ebay&channel={ch}")
    d = json.loads(raw)
    api_n[ch] = len(d)
    with gzip.open(os.path.join(OUT, f"blos_api_{ch}.json.gz"), "wb") as f:
        f.write(raw)
screen = ep.blos_screen(u, p, api_n)
del u, p
for ch, s in screen.items():
    with gzip.open(os.path.join(OUT, f"blos_screen_{ch}.json.gz"), "wb") as f:
        f.write(json.dumps({"columns": ["sku", "product_cost_healthy", "rec_price_exc_postage", "recommended_price",
                                        "live_price", "carrier_charge"], "rows": s["rows"]}).encode())
print("api rows", api_n, "screen priced", {c: len(s["rec"]) for c, s in screen.items()})
