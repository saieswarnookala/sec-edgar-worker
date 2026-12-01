# Research (Nov 30 2026): S&P 500 index changes. Survivorship-free daily data (adjusted closes, 1999-2026).
#  A) Deletion rebound: buy names removed from the S&P 500 that still trade the day after removal; hold 20/60/120/250 days.
#  B) Addition fade: do new members lag SPY after joining?
#  C) Portfolio sim of the best A version + luck checks + mix with the dip bot.
# Membership 'end' = first day out of the index; 'start' = first day in (effective dates; announcement ~5 trading days earlier).
# Run: python scripts/research_index_changes.py [DRY=1 for a quick subset]. Needs /tmp/spd/{prices,membership_intervals}.parquet.
import os, json, numpy as np, pandas as pd
DRY = os.environ.get("DRY") == "1"
SPD = os.environ.get("SPD", "/tmp/spd")
OUT = "data/research_index_changes.json"
rng = np.random.default_rng(7)
H = [20, 60, 120, 250]

mem = pd.read_parquet(f"{SPD}/membership_intervals.parquet")
mem["start"] = pd.to_datetime(mem.start); mem["end"] = pd.to_datetime(mem.end)
px = pd.read_parquet(f"{SPD}/prices.parquet", columns=["date", "ticker", "close", "adj_close"])
px["date"] = pd.to_datetime(px.date); px = px[px.date >= "1998-01-01"]
A = px.pivot_table(index="date", columns="ticker", values="adj_close", aggfunc="last").sort_index()
RAW = px.pivot_table(index="date", columns="ticker", values="close", aggfunc="last").reindex(A.index)
cnt = A.notna().sum(axis=1); A = A[cnt >= 300]; RAW = RAW.reindex(A.index)      # trading days only
days = A.index; spy = A["SPY"]
X = pd.read_csv("data/dip_downstream.csv.gz", index_col=0, parse_dates=True)
tb = X.tbill.reindex(days).fillna(0); dip = X.full
print("days", days[0].date(), days[-1].date(), len(days), "| tickers", A.shape[1], flush=True)

RR = A.pct_change(fill_method=None)
JUMP = RR.abs().values > 0.75          # data glitches (bad adjustments, ticker re-use): one-day moves beyond +/-75%
def bad(tk, e, h=250):
    j = A.columns.get_loc(tk); return bool(JUMP[e + 1:min(e + h + 1, len(days)), j].any())
DROPPED = {"deletions": 0, "additions": 0}

def di(t):   # first trading day index >= t
    return int(days.searchsorted(t))

def fwd(tk, e, h):
    """return from close of day e to close of day e+h (or the last available close if the series ends first); excess vs SPY over the same span"""
    s = A[tk].values; i1 = min(e + h, len(days) - 1)
    if np.isnan(s[e]): return None
    seg = s[e:i1 + 1]; ok = np.where(~np.isnan(seg))[0]; j = e + ok[-1]
    r = s[j] / s[e] - 1; rs = spy.values[j] / spy.values[e] - 1
    return r, r - rs, (j - e) < h      # ended early (delisted / acquired)

# ---------------- events
dele = mem[mem.end.notna() & (mem.end >= "1999-01-05") & (mem.end <= days[-1])].copy()
adds = mem[(mem.start >= "1999-01-05") & (mem.start <= days[-1])].copy()
if DRY: dele = dele.sample(60, random_state=1); adds = adds.sample(60, random_state=1)
OUTD = {"note": "S&P 500 index-change research, survivorship-free adjusted closes 1999-2026. Effective dates only (announcements come ~5 trading days earlier). "
        "Deletions: only names still trading the day after removal (knowable then). Excess = stock return minus SPY over the same days. Not financial advice.",
        "period": [str(days[0].date()), str(days[-1].date())], "dry": DRY}

