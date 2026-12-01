# Research (Nov 30 2026): do clusters of insider open-market purchases predict S&P 500 stock returns?
# Data: data/insider_purchases.csv.gz (scripts/fetch_insider.py, SEC Form 4 data sets 2006+), survivorship-free S&P 500
# membership + daily prices (Johnbrick123/sp500-data snapshot in /tmp/spd or $SPD). Signal known on the FILING date; entry at the
# next trading day's close (no look-ahead). Research only, not financial advice.
#   python scripts/research_insider.py          -> data/research_insider.json
import os, json, re, numpy as np, pandas as pd

SPD = os.environ.get("SPD", "/tmp/spd"); OUT = os.environ.get("OUT", "data/research_insider.json")
rng = np.random.default_rng(7)
H = {"1m": 21, "3m": 63, "6m": 126, "12m": 252}

# ---------------- data ----------------
px = pd.read_parquet(f"{SPD}/prices.parquet", columns=["date", "ticker", "adj_close", "close"])
px = px[px.date >= "2005-01-01"]
mem = pd.read_parquet(f"{SPD}/membership_intervals.parquet")
mem["end"] = mem.end.fillna(pd.Timestamp("2100-01-01")); mem = mem[mem.end >= "2005-06-01"]
mem["base"] = mem.ticker.str.split("-").str[0].str.upper().str.replace(r"[.\-/]", "", regex=True)
need = set(mem.ticker) | {"SPY"}
px = px[px.ticker.isin(need)]
P = px.pivot_table(index="date", columns="ticker", values="adj_close").sort_index()
C = px.pivot_table(index="date", columns="ticker", values="close").sort_index()
days = P.index; spy = P["SPY"]
X = pd.read_csv("data/dip_downstream.csv.gz", index_col=0, parse_dates=True)
tb = X.tbill.reindex(days).fillna(0)

ins = pd.read_csv(os.environ.get("INSIDER", "data/insider_purchases.csv.gz"), dtype={"issuer_cik": str, "owner_cik": str, "ticker": str, "title": str})
n_raw = len(ins)
ins = ins[(ins.shares > 0) & (ins.price > 0) & (ins.swap.astype(str) != "1")].copy()
ins["base"] = ins.ticker.fillna("").str.upper().str.replace(r"[.\-/]", "", regex=True)
ins["fd"] = pd.to_datetime(ins.filing_date); ins["td"] = pd.to_datetime(ins.trans_date, errors="coerce")
ins = ins[(ins.fd >= "2006-01-01") & (ins.fd <= days[-1])]

# point-in-time S&P member on the filing date (base symbol match; the member row's ticker is our price column)
mm = mem.merge(ins[["base"]].drop_duplicates(), on="base")
rows = ins.merge(mm[["base", "ticker", "start", "end"]].rename(columns={"ticker": "sym"}), on="base")
rows = rows[(rows.fd >= rows.start) & (rows.fd < rows.end)].drop(columns=["start", "end"])
rows = rows[rows.sym.isin(P.columns)]
# drop price typos: purchase price within 50% of that day's close
pos = days.searchsorted(rows.td.fillna(rows.fd).values, side="right") - 1
cl = C.values[np.clip(pos, 0, len(days) - 1), C.columns.get_indexer(rows.sym)]
rows = rows[(pos >= 0) & np.isfinite(cl) & (rows.price.values / np.where(cl > 0, cl, np.nan) > 0.5) & (rows.price.values / np.where(cl > 0, cl, np.nan) < 2)]
rows["value"] = rows.shares * rows.price
rows["ceo_cfo"] = rows.title.fillna("").str.contains(r"\b(CEO|CFO|Chief Executive|Chief Financial)", case=False, regex=True).astype(int)
rows["ten_only"] = ((rows.is_ten == 1) & (rows.is_dir == 0) & (rows.is_off == 0)).astype(int)
COV = {"purchase_lines_raw": int(n_raw), "lines_on_sp500_members": int(len(rows)), "issuers": int(rows.sym.nunique()),
       "first": str(rows.fd.min().date()), "last": str(rows.fd.max().date())}
print("coverage", COV, flush=True)

