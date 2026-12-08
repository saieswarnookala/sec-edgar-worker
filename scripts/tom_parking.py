"""Turn-of-month parking for the dip bot's IDLE money (Dec 8 2026; Sai asked). Research only, not financial advice.
Today's parking rule (scripts/paper-dip.mjs parkSymbol/bondParkSymbol): when SPY is above its 100-day average, idle money sits in the
Clear Leader ETF (approximated here by SPY); otherwise IEF if IEF is above its 100-day average; else cash (T-bills).
Idea: stocks have earned much of their return around the month change, so hold SPY only in that window and bonds/cash otherwise.
  P0 today's rule (SPY when SPY > 100-day avg, else IEF if trending, else cash)
  P1 turn-of-month + trend: SPY only on days -3..+3 around month-end AND SPY > 100-day avg; otherwise IEF if trending, else cash
  P2 turn-of-month only: SPY on days -3..+3 whatever the trend; otherwise IEF if trending, else cash
  (day 0 = last trading day of the month, +1 = first day of the next month; to earn day t's return the money moves at the close of t-1)
Costs 0.02% per side per switch. Data: Yahoo daily total-return closes, SPY, IEF (from 2002), ^IRX for cash. Decisions use the prior close.
Rules fixed BEFORE running; P1 or P2 is ADOPTED over P0 only if ALL hold:
  Q1 whole period: (per year >= P0 + 0.5 and worst >= P0 - 2) OR (worst >= P0 + 4 and per year >= P0 - 0.5)
  Q2 each half (2003-2014, 2015-2026): per year >= P0 - 0.5;  Q3 2016-2026: per year >= P0;  Q4 the neighbour windows (-4..+3, -2..+2) pass Q1.
Note: this only changes the idle money, so the effect on the whole bot is roughly (share of money idle) x (difference here). DRY=1: fake data."""
import os, json, time, urllib.request, urllib.parse
import numpy as np, pandas as pd
DRY = os.environ.get("DRY") == "1"
def yahoo(sym):
    err = None
    for a in range(4):
        try:
            u = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?period1=0&period2={int(time.time())}&interval=1d&events=div%2Csplit"
            j = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=60))["chart"]["result"][0]
            adj = (j["indicators"].get("adjclose") or [{}])[0].get("adjclose") or j["indicators"]["quote"][0]["close"]
            s = pd.Series(adj, index=pd.to_datetime([time.strftime("%Y-%m-%d", time.gmtime(t)) for t in j["timestamp"]])).dropna()
            s = s[s > 0]; return s[~s.index.duplicated()].sort_index()
        except Exception as e: err = e; time.sleep(3 * (a + 1))
    raise RuntimeError(f"{sym}: {err}")
if DRY:
    idx = pd.bdate_range("2001-01-02", "2026-12-07"); rng = np.random.default_rng(7)
    spy = pd.Series(100 * np.exp(np.cumsum(rng.normal(0.0004, 0.012, len(idx)))), idx); ief = pd.Series(80 * np.exp(np.cumsum(rng.normal(0.00015, 0.004, len(idx)))), idx)
    irx = pd.Series(2.0, idx)
else:
    spy, ief, irx = yahoo("SPY"), yahoo("IEF"), yahoo("^IRX")
    for s, x in (("SPY", spy), ("IEF", ief), ("^IRX", irx)): print("ticker check", s, len(x), x.index[0].date(), x.index[-1].date(), flush=True)
df = pd.concat({"spy": spy, "ief": ief, "irx": irx}, axis=1).dropna(subset=["spy"]).ffill()
df = df[df.index >= ief.index[0]].dropna()
r = df[["spy", "ief"]].pct_change(); r["cash"] = (df["irx"].shift(1) / 100) / 252
ma_s = df["spy"].rolling(100).mean(); ma_i = df["ief"].rolling(100).mean()
up_s = (df["spy"] > ma_s).shift(1, fill_value=False); up_i = (df["ief"] > ma_i).shift(1, fill_value=False)   # known at the prior close
# trading-day position relative to month-end: 0 = last day of the month, +1 = first day of the next, -1 = day before the last ...
mon = df.index.to_period("M"); pos_end = pd.Series(0, index=df.index); pos_start = pd.Series(0, index=df.index)
for m in mon.unique():
    ix = np.where(mon == m)[0]; n = len(ix)
    pos_end.iloc[ix] = np.arange(n) - (n - 1)          # 0 on the last day, -1, -2 ... before it
    pos_start.iloc[ix] = np.arange(n) + 1              # +1 on the first day
