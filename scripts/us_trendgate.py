# US dip bot: should dip buys also need SPY in an uptrend, and which average should the STOCK's own trend use? (Dec 10 2026)
# Question from Sai. Today: a dip stock must be above its own 200-day average; SPY's 100-day average only decides parking.
# Engine = scripts/us_fomc.py / us_exec.py (PIT S&P 500 1998-2026, 10 slots, dip = 5-day return vs SPY <= -10%, sell when close > 5-day
#  average or after 5 days, Clear Leader parking when SPY > 100-day else cash). Variants: + SPY above its 100-day or 200-day at the buy;
#  stock above its own 50/100/150-day instead of 200; above both 100 and 200; no trend check. Research only, not financial advice.
# Rules written BEFORE running: adopt a change only if, under BOTH fill settings (close 0.05% and next open 0.15%), it beats today's rule by
#  >= 0.3 pt/yr over 1998-2026, is not worse (by > 0.2) in more than 2 of 6 periods, and its worst fall is no deeper than 1 pt. Else no change.
# Dec 9 2026 overnight (Sai asked for research + own tests; research branch only, no bot changes).
# US EXECUTION SENSITIVITY (usexec): how much does fill quality decide the dip edge? Same engine, today's parking (Clear Leader when
#  SPY > 100-day else cash) and dips-only (T-bills), entry at the signal-day close vs the next open, cost 0.05/0.10/0.15/0.25% per side.
#  Diagnostic for the live bot's execution plan (limit orders / closing auction); no adopt rule.
# (copied from) US PARKING DECOMPOSITION: the dip bot's idle money (~80% of the time) sits in the Clear Leader ETF when SPY > 100-day average. Which
#  parking assets earned the long-run return (like gold in India)? Diagnostic, no adopt rule: flag CONCENTRATION if one asset earned > 50%
#  of the parking leg's total log return over 1998-2026. Also compares simpler parking: SPY with the same trend gate, T-bills/cash only,
#  and Clear Leader without the SPY gate.
# (engine notes below are from the adaptive-dip test this file was copied from)
# Engine = scripts/dip_slots.py (PIT S&P 500 1998-2026, Clear Leader parking when SPY > 100-day else cash, 10 slots, sell at a close
#  above the 5-day average or after 5 days; 'realistic' = next-open fills + 0.15% per side). Evidence: the bot uses ~1.8 of 10 slots,
#  so idle money matters (research notes); NBER 2026 'Asymmetric Reversals': the stock-specific part of a drop reverses, the market part not.
# Variants: B0 today (5-day return vs SPY <= -10%); A1 -8% when fewer than 3 slots are in use; A2 -9% when fewer than 3; A3 -8% only when
#  no slot is in use; A4 -8% always (reference); R1 beta-adjusted 5-day drop (60-day beta) <= -10%; R2 R1 AND B0.
# Rules fixed BEFORE running: a variant is worth a paper test only if, REALISTIC, per year >= B0 + 0.5, better than B0 in at least 5 of the
#  6 sub-periods, worst fall no more than 2 points deeper, and win rate no more than 3 points lower. Research only.
# Clear Leader monthly positions come from scripts/clear_leader_long.py (same rules); daily returns of the held ETF (or its stand-in) are used day by day.
import os, json, urllib.request, urllib.parse, time, traceback, sys
import pandas as pd, numpy as np
def ydaily(sym):
    for a in range(4):
        try:
            u = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?period1=0&period2={int(time.time())}&interval=1d&events=div%2Csplit"
            j = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=60))["chart"]["result"][0]
            q = j["indicators"]; adj = (q.get("adjclose") or [{}])[0].get("adjclose") or q["quote"][0]["close"]
            s = pd.Series({pd.Timestamp(time.strftime("%Y-%m-%d", time.gmtime(t))): v for t, v in zip(j["timestamp"], adj) if v and v > 0})
            return s[~s.index.duplicated()].sort_index()
        except Exception as e: err = e; time.sleep(3 * (a + 1))
    print("daily fail", sym, err); return pd.Series(dtype=float)
def fetch(url, dest):
    import time
    for i in range(6):
        try:
            urllib.request.urlretrieve(url, dest); return
        except Exception as e:
            print("download retry", i + 1, url, e, flush=True); time.sleep(20 * (i + 1))
    raise RuntimeError("download failed: " + url)