# ---------------- events ----------------
def events(min_ins=2, min_usd=250e3, window=30, roles="all", drop=None, cooldown=126):
    """first filing date on which >= min_ins distinct insiders (and >= min_usd total) bought within `window` days; one event per issuer per cooldown."""
    r = rows
    if roles == "no10": r = r[r.ten_only == 0]
    out = []
    for sym, g in r.sort_values("fd").groupby("sym"):
        fds = g.fd.values; own = g.owner_cik.values; val = g.value.values; cc = g.ceo_cfo.values
        last = None; j0 = 0
        for i in range(len(g)):
            while fds[j0] < fds[i] - np.timedelta64(window, "D"): j0 += 1
            w = slice(j0, i + 1)
            if len(set(own[w])) < min_ins or val[w].sum() < min_usd: continue
            if roles == "ceo_cfo" and cc[w].max() == 0: continue
            e = days.searchsorted(fds[i], side="right")         # next trading day after the filing date
            if e >= len(days): continue
            if last is not None and e - last < cooldown: continue
            out.append((sym, e, float(val[w].sum()), len(set(own[w])))); last = e
    ev = pd.DataFrame(out, columns=["sym", "e", "usd", "n"])
    if drop is not None and len(ev):   # stock fell >= drop over the 20 trading days before entry
        col = P.columns.get_indexer(ev.sym); a = P.values[np.maximum(ev.e - 21, 0), col]; b = P.values[ev.e - 1, col]
        ev = ev[(b / a - 1) <= -drop]
    return ev.reset_index(drop=True)

Pv = P.values; Sv = spy.values
def fwd(sym_idx, e, h):
    """return from close of day e to close of day e+h (or the last price if the stock stopped trading), stock and SPY."""
    end = min(e + h, len(days) - 1); s = Pv[e:end + 1, sym_idx]; ok = np.where(np.isfinite(s))[0]
    if not len(ok) or not np.isfinite(s[0]): return np.nan, np.nan
    last = ok[-1]; return s[last] / s[0] - 1, Sv[e + last] / Sv[e] - 1

def study(ev, label):
    res = {"events": int(len(ev))}
    if len(ev) < 20: return res
    col = P.columns.get_indexer(ev.sym)
    for k, h in H.items():
        st = np.array([fwd(c, e, h) for c, e in zip(col, ev.e)]); x = st[:, 0] - st[:, 1]; ok = np.isfinite(x); x = x[ok]
        month = days[ev.e.values[ok]].to_period("M"); mx = pd.Series(x).groupby(np.asarray(month)).mean()
        era = {}
        for a, b in (("2006", "2015"), ("2016", "2026")):
            m = (days[ev.e.values[ok]] >= a) & (days[ev.e.values[ok]] <= b + "-12-31")
            if m.sum() >= 10: era[f"{a}-{b}"] = {"n": int(m.sum()), "mean_excess_pct": round(float(x[m].mean()) * 100, 2), "hit_pct": round(float((x[m] > 0).mean()) * 100, 1)}
        res[k] = {"mean_excess_pct": round(float(x.mean()) * 100, 2), "median_excess_pct": round(float(np.median(x)) * 100, 2),
                  "hit_pct": round(float((x > 0).mean()) * 100, 1), "t_by_month": round(float(mx.mean() / (mx.std() / np.sqrt(len(mx)))), 2) if len(mx) > 5 else None, **era}
    return res

def luck_study(ev, h=126, runs=200):
    """same dates, random S&P members (excluding the issuer): where does the real mean excess rank?"""
    col = P.columns.get_indexer(ev.sym); real = np.nanmean([fwd(c, e, h)[0] - fwd(c, e, h)[1] for c, e in zip(col, ev.e)])
    members_on = {}
    def pool(e):
        if e not in members_on:
            d = days[e]; m = mem[(mem.start <= d) & (mem.end > d)].ticker; members_on[e] = P.columns.get_indexer(m[m.isin(P.columns)])
        return members_on[e]
    sims = []
    for _ in range(runs):
        xs = []
        for c, e in zip(col, ev.e):
            p = pool(e); p = p[p != c]; r_ = fwd(rng.choice(p), e, h); xs.append(r_[0] - r_[1])
        sims.append(np.nanmean(xs))
    sims = np.array(sims)
    return {"real_mean_excess_pct": round(float(real) * 100, 2), "random_mean_pct": round(float(sims.mean()) * 100, 2),
            "random_95th_pct": round(float(np.percentile(sims, 95)) * 100, 2), "beats_random_pct_of_runs": round(float((real > sims).mean()) * 100, 1)}

