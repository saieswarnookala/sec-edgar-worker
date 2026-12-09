"""Dec 9 2026 (overnight research, Sai asked): real data for WHERE THE MONEY WAITS when the India crash filter is off.
Saves data/india_park_real.json with:
  - mutual-fund NAVs from AMFI via api.mfapi.in, for liquid funds and arbitrage funds (Direct Growth where it exists, and the
    Regular Growth plan for the longer history before 2013), several big AMCs each, so one fund's luck does not decide;
  - India short-term interest rates from FRED (monthly), to replace the flat 6%/yr liquid-fund assumption before fund data exists.
Each source is tried; failures are reported, nothing is invented. Research only, not financial advice."""
import json, time, re, urllib.request, urllib.parse, datetime as dt

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0 Safari/537.36", "Accept": "*/*"}
def get(u, tries=3):
    err = None
    for a in range(tries):
        try: return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40).read()
        except Exception as e: err = e; time.sleep(2 * (a + 1))
    print("  failed:", u[:100], str(err)[:120], flush=True); return None
OUT = {"note": "Real parking-asset data for the India tests (AMFI NAVs via mfapi.in; FRED rates). Research only.", "built": str(dt.date.today()), "funds": {}, "rates": {}, "log": []}
def mf_search(q):
    b = get("https://api.mfapi.in/mf/search?q=" + urllib.parse.quote(q)); return json.loads(b) if b else []
def mf_nav(code):
    b = get(f"https://api.mfapi.in/mf/{code}")
    if not b: return {}
    pts = {}
    for r in json.loads(b).get("data", []):
        try: pts[dt.datetime.strptime(r["date"], "%d-%m-%Y").date().isoformat()] = float(r["nav"])
        except Exception: pass
    return pts
CATS = {"liquid": (["ICICI Prudential Liquid Fund", "SBI Liquid Fund", "HDFC Liquid Fund", "Aditya Birla Sun Life Liquid Fund", "Nippon India Liquid Fund", "Kotak Liquid Fund"], r"liquid"),
        "arbitrage": (["Kotak Equity Arbitrage Fund", "ICICI Prudential Equity Arbitrage Fund", "SBI Arbitrage Opportunities Fund", "Nippon India Arbitrage Fund", "HDFC Arbitrage Fund", "Aditya Birla Sun Life Arbitrage Fund"], r"arbitrage"),
        "overnight": (["SBI Overnight Fund", "HDFC Overnight Fund", "ICICI Prudential Overnight Fund", "Nippon India Overnight Fund"], r"overnight|insta\s*cash")}
print("== mutual funds (mfapi.in)", flush=True)
for cat, (names, rx) in CATS.items():
    for nm in names:
        best = {"direct": None, "regular": None}
        for r in mf_search(nm):
            sn = r.get("schemeName", "")
            if not re.search(rx, sn, re.I) or not re.search(r"growth", sn, re.I) or re.search(r"idcw|dividend|bonus|weekly|daily|monthly|segregated|institutional|retail|super|plus|fof", sn, re.I): continue
            if not re.search(nm.split()[0], sn, re.I): continue
            kind = "direct" if re.search(r"direct", sn, re.I) else "regular"
            pts = mf_nav(r["schemeCode"]); time.sleep(0.25)
            if len(pts) < 250: continue
            if best[kind] is None or min(pts) < min(best[kind][2]) or (min(pts) == min(best[kind][2]) and len(pts) > len(best[kind][2])): best[kind] = (r["schemeCode"], sn, pts)
        for kind, b in best.items():
            if not b: OUT["log"].append(f"{cat}/{nm}/{kind}: none"); continue
            pts = sorted(b[2].items()); key = f"{cat}|{nm}|{kind}"
            OUT["funds"][key] = {"cat": cat, "kind": kind, "scheme": b[0], "name": b[1], "d": [d for d, _ in pts], "v": [round(v, 5) for _, v in pts]}
            msg = f"{key}: {b[1]} (scheme {b[0]}) {pts[0][0]} -> {pts[-1][0]} ({len(pts)} days)"; OUT["log"].append(msg); print(" ", msg, flush=True)
print("== FRED India short-term rates", flush=True)
for sid, label in (("IR3TIB01INM156N", "India 3-month interbank rate (OECD MEI), % a year, monthly"),
                   ("INTGSTINM193N", "India government securities: treasury bills (IMF IFS), % a year, monthly"),
                   ("IRSTCI01INM156N", "India call money / interbank immediate rate (OECD MEI), % a year, monthly"),
                   ("INTDSRINM193N", "India discount rate (IMF IFS), % a year, monthly")):
    b = get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}")
    if not b: OUT["log"].append(f"FRED {sid}: failed"); continue
    rows = [l.split(",") for l in b.decode("utf-8", "ignore").strip().splitlines()[1:]]
    pts = [(r[0], float(r[1])) for r in rows if len(r) == 2 and re.match(r"^-?\d+(\.\d+)?$", r[1].strip())]
    if len(pts) < 24: OUT["log"].append(f"FRED {sid}: too little ({len(pts)})"); continue
    OUT["rates"][sid] = {"label": label, "d": [d for d, _ in pts], "v": [v for _, v in pts]}
    msg = f"FRED {sid}: {label} {pts[0][0]} -> {pts[-1][0]} ({len(pts)} months), last {pts[-1][1]}"; OUT["log"].append(msg); print(" ", msg, flush=True)
json.dump(OUT, open("data/india_park_real.json", "w"), separators=(",", ":"))
print("saved data/india_park_real.json:", len(OUT["funds"]), "fund series,", len(OUT["rates"]), "rate series", flush=True)
