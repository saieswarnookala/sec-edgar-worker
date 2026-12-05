"""Sentinel research round 9 (Nov 28 2026): five ways to improve the dip bot. Research only, not financial advice.
Engine: scripts/stack_and_rebound.py = dip bot v3.0 (point-in-time S&P 500, 1999-2026), live-like (buy at the close, low costs) and
realistic (yesterday's signal bought at today's open, 0.15%/0.05% costs). GROUP (env) picks the test:
  park   - "rally mode": when spare cash sits in stocks (Clear Leader/SPY) vs bonds: SPY trend filter 20/50/100/200 days, faster re-entry, always/never
  picks  - better dip picks: prior strength filters (12-month momentum, near 52-week high, low volatility), strength-based sizing
  brake  - market brake: skip or half-size new stock dips when SPY < 200-day, SPY volatility high, few stocks above 200-day, SPY deep below its high
  earn   - earnings/news filter: skip dips with an SEC 8-K earnings release (item 2.02, item 12 before Aug 2004) in the 5-day dip window,
           stock-alone vs sector-wide dips (SEC industry peers), 1999-2026
  engine - second engine: trend-following ETF engines (time-series momentum, dual momentum, Clear Leader) and mixes with the dip bot
Luck check: every filter is compared with 6 random filters that skip the same share of signals (placebo).
Output: data/r9_<group>.json (+ data/r9_series.csv.gz for engine). DRY=1: fake data."""
import os, io, sys, json, time
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
G = os.environ.get("GROUP", "park")
if G in ("attr", "connors", "newideas"): os.environ.setdefault("HL", "1")   # daily highs/lows for the v3.2 approximation
import stack_and_rebound as S
OUT = f"data/r9_{G}.json" if not S.DRY else f"/tmp/r9_{G}_dry.json"
LIVE = dict(fill="close", park="cl", cs=0.0008, ce=0.0003, etf=True, bond=True)
REAL = dict(fill="open", park="cl", cs=0.0015, ce=0.0005, etf=True, bond=True)
dn, t0, tick = S.dn, S.t0, S.tick
Cs, spy, M = S.Cs, S.spy, S.M
T_START = time.time()

def sharpe(curve):
    c = pd.Series(curve[t0:], index=S.dates[t0:]); m = c.resample("ME").last().pct_change().dropna()
    return round(float(m.mean() / m.std() * np.sqrt(12)), 2) if m.std() > 0 else None
def run(kw=LIVE, **extra):
    c, tr = S.sim(**{**kw, **extra}); s = S.summ(c, tr); rs = np.array([x[2] for x in tr]) if tr else np.zeros(1)
    keep = ("1999-2026", "1999-2012", "2013-2026", "dot-com 2000-02", "2008 crash", "2020 covid", "2022 bear", "2009 rebound", "2020 rebound")
    out = {k: s[k] for k in keep if k in s}
    out.update({"sharpe": sharpe(c), "trades": len(tr), "win_pct": round(float((rs > 0).mean()) * 100, 1), "avg_trade_pct": round(float(rs.mean()) * 100, 2)})
    return out, c
def cagr(row): return row["1999-2026"]["per_year_pct"]
RES = {"note": __doc__, "group": G}
def log(name, row): print(f"{name:70s} {cagr(row):6.1f}%  worst {row['1999-2026']['worst_drop_pct']:6.1f}%  sharpe {row['sharpe']}  trades {row['trades']}  ({int(time.time()-T_START)}s)", flush=True)

def with_placebo(name, sig=None, wmul=None, k=6, seed=1):
    """run a signal filter live + realistic, plus k random filters skipping the same share of signals (live)"""
    row = {}
    for lab, kw in (("live", LIVE), ("realistic", REAL)):
        r, _ = run(kw, sig=sig, wmul=wmul); row[lab] = r; log(f"{name} [{lab}]", r)
    if sig is not None:
        base_n = S.SIG[t0:].sum(); kept = sig[t0:].sum(); q = 1 - kept / max(base_n, 1); row["signals_kept_pct"] = round(float(kept / base_n) * 100, 1)
        if 0.01 < q < 0.99:
            rng = np.random.default_rng(seed); pl = []
            for i in range(k):
                rs = S.SIG & (rng.random(S.SIG.shape) >= q); r, _ = run(LIVE, sig=rs); pl.append(cagr(r))
            row["placebo_live_cagr"] = sorted(pl); row["beats_placebos"] = f"{sum(cagr(row['live']) > x for x in pl)}/{k}"
            print(f"   placebo (random skip {q:.0%}): {sorted(pl)}  -> beats {row['beats_placebos']}", flush=True)
    return row

if G == "park":
    def on_ma(n): return np.r_[False, (spy > spy.rolling(n).mean()).values[:-1]]
    ma20 = spy.rolling(20).mean()
    fast = np.r_[False, ((spy > spy.rolling(100).mean()) | ((spy > ma20) & (ma20 > ma20.shift(5)))).values[:-1]]
    both_down = np.r_[False, ((spy > spy.rolling(100).mean()) | (spy > spy.rolling(50).mean())).values[:-1]]
    V = {"base: SPY > 100-day avg -> Clear Leader, else IEF/cash (live rule)": (S.park_on, {}),
         "SPY > 50-day": (on_ma(50), {}), "SPY > 20-day": (on_ma(20), {}), "SPY > 200-day": (on_ma(200), {}),
         "fast re-entry: > 100-day OR (> 20-day and 20-day rising)": (fast, {}), "stocks unless below BOTH 50- and 100-day": (both_down, {}),
         "always stocks (Clear Leader), never bonds": (np.ones(S.D, bool), {}), "never stocks (IEF/cash only)": (np.zeros(S.D, bool), {}),
         "SPY instead of Clear Leader (100-day rule)": (S.park_on, {"park": "spy"}), "SPY instead of Clear Leader, 50-day rule": (on_ma(50), {"park": "spy"})}
    orig = S.park_on.copy(); RES["variants"] = {}
    for name, (po, ex) in V.items():
        S.park_on = po; row = {}
        for lab, kw in (("live", LIVE), ("realistic", REAL)):
            r, _ = run({**kw, **ex}); row[lab] = r; log(f"{name} [{lab}]", r)
        row["days_in_stocks_pct"] = round(float(po[t0:].mean()) * 100, 1); RES["variants"][name] = row
    S.park_on = orig

if G == "picks":
    mom12 = (Cs.shift(5) / Cs.shift(257) - 1)                                     # 12-month return measured before the 5-day dip
    memv = M.values
    mr = mom12.where(M).rank(axis=1, pct=True).values                             # rank among current S&P 500 members
    near = (Cs.shift(5) >= 0.85 * Cs.rolling(252).max().shift(5)).values           # was within 15% of its 52-week high before the dip
    vol60 = Cs.pct_change().rolling(60).std().shift(5); vr = vol60.where(M).rank(axis=1, pct=True).values
    base = S.SIG; RES["variants"] = {"base (live rules)": with_placebo("base", None)}
    F = {"12-month return > 0 before the dip": base & (np.nan_to_num(mom12.values, nan=-1) > 0),
         "12-month return in top half of S&P 500": base & (np.nan_to_num(mr, nan=0) > 0.5),
         "within 15% of 52-week high before the dip": base & near,
         "calmer stocks (60-day volatility below median)": base & (np.nan_to_num(vr, nan=1) <= 0.5),
         "jumpier stocks (60-day volatility above median)": base & (np.nan_to_num(vr, nan=0) > 0.5)}
    for name, sg in F.items(): RES["variants"][name] = with_placebo(name, sg)
    w1 = np.where(np.nan_to_num(mr, nan=0.5) >= 2 / 3, 1.5, np.where(np.nan_to_num(mr, nan=0.5) <= 1 / 3, 0.5, 1.0))
    RES["variants"]["size by strength: top third 1.5x, bottom third 0.5x"] = with_placebo("size by strength", None, wmul=w1)
    w2 = np.where(np.nan_to_num(vr, nan=0.5) <= 0.5, 1.5, 0.5)
    RES["variants"]["size by calm: calm 1.5x, jumpy 0.5x"] = with_placebo("size by calm", None, wmul=w2)

if G == "brake":
    s200 = (spy > spy.rolling(200).mean()).values
    v20 = spy.pct_change().rolling(20).std(); vrank = v20.rolling(252, min_periods=200).apply(lambda x: (x[:-1] < x[-1]).mean(), raw=True).fillna(0.5).values
    breadth = ((Cs > Cs.rolling(200).mean()) & M).sum(axis=1) / M.sum(axis=1).replace(0, np.nan)
    br = breadth.fillna(0.5).values; dd = (spy / spy.rolling(252).max() - 1).values
    base = S.SIG; RES["variants"] = {"base (live rules)": with_placebo("base", None)}
    row_mask = lambda m: np.repeat(m[:, None], base.shape[1], axis=1)
    for name, m in {"skip when SPY < 200-day": ~s200, "skip when SPY volatility in top 20% of the year": vrank > 0.8,
                    "skip when < 40% of stocks above 200-day": br < 0.4, "skip when SPY > 15% below its 1-year high": dd < -0.15,
                    "skip when SPY > 25% below its 1-year high": dd < -0.25}.items():
        RES["variants"][name] = with_placebo(name, base & ~row_mask(m))
    for name, m in {"half size when SPY < 200-day": ~s200, "half size when SPY volatility in top 20%": vrank > 0.8,
                    "half size when < 40% of stocks above 200-day": br < 0.4}.items():
        RES["variants"][name] = with_placebo(name, None, wmul=np.where(row_mask(m), 0.5, 1.0))
    RES["variants"]["double size when SPY < 200-day (opposite test)"] = with_placebo("double size when SPY < 200-day", None, wmul=np.where(row_mask(~s200), 2.0, 1.0))