# ---------------- portfolio ----------------
def portfolio(ev, hold=126, slots=10, cost=0.001, pick=None):
    """equal slots (1/slots of equity at entry), fixed holding period, idle cash in T-bills. pick(e, c) -> column to buy (luck runs)."""
    ev = ev.sort_values(["e", "usd"], ascending=[True, False]); by_day = {}
    for r in ev.itertuples(): by_day.setdefault(r.e, []).append(r.sym)
    cash, pos, eq, n_tr = 1.0, [], np.ones(len(days)), 0
    start = ev.e.min() if len(ev) else 0
    for t in range(len(days)):
        if t > 0:
            cash *= 1 + tb.values[t]
            for p in pos:
                v = Pv[t, p["c"]]
                if np.isfinite(v) and np.isfinite(p["last"]): p["val"] *= v / p["last"]; p["last"] = v
        keep = []
        for p in pos:                                     # exits: holding period over, or the stock stopped trading
            if t - p["e"] >= hold or not np.any(np.isfinite(Pv[t:t + 5, p["c"]])): cash += p["val"] * (1 - cost); n_tr += 1
            else: keep.append(p)
        pos = keep
        tot = cash + sum(p["val"] for p in pos)
        for sym in by_day.get(t, []):
            if len(pos) >= slots: break
            c = P.columns.get_loc(sym) if pick is None else pick(t, P.columns.get_loc(sym))
            if any(p["c"] == c for p in pos) or not np.isfinite(Pv[t, c]): continue
            amt = min(cash, tot / slots)
            if amt <= 0: break
            cash -= amt; pos.append({"c": c, "e": t, "val": amt * (1 - cost), "last": Pv[t, c]}); n_tr += 1
        eq[t] = cash + sum(p["val"] for p in pos)
    s = pd.Series(eq, index=days).iloc[start:]
    return s.pct_change().fillna(0), n_tr

def stats(r):
    n = (1 + r).cumprod(); y = (r.index[-1] - r.index[0]).days / 365.25
    o = {"cagr": round((n.iloc[-1] ** (1 / y) - 1) * 100, 1), "worst": round(float((n / n.cummax() - 1).min()) * 100, 1),
         "sharpe": round(float((r - tb.reindex(r.index)).mean() / r.std() * np.sqrt(252)), 2)}
    for a, b in (("2006", "2015"), ("2016", "2026")):
        s = r.loc[a:b]
        if len(s) > 100: m = (1 + s).cumprod(); yy = (s.index[-1] - s.index[0]).days / 365.25; o[f"{a}-{b}"] = round((m.iloc[-1] ** (1 / yy) - 1) * 100, 1)
    return o

