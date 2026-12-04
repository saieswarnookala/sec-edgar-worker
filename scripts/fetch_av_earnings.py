"""Earnings beat/miss history for the replay's stocks (Dec 3 2026, research only, not financial advice).
Alpha Vantage EARNINGS: per quarter reportedDate, reportTime, estimatedEPS, reportedEPS, surprisePercentage.
Writes data/av_earnings.json {tickers: {SYM: [[reportedDate, 'pre'|'post'|'', surprise_pct|None, est|None, rep|None], ...]}}
(2015 onward only). Resumable: tickers already in the file are skipped. Stops cleanly when the key's daily limit is hit.
Tickers with a '-YYYYMM' suffix (old symbols reused by another company) are skipped: the replay treats them as 'unknown'.
Usage: ALPHAVANTAGE_KEY=... python scripts/fetch_av_earnings.py   (AV_SLEEP seconds between calls, default 0.85 = ~70/min)
"""
import json, os, re, sys, time, urllib.request, urllib.parse

OUT = os.environ.get("AV_OUT", "data/av_earnings.json")
KEY = os.environ.get("ALPHAVANTAGE_KEY", "")
SLEEP = float(os.environ.get("AV_SLEEP", "0.85"))
SINCE = "2015-01-01"


def num(x):
    try:
        return None if x in (None, "", "None") else round(float(x), 4)
    except ValueError:
        return None


def rows(js):
    out = []
    for q in js.get("quarterlyEarnings") or []:
        d = q.get("reportedDate") or ""
        if d < SINCE:
            continue
        t = (q.get("reportTime") or "").lower()
        out.append([d, "pre" if t.startswith("pre") else "post" if t.startswith("post") else "", num(q.get("surprisePercentage")), num(q.get("estimatedEPS")), num(q.get("reportedEPS"))])
    return sorted(out)


def get(sym):
    url = "https://www.alphavantage.co/query?" + urllib.parse.urlencode({"function": "EARNINGS", "symbol": sym, "apikey": KEY})
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.loads(r.read().decode())


def main():
    if not KEY:
        print("ALPHAVANTAGE_KEY is not set; nothing fetched", flush=True); return
    data = json.load(open(OUT)) if os.path.exists(OUT) else {"tickers": {}}
    items = json.load(open("data/sec_8k_items.json"))["tickers"]
    want = [t for t in sorted(items) if not re.search(r"-\d{6}$", t)]
    todo = [t for t in want if t not in data["tickers"]]
    print(f"av earnings: {len(want)} tickers, {len(want) - len(todo)} cached, {len(todo)} to fetch", flush=True)
    got = empty = 0; stop = None; t0 = time.time()
    for n, sym in enumerate(todo):
        js = None
        for a in range(4):
            try:
                js = get(sym)
            except Exception as e:      # network hiccup
                js = {"_err": str(e)[:120]}
            msg = js.get("Information") or js.get("Note") or ""
            if msg:
                if re.search(r"per day|daily|premium", msg, re.I) and "per minute" not in msg.lower():
                    stop = msg[:200]; break
                time.sleep(20 * (a + 1)); continue   # per-minute limit: wait and retry
            if "_err" in js:
                time.sleep(3 * (a + 1)); continue
            break
        if stop:
            break
        if js is None or "_err" in js or js.get("Information") or js.get("Note"):
            continue                    # not saved: retried on the next run
        r = rows(js); data["tickers"][sym] = r; got += 1; empty += not r
        if n % 50 == 49:
            json.dump(data, open(OUT, "w"), separators=(",", ":")); print(f"  {n + 1}/{len(todo)} ({time.time() - t0:.0f}s)", flush=True)
        time.sleep(SLEEP)
    data["built"] = time.strftime("%Y-%m-%d")
    json.dump(data, open(OUT, "w"), separators=(",", ":"))
    left = len([t for t in want if t not in data["tickers"]])
    print(f"av earnings: fetched {got} ({empty} with no quarters since 2015), {left} still missing" + (f" | STOPPED: {stop}" if stop else ""), flush=True)
    if left > 0.1 * len(want):
        print(f"::error::only {len(want) - left} of {len(want)} tickers have earnings history; saved progress, re-run later to finish", flush=True); sys.exit(3)


if __name__ == "__main__":
    main()
