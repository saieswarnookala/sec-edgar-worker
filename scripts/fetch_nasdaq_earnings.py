"""Earnings beat/miss history from Nasdaq's public earnings calendar (Dec 3 2026, research only, not financial advice).
One request per weekday 2015-11-16 .. END: every company reporting that day with EPS, consensus forecast and % surprise.
Writes data/earnings_surprise.json {tickers: {SYM: [[date, 'pre'|'post'|'', surprise_pct|None, forecast|None, eps|None], ...]}, days_done: [...]}
Symbols use the replay's style (BRK.B / BRK/B -> BRK-B). Resumable: days already done are skipped.
Stops with exit code 3 if Nasdaq refuses us (e.g. blocks the server's IP) so the VM can run it instead:
  python3 scripts/fetch_nasdaq_earnings.py       (NQ_SLEEP seconds between requests, default 0.7; NQ_END default yesterday)
"""
import json, os, re, sys, time, datetime as dt, urllib.request

OUT = os.environ.get("NQ_OUT", "data/earnings_surprise.json")
SLEEP = float(os.environ.get("NQ_SLEEP", "0.7"))
START = dt.date(2015, 11, 16)
END = dt.date.fromisoformat(os.environ["NQ_END"]) if os.environ.get("NQ_END") else dt.date.today() - dt.timedelta(days=1)
HDR = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
       "Accept": "application/json, text/plain, */*", "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"}


def money(x):
    """'$0.40' -> 0.4, '($0.12)' -> -0.12, 'N/A' / '' -> None"""
    if not x:
        return None
    s = str(x).strip(); neg = s.startswith("(") or s.startswith("-")
    s = re.sub(r"[^0-9.]", "", s)
    try:
        return round(-float(s) if neg else float(s), 4) if s else None
    except ValueError:
        return None


def pct(x):
    try:
        return round(float(str(x).replace("%", "").replace(",", "")), 4)
    except (TypeError, ValueError):
        return None


def sym(s):
    return re.sub(r"[./]", "-", (s or "").strip().upper())


def parse(js, day):
    """rows of one calendar day -> [(SYM, [day, time, surprise, forecast, eps])]"""
    out = []
    for r in ((js or {}).get("data") or {}).get("rows") or []:
        t = (r.get("time") or "").lower()
        tm = "pre" if "pre" in t else "post" if "after" in t else ""
        eps, fc = money(r.get("eps")), money(r.get("epsForecast"))
        sp = pct(r.get("surprise"))
        if sp is None and eps is not None and fc not in (None, 0):
            sp = round((eps - fc) / abs(fc) * 100, 4)
        if r.get("symbol"):
            out.append((sym(r["symbol"]), [day, tm, sp, fc, eps]))
    return out


def get(day):
    req = urllib.request.Request(f"https://api.nasdaq.com/api/calendar/earnings?date={day}", headers=HDR)
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.loads(r.read().decode())


def main():
    data = json.load(open(OUT)) if os.path.exists(OUT) else {"tickers": {}, "days_done": []}
    done = set(data.get("days_done") or [])
    days = [START + dt.timedelta(d) for d in range((END - START).days + 1)]
    todo = [d.isoformat() for d in days if d.weekday() < 5 and d.isoformat() not in done]
    print(f"nasdaq earnings: {len(done)} days cached, {len(todo)} to fetch ({START} .. {END})", flush=True)
    fails = rows = 0; t0 = time.time()
    for n, day in enumerate(todo):
        js = None
        for a in range(3):
            try:
                js = get(day); break
            except Exception as e:
                err = str(e)[:100]; time.sleep(2 * (a + 1))
        if js is None:
            fails += 1; print(f"  {day}: failed ({err})", flush=True)
            if fails >= 15 and fails > n // 3:
                print("::error::Nasdaq is refusing requests from this machine; saved progress. Run this script on the VM instead.", flush=True)
                break
            continue
        for s, row in parse(js, day):
            lst = data["tickers"].setdefault(s, [])
            if row not in lst:
                lst.append(row); rows += 1
        done.add(day)
        if n % 100 == 99:
            data["days_done"] = sorted(done); json.dump(data, open(OUT, "w"), separators=(",", ":"))
            print(f"  {n + 1}/{len(todo)} days, {rows} rows ({time.time() - t0:.0f}s)", flush=True)
        time.sleep(SLEEP)
    for k_, v in data["tickers"].items():            # sort by date; one row per (date, time) keeping the one with a surprise figure
        best = {}
        for r in v:
            kk = (r[0], r[1])
            if kk not in best or (best[kk][2] is None and r[2] is not None): best[kk] = r
        data["tickers"][k_] = sorted(best.values(), key=lambda r: (r[0], r[1]))
    data["days_done"] = sorted(done); data["built"] = dt.date.today().isoformat(); data["source"] = "api.nasdaq.com/api/calendar/earnings"
    json.dump(data, open(OUT, "w"), separators=(",", ":"))
    left = len([d for d in days if d.weekday() < 5 and d.isoformat() not in done])
    print(f"nasdaq earnings: +{rows} rows, {len(data['tickers'])} symbols, {left} weekdays still missing, {fails} failed", flush=True)
    if left > 0.05 * len(days):
        sys.exit(3)


if __name__ == "__main__":
    main()