if __name__ == "__main__":
    R = {"built": pd.Timestamp.now().strftime("%Y-%m-%d"), "coverage": COV,
         "note": "Signal on the Form 4 filing date, entry next trading day close. Excess = stock minus SPY. One event per stock per 6 months. "
                 "t_by_month averages events within each month first (events overlap, so plain t-stats would overstate). Research only."}
    V = {}
    grid = [("any 1 insider, $50k+", dict(min_ins=1, min_usd=50e3)), ("2+ insiders, $50k+", dict(min_ins=2, min_usd=50e3)),
            ("2+ insiders, $250k+", dict(min_ins=2, min_usd=250e3)), ("2+ insiders, $1M+", dict(min_ins=2, min_usd=1e6)),
            ("3+ insiders, $50k+", dict(min_ins=3, min_usd=50e3)), ("3+ insiders, $250k+", dict(min_ins=3, min_usd=250e3)),
            ("3+ insiders, $1M+", dict(min_ins=3, min_usd=1e6)),
            ("2+ insiders, $250k+, no 10%-owner-only buys", dict(min_ins=2, min_usd=250e3, roles="no10")),
            ("3+ insiders, $250k+, no 10%-owner-only buys", dict(min_ins=3, min_usd=250e3, roles="no10")),
            ("2+ insiders incl. CEO/CFO, $250k+", dict(min_ins=2, min_usd=250e3, roles="ceo_cfo")),
            ("any CEO/CFO buy, $100k+", dict(min_ins=1, min_usd=100e3, roles="ceo_cfo")),
            ("2+ insiders, $250k+, after a 10%+ drop", dict(min_ins=2, min_usd=250e3, drop=0.10)),
            ("3+ insiders, $250k+, after a 10%+ drop", dict(min_ins=3, min_usd=250e3, drop=0.10)),
            ("2+ insiders incl. CEO/CFO, $250k+, after a 10%+ drop", dict(min_ins=2, min_usd=250e3, roles="ceo_cfo", drop=0.10))]
    EV = {}
    for name, kw in grid:
        ev = events(**kw); EV[name] = ev; V[name] = study(ev, name)
        print(name, json.dumps({k: V[name].get(k) for k in ("events", "3m", "6m")}), flush=True)
    R["event_study"] = V
    # choose the version on 2006-2015 only (6-month excess, >= 60 events in that era), then judge it on 2016-2026
    cand = [(v["6m"].get("2006-2015", {}).get("mean_excess_pct", -99), k) for k, v in V.items() if v.get("6m") and v["6m"].get("2006-2015", {}).get("n", 0) >= 60]
    best = max(cand)[1]; R["chosen_on_2006_2015"] = best
    print("chosen", best, flush=True)
    R["luck_event_study"] = {k: luck_study(EV[k]) for k in dict.fromkeys([best, "2+ insiders, $250k+", "3+ insiders, $250k+", "any 1 insider, $50k+"])}
    print("luck", json.dumps(R["luck_event_study"]), flush=True)
    # portfolios
    PF = {}; spy_r = spy.pct_change().fillna(0)
    for k in dict.fromkeys([best, "2+ insiders, $250k+", "3+ insiders, $250k+"]):
        for hold, hn in ((63, "3m"), (126, "6m"), (252, "12m")):
            r, n = portfolio(EV[k], hold); r2, _ = portfolio(EV[k], hold, cost=0.002)
            y = (r.index[-1] - r.index[0]).days / 365.25
            PF[f"{k}, hold {hn}, 10 slots"] = {"result": stats(r), "2x costs": stats(r2), "trades_per_year": round(n / y, 1),
                                               "SPY same period": stats(spy_r.loc[r.index[0]:])}
            print(list(PF)[-1], json.dumps(PF[list(PF)[-1]]), flush=True)
    R["portfolio"] = PF
    # luck for the chosen portfolio: same days/slots, random members
    k = best; hold = 126; r_real, _ = portfolio(EV[k], hold); real = stats(r_real)["cagr"]
    mcache = {}
    def rand_pick(t, c):
        if t not in mcache:
            d = days[t]; m = mem[(mem.start <= d) & (mem.end > d)].ticker; mcache[t] = P.columns.get_indexer(m[m.isin(P.columns)])
        p = mcache[t]; return int(rng.choice(p[p != c]))
    sims = [stats(portfolio(EV[k], hold, pick=rand_pick)[0])["cagr"] for _ in range(60)]
    R["luck_portfolio"] = {"version": f"{k}, hold 6m", "real_cagr": real, "random_mean_cagr": round(float(np.mean(sims)), 1),
                           "random_95th_cagr": round(float(np.percentile(sims, 95)), 1), "beats_random_pct_of_runs": round(float((real > np.array(sims)).mean()) * 100, 1)}
    print("luck portfolio", json.dumps(R["luck_portfolio"]), flush=True)
    # year by year + mix with the dip bot
    yr = (1 + r_real).groupby(r_real.index.year).prod() - 1; sp = (1 + spy_r).groupby(spy_r.index.year).prod() - 1
    R["year_by_year_chosen"] = {int(y): {"insider": round(float(v) * 100, 1), "SPY": round(float(sp.get(y, np.nan)) * 100, 1)} for y, v in yr.items()}
    dip = X.full.reindex(r_real.index).fillna(0)
    R["vs_dip_bot"] = {"daily_correlation": round(float(np.corrcoef(r_real, dip)[0, 1]), 2), "dip alone": stats(dip),
                       "50/50 dip + insider": stats(0.5 * dip + 0.5 * r_real), "75/25 dip + insider": stats(0.75 * dip + 0.25 * r_real)}
    print("vs dip", json.dumps(R["vs_dip_bot"]), flush=True)
    json.dump(R, open(OUT, "w"), indent=1)
    print("wrote", OUT)
