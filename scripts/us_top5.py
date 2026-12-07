"""US test of the India Rs 2-10 lakh pick ("strategy 2") - same rules, never tuned on US data, full robustness battery (Dec 7 2026).
Rules copied from India: each month on a fixed trading day, rank the 200 most-traded point-in-time S&P 500 members (120-day median
dollar volume, re-picked Jan/Jul) by (6-month + 12-month return) / annualised 120-day volatility; hold the top 5 equal weight (fills at
the NEXT day's close), a held stock stays while ranked in the top 8 (1.5x buffer); strict crash filter = SPY AND the equal-weight
S&P 500 both above their 100-day averages (checked at each reshuffle); daily exit = between reshuffles, the day after a close with the
filter off, sell everything and wait until the next monthly reshuffle; while out, GLD if GLD is above its 100-day average, else T-bills.
Costs 0.10% per side (large caps; Robinhood has no commission). Fractional shares, so no whole-share rounding.
Data: Johnbrick123/sp500-data (point-in-time S&P 500 incl. delisted, adjusted closes incl. dividends), 1998-2026; T-bills: FRED DTB3.
Benchmark "SPY + filter" = SPY with the same strict filter (4 parts), the US twin of the India "Nifty ETF + filter".
Rules fixed BEFORE running (thresholds in pts are relative to SPY + filter where India used absolute rupee numbers):
TRUST = HIGH if all 9 CORE pass AND >= 10 of 12 SUPPORTING; GOOD if <= 1 core fails AND >= 8 supporting; LOW if >= 3 core fail; else MEDIUM.
 CORE K1 beats SPY+filter per year in >= 5 of 6 periods (1998-02, 2003-07, 2008-12, 2013-17, 2018-22, 2023-26)
      K2 both halves (1998-2008, 2009-2026): per year >= SPY+filter + 5, worst fall (worst of 4 accounts) >= -50%
      K3 all 18 start days: every per year >= SPY+filter + 4, every worst fall >= -55%, median worst >= -50%
      K4 16 neighbours: >= 13 within 5 pts of base with typical worst >= -55%, and all 16 beat SPY+filter
      K5 double costs: per year >= SPY+filter + 5
      K6 beats >= 95% of 100 random 5-stock pickers (same filter, exit, costs)
      K7 monthly return over SPY+filter: t-stat >= 3.0
      K8 probabilistic Sharpe: >= 95% chance its Sharpe beats SPY+filter's (one try: the recipe was fixed on India data)
      K9 3-year stretches starting every quarter 1998-2023: median per year >= SPY+filter's median + 4, beats it in >= 75%, loses in <= 10%
 SUPPORTING S1 fills 2 days late; S2 exit 2 days late (each: per year >= base - 4, typical worst >= -55%)
      S3 beats >= 90% of 100 random-exit-day placebos; S4 beats >= 90% of 100 random-filter-timing placebos (per year / |worst|, day-1 account)
      S5 100 runs with a random 20% of stocks deleted: 5th percentile per year >= SPY+filter + 5, >= 90% typical worst >= -55%
      S6 without its 10 biggest winners ever: per year >= SPY+filter + 3
      S7 50 chaos runs (10% of buys fail, 10% of exit days missed): median per year >= base - 3, >= 90% typical worst >= -55%
      S8 10 crashes: typical fall no deeper than SPY's in >= 7, never deeper by more than 15 pts
      S9 the 5 WEAKEST stocks instead: per year <= SPY+filter
      S10 after US tax (24% on each year's net gain): per year >= SPY buy & hold after tax (15% once at the end)
      S11 triple costs: per year >= SPY+filter
      S12 last 10 years (2016-2026): per year >= SPY buy & hold
Research only, not financial advice."""
import os, sys, json, math, urllib.request
from statistics import NormalDist
import numpy as np, pandas as pd
DRY = os.environ.get("DRY") == "1"; ND = NormalDist()
OUT = "data/us_top5.json" if not DRY else "/tmp/us_top5_dry.json"
DATA = os.environ.get("US_DATA", "/tmp/usdata"); REL = "https://github.com/Johnbrick123/sp500-data/releases/download/snapshot-2026-11/"
COST = 0.001; ETF_SW = 0.0005; T0 = "1998-01-01" if not DRY else "2012-01-01"
TB_APPROX = {1996: 5.0, 1997: 5.1, 1998: 4.8, 1999: 4.6, 2000: 5.8, 2001: 3.4, 2002: 1.6, 2003: 1.0, 2004: 1.4, 2005: 3.2, 2006: 4.7, 2007: 4.4, 2008: 1.4,
             2009: 0.15, 2010: 0.14, 2011: 0.05, 2012: 0.09, 2013: 0.06, 2014: 0.03, 2015: 0.05, 2016: 0.32, 2017: 0.93, 2018: 1.94, 2019: 2.06, 2020: 0.36,
             2021: 0.05, 2022: 2.02, 2023: 5.07, 2024: 4.97, 2025: 4.2, 2026: 3.8}
