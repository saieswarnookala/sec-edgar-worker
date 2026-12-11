"""Dip size 10% vs 11% vs 12% on the long history (Dec 11 2026, Sai). Research only, not financial advice.
Daily replay 1999-2026 (point-in-time S&P 500) of the dip bot's 3:45 rules (v3.0: stock dips + ETF dips + IEF bonds when SPY is below
its 100-day average + Clear Leader parking) with the live earnings filter (skip dips with earnings in the next 5 days or in the last
5 days). The 15-minute checks and the +5% target of v3.2 need 5-minute bars, which only exist from 2016: that part is in
data/intraday_dipthreshold.json. This file is the 27-year check that the same answer holds in 2000-02 and 2008.
  GOOD  = decide and fill at the close, 0.05% per side stocks, 0.02% ETFs
  REAL  = decide at the close, fill at the next open, 0.15% per side stocks, 0.05% ETFs (Sai's usual 'realistic')
Ways to keep the worst drop small, each tried on 10/11/12%: per-position stop-loss (-8/-10/-15%, at the close), 10 slots x 8%,
7 slots x 10%, no new buys while SPY is below its 100/200-day average, pause new buys while the account is 8/10/12% below its high.
DRY=1: fake ETF data (code test only)."""
import os, sys, json
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stack_and_rebound as S
OUT = os.environ.get("OUT_FILE") or ("data/dip_threshold_daily.json" if not S.DRY else "/tmp/dip_threshold_daily_dry.json")
D, dn, t0 = S.D, S.dn, S.t0
ds = np.array([str(d)[:10] for d in dn])

# live earnings filter: skip a dip if the stock reports in the next 5 trading days or reported in the last 5 (8-K item 2.02)
ahead5 = np.zeros((D, S.J), bool); after5 = np.zeros((D, S.J), bool); nrep = 0
try:
    IT = json.load(open("data/sec_8k_items.json"))["tickers"]
    for j, tk in enumerate(S.tick):
        for d, mi, it in IT.get(tk) or []:
            if not ({"2.02", "12"} & set((it or "").split(","))): continue
            i = int(np.searchsorted(ds, d))
            if i >= D: continue
            if ds[i] == d and mi is not None and mi > 15 * 60 + 45: i += 1
            nrep += 1; ahead5[max(0, i - 5):i, j] = True; after5[i:i + 5, j] = True
except FileNotFoundError: print("no data/sec_8k_items.json: earnings filter off", flush=True)
EARNSKIP = ahead5 | after5
print(f"earnings releases {nrep}; stock-days skipped {EARNSKIP[t0:].mean():.1%}", flush=True)
spy = pd.Series(S.SP)
NB = {m: np.r_[(spy < spy.rolling(m).mean()).values] for m in (100, 200)}   # day t = SPY's close on day t (decided at that close)

PERIODS = [("1999-2026", "1999-01-01", "2100-01-01"), ("2016-2026", "2016-01-01", "2100-01-01"), ("1999-2002", "1999-01-01", "2003-01-01"),
           ("2003-2007", "2003-01-01", "2008-01-01"), ("2008-2009", "2008-01-01", "2010-01-01"), ("2010-2015", "2010-01-01", "2016-01-01"),
           ("2016-2020", "2016-01-01", "2021-01-01"), ("2021-2026", "2021-01-01", "2100-01-01")]
def stats(curve, trades, trace):
    o = {}
    for name, a, b in PERIODS:
        ix = np.flatnonzero((dn >= np.datetime64(a)) & (dn < np.datetime64(b)) & (np.arange(D) >= t0))
        cv = curve[ix] / curve[max(ix[0] - 1, t0 - 1)] if ix[0] > t0 else curve[ix] / 1.0; y = len(ix) / 252
        cagr = round((cv[-1] ** (1 / y) - 1) * 100, 1); dd = round(float((cv / np.maximum.accumulate(np.r_[1.0, cv])[1:] - 1).min()) * 100, 1)
        if name in ("1999-2026", "2016-2026"): o[name] = {"per_year_pct": cagr, "worst_drop_pct": dd}
        else: o.setdefault("periods", {})[name] = cagr
    tr = np.array([x[2] for x in trades]) if trades else np.zeros(0); yrs = (D - t0) / 252
    o.update({"trades_per_year": round(len(tr) / yrs, 1), "win_pct": round(float((tr > 0).mean()) * 100, 1) if len(tr) else None,
              "avg_trade_pct": round(float(tr.mean()) * 100, 2) if len(tr) else None,
              "in_dips_pct": round((1 - float(np.mean([x[1] for x in trace]))) * 100, 1) if trace else None})
    yc = pd.Series(curve[t0:], index=pd.DatetimeIndex(dn[t0:])).resample("YE").last(); prev = np.r_[1.0, yc.values[:-1]]
    o["years"] = {str(k.year): round((v / p - 1) * 100, 1) for k, v, p in zip(yc.index, yc.values, prev)}
    return o