def main():
    g = {"__name__": "cl"}; exec(open("scripts/clear_leader_long.py").read(), g)
    ASSETS = g["ASSETS"]; CLROWS = {k: g["run"](crash=c)[0] for k, c in [("cl", False), ("cl_crash", True)]}
    DAILY = {}
    for etf, alts in ASSETS.items():
        for s in [etf] + alts:
            DAILY[s] = ydaily(s); time.sleep(0.4)
    def asset_ret(etf, day_index):
        out = pd.Series(np.nan, index=day_index)
        for s in [etf] + ASSETS[etf]:  # ETF first, stand-ins fill gaps before launch
            d = DAILY.get(s)
            if d is None or d.empty: continue
            r = d.pct_change().reindex(day_index)
            out = out.fillna(r)
        return out
    # ---- stock data
    REL = "https://github.com/Johnbrick123/sp500-data/releases/download/snapshot-2026-11/"
    for f in ["prices.parquet", "membership_intervals.parquet"]:
        if not os.path.exists("/tmp/" + f): fetch(REL + f, "/tmp/" + f)
    px = pd.read_parquet("/tmp/prices.parquet", columns=["date", "ticker", "open", "close", "adj_close"])
    px["date"] = pd.to_datetime(px.date); px = px[px.date >= "1997-01-01"]
    mem = pd.read_parquet("/tmp/membership_intervals.parquet"); mem["start"] = pd.to_datetime(mem.start); mem["end"] = pd.to_datetime(mem.end)
    px = px[px.ticker.isin(set(mem.ticker) | {"SPY"})]; px["aopen"] = px.open * px.adj_close / px.close
    dates = pd.DatetimeIndex(sorted(px[px.ticker == "SPY"].date.unique())); ALLT = sorted(px.ticker.unique())
    P = lambda v: px.pivot_table(index="date", columns="ticker", values=v, dropna=False).reindex(index=dates, columns=ALLT)
    C, O = P("adj_close"), P("aopen"); del px
    valid = C.notna(); Cf = C.ffill(); tick = [t for t in ALLT if t != "SPY"]
    M = pd.DataFrame(False, index=dates, columns=tick)
    for _, m in mem.iterrows():
        if m.ticker in M.columns:
            e = m.end if pd.notna(m.end) else pd.Timestamp("2100-01-01")
            M.loc[(M.index >= m.start) & (M.index < e), m.ticker] = True
    M &= valid[tick] & valid[tick].shift(-1, fill_value=False)
    spy = Cf["SPY"]; spyr = spy.pct_change().fillna(0).values
    trend = (spy > spy.rolling(210).mean()).shift(1, fill_value=False).values
    # ---- Clear Leader daily parking returns
    mon = dates.strftime("%Y-%m"); PARK = {"spy_always": spyr, "spy_trend": np.where(trend, spyr, 0.0), "cash": np.zeros(len(dates))}
    RET = {e: asset_ret(e, dates) for e in ASSETS}
    CLINFO = {}
    for key, rows in CLROWS.items():
        posm = {r["m"]: r["pos"] for r in rows}; mret = {r["m"]: r["r"] for r in rows}
        arr = np.zeros(len(dates)); fb = 0
        for m in sorted(set(mon)):
            idx = np.where(mon == m)[0]
            if m not in posm: arr[idx] = spyr[idx]; continue
            d = RET[posm[m]].values[idx]
            if np.isnan(d).any():
                arr[idx] = (1 + mret[m]) ** (1 / len(idx)) - 1; fb += 1
            else: arr[idx] = d
        PARK[key] = arr; CLINFO[key] = {"months_monthly_fallback": fb, "months_held": {k: int(v) for k, v in pd.Series(list(posm.values())).value_counts().items()}}
    above = Cf[tick] > Cf[tick].rolling(200).mean()
    Rt = Cf[tick].pct_change().fillna(0).values; OC = (Cf[tick] / O[tick] - 1).fillna(0).values
    over5 = (Cf[tick] > Cf[tick].rolling(5).mean()).values
    rl = Cf[tick].pct_change(5).sub(spy.pct_change(5), axis=0)
    S = ((rl <= -0.10) & above & M).values; R = (-rl).values
    S10 = S; Rl = rl
    S9 = ((rl <= -0.09) & above & M).values; S8 = ((rl <= -0.08) & above & M).values
    sr_ = spy.pct_change(); dr_ = Cf[tick].pct_change()
    beta = (dr_.rolling(60, min_periods=40).cov(sr_).div(sr_.rolling(60, min_periods=40).var(), axis=0)).shift(1).clip(-1, 4).fillna(1.0)
    res5 = Cf[tick].pct_change(5) - beta.mul(spy.pct_change(5), axis=0)
    SR1 = ((res5 <= -0.10) & above & M).values; SR2 = SR1 & S10; RR = (-res5).values
    D = len(dates); START = int(np.searchsorted(dates.values, np.datetime64("1998-01-01")))
    def sim(park, hold=3, cost=0.0005, entry="close", smart=False, mx=5, trade=True, slots=10, sig=None, rank=None, nobuy=None, flat=None, log=None, dipday=None):
        sig = sig or (lambda t, npos: S10[t]); rank = R if rank is None else rank
        eq = 1.0; curve = np.ones(D); pos = []; tr = []; inv = []
        for t in range(START, D):
            used = sum(p[2] for p in pos); day = 0.0
            for p in pos:
                gg = OC[t, p[0]] if (entry == "open" and p[1] == 0) else Rt[t, p[0]]
                p[3] *= 1 + gg; day += p[2] * gg
            if dipday is not None and used > 0: dipday[t] = day / used
            day += max(0.0, 1 - used) * park[t]; inv.append(used); eq *= 1 + day
            keep = []
            for p in pos:
                gg = OC[t, p[0]] if (entry == "open" and p[1] == 0) else Rt[t, p[0]]
                p[1] += 1; p[2] *= (1 + gg) / (1 + day)
                if p[1] >= (mx if smart else hold) or (smart and over5[t, p[0]]) or (flat is not None and flat[t]):
                    eq *= 1 - cost * p[2]; tr.append(p[3] - 1 - 2 * cost)
                    if log is not None: log.append((p[4], p[3] - 1 - 2 * cost))
                else: keep.append(p)
            pos = keep; used = sum(p[2] for p in pos)
            if trade and not (nobuy is not None and nobuy[t]):
                held = {p[0] for p in pos}
                new = [c for c in sorted(np.where(sig(t, len(pos)))[0], key=lambda c: -np.nan_to_num(rank[t, c])) if c not in held][: max(0, slots - len(pos))]
                if new:
                    w = min(1.0 / slots, max(0.0, 1 - used) / len(new))
                    for c in new: pos.append([c, 0, w, 1.0, t]); eq *= 1 - cost * w
            curve[t] = eq
        c = pd.Series(curve[START:], index=dates[START:]); p = c.pct_change().fillna(0); yrs = len(p) / 252
        per = {}
        for a, b in [("1998", "2002"), ("2003", "2007"), ("2008", "2009"), ("2010", "2015"), ("2016", "2020"), ("2021", "2026")]:
            q = p[(p.index >= a) & (p.index <= b + "-12-31")]; per[a + "-" + b] = round(100 * ((1 + q).prod() ** (252 / max(len(q), 1)) - 1), 1)
        o = {"cagr": round(100 * (c.iloc[-1] ** (1 / yrs) - 1), 1), "dd": round(100 * (c / c.cummax() - 1).min(), 1), "per": per, "invested_pct": round(100 * float(np.mean(inv)), 1), "trades_per_year": round(len(tr) / yrs, 1), "_inv": inv}
        if tr: o["win_rate"] = round(100 * float((np.array(tr) > 0).mean()), 1); o["avg_trade_pct"] = round(100 * float(np.mean(tr)), 2)
        return o
    sc = spy.iloc[START:] / spy.iloc[START]
    OUT = {"SPY": {"cagr": round(100 * (sc.iloc[-1] ** (252 / len(sc)) - 1), 1), "dd": round(100 * (sc / sc.cummax() - 1).min(), 1)}, "clear_leader_info": CLINFO, "results": {},
           "note": "Dip bot: adaptive dip size when slots are idle, and beta-adjusted dips (Dec 9 2026 overnight). Research only, not financial advice.",
           "rules": "worth a paper test only if realistic per year >= B0 + 0.5, better in >= 5 of 6 sub-periods, worst fall within 2 pts, win rate within 3 pts."}
    sma = lambda n: (spy > spy.rolling(n).mean()).shift(1, fill_value=False).values
    PK = np.where(sma(100), PARK["cl"], 0.0)
    spy_now = lambda n: (spy > spy.rolling(n).mean()).values   # same-day check, like the 3:47 decision
    base_dip = (rl <= -0.10) & M
    stock_above = lambda n: Cf[tick] > Cf[tick].rolling(n).mean()
    VAR = {
        "B0 today: stock above its own 200-day": S10,
        "G1 + SPY above its 100-day (no dip buys when SPY is weak)": S10 & spy_now(100)[:, None],
        "G2 + SPY above its 200-day": S10 & spy_now(200)[:, None],
        "T100 stock above its own 100-day (instead of 200)": (base_dip & stock_above(100)).values,
        "T150 stock above its own 150-day": (base_dip & stock_above(150)).values,
        "T50 stock above its own 50-day": (base_dip & stock_above(50)).values,
        "T100+200 stock above both its 100-day and 200-day": (base_dip & stock_above(100) & above).values,
        "N0 no trend check at all": base_dip.values,
    }
    SPY100 = spy_now(100)
    RESX = {}; DIAG = {}
    for fill, entry, cst in (("good fills (close, 0.05%)", "close", 0.0005), ("realistic fills (next open, 0.15%)", "open", 0.0015)):
        for vn, Sv in VAR.items():
            lg = []
            s_ = sim(PK, smart=True, mx=5, entry=entry, cost=cst, sig=(lambda t, npos, Sv=Sv: Sv[t]), log=lg); s_.pop("_inv", None)
            RESX[f"{vn} | {fill}"] = s_; print("TG", vn, fill, json.dumps(s_), flush=True)
            if vn.startswith("B0"):
                g = {}
                for t0, r_ in lg:
                    g.setdefault("SPY above its 100-day" if SPY100[t0] else "SPY below its 100-day", []).append(r_)
                DIAG[fill] = {k: {"trades": len(x), "avg_trade_pct": round(100 * float(np.mean(x)), 2), "win_rate": round(100 * float((np.array(x) > 0).mean()), 1)} for k, x in g.items()}
    rng = np.arange(START, D)
    share_weak = round(100 * float((~SPY100[rng]).mean()), 1)
    base = {f: RESX[f"B0 today: stock above its own 200-day | {f}"] for f in ("good fills (close, 0.05%)", "realistic fills (next open, 0.15%)")}
    verdict = {}
    for vn in VAR:
        if vn.startswith("B0"): continue
        ok = True; why = []
        for f, b in base.items():
            x = RESX[f"{vn} | {f}"]; dc = x["cagr"] - b["cagr"]; worse = sum(1 for p in b["per"] if x["per"][p] < b["per"][p] - 0.2)
            why.append(f"{f}: {dc:+.1f} pt/yr, worse in {worse} of 6 periods, worst fall {x['dd']} vs {b['dd']}")
            ok &= dc >= 0.3 and worse <= 2 and x["dd"] >= b["dd"] - 1.0
        verdict[vn] = {"adopt": bool(ok), "why": why}
    OUT = {"SPY": OUT["SPY"], "results": RESX, "trades_by_spy_trend": DIAG, "pct_days_spy_below_100d": share_weak, "verdict": verdict,
           "note": "Dip bot: SPY trend gate and the stock's own trend average (Dec 10 2026). Research only, not financial advice.",
           "rules": "Written before running: adopt a change only if, under BOTH fill settings, it beats today's rule by >= 0.3 pt/yr over 1998-2026, is not worse (by > 0.2) in more than 2 of 6 periods, and its worst fall is no deeper than 1 pt. Else keep today's rule."}
    os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/us_trendgate.json", "w"), indent=1, default=float)
try:
    main()
except Exception:
    os.makedirs("data", exist_ok=True); json.dump({"error": traceback.format_exc()}, open("data/us_trendgate.json", "w")); print(traceback.format_exc()); sys.exit(1)