def in_window(lo, hi):
    return (pos_end >= lo) | (pos_start <= hi)         # lo <= 0 (days before month-end), hi >= 1 (days after)
START = df.index[0] + pd.Timedelta(days=160)
def run(rule):
    hold = pd.Series(rule, index=df.index); hold = hold[hold.index >= START]
    rr = pd.Series([r.loc[d, h] if np.isfinite(r.loc[d, h]) else 0.0 for d, h in hold.items()], index=hold.index)
    sw = (hold != hold.shift(1)) & hold.shift(1).notna(); rr = rr - sw * 0.0004
    eq = (1 + rr).cumprod(); return eq, hold, int(sw.sum())
def stats(eq, a=None, b=None):
    e = eq[(eq.index >= (a or eq.index[0])) & (eq.index <= (b or eq.index[-1]))]
    if len(e) < 30: return None
    e = e / e.iloc[0]; yrs = (e.index[-1] - e.index[0]).days / 365.25
    return {"per_year": round(100 * (e.iloc[-1] ** (1 / yrs) - 1), 2), "worst_drop": round(100 * float((e / e.cummax() - 1).min()), 1)}
def P0(): return np.where(up_s, "spy", np.where(up_i, "ief", "cash"))
def P1(lo=-3, hi=3): w = in_window(lo, hi).values; return np.where(w & up_s.values, "spy", np.where(up_i, "ief", "cash"))
def P2(lo=-3, hi=3): w = in_window(lo, hi).values; return np.where(w, "spy", np.where(up_i, "ief", "cash"))
V = {"P0 today's rule": P0(), "P1 turn-of-month + trend": P1(), "P2 turn-of-month only": P2(),
     "P1 window -4..+3": P1(-4, 3), "P1 window -2..+2": P1(-2, 2), "P2 window -4..+3": P2(-4, 3), "P2 window -2..+2": P2(-2, 2), "SPY always (reference)": np.full(len(df), "spy")}
PER = {"whole": (None, None), "2003-2014": ("2003-01-01", "2014-12-31"), "2015-2026": ("2015-01-01", None), "2016-2026": ("2016-01-01", None), "T+1 era (Jun 2024+)": ("2024-06-01", None)}
RES = {}
for nm, rule in V.items():
    eq, hold, nsw = run(rule); yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    RES[nm] = {p: stats(eq, *ab) for p, ab in PER.items()}; RES[nm]["switches_per_year"] = round(nsw / yrs, 1); RES[nm]["share_in_spy_pct"] = round(100 * float((hold == "spy").mean()), 1)
    print(nm, json.dumps(RES[nm]), flush=True)
def Q1(x, b): return bool((x["per_year"] >= b["per_year"] + 0.5 and x["worst_drop"] >= b["worst_drop"] - 2) or (x["worst_drop"] >= b["worst_drop"] + 4 and x["per_year"] >= b["per_year"] - 0.5))
b = RES["P0 today's rule"]; CHK = {}
for nm, nb in (("P1 turn-of-month + trend", ("P1 window -4..+3", "P1 window -2..+2")), ("P2 turn-of-month only", ("P2 window -4..+3", "P2 window -2..+2"))):
    x = RES[nm]
    v = {"Q1_whole_period": Q1(x["whole"], b["whole"]), "Q2_halves": bool(all(x[h]["per_year"] >= b[h]["per_year"] - 0.5 for h in ("2003-2014", "2015-2026"))),
         "Q3_2016_2026": bool(x["2016-2026"]["per_year"] >= b["2016-2026"]["per_year"]), "Q4_neighbour_windows": bool(all(Q1(RES[n]["whole"], b["whole"]) for n in nb))}
    v["adopt"] = all(v.values()); CHK[nm] = v; print("CHECK", nm, v, flush=True)
OUT = {"note": __doc__.split("\n")[0], "built": time.strftime("%Y-%m-%d"), "from": str(START.date()), "results": RES, "checks": CHK,
       "verdict": {k: ("ADOPT" if v["adopt"] else "keep today's rule") for k, v in CHK.items()},
       "rules": "Q1 +0.5 pt/yr without a fall 2 pts deeper (or a fall 4 pts smaller within 0.5); Q2 each half within 0.5; Q3 2016-2026 at least equal; Q4 neighbour windows pass Q1. Fixed before running.",
       "caveat": "Idle money only; Clear Leader ETF approximated by SPY; earlier test (data/month_end.json, Nov 15) found the month-change edge weak since 2016 and gone since mid-2024."}
os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/tom_parking.json" if not DRY else "/tmp/tom_parking_dry.json", "w"), indent=1, default=float); print("VERDICT", OUT["verdict"], flush=True)