def deletion_events(lag):
    ev = []
    for r in dele.itertuples():
        tk = r.ticker
        if tk not in A: continue
        i = di(r.end)                                  # first day out of the index
        if i + 1 >= len(days): continue
        if np.isnan(A[tk].values[min(i + 1, len(days) - 1)]): continue     # not trading the day after removal (acquired / delisted)
        e = i + lag
        if e >= len(days) or np.isnan(A[tk].values[e]): continue
        if bad(tk, e):
            if lag == 1: DROPPED["deletions"] += 1
            continue
        ev.append({"tk": tk, "end": str(days[i].date()), "e": e, "px": float(RAW[tk].values[e]) if not np.isnan(RAW[tk].values[e]) else None,
                   "pre20": float(A[tk].values[e] / A[tk].values[max(0, e - 20)] - 1 - (spy.values[e] / spy.values[max(0, e - 20)] - 1)) if not np.isnan(A[tk].values[max(0, e - 20)]) else None})
    return ev

def study(ev, label):
    out = {}
    for h in H:
        rows = [(x, fwd(x["tk"], x["e"], h)) for x in ev]
        rows = [(x, f) for x, f in rows if f is not None]
        def summ(sel):
            if not sel: return None
            ex = np.array([f[1] for _, f in sel]); raw = np.array([f[0] for _, f in sel])
            return {"n": len(sel), "avg_excess_pct": round(ex.mean() * 100, 2), "median_excess_pct": round(float(np.median(ex)) * 100, 2),
                    "hit_rate_pct": round((ex > 0).mean() * 100, 1), "avg_return_pct": round(raw.mean() * 100, 2), "ended_early": int(sum(f[2] for _, f in sel))}
        out[f"{h}d"] = {"all": summ(rows),
                        "price >= $5": summ([(x, f) for x, f in rows if (x["px"] or 0) >= 5]),
                        "1999-2012": summ([(x, f) for x, f in rows if x["end"] < "2013"]),
                        "2013-2026": summ([(x, f) for x, f in rows if x["end"] >= "2013"]),
                        "fell 10%+ vs SPY in the 20 days before": summ([(x, f) for x, f in rows if (x["pre20"] or 0) <= -0.10])}
        print(label, h, json.dumps(out[f"{h}d"]["all"]), "| 99-12", json.dumps(out[f"{h}d"]["1999-2012"]), "| 13-26", json.dumps(out[f"{h}d"]["2013-2026"]), flush=True)
    return out

ev0, ev1 = deletion_events(0), deletion_events(1)
OUTD["A deletions: buy at close of first day out"] = study(ev0, "del lag0")
OUTD["A deletions: buy at close of the day after (main)"] = study(ev1, "del lag1")
OUTD["sample"] = {"removals in period": int(len(dele)), "still trading the day after removal (used)": len(ev1), "dropped for data glitches (a +/-75% one-day move within 250 days)": DROPPED["deletions"]}

# ---------------- B) additions
def addition_events():
    ev = []
    for r in adds.itertuples():
        tk = r.ticker
        if tk not in A: continue
        i = di(r.start)
        if i >= len(days) or np.isnan(A[tk].values[i]): continue
        if bad(tk, i): DROPPED["additions"] += 1; continue
        pre = A[tk].values[i - 1] / A[tk].values[max(0, i - 6)] - 1 - (spy.values[i - 1] / spy.values[max(0, i - 6)] - 1) if i > 6 and not np.isnan(A[tk].values[max(0, i - 6)]) else None
        ev.append({"tk": tk, "end": str(days[i].date()), "e": i, "px": float(RAW[tk].values[i]) if not np.isnan(RAW[tk].values[i]) else None, "pre20": None, "pre5": pre})
    return ev