GOOD, REAL = dict(fill="close", park="cl"), dict(fill="open", park="cl", cs=0.0015, ce=0.0005)
BASE = dict(etf=True, bond=True)
V = []
for d_ in (0.10, 0.11, 0.12):
    sig = S.make_sig(d_) & ~EARNSKIP; n = f"dip {int(round(d_ * 100))}%"
    for sc, kw in (("GOOD", GOOD), ("REAL", REAL)):
        b = {**BASE, **kw, "sig": sig}
        V += [(f"{sc} | {n}", b)]
        V += [(f"{sc} | {n} | stop-loss -{int(sl * 100)}%", {**b, "stop": sl}) for sl in (0.08, 0.10, 0.15)]
        V += [(f"{sc} | {n} | 10 slots x 8%", {**b, "w0": 0.08}), (f"{sc} | {n} | 7 slots x 10%", {**b, "slots": 7})]
        V += [(f"{sc} | {n} | no new buys while SPY < its {m}-day", {**b, "nobuy": NB[m]}) for m in (100, 200)]
        V += [(f"{sc} | {n} | pause buys while account is {int(pz * 100)}% below its high", {**b, "pause": pz}) for pz in (0.08, 0.10, 0.12)]
# check: the new switches off must equal the plain run
_a = S.sim(**BASE, **GOOD, sig=S.make_sig(0.10))[0]; _b = S.sim(**BASE, **GOOD, sig=S.make_sig(0.10), pause=None, nobuy=None, w0=0.10, slots=10)[0]
assert np.allclose(_a, _b), "switches off != plain run"
RES = {}
for name, kw in V:
    tr = []; c, t = S.sim(**kw, trace=tr); RES[name] = r = stats(c, t, tr)
    print(f"{name:66s} {r['1999-2026']['per_year_pct']:>5}%/yr worst {r['1999-2026']['worst_drop_pct']:>6}% | 2016-26 {r['2016-2026']['per_year_pct']:>5}% worst {r['2016-2026']['worst_drop_pct']:>6}% | "
          f"{r['trades_per_year']}/yr win {r['win_pct']}% inv {r['in_dips_pct']}% | " + " ".join(f"{k} {v}" for k, v in r["periods"].items()), flush=True)
spyc = S.SP[t0:] / S.SP[t0 - 1]; SPYS = {"per_year_pct": round((spyc[-1] ** (252 / len(spyc)) - 1) * 100, 1), "worst_drop_pct": round(float((spyc / np.maximum.accumulate(spyc) - 1).min()) * 100, 1)}
L = ["", "=" * 110, "PLAIN-ENGLISH SUMMARY (Dec 11 2026) - dip size 10/11/12% on 1999-2026 daily data (3:45 rules + earnings filter, no 15-minute checks)",
     f"SPY over the same years: {SPYS['per_year_pct']}%/yr, worst drop {SPYS['worst_drop_pct']}%. Research only, not financial advice.", ""]
hdr = f"{'version':<66}{'1999-26':>8}{'worst':>8}{'2016-26':>8}{'worst':>8}{'trades/yr':>10}{'win':>7}{'in dips':>9}"
row = lambda n, r: f"{n:<66}{r['1999-2026']['per_year_pct']:>7}%{r['1999-2026']['worst_drop_pct']:>7}%{r['2016-2026']['per_year_pct']:>7}%{r['2016-2026']['worst_drop_pct']:>7}%{r['trades_per_year']:>10}{str(r['win_pct']) + '%':>7}{str(r['in_dips_pct']) + '%':>9}"
for sc in ("GOOD", "REAL"):
    L += [f"{sc} fills ({'close, 0.05%' if sc == 'GOOD' else 'next open, 0.15%'}):", hdr]
    for d_ in (10, 11, 12): L.append(row(f"{sc} | dip {d_}%", RES[f"{sc} | dip {d_}%"]))
    L.append("  periods (per year): " + " | ".join(f"dip {d_}%: " + ", ".join(f"{k} {v}" for k, v in RES[f'{sc} | dip {d_}%']['periods'].items()) for d_ in (10, 11, 12)))
    L.append("")
L += ["Ways to keep the worst drop small, 1999-2026 (cost = return given up per 1 pt of worst drop saved):"]
for sc in ("GOOD", "REAL"):
    for d_ in (10, 11, 12):
        b = RES[f"{sc} | dip {d_}%"]; L += ["", hdr, row(f"{sc} | dip {d_}% (no change)", b)]
        for n in [k for k in RES if k.startswith(f"{sc} | dip {d_}% | ")]:
            r = RES[n]; saved = r["1999-2026"]["worst_drop_pct"] - b["1999-2026"]["worst_drop_pct"]; lost = b["1999-2026"]["per_year_pct"] - r["1999-2026"]["per_year_pct"]
            L.append(row(n, r) + ((f"   cost {lost / saved:.2f}" if lost > 0 else "   no cost (also earns more)") if saved > 0.05 else "   - (worst drop not smaller)"))
L += ["", f"Full numbers: {OUT} (branch research/dip-threshold).", "=" * 110]
print("\n".join(L), flush=True)
json.dump({"note": __doc__, "built": str(pd.Timestamp.today().date()), "dry": S.DRY or None, "spy": SPYS, "earnings_releases": nrep, "results": RES}, open(OUT, "w"), indent=1, default=float)
open(OUT.replace(".json", "_summary.txt"), "w").write("\n".join(L) + "\n")
print("wrote", OUT, flush=True)