if G == "earn":
    ITEMS = json.load(open("data/sec_8k_items.json"))["tickers"] if os.path.exists("data/sec_8k_items.json") and not S.DRY else {}
    SIC = {t: (v.get("sic") or "")[:2] for t, v in json.load(open("data/sec_events_sic.json"))["tickers"].items()} if os.path.exists("data/sec_events_sic.json") and not S.DRY else {}
    dstr = np.array([str(x)[:10] for x in dn]); idx_of = {d: i for i, d in enumerate(dstr)}
    earn = np.zeros(S.SIG.shape, bool); has8k = np.zeros(len(tick), bool)
    for j, tk in enumerate(tick):
        ev = ITEMS.get(tk)                                   # old reused tickers carry a suffix (e.g. DELL-201310): never mapped to today's company
        if not ev: continue
        has8k[j] = True
        for d, mins, it in ev:
            its = set((it or "").split(","))
            if not ({"2.02", "12"} & its): continue
            i = int(np.searchsorted(dstr, d))
            if i >= len(dstr): continue
            if dstr[i] == d and mins is not None and mins > 15 * 60 + 45: i += 1       # filed after the 3:45 pm decision -> counts from the next day
            earn[i:i + 5, j] = True                                                  # inside the 5-day dip window that ends on day i..i+4
    RES["coverage"] = {"tickers_with_8k": int(has8k.sum()), "tickers": len(tick), "signals_with_8k_data_pct": round(float(S.SIG[t0:][:, has8k].sum() / S.SIG[t0:].sum()) * 100, 1)}
    print("coverage", RES["coverage"], flush=True)
    r5 = np.vstack([np.full((5, len(tick)), np.nan), S.S_C[5:] / S.S_C[:-5] - 1])
    grp = {}
    for j, t_ in enumerate(tick): grp.setdefault(SIC.get(t_, ""), []).append(j)
    peer = np.full(S.SIG.shape, np.nan)
    for t, j in zip(*np.nonzero(S.SIG)):
        g = [x for x in grp.get(SIC.get(tick[j], ""), []) if x != j and M.values[t, x] and np.isfinite(r5[t, x])] if SIC.get(tick[j]) else []
        if len(g) >= 3: peer[t, j] = np.median(r5[t, g])
    base = S.SIG; RES["variants"] = {"base (live rules)": with_placebo("base", None)}
    # per-trade view: how do earnings dips bounce vs the rest (live, all years)
    log_ = []; S.sim(**LIVE, log=log_)
    def st(x):
        x = np.array(x) * 100
        return {"n": len(x), "avg_pct": round(float(x.mean()), 2), "win_pct": round(float((x > 0).mean() * 100), 1), "t": round(float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))), 2)} if len(x) > 5 else {"n": len(x)}
    stocks = [(j, a, r) for k, j, a, b, usd, r in log_ if k == "S"]
    for nm, mask in (("earnings 8-K in dip window", earn), ("sector-wide dip (peers down 5%+)", np.nan_to_num(peer, nan=0) <= -0.05), ("stock alone (peers > -2%)", np.nan_to_num(peer, nan=-1) > -0.02)):
        RES.setdefault("per_trade", {})[nm] = {"with": st([r for j, a, r in stocks if mask[a, j]]), "without": st([r for j, a, r in stocks if not mask[a, j]]),
            "with 1999-2012": st([r for j, a, r in stocks if mask[a, j] and dn[a] < np.datetime64("2013-01-01")]), "with 2013-2026": st([r for j, a, r in stocks if mask[a, j] and dn[a] >= np.datetime64("2013-01-01")])}
    print(json.dumps(RES["per_trade"]), flush=True)
    for name, sg in {"skip dips with an earnings release in the window": base & ~earn,
                     "skip stock-alone dips (peers > -2%)": base & ~(np.nan_to_num(peer, nan=-1) > -0.02),
                     "only sector-wide dips (peers down 3%+)": base & (np.nan_to_num(peer, nan=0) <= -0.03),
                     "skip earnings dips that are stock-alone": base & ~(earn & (np.nan_to_num(peer, nan=-1) > -0.02))}.items():
        RES["variants"][name] = with_placebo(name, sg)

if G == "engine":
    extra = {s: S.yahoo(s) for s in ["GLD", "TLT", "DBC", "VNQ", "SHY"]}
    px_ = {s: S.E[s] for s in ["SPY", "QQQ", "EFA", "EEM", "IWM"] if s in S.E}; px_.update({k: v for k, v in extra.items() if v is not None})
    lvl = pd.DataFrame(px_).reindex(S.dates).ffill()
    bond_lvl = (1 + pd.Series(S.BOND_R, index=S.dates)).cumprod(); lvl["IEF"] = bond_lvl
    tb = pd.Series(S.TBILL_R, index=S.dates); ret = lvl.pct_change().fillna(0)
    mends = lvl.index.to_series().groupby(lvl.index.to_period("M")).max().values
    def monthly_engine(pick):
        """pick(month_end_date) -> {asset: weight}; held from the next day; 0.05% cost on turnover"""
        w = {}; out = []; me = set(mends)
        for i, d in enumerate(lvl.index):
            r = sum(v * (tb.iat[i] if a == "CASH" else ret[a].iat[i]) for a, v in w.items()) if w else tb.iat[i]
            if d in me:
                nw = pick(d); turn = sum(abs(nw.get(a, 0) - w.get(a, 0)) for a in set(nw) | set(w)); r -= 0.0005 * turn; w = nw
            out.append(r)
        return pd.Series(out, index=lvl.index)
    def sma10(a, d):
        s = lvl[a].loc[:d].resample("ME").last().dropna(); return len(s) >= 10 and s.iloc[-1] > s.iloc[-10:].mean()
    def r12(a, d):
        s = lvl[a].loc[:d].dropna(); return s.iloc[-1] / s.iloc[-253] - 1 if len(s) > 253 else None
    TS = ["SPY", "EFA", "EEM", "IEF", "TLT", "GLD", "DBC", "VNQ"]
    def tsmom(d):
        avail = [a for a in TS if a in lvl and lvl[a].loc[:d].notna().sum() > 260]
        if not avail: return {"CASH": 1.0}
        w = 1 / len(avail); out = {}
        for a in avail: k = a if sma10(a, d) else "CASH"; out[k] = out.get(k, 0) + w
        return out
    def gem(d):
        s, e, b = r12("SPY", d), r12("EFA", d) if "EFA" in lvl else None, r12("IEF", d)
        tbr = (1 + tb.loc[:d].iloc[-252:]).prod() - 1
        if s is None: return {"CASH": 1.0}
        if s > tbr: return {("EFA" if e is not None and e > s else "SPY"): 1.0}
        return {"IEF": 1.0}
    ENG = {"trend: 8 asset classes, each held when above its 10-month avg": monthly_engine(tsmom), "dual momentum (SPY / EFA / IEF)": monthly_engine(gem),
           "Clear Leader (10 ETFs)": pd.Series(S.CLR, index=S.dates)}
    _, dipc = run(LIVE); DIP = pd.Series(dipc, index=S.dates).pct_change().fillna(0)
    _, dipr = run(REAL); DIPR = pd.Series(dipr, index=S.dates).pct_change().fillna(0)
    def stats(r, a="2005-01-01"):
        r = r.loc[a:]; n = (1 + r).cumprod(); y = (r.index[-1] - r.index[0]).days / 365.25; m = (1 + r).resample("ME").prod() - 1
        def c(x, y_):
            z = r.loc[x:y_]; return round(((1 + z).prod() ** (365.25 / max((z.index[-1] - z.index[0]).days, 1)) - 1) * 100, 1)
        crash = {k: round(((1 + r.loc[x:y_]).prod() - 1) * 100, 1) for k, (x, y_) in {"2008": ("2007-10-09", "2009-03-09"), "2020": ("2020-02-19", "2020-03-23"), "2022": ("2022-01-03", "2022-10-12")}.items()}
        return {"cagr": round((n.iloc[-1] ** (1 / y) - 1) * 100, 1), "worst": round(float((n / n.cummax() - 1).min()) * 100, 1), "sharpe": round(float(m.mean() / m.std() * np.sqrt(12)), 2),
                "2005-2015": c("2005", "2015"), "2016-2026": c("2016", "2026"), **{f"crash {k}": v for k, v in crash.items()}}
    RES["period"] = "2005-2026 (all engines have data)"; RES["dip bot alone (live)"] = stats(DIP); RES["dip bot alone (realistic)"] = stats(DIPR); RES["SPY"] = stats(pd.Series(S.spyr, index=S.dates))
    RES["engines"] = {}
    for en, er in ENG.items():
        row = {"alone": stats(er), "corr_with_dip_monthly": round(float(((1 + DIP.loc["2005":]).resample("ME").prod() - 1).corr((1 + er.loc["2005":]).resample("ME").prod() - 1)), 2)}
        for w in (0.8, 0.7, 0.6, 0.5):
            row[f"dip {int(w*100)} / engine {int(100-w*100)} (live)"] = stats(w * DIP + (1 - w) * er)
            row[f"dip {int(w*100)} / engine {int(100-w*100)} (realistic)"] = stats(w * DIPR + (1 - w) * er)
        RES["engines"][en] = row; print(en, json.dumps(row)[:600], flush=True)
    ser = pd.DataFrame({"dip_live": DIP, "dip_real": DIPR, "spy": S.spyr, **{k.split(":")[0].split(" (")[0]: v for k, v in ENG.items()}}, index=S.dates).loc["1999":]
    if not S.DRY: ser.round(7).to_csv("data/r9_series.csv.gz", compression="gzip")

if G == "r2":   # round 2: the promising ideas from round 1 as SIZE changes (not filters), with random-sizing luck checks, then combined
    mom12 = (Cs.shift(5) / Cs.shift(257) - 1); mr = np.nan_to_num(mom12.where(M).rank(axis=1, pct=True).values, nan=0.5)
    ITEMS = json.load(open("data/sec_8k_items.json"))["tickers"] if os.path.exists("data/sec_8k_items.json") and not S.DRY else {}
    SIC = {t: (v.get("sic") or "")[:2] for t, v in json.load(open("data/sec_events_sic.json"))["tickers"].items()} if os.path.exists("data/sec_events_sic.json") and not S.DRY else {}
    dstr = np.array([str(x)[:10] for x in dn]); earn = np.zeros(S.SIG.shape, bool)
    for j, tk in enumerate(tick):
        for d, mins, it in ITEMS.get(tk) or []:
            if not ({"2.02", "12"} & set((it or "").split(","))): continue
            i = int(np.searchsorted(dstr, d))
            if i >= len(dstr): continue
            if dstr[i] == d and mins is not None and mins > 15 * 60 + 45: i += 1
            earn[i:i + 5, j] = True
    r5 = np.vstack([np.full((5, len(tick)), np.nan), S.S_C[5:] / S.S_C[:-5] - 1]); grp = {}
    for j, t_ in enumerate(tick): grp.setdefault(SIC.get(t_, ""), []).append(j)
    sector = np.zeros(S.SIG.shape, bool)
    for t, j in zip(*np.nonzero(S.SIG)):
        g = [x for x in grp.get(SIC.get(tick[j], ""), []) if x != j and M.values[t, x] and np.isfinite(r5[t, x])] if SIC.get(tick[j]) else []
        if len(g) >= 3 and np.median(r5[t, g]) <= -0.05: sector[t, j] = True
    s200 = np.repeat((spy > spy.rolling(200).mean()).values[:, None], len(tick), axis=1)
    def sized(name, w, k=6, seed=7, sig=None):
        """w = size multiplier per signal; sig = optional signal filter (skips must not become zero-size positions that hold a slot)"""
        row = {}; sg = S.SIG if sig is None else sig
        for lab, kw in (("live", LIVE), ("realistic", REAL)):
            r, _ = run(kw, wmul=w, sig=sig); row[lab] = r; log(f"{name} [{lab}]", r)
        sub_sig = sg[t0:]; vals = w[t0:][sub_sig]; rng = np.random.default_rng(seed); pl = []
        for i in range(k):                                       # same sizes, shuffled across the same signals (luck check)
            wr = np.ones_like(w); sub = wr[t0:]; sub[sub_sig] = rng.permutation(vals); r, _ = run(LIVE, wmul=wr, sig=sig); pl.append(float(cagr(r)))
        row["placebo_live_cagr"] = sorted(pl); row["beats_placebos"] = f"{sum(cagr(row['live']) > x for x in pl)}/{k}"
        print(f"   shuffled sizes: {sorted(pl)} -> beats {row['beats_placebos']}", flush=True)
        return row
    RES["variants"] = {"base (live rules)": with_placebo("base", None)}
    one = np.ones(S.SIG.shape)
    V2 = {"strength: top third 1.5x, bottom third 0.5x": np.where(mr >= 2 / 3, 1.5, np.where(mr <= 1 / 3, 0.5, 1.0)),
          "strength: top half 1.5x, bottom half 0.5x": np.where(mr >= 0.5, 1.5, 0.5),
          "strength: top third 1.5x only": np.where(mr >= 2 / 3, 1.5, 1.0),
          "sector-wide dips 1.5x": np.where(sector, 1.5, 1.0),
          "earnings dips 0.5x": np.where(earn, 0.5, 1.0),
          "double size when SPY < 200-day": np.where(~s200, 2.0, 1.0)}
    for name, w in V2.items(): RES["variants"][name] = sized(name, w)
    noE = S.SIG & ~earn; wA = V2["strength: top third 1.5x, bottom third 0.5x"]; wB = wA * np.where(sector, 1.5, 1.0)
    RES["variants"]["COMBO A: strength sizing + skip earnings dips"] = sized("COMBO A", wA, sig=noE)
    RES["variants"]["COMBO B: A + sector-wide dips 1.5x"] = sized("COMBO B", wB, sig=noE)
    RES["variants"]["COMBO C: B + double size when SPY < 200-day"] = sized("COMBO C", wB * np.where(~s200, 2.0, 1.0), sig=noE)

