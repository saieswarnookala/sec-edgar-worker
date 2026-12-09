# US dip bot around scheduled Fed (FOMC) announcements (Dec 9 2026, the day of the Dec 8-9 meeting). Research only, not financial advice.
# Question from Sai: on Fed announcement days, should the live bot change anything or halt? Engine copied from scripts/us_exec.py
#  (PIT S&P 500 1998-2026, 10 slots, dip = 5-day return vs SPY <= -10% and above 200-day, sell when close > 5-day average or after 5 days,
#  Clear Leader parking when SPY > 100-day else cash). Variants: pause new buys on the Fed day / day before / day after, parking to cash
#  on the Fed day, and a full halt (sell everything the day before). Dates: scheduled meetings 1998-2026 (eco3min.fr register of every FOMC
#  decision, Fed calendars for 2023-2026); unscheduled moves left out.
# Rules written BEFORE running: adopt a change only if, under BOTH fill settings (close 0.05% and next open 0.15%), it beats no-change by
#  >= 0.3 pt/yr over 1998-2026, is not worse (by > 0.2) in more than 2 of 6 periods, and its worst fall is no deeper than 1 pt. Else no change.
FOMC_TXT = """1998-02-04 hold
1998-03-31 hold
1998-05-19 hold
1998-07-01 hold
1998-08-18 hold
1998-09-29 cut
1998-11-17 cut
1998-12-22 hold
1999-02-03 hold
1999-03-30 hold
1999-05-18 hold
1999-06-30 hike
1999-08-24 hike
1999-10-05 hold
1999-11-16 hike
1999-12-21 hold
2000-02-02 hike
2000-03-21 hike
2000-05-16 hike
2000-06-28 hold
2000-08-22 hold
2000-10-03 hold
2000-11-15 hold
2000-12-19 hold
2001-01-31 cut
2001-03-20 cut
2001-05-15 cut
2001-06-27 cut
2001-08-21 cut
2001-10-02 cut
2001-11-06 cut
2001-12-11 cut
2002-01-30 hold
2002-03-19 hold
2002-05-07 hold
2002-06-26 hold
2002-08-13 hold
2002-09-24 hold
2002-11-06 cut
2002-12-10 hold
2003-01-29 hold
2003-03-18 hold
2003-05-06 hold
2003-06-25 cut
2003-08-12 hold
2003-09-16 hold
2003-10-28 hold
2003-12-09 hold
2004-01-28 hold
2004-03-16 hold
2004-05-04 hold
2004-06-30 hike
2004-08-10 hike
2004-09-21 hike
2004-11-10 hike
2004-12-14 hike
2005-02-02 hike
2005-03-22 hike
2005-05-03 hike
2005-06-30 hike
2005-08-09 hike
2005-09-20 hike
2005-11-01 hike
2005-12-13 hike
2006-01-31 hike
2006-03-28 hike
2006-05-10 hike
2006-06-29 hike
2006-08-08 hold
2006-09-20 hold
2006-10-25 hold
2006-12-12 hold
2007-01-31 hold
2007-03-21 hold
2007-05-09 hold
2007-06-28 hold
2007-08-07 hold
2007-09-18 cut
2007-10-31 cut
2007-12-11 cut
2008-01-30 cut
2008-03-18 cut
2008-04-30 cut
2008-06-25 hold
2008-08-05 hold
2008-09-16 hold
2008-10-29 cut
2008-12-16 cut
2009-01-28 hold
2009-03-18 hold
2009-04-29 hold
2009-06-24 hold
2009-08-12 hold
2009-09-23 hold
2009-11-04 hold
2009-12-16 hold
2010-01-27 hold
2010-03-16 hold
2010-04-28 hold
2010-06-23 hold
2010-08-10 hold
2010-09-21 hold
2010-11-03 hold
2010-12-14 hold
2011-01-26 hold
2011-03-15 hold
2011-04-27 hold
2011-06-22 hold
2011-08-09 hold
2011-09-21 hold
2011-11-02 hold
2011-12-13 hold
2012-01-25 hold
2012-03-13 hold
2012-04-25 hold
2012-06-20 hold
2012-08-01 hold
2012-09-13 hold
2012-10-24 hold
2012-12-12 hold
2013-01-30 hold
2013-03-20 hold
2013-05-01 hold
2013-06-19 hold
2013-07-31 hold
2013-09-18 hold
2013-10-30 hold
2013-12-18 hold
2014-01-29 hold
2014-03-19 hold
2014-04-30 hold
2014-06-18 hold
2014-07-30 hold
2014-09-17 hold
2014-10-29 hold
2014-12-17 hold
2015-01-28 hold
2015-03-18 hold
2015-04-29 hold
2015-06-17 hold
2015-07-29 hold
2015-09-17 hold
2015-10-28 hold
2015-12-16 hike
2016-01-27 hold
2016-03-16 hold
2016-04-27 hold
2016-06-15 hold
2016-07-27 hold
2016-09-21 hold
2016-11-02 hold
2016-12-14 hike
2017-02-01 hold
2017-03-15 hike
2017-05-03 hold
2017-06-14 hike
2017-07-26 hold
2017-09-20 hold
2017-11-01 hold
2017-12-13 hike
2018-01-31 hold
2018-03-21 hike
2018-05-02 hold
2018-06-13 hike
2018-08-01 hold
2018-09-26 hike
2018-11-08 hold
2018-12-19 hike
2019-01-30 hold
2019-03-20 hold
2019-05-01 hold
2019-06-19 hold
2019-07-31 cut
2019-09-18 cut
2019-10-30 cut
2019-12-11 hold
2020-01-29 hold
2020-04-29 hold
2020-06-10 hold
2020-07-29 hold
2020-09-16 hold
2020-11-05 hold
2020-12-16 hold
2021-01-27 hold
2021-03-17 hold
2021-04-28 hold
2021-06-16 hold
2021-07-28 hold
2021-09-22 hold
2021-11-03 hold
2021-12-15 hold
2022-01-26 hold
2022-03-16 hike
2022-05-04 hike
2022-06-15 hike
2022-07-27 hike
2022-09-21 hike
2022-11-02 hike
2022-12-14 hike
2023-02-01 hike
2023-03-22 hike
2023-05-03 hike
2023-06-14 hold
2023-07-26 hike
2023-09-20 hold
2023-11-01 hold
2023-12-13 hold
2024-01-31 hold
2024-03-20 hold
2024-05-01 hold
2024-06-12 hold
2024-07-31 hold
2024-09-18 cut
2024-11-07 cut
2024-12-18 cut
2025-01-29 hold
2025-03-19 hold
2025-05-07 hold
2025-06-18 hold
2025-07-30 hold
2025-09-17 cut
2025-10-29 cut
2025-12-10 cut
2026-01-28 hold
2026-03-18 hold
2026-04-29 hold
2026-06-17 hold
2026-07-29 hold
2026-09-16 hike
2026-10-28 hold"""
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
    # ---- FOMC scheduled announcement days 1998-2026 (unscheduled moves excluded: the bot cannot plan for them)
    FD = {}
    for line in FOMC_TXT.strip().split("\n"):
        d_, k_ = line.split(); FD[pd.Timestamp(d_)] = k_
    ix = {}
    for d_, k_ in FD.items():
        i = int(np.searchsorted(dates.values, np.datetime64(d_)))
        if i < D and dates[i] == d_: ix[i] = k_
    F0 = np.zeros(D, bool); Fm1 = np.zeros(D, bool); Fp1 = np.zeros(D, bool); HIKE = np.zeros(D, bool)
    for i, k_ in ix.items():
        F0[i] = True; Fm1[i - 1] = True
        if i + 1 < D: Fp1[i + 1] = True
        if k_ == "hike": HIKE[i] = True
    def typ(t): return "FOMC day" if F0[t] else "day before" if Fm1[t] else "day after" if Fp1[t] else "other days"
    VAR = {
        "B0 no change": {},
        "F1 no new buys on Fed day": {"nobuy": F0},
        "F2 no new buys day before + Fed day": {"nobuy": F0 | Fm1},
        "F3 no new buys Fed day + day after": {"nobuy": F0 | Fp1},
        "P1 parking to cash on Fed day (dips kept)": {"park0": F0},
        "H1 halt: sell all day before, cash on Fed day, buy again from Fed-day close": {"flat": Fm1, "nobuy": Fm1, "park0": F0},
        "H2 halt 2 days: sell all day before, cash Fed day + day after": {"flat": Fm1, "nobuy": Fm1 | F0, "park0": F0 | Fp1},
    }
    RESX = {}; DIAG = {}
    for fill, entry, cst in (("good fills (close, 0.05%)", "close", 0.0005), ("realistic fills (next open, 0.15%)", "open", 0.0015)):
        for vn, v in VAR.items():
            pk = np.where(v["park0"], 0.0, PK) if "park0" in v else PK
            lg = []; dd_ = np.full(D, np.nan)
            s_ = sim(pk, smart=True, mx=5, entry=entry, cost=cst, nobuy=v.get("nobuy"), flat=v.get("flat"), log=lg, dipday=dd_); s_.pop("_inv", None)
            RESX[f"{vn} | {fill}"] = s_; print("FOMC", vn, fill, json.dumps(s_), flush=True)
            if vn == "B0 no change":
                g = {}
                for t0, r_ in lg:
                    for key in (typ(t0), typ(t0) + (" (hike meetings)" if HIKE[t0] or (t0 + 1 < D and HIKE[t0 + 1]) or (t0 > 0 and HIKE[t0 - 1]) else "")):
                        g.setdefault(key, []).append(r_)
                tg = {k: {"trades": len(x), "avg_trade_pct": round(100 * float(np.mean(x)), 2), "win_rate": round(100 * float((np.array(x) > 0).mean()), 1)} for k, x in g.items() if x}
                rng = np.arange(START, D); sp_ = spyr
                held = {}
                for nm, msk in (("FOMC day", F0), ("day before", Fm1), ("day after", Fp1), ("other days", ~(F0 | Fm1 | Fp1)), ("FOMC day, hikes only", HIKE)):
                    m_ = msk[rng] & ~np.isnan(dd_[rng])
                    held[nm] = {"days": int(m_.sum()), "held_dips_avg_day_pct": round(100 * float(np.nanmean(dd_[rng][m_])), 3) if m_.any() else None,
                                "spy_same_days_pct": round(100 * float(np.mean(sp_[rng][m_])), 3) if m_.any() else None}
                DIAG[fill] = {"trades_by_signal_day": tg, "held_dip_positions_by_day": held}
    rng = np.arange(START, D); spd = {}
    for nm, msk in (("FOMC day", F0), ("day before", Fm1), ("day after", Fp1), ("other days", ~(F0 | Fm1 | Fp1)), ("FOMC day, hikes", HIKE)):
        for a, b in (("1998", "2026"), ("1998", "2015"), ("2016", "2026")):
            m_ = msk[rng] & (dates[rng].year >= int(a)) & (dates[rng].year <= int(b))
            x = spyr[rng][m_]
            spd[f"{nm} {a}-{b}"] = {"days": int(m_.sum()), "spy_avg_pct": round(100 * float(x.mean()), 3), "spy_abs_move_pct": round(100 * float(np.abs(x).mean()), 3), "spy_up_pct": round(100 * float((x > 0).mean()), 1)}
    base = {f: RESX[f"B0 no change | {f}"] for f in ("good fills (close, 0.05%)", "realistic fills (next open, 0.15%)")}
    verdict = {}
    for vn in VAR:
        if vn.startswith("B0"): continue
        ok = True; why = []
        for f, b in base.items():
            x = RESX[f"{vn} | {f}"]; dc = x["cagr"] - b["cagr"]; worse = sum(1 for p in b["per"] if x["per"][p] < b["per"][p] - 0.2)
            why.append(f"{f}: {dc:+.1f} pt/yr, worse in {worse} of 6 periods, worst fall {x['dd']} vs {b['dd']}")
            ok &= dc >= 0.3 and worse <= 2 and x["dd"] >= b["dd"] - 1.0
        verdict[vn] = {"adopt": bool(ok), "why": why}
    OUT = {"SPY": OUT["SPY"], "fomc_days_found": int(F0.sum()), "hike_days": int(HIKE.sum()), "results": RESX, "diagnostics": DIAG, "spy_by_day": spd, "verdict": verdict,
           "note": "Dip bot around scheduled Fed (FOMC) announcements, 1998-2026 (Dec 9 2026). Research only, not financial advice.",
           "rules": "Written before running: adopt a change only if, under BOTH fill settings, it beats no-change by >= 0.3 pt/yr over 1998-2026, is not worse (by > 0.2) in more than 2 of 6 periods, and its worst fall is no deeper than 1 pt. Otherwise keep the bot as is."}
    os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/us_fomc.json", "w"), indent=1, default=float)
try:
    main()
except Exception:
    os.makedirs("data", exist_ok=True); json.dump({"error": traceback.format_exc()}, open("data/us_fomc.json", "w")); print(traceback.format_exc()); sys.exit(1)
