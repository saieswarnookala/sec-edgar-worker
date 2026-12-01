"""Research (Dec 1 2026): does the live bot's daily dip rule (v3.0 core) work on mid-sized US companies, alone and with the S&P 500 dip bot?
Universe: there is no free point-in-time S&P 400 list, so a mid-cap PROXY is used: US common stocks (Alpaca, incl. delisted) ranked 501-1000
by 60-day average dollar volume at each month start, price >= $5, >= 250 days of history, not an S&P 500 member that day.
Data: Alpaca daily bars (adjusted, SIP) 2016-2026, cached in R2; S&P 500 side from the survivorship-free dataset (/tmp/prices.parquet).
Rule (same as scripts/stack_and_rebound.py sim() core): down >= 10 pts vs the benchmark over 5 days, above the 200-day average, 5-day/50-day
volume <= 2, price >= $5; deepest first; 10 slots x 10%; sell when the close is above the 5-day average (held >= 1 day) or after 5 days;
idle cash in SPY when SPY > its 100-day average, else IEF. LIVE = buy/sell at the close; REAL = buy at the next open.
Env: DRY=1 -> only ~400 symbols, no R2 save. Output: data/research_midcap_dip.json. Research only, not advice."""
import os, sys, io, re, json, time, urllib.request, urllib.parse
import numpy as np, pandas as pd

DRY = os.environ.get("DRY") == "1"
OUT = "data/research_midcap_dip.json" if not DRY else "/tmp/research_midcap_dip_dry.json"
KEY = "alpaca/daily_all_2016_2026.parquet"
def log(*a): print(*a, flush=True)

# ---------------- R2 (parquet bytes) ----------------
def r2():
    acct = os.environ.get("R2_ACCOUNT_ID") or os.environ.get("CLOUDFLARE_ACCOUNT_ID")
    kid, sec = os.environ.get("R2_ACCESS_KEY_ID"), os.environ.get("R2_SECRET_ACCESS_KEY")
    if not (acct and kid and sec): return None
    import boto3
    return boto3.client("s3", endpoint_url=f"https://{acct}.r2.cloudflarestorage.com", aws_access_key_id=kid, aws_secret_access_key=sec, region_name="auto")

# ---------------- Alpaca ----------------
H = {"APCA-API-KEY-ID": os.environ.get("APCA_API_KEY_ID", ""), "APCA-API-SECRET-KEY": os.environ.get("APCA_API_SECRET_KEY", "")}
def get(url):
    for i in range(8):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=H), timeout=120) as r: return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (400, 403, 404, 422): log("HTTP", e.code, url.split("?")[0]); return None
            time.sleep(min(60, 5 * (i + 1)) if e.code == 429 else 3 * (i + 1))
        except Exception: time.sleep(3 * (i + 1))
    return None