def strength_parts():
    mom12 = (Cs.shift(5) / Cs.shift(257) - 1); mr = np.nan_to_num(mom12.where(M).rank(axis=1, pct=True).values, nan=0.5)
    ITEMS = json.load(open("data/sec_8k_items.json"))["tickers"] if os.path.exists("data/sec_8k_items.json") and not S.DRY else {}
    SIC = {t: (v.get("sic") or "")[:2] for t, v in json.load(open("data/sec_events_sic.json"))["tickers"].items()} if os.path.exists("data/sec_events_sic.json") and not S.DRY else {}
    dstr = np.array([str(x)[:10] for x in dn]); earn = np.zeros(S.SIG.shape, bool)
    for j, tk in enumerate(tick):
        for d, mins, it in ITEMS.get(tk) or []:
            if not ({"2.02", "12"} & set((it or "").split(","))): continue
            i = int(np.searchsorted(dstr, d))
            if i >= len(dstr): continue
            if dstr[i] == d and mins is not None and mins > 15 * 60 + 45: i += 1
            earn[i:i + 5, j] = True
    r5 = np.vstack([np.full((5, len(tick)), np.nan), S.S_C[5:] / S.S_C[:-5] - 1]); grp = {}
    for j, t_ in enumerate(tick): grp.setdefault(SIC.get(t_, ""), []).append(j)
    sector = np.zeros(S.SIG.shape, bool)
    for t, j in zip(*np.nonzero(S.SIG)):
        g = [x for x in grp.get(SIC.get(tick[j], ""), []) if x != j and M.values[t, x] and np.isfinite(r5[t, x])] if SIC.get(tick[j]) else []
        if len(g) >= 3 and np.median(r5[t, g]) <= -0.05: sector[t, j] = True
    return mr, earn, sector

def yearly(curve):
    c = pd.Series(curve[t0:], index=S.dates[t0:]); return (c.groupby(c.index.year).last() / c.groupby(c.index.year).last().shift(1).fillna(1.0) - 1)

if G == "wf":   # walk-forward: choose the sizing settings each year using only earlier years
    mr, earn, sector = strength_parts(); RES["configs"] = {}; YR = {}; YRr = {}
    for hi, lo in ((1.0, 1.0), (1.25, 0.75), (1.5, 0.5), (2.0, 0.5)):
        for sk in (False, True):
            for sm in (1.0, 1.5):
                name = f"strong {hi}x / weak {lo}x | skip earnings {'yes' if sk else 'no'} | sector-wide {sm}x"
                w = np.where(mr >= 2 / 3, hi, np.where(mr <= 1 / 3, lo, 1.0)) * np.where(sector, sm, 1.0); sig = (S.SIG & ~earn) if sk else None
                r, c = run(LIVE, wmul=w, sig=sig); rr, cr = run(REAL, wmul=w, sig=sig); log(name, r)
                RES["configs"][name] = {"live": r, "realistic": rr}; YR[name] = yearly(c); YRr[name] = yearly(cr)
    Y = pd.DataFrame(YR); Yr = pd.DataFrame(YRr); base = "strong 1.0x / weak 1.0x | skip earnings no | sector-wide 1.0x"
    def cg(s): return round(float((np.prod(1 + s.values) ** (1 / len(s)) - 1) * 100), 1)
    picks, wf, wfr = {}, [], []
    for y in Y.index:
        if y < 2004: continue
        past = Y.loc[:y - 1]; sc = {c: np.prod(1 + past[c].values) for c in Y.columns}; best = max(sc, key=sc.get); picks[int(y)] = best
        wf.append(Y.at[y, best]); wfr.append(Yr.at[y, best])
    yrs = [y for y in Y.index if y >= 2004]
    RES["walk_forward_2004_2026"] = {"walk-forward (live)": cg(pd.Series(wf)), "walk-forward (realistic)": cg(pd.Series(wfr)), "base (live)": cg(Y.loc[yrs, base]), "base (realistic)": cg(Yr.loc[yrs, base]),
        "COMBO B fixed (live)": cg(Y.loc[yrs, "strong 1.5x / weak 0.5x | skip earnings yes | sector-wide 1.5x"]), "years where walk-forward beat base": int(sum(a > b for a, b in zip(wf, Y.loc[yrs, base].values))), "years": len(yrs), "picks": picks}
    early = Y.loc[:2012]; best_early = max(Y.columns, key=lambda c: np.prod(1 + early[c].values))
    RES["split_1999_2012_pick_then_2013_2026"] = {"picked_on_1999_2012": best_early, "its 2013-2026 live": cg(Y.loc[2013:, best_early]), "its 2013-2026 realistic": cg(Yr.loc[2013:, best_early]),
        "base 2013-2026 live": cg(Y.loc[2013:, base]), "base 2013-2026 realistic": cg(Yr.loc[2013:, base]), "rank of picked among 16 in 2013-2026": int(sorted([cg(Y.loc[2013:, c]) for c in Y.columns], reverse=True).index(cg(Y.loc[2013:, best_early])) + 1)}
    print(json.dumps({k: v for k, v in RES["walk_forward_2004_2026"].items() if k != "picks"}), json.dumps(RES["split_1999_2012_pick_then_2013_2026"]), flush=True)

if G == "exits":
    RES["variants"] = {}
    def ex(name, **k):
        row = {}
        for lab, kw in (("live", LIVE), ("realistic", REAL)):
            r, _ = run(kw, **k); row[lab] = r; log(f"{name} [{lab}]", r)
        RES["variants"][name] = row
    m3, m10 = Cs.rolling(3).mean().values, Cs.rolling(10).mean().values
    ex("base: above 5-day avg or 5 days")
    for h in (3, 4, 7, 10): ex(f"5-day avg exit, max {h} days", mhs=h)
    ex("3-day avg exit, max 5 days", exit_ma=m3); ex("10-day avg exit, max 5 days", exit_ma=m10); ex("10-day avg exit, max 10 days", exit_ma=m10, mhs=10)
    for tg in (0.03, 0.05, 0.07): ex(f"+{int(tg*100)}% target (close) + 5-day avg, max 5", target=tg)
    for tg in (0.03, 0.05, 0.07, 0.10): ex(f"+{int(tg*100)}% target only (no avg exit), max 5", target=tg, ma_exit=False)
    ex("+5% target only, max 10 days", target=0.05, ma_exit=False, mhs=10)

if G == "mc":   # bad-year odds: block bootstrap of daily returns (1-month blocks), 1-year horizon, 10,000 paths
    _, c = run(LIVE); _, cr = run(REAL)
    rng = np.random.default_rng(11)
    def mc(r, n=10000, L=21, H=252):
        r = r[~np.isnan(r)]; nb = H // L + 1; out = {"dd": [], "ret": []}
        for _ in range(n):
            st = rng.integers(0, len(r) - L, nb); p = np.concatenate([r[s:s + L] for s in st])[:H]; nv = np.cumprod(1 + p)
            out["dd"].append((nv / np.maximum.accumulate(np.r_[1, nv])[1:] - 1).min()); out["ret"].append(nv[-1] - 1)
        dd, rt = np.array(out["dd"]), np.array(out["ret"])
        return {"1y return p5/p25/p50/p75/p95 %": [round(float(x) * 100, 1) for x in np.percentile(rt, [5, 25, 50, 75, 95])], "chance of losing money in a year %": round(float((rt < 0).mean()) * 100, 1),
                **{f"chance of a {k}%+ drop within the year %": round(float((dd <= -k / 100).mean()) * 100, 1) for k in (10, 15, 20, 25, 30)}}
    for lab, cv in (("live-like", c), ("realistic", cr)):
        r = pd.Series(cv[t0:]).pct_change().dropna().values
        RES[f"dip bot {lab}: all years"] = mc(r)
        idx = S.dates[t0 + 1:]; bad = ((idx >= "2000-03-01") & (idx <= "2002-12-31")) | ((idx >= "2007-10-01") & (idx <= "2009-06-30")) | ((idx >= "2022-01-01") & (idx <= "2022-12-31"))
        RES[f"dip bot {lab}: bear-market years only"] = mc(r[bad[:len(r)]])
        print(lab, json.dumps(RES[f"dip bot {lab}: all years"]), json.dumps(RES[f"dip bot {lab}: bear-market years only"]), flush=True)
    sp = np.array(S.spyr[t0:]); RES["SPY: all years"] = mc(sp)

