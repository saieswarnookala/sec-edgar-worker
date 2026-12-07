"""Read-only diagnosis (Dec 7 2026): print the Alpaca daily bars the dip bot reads for one symbol (same request: 1Day, adjustment=all,
feed=sip), the raw bars, and Alpaca's corporate actions for it. Prints prices only, never keys. Usage: SYM=IP python scripts/diag_alpaca_ip.py"""
import os, json, urllib.request, urllib.parse, datetime
SYM = os.environ.get("SYM", "IP"); H = {"APCA-API-KEY-ID": os.environ["APCA_API_KEY_ID"], "APCA-API-SECRET-KEY": os.environ["APCA_API_SECRET_KEY"]}
def get(path, q):
    u = "https://data.alpaca.markets" + path + "?" + urllib.parse.urlencode(q)
    return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers=H), timeout=30).read())
start = (datetime.date.today() - datetime.timedelta(days=430)).isoformat(); end = (datetime.date.today() - datetime.timedelta(days=1)).isoformat() + "T23:59:00Z"
for adj in ("all", "split", "raw"):
    bars, tok = [], None
    while True:
        q = {"symbols": f"{SYM},SPY", "timeframe": "1Day", "start": start, "end": end, "adjustment": adj, "feed": "sip", "limit": "10000"}
        if tok: q["page_token"] = tok
        js = get("/v2/stocks/bars", q); bars += (js.get("bars") or {}).get(SYM, []); tok = js.get("next_page_token")
        if not tok: break
    c = [b["c"] for b in bars]
    print(f"== {SYM} adjustment={adj}: {len(c)} bars, min close {min(c) if c else None}, closes <= 0: {sum(1 for x in c if x <= 0)}")
    for b in bars[-8:]: print("  ", b["t"][:10], "close", b["c"])
    bad = [(b["t"][:10], b["c"]) for b in bars if b["c"] <= 0][:10]
    if bad: print("   non-positive closes:", bad)
    if len(c) >= 200: print(f"   200-day average {sum(c[-199:]) / 199:.2f}, close 5 days back {c[-5]}")
snap = get("/v2/stocks/snapshots", {"symbols": f"{SYM},SPY", "feed": "iex"})
print("== snapshot (IEX):", {k: (v.get("latestTrade") or {}).get("p") for k, v in snap.items()})
try:
    ca = get("/v1/corporate-actions", {"symbols": SYM, "start": (datetime.date.today() - datetime.timedelta(days=120)).isoformat(), "end": (datetime.date.today() + datetime.timedelta(days=30)).isoformat()})
    print("== corporate actions:", json.dumps(ca.get("corporate_actions", ca))[:1500])
except Exception as e: print("corporate actions request failed:", str(e)[:200])
