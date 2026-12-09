"""Dec 9 2026 (overnight research): real NAVs of Indian momentum / alpha index funds, to find which real fund best matches what our
backtests say works (momentum among the most-traded stocks). Saves data/india_fundmatch_real.json. AMFI NAVs via api.mfapi.in
(Direct Growth plans). Each source is tried; failures are reported, nothing is invented. Research only, not financial advice."""
import json, time, re, urllib.request, urllib.parse, datetime as dt
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0 Safari/537.36", "Accept": "*/*"}
def get(u, tries=3):
    err = None
    for a in range(tries):
        try: return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40).read()
        except Exception as e: err = e; time.sleep(2 * (a + 1))
    print("  failed:", u[:100], str(err)[:120], flush=True); return None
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
KINDS = {"mom30_200": (["Nifty200 Momentum 30", "Nifty 200 Momentum 30"], r"200\s*momentum\s*30"),
         "mid150_mom50": (["Midcap150 Momentum 50", "Midcap 150 Momentum 50", "Nifty Midcap150 Momentum"], r"mid\s*cap\s*150\s*momentum\s*50"),
         "n500_mom50": (["Nifty500 Momentum 50", "Nifty 500 Momentum 50"], r"500\s*momentum\s*50"),
         "alpha50": (["Nifty Alpha 50", "Alpha 50 Index"], r"alpha\s*50"),
         "multicap_mq50": (["Multicap Momentum Quality 50", "Momentum Quality 50"], r"momentum\s*quality\s*50")}
OUT = {"note": "Real NAVs of Indian momentum/alpha index funds (Dec 9 2026). Research only.", "built": str(dt.date.today()), "funds": {}, "log": []}
for kind, (qs, rx) in KINDS.items():
    seen = {}
    for q in qs:
        for r in mf_search(q):
            sn = r.get("schemeName", "")
            if re.search(rx, sn, re.I) and re.search(r"direct", sn, re.I) and re.search(r"growth", sn, re.I) and not re.search(r"idcw|dividend|fof|fund of fund", sn, re.I):
                seen[r["schemeCode"]] = sn
    print(f"{kind}: {len(seen)} candidates", flush=True)
    for code, sn in list(seen.items())[:10]:
        pts = mf_nav(code); time.sleep(0.25)
        if len(pts) < 120: continue
        p = sorted(pts.items()); key = f"{kind}|{code}"
        OUT["funds"][key] = {"kind": kind, "scheme": code, "name": sn, "d": [d for d, _ in p], "v": [round(v, 5) for _, v in p]}
        msg = f"{key}: {sn} {p[0][0]} -> {p[-1][0]} ({len(p)} days)"; OUT["log"].append(msg); print(" ", msg, flush=True)
json.dump(OUT, open("data/india_fundmatch_real.json", "w"), separators=(",", ":"))
print("saved", len(OUT["funds"]), "fund series", flush=True)