if G == "tuned":   # Nov 28: realistic-fill test of the tuned dip (paper bot 6: 8% dip, 150-day trend, hold up to 7 days), never run before
    T8 = S.make_sig(0.08, 150)
    for eng, extra in (("bot 5 style (ETF dips, no bonds)", dict(bond=False)), ("v3.0 engine (ETF dips + bonds)", {})):
        for lab, kw in (("live-like (3:45 close)", LIVE), ("realistic (next open, higher costs)", REAL), ("realistic x2 costs", {**REAL, "cs": 0.003, "ce": 0.001, "cp": 0.001})):
            for nm, sg, mh in (("today's rules (10% dip, 200-day, 5 days)", None, 5), ("tuned (8% dip, 150-day, 7 days)", T8, 7)):
                name = f"{eng} | {lab} | {nm}"; r, _ = run(kw, sig=sg, mhs=mh, **extra); RES[name] = r; log(name, r)

# ---------------- Nov 28 research round (jobs 1, 4, 6) ----------------
def item_mask(items, days=5):
    """True on the filing's effective day (after 15:45 SEC time -> next day) and the next days-1 trading days, for 8-Ks with any of `items`"""
    ITEMS = json.load(open("data/sec_8k_items.json"))["tickers"] if os.path.exists("data/sec_8k_items.json") and not S.DRY else {}
    dstr = np.array([str(x)[:10] for x in dn]); m = np.zeros(S.SIG.shape, bool)
    for j, tk in enumerate(tick):
        for d, mins, it in ITEMS.get(tk) or []:
            if not (set(items) & set((it or "").split(","))): continue
            i = int(np.searchsorted(dstr, d))
            if i >= len(dstr): continue
            if dstr[i] == d and mins is not None and mins > 15 * 60 + 45: i += 1
            m[i:i + days, j] = True
    return m
def combo_b(mr, sector, hi=1.5, lo=0.5, sm=1.5): return np.where(mr >= 2 / 3, hi, np.where(mr <= 1 / 3, lo, 1.0)) * np.where(sector, sm, 1.0)

if G == "badnews":   # job 1: skip dips that follow company bad-news filings (not just earnings)
    mr, earn, sector = strength_parts(); W = combo_b(mr, sector)
    SETS = {"CEO/CFO/director change (5.02)": ["5.02"], "restructuring or write-down (2.05, 2.06)": ["2.05", "2.06"], "auditor change or restatement (4.01, 4.02)": ["4.01", "4.02"],
            "delisting, debt trigger, bankruptcy (3.01, 2.04, 1.03)": ["3.01", "2.04", "1.03"], "big contract ended (1.02)": ["1.02"], "control: other news (8.01)": ["8.01"],
            "control: investor presentation (7.01)": ["7.01"], "ALL bad news (5.02, 2.05, 2.06, 4.01, 4.02, 3.01, 2.04, 1.03, 1.02)": ["5.02", "2.05", "2.06", "4.01", "4.02", "3.01", "2.04", "1.03", "1.02"]}
    RES["base"] = with_placebo("base (v3.0 rules)")
    RES["v3.3 sizing (COMBO B)"] = with_placebo("v3.3 sizing (COMBO B)", sig=S.SIG & ~earn, wmul=W, k=0)
    for nm, its in SETS.items():
        for days in (5, 10):
            mk = item_mask(its, days); n = int((S.SIG & mk)[t0:].sum())
            row = with_placebo(f"skip {nm}, {days}d", sig=S.SIG & ~mk); row["dips_skipped"] = n
            if "ALL" in nm or "5.02" in nm:
                r_, _ = run(LIVE, sig=S.SIG & ~earn & ~mk, wmul=W); rr_, _ = run(REAL, sig=S.SIG & ~earn & ~mk, wmul=W); row["on top of v3.3"] = {"live": r_, "realistic": rr_}; log(f"  + on top of v3.3", r_)
            RES[f"skip {nm} | {days} days"] = row

if G == "sectoretf":   # job 4: buy the sector ETF instead of the stock when a dip is sector-wide (or always / only weak stocks)
    mr, earn, sector = strength_parts(); W = combo_b(mr, sector); W1 = combo_b(mr, np.zeros_like(sector))
    SICF = {t: (v.get("sic") or "") for t, v in json.load(open("data/sec_events_sic.json"))["tickers"].items()} if os.path.exists("data/sec_events_sic.json") and not S.DRY else {}
    def etf_for(sic):
        if not sic: return None
        c4 = int(sic); c2 = c4 // 100; c3 = c4 // 10
        if c3 in (283,) or c2 == 80 or c3 in (384, 385) or c4 in (8731,): return "XLV"
        if c3 in (357, 367, 366, 369, 737) or c4 in (3661, 3663, 3669, 3674, 3825): return "XLK"
        if c2 == 48 or c4 in (7812, 7822, 2711, 2721): return "XLC" if "XLC" in S.EI else "XLK"
        if c2 == 49: return "XLU"
        if c2 == 13 or c3 in (291,) or c4 in (4922, 4923): return "XLE"
        if c4 == 6798: return "XLRE" if "XLRE" in S.EI else "XLF"
        if 60 <= c2 <= 67: return "XLF"
        if c2 in (20, 21) or c4 in (5411, 5912, 2844) or c3 in (514,): return "XLP"
        if c2 in (10, 12, 14, 24, 26, 28, 32, 33): return "XLB"
        if c4 in (3711, 3714) or 52 <= c2 <= 59 or c2 in (70, 78, 79, 23, 25, 31) or c4 in (2511,): return "XLY"
        return "XLI"
    MAP = {j: S.EI.get(etf_for(SICF.get(tk, ""))) for j, tk in enumerate(tick)}
    RES["sector map"] = {e: sum(1 for j in MAP if MAP[j] == S.EI.get(e)) for e in S.SECTORS}; print("sector map (stocks per ETF):", RES["sector map"], "unmapped", sum(1 for j in MAP if MAP[j] is None), flush=True)
    def swap_mask(when):
        sw = np.full(S.SIG.shape, -1, dtype=np.int32)
        for t, j in zip(*np.nonzero(S.SIG & when)):
            if MAP.get(j) is not None: sw[t, j] = MAP[j]
        return sw
    RES["base (v3.0 rules)"] = {"live": run(LIVE)[0], "realistic": run(REAL)[0]}; log("base", RES["base (v3.0 rules)"]["live"])
    RES["v3.3 sizing"] = {"live": run(LIVE, sig=S.SIG & ~earn, wmul=W)[0], "realistic": run(REAL, sig=S.SIG & ~earn, wmul=W)[0]}; log("v3.3", RES["v3.3 sizing"]["live"])
    weak = np.where(mr <= 1 / 3, True, False)
    for nm, when, w_, sg in (("sector ETF instead of stock on sector-wide dips", sector, None, None), ("same, on v3.3 (ETF at 1x, no sector 1.5x)", sector, W1, S.SIG & ~earn),
                             ("sector ETF instead of weak stocks (bottom third)", weak, None, None), ("sector ETF instead of EVERY stock dip", np.ones_like(sector), None, None)):
        sw = swap_mask(when); row = {"live": run(LIVE, swap=sw, wmul=w_, sig=sg)[0], "realistic": run(REAL, swap=sw, wmul=w_, sig=sg)[0], "dips_swapped": int((sw[t0:] >= 0).sum())}
        RES[nm] = row; log(nm, row["live"]); log("   realistic", row["realistic"])

if G == "quality":   # job 6: dip quality score, walk-forward (each year scored by a model trained on earlier years only)
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.linear_model import Ridge
    mr, earn, sector = strength_parts(); bad = item_mask(["5.02", "2.05", "2.06", "4.01", "4.02", "3.01", "2.04", "1.03", "1.02"], 5)
    C = S.S_C; SPx = np.asarray(S.SP, float); Dn = len(dn)
    def ret(a, k): out = np.full_like(a, np.nan); out[k:] = a[k:] / a[:-k] - 1; return out
    r1, r5, r20, r60 = ret(C, 1), ret(C, 5), ret(C, 20), ret(C, 60)
    ma200 = pd.DataFrame(C).rolling(200, min_periods=150).mean().values; v20 = pd.DataFrame(r1).rolling(20, min_periods=15).std().values
    s5 = np.r_[np.full(5, np.nan), SPx[5:] / SPx[:-5] - 1]; s200 = SPx / pd.Series(SPx).rolling(200).mean().values - 1; sv20 = pd.Series(SPx).pct_change().rolling(20).std().values
    ncand = S.SIG.sum(axis=1)
    rows = []
    for t, j in zip(*np.nonzero(S.SIG)):
        if t < t0 or t >= Dn - 7 or not (C[t, j] > 0): continue
        e = None                                           # label: live-style trade from the close of day t: sell at the first close above the 5-day average, or after 5 days
        for k in range(1, 6):
            if t + k >= Dn or not np.isfinite(C[t + k, j]): break
            e = t + k
            if C[t + k, j] > S.S_M5[t + k, j]: break
        if e is None: continue
        rows.append((t, j, r1[t, j], r5[t, j] - s5[t], r20[t, j], r60[t, j], mr[t, j], C[t, j] / ma200[t, j] - 1, v20[t, j], s5[t], s200[t], sv20[t], float(earn[t, j]), float(bad[t, j]), float(sector[t, j]), ncand[t], C[e, j] / C[t, j] - 1))
    F = pd.DataFrame(rows, columns=["t", "j", "r1", "r5x", "r20", "r60", "mom_rank", "above200", "vol20", "spy5", "spy200", "spyvol", "earn", "badnews", "sectorwide", "n_dips", "y"])
    F["year"] = pd.DatetimeIndex(S.dates[F.t.values]).year; feats = [c for c in F.columns if c not in ("t", "j", "y", "year")]
    RES["dips"] = len(F); RES["corr with trade return (all years)"] = {c: round(float(F[c].corr(F.y)), 3) for c in feats}
    preds = {"gbm": pd.Series(np.nan, index=F.index), "ridge": pd.Series(np.nan, index=F.index)}; thr = {}
    for y in range(2004, int(F.year.max()) + 1):
        tr = F[(F.year < y) & (F.t < S.dates.searchsorted(pd.Timestamp(f"{y}-01-01")) - 8)]; te = F[F.year == y]
        if len(tr) < 500 or not len(te): continue
        X, Y = tr[feats].fillna(0).values, np.clip(tr.y.values, -0.3, 0.3)
        g = HistGradientBoostingRegressor(max_iter=200, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=200, random_state=1).fit(X, Y)
        rg = Ridge(alpha=10.0).fit((X - X.mean(0)) / (X.std(0) + 1e-9), Y)
        preds["gbm"][te.index] = g.predict(te[feats].fillna(0).values)
        preds["ridge"][te.index] = rg.predict((te[feats].fillna(0).values - X.mean(0)) / (X.std(0) + 1e-9))
        thr[y] = {m: np.quantile(mdl.predict(X if m == "gbm" else (X - X.mean(0)) / (X.std(0) + 1e-9)), [0.2, 0.35, 0.5, 1 / 3, 2 / 3]) for m, mdl in (("gbm", g), ("ridge", rg))}
    for m in preds:
        F[m] = preds[m]
        ok = F[m].notna(); q = pd.qcut(F.loc[ok, m], 5, labels=False, duplicates="drop")
        RES[f"{m}: avg trade return by score fifth (2004+, out of sample)"] = {int(k): round(float(v) * 100, 2) for k, v in F.loc[ok].groupby(q).y.mean().items()}
        print(m, RES[f"{m}: avg trade return by score fifth (2004+, out of sample)"], flush=True)
        for qi, lab in ((0, "skip bottom 20%"), (1, "skip bottom 35%"), (2, "skip bottom 50%")):
            keep = np.array(S.SIG, copy=True)
            for _, r_ in F[ok].iterrows():
                if r_[m] < thr[int(r_.year)][m][qi]: keep[int(r_.t), int(r_.j)] = False
            RES[f"{m}: {lab}"] = with_placebo(f"quality {m}: {lab}", sig=keep, k=4)
        wq = np.ones(S.SIG.shape)
        for _, r_ in F[ok].iterrows():
            th = thr[int(r_.year)][m]; wq[int(r_.t), int(r_.j)] = 1.5 if r_[m] >= th[4] else (0.5 if r_[m] <= th[3] else 1.0)
        RES[f"{m}: size by score 1.5x top third / 0.5x bottom third"] = with_placebo(f"quality {m}: size by score", wmul=wq, k=0)
    RES["base (v3.0 rules)"] = with_placebo("base", k=0)