def main():
    os.makedirs(DATA, exist_ok=True)
    for f in ("prices.parquet", "membership_intervals.parquet"):
        if not os.path.exists(f"{DATA}/{f}"): urllib.request.urlretrieve(REL + f, f"{DATA}/{f}")
    mem = pd.read_parquet(f"{DATA}/membership_intervals.parquet"); mem["start"] = pd.to_datetime(mem.start); mem["end"] = pd.to_datetime(mem.end)
    px = pd.read_parquet(f"{DATA}/prices.parquet", columns=["date", "ticker", "close", "volume", "adj_close"]); px["date"] = pd.to_datetime(px.date)
    px = px[(px.date >= "1996-01-01") & px.ticker.isin(set(mem.ticker) | {"SPY", "GLD"})]
    dates = pd.DatetimeIndex(sorted(px[px.ticker == "SPY"].date.unique())); D = len(dates)
    piv = lambda col, dt: px.pivot_table(index="date", columns="ticker", values=col).reindex(index=dates).astype(dt)
    A = piv("adj_close", np.float64); DV = (piv("close", np.float32) * piv("volume", np.float32)); del px
    spyA = A.pop("SPY").ffill(); gldA = A.pop("GLD") if "GLD" in A else pd.Series(np.nan, index=dates); DV = DV.reindex(columns=A.columns)
    tick = list(A.columns); S = len(tick); ti = {t: i for i, t in enumerate(tick)}
    valid = A.notna().values
    M = np.zeros((D, S), bool)
    for _, m in mem.iterrows():
        if m.ticker in ti: M[(dates >= m.start) & (dates < (m.end if pd.notna(m.end) else pd.Timestamp("2100-01-01"))), ti[m.ticker]] = True
    P = A.ffill(); Rdf = (A / A.ffill().shift(1) - 1); Rdf = Rdf.where(valid)
    glitch = (Rdf.abs() > 0.5).rolling(6, min_periods=1).max().fillna(0).astype(bool).values
    Rt = np.nan_to_num(Rdf.clip(-0.95, 3.0).values, nan=0.0)
    lastv = np.array([np.where(valid[:, j])[0][-1] if valid[:, j].any() else -1 for j in range(S)])
    vol = Rdf.rolling(120, min_periods=80).std() * np.sqrt(252)
    hist = P.notna() & P.shift(273).notna()
    def sc(x): return (x.where(hist) / vol).replace([np.inf, -np.inf], np.nan).values.astype(np.float32)
    SCV = {"(6m+12m)/vol": sc((P / P.shift(126) - 1) + (P / P.shift(252) - 1)),
           "(3m+6m+12m)/vol": sc((P / P.shift(63) - 1) + (P / P.shift(126) - 1) + (P / P.shift(252) - 1)),
           "(6m+12m)/60-day vol": ((((P / P.shift(126) - 1) + (P / P.shift(252) - 1)).where(hist)) / (Rdf.rolling(60, min_periods=40).std() * np.sqrt(252))).replace([np.inf, -np.inf], np.nan).values.astype(np.float32),
           "(6m+12m) skip last month/vol": sc((P.shift(21) / P.shift(147) - 1) + (P.shift(21) / P.shift(273) - 1)),
           "12-1 month/vol": sc(P.shift(21) / P.shift(252) - 1)}
    tv = DV.rolling(120, min_periods=60).median().values
    halves = [i for i in range(1, D) if dates[i].month in (1, 7) and dates[i - 1].month not in (1, 7)]
    def members(K):
        out = np.zeros((D, S), bool); b = halves + [D]
        for a, z in zip(b[:-1], b[1:]):
            row = np.where(M[a - 1] & np.isfinite(tv[a - 1]), tv[a - 1], -1.0); top = np.argsort(-row)[:K]; top = top[row[top] > 0]
            out[a:z, top] = True
        return out & M
    MEM = {200: members(200)}
    # market states (index i = state at the close of day i-1, like the India engine)
    spy = spyA.values; spy_r = np.r_[0.0, spy[1:] / spy[:-1] - 1]
    prevM = np.vstack([np.zeros((1, S), bool), M[:-1]]) & valid
    ew_r = np.where(prevM.sum(1) > 0, np.where(prevM, Rt, 0).sum(1) / np.maximum(prevM.sum(1), 1), 0.0); ewi = np.cumprod(1 + ew_r)
    up = lambda x, m: np.r_[False, (pd.Series(x) > pd.Series(x).rolling(m).mean()).values[:-1]]
    SPYUP = {m: up(spy, m) for m in (80, 100, 120, 150)}; EWUP = {m: up(ewi, m) for m in (80, 100, 120, 150)}
    g = gldA.ffill().values; g_r = np.nan_to_num(np.r_[0.0, g[1:] / g[:-1] - 1]); gtr = up(np.nan_to_num(g, nan=0.0), 100) & np.r_[False, np.isfinite(pd.Series(g).rolling(100).mean().values[:-1])]
    tb_src = "FRED DTB3"
    try:
        if DRY: raise RuntimeError("dry run: approximate yearly T-bill table")
        raw = urllib.request.urlopen(urllib.request.Request("https://fred.stlouisfed.org/graph/fredgraph.csv?id=DTB3", headers={"User-Agent": "Mozilla/5.0"}), timeout=60).read().decode()
        f = pd.read_csv(pd.io.common.StringIO(raw)); f.columns = ["date", "y"]; f["date"] = pd.to_datetime(f.date); f["y"] = pd.to_numeric(f.y, errors="coerce")
        y = f.set_index("date").y.reindex(dates, method="ffill").ffill().bfill().values
    except Exception as e:
        tb_src = "approximate yearly table (" + str(e)[:60] + ")"; y = np.array([TB_APPROX.get(d.year, 3.0) for d in dates])
    tb = (1 + y / 100) ** (1 / 252) - 1; hr = np.where(gtr, g_r, tb)
    START = int(np.searchsorted(dates.values, np.datetime64(T0)))
    months = {}
    for i, d in enumerate(dates): months.setdefault((d.year, d.month), []).append(i)
    def plan(k, lag=1):
        Pl = {}
        for ds in months.values():
            if len(ds) >= k and ds[k - 1] + lag < D and ds[k - 1] >= START - 30: Pl[ds[k - 1] + lag] = ds[k - 1]
        return Pl
    RX = {}; RS = {}; DXC = [0, 0]; CTR = [None]; CH = [None]; CM = [1.0]
    def fstate(f, i):
        kind, m = f
        if kind == "rand": return bool(RS[m][dates[min(i, D - 1)].year * 12 + dates[min(i, D - 1)].month])
        return bool(SPYUP[m][i] and EWUP[m][i]) if i < D else bool(SPYUP[m][-1] and EWUP[m][-1])
    BASE = dict(score="(6m+12m)/vol", uni=200, N=5, buf=1.5, filt=("both", 100), dexit=True)
    def sleeve(k, lag, cfg):
        c_ = {**BASE, **cfg}; Pl = plan(k, lag); sco = SCV[c_["score"]]; Mk = MEM[c_["uni"]]; N = c_["N"]; filt = c_["filt"]
        w = {}; eq = 1.0; curve = np.ones(D); inside = True
        for t in range(START, D):
            cash = 1 - sum(w.values()); day_r = sum(wi * Rt[t, j] for j, wi in w.items()) + cash * (hr[t] if not inside else tb[t]); eq *= 1 + day_r
            if CTR[0] is not None:
                for j, wi in w.items(): CTR[0][j] = CTR[0].get(j, 0.0) + wi * Rt[t, j]
            w = {j: wi * (1 + Rt[t, j]) / (1 + day_r) for j, wi in w.items()}
            for j in [j for j in w if lastv[j] < t]: w.pop(j)     # delisted / acquired: value moves to cash at the last price
            dx = c_["dexit"]; trig = False
            if dx and inside and w and t not in Pl:
                DXC[1] += 1
                if dx is True: trig = not fstate(filt, t)
                elif dx == "lag2": trig = not fstate(filt, t - 1)
                else: trig = bool(RX[dx[1]][t])
                if trig and CH[0] is not None and CH[0]["rng"].random() < CH[0]["exit"]: trig = False
            if trig:
                DXC[0] += 1
                for j in list(w): eq *= 1 - CM[0] * COST * w[j]; w.pop(j)
                inside = False
            if t in Pl:
                s_ = Pl[t]; inside = fstate(filt, s_ + 1 if t > s_ else s_); new = []
                if inside:
                    ok = Mk[s_] & valid[t] & ~glitch[s_] & np.isfinite(sco[s_]); cand = np.where(ok)[0]; order = cand[np.argsort(-sco[s_, cand])]
                    rank = {j: r for r, j in enumerate(order)}
                    kept = [j for j in w if rank.get(j, 1e9) < c_["buf"] * N][:N]; fresh = [j for j in order if j not in kept]
                    new = kept + fresh[: N - len(kept)]
                    if CH[0] is not None: new = kept + [j for j in new[len(kept):] if CH[0]["rng"].random() >= CH[0]["buy"]]
                tgt = {j: 1.0 / N for j in new}
                for j in set(w) | set(tgt): eq *= 1 - CM[0] * COST * abs(tgt.get(j, 0.0) - w.get(j, 0.0))
                w = tgt
            curve[t] = eq
        return curve
    def etf_curve():
        parts = []
        for k in (1, 6, 11, 16):
            Pl = plan(k, 1); state = True; eq = 1.0; cur = np.ones(D)
            for t in range(START, D):
                eq *= 1 + (spy_r[t] if state else hr[t])
                if t in Pl:
                    s_ = Pl[t]; new = fstate(("both", 100), s_ + 1 if t > s_ else s_)
                    if new != state: eq *= 1 - CM[0] * ETF_SW; state = new
                cur[t] = eq
            parts.append(cur)
        return sum(parts) / 4
    def wst(c, a, b):
        q = pd.Series(c, index=dates); q = q[(q.index >= a) & (q.index <= b) & (q.index >= dates[START - 1])]
        if len(q) < 20: return {"per_year": float("nan"), "worst_drop": float("nan")}
        return {"per_year": round(100 * ((q.iloc[-1] / q.iloc[0]) ** (252 / len(q)) - 1), 1), "worst_drop": round(100 * float((q / q.cummax() - 1).min()), 1)}
    def yearly(c):
        q = pd.Series(c[START - 1:], index=dates[START - 1:]); yr = q.resample("YE").last(); prev = np.r_[q.iloc[0], yr.values[:-1]]
        return {str(k.year): round(100 * (v / p - 1), 1) for k, v, p in zip(yr.index, yr.values, prev)}
    def sharpe(c):
        x = c[START + 1:] / c[START:-1] - 1 - tb[START + 1:]; return float(x.mean() / x.std() * np.sqrt(252)), x
    D4 = (1, 6, 11, 16) if not DRY else (1, 6); ALL18 = list(range(1, 19)) if not DRY else [1, 6]; FULL = (T0, "2100-01-01")
    avg = lambda cs: sum(cs) / len(cs)
    def curves(cfg, days=None, lag=1): return [sleeve(k, lag, cfg) for k in (days or D4)]
    def st(cs, a=FULL[0], b=FULL[1]):
        o = [wst(c, a, b) for c in cs]
        return {"per_year": round(float(np.mean([x["per_year"] for x in o])), 1), "worst_typical": round(float(np.median([x["worst_drop"] for x in o])), 1), "worst_worst": round(float(np.min([x["worst_drop"] for x in o])), 1)}
    SHS = []; RES = {"t_bill_source": tb_src, "data_through": str(dates[-1].date()), "stocks_in_data": S}; V = {}; rng_ = np.random.default_rng(77)
    etf = etf_curve(); spyc = np.cumprod(1 + np.r_[np.zeros(START), spy_r[START:]]); E = wst(etf, *FULL)
    c18 = {k: sleeve(k, 1, {}) for k in ALL18}; base_c = [c18[k] for k in D4]; B = st(base_c); SHS.append(sharpe(avg(base_c))[0])
    RES["base"] = B; RES["spy_filter"] = E; RES["spy_hold"] = wst(spyc, *FULL); print("US base", B, "SPY+filter", E, "SPY", RES["spy_hold"], "| T-bills:", tb_src, flush=True)
    RES["years"] = {"strategy": yearly(avg(base_c)), "spy_filter": yearly(etf), "spy_hold": yearly(spyc)}
    pr = []
    for a, b in (("1998-01-01", "2002-12-31"), ("2003-01-01", "2007-12-31"), ("2008-01-01", "2012-12-31"), ("2013-01-01", "2017-12-31"), ("2018-01-01", "2022-12-31"), ("2023-01-01", "2100-01-01")):
        s2_ = st(base_c, a, b); e_ = wst(etf, a, b); h_ = wst(spyc, a, b); pr.append({"period": a[:4] + "-" + (b[:4] if b < "2100" else "2026"), "strategy": s2_, "spy_filter": e_, "spy_hold": h_, "beats": bool(s2_["per_year"] > e_["per_year"])})
    RES["periods"] = pr; V["K1_beats_spy_filter_in_5_of_6_periods"] = sum(x["beats"] for x in pr) >= 5
    hv = {nm: {"strategy": st(base_c, a, b), "spy_filter": wst(etf, a, b), "spy_hold": wst(spyc, a, b)} for nm, (a, b) in {"1998-2008": ("1998-01-01", "2008-12-31"), "2009-2026": ("2009-01-01", "2100-01-01")}.items()}
    RES["halves"] = hv; V["K2_both_halves"] = all(h["strategy"]["per_year"] >= h["spy_filter"]["per_year"] + 5 and h["strategy"]["worst_worst"] >= -50 for h in hv.values())
    o18 = [wst(c18[k], *FULL) for k in ALL18]; py18 = [x["per_year"] for x in o18]; dd18 = [x["worst_drop"] for x in o18]
    RES["18_days"] = {"per_year_min": min(py18), "per_year_mean": round(float(np.mean(py18)), 1), "per_year_max": max(py18), "worst_median": float(np.median(dd18)), "worst_worst": min(dd18)}
    V["K3_all_18_days"] = min(py18) >= E["per_year"] + 4 and min(dd18) >= -55 and float(np.median(dd18)) >= -50; print("US 18 days", RES["18_days"], flush=True)
    for K in (150, 250, 300): MEM[K] = members(K)
    NB = {"top 3": {"N": 3}, "top 4": {"N": 4}, "top 6": {"N": 6}, "top 7": {"N": 7}, "150 most-traded": {"uni": 150}, "250 most-traded": {"uni": 250}, "300 most-traded": {"uni": 300},
          "keep while in top 5": {"buf": 1.0}, "keep while in top 10": {"buf": 2.0}, "filter 80 days": {"filt": ("both", 80)}, "filter 120 days": {"filt": ("both", 120)}, "filter 150 days": {"filt": ("both", 150)},
          "score (3m+6m+12m)/vol": {"score": "(3m+6m+12m)/vol"}, "score (6m+12m)/60-day vol": {"score": "(6m+12m)/60-day vol"}, "score skipping last month": {"score": "(6m+12m) skip last month/vol"}, "score 12-1 month/vol": {"score": "12-1 month/vol"}}
    nb = {}
    for k_, cfg in NB.items():
        cs = curves(cfg); nb[k_] = st(cs); SHS.append(sharpe(avg(cs))[0]); print("US NB", k_, nb[k_], flush=True)
    good = [k_ for k_, o in nb.items() if o["per_year"] >= B["per_year"] - 5 and o["worst_typical"] >= -55]
    RES["neighbours"] = nb; RES["neighbours_close"] = len(good); V["K4_neighbours"] = len(good) >= 13 and all(o["per_year"] > E["per_year"] for o in nb.values())
    CM[0] = 2.0; dc = st(curves({})); CM[0] = 3.0; tc = st(curves({})); CM[0] = 1.0
    RES["double_costs"] = dc; RES["triple_costs"] = tc; V["K5_double_costs"] = dc["per_year"] >= E["per_year"] + 5; V["S11_triple_costs"] = tc["per_year"] >= E["per_year"]
    l2 = st(curves({}, lag=2)); x2 = st(curves({"dexit": "lag2"})); RES["fills_2_days_late"] = l2; RES["exit_2_days_late"] = x2
    V["S1_fills_2_days_late"] = l2["per_year"] >= B["per_year"] - 4 and l2["worst_typical"] >= -55; V["S2_exit_2_days_late"] = x2["per_year"] >= B["per_year"] - 4 and x2["worst_typical"] >= -55
    print("US costs/delays", dc, tc, l2, x2, flush=True)
    SC0 = SCV["(6m+12m)/vol"]; fin0 = np.isfinite(SC0); pk = []
    for i in range(100 if not DRY else 3):
        rr = rng_.random(SC0.shape, dtype=np.float32); rr[~fin0] = np.nan; SCV["__rand"] = rr; cs = curves({"score": "__rand"}); pk.append(st(cs)["per_year"]); SHS.append(sharpe(avg(cs))[0])
    SCV.pop("__rand", None); rr = None
    RES["random_stock_pickers"] = {"n": len(pk), "median": round(float(np.median(pk)), 1), "p95": round(float(np.percentile(pk, 95)), 1), "best": max(pk), "beats_pct": round(100 * float(np.mean(np.array(pk) < B["per_year"])), 1)}
    V["K6_beats_random_stock_pickers"] = RES["random_stock_pickers"]["beats_pct"] >= 95; print("US random stocks", RES["random_stock_pickers"], flush=True)
    SCV["__neg"] = -SC0; rv = st(curves({"score": "__neg"})); SCV.pop("__neg", None); RES["weakest_5_instead"] = rv; V["S9_weakest_5_do_worse"] = rv["per_year"] <= E["per_year"]
    DXC[0] = DXC[1] = 0; c1 = sleeve(1, 1, {}); p_ex = DXC[0] / max(DXC[1], 1); o1 = wst(c1, *FULL); r1 = o1["per_year"] / max(abs(o1["worst_drop"]), 0.1)
    RES["daily_exits_per_year"] = round(DXC[0] / ((D - START) / 252), 2)
    px_ = []
    for i in range(100 if not DRY else 3):
        RX[i] = rng_.random(D) < p_ex; o = wst(sleeve(1, 1, {"dexit": ("rand", i)}), *FULL); px_.append(o["per_year"] / max(abs(o["worst_drop"]), 0.1))
    mkeys = sorted({d.year * 12 + d.month for d in dates}); p_in = float(np.mean([fstate(("both", 100), ds[0]) for ds in months.values() if ds[0] >= START]))
    pf = []
    for i in range(100 if not DRY else 3):
        RS[i] = {k: bool(rng_.random() < p_in) for k in mkeys}; c_ = sleeve(1, 1, {"filt": ("rand", i)}); o = wst(c_, *FULL); pf.append(o["per_year"] / max(abs(o["worst_drop"]), 0.1)); SHS.append(sharpe(c_)[0])
    RES["random_exit_days"] = {"n": len(px_), "exit_chance_per_day": round(p_ex, 4), "real_ratio": round(r1, 3), "placebo_p90": round(float(np.percentile(px_, 90)), 3), "beats_pct": round(100 * float(np.mean(np.array(px_) < r1)), 1)}
    RES["random_filter_timing"] = {"n": len(pf), "share_of_months_in": round(p_in, 3), "real_ratio": round(r1, 3), "placebo_p90": round(float(np.percentile(pf, 90)), 3), "beats_pct": round(100 * float(np.mean(np.array(pf) < r1)), 1)}
    V["S3_beats_random_exit_days"] = RES["random_exit_days"]["beats_pct"] >= 90; V["S4_beats_random_filter_timing"] = RES["random_filter_timing"]["beats_pct"] >= 90
    print("US placebos", RES["random_exit_days"], RES["random_filter_timing"], flush=True)
    ko = []
    for i in range(100 if not DRY else 3):
        keep = rng_.random(S) >= 0.2; MEM["__ko"] = MEM[200] & keep[None, :]; cs = curves({"uni": "__ko"}); ko.append(st(cs)); SHS.append(sharpe(avg(cs))[0])
    MEM.pop("__ko", None); kpy = [x["per_year"] for x in ko]; kwt = [x["worst_typical"] for x in ko]
    RES["random_20pct_stocks_deleted"] = {"n": len(ko), "per_year_p5": round(float(np.percentile(kpy, 5)), 1), "per_year_median": round(float(np.median(kpy)), 1), "share_worst_ok": round(float(np.mean(np.array(kwt) >= -55)), 3)}
    V["S5_random_stocks_deleted"] = RES["random_20pct_stocks_deleted"]["per_year_p5"] >= E["per_year"] + 5 and RES["random_20pct_stocks_deleted"]["share_worst_ok"] >= 0.9
    CTR[0] = {}; curves({}); top = sorted(CTR[0].items(), key=lambda kv: -kv[1])[:10]; CTR[0] = None
    mk_ = np.ones(S, bool); mk_[[j for j, _ in top]] = False; MEM["__no10"] = MEM[200] & mk_[None, :]; n10 = st(curves({"uni": "__no10"})); MEM.pop("__no10", None)
    RES["without_10_biggest_winners"] = {**n10, "removed": [tick[j] for j, _ in top]}; V["S6_without_10_biggest_winners"] = n10["per_year"] >= E["per_year"] + 3
    chs = []
    for i in range(50 if not DRY else 2):
        CH[0] = {"rng": np.random.default_rng(900 + i), "buy": 0.10, "exit": 0.10}; chs.append(st(curves({})))
    CH[0] = None; cpy = [x["per_year"] for x in chs]; cwt = [x["worst_typical"] for x in chs]
    RES["chaos_failed_buys_missed_exits"] = {"n": len(chs), "per_year_median": round(float(np.median(cpy)), 1), "per_year_min": min(cpy), "share_worst_ok": round(float(np.mean(np.array(cwt) >= -55)), 3)}
    V["S7_chaos_orders"] = float(np.median(cpy)) >= B["per_year"] - 3 and RES["chaos_failed_buys_missed_exits"]["share_worst_ok"] >= 0.9
    print("US chaos", RES["random_20pct_stocks_deleted"], RES["without_10_biggest_winners"], RES["chaos_failed_buys_missed_exits"], flush=True)
    CRW = {"1998 LTCM": ("1998-07-17", "1998-10-08"), "2000-02 dot-com": ("2000-03-24", "2002-10-09"), "2007-09 financial crisis": ("2007-10-09", "2009-03-09"), "2010 flash crash": ("2010-04-23", "2010-07-02"),
           "2011 debt ceiling": ("2011-04-29", "2011-10-03"), "2015-16 slide": ("2015-07-20", "2016-02-11"), "2018 Q4": ("2018-09-20", "2018-12-24"), "2020 Covid": ("2020-02-19", "2020-03-23"),
           "2022 bear market": ("2022-01-03", "2022-10-12"), "2025 tariff drop": ("2025-02-19", "2025-04-08")}
    crs = {}
    for k_, (a, b) in CRW.items():
        s2_ = st(base_c, a, b); crs[k_] = {"strategy_typical": s2_["worst_typical"], "strategy_worst": s2_["worst_worst"], "spy": wst(spyc, a, b)["worst_drop"]}
    RES["crash_windows"] = crs; ok_cr = {k: v for k, v in crs.items() if np.isfinite(v["strategy_typical"])}
    V["S8_crash_windows"] = sum(bool(c["strategy_typical"] >= c["spy"]) for c in ok_cr.values()) >= 7 and all(bool(c["strategy_typical"] >= c["spy"] - 15) for c in ok_cr.values())
    def after_tax(c, rate):
        at_, carry = 1.0, 0.0; yrs = yearly(c)
        for yv in yrs.values():
            x = yv / 100; gain = at_ * x; net = gain + carry; tax = rate * net if net > 0 else 0.0; carry = 0.0 if net > 0 else net; at_ += gain - tax
        n = (D - START) / 252; return round(100 * (at_ ** (1 / n) - 1), 1)
    n_ = (D - START) / 252; spy_m = spyc[-1] / spyc[START - 1]; spy_at = round(100 * ((1 + (spy_m - 1) * 0.85) ** (1 / n_) - 1), 1)
    RES["after_tax"] = {"strategy_24pct_each_year": after_tax(avg(base_c), 0.24), "spy_filter_24pct_each_year": after_tax(etf, 0.24), "spy_hold_15pct_at_end": spy_at}
    V["S10_after_tax_beats_spy"] = RES["after_tax"]["strategy_24pct_each_year"] >= spy_at
    l10 = st(base_c, "2016-01-01", "2100-01-01"); RES["last_10_years"] = {"strategy": l10, "spy_hold": wst(spyc, "2016-01-01", "2100-01-01"), "spy_filter": wst(etf, "2016-01-01", "2100-01-01")}
    V["S12_last_10_years_beats_spy"] = l10["per_year"] >= RES["last_10_years"]["spy_hold"]["per_year"]
    sel = dates >= pd.Timestamp(T0)
    ms_ = pd.Series(avg(base_c)[sel], index=dates[sel]).resample("ME").last().pct_change().dropna(); me_ = pd.Series(etf[sel], index=dates[sel]).resample("ME").last().pct_change().dropna()
    ex_ = (ms_ - me_).dropna(); t_ = float(ex_.mean() / ex_.std() * np.sqrt(len(ex_))) if len(ex_) > 2 else float("nan")
    RES["edge_over_spy_filter"] = {"months": int(len(ex_)), "avg_extra_per_month_pct": round(100 * float(ex_.mean()), 2), "t_stat": round(t_, 2), "months_ahead_pct": round(100 * float((ex_ > 0).mean()), 1)}
    V["K7_t_stat"] = bool(t_ >= 3.0)
    s0, x = sharpe(avg(base_c)); se, _ = sharpe(etf); T = len(x); sk = float(pd.Series(x).skew()); ku = float(pd.Series(x).kurt()) + 3; srd = s0 / np.sqrt(252); sre = se / np.sqrt(252)
    psr = ND.cdf((srd - sre) * math.sqrt(T - 1) / math.sqrt(max(1e-9, 1 - sk * srd + (ku - 1) / 4 * srd ** 2)))
    vs = float(np.var(np.array(SHS) / np.sqrt(252), ddof=1)) if len(SHS) > 2 else 0.0; g_ = 0.5772156649
    def dsr(ntr):
        sr0 = math.sqrt(vs) * ((1 - g_) * ND.inv_cdf(1 - 1 / ntr) + g_ * ND.inv_cdf(1 - 1 / (ntr * math.e)))
        return round(ND.cdf((srd - sr0) * math.sqrt(T - 1) / math.sqrt(max(1e-9, 1 - sk * srd + (ku - 1) / 4 * srd ** 2))), 3)
    RES["sharpe"] = {"strategy": round(s0, 2), "spy_filter": round(se, 2), "prob_beats_spy_filter_sharpe": round(psr, 3), "deflated_if_counting_500_india_tries": dsr(500)}
    V["K8_probabilistic_sharpe"] = psr >= 0.95
    wins = []
    for yy in range(1998 if not DRY else 2012, 2024):
        for mth in (1, 4, 7, 10):
            a_i = int(np.searchsorted(dates.values, np.datetime64(f"{yy}-{mth:02d}-01"))); b_i = min(int(np.searchsorted(dates.values, np.datetime64(f"{yy + 3}-{mth:02d}-01"))), D)
            if b_i - a_i > 600 and a_i >= START: wins.append((a_i, b_i))
    rows = [(100 * ((c[b - 1] / c[a]) ** (252 / (b - a)) - 1), 100 * ((etf[b - 1] / etf[a]) ** (252 / (b - a)) - 1)) for (a, b) in wins for c in base_c]
    sr_ = np.array([r[0] for r in rows]); er_ = np.array([r[1] for r in rows])
    RES["three_year_stretches"] = {"n": len(rows), "median_per_year": round(float(np.median(sr_)), 1), "spy_filter_median": round(float(np.median(er_)), 1), "p10_per_year": round(float(np.percentile(sr_, 10)), 1),
                                   "beats_spy_filter_pct": round(100 * float(np.mean(sr_ > er_)), 1), "lost_money_pct": round(100 * float(np.mean(sr_ < 0)), 1)}
    t3 = RES["three_year_stretches"]; V["K9_three_year_stretches"] = t3["median_per_year"] >= t3["spy_filter_median"] + 4 and t3["beats_spy_filter_pct"] >= 75 and t3["lost_money_pct"] <= 10
    V = {k: bool(v) for k, v in V.items()}; core = [k for k in V if k.startswith("K")]; sup = [k for k in V if k.startswith("S")]
    cf = sum(not V[k] for k in core); sp = sum(V[k] for k in sup)
    trust = "HIGH" if cf == 0 and sp >= 10 else "GOOD" if cf <= 1 and sp >= 8 else "LOW" if cf >= 3 else "MEDIUM"
    out = {"note": "US test of the India Rs 2-10 lakh pick (top 5 of the 200 most-traded, (6m+12m)/vol, strict filter, daily exit), same rules, point-in-time S&P 500 1998-2026 (Dec 7 2026). Research only, not financial advice.",
           "built": str(pd.Timestamp.now("UTC")), "results": RES, "checks": V, "verdict": {"core_passed": f"{len(core) - cf} of {len(core)}", "supporting_passed": f"{sp} of {len(sup)}", "trust": trust},
           "rules": "Fixed before running: see the docstring of scripts/us_top5.py (HIGH = all 9 core + >= 10 of 12 supporting; GOOD = <= 1 core fail + >= 8 supporting; LOW = >= 3 core fail; else MEDIUM)."}
    print("US CHECKS", json.dumps(V), flush=True); print("US VERDICT", out["verdict"], flush=True)
    os.makedirs(os.path.dirname(OUT) or ".", exist_ok=True); json.dump(out, open(OUT, "w"), indent=1, default=float); print("wrote", OUT, flush=True)
if __name__ == "__main__": main()
