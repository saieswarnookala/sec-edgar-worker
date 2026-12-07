"""Dec 7 2026: real prices for the small-amount India options, saved to data/india_small_real.json for india_pit.py MODE=small.
Sources (each tried, failures reported, nothing invented):
  - mutual-fund NAVs (Direct, Growth) from AMFI via api.mfapi.in: Nifty200 Momentum 30 / Nifty 100 Low Volatility 30 / Nifty 50 index funds
  - official index total-return history from niftyindices.com (NSE Indices): NIFTY200 MOMENTUM 30, NIFTY100 LOW VOLATILITY 30, NIFTY 50
  - Yahoo: ETFs (NIFTYBEES, GOLDBEES, momentum and low-vol ETFs)
Research only, not financial advice."""
import json, time, re, urllib.request, urllib.parse, datetime as dt

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0 Safari/537.36", "Accept": "*/*"}
def get(u, data=None, headers=None, tries=3):
    for a in range(tries):
        try:
            r = urllib.request.Request(u, data=data, headers={**UA, **(headers or {})})
            return urllib.request.urlopen(r, timeout=40).read()
        except Exception as e:
            err = e; time.sleep(2 * (a + 1))
    print("  failed:", u[:90], str(err)[:120], flush=True); return None

OUT = {"note": "Real prices for the small-amount India tests (fund NAVs, official index history, ETFs). Research only.", "built": str(dt.date.today()), "series": {}, "log": []}
def save(key, label, source, pts):
    pts = sorted((d, v) for d, v in pts.items() if v and v > 0)
    if len(pts) < 60: OUT["log"].append(f"{key}: too little data ({len(pts)})"); print(" ", key, "too little data", len(pts)); return
    OUT["series"][key] = {"label": label, "source": source, "first": pts[0][0], "last": pts[-1][0], "n": len(pts), "d": [d for d, _ in pts], "v": [round(v, 4) for _, v in pts]}
    msg = f"{key}: {label} | {source} | {pts[0][0]} -> {pts[-1][0]} ({len(pts)} days)"; OUT["log"].append(msg); print(" ", msg, flush=True)

# ---- 1. mutual-fund NAVs (AMFI via mfapi.in); the Direct Growth plan with the longest history
def mf_search(q):
    b = get("https://api.mfapi.in/mf/search?q=" + urllib.parse.quote(q)); return json.loads(b) if b else []
def mf_nav(code):
    b = get(f"https://api.mfapi.in/mf/{code}")
    if not b: return None, {}
    j = json.loads(b); pts = {}
    for r in j.get("data", []):
        try: pts[dt.datetime.strptime(r["date"], "%d-%m-%Y").date().isoformat()] = float(r["nav"])
        except Exception: pass
    return j.get("meta", {}), pts
FUNDS = {"mf_mom30": (["Nifty200 Momentum 30", "Nifty 200 Momentum 30"], r"momentum\s*30"),
         "mf_lowvol30": (["Nifty 100 Low Volatility 30", "Nifty100 Low Volatility 30", "Low Volatility 30"], r"100\s*low\s*vol"),
         "mf_nifty50": (["UTI Nifty 50 Index Fund"], r"nifty\s*50\s*index")}
print("== mutual funds (mfapi.in)", flush=True)
for key, (qs, rx) in FUNDS.items():
    cands = {}
    for q in qs:
        for r in mf_search(q):
            nm = r.get("schemeName", "")
            if re.search(rx, nm, re.I) and re.search(r"direct", nm, re.I) and re.search(r"growth", nm, re.I) and not re.search(r"idcw|dividend|fof|fund of fund", nm, re.I):
                cands[r["schemeCode"]] = nm
    print(f"  {key}: {len(cands)} candidates: " + "; ".join(list(cands.values())[:8]), flush=True)
    best = None
    for code, nm in list(cands.items())[:12]:
        meta, pts = mf_nav(code)
        if pts and (best is None or min(pts) < min(best[2])): best = (code, nm, pts)
        time.sleep(0.3)
    if best: save(key, best[1], f"AMFI NAV via mfapi.in (scheme {best[0]})", best[2])
    else: OUT["log"].append(f"{key}: no fund found")

# ---- 2. official index total-return history (NSE Indices); asked a year at a time
print("== official indices (niftyindices.com)", flush=True)
H = {"Content-Type": "application/json; charset=UTF-8", "Origin": "https://www.niftyindices.com", "Referer": "https://www.niftyindices.com/reports/historical-data", "X-Requested-With": "XMLHttpRequest"}
def nse_index(name, y0):
    pts = {}; sample = None
    for y in range(y0, dt.date.today().year + 1):
        a, z = dt.date(y, 1, 1), min(dt.date(y, 12, 31), dt.date.today())
        ci = json.dumps({"name": name, "startDate": a.strftime("%d-%b-%Y"), "endDate": z.strftime("%d-%b-%Y"), "indexName": name}).replace('"', "'")
        b = get("https://www.niftyindices.com/Backpage.aspx/getTotalReturnIndexString", data=json.dumps({"cinfo": ci}).encode(), headers=H, tries=2)
        if not b: break
        try: rows = json.loads(json.loads(b)["d"])
        except Exception: print("  unreadable answer", b[:60]); break
        for r in rows:
            sample = sample or r
            dk = next((k for k in r if "date" in k.lower()), None); vk = next((k for k in r if "total" in k.lower() or "tri" in k.lower()), None)
            if not dk or not vk: continue
            try: pts[dt.datetime.strptime(r[dk].strip(), "%d %b %Y").date().isoformat()] = float(str(r[vk]).replace(",", ""))
            except Exception: pass
        time.sleep(0.5)
    print("  sample row:", json.dumps(sample)[:200] if sample else None, flush=True)
    return pts
import http.cookiejar
CJ = http.cookiejar.CookieJar(); OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CJ))
def cget(u, data=None, headers=None):
    try: return OP.open(urllib.request.Request(u, data=data, headers={**UA, **(headers or {})}), timeout=40).read()
    except Exception as e: print("  failed:", u[:80], str(e)[:100], flush=True); return None
def nse_index2(name, y0):
    """second try: open the page first (cookies), then ask; then NSE's own API (cookies from its home page)"""
    cget("https://www.niftyindices.com/reports/historical-data"); pts = {}; sample = None
    for y in range(y0, dt.date.today().year + 1):
        a, z = dt.date(y, 1, 1), min(dt.date(y, 12, 31), dt.date.today())
        ci = json.dumps({"name": name, "startDate": a.strftime("%d-%b-%Y"), "endDate": z.strftime("%d-%b-%Y"), "indexName": name}).replace('"', "'")
        b = cget("https://www.niftyindices.com/Backpage.aspx/getTotalReturnIndexString", data=json.dumps({"cinfo": ci}).encode(), headers=H)
        try: rows = json.loads(json.loads(b)["d"])
        except Exception: rows = []
        for r in rows:
            sample = sample or r
            dk = next((k for k in r if "date" in k.lower()), None); vk = next((k for k in r if "total" in k.lower() or "tri" in k.lower()), None)
            try: pts[dt.datetime.strptime(r[dk].strip(), "%d %b %Y").date().isoformat()] = float(str(r[vk]).replace(",", ""))
            except Exception: pass
        if y == y0 and not rows: print("  niftyindices with cookies: no rows for", name, (b or b"")[:80], flush=True); break
        time.sleep(0.4)
    if pts: print("  sample:", json.dumps(sample)[:160]); return pts, "NSE Indices (niftyindices.com) total return"
    cget("https://www.nseindia.com/"); cget("https://www.nseindia.com/reports-indices-historical-index-data")
    for y in range(y0, dt.date.today().year + 1):
        a, z = dt.date(y, 1, 1), min(dt.date(y, 12, 31), dt.date.today())
        b = cget("https://www.nseindia.com/api/historical/indicesHistory?" + urllib.parse.urlencode({"indexType": name, "from": a.strftime("%d-%m-%Y"), "to": z.strftime("%d-%m-%Y")}), headers={"Referer": "https://www.nseindia.com/reports-indices-historical-index-data", "Accept": "application/json"})
        try: j = json.loads(b); rows = j["data"]["indexCloseOnlineRecords"]
        except Exception: rows = []
        for r in rows:
            try: pts[dt.datetime.strptime(r["EOD_TIMESTAMP"], "%d-%b-%Y").date().isoformat()] = float(r["EOD_CLOSE_INDEX_VAL"])
            except Exception: pass
        if y == y0 and not rows: print("  nseindia API: no rows for", name, (b or b"")[:80], flush=True); break
        time.sleep(0.4)
    return pts, "NSE (nseindia.com) price index, no dividends"
for key, name, y0 in (("idx_mom30_tri", "NIFTY200 MOMENTUM 30", 2005), ("idx_lowvol30_tri", "NIFTY100 LOW VOLATILITY 30", 2004), ("idx_nifty50_tri", "NIFTY 50", 1999)):
    pts = nse_index(name, y0); src = "NSE Indices (niftyindices.com) total return"
    if not pts: pts, src = nse_index2(name, y0)
    if pts: save(key, name + (" total return index" if "total" in src else " price index"), src, pts)
    else: OUT["log"].append(f"{key}: niftyindices gave nothing")

# ---- 3. Yahoo ETFs (adjusted close)
print("== ETFs (Yahoo)", flush=True)
def yahoo(sym):
    b = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?period1=0&period2={int(time.time())}&interval=1d")
    if not b: return {}
    try:
        j = json.loads(b)["chart"]["result"][0]; q = j["indicators"]["quote"][0]
        adj = (j["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q["close"]
        return {dt.datetime.utcfromtimestamp(t).date().isoformat(): v for t, v in zip(j["timestamp"], adj) if v}
    except Exception as e: print("  ", sym, "unreadable", str(e)[:80]); return {}
for sym in ("NIFTYBEES.NS", "GOLDBEES.NS", "LIQUIDBEES.NS", "MOMOMENTUM.NS", "MOM30IETF.NS", "MOMENTUM.NS", "LOWVOLIETF.NS", "LOWVOL1.NS", "LOWVOL.NS"):
    pts = yahoo(sym)
    if pts: save("etf_" + sym.split(".")[0].lower(), sym, "Yahoo adjusted close", pts)
    else: OUT["log"].append(f"etf {sym}: nothing")

import os; os.makedirs("data", exist_ok=True)
json.dump(OUT, open("data/india_small_real.json", "w"), separators=(",", ":"))
print("SAVED", len(OUT["series"]), "series:", ", ".join(OUT["series"]), flush=True)