if G == "v34":   # v3.4 test on the 1999-2026 daily engine: v3.3-lite (skip earnings + sector-wide 1.5x) + dip quality score (walk-forward ridge)
    import quality_model as QM
    mr, earn, sector = strength_parts(); bad = item_mask(["5.02", "2.05", "2.06", "4.01", "4.02", "3.01", "2.04", "1.03", "1.02"], 5)
    A = QM.base_arrays(S); models, _ = QM.walk_forward(S, A, mr, earn, bad, sector)
    Ta, Ja = np.nonzero(S.SIG); Xa = QM.feat_rows(A, mr, earn, bad, sector, Ta, Ja); Q = {q: QM.skip_mask(models, S, Xa, Ta, Ja, q, S.SIG.shape) for q in (0.25, 0.35)}
    WF, WL = combo_b(mr, sector), np.where(sector, 1.5, 1.0); lite = S.SIG & ~earn
    C3 = {**REAL, "cs": 0.003, "ce": 0.001, "cp": 0.001}
    VV = [("base (v3.0 daily engine)", None, None), ("v3.3", lite, WF), ("v3.3-lite: skip earnings + sector-wide 1.5x", lite, WL), ("base + quality skip worst 25%", S.SIG & ~Q[0.25], None),
          ("v3.4: v3.3-lite + quality skip worst 25%", lite & ~Q[0.25], WL), ("v3.4: v3.3-lite + quality skip worst 35%", lite & ~Q[0.35], WL), ("v3.3 + quality skip worst 35%", lite & ~Q[0.35], WF)]
    for nm, sg, w_ in VV:
        r, c = run(LIVE, sig=sg, wmul=w_); rr, cr = run(REAL, sig=sg, wmul=w_); r2_, _ = run(C3, sig=sg, wmul=w_)
        RES[nm] = {"live": r, "realistic": rr, "realistic x2 costs": r2_, "years_live": {int(k): round(float(v) * 100, 1) for k, v in yearly(c).items()}, "signals_kept_pct": round(float((sg if sg is not None else S.SIG)[t0:].sum() / S.SIG[t0:].sum()) * 100, 1)}
        log(nm, r); log("   realistic", rr)
    q = 1 - (lite & ~Q[0.35])[t0:].sum() / lite[t0:].sum(); pl, plr = [], []
    for sd in range(6):
        rs = lite & (np.random.default_rng(sd + 1).random(S.SIG.shape) >= q); pl.append(cagr(run(LIVE, sig=rs, wmul=WL)[0])); plr.append(cagr(run(REAL, sig=rs, wmul=WL)[0]))
    RES["placebo: v3.3-lite + random skip at the 35% rate"] = {"live": sorted(pl), "realistic": sorted(plr), "skip_rate": round(float(q), 3)}
    print("placebo live", sorted(pl), "realistic", sorted(plr), flush=True)

# ---------------- Nov 29 ideas: washout buys (2), more slots on washout days (3), 3x ETF dips (4), tax-loss harvesting report (5) ----------------
def washout_days(q):
    nd = pd.Series(S.SIG.sum(axis=1).astype(float)); th = nd.where(nd > 0).expanding(min_periods=500).quantile(q).shift(1)   # threshold from earlier days only
    return (nd >= th.fillna(np.inf)).values & (nd.values >= 8)
if G == "washout":
    RES["base (v3.0 rules)"] = {"live": run(LIVE)[0], "realistic": run(REAL)[0]}; log("base", RES["base (v3.0 rules)"]["live"])
    spy_up = np.r_[False, (pd.Series(np.asarray(S.SP, float)) > pd.Series(np.asarray(S.SP, float)).rolling(200).mean()).values[:-1]]
    for q in (0.90, 0.95, 0.98):
        W = washout_days(q); RES[f"washout days, top {int(round((1 - q) * 100))}% of dip counts"] = {"days": int(W[t0:].sum()), "per_year": round(float(W[t0:].sum()) / ((S.S_C.shape[0] - t0) / 252), 1)}
        for nm, syms, extra in (("buy SPY", ["SPY"], None), ("buy QQQ", ["QQQ"], None), ("buy SPY + QQQ", ["SPY", "QQQ"], None), ("buy SPY + QQQ + IWM", ["SPY", "QQQ", "IWM"], None),
                                ("buy SPY + QQQ, only if SPY above its 200-day", ["SPY", "QQQ"], spy_up)):
            fe = np.zeros((S.S_C.shape[0], len(S.EN)), bool); m = W if extra is None else (W & extra)
            for sy in syms:
                if sy in S.EI: fe[m, S.EI[sy]] = True
            name = f"washout top {int(round((1 - q) * 100))}%: {nm}"; r_ = {"live": run(LIVE, force_e=fe)[0], "realistic": run(REAL, force_e=fe)[0]}; RES[name] = r_; log(name, r_["live"]); log("   realistic", r_["realistic"])
        for sl in (13, 15):
            sd_ = np.where(W, sl, 10); name = f"washout top {int(round((1 - q) * 100))}%: {sl} slots that day (smaller buys)"
            r_ = {"live": run(LIVE, slots_day=sd_)[0], "realistic": run(REAL, slots_day=sd_)[0]}; RES[name] = r_; log(name, r_["live"]); log("   realistic", r_["realistic"])
    for sl in (12, 15):
        sd_ = np.full(S.S_C.shape[0], sl); name = f"control: {sl} slots EVERY day"; r_ = {"live": run(LIVE, slots_day=sd_)[0], "realistic": run(REAL, slots_day=sd_)[0]}; RES[name] = r_; log(name, r_["live"])

if G == "lev3":
    RES["base (v3.0 rules: ETF dips at 1x)"] = {"live": run(LIVE)[0], "realistic": run(REAL)[0]}; log("base", RES["base (v3.0 rules: ETF dips at 1x)"]["live"])
    for nm, ev in (("QQQ + SPY dips at 3x", {"QQQ": 3, "SPY": 3}), ("QQQ dips at 3x only", {"QQQ": 3}), ("QQQ + SPY dips at 2x", {"QQQ": 2, "SPY": 2}), ("all index ETFs (SPY QQQ IWM DIA MDY) at 3x", {"SPY": 3, "QQQ": 3, "IWM": 3, "DIA": 3, "MDY": 3})):
        el = {S.EI[k]: v for k, v in ev.items() if k in S.EI}
        r_ = {"live": run(LIVE, elev=el, lev_cost=0.0095)[0], "realistic": run(REAL, elev=el, lev_cost=0.0095)[0], "x2 costs": run({**REAL, "cs": 0.003, "ce": 0.001, "cp": 0.001}, elev=el, lev_cost=0.0095)[0]}
        RES[nm] = r_; log(nm, r_["live"]); log("   realistic", r_["realistic"])

if G == "taxloss":   # how much tax-loss harvesting / wash-sale care would save in a regular (taxable) account
    yrs_ = pd.DatetimeIndex(S.dates).year.values
    def analyse(label, kw, cool=None):
        L = []; c, tr = S.sim(**kw, log=L, cool=cool); sm = S.summ(c, tr); out = {"per_year_pct": sm["1999-2026"]["per_year_pct"], "worst_drop_pct": sm["1999-2026"]["worst_drop_pct"], "trades": len(tr)}
        X = pd.DataFrame(L, columns=["k", "j", "d0", "d1", "dol", "ret"]); X["pnl"] = X.dol * X.ret; X["y"] = yrs_[X.d1.values]
        eqy = pd.Series(c, index=S.dates).groupby(yrs_).first()        # account value at the start of each year
        # wash sales: a losing sale followed by a re-buy of the same ticker within 30 calendar days
        X = X.sort_values("d0").reset_index(drop=True); wash_shift = {}; wash_n = 0; wash_total = 0.0
        byk = {}
        for i, r in X.iterrows(): byk.setdefault((r.k, r.j), []).append(i)
        for key, idx in byk.items():
            for a_, b_ in zip(idx, idx[1:]):
                A, B = X.loc[a_], X.loc[b_]
                if A.pnl < 0 and (S.dates[int(B.d0)] - S.dates[int(A.d1)]).days <= 30:
                    wash_n += 1; wash_total += -A.pnl
                    if yrs_[int(B.d1)] != yrs_[int(A.d1)]: wash_shift[yrs_[int(A.d1)]] = wash_shift.get(yrs_[int(A.d1)], 0) + (-A.pnl)   # loss pushed into next year
        # positions open at year-end with a paper loss (what a December harvest could realise)
        harv = {}
        for y in range(int(yrs_[t0]), int(yrs_[-1])):
            ye = int(np.flatnonzero(yrs_ == y)[-1])
            op = X[(X.d0 <= ye) & (X.d1 > ye)]
            for _, r in op.iterrows():
                Cx = S.E_C if r.k == "E" else S.S_C; ur = r.dol * (Cx[ye, int(r.j)] / Cx[int(r.d0), int(r.j)] - 1)
                if ur < 0: harv[y] = harv.get(y, 0) + (-ur)
        Y = sorted(set(int(y) for y in X.y))
        rows = {}
        for y in Y:
            g = X[X.y == y]; e0 = float(eqy.get(y, np.nan))
            rows[y] = {"gains_pct": round(float(g.pnl[g.pnl > 0].sum()) / e0 * 100, 1), "losses_pct": round(float(-g.pnl[g.pnl < 0].sum()) / e0 * 100, 1), "net_pct": round(float(g.pnl.sum()) / e0 * 100, 1),
                       "wash_loss_pushed_to_next_year_pct": round(wash_shift.get(y, 0) / e0 * 100, 2), "year_end_paper_losses_pct": round(harv.get(y, 0) / e0 * 100, 2)}
        R_ = pd.DataFrame(rows).T
        out.update({"wash_sales": wash_n, "wash_sales_per_year": round(wash_n / len(Y), 1), "avg per year (percent of account)": {k: round(float(R_[k].mean()), 2) for k in R_.columns},
                    "years": {int(k): v for k, v in rows.items()}})
        RES[label] = out; print(label, json.dumps({k: v for k, v in out.items() if k != "years"}), flush=True); return out
    a = analyse("live-like, today's rules", LIVE); analyse("realistic, today's rules", REAL)
    analyse("live-like, no re-buy within 31 days after a December loss", LIVE, cool="dec"); analyse("live-like, no re-buy within 31 days after ANY loss", LIVE, cool="31d")
    analyse("realistic, no re-buy within 31 days after ANY loss", REAL, cool="31d")
    avg = a["avg per year (percent of account)"]
    for acct in (3000, 10000):
        moved = (avg["wash_loss_pushed_to_next_year_pct"] + avg["year_end_paper_losses_pct"]) / 100 * acct
        RES[f"${acct:,} account: tax moved into the current year by a December harvest + wash-sale care (24% bracket)"] = {
            "losses_moved_per_year": round(moved, 2), "tax_moved_per_year": round(moved * 0.24, 2), "value_of_paying_that_tax_a_year_later_at_4pct": round(moved * 0.24 * 0.04, 2),
            "note": "Moving a loss into this year lowers this year's tax but raises next year's by the same amount (a timing shift), unless your tax rate changes or you stop trading."}