eva = addition_events(); OUTD["sample"]["additions used"] = len(eva); OUTD["sample"]["additions dropped for data glitches"] = DROPPED["additions"]
OUTD["B additions: from the close of the first day in"] = study(eva, "add")
p5 = [x["pre5"] for x in eva if x["pre5"] is not None and np.isfinite(x["pre5"])]
OUTD["B additions: run-up in the 5 days before joining (look-ahead: needs the announcement)"] = {"n": len(p5), "avg_excess_pct": round(float(np.mean(p5)) * 100, 2), "median_excess_pct": round(float(np.median(p5)) * 100, 2)}
print("add pre5", OUTD["B additions: run-up in the 5 days before joining (look-ahead: needs the announcement)"], flush=True)

# ---------------- C) portfolio sim
R = A.pct_change(fill_method=None).values; spyr = spy.pct_change().fillna(0).values; tbv = tb.values

def sim(entries, hold, slots, cost=0.001):
    """entries: list of (day_index, ticker). Equal slot = equity/slots at entry; exit after `hold` days or when the series ends; cash in T-bills."""
    col = {t: j for j, t in enumerate(A.columns)}
    by_day = {}
    for e, tk in entries: by_day.setdefault(e, []).append(tk)
    eq = np.ones(len(days)); cash = 1.0; pos = []; inv = [0.0] * len(days)   # [ticker col, value, exit day]
    first = min(by_day) if by_day else 0
    for d in range(first, len(days)):
        if d > first:
            cash *= 1 + tbv[d]
            for p in pos:
                r = R[d, p[0]]
                if not np.isnan(r): p[1] *= 1 + r
        keep = []
        for p in pos:
            ended = np.isnan(A.values[d, p[0]]) or (d + 1 < len(days) and np.isnan(A.values[d + 1:d + 6, p[0]]).all())
            if d >= p[2] or ended: cash += p[1] * (1 - cost)
            else: keep.append(p)
        pos = keep
        tot = cash + sum(p[1] for p in pos)
        for tk in by_day.get(d, []):
            if len(pos) >= slots or tk not in col: continue
            amt = min(tot / slots, cash)
            if amt <= 0: continue
            cash -= amt; pos.append([col[tk], amt * (1 - cost), d + hold])
        eq[d] = cash + sum(p[1] for p in pos); inv[d] = 1 - cash / eq[d] if eq[d] > 0 else 0
    s = pd.Series(eq, index=days).loc[days[first]:]
    out = s.pct_change().fillna(0); out.attrs["invested"] = float(np.mean(inv[first:])) if inv else None
    return out

def stats(r):
    n = (1 + r).cumprod(); y = (r.index[-1] - r.index[0]).days / 365.25
    o = {"cagr_pct": round((n.iloc[-1] ** (1 / y) - 1) * 100, 1), "worst_drop_pct": round(float((n / n.cummax() - 1).min()) * 100, 1),
         "sharpe": round(float((r - tb.reindex(r.index).fillna(0)).mean() / r.std() * np.sqrt(252)), 2) if r.std() > 0 else None}
    for a, b in (("1999", "2012"), ("2013", "2026")):
        s = r.loc[a:b]
        if len(s) > 100: m = (1 + s).cumprod(); yy = (s.index[-1] - s.index[0]).days / 365.25; o[f"{a}-{b}"] = round((m.iloc[-1] ** (1 / yy) - 1) * 100, 1)
    return o

spy_r = pd.Series(spyr, index=days)
C = {"SPY": stats(spy_r.loc["1999-02-01":])}
best = {}
for hold in (60, 120, 250):
    for slots in (5, 10, 20):
        r = sim([(x["e"], x["tk"]) for x in ev1], hold, slots)
        st = stats(r.loc["1999-02-01":]); st["avg_invested_pct"] = round(100 * r.attrs["invested"], 1); C[f"deletions, hold {hold}d, {slots} slots"] = st; best[(hold, slots)] = r
        print("sim", hold, slots, json.dumps(st), flush=True)