BAD = re.compile(r"\b(ETF|ETN|FUND|TRUST|PROSHARES|ISHARES|SPDR|DIREXION|VANGUARD|INVESCO|WARRANTS?|RIGHTS?|UNITS?|NOTES?|PREFERRED|DEPOSITARY|ADR|ADS|SPONSORED|ACQUISITION|ULTRA|LEVERAGED|INVERSE|BULL|BEAR|2X|3X|DEBENTURES?|PFD|SERIES [A-Z])\b", re.I)
ETFS = ["SPY", "MDY", "IJH", "IEF", "BIL"]
def fetch():
    assets = []
    for st in ("active", "inactive"):
        a = get(f"https://paper-api.alpaca.markets/v2/assets?status={st}&asset_class=us_equity") or []; assets += a; log(st, len(a))
    syms = sorted({x["symbol"] for x in assets if re.fullmatch(r"[A-Z]{1,5}", x.get("symbol") or "") and x.get("exchange") in ("NYSE", "NASDAQ", "AMEX", "ARCA", "BATS")
                   and not BAD.search(x.get("name") or "")} - set(ETFS))
    log("common-stock symbols", len(syms))
    if DRY: syms = syms[::max(1, len(syms) // 400)]
    rows = []
    for i in range(0, len(syms) + len(ETFS), 100):
        chunk = (ETFS + syms)[i:i + 100]; token = None
        while True:
            q = {"symbols": ",".join(chunk), "timeframe": "1Day", "start": "2016-01-01", "end": "2026-11-28", "adjustment": "all", "feed": "sip", "limit": 10000}
            if token: q["page_token"] = token
            j = get("https://data.alpaca.markets/v2/stocks/bars?" + urllib.parse.urlencode(q))
            if not j: break
            for s, bars in (j.get("bars") or {}).items():
                for b in bars: rows.append((s, b["t"][:10], b["o"], b["c"], b["v"]))
            token = j.get("next_page_token")
            if not token: break
        if (i // 100) % 10 == 0: log("bars", i, len(rows))
    df = pd.DataFrame(rows, columns=["s", "d", "o", "c", "v"])
    df["o"] = df.o.astype("float32"); df["c"] = df.c.astype("float32"); df["v"] = df.v.astype("float64"); df["s"] = df.s.astype("category")
    return df
def load_alpaca():
    if os.environ.get("LOCAL_FAKE"):   # offline smoke test: S&P dataset prices standing in for Alpaca bars
        p = pd.read_parquet("/tmp/prices.parquet", columns=["date", "ticker", "open", "close", "adj_close", "volume"]); p = p[p.date >= "2015-06-01"]
        keep = set(p.ticker.drop_duplicates().sample(600, random_state=1)) | {"SPY"}; p = p[p.ticker.isin(keep)]
        f = p.adj_close / p.close; df = pd.DataFrame({"s": p.ticker.str.split("-").str[0], "d": p.date.astype(str).str[:10], "o": p.open * f, "c": p.adj_close, "v": p.volume})
        spy_ = df[df.s == "SPY"]; extra = [spy_.assign(s="MDY"), spy_.assign(s="IEF", o=100.0, c=100.0), spy_.assign(s="BIL", o=50.0, c=50.0)]
        return pd.concat([df] + extra, ignore_index=True)
    c = r2()
    if c and not DRY:
        try:
            body = c.get_object(Bucket="sentinel-data", Key=KEY)["Body"].read(); log("R2 cache hit", len(body) / 1e6, "MB"); return pd.read_parquet(io.BytesIO(body))
        except Exception as e: log("R2 miss:", str(e)[:120])
    df = fetch(); log("fetched rows", len(df))
    if c and not DRY:
        b = io.BytesIO(); df.to_parquet(b, compression="zstd"); body = b.getvalue()
        try: c.put_object(Bucket="sentinel-data", Key=KEY, Body=body); log("R2 saved", len(body) / 1e6, "MB")
        except Exception as e: log("R2 save failed", str(e)[:120])
    return df

# ---------------- build matrices ----------------
A = load_alpaca(); A["d"] = pd.to_datetime(A.d)
dates = pd.DatetimeIndex(sorted(A[A.s == "SPY"].d.unique()))
sp = pd.read_parquet("/tmp/prices.parquet", columns=["date", "ticker", "open", "close", "adj_close", "volume"]); sp["date"] = pd.to_datetime(sp.date)
mem = pd.read_parquet("/tmp/membership_intervals.parquet"); mem["start"] = pd.to_datetime(mem.start); mem["end"] = pd.to_datetime(mem.end)
dates = dates[(dates >= "2016-01-04") & (dates <= min(sp.date.max(), A.d.max()))]
D = len(dates); dn = dates.values
def piv(df, idx, col, val): return df.drop_duplicates([idx, col], keep="last").pivot(index=idx, columns=col, values=val).reindex(dates)
log("dates", dates[0].date(), dates[-1].date(), D)
# Alpaca side
C = piv(A, "d", "s", "c"); O = piv(A, "d", "s", "o"); V = piv(A, "d", "s", "v")
etf = {s: C[s].ffill().astype("float64") for s in ETFS if s in C.columns}
cols = [c for c in C.columns if c not in ETFS]
C, O, V = C[cols].astype("float64"), O[cols].astype("float64"), V[cols].astype("float64")
# glitch clean: a one-day spike that reverses (|r| > 50% then opposite > 40%) -> drop that close
r = C.pct_change(fill_method=None)
glitch = (r.abs() > 0.5) & (r.shift(-1).abs() > 0.4) & (np.sign(r) != np.sign(r.shift(-1)))
C = C.mask(glitch); O = O.mask(glitch)
# symbol reuse / long gaps: after a gap of > 20 trading days, restart history (treat as a new listing)
valid = C.notna()
_cs = valid.cumsum(); age = _cs - _cs.where(~valid).ffill().fillna(0)   # consecutive valid days per column (reset at gaps)
log("alpaca symbols", len(cols))
# S&P 500 membership by plain ticker (dataset uses TICKER-YYYYMM for old listings)
SPM = pd.DataFrame(False, index=dates, columns=sorted(set(mem.ticker)))
for _, m in mem.iterrows():
    e = m.end if pd.notna(m.end) else pd.Timestamp("2100-01-01"); SPM.loc[(SPM.index >= m.start) & (SPM.index < e), m.ticker] = True
sp_plain = {}   # plain ticker -> member mask (any listing with that plain ticker)
for t in SPM.columns: p = t.split("-")[0]; sp_plain[p] = SPM[t] if p not in sp_plain else (sp_plain[p] | SPM[t])
in_sp = pd.DataFrame({c: sp_plain[c] if c in sp_plain else pd.Series(False, index=dates) for c in cols})
# mid-cap proxy membership: monthly rank by 60-day $ volume among eligible, ranks 501-1000 (and 1-500 as a large-cap proxy check)
dv = (C * V).rolling(60, min_periods=40).mean()
elig = (C >= 5) & (age >= 250) & dv.notna()
month_first = pd.Series(dates).groupby(dates.to_period("M")).first().values
MID = pd.DataFrame(False, index=dates, columns=cols); LRG = MID.copy()
for k, m0 in enumerate(month_first):
    i0 = int(np.searchsorted(dn, m0)); dprev = max(0, i0 - 1)
    x = dv.iloc[dprev].where(elig.iloc[dprev]).dropna().sort_values(ascending=False)
    rk = pd.Series(np.arange(1, len(x) + 1), index=x.index)
    i1 = int(np.searchsorted(dn, month_first[k + 1])) if k + 1 < len(month_first) else D
    lo, hi = (500, 1000) if not DRY else (40, 80)   # dry run samples ~1/14 of the symbols, so scale the rank band
    mids = rk[(rk > lo) & (rk <= hi)].index; lrg = rk[rk <= lo].index
    MID.iloc[i0:i1, MID.columns.get_indexer(mids)] = True; LRG.iloc[i0:i1, LRG.columns.get_indexer(lrg)] = True
MID &= ~in_sp; MID &= valid & valid.shift(-1, fill_value=False); LRG &= valid & valid.shift(-1, fill_value=False)
log("mid-cap proxy names per day (median)", int(MID.sum(axis=1).median()), "| distinct names", int(MID.any().sum()))
# S&P 500 side (survivorship-free dataset)
sp = sp[sp.ticker.isin(set(mem.ticker))]; sp["aopen"] = sp.open * sp.adj_close / sp.close
SC = piv(sp, "date", "ticker", "adj_close"); SO = piv(sp, "date", "ticker", "aopen"); SV = piv(sp, "date", "ticker", "volume"); SR = piv(sp, "date", "ticker", "close")
SM = SPM.reindex(columns=SC.columns, fill_value=False) & SC.notna() & SC.notna().shift(-1, fill_value=False)
del sp, A

spy, mdy, ief, bil = etf["SPY"], etf.get("MDY", etf.get("IJH")), etf["IEF"], etf["BIL"]
spyr, iefr, bilr, mdyr = (x.pct_change().fillna(0).values for x in (spy, ief, bil, mdy))
park_on = np.r_[False, (spy > spy.rolling(100).mean()).values[:-1]]

def signals(Cl, Raw, Vo, mask, bench, dip=0.10):
    Cf = Cl.ffill(); ex5 = (Cf / Cf.shift(5) - 1).sub(bench / bench.shift(5) - 1, axis=0)
    vr = Vo.rolling(5).mean() / Vo.shift(5).rolling(50).mean()
    sig = mask & (Raw >= 5) & (vr <= 2.0) & (Cf > Cf.rolling(200).mean()) & (ex5 <= -dip)
    return sig.values, ex5.values, Cf.values, Cf.rolling(5).mean().values
t0 = int(np.searchsorted(dn, np.datetime64("2017-01-03")))

def sim(books, fill="close", cs=0.0008, slots=10, park=True, rand=None, log_tr=None):
    """books: list of (SIG, RANK, C, MA5, O); candidates from all books merged, deepest first; one shared pool of `slots`."""
    pos, eq, curve, trades, held_park = [], 1.0, np.ones(D), [], "CASH"; w = 1.0 / slots
    def cands(t):
        c = []
        for b, (SIG, RK, Cx, M5, Ox) in enumerate(books):
            for j in np.flatnonzero(SIG[t]): c.append((RK[t, j] if rand is None else rand[b][t, j], b, j))
        c.sort(); return c
    def buy(t, at_open):
        nonlocal eq
        held = {(p["b"], p["j"]) for p in pos}
        for _, b, j in cands(t - 1 if at_open else t):
            if len(pos) >= slots: return
            if (b, j) in held: continue
            Cx, Ox = books[b][2], books[b][4]; bp = Ox[t, j] if at_open else Cx[t, j]
            if not (np.isfinite(bp) and bp > 0 and np.isfinite(Cx[t, j])): continue
            room = 1 - sum(p["w"] for p in pos)
            if room < 0.02: return
            ww = min(w, room); pos.append({"b": b, "j": j, "d": t, "px": bp, "w": ww, "open": at_open}); eq *= 1 - ww * cs; held.add((b, j))
    for t in range(t0, D):
        if fill == "open": buy(t, True)
        idle = max(0.0, 1 - sum(p["w"] for p in pos))
        want = ("SPY" if park_on[t] else "IEF") if park else "CASH"
        if want != held_park: eq *= 1 - idle * 0.0003 * ((held_park != "CASH") + (want != "CASH")); held_park = want
        rr = 0.0
        for p in pos:
            Cx = books[p["b"]][2]; prev = p["px"] if (p["open"] and p["d"] == t) else Cx[t - 1, p["j"]]
            x = Cx[t, p["j"]] / prev - 1 if np.isfinite(Cx[t, p["j"]]) and prev > 0 else 0.0
            rr += p["w"] * x
        rr += idle * (spyr[t] if held_park == "SPY" else iefr[t] if held_park == "IEF" else bilr[t])
        eq *= 1 + rr; keep = []
        for p in pos:
            Cx, M5 = books[p["b"]][2], books[p["b"]][3]; age_ = t - p["d"] + (1 if p["open"] else 0)
            dead = not np.isfinite(Cx[t, p["j"]])
            out = dead or (age_ >= 1 and (Cx[t, p["j"]] > M5[t, p["j"]] or age_ >= 5))
            if out:
                px_out = Cx[t, p["j"]] if not dead else Cx[t - 1, p["j"]]
                eq *= 1 - p["w"] * cs; trades.append(px_out / p["px"] - 1 - 2 * cs)
                if log_tr is not None: log_tr.append((p["b"], p["j"], p["d"], t, trades[-1]))
            else: keep.append(p)
        pos = keep
        if fill == "close": buy(t, False)
        curve[t] = eq
    return curve, trades

def stats(curve, trades=None):
    ix = np.arange(t0, D); cv = curve[ix] / curve[t0 - 1 if t0 > 0 else t0]; y = len(ix) / 252
    r = np.r_[0, cv[1:] / cv[:-1] - 1]; ex = r - bilr[ix]
    o = {"per_year_pct": round((cv[-1] ** (1 / y) - 1) * 100, 1), "worst_drop_pct": round(float((cv / np.maximum.accumulate(cv) - 1).min()) * 100, 1),
         "sharpe": round(float(ex.mean() / r.std() * np.sqrt(252)), 2) if r.std() > 0 else None}
    for name, a, b in (("2017-2021", "2017-01-01", "2022-01-01"), ("2022-2026", "2022-01-01", "2100-01-01")):
        k = np.flatnonzero((dn[ix] >= np.datetime64(a)) & (dn[ix] < np.datetime64(b)))
        if len(k) > 50: c2 = cv[k] / cv[k[0] - 1 if k[0] > 0 else k[0]]; o[name] = round((c2[-1] ** (252 / len(k)) - 1) * 100, 1)
    if trades is not None:
        o["trades_per_month"] = round(len(trades) / (y * 12), 1); o["avg_trade_pct"] = round(float(np.mean(trades)) * 100, 2) if trades else None
        o["win_pct"] = round(float(np.mean(np.array(trades) > 0)) * 100, 1) if trades else None
    return o
def years(curve):
    out = {}; s = pd.Series(curve[t0:], index=dates[t0:])
    for y_, g in s.groupby(s.index.year): prev = s[s.index < g.index[0]]; base = prev.iloc[-1] if len(prev) else g.iloc[0]; out[str(y_)] = round((g.iloc[-1] / base - 1) * 100, 1)
    return out
def bh(x):
    c = np.r_[1.0, np.cumprod(1 + x[1:])]; return c

RES = {"built": time.strftime("%Y-%m-%d"), "dry": DRY, "period": [str(dates[t0].date()), str(dates[-1].date())],
       "universe": {"mid_proxy": "US common stocks ranked 501-1000 by 60-day $ volume each month (Alpaca incl. delisted), price>=$5, 250+ days history, not in the S&P 500",
                    "median_names_per_day": int(MID.sum(axis=1).median()), "distinct_names": int(MID.any().sum())}}
RES["benchmarks"] = {"SPY buy&hold": stats(bh(spyr)), "MDY buy&hold": stats(bh(mdyr))}
log(json.dumps(RES["benchmarks"]))

# books
mid_mdy = signals(C, C, V, MID, mdy); mid_spy = signals(C, C, V, MID, spy); lrg_spy = signals(C, C, V, LRG, spy)
Ov = O.values
s5 = signals(SC, SR, SV, SM, spy); SOv = SO.values
B_MID = (mid_mdy[0], mid_mdy[1], mid_mdy[2], mid_mdy[3], Ov); B_MIDS = (mid_spy[0], mid_spy[1], mid_spy[2], mid_spy[3], Ov)
B_LRG = (lrg_spy[0], lrg_spy[1], lrg_spy[2], lrg_spy[3], Ov); B_SP = (s5[0], s5[1], s5[2], s5[3], SOv)
# quality-ish screens (the real S&P 400/500 require profits and liquidity; a $-volume rank pulls in hype names: crypto, quantum, tiny biotech)
Rr_ = C.pct_change(fill_method=None); vol60 = Rr_.rolling(60, min_periods=40).std(); run1y = C.ffill() / C.ffill().shift(252) - 1
CALM = (vol60 <= 0.03); NOHYPE = CALM & (run1y <= 1.0) & (run1y >= -0.5)
def bookq(mask, bench): x = signals(C, C, V, mask, bench); return (x[0], x[1], x[2], x[3], Ov)
B_MIDC, B_MIDQ, B_LRGQ = bookq(MID & CALM, mdy), bookq(MID & NOHYPE, mdy), bookq(LRG & NOHYPE, spy)
RES["signals_per_day"] = {"mid (vs MDY)": round(float(B_MID[0][t0:].sum(1).mean()), 2), "S&P 500": round(float(B_SP[0][t0:].sum(1).mean()), 2)}
if os.environ.get("DIAG"):   # data checks: equal-weight universe returns, extreme moves, worst trades
    Rr = C.pct_change(fill_method=None)
    for nm, mk in (("MID", MID), ("LRG", LRG)):
        ew = Rr.where(mk.shift(1, fill_value=False)).mean(axis=1).fillna(0).values
        log(nm, "equal-weight universe", json.dumps(stats(bh(ew))))
        big = (Rr.abs() > 0.4) & mk.shift(1, fill_value=False); log(nm, "daily moves > 40% while in universe:", int(big.values.sum()))
        top = big.sum().sort_values(ascending=False).head(15); log(nm, "most extreme names:", dict(top))
    tl = []; c, tr = sim([B_MID], cs=0.0015, log_tr=tl)
    worst = sorted(tl, key=lambda x: x[4])[:25]
    for b, j, d0, d1, ret in worst: log("worst", cols[j], str(dates[d0].date()), str(dates[d1].date()), round(ret * 100, 1), "entry", round(float(B_MID[2][d0, j]), 2), "exit", round(float(B_MID[2][d1, j]), 2), "raw C", [round(float(x), 2) if np.isfinite(x) else None for x in C.values[d0 - 1:d1 + 2, j]])
    sys.exit(0)
CURVES = {}
def run(name, books, **kw):
    c, tr = sim(books, **kw); CURVES[name] = c; RES.setdefault("runs", {})[name] = stats(c, tr) | {"years": years(c)}
    log(name, json.dumps({k: v for k, v in RES["runs"][name].items() if k != "years"}))
run("S&P 500 dip (LIVE, close)", [B_SP])
run("S&P 500 dip (REAL, next open, 0.15%)", [B_SP], fill="open", cs=0.0015)
run("Large-cap proxy dip (check vs S&P 500)", [B_LRG])
run("Mid-cap dip vs MDY (LIVE, 0.08%)", [B_MID])
run("Mid-cap dip vs MDY (LIVE, 0.15%)", [B_MID], cs=0.0015)
run("Mid-cap dip vs MDY (LIVE, 0.25%)", [B_MID], cs=0.0025)
run("Mid-cap dip vs MDY (REAL, next open, 0.15%)", [B_MID], fill="open", cs=0.0015)
run("Mid-cap dip vs MDY (REAL, next open, 0.25%)", [B_MID], fill="open", cs=0.0025)
run("Mid-cap dip vs SPY (LIVE, 0.15%)", [B_MIDS], cs=0.0015)
run("Mid-cap dip, calm names only (60-day vol <= 3%/day) (LIVE, 0.15%)", [B_MIDC], cs=0.0015)
run("Mid-cap dip, calm + no hype (1-yr move -50%..+100%) (LIVE, 0.15%)", [B_MIDQ], cs=0.0015)
run("Mid-cap dip, calm + no hype (REAL, next open, 0.25%)", [B_MIDQ], fill="open", cs=0.0025)
run("Large-cap proxy, calm + no hype (check vs S&P 500)", [B_LRGQ])
run("Shared 10 slots: S&P 500 + mid-cap calm/no-hype (LIVE, 0.11%)", [B_SP, B_MIDQ], cs=0.0011)
run("Mid-cap dip vs MDY, no parking (LIVE, 0.15%)", [B_MID], cs=0.0015, park=False)
run("S&P 500 dip, no parking (LIVE)", [B_SP], park=False)
# shared slots: S&P 500 + mid-cap candidates in one list (deepest first)
run("Shared 10 slots: S&P 500 + mid-cap (LIVE, 0.08%/0.15% avg 0.11%)", [B_SP, B_MID], cs=0.0011)
run("Shared 10 slots: S&P 500 + mid-cap (REAL, 0.15%/0.25% avg 0.2%)", [B_SP, B_MID], fill="open", cs=0.002)
run("Shared 15 slots: S&P 500 + mid-cap (LIVE, 0.11%)", [B_SP, B_MID], cs=0.0011, slots=15)
# separate books mixed daily
a, b = CURVES["S&P 500 dip (LIVE, close)"], CURVES["Mid-cap dip, calm + no hype (1-yr move -50%..+100%) (LIVE, 0.15%)"]
ra, rb = np.r_[0, a[1:] / a[:-1] - 1], np.r_[0, b[1:] / b[:-1] - 1]
RES["correlation S&P dip vs mid dip calm/no-hype (daily)"] = round(float(np.corrcoef(ra[t0 + 1:], rb[t0 + 1:])[0, 1]), 2)
for wa in (0.7, 0.5):
    c = np.r_[1.0, np.cumprod(1 + (wa * ra + (1 - wa) * rb)[1:])]; nm = f"Mix {int(wa*100)}% S&P dip / {int((1-wa)*100)}% mid dip calm/no-hype (separate books)"
    RES["runs"][nm] = stats(c) | {"years": years(c)}; log(nm, json.dumps({k: v for k, v in RES["runs"][nm].items() if k != "years"}))
# luck checks: random mid-cap picks on the same days (same number of picks each day as real signals), 20 runs
rng = np.random.default_rng(7); L = []
nsig = B_MID[0].sum(1); M_arr = MID.values & (C.values >= 5)
for k in range(20 if not DRY else 3):
    S2 = np.zeros_like(B_MID[0])
    for t in range(t0 - 1, D):
        n = int(nsig[t]); pool = np.flatnonzero(M_arr[t])
        if n and len(pool): S2[t, rng.choice(pool, size=min(n, len(pool)), replace=False)] = True
    c, tr = sim([(S2, B_MID[1], B_MID[2], B_MID[3], Ov)], cs=0.0015, rand=[rng.random(B_MID[0].shape)])
    L.append(stats(c, tr)["per_year_pct"])
real = RES["runs"]["Mid-cap dip vs MDY (LIVE, 0.15%)"]["per_year_pct"]
RES["luck_mid (random mid-cap picks, same counts, LIVE 0.15%)"] = {"runs": L, "median": float(np.median(L)), "real": real, "real_beats_pct": round(float(np.mean(np.array(L) < real)) * 100)}
log("luck", json.dumps(RES["luck_mid (random mid-cap picks, same counts, LIVE 0.15%)"]))
json.dump(RES, open(OUT, "w"), indent=1); log("saved", OUT)