if G == "cooldown":   # Nov 29: full check of "don't re-buy a stock for N days after selling it at a loss"
    C2x = {**REAL, "cs": 0.003, "ce": 0.001, "cp": 0.001}
    def row(nm, **kw):
        r, c = run(LIVE, **kw); rr, _ = run(REAL, **kw); r2_, _ = run(C2x, **kw)
        out = {"live": r, "realistic": rr, "realistic x2 costs": r2_, "years_live": {int(k): round(float(v) * 100, 1) for k, v in yearly(c).items()}}
        RES[nm] = out; log(nm, r); log("   realistic", rr); return out
    base = row("base (v3.0 rules)")
    for d in (7, 14, 21, 31, 45, 60, 90): row(f"no re-buy {d} days after a losing sale", cool=d)
    for m in (0.02, 0.05): row(f"no re-buy 31 days, only after losses worse than -{int(m*100)}%", cool=31, cool_min=m)
    row("control: no re-buy 31 days after ANY sale (win or lose)", cool=31, cool_any=True)
    # luck check: skip random signals so the trade count drops by the same amount as the 31-day rule
    n0 = base["live"]["trades"]; n31 = RES["no re-buy 31 days after a losing sale"]["live"]["trades"]; q = 1 - n31 / max(n0, 1)
    pl, plr, pld = [], [], []
    for sd in range(8):
        rs = S.SIG & (np.random.default_rng(sd + 11).random(S.SIG.shape) >= q * 1.15)    # a bit more signal-skipping, since some skipped signals would not have been bought anyway
        r, _ = run(LIVE, sig=rs); rr, _ = run(REAL, sig=rs); pl.append(cagr(r)); plr.append(cagr(rr)); pld.append(r["1999-2026"]["worst_drop_pct"])
    RES["placebo: random skips (similar trade count)"] = {"live_cagr": sorted(pl), "realistic_cagr": sorted(plr), "live_worst_drop": sorted(pld), "skip_rate": round(float(q * 1.15), 3)}
    print("placebo live", sorted(pl), "realistic", sorted(plr), "worst drops", sorted(pld), flush=True)
    # with the v3.3 changes
    mr, earn, sector = strength_parts(); WF, WL = combo_b(mr, sector), np.where(sector, 1.5, 1.0); lite = S.SIG & ~earn
    row("v3.3", sig=lite, wmul=WF); row("v3.3 + no re-buy 31 days after a loss", sig=lite, wmul=WF, cool=31)
    row("v3.3-lite", sig=lite, wmul=WL); row("v3.3-lite + no re-buy 31 days after a loss", sig=lite, wmul=WL, cool=31)

if G == "credit":   # Dec 5: credit-spread gate on the dip bot's stock parking, using high-yield bond funds vs Treasuries (Yahoo; FRED blocked from GitHub)
    RES["variants"] = {}
    hy = S.chain("HYG", "VWEHX"); tr_ = pd.Series(S.BOND_R, index=S.dates).where(pd.Series(S.BOND_R, index=S.dates) != 0)
    lq = S.chain("LQD", "VWESX")
    def rel(a, b):
        x = (1 + a.fillna(0)).cumprod() / (1 + b.fillna(0)).cumprod(); return x.where(a.notna().cumsum() > 0)
    R1 = rel(hy, tr_); R2 = rel(hy, lq)
    RES["credit_proxy_from"] = {"high yield": str(hy.first_valid_index().date()) if hy.first_valid_index() is not None else None, "IG corp": str(lq.first_valid_index().date()) if lq.first_valid_index() is not None else None}
    G_ = {}
    for nm, rr in (("high yield vs Treasuries", R1), ("high yield vs investment-grade", R2)):
        G_[f"{nm}: 14wk avg above 25wk avg (spreads narrowing)"] = np.r_[True, ((rr.rolling(70, min_periods=60).mean() > rr.rolling(125, min_periods=110).mean()) | rr.isna()).values[:-1]]
        G_[f"{nm}: above its 100-day average"] = np.r_[True, ((rr > rr.rolling(100, min_periods=90).mean()) | rr.isna()).values[:-1]]
        G_[f"{nm}: above its 200-day average"] = np.r_[True, ((rr > rr.rolling(200, min_periods=180).mean()) | rr.isna()).values[:-1]]
    RES["share_of_days_calm"] = {k: round(100 * float(v[S.t0:].mean()), 1) for k, v in G_.items()}
    for lab, kw in (("live-like", LIVE), ("realistic", REAL)):
        o, _ = run(kw); RES["variants"][f"today's dip bot | {lab}"] = o; log(f"{lab} | today", o)
        for g_, arr in G_.items():
            o, _ = run(kw, parkx=arr); RES["variants"][f"park in stocks only if credit calm ({g_}) | {lab}"] = o; log(f"{lab} | {g_}", o)
        o, _ = run(kw, parkx=np.zeros(S.D, bool)); RES["variants"][f"never park in stocks (IEF/cash only) | {lab}"] = o; log(f"{lab} | never stock parking", o)
    for g_, arr in list(G_.items())[:2]:
        o, _ = run({**REAL, "cs": 0.003, "ce": 0.001, "cp": 0.001}, parkx=arr); RES["variants"][f"park only if credit calm ({g_}) | realistic 2x costs"] = o; log(f"2x | {g_}", o)
    o, _ = run({**REAL, "cs": 0.003, "ce": 0.001, "cp": 0.001}); RES["variants"]["today's dip bot | realistic 2x costs"] = o; log("2x | today", o)