OUTD["C portfolio sims"] = C
# pick the best by Sharpe for the deeper checks
(bh, bs) = max(best, key=lambda k: C[f"deletions, hold {k[0]}d, {k[1]} slots"]["sharpe"] or -9)
main = best[(bh, bs)].loc["1999-02-01":]
D = {"chosen": f"hold {bh}d, {bs} slots", "result": stats(main),
     "2x costs": stats(sim([(x["e"], x["tk"]) for x in ev1], bh, bs, cost=0.002).loc["1999-02-01":])}
yrs = {}
for y in sorted(set(main.index.year)):
    a, b = main[main.index.year == y], spy_r.loc["1999-02-01":][spy_r.loc["1999-02-01":].index.year == y]
    yrs[str(y)] = {"strategy_pct": round(((1 + a).prod() - 1) * 100, 1), "spy_pct": round(((1 + b).prod() - 1) * 100, 1)}
D["years"] = yrs
D["years beating SPY"] = sum(1 for v in yrs.values() if v["strategy_pct"] > v["spy_pct"])
D["years"] = yrs
# luck 1: random current S&P members bought on the same entry days (same count, hold, slots)
members_on = {}
def members(d):
    if d not in members_on:
        t = days[d]; m = mem[(mem.start <= t) & (mem.end.isna() | (mem.end > t))].ticker
        members_on[d] = [x for x in m if x in A and not np.isnan(A[x].values[d])]
    return members_on[d]
NL = 10 if DRY else 60
L1 = []
for k in range(NL):
    ents = [(x["e"], rng.choice(members(x["e"]))) for x in ev1]
    L1.append(stats(sim(ents, bh, bs).loc["1999-02-01":]))
D["luck: random S&P members, same dates"] = {"runs": NL, "cagr_median": float(np.median([x["cagr_pct"] for x in L1])), "cagr_p90": float(np.percentile([x["cagr_pct"] for x in L1], 90)),
                                             "sharpe_median": float(np.median([x["sharpe"] for x in L1])), "share_of_runs_beating_strategy_pct": round(100 * np.mean([x["cagr_pct"] >= D["result"]["cagr_pct"] for x in L1]), 1)}
print("luck1", D["luck: random S&P members, same dates"], flush=True)
# luck 2: the deleted names on random dates (+/- 3 years, outside the event window)
L2 = []
for k in range(NL):
    ents = []
    for x in ev1:
        s = A[x["tk"]].values; e = x["e"]
        for _ in range(30):
            d = int(rng.integers(max(1, e - 750), min(len(days) - 2, e + 750)))
            if abs(d - e) > bh and not np.isnan(s[d]): ents.append((d, x["tk"])); break
    L2.append(stats(sim(ents, bh, bs).loc["1999-02-01":]))
D["luck: same deleted names, random dates"] = {"runs": NL, "cagr_median": float(np.median([x["cagr_pct"] for x in L2])), "cagr_p90": float(np.percentile([x["cagr_pct"] for x in L2], 90)),
                                               "sharpe_median": float(np.median([x["sharpe"] for x in L2])), "share_of_runs_beating_strategy_pct": round(100 * np.mean([x["cagr_pct"] >= D["result"]["cagr_pct"] for x in L2]), 1)}
print("luck2", D["luck: same deleted names, random dates"], flush=True)
# mix with the dip bot
j = main.index.intersection(dip.index); m_, d_ = main.reindex(j), dip.reindex(j)
D["correlation with dip bot (daily)"] = round(float(np.corrcoef(m_, d_)[0, 1]), 2)
D["dip bot alone"] = stats(d_); D["mix 80% dip / 20% deletions"] = stats(0.8 * d_ + 0.2 * m_); D["mix 50/50"] = stats(0.5 * d_ + 0.5 * m_)
OUTD["C deeper checks on the best sim"] = D
print(json.dumps({k: v for k, v in D.items() if k != "years"}), flush=True)
if not DRY: json.dump(OUTD, open(OUT, "w"), indent=1); print("wrote", OUT)