if G == "newideas":   # Dec 5: new ideas from the 'untested strategies' research, 1999-2026 daily, strict checks (early vs late halves, placebos, realistic costs)
    import urllib.request
    RES["variants"] = {}; dnI = pd.DatetimeIndex(S.dates); t0 = S.t0; D = S.D
    base_live, c_live = run(LIVE); base_real, c_real = run(REAL)
    RES["variants"]["dip bot v3.0 (today) | live-like"] = base_live; RES["variants"]["dip bot v3.0 (today) | realistic"] = base_real
    # ---- 1) credit-spread gate on the stock parking (park in stock ETFs only when credit spreads are calm) ----
    def fred(sid):
        if S.DRY:
            rng = np.random.default_rng(len(sid)); return pd.Series(3 + np.cumsum(rng.normal(0, 0.03, D)), index=S.dates).clip(0.5, 20)
        for a in range(4):
            try:
                txt = urllib.request.urlopen(urllib.request.Request(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}", headers={"User-Agent": "Mozilla/5.0"}), timeout=60).read().decode()
                df = pd.read_csv(io.StringIO(txt)); df.columns = ["d", "v"]; df["v"] = pd.to_numeric(df.v, errors="coerce"); s_ = pd.Series(df.v.values, index=pd.to_datetime(df.d)).dropna()
                print(f"FRED {sid}: {len(s_)} rows from {s_.index[0].date()}", flush=True); return s_
            except Exception as e: print("FRED retry", sid, e, flush=True); time.sleep(5 * (a + 1))
        return None
    GATES = {}; RES["credit_data"] = {}
    for sid in ("BAMLH0A0HYM2", "BAA10Y"):
        s_ = fred(sid)
        if s_ is None or len(s_) < 500: RES["credit_data"][sid] = "unavailable"; continue
        s_ = s_.reindex(s_.index.union(S.dates)).ffill(limit=10).reindex(S.dates); RES["credit_data"][sid] = {"from": str(s_.first_valid_index().date()), "rows": int(s_.notna().sum())}
        calm = (s_.rolling(70, min_periods=60).mean() < s_.rolling(125, min_periods=110).mean()) | s_.isna()          # 14-week avg below 25-week avg (no data -> no change)
        GATES[f"{sid}: 14wk avg < 25wk avg"] = np.r_[True, calm.values[:-1]]
        lowish = (s_ < s_.rolling(252, min_periods=200).median()) | s_.isna()
        GATES[f"{sid}: below its 1-year median"] = np.r_[True, lowish.values[:-1]]
    for lab, kw in (("live-like", LIVE), ("realistic", REAL)):
        for g_, arr in GATES.items():
            o, _ = run(kw, parkx=arr); RES["variants"][f"dip bot + park in stocks only if credit calm ({g_}) | {lab}"] = o; log(f"{lab} | credit gate {g_}", o)
        o, _ = run(kw, cash_interest=True); RES["variants"][f"dip bot, idle cash earns T-bills | {lab}"] = o; log(f"{lab} | T-bill cash", o)
    # ---- 2) all-time-high breakout, very wide ATR trailing stop (Zarattini-Pagani-Wilcox style), S&P 500 members as of each date ----
    Cd = S.Cs; Cv = Cd.values; Ov = S.S_O; Hd = S.AH[S.tick].reindex(Cd.index).values; Ld = S.AL[S.tick].reindex(Cd.index).values
    Mv = S.M.values; pc = np.vstack([np.full((1, Cv.shape[1]), np.nan), Cv[:-1]])
    tr_ = np.nanmax(np.stack([Hd - Ld, np.abs(Hd - pc), np.abs(Ld - pc)]), axis=0); ATR = pd.DataFrame(tr_).rolling(42, min_periods=30).mean().values
    hist = Cd.notna().cumsum().values; ATH = (Cv >= Cd.cummax().shift(1).values) & (hist >= 252)
    r12 = (Cd / Cd.shift(252) - 1).values; atrp = ATR / Cv; spy = S.spy.values; spy200 = np.r_[True, (S.spy > S.spy.rolling(200).mean()).values[:-1]]
    TB = S.TBILL_R
    def ath(N=20, k=10.0, rank="r12", real=True, mkt=False, cost=None, seed=None, randsig=False):
        rng = np.random.default_rng(seed) if seed is not None else None; cs_ = cost if cost is not None else (0.0015 if real else 0.0008)
        pos = {}; cash = 1.0; curve = np.ones(D); trades = []; pend_buy = []; pend_sell = []; holds = []
        for t in range(t0, D):
            # value update: open fills first (realistic), then close-to-close
            for j in pend_sell:
                if j in pos:
                    v, e0, d0, hi = pos.pop(j); px = Ov[t, j] if np.isfinite(Ov[t, j]) and np.isfinite(Cv[t - 1, j]) else Cv[t - 1, j]
                    v = v * (px / Cv[t - 1, j] if np.isfinite(px) and np.isfinite(Cv[t - 1, j]) and Cv[t - 1, j] > 0 else 1.0); cash += v * (1 - cs_); trades.append((d0, "S", v * (1 - cs_) / e0 - 1)); holds.append(t - d0)
            eq = cash + sum(p[0] for p in pos.values())
            for j in pend_buy:
                if j in pos or len(pos) >= N: continue
                px = Ov[t, j] if real else Cv[t - 1, j]
                if not (np.isfinite(px) and px > 0): continue
                a = min(eq / N, cash)
                if a < 0.2 * eq / N: break
                cash -= a; v = a * (1 - cs_) * (Cv[t, j] / px if np.isfinite(Cv[t, j]) else 1.0); pos[j] = [v, a, t, Cv[t, j] if np.isfinite(Cv[t, j]) else px]
            pend_buy, pend_sell = [], []
            cash *= 1 + TB[t]
            for j, p in pos.items():
                if p[2] == t: continue
                if np.isfinite(Cv[t, j]) and np.isfinite(Cv[t - 1, j]) and Cv[t - 1, j] > 0: p[0] *= Cv[t, j] / Cv[t - 1, j]
                elif not np.isfinite(Cv[t, j]): pend_sell.append(j)                          # stopped trading: out
            # exits: close below (highest close since entry - k x ATR)
            for j, p in pos.items():
                if np.isfinite(Cv[t, j]):
                    p[3] = max(p[3], Cv[t, j])
                    if np.isfinite(ATR[t, j]) and Cv[t, j] < p[3] - k * ATR[t, j]: pend_sell.append(j)
            # entries for tomorrow's open
            if len(pos) - len(pend_sell) < N and (not mkt or spy200[t + 1 if t + 1 < D else t]):
                ok = Mv[t] & np.isfinite(Cv[t]) & (Cv[t] > 5) & np.isfinite(ATR[t])
                sig = ok & (ATH[t] if not randsig else (rng.random(Cv.shape[1]) < 0.02))
                cand = [j for j in np.flatnonzero(sig) if j not in pos]
                if cand:
                    if rng is not None and not randsig: rng.shuffle(cand)
                    elif rank == "r12": cand.sort(key=lambda j: -(r12[t, j] if np.isfinite(r12[t, j]) else -9))
                    elif rank == "calm": cand.sort(key=lambda j: atrp[t, j] if np.isfinite(atrp[t, j]) else 9)
                    pend_buy = cand[: N - (len(pos) - len(pend_sell))]
                if not real:                                                                 # live-like: fill at today's close
                    pass
            curve[t] = cash + sum(p[0] for p in pos.values())
        return curve, trades, holds
    def athrun(name, **kw):
        c, tr, hd = ath(**kw); s_ = S.summ(c, tr); rs = np.array([x[2] for x in tr]) if tr else np.zeros(1)
        o = {k: s_[k] for k in ("1999-2026", "1999-2012", "2013-2026", "dot-com 2000-02", "2008 crash", "2020 covid", "2022 bear") if k in s_}
        m1 = pd.Series(c[t0:], index=dnI[t0:]).resample("ME").last().pct_change().dropna(); m2 = pd.Series(c_real[t0:], index=dnI[t0:]).resample("ME").last().pct_change().dropna()
        o.update({"sharpe": sharpe(c), "trades": len(tr), "win_pct": round(float((rs > 0).mean()) * 100, 1), "avg_trade_pct": round(float(rs.mean()) * 100, 2),
                  "median_hold_days": int(np.median(hd)) if hd else None, "corr_with_dip_bot_monthly": round(float(m1.corr(m2)), 2)})
        RES["variants"][name] = o; log(name, o); return c
    athrun("ATH breakout | 20 slots | 10x ATR stop | rank by 12m return | realistic")
    athrun("ATH breakout | 20 slots | 10x ATR stop | rank calmest first | realistic", rank="calm")
    athrun("ATH breakout | 20 slots | 5x ATR stop | realistic", k=5.0)
    athrun("ATH breakout | 10 slots | 10x ATR stop | realistic", N=10)
    athrun("ATH breakout | 20 slots | 10x ATR | new buys only if SPY > 200-day | realistic", mkt=True)
    athrun("ATH breakout | 20 slots | 10x ATR | 2x costs", cost=0.003)
    for sd in (1, 2, 3): athrun(f"PLACEBO: random member stocks (not ATH), same exits (seed {sd})", randsig=True, seed=sd)
    for sd in (1, 2): athrun(f"PLACEBO: ATH stocks picked at random order (seed {sd})", seed=100 + sd)
    spyc = np.r_[np.ones(t0), np.cumprod(1 + np.nan_to_num(S.spyr[t0:]))]; o = {k: S.summ(spyc, [])[k] for k in ("1999-2026", "1999-2012", "2013-2026", "2008 crash", "2022 bear") if k in S.summ(spyc, [])}; o["sharpe"] = sharpe(spyc)
    RES["variants"]["SPY buy and hold"] = o; log("SPY buy and hold", {**o, "trades": 0})
    # ---- 3) multi-asset trend following (time-series momentum), stacked on / carved from the dip bot ----
    TA = {"US stocks": ("SPY",), "Intl stocks": ("EFA", "VDMIX"), "EM stocks": ("EEM", "VEIEX"), "Long Treasuries": ("TLT", "VUSTX"), "10y Treasuries": ("IEF", "VFITX"),
          "Gold": ("GLD", "GC=F"), "Commodities": ("DBC", "^SPGSCI"), "US dollar": ("UUP", "DX-Y.NYB")}
    TR = {k: S.chain(*v) for k, v in TA.items()}; TRd = pd.DataFrame(TR).reindex(S.dates)
    RES["trend_assets_from"] = {k: (str(v.first_valid_index().date()) if v.first_valid_index() is not None else None) for k, v in TR.items()}
    lv = (1 + TRd.fillna(0)).cumprod().where(TRd.notna().cumsum() > 0); tb = pd.Series(TB, index=S.dates)
    r12a = lv / lv.shift(252) - 1; tb12 = (1 + tb).rolling(252).apply(np.prod, raw=True) - 1; vol63 = TRd.rolling(63, min_periods=40).std() * np.sqrt(252)
    ms = set(i for i in range(1, D) if S.dates[i].month != S.dates[i - 1].month); W = np.zeros(TRd.shape); w_ = np.zeros(TRd.shape[1])
    for t in range(1, D):
        if t in ms:
            on = (r12a.values[t - 1] > tb12.values[t - 1]) & np.isfinite(vol63.values[t - 1])
            iv = np.where(on, 1 / np.maximum(vol63.values[t - 1], 0.03), 0.0); n_av = np.isfinite(vol63.values[t - 1]).sum()
            w_ = iv / max(1, n_av) * 0.10 if n_av else np.zeros_like(iv)                      # each asset ~ (10% / n) vol budget -> ~10% portfolio vol when all on
        W[t] = w_
    ex = np.nansum(W * (np.nan_to_num(TRd.values) - TB[:, None]), axis=1); ex -= 0.0005 / 21 * (np.abs(np.diff(np.vstack([W[:1], W]), axis=0)).sum(1) > 0)
    trend_c = np.r_[np.ones(t0), np.cumprod(1 + TB[t0:] + ex[t0:])]
    def stats_of(c, name, base=None):
        s_ = S.summ(c, []); o = {k: s_[k] for k in ("1999-2026", "1999-2012", "2013-2026", "dot-com 2000-02", "2008 crash", "2020 covid", "2022 bear") if k in s_}; o["sharpe"] = sharpe(c)
        if base is not None:
            m1 = pd.Series(c[t0:], index=dnI[t0:]).resample("ME").last().pct_change().dropna(); m2 = pd.Series(base[t0:], index=dnI[t0:]).resample("ME").last().pct_change().dropna(); o["corr_with_dip_bot_monthly"] = round(float(m1.corr(m2)), 2)
        RES["variants"][name] = o; log(name, {**o, "trades": 0}); return o
    stats_of(trend_c, "Trend following alone (8 assets, long or cash, ~10% vol, monthly)", c_real)
    dr = np.r_[0, c_real[1:] / c_real[:-1] - 1]
    for k_ in (0.5, 1.0):
        st = np.r_[np.ones(t0), np.cumprod(1 + dr[t0:] + k_ * ex[t0:])]; stats_of(st, f"Dip bot (realistic) + trend STACKED at {k_:.0%} (needs futures/return-stacked ETF)")
    tr_r = np.r_[0, trend_c[1:] / trend_c[:-1] - 1]
    for w0 in (0.2, 0.3):
        cv = np.ones(D); a_, b_ = 1 - w0, w0
        for t in range(t0, D):
            a_ *= 1 + dr[t]; b_ *= 1 + tr_r[t]; cv[t] = a_ + b_
            if t in ms: tot = a_ + b_; a_, b_ = tot * (1 - w0), tot * w0
        stats_of(cv, f"Dip bot (realistic) {int(100-w0*100)}% + trend {int(w0*100)}% (carved out, rebalanced monthly)")
    stats_of(c_real, "Dip bot (realistic) alone - reference")

if G == "connors":   # Dec 4: Connors-style entry filters on the dip signal, 1999-2026 daily (v3.0 rules: decide at the close), live-like + realistic
    Cd = S.Cs; Hd = S.AH[S.tick].reindex(Cd.index).values; Ld = S.AL[S.tick].reindex(Cd.index).values; Cv = Cd.values
    dl = Cd.diff(); up_, dn_ = dl.clip(lower=0), (-dl).clip(lower=0)
    def rsi(n_):
        a_ = up_.ewm(alpha=1 / n_, adjust=False).mean(); b_ = dn_.ewm(alpha=1 / n_, adjust=False).mean(); r_ = 100 - 100 / (1 + a_ / b_.where(b_ > 0)); return r_.fillna(100).values
    R2, R3 = rsi(2), rsi(3)
    sg = np.sign(np.nan_to_num(dl.values)); STK = np.zeros_like(sg)
    for t_ in range(1, len(sg)):
        st_ = STK[t_ - 1]; STK[t_] = np.where(sg[t_] > 0, np.where(st_ > 0, st_ + 1, 1), np.where(sg[t_] < 0, np.where(st_ < 0, st_ - 1, -1), 0))
    sd_ = pd.DataFrame(STK).diff(); su = sd_.clip(lower=0).ewm(alpha=0.5, adjust=False).mean(); sdn = (-sd_).clip(lower=0).ewm(alpha=0.5, adjust=False).mean()
    SR = (100 - 100 / (1 + su / sdn.where(sdn > 0))).fillna(100).values
    r1 = Cd.pct_change(); PR = r1.rolling(101, min_periods=60).apply(lambda x: 100 * np.mean(x[:-1] < x[-1]), raw=True).values
    CRSI = (R3 + SR + PR) / 3
    IBS = np.where(Hd > Ld, (Cv - Ld) / np.where(Hd > Ld, Hd - Ld, 1), 0.5)
    ma20 = Cd.rolling(20).mean().values; sd20 = Cd.rolling(20).std(ddof=0).values
    dd3 = ((Cd < Cd.shift(1)) & (Cd.shift(1) < Cd.shift(2)) & (Cd.shift(2) < Cd.shift(3))).values
    FM = {"RSI(2) < 5": R2 < 5, "RSI(2) < 10": R2 < 10, "RSI(2) < 20": R2 < 20, "IBS < 0.2": IBS < 0.2, "IBS < 0.3": IBS < 0.3, "IBS < 0.5": IBS < 0.5,
          "RSI(2) < 10 and IBS < 0.3": (R2 < 10) & (IBS < 0.3), "ConnorsRSI < 15": CRSI < 15, "ConnorsRSI < 25": CRSI < 25,
          "2-day cumulative RSI(2) < 35": (R2 + np.r_[np.full((1, R2.shape[1]), 100.0), R2[:-1]]) < 35, "below lower Bollinger (20, 2)": Cv < ma20 - 2 * sd20,
          "3+ down days": dd3, "opposite: IBS > 0.5": IBS > 0.5}
    RES["variants"] = {}; base_sig = S.SIG
    hit = {k_: float((base_sig & m_).sum() / max(1, base_sig.sum())) for k_, m_ in FM.items()}
    for lab, kw in (("live-like", LIVE), ("realistic", REAL)):
        rows = {"v3.0 (today's daily rules)": run(kw)[0]}; log(lab + " | v3.0", rows["v3.0 (today's daily rules)"])
        for k_, m_ in FM.items(): rows[f"only buy if {k_}"] = run(kw, sig=base_sig & m_)[0]; log(f"{lab} | {k_}", rows[f"only buy if {k_}"])
        for p_ in (0.3, 0.5, 0.7):
            for sd in (1, 2):
                rng = np.random.default_rng(100 * sd + int(p_ * 10)); rows[f"PLACEBO keep {int(p_*100)}% at random (seed {sd})"] = run(kw, sig=base_sig & (rng.random(base_sig.shape) < p_))[0]; log(f"{lab} | placebo keep {p_} ({sd})", rows[f"PLACEBO keep {int(p_*100)}% at random (seed {sd})"])
        RES["variants"][lab] = rows
    X2 = {**REAL, "cs": 0.003, "ce": 0.001, "cp": 0.001}
    RES["variants"]["realistic 2x costs"] = {"v3.0": run(X2)[0],
        **{f"only buy if {k_}": run(X2, sig=base_sig & FM[k_])[0] for k_ in ("RSI(2) < 10", "IBS < 0.3", "ConnorsRSI < 25", "RSI(2) < 10 and IBS < 0.3")}}
    RES["share_of_dip_signals_that_pass"] = {k_: round(100 * v_, 1) for k_, v_ in hit.items()}
    print("pass rates", RES["share_of_dip_signals_that_pass"], flush=True)

if G == "attr":   # Dec 3: who makes the money - dip trades or the parking (Clear Leader stock ETFs / IEF bonds / cash)? + daily v3.2 approximation
    dnI = pd.DatetimeIndex(dn); RES["variants"] = {}
    def sub(curve, a, b="2100-01-01"):
        ix = np.flatnonzero((dn >= np.datetime64(a)) & (dn < np.datetime64(b)) & (np.arange(len(dn)) >= t0)); cv = curve[ix] / curve[ix[0] - 1]; y = len(ix) / 252
        return {"per_year_pct": round((cv[-1] ** (1 / y) - 1) * 100, 1), "worst_drop_pct": round(float((cv / np.maximum.accumulate(np.r_[1, cv])[1:] - 1).min()) * 100, 1)}
    def attr_run(name, kw, **extra):
        A_ = []; c, tr = S.sim(**{**kw, **extra}, attr=A_); s_ = S.summ(c, tr)
        df = pd.DataFrame(A_, columns=["t", "eq", "dip", "etf", "park", "where", "idle"]); df["y"] = dnI[df.t].year
        lab = {"SPY": "stock ETFs (Clear Leader)", "IEF": "bonds (IEF)", "CASH": "cash"}; df["w"] = df["where"].map(lambda x: lab.get(x, "rebound ETFs"))
        yrs = {}
        for y, g in df.groupby("y"):
            e0 = g["eq"].iloc[0]; tot = c[g.t.iloc[-1]] / e0 - 1
            row = {"total": round(tot * 100, 1), "dip stocks": round(float((g["eq"] * g.dip).sum() / e0) * 100, 1), "dip ETFs": round(float((g["eq"] * g.etf).sum() / e0) * 100, 1)}
            for w_ in lab.values(): row["parked: " + w_] = round(float((g["eq"] * g.park)[g.w == w_].sum() / e0) * 100, 1)
            row["costs"] = round(row["total"] - row["dip stocks"] - row["dip ETFs"] - sum(v for k, v in row.items() if k.startswith("parked")), 1)
            row["avg % of money parked"] = round(float(g.idle.mean()) * 100)
            yrs[str(y)] = row
        keys = list(next(iter(yrs.values())).keys())
        avg = {k: round(float(np.mean([r[k] for r in yrs.values()])), 1) for k in keys}
        time_share = {w_: round(float(df.idle[df.w == w_].sum() / len(df)) * 100, 1) for w_ in lab.values()}
        out = {"1999-2026": s_["1999-2026"], "1999-2012": s_["1999-2012"], "2013-2026": s_["2013-2026"], "2016-2026": sub(c, "2016-01-01"),
               "2008 crash": s_.get("2008 crash"), "2022 bear": s_.get("2022 bear"), "dot-com 2000-02": s_.get("dot-com 2000-02"), "sharpe": sharpe(c),
               "trades_per_month": s_["trades_per_month"], "avg_trade_pct": s_["avg_trade_pct"],
               "average year: contribution by part (pct points)": avg, "% of all time the money sat in each parking (idle share x days)": time_share, "years": yrs}
        RES["variants"][name] = out
        print(f"{name:66s} {out['1999-2026']['per_year_pct']}%/yr worst {out['1999-2026']['worst_drop_pct']} | 2016-26 {out['2016-2026']['per_year_pct']} | sharpe {out['sharpe']} | avg yr {json.dumps(avg)} | time {json.dumps(time_share)}", flush=True)
        return c
    NODIP = np.zeros_like(S.SIG)
    for lab_, kw, sl in (("live-like", LIVE, 0.0), ("realistic", REAL, 0.0)):
        attr_run(f"{lab_} | v3.0 (today's daily engine)", kw)
        attr_run(f"{lab_} | v3.0 dips only, spare money in cash (0%)", kw, park_force="cash")
        attr_run(f"{lab_} | v3.0 dips only, spare money in T-bills", kw, park_force="cash", cash_interest=True)
        attr_run(f"{lab_} | parking alone (no dip trades)", kw, sig=NODIP, etf=False)
        attr_run(f"{lab_} | v3.2 daily approx (+5% via day's high, dip buys via day's low)", kw, v32d={"x": 0.05, "slip": sl})
        attr_run(f"{lab_} | v3.2 daily approx, dips only, spare money in T-bills", kw, v32d={"x": 0.05, "slip": sl}, park_force="cash", cash_interest=True)
    attr_run("stress: realistic + 0.2% worse price on every daytime fill | v3.2 daily approx", REAL, v32d={"x": 0.05, "slip": 0.002})
    attr_run("stress: realistic 2x costs | v3.2 daily approx", {**REAL, "cs": 0.003, "ce": 0.001, "cp": 0.001}, v32d={"x": 0.05, "slip": 0.0})
    attr_run("stress: realistic 2x costs | v3.0", {**REAL, "cs": 0.003, "ce": 0.001, "cp": 0.001})
    BR = S.BOND_R; SR = S.spyr; BM = {}
    for nm, r_ in (("SPY", SR), ("IEF bonds", BR), ("60/40 SPY/IEF (rebalanced daily)", 0.6 * SR + 0.4 * BR), ("80/20 SPY/IEF", 0.8 * SR + 0.2 * BR)):
        c = np.cumprod(1 + np.nan_to_num(r_)); c = c / c[t0 - 1]; s_ = S.summ(c, [])
        BM[nm] = {"1999-2026": s_["1999-2026"], "2013-2026": s_["2013-2026"], "2016-2026": sub(c, "2016-01-01"), "2008 crash": s_.get("2008 crash"), "2022 bear": s_.get("2022 bear"),
                  "dot-com 2000-02": s_.get("dot-com 2000-02"), "sharpe": sharpe(c)}
        print(f"BENCH {nm:40s} {BM[nm]['1999-2026']['per_year_pct']}%/yr worst {BM[nm]['1999-2026']['worst_drop_pct']} | 2016-26 {BM[nm]['2016-2026']['per_year_pct']} | sharpe {BM[nm]['sharpe']}", flush=True)
    RES["benchmarks"] = BM
    RES["calibration"] = "Compare 2016-2026 here with the 5-minute replay (data/intraday_fillgap.json etc.): replay v3.0 3:45-only 27.2%/yr (worst -15.8%), v3.2 30.5%/yr (worst -16.8%). The daily approximation is only trusted for crash years if its v3.0 -> v3.2 change over 2016-2026 is close to the replay's (+3.3 points)."

os.makedirs("data", exist_ok=True); json.dump(RES, open(OUT, "w"), indent=1, default=str)
print("DONE", G, int(time.time() - T_START), "s")
