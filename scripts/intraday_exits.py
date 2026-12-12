"""Checking during the day (Nov 19 2026): sell when a dip bounces intraday, profit targets, lock-ins, and buying dips during the
day instead of only at 3:45 pm. Research only, not financial advice.
Replays 2016-2026 on Alpaca SIP 5-minute bars (9:30-16:00 ET) for every stock/ETF near a signal and every held position.
Base = the live bot: decide with the 15:45 price, fill at the 15:45-15:50 bar's close; 0.05% per side (also 0.10%).
Exit variants (a stock must have been held at least 1 trading day; the normal 3:45 check always runs too):
  CHECK n   - every n minutes (5/15/30): sell as soon as the price is above the 5-day average (4 prior closes + current price)
  TARGET x  - every 5 minutes: sell as soon as the price is x% above the buy price (2/3/5%)
  LOCK      - every 5 minutes: once above the 5-day average, sell if it falls back below it, or y% below the day's high since (1/2%)
Entry variant: INTRADAY BUY - every 15 minutes from 10:00, buy a stock/ETF the moment it meets the dip rules (else wait for 3:45).
A stock sold during the day frees its slot for that day's 3:45 buys. Idle money (Clear Leader / IEF / cash) uses daily closes.
Prices: 5-minute raw bars scaled to the adjusted daily series with the stock's own move to its last bar of the day; minute data
more than 3% away from the S&P data's raw close is treated as bad and that day uses the daily close (counted).
Bars cached in R2 (alpaca/m5day/<YYYY-MM>.json.gz). DRY=1: fake intraday paths (no network): a code test only - fake paths pinned to the real close are NOT a fair null test
(an intraday rule can 'see' noise around a known close); the real-data check is the PLACEBO version (sell at a random time).
Nov 19 final-run fixes: (a) idle money is valued at the time of day it is spent or comes back (the parked ETF's own 5-minute
bars; IEF/SPY fallback), not at the close; (b) ETFs that dipped only during the day are included (Yahoo daily lows);
(c) the stock list is a strict superset of every possible intraday dip: day's LOW vs SPY's day HIGH (no SPY-close shortcut);
(d) half-days: the 3:45 decision moves to 15 minutes before the early close; (e) calendar-year returns for every version."""
import os, re, sys, json, time, urllib.request, urllib.parse, urllib.error
from datetime import datetime
from zoneinfo import ZoneInfo
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stack_and_rebound as S
import r2cache
DRY = S.DRY; OUT = os.environ.get("OUT_FILE") or ("data/intraday_exits.json" if not DRY else "/tmp/intraday_exits_dry.json")
ET, UTC = ZoneInfo("America/New_York"), ZoneInfo("UTC")
tr0 = max(S.t0, int(np.searchsorted(S.dn, np.datetime64(os.environ.get("START", "2016-01-04"))))); D, dn = S.D, S.dn; ds = [str(d)[:10] for d in dn]
def asym(t):
    b = t.rsplit("-", 1)[0] if len(t) > 7 and t[-7] == "-" and t[-6:].isdigit() else t
    return b.replace("-", ".")
ex5c = np.nan_to_num(S.ex5.values, nan=1)
# stocks that could have been dips at ANY time of the day: close-based gap <= -6%, or (day's LOW vs 5 days ago) minus (SPY's day
# HIGH vs 5 days ago) <= -9.5%. Any moment's gap is >= that number, so this cannot miss an intraday -10% dip (0.5% slack for data).
_lo = pd.read_parquet("/tmp/prices.parquet", columns=["date", "ticker", "low", "high", "close", "adj_close"]); _lo["date"] = pd.to_datetime(_lo.date)
_lo = _lo[_lo.ticker.isin(S.tick + ["SPY"]) & (_lo.date >= S.dates[0])]; _lo["alow"] = _lo.low * _lo.adj_close / _lo.close; _lo["ahigh"] = _lo.high * _lo.adj_close / _lo.close
LOWA = _lo.pivot_table(index="date", columns="ticker", values="alow").reindex(index=S.dates, columns=S.tick).values
HIGHA = _lo.pivot_table(index="date", columns="ticker", values="ahigh").reindex(index=S.dates, columns=S.tick).values   # Dec 5: day highs for the small-dip candidate list
_sh = _lo[_lo.ticker == "SPY"].set_index("date").ahigh.reindex(S.dates).values; del _lo
_sh = np.where(np.isfinite(_sh), _sh, S.SP)
spy5r = np.r_[np.full(5, np.nan), _sh[5:] / S.SP[:-5] - 1]
lowgap = np.nan_to_num(LOWA / np.vstack([np.full((5, S.S_C.shape[1]), np.nan), S.S_C[:-5]]) - 1 - spy5r[:, None], nan=1)
DIP_MIN = float(os.environ.get("DIP_MIN", "0.10"))       # smallest dip size tested (COMBO run: 0.09) -> candidate list widened to match
NEAR = S.M.values & ((ex5c <= -0.06) | (lowgap <= -(min(DIP_MIN, 0.10) - 0.005))) & (np.nan_to_num(S.RAW[S.tick].values, nan=0) >= 4)
if DIP_MIN < 0.095:   # Dec 5 small dips (3-7%): add stocks whose day low dipped that far AND whose day high reached the 200-day average (a buy needs price > 200-day avg)
    _ma199 = np.vstack([np.full((1, S.S_C.shape[1]), np.nan), pd.DataFrame(S.S_C).rolling(199).mean().values[:-1]])
    NEAR = NEAR | (S.M.values & (lowgap <= -(DIP_MIN - 0.005)) & (np.nan_to_num(HIGHA, nan=0) >= np.nan_to_num(_ma199, nan=np.inf)) & (np.nan_to_num(S.RAW[S.tick].values, nan=0) >= 4))
E5 = np.nan_to_num(S.E_C / np.vstack([np.full((5, S.E_C.shape[1]), np.nan), S.E_C[:-5]]) - 1, nan=1)
EL5 = np.nan_to_num(S.E_L / np.vstack([np.full((5, S.E_C.shape[1]), np.nan), S.E_C[:-5]]) - 1, nan=1)   # ETF day's low vs 5 days ago
NEARE = (E5 <= -0.03) | (EL5 <= -0.045)
_old = S.M.values & ((ex5c <= -0.06) | (np.nan_to_num(LOWA / np.vstack([np.full((5, S.S_C.shape[1]), np.nan), S.S_C[:-5]]) - 1 - np.r_[np.full(5, np.nan), S.SP[5:] / S.SP[:-5] - 1][:, None], nan=1) <= -0.08)) & (np.nan_to_num(S.RAW[S.tick].values, nan=0) >= 4)
print("candidate stock-days", int(NEAR[tr0:].sum()), "(old list", int(_old[tr0:].sum()), "| new ones not in the old list", int((NEAR & ~_old)[tr0:].sum()), ")", "| ETF-days", int(NEARE[tr0:].sum()), "(of which only by the day's low:", int(((EL5 <= -0.045) & (E5 > -0.03))[tr0:].sum()), ")", flush=True)
need = {t: {"SPY"} for t in range(tr0, D)}
for t, j in zip(*np.nonzero(NEAR[tr0:])):
    for k in range(t + tr0, min(t + tr0 + 8, D)): need[k].add(S.tick[j])
for t, j in zip(*np.nonzero(NEARE[tr0:])):
    for k in range(t + tr0, min(t + tr0 + 13, D)): need[k].add("ETF:" + S.EN[j])
for t in range(tr0, D): need[t] |= {"ETF:" + (S.CL_POS[t] if S.park_on[t] else "IEF")} - {"ETF:SPY"}     # the parked ETF, for time-of-day value
print("days", D - tr0, "| symbol-days", sum(len(v) for v in need.values()), flush=True)
H = {"APCA-API-KEY-ID": os.environ.get("APCA_API_KEY_ID", ""), "APCA-API-SECRET-KEY": os.environ.get("APCA_API_SECRET_KEY", "")}
T0 = time.time()
RATE = float(os.environ.get("RATE_PER_MIN", "150")); _last = [0.0]; CALLS = [0]
BS = 1 if os.environ.get("BARMIN") == "1" else 5; NB = 390 // BS; BARKEY = "m1day" if BS == 1 else "m5day"   # Nov 29: BARMIN=1 -> 1-minute bars (R2 alpaca/m1day)
def get(url):
    for i in range(10):
        w = 60.0 / RATE - (time.time() - _last[0])
        if w > 0: time.sleep(w)
        _last[0] = time.time(); CALLS[0] += 1
        try: return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=H), timeout=120))
        except urllib.error.HTTPError as e:
            if e.code == 429: time.sleep(min(120, 15 * (i + 1))); continue
            if e.code in (400, 403, 404, 422): print("HTTP", e.code, e.read()[:200], flush=True); return None
            time.sleep(5 * (i + 1))
        except Exception: time.sleep(3 * (i + 1))
    return None
def mins(t): return t.hour * 60 + t.minute
def fetch_day(day, syms):
    a = datetime.fromisoformat(day + "T09:30:00").replace(tzinfo=ET).astimezone(UTC); b = datetime.fromisoformat(day + "T16:00:00").replace(tzinfo=ET).astimezone(UTC)
    out, syms = {}, sorted(syms)
    for i in range(0, len(syms), 100):
        p = {"symbols": ",".join(syms[i:i + 100]), "timeframe": f"{BS}Min", "start": a.strftime("%Y-%m-%dT%H:%M:%SZ"), "end": b.strftime("%Y-%m-%dT%H:%M:%SZ"),
             "adjustment": "raw", "feed": "sip", "limit": "10000"}; tok = None
        while True:
            if tok: p["page_token"] = tok
            js = get("https://data.alpaca.markets/v2/stocks/bars?" + urllib.parse.urlencode(p))
            if not js: break
            for s, bars in (js.get("bars") or {}).items():
                for x in bars:
                    m = mins(datetime.fromisoformat(x["t"].replace("Z", "+00:00")).astimezone(ET))
                    if 570 <= m < 960:
                        out.setdefault(s, [None] * NB)[(m - 570) // BS] = round(x["c"], 4)
                        if BS == 5: VOUT.setdefault(s, [0] * 78)[(m - 570) // 5] = int(x.get("v") or 0)
            tok = js.get("next_page_token")
            if not tok: break
    return out
VOUT = {}
# FETCH_VOL=1: download-only job - 5-minute VOLUME for the same stock-days into R2 (alpaca/m5vol/<YYYY-MM>), for a fair
# intraday volume filter later (only the volume known at that time of day). Shares the Alpaca limit with other jobs: run slower.
if os.environ.get("FETCH_VOL") == "1":
    def fetch_vol(day, syms):
        a = datetime.fromisoformat(day + "T09:30:00").replace(tzinfo=ET).astimezone(UTC); b = datetime.fromisoformat(day + "T16:00:00").replace(tzinfo=ET).astimezone(UTC)
        out, syms = {}, sorted(syms)
        for i in range(0, len(syms), 100):
            p = {"symbols": ",".join(syms[i:i + 100]), "timeframe": "5Min", "start": a.strftime("%Y-%m-%dT%H:%M:%SZ"), "end": b.strftime("%Y-%m-%dT%H:%M:%SZ"), "adjustment": "raw", "feed": "sip", "limit": "10000"}; tok = None
            while True:
                if tok: p["page_token"] = tok
                js = get("https://data.alpaca.markets/v2/stocks/bars?" + urllib.parse.urlencode(p))
                if not js: break
                for s_, bars in (js.get("bars") or {}).items():
                    for x in bars:
                        m = mins(datetime.fromisoformat(x["t"].replace("Z", "+00:00")).astimezone(ET))
                        if 570 <= m < 960: out.setdefault(s_, [0] * 78)[(m - 570) // 5] = int(x.get("v") or 0)
                tok = js.get("next_page_token")
                if not tok: break
        return out
    fetched = 0
    for mo in sorted({d[:7] for d in ds[tr0:]}):
        cache = r2cache.load(f"alpaca/m5vol/{mo}.json.gz") or {}; changed = False
        for t in [t for t in range(tr0, D) if ds[t][:7] == mo]:
            day = ds[t]; have = cache.get(day, {}); none = set(have.get("_none", []))
            want = {asym(x) for x in need[t] if not x.startswith("ETF:")}
            miss = [x for x in want if x not in have and x not in none]
            if miss:
                got = fetch_vol(day, miss); fetched += 1; have.update(got); have["_none"] = sorted(none | {x for x in miss if x not in got}); cache[day] = have; changed = True
        if changed: r2cache.save(f"alpaca/m5vol/{mo}.json.gz", cache)
        print(mo, "volume days fetched", fetched, "calls", CALLS[0], flush=True)
    print("volume download done", flush=True); raise SystemExit(0)
BARS = {}
if DRY:
    rng = np.random.default_rng(9)
    for t in range(tr0, D):
        BARS[ds[t]] = {}
        for s in need[t]:
            w = np.cumsum(rng.normal(0, 0.003 * np.sqrt(BS / 5), NB)); bridge = w - np.arange(1, NB + 1) / NB * w[-1]          # pinned to the close at 16:00
            BARS[ds[t]][s.replace("ETF:", "")] = (100 * np.exp(bridge)).astype(np.float32)
else:
    fetched = 0
    for mo in sorted({d[:7] for d in ds[tr0:]}):
        cache = r2cache.load(f"alpaca/{BARKEY}/{mo}.json.gz") or {}; changed = False; vnew = {}
        for t in [t for t in range(tr0, D) if ds[t][:7] == mo]:
            day = ds[t]; have = cache.get(day, {}); none = set(have.get("_none", []))
            want = {asym(s) if not s.startswith("ETF:") else s[4:] for s in need[t]}
            miss = [s for s in want if s not in have and s not in none]
            if miss:
                VOUT.clear(); got = fetch_day(day, miss); fetched += 1; have.update(got); have["_none"] = sorted(none | {s for s in miss if s not in got}); cache[day] = have; changed = True
                if VOUT: vnew[day] = dict(VOUT)
            BARS[day] = {k: np.array([np.nan if v is None else v for v in arr], dtype=np.float32) for k, arr in have.items() if k != "_none" and isinstance(arr, list) and len(arr) == NB}
        if changed: r2cache.save(f"alpaca/{BARKEY}/{mo}.json.gz", cache)
        if vnew:
            vc = r2cache.load(f"alpaca/m5vol/{mo}.json.gz") or {}
            for day, h in vnew.items(): vc.setdefault(day, {}).update(h)
            r2cache.save(f"alpaca/m5vol/{mo}.json.gz", vc)
        print(mo, "days fetched", fetched, "calls", CALLS[0], flush=True)
        if os.environ.get("FETCH_ONLY") == "1" and time.time() - T0 > float(os.environ.get("FETCH_MAX_MIN", "330")) * 60: print("time limit: stopping the download here, re-run to continue", flush=True); raise SystemExit(0)
    if os.environ.get("FETCH_ONLY") == "1": print(f"{BS}-minute download done", flush=True); raise SystemExit(0)
# ---------------- prices on the adjusted scale: px(t, key, minute) = price at that clock time; fill = close of the next 5-min bar
RAWC = S.RAW[S.tick].values; BAD = [0, 0]; SER = {}
def series(t, key, adj_close, raw_close):
    k = (t, key)
    if k in SER: return SER[k]
    BAD[1] += 1
    bars = BARS.get(ds[t], {}).get(key)
    if bars is None or not np.isfinite(adj_close): BAD[0] += 1; SER[k] = None; return None
    ok = np.isfinite(bars)
    if ok.sum() < 10: BAD[0] += 1; SER[k] = None; return None
    m = (570 + BS + BS * np.flatnonzero(ok)).astype(np.int32); c = bars[ok].astype(np.float64); last = c[-1]   # m = bar END minute
    if not DRY and raw_close is not None and np.isfinite(raw_close) and raw_close > 0 and abs(last / raw_close - 1) > 0.03: BAD[0] += 1; SER[k] = None; return None
    c = c * adj_close / last
    SER[k] = (m, c); return SER[k]
FINC = {}
def fin_of(t):
    """the 3:45 decision minute: 15 minutes before the day's last SPY bar ends (half-days close at 13:00)"""
    if t in FINC: return FINC[t]
    b = BARS.get(ds[t], {}).get("SPY"); f = 945
    if b is not None and np.isfinite(b).sum() >= 10:
        end = 570 + BS + BS * int(np.flatnonzero(np.isfinite(b))[-1])
        if end <= 900: f = end - 15
    FINC[t] = f; return f
def ratio_at(t, sym, T):
    """price at clock time T / the day's last 5-minute close, from raw bars (None if missing or odd)"""
    b = BARS.get(ds[t], {}).get(sym)
    if b is None: return None
    ok = np.flatnonzero(np.isfinite(b))
    if len(ok) < 10: return None
    m = 570 + BS + BS * ok; i = np.searchsorted(m, T, side="right") - 1
    if i < 0: return None
    r = float(b[ok[i]] / b[ok[-1]]); return r if 0.85 < r < 1.15 else None
PSTAT = [0, 0, 0]   # parking value lookups: own ETF bars, SPY bars as stand-in, straight line
def park_f(t, held, T):
    """value at clock time T of 1 dollar parked at yesterday's close (equals 1 + the day's return at the decision time's close)"""
    if held == "CASH": return 1.0
    r = S.CLR[t] if held == "SPY" else S.BOND_R[t]
    if T >= 960: return 1 + r
    sym = (S.CL_POS[t] if held == "SPY" else "IEF")
    q = ratio_at(t, sym, T)
    if q is not None: PSTAT[0] += 1; return (1 + r) * q
    if held == "SPY" and (q := ratio_at(t, "SPY", T)) is not None: PSTAT[1] += 1; return (1 + r) * q
    PSTAT[2] += 1; return 1 + r * max(0, T - 570) / 390
def px_at(t, kind, j, minute, fill=False):
    adj = (S.S_C if kind != "E" else S.E_C)[t, j]
    s = series(t, asym(S.tick[j]) if kind != "E" else S.EN[j], adj, RAWC[t, j] if kind != "E" else None)
    if s is None: return adj if minute >= fin_of(t) else None
    m, c = s
    if fill:
        i = np.searchsorted(m, minute + BS)                             # first bar ending at or after minute + bar size (the next bar's close)
        return float(c[min(i, len(c) - 1)])
    i = np.searchsorted(m, minute, side="right") - 1
    return float(c[i]) if i >= 0 else None
VOLOK = (np.nan_to_num(S.vr.values, nan=9) <= 2.0) & (np.nan_to_num(RAWC, nan=0) >= 5) & S.M.values
# FAIR_VOL=1: the volume filter uses only what is known at that moment, exactly like the live bot: today's volume so far
# (5-minute bars from R2 alpaca/m5vol) scaled to a full day with the live bot's intraday curve, averaged with the 4 prior days,
# over the 50 days before them. Price/membership checks unchanged.
FAIR = os.environ.get("FAIR_VOL") == "1"
VOL_CURVE = [(570, 0), (600, 0.12), (660, 0.25), (720, 0.35), (780, 0.43), (840, 0.52), (900, 0.64), (930, 0.74), (960, 1)]
def vol_fraction(m):
    if m <= 570: return 0.0
    if m >= 960: return 1.0
    for (m0, f0), (m1, f1) in zip(VOL_CURVE, VOL_CURVE[1:]):
        if m <= m1: return f0 + (f1 - f0) * (m - m0) / (m1 - m0)
    return 1.0
VRAW = S.VOLM[S.tick].values; VB = {}; VSTAT = [0, 0, 0]       # [checked, used today's volume so far, no intraday volume -> full-day filter]
if FAIR and not DRY:
    for mo in sorted({d[:7] for d in ds[tr0:]}):
        c = r2cache.load(f"alpaca/m5vol/{mo}.json.gz") or {}
        for day, h in c.items(): VB[day] = {k: np.array(v, dtype=np.float64) for k, v in h.items() if k != "_none" and isinstance(v, list) and len(v) == 78}
    print("fair volume: days with 5-minute volume", len(VB), flush=True)
def vol_ratio(t, j, T):
    """5-day volume / prior 50-day volume as known at minute T (FAIR) or for the full day; None = not known yet (live skips the filter)."""
    full = float(np.nan_to_num(S.vr.values[t, j], nan=9))
    if not FAIR: return full
    v = VB.get(ds[t], {}).get(asym(S.tick[j]))
    if v is None: VSTAT[2] += 1; return full
    so_far = v[: max(0, (T - 570) // 5)].sum(); fr = vol_fraction(T)
    if fr < 0.2 or so_far <= 0: return full if T >= fin_of(t) else None
    VSTAT[1] += 1
    prior = VRAW[t - 54:t, j]
    if len(prior) < 54 or not np.isfinite(prior).all(): return None
    base = prior[:50].mean(); recent = (prior[-4:].sum() + so_far / fr) / 5
    return 0.0 if base <= 0 else recent / base
def vol_ok(t, j, T, cut=2.0):
    if not FAIR: return bool(VOLOK[t, j]) and np.nan_to_num(S.vr.values[t, j], nan=9) <= cut
    if not ((np.nan_to_num(RAWC[t, j], nan=0) >= 5) and S.M.values[t, j]): return False
    VSTAT[0] += 1; r = vol_ratio(t, j, T)
    return r is None or r <= cut
def run(exit_mode="base", n=15, x=0.03, y=0.01, intraday_buy=False, bn=15, seed=1, no_rebuy=False, etf=False, bond=False, cs=0.0005, ce=0.0002, cp=0.0005, same_day=False, sd_x=None, sd_cap=None, dip=0.10, slots=10, w=0.10, drift=0, dth=0.05, dhold=60, mhs=5, vcut=2.0, vhalf=None, xn=None, fin_off=0, wmul=None, skip=None, sect=None, sect_lag=None, smul=1.5, wfin_only=False, tlog=None, qskip=None, qskip_lag=None, sd_win=5, open_exit=None, oe_T=575, cool_days=None, cool_min=0.0, cf=None, rank=None, cfc=None, rskip=None, limit_k=None, limit_ref="low", lim_stats=None, buy_start=600, buy_end=None, tma=200, max_new=None):
    """wmul/skip/sect (Nov 28, v3.3): per stock-day size multiplier (12-month strength), skip mask (earnings 8-K window), sector-wide
    dip mask (close-based for the 3:45 step; sect_lag = previous-close version for buys during the day, no look-ahead) -> x smul."""
    cash, pos, curve, held_park, trades = 1.0, [], np.ones(D), "CASH", []
    prng = np.random.default_rng(seed)
    early_sells = [0]; early_buys = [0]; DT = []          # DT = days with a same-day sell (day trade)
    LOSSI = {}                                             # Nov 29: (kind, j) -> day of the last losing sale (no re-buy for cool_days)
    LIMP = []                                              # Dec 4: next-day limit buys placed at the 3:45 step: (j, limit price)
    for t in range(tr0, D):
        today_lim, LIMP = LIMP, []
        want = "SPY" if S.park_on[t] else ("IEF" if bond and S.BOND_OK[t] else "CASH")
        if want != held_park: cash *= 1 - cp * ((held_park != "CASH") + (want != "CASH")); held_park = want
        cu = cash; FIN = fin_of(t) - fin_off            # cu = idle money in 'yesterday's close' units; worth cu * park_f(t, held_park, T) at time T
        for p in pos: p["ref"] = (S.S_C if p["k"] != "E" else S.E_C)[t - 1, p["j"]]; p["armed"] = False; p["hi"] = 0.0
        sold_today = set()
        nb_today = 0                                    # Dec 12: new stock dip buys so far today (max_new cap)
        checks = list(range(600, FIN, xn)) if (xn and exit_mode in ("target", "trail", "give")) else \
                 list(range(575, FIN, 5)) if exit_mode in ("target", "lock", "placebo", "trail", "give") or (exit_mode == "check" and n == 5) else \
                 (list(range(570 + n, FIN, n)) if exit_mode == "check" else [])
        buy_checks = [m for m in range(600, FIN, bn) if m >= buy_start and (buy_end is None or m < buy_end)] if intraday_buy else []   # Dec 4: buy window
        times = sorted(set(checks) | set(buy_checks) | {FIN} | ({oe_T} if open_exit else set()) | (set(range(575, FIN, 5)) if today_lim else set()))
        t_first = times[0] if times else None
        spy5_ref = S.SP[t - 5]
        for T in times:
            final = T == FIN; pf = park_f(t, held_park, T)
            # exits
            keep = []
            for p in pos:
                Cx = S.S_C if p["k"] != "E" else S.E_C; j = p["j"]; age = t - p["d"]; mh = mhs if p["k"] == "S" else 10
                if p["k"] == "D":
                    if not (final and age >= dhold): keep.append(p); continue
                    f = S.S_C[t, j]; f = f if np.isfinite(f) else p["ref"]
                    cu += p["v"] * (f / p["ref"]) * (1 - cs) / pf; trades.append(f / p["px"] - 1 - 2 * cs); continue
                now = px_at(t, p["k"], j, T)
                sd = age < 1 and same_day and exit_mode in ("target", "trail", "give") and not final and T in checks and p["d"] == t
                if sd and sd_cap is not None and sum(1 for d_ in DT if d_ > t - sd_win) >= sd_cap: sd = False
                if now is None or (age < 1 and not sd): keep.append(p); continue
                m5 = np.mean(np.r_[Cx[t - 4:t, j], now]); out = False
                if final: out = now > m5 or age >= mh
                elif open_exit is not None and T == oe_T:      # Nov 29 idea 1: sell at the morning check (held 1+ day) if the bounce already came overnight
                    om, th = open_exit
                    out = (now > m5) if om == "bounce" else (now >= p["px"] * (1 + th)) if om == "up" else (np.isfinite(Cx[t - 1, j]) and now >= Cx[t - 1, j] * (1 + th))
                elif T in checks:
                    if exit_mode == "check": out = now > m5
                    elif exit_mode == "target": out = p["k"] != "D" and now >= p["px"] * (1 + (sd_x if age < 1 and sd_x is not None else x))
                    elif exit_mode == "trail":           # Nov 24: arm at +x over the buy price, then sell once it is y below the highest check price (kept across days)
                        if p["k"] != "D" and now >= p["px"] * (1 + x): p["t_arm"] = True
                        if p.get("t_arm"): p["t_hi"] = max(p.get("t_hi", 0.0), now); out = now <= p["t_hi"] * (1 - y)
                    elif exit_mode == "give":            # Nov 29: arm once the gain reaches +x, then sell when the gain falls to (1 - y) x its highest (give back y of the profit)
                        if p["k"] != "D" and now >= p["px"] * (1 + x): p["t_arm"] = True
                        if p.get("t_arm"):
                            p["t_hi"] = max(p.get("t_hi", 0.0), now); pk = p["t_hi"] / p["px"] - 1; out = now / p["px"] - 1 <= pk * (1 - y)
                    elif exit_mode == "placebo": out = prng.random() < 1 / 74 * 1.3     # sells at a random time of day, about as often as 'check'
                    elif exit_mode == "lock":
                        if now > m5: p["armed"] = True
                        if p["armed"]:
                            p["hi"] = max(p["hi"], now); out = now < m5 or now < p["hi"] * (1 - y)
                if out:
                    f = px_at(t, p["k"], j, T, fill=True)
                    f = f if f is not None and np.isfinite(f) else Cx[t, j]
                    c = cs if p["k"] != "E" else ce
                    cu += p["v"] * (f / p["ref"]) * (1 - c) / pf; trades.append(f / p["px"] - 1 - 2 * c)
                    if tlog is not None and "a0" in p:
                        d0 = p["d"]; Ox = S.S_O if p["k"] != "E" else S.E_O
                        tlog.append((p["k"], int(j), int(d0), int(t), float(p["a0"]), float(p["e0"]), float(trades[-1]), float(p["px"]), float(Cx[d0, j]), float(Ox[d0 + 1, j]) if d0 + 1 < D else np.nan, float(f), float(Cx[t, j]), bool(p["fin"]), bool(final)))
                    if not final: early_sells[0] += 1
                    if age < 1: DT.append(t)
                    sold_today.add((p["k"], j))
                    if cool_days and trades[-1] < -cool_min: LOSSI[(p["k"], j)] = t
                else: keep.append(p)
            pos = keep
            if today_lim:                                  # Dec 4: next-day limit buys - filled when a 5-minute bar closes at or below the limit
                held_ = {(p["k"], p["j"]) for p in pos}; eqn = cu * pf + sum(p["v"] for p in pos)
                for item in list(today_lim):
                    j, lim = item
                    if ("S", j) in held_ or ("D", j) in held_: today_lim.remove(item); continue
                    nw = px_at(t, "S", j, T)
                    if nw is None or nw > lim: continue
                    if sum(1 for q in pos if q["k"] != "D") >= slots: continue
                    fp = nw if T == t_first else lim; a = min(w * eqn, cu * pf)
                    if a < 0.02 * eqn: continue
                    cu -= a / pf; pos.append({"k": "S", "j": j, "d": t, "px": fp, "v": a * (1 - cs), "ref": fp, "armed": False, "hi": 0.0, "a0": a, "e0": eqn, "fin": False})
                    held_.add(("S", j)); today_lim.remove(item)
                    if lim_stats is not None: lim_stats[1] += 1
            # entries (3:45 always; intraday every 15 minutes if on)
            if final or T in buy_checks:
                spys = series(t, "SPY", S.SP[t], S.RAW["SPY"].values[t]); spx = (float(spys[1][np.searchsorted(spys[0], T, side='right') - 1]) if spys is not None and np.searchsorted(spys[0], T, side='right') > 0 else (S.SP[t] if final else None))
                if spx is None: continue
                spy5 = spx / spy5_ref - 1; held = {(p["k"], p["j"]) for p in pos} | (sold_today if no_rebuy else set())
                eq_now = cu * pf + sum(p["v"] for p in pos)
                cand = []
                for j in np.flatnonzero(NEAR[t] & (S.M.values[t] if FAIR else VOLOK[t])):
                    if (FAIR or vcut < 2.0) and not vol_ok(t, j, T, vcut): continue
                    if ("S", j) in held or ("D", j) in held: continue
                    now = px_at(t, "S", j, T)
                    if now is None: continue
                    g5 = now / S.S_C[t - 5, j] - 1 - spy5
                    if skip is not None and skip[t, j]: continue
                    if qskip is not None and (final or qskip_lag is not None) and (qskip if final else qskip_lag)[t, j]: continue   # Nov 28: dip quality score (lagged facts during the day)
                    if g5 <= -dip and now > np.mean(np.r_[S.S_C[t - (tma - 1):t, j], now]):
                        if cf is not None or rskip is not None:          # Dec 4: Connors-style entry filters (only facts known at time T)
                            if cfc is not None: cfc[0] += 1
                            keep_ = (prng.random() >= rskip) if rskip is not None else cf(t, j, now, T)
                            if not keep_:
                                if cfc is not None: cfc[1] += 1
                                continue
                        cand.append((rank(t, j, now, T, g5) if rank is not None else g5, "S", j))
                cand.sort(key=lambda z: z[0])
                ce_ = []
                if etf:
                    for j in np.flatnonzero(NEARE[t]):
                        if ("E", j) in held: continue
                        now = px_at(t, "E", j, T)
                        if now is not None and now / S.E_C[t - 5, j] - 1 <= -0.05 and now > np.mean(np.r_[S.E_C[t - 199:t, j], now]): ce_.append((now / S.E_C[t - 5, j] - 1, "E", j))
                    ce_.sort(key=lambda z: z[0])
                if final and limit_k is not None:          # Dec 4: the 3:45 stock dips become limit orders for tomorrow instead of buys now
                    for _, k, j in cand[: 2 * slots]:
                        s_ = series(t, asym(S.tick[j]), S.S_C[t, j], RAWC[t, j]); now_ = px_at(t, "S", j, T)
                        lo_ = float(np.min(s_[1][: np.searchsorted(s_[0], T, side="right")])) if (s_ is not None and limit_ref == "low") else (now_ if now_ is not None else S.S_C[t, j])
                        LIMP.append((j, lo_ * (1 - limit_k)))
                        if lim_stats is not None: lim_stats[0] += 1
                    cand = []
                for _, k, j in cand + ce_:
                    if sum(1 for q in pos if q["k"] != "D") >= slots: break
                    if cool_days and (k, j) in LOSSI and int((DNX[t] - DNX[LOSSI[(k, j)]]).astype(int)) <= cool_days: continue
                    if max_new is not None and k == "S" and nb_today >= max_new: continue
                    f = px_at(t, k, j, T, fill=True)
                    if f is None or not np.isfinite(f) or f <= 0: continue
                    hv = vhalf is not None and k == "S" and (lambda r_: r_ is not None and r_ > vhalf)(vol_ratio(t, j, T))   # busy dip: half size
                    mu = 1.0
                    if wmul is not None and k == "S" and (final or not wfin_only):
                        sx = sect if final else sect_lag
                        mu = wmul[t, j] * (smul if sx is not None and sx[t, j] else 1.0)
                    a = min(w * eq_now * (0.5 if hv else 1.0) * mu, cu * pf); c = cs if k == "S" else ce
                    if a < 0.02 * eq_now: break
                    cu -= a / pf; pos.append({"k": k, "j": j, "d": t, "px": f, "v": a * (1 - c), "ref": f, "armed": False, "hi": 0.0, "a0": a, "e0": eq_now, "fin": final}); held.add((k, j))
                    if not final: early_buys[0] += 1
                    if k == "S": nb_today += 1
                if final and drift:                                  # earnings drift (v3.1): extra slots, bought at the 3:45 step on the reaction day
                    for j in sorted(np.flatnonzero(np.nan_to_num(S.RXC[t], nan=-1) >= dth), key=lambda j: -S.RXC[t, j]):
                        if sum(1 for q in pos if q["k"] == "D") >= drift: break
                        if ("D", j) in held or ("S", j) in held: continue
                        f = px_at(t, "S", j, T, fill=True)
                        if f is None or not np.isfinite(f) or f <= 0: continue
                        a = min(0.10 * eq_now, cu * pf)
                        if a < 0.02 * eq_now: break
                        cu -= a / pf; pos.append({"k": "D", "j": j, "d": t, "px": f, "v": a * (1 - cs), "ref": f, "armed": False, "hi": 0.0}); held.add(("D", j))
        cash = cu * park_f(t, held_park, 960)
        for p in pos:                                                    # mark to the close
            Cx = S.S_C if p["k"] != "E" else S.E_C; p["v"] *= Cx[t, p["j"]] / p["ref"]; p["ref"] = Cx[t, p["j"]]
        curve[t] = cash + sum(p["v"] for p in pos)
    ix = np.arange(tr0, D); cv = curve[ix] / curve[tr0 - 1]; y_ = len(ix) / 252
    globals()["LASTCV"] = pd.Series(cv, index=pd.DatetimeIndex(dn[ix]))
    _dr = np.diff(np.r_[1.0, cv]) / np.r_[1.0, cv][:-1]   # Dec 5: Sharpe (daily returns, no risk-free rate, x sqrt 252)
    o = {"per_year_pct": round((cv[-1] ** (1 / y_) - 1) * 100, 1), "worst_drop_pct": round(float((cv / np.maximum.accumulate(cv) - 1).min()) * 100, 1), "sharpe": round(float(_dr.mean() / _dr.std() * np.sqrt(252)), 2),
         "trades_per_month": round(len(trades) / (y_ * 12), 1), "avg_trade_pct": round(float(np.mean(trades)) * 100, 2) if trades else None,
         "win_pct": round(float(np.mean(np.array(trades) > 0)) * 100) if trades else None,
         "sold_during_day_per_month": round(early_sells[0] / (y_ * 12), 1), "same_day_sells_per_month": round(len(DT) / (y_ * 12), 2), "bought_during_day_per_month": round(early_buys[0] / (y_ * 12), 1)}
    for name, a_, b_ in (("2016-2020", "2016-01-01", "2021-01-01"), ("2021-2026", "2021-01-01", "2100-01-01")):
        jj = np.flatnonzero((dn[ix] >= np.datetime64(a_)) & (dn[ix] < np.datetime64(b_)))
        if len(jj) == 0: o[name] = None; continue
        c2 = cv[jj] / (cv[jj[0] - 1] if jj[0] > 0 else 1); o[name] = round((c2[-1] ** (252 / len(jj)) - 1) * 100, 1)
    yrs = pd.Series(cv, index=pd.DatetimeIndex(dn[ix])).resample("YE").last(); prev = np.r_[1.0, yrs.values[:-1]]
    o["years"] = {str(k.year): round((v / p_ - 1) * 100, 1) for k, v, p_ in zip(yrs.index, yrs.values, prev)}
    if tlog is not None:
        mo = pd.Series(cv, index=pd.DatetimeIndex(dn[ix])).resample("ME").last(); o["_months"] = {str(k)[:7]: float(v) for k, v in (mo / mo.shift(1).fillna(1.0) - 1).items()}
    return o
V = []
for bot, kw in (("Robinhood rules", {}), ("v3.0", dict(etf=True, bond=True))):
    V += [(f"{bot} | base: 3:45 only", dict(**kw)), (f"{bot} | base, 0.10% per side", dict(cs=0.001, ce=0.0004, **kw)),
          (f"{bot} | PLACEBO: sell at a random time of day", dict(exit_mode="placebo", **kw))]
    for bn in (15, 30, 60): V.append((f"{bot} | buy dips during the day, every {bn} min", dict(intraday_buy=True, bn=bn, **kw)))
    V.append((f"{bot} | buy during the day (15 min), 0.10% per side", dict(intraday_buy=True, bn=15, cs=0.001, ce=0.0004, **kw)))
    for x in (0.05, 0.07, 0.10): V.append((f"{bot} | profit target +{int(x*100)}%", dict(exit_mode="target", x=x, **kw)))
    for x in (0.05, 0.07): V.append((f"{bot} | buy during the day (15 min) + target +{int(x*100)}%", dict(intraday_buy=True, bn=15, exit_mode="target", x=x, **kw)))
    V.append((f"{bot} | buy during the day (15 min) + target +5%, 0.10% per side", dict(intraday_buy=True, bn=15, exit_mode="target", x=0.05, cs=0.001, ce=0.0004, **kw)))
if os.environ.get("SAME_DAY") == "1":                   # Nov 19: same-day selling (margin accounts: no day-trade limit since Jun 4 2026)
    V = []
    for bot, kw in (("Robinhood rules", {}), ("v3.0", dict(etf=True, bond=True))):
        b = dict(intraday_buy=True, bn=15, exit_mode="target", x=0.05, **kw)
        V += [(f"{bot} | v3.2 rules (no same-day sells)", b),
              (f"{bot} | + same-day +5% sells, unlimited", dict(same_day=True, **b)),
              (f"{bot} | + same-day +5% sells, max 3 per 5 days", dict(same_day=True, sd_cap=3, **b)),
              (f"{bot} | + same-day +3% sells, unlimited", dict(same_day=True, sd_x=0.03, **b)),
              (f"{bot} | + same-day +5%, no rebuy same day", dict(same_day=True, no_rebuy=True, **b)),
              (f"{bot} | + same-day +5% sells, 0.10% per side", dict(same_day=True, cs=0.001, ce=0.0004, **b)),
              (f"{bot} | v3.2 rules, 0.10% per side", dict(cs=0.001, ce=0.0004, **b))]
if os.environ.get("COMBO") == "1":                      # Nov 19: v3.1 + v3.2 together, slot count/size, dip size - all on the v3.2 rules
    b = dict(etf=True, bond=True); i32 = dict(intraday_buy=True, bn=15, exit_mode="target", x=0.05, **b)
    V = [("v3.0 | 3:45 only", b), ("v3.1 = v3.0 + 2 drift slots (3:45 only)", dict(drift=2, **b)),
         ("v3.2", i32), ("v3.2 + 2 drift slots", dict(drift=2, **i32)), ("v3.2 + 3 drift slots", dict(drift=3, **i32)),
         ("v3.2 + 2 drift slots, 0.10% per side", dict(drift=2, cs=0.001, ce=0.0004, **i32)), ("v3.2, 0.10% per side", dict(cs=0.001, ce=0.0004, **i32)),
         ("v3.2 | 8 slots x 12.5%", dict(slots=8, w=0.125, **i32)), ("v3.2 | 12 slots x 8.3%", dict(slots=12, w=1 / 12, **i32)),
         ("v3.2 | 15 slots x 6.7%", dict(slots=15, w=1 / 15, **i32)), ("v3.2 | 12 slots x 10% (more invested)", dict(slots=12, w=0.10, **i32)),
         ("v3.2 | dip 9%", dict(dip=0.09, **i32)), ("v3.2 | dip 11%", dict(dip=0.11, **i32)), ("v3.2 | dip 12%", dict(dip=0.12, **i32))]
if os.environ.get("TIMING") == "1":                     # Nov 24: time of the daily final step (buys + 5-day-average sells), 3:15 / 3:30 / 3:45 (today) / 3:55
    V = []
    for bot, kw in (("v3.0 (one daily run)", dict(etf=True, bond=True)), ("v3.2 live-exact", dict(etf=True, bond=True, intraday_buy=True, bn=15, exit_mode="target", x=0.05, xn=15))):
        for off, lbl in ((30, "3:15"), (15, "3:30"), (0, "3:45 (today)"), (-10, "3:55")): V.append((f"{bot} | daily step at {lbl}", dict(fin_off=off, **kw)))
if os.environ.get("WF") == "1":                         # Nov 24: walk-forward grid for v3.2 (live-exact: target checks every 15 min from 10:00)
    V = [(f"v3.2 | dip {int(dp*100)}% | target +{int(x*100)}%", dict(etf=True, bond=True, intraday_buy=True, bn=15, exit_mode="target", x=x, xn=15, dip=dp))
         for dp in (0.08, 0.10, 0.12) for x in (0.03, 0.05, 0.07)]
if os.environ.get("TRAIL") == "1":                      # Nov 24: trailing stop vs fixed +5% target, v3.2 (live: checks every 15 min from 10:00)
    b = dict(etf=True, bond=True); i15 = dict(intraday_buy=True, bn=15, **b); i5 = dict(intraday_buy=True, bn=5, **b)
    V = [("v3.0 (3:45 only)", dict(**b)),
         ("v3.2 live: target +5%, checks every 15 min from 10:00", dict(exit_mode="target", x=0.05, xn=15, **i15)),
         ("v3.2 target +5%, checks every 5 min from 10:00", dict(exit_mode="target", x=0.05, xn=5, **i15)),
         ("v3.2 old replay: target +5%, every 5 min from 9:35", dict(exit_mode="target", x=0.05, **i15))]
    for arm, y in ((0.05, 0.01), (0.05, 0.02), (0.03, 0.01), (0.07, 0.02)):
        for xn in (15, 5):
            V.append((f"v3.2 trailing: arm +{int(arm*100)}%, sell {int(y*100)}% below high, every {xn} min", dict(exit_mode="trail", x=arm, y=y, xn=xn, **i15)))
    V.append(("v3.2 trailing +5% / 1%, every 5 min, buys every 5 min too", dict(exit_mode="trail", x=0.05, y=0.01, xn=5, **i5)))
if os.environ.get("EX3") == "1":                         # Nov 29 idea 1: overnight bounce exit (sell at the morning check instead of waiting)
    b = dict(etf=True, bond=True, intraday_buy=True, bn=15, exit_mode="target", x=0.05, xn=15); C2 = dict(cs=0.001, ce=0.0004)
    V = [("LIVE v3.2 (+5% target, checks every 15 min)", b)]
    for oT, lab in ((575, "9:35"), (585, "9:45"), (600, "10:00")):
        V.append((f"+ sell at {lab} if above its 5-day average", dict(open_exit=("bounce", 0), oe_T=oT, **b)))
    for th in (0.0, 0.02, 0.03): V.append((f"+ sell at 9:35 if up {int(th*100)}%+ from the buy price", dict(open_exit=("up", th), **b)))
    for th in (0.01, 0.02): V.append((f"+ sell at 9:35 if it opened {int(th*100)}%+ above yesterday's close", dict(open_exit=("gap", th), **b)))
    V += [("LIVE v3.2 | 2x costs", dict(**b, **C2)), ("+ sell at 9:35 if above its 5-day average | 2x costs", dict(open_exit=("bounce", 0), **b, **C2)), ("+ sell at 9:35 if up 2%+ | 2x costs", dict(open_exit=("up", 0.02), **b, **C2)),
          ("v3.0 (3:45 only)", dict(etf=True, bond=True)), ("v3.0 + sell at 9:35 if above its 5-day average", dict(etf=True, bond=True, exit_mode="target", x=9.0, xn=15, open_exit=("bounce", 0)))]
if os.environ.get("EX2") in ("1", "M1"):                # Nov 29: profit-taking combos (Sai): give back 10-15% of the profit, same-day sells (max 3 per 5 days), rebuy same day
    b = dict(etf=True, bond=True, intraday_buy=True, bn=15); C2 = dict(cs=0.001, ce=0.0004)
    EXITS = [("target +5% (live)", dict(exit_mode="target", x=0.05)), ("trail: arm +5%, sell 2% below the high", dict(exit_mode="trail", x=0.05, y=0.02))]
    for arm in (0.02, 0.03, 0.05):
        for g in (0.10, 0.15): EXITS.append((f"give back {int(g*100)}% of the profit after +{int(arm*100)}%", dict(exit_mode="give", x=arm, y=g)))
    SD = [("hold 1+ day", {}), ("same-day sells max 3 per 5 days", dict(same_day=True, sd_cap=3)), ("same-day max 3 per 5 days, no rebuy that day", dict(same_day=True, sd_cap=3, no_rebuy=True))]
    if os.environ.get("EX2") == "1":                     # 5-minute bars: every exit x same-day mode, checks every 5 min (+ the live 15-min check)
        V = [("LIVE v3.2: target +5%, checks every 15 min", dict(exit_mode="target", x=0.05, xn=15, **b))]
        for en, ek in EXITS:
            for sn, sk in SD: V.append((f"{en} | {sn} | every 5 min", dict(xn=5, **ek, **sk, **b)))
        for en, ek in EXITS: V.append((f"{en} | same-day max 3 per 5 days | every 5 min | 2x costs", dict(xn=5, **ek, **SD[1][1], **b, **C2)))
        for en, ek in EXITS: V.append((f"{en} | same-day max 3 per MONTH (21 days) | every 5 min", dict(xn=5, **ek, same_day=True, sd_cap=3, sd_win=21, **b)))
        V += [("target +5% | same-day sells UNLIMITED | every 5 min", dict(xn=5, **EXITS[0][1], same_day=True, **b)), ("give back 15% after +3% | same-day UNLIMITED | every 5 min", dict(xn=5, **EXITS[4][1], same_day=True, **b))]
    else:                                                # 1-minute bars (BARMIN=1): the same rules checked every 1, 3, 5 and 15 minutes
        V = []
        for en, ek in EXITS:
            for xn in (1, 3, 5, 15): V.append((f"{en} | same-day max 3 per 5 days | every {xn} min", dict(xn=xn, **ek, **SD[1][1], **b)))
        for en, ek in EXITS: V.append((f"{en} | hold 1+ day | every 1 min", dict(xn=1, **ek, **b)))
        for en, ek in EXITS[:1] + EXITS[4:5]: V.append((f"{en} | same-day max 3 per 5 days | every 1 min | 2x costs", dict(xn=1, **ek, **SD[1][1], **b, **C2)))
        for en, ek in EXITS[:1] + EXITS[4:5]:
            for xn in (1, 5): V.append((f"{en} | same-day max 3 per DAY | every {xn} min", dict(xn=xn, **ek, same_day=True, sd_cap=3, sd_win=1, **b)))
DNX = np.array(ds, dtype="datetime64[D]")
if os.environ.get("V33") in ("1", "B", "T", "F", "Q", "C", "D", "E", "E2", "EB", "CF", "ON", "PM", "TS", "OV", "SM1", "SM2", "SM3", "SM4", "TR", "MH", "NW"):     # Nov 28: v3.3 = v3.2 + strength sizing 1.5x/0.5x + skip earnings dips + sector-wide dips 1.5x
    def v33_parts():
        Cs, Mv = S.Cs, S.M
        mom12 = Cs.shift(5) / Cs.shift(257) - 1; mr = np.nan_to_num(mom12.where(Mv).rank(axis=1, pct=True).values, nan=0.5)
        wm = np.where(mr >= 2 / 3, 1.5, np.where(mr <= 1 / 3, 0.5, 1.0))
        ITEMS = json.load(open("data/sec_8k_items.json"))["tickers"] if os.path.exists("data/sec_8k_items.json") else {}
        SIC = {t: (v.get("sic") or "")[:2] for t, v in json.load(open("data/sec_events_sic.json"))["tickers"].items()} if os.path.exists("data/sec_events_sic.json") else {}
        dstr = np.array(ds); earn = np.zeros(S.S_C.shape, bool)
        for j, tk in enumerate(S.tick):
            for d, mi, it in ITEMS.get(tk) or []:
                if not ({"2.02", "12"} & set((it or "").split(","))): continue
                i = int(np.searchsorted(dstr, d))
                if i >= len(dstr): continue
                if dstr[i] == d and mi is not None and mi > 15 * 60 + 45: i += 1
                earn[i:i + 5, j] = True
        r5 = np.vstack([np.full((5, len(S.tick)), np.nan), S.S_C[5:] / S.S_C[:-5] - 1]); r5l = np.vstack([np.full((1, len(S.tick)), np.nan), r5[:-1]])
        grp = {}
        for j, t_ in enumerate(S.tick):
            if SIC.get(t_): grp.setdefault(SIC[t_], []).append(j)
        gid = {j: np.array([x for x in grp[SIC[t_]] if x != j], dtype=int) for j, t_ in enumerate(S.tick) if SIC.get(t_)}
        sect = np.zeros(S.S_C.shape, bool); sectl = np.zeros(S.S_C.shape, bool); Mm = S.M.values
        for t, j in zip(*np.nonzero(NEAR)):
            if t < tr0 or j not in gid: continue
            g = gid[j]; g = g[Mm[t, g]]
            for arr, out in ((r5, sect), (r5l, sectl)):
                v = arr[t, g]; v = v[np.isfinite(v)]
                if len(v) >= 3 and np.median(v) <= -0.05: out[t, j] = True
        print("v3.3 parts: strong/weak share", round(float((wm[tr0:] == 1.5).mean()), 3), round(float((wm[tr0:] == 0.5).mean()), 3),
              "| earnings-window stock-days", int(earn[tr0:].sum()), "| sector-wide candidate days", int(sect[tr0:].sum()), "(lagged", int(sectl[tr0:].sum()), ")", "| 8-K tickers", len(ITEMS), "SIC", len(SIC), flush=True)
        return wm, earn, sect, sectl
    WM, EARN, SECT, SECTL = v33_parts()
    V32 = dict(etf=True, bond=True, intraday_buy=True, bn=15, exit_mode="target", x=0.05); V30 = dict(etf=True, bond=True)
    B33 = dict(wmul=WM, skip=EARN, sect=SECT, sect_lag=SECTL); C2 = dict(cs=0.001, ce=0.0004)
    def placebo(seed):                                   # same multipliers shuffled across stocks each day + random skips at the same daily rate
        r_ = np.random.default_rng(seed); wmp = r_.permuted(WM, axis=1); rate = EARN[tr0:].mean()
        return dict(wmul=wmp, skip=r_.random(EARN.shape) < rate, sect=r_.permuted(SECT, axis=1), sect_lag=r_.permuted(SECTL, axis=1))
    MODE33 = os.environ.get("V33")
    def wm_of(hi, lo): return np.where(WM == 1.5, hi, np.where(WM == 0.5, lo, 1.0))
    V = [("v3.2", V32), ("v3.3 = v3.2 + strength sizing + skip earnings dips + sector-wide 1.5x", {**V32, **B33}),
         ("v3.2 | 2x costs", {**V32, **C2}), ("v3.3 | 2x costs", {**V32, **B33, **C2}),
         ("v3.2 + strength sizing only", {**V32, "wmul": WM}), ("v3.2 + skip earnings dips only", {**V32, "skip": EARN}),
         ("v3.2 + sector-wide 1.5x only", {**V32, "wmul": np.ones_like(WM), "sect": SECT, "sect_lag": SECTL}),
         ("v3.0 | 3:45 only", V30), ("v3.0 + v3.3 changes | 3:45 only", {**V30, **B33}),
         ("PLACEBO v3.3 shuffled (seed 1)", {**V32, **placebo(1)}), ("PLACEBO v3.3 shuffled (seed 2)", {**V32, **placebo(2)})]
    if MODE33 == "B":   # job 2: gentler strength sizing (all with skip earnings + sector-wide 1.5x)
        E_ = dict(skip=EARN, sect=SECT, sect_lag=SECTL)
        V = [("v3.2", V32), ("v3.3 (1.5x / 0.5x)", {**V32, **B33})]
        for hi, lo in ((1.25, 0.75), (1.5, 0.75), (1.25, 1.0), (1.5, 1.0), (1.0, 0.75), (1.0, 0.5), (1.25, 0.5)):
            V.append((f"v3.3 sizing {hi}x / {lo}x", {**V32, **E_, "wmul": wm_of(hi, lo)}))
        V += [("v3.3 (1.5x / 0.5x), strength only at the 3:45 step", {**V32, **B33, "wfin_only": True}),
              ("v3.3 sizing 1.25x / 0.75x, strength only at the 3:45 step", {**V32, **E_, "wmul": wm_of(1.25, 0.75), "wfin_only": True}),
              ("v3.2 + skip earnings dips + sector-wide 1.5x (no strength)", {**V32, **E_, "wmul": np.ones_like(WM)}),
              ("v3.3 sizing 1.25x / 0.75x | 2x costs", {**V32, **E_, "wmul": wm_of(1.25, 0.75), **C2}), ("v3.3 (1.5x / 0.5x) | 2x costs", {**V32, **B33, **C2})]
    if MODE33 == "C":   # Nov 29: no re-buy for N days after a losing sale, on the live v3.2 rules (+ v3.3 / v3.3-lite)
        LITE_ = dict(skip=EARN, sect=SECT, sect_lag=SECTL, wmul=np.ones_like(WM))
        Rb = run(**V32); Rc = run(**V32, cool_days=31); qq = 1 - Rc["trades_per_month"] / max(Rb["trades_per_month"], 1e-9)
        print(f"31-day rule cut trades by {qq:.1%}; placebo skips random stock dips at about that rate", flush=True)
        def cplacebo(seed): r_ = np.random.default_rng(seed); return dict(skip=r_.random(S.S_C.shape) < qq * 1.15)
        V = [("v3.2", V32)] + [(f"v3.2 + no re-buy {d} days after a losing sale", {**V32, "cool_days": d}) for d in (14, 21, 31, 60)]
        V += [("v3.2 | 2x costs", {**V32, **C2}), ("v3.2 + no re-buy 31 days | 2x costs", {**V32, **C2, "cool_days": 31}),
              ("v3.3", {**V32, **B33}), ("v3.3 + no re-buy 31 days", {**V32, **B33, "cool_days": 31}),
              ("v3.3-lite", {**V32, **LITE_}), ("v3.3-lite + no re-buy 31 days", {**V32, **LITE_, "cool_days": 31})]
        V += [(f"PLACEBO v3.2 + random skips like the 31-day rule (seed {k_})", {**V32, **cplacebo(k_)}) for k_ in (1, 2, 3)]
    if MODE33 == "D":   # Nov 29: the cheaper version - no re-buy for N days only after a BIG loss (worse than -3% / -5% / -8%)
        LITE_ = dict(skip=EARN, sect=SECT, sect_lag=SECTL, wmul=np.ones_like(WM))
        Rb = run(**V32); Rc = run(**V32, cool_days=31, cool_min=0.05); qq = max(0.005, 1 - Rc["trades_per_month"] / max(Rb["trades_per_month"], 1e-9))
        print(f"31-day / -5% rule cut trades by {qq:.1%}; placebo skips random stock dips at about that rate", flush=True)
        def cplacebo(seed): r_ = np.random.default_rng(seed); return dict(skip=r_.random(S.S_C.shape) < qq * 1.15)
        V = [("v3.2", V32)]
        for d, m in ((31, 0.05), (31, 0.03), (31, 0.08), (14, 0.05), (60, 0.05)): V.append((f"v3.2 + no re-buy {d} days after a loss worse than -{int(m*100)}%", {**V32, "cool_days": d, "cool_min": m}))
        V += [("v3.2 | 2x costs", {**V32, **C2}), ("v3.2 + no re-buy 31 days after a loss worse than -5% | 2x costs", {**V32, **C2, "cool_days": 31, "cool_min": 0.05}),
              ("v3.3", {**V32, **B33}), ("v3.3 + no re-buy 31 days after a loss worse than -5%", {**V32, **B33, "cool_days": 31, "cool_min": 0.05}),
              ("v3.3-lite", {**V32, **LITE_}), ("v3.3-lite + no re-buy 31 days after a loss worse than -5%", {**V32, **LITE_, "cool_days": 31, "cool_min": 0.05})]
        V += [(f"PLACEBO v3.2 + random skips like the -5% rule (seed {k_})", {**V32, **cplacebo(k_)}) for k_ in (1, 2, 3)]
    if MODE33 in ("E", "E2", "EB", "TR", "MH", "NW"):   # Dec 3 (HRL fell 14% on earnings while held): skip buying a dip when the stock reports earnings during the hold
        ITe = json.load(open("data/sec_8k_items.json"))["tickers"] if os.path.exists("data/sec_8k_items.json") else {}
        dse = np.array(ds); ahead = {h: np.zeros(S.S_C.shape, bool) for h in (3, 5)}; nrep = 0
        for j, tk in enumerate(S.tick):
            for d, mi, it in ITe.get(tk) or []:
                if not ({"2.02", "12"} & set((it or "").split(","))): continue
                i = int(np.searchsorted(dse, d))
                if i >= len(dse): continue
                if dse[i] == d and mi is not None and mi > 15 * 60 + 45: i += 1   # after-close release -> the next day reacts
                nrep += 1
                for h, m in ahead.items(): m[max(0, i - h):i, j] = True          # buy days whose next h trading days include the reaction day
        print(f"earnings-ahead masks: {nrep} releases; stock-days marked: next 3 days {int(ahead[3][tr0:].sum())}, next 5 days {int(ahead[5][tr0:].sum())}", flush=True)
        rate5 = ahead[5][tr0:].mean()
        def eplacebo(seed): r_ = np.random.default_rng(seed); return dict(skip=r_.random(S.S_C.shape) < rate5)
        V = [("v3.2", V32), ("v3.2 + skip dips with earnings in the next 5 days (during the hold)", {**V32, "skip": ahead[5]}),
             ("v3.2 + skip dips with earnings in the next 3 days", {**V32, "skip": ahead[3]}),
             ("v3.2 + skip earnings ahead (5 days) + skip earnings dips", {**V32, "skip": ahead[5] | EARN}),
             ("v3.2 | 2x costs", {**V32, **C2}), ("v3.2 + skip earnings in the next 5 days | 2x costs", {**V32, **C2, "skip": ahead[5]})]
        V += [(f"PLACEBO v3.2 + random skips at the same rate (seed {k_})", {**V32, **eplacebo(k_)}) for k_ in (1, 2, 3)]
        if MODE33 == "E2":   # check of the best combo: skip earnings ahead (5 days) + skip earnings dips, vs placebos at ITS skip rate
            CMB = ahead[5] | EARN; rc = CMB[tr0:].mean(); print(f"combo marks {rc:.2%} of stock-days", flush=True)
            def cplac(seed): r_ = np.random.default_rng(100 + seed); return dict(skip=r_.random(S.S_C.shape) < rc)
            V = [("v3.2", V32), ("v3.2 + skip earnings ahead (5 days) + skip earnings dips", {**V32, "skip": CMB}),
                 ("v3.2 + skip earnings dips only", {**V32, "skip": EARN}), ("v3.2 + skip earnings ahead only (5 days)", {**V32, "skip": ahead[5]}),
                 ("v3.2 | 2x costs", {**V32, **C2}), ("combo | 2x costs", {**V32, **C2, "skip": CMB}),
                 ("v3.2 | 3x costs", {**V32, "cs": 0.0015, "ce": 0.0006}), ("combo | 3x costs", {**V32, "cs": 0.0015, "ce": 0.0006, "skip": CMB})]
            V += [(f"PLACEBO random skips at the combo rate (seed {k_})", {**V32, **cplac(k_)}) for k_ in range(1, 7)]
        if MODE33 == "TR":   # Dec 10 (Sai): the STOCK's own trend average on the LIVE rules (v3.2 + earnings filter), 5-minute replay 2016-2026.
            # The 1998-2026 daily test (data/us_trendgate.json on research/india-pre2009) passed a 150-day average instead of 200 (+0.4 / +1.9 pt/yr).
            # Rules fixed BEFORE running - suggest a PAPER twin with the 150-day rule only if ALL hold: (a) 150-day beats LIVE now (200-day) by >= 0.3 pt/yr
            #  2016-2026; (b) it also wins with 2x costs; (c) its worst drop is no more than 1 pt deeper; (d) it is better in at least 6 of the 11 years;
            # (e) the neighbours (125-day and 175-day) are each no worse than the 200-day by more than 0.2 pt/yr (not a lucky number). Else keep 200.
            CMB = ahead[5] | EARN; LIVE_ = {**V32, "skip": CMB}
            V = [("LIVE now | stock above its 200-day", LIVE_)] + [(f"LIVE now | stock above its {m_}-day", {**LIVE_, "tma": m_}) for m_ in (150, 125, 175, 100, 250)]
            V += [("LIVE now | stock above its 200-day | 2x costs", {**LIVE_, **C2}), ("LIVE now | stock above its 150-day | 2x costs", {**LIVE_, **C2, "tma": 150})]
        if MODE33 == "MH":   # Dec 12 (Sai's live trades): 16 of 16 trades that bounced within 2 days won; 4 of 5 that ran to the 5-day limit lost,
            # and every loser was bought at the 10:00/10:15 checks. Test on the LIVE rules (v3.2 + earnings filter), 5-minute replay 2016-2026:
            # a shorter or longer time limit (2/3/4/7 days) and a later first buy check (10:30 / 11:00). Research only, not financial advice.
            # Rules fixed BEFORE running - an idea is worth a PAPER twin only if: (a) it beats LIVE now by >= 0.3 pt/yr 2016-2026; (b) it still wins
            #  with 2x costs; (c) its worst drop is no more than 1 pt deeper; (d) it is better in at least 6 of the 11 years; (e) its neighbour also
            #  beats LIVE now (time limit: 3 AND 4 days; start time: 10:30 AND 11:00), so it is not a lucky number. Else keep today's rule.
            CMB = ahead[5] | EARN; LIVE_ = {**V32, "skip": CMB}
            V = [("LIVE now | time limit 5 days | buys from 10:00", LIVE_)]
            V += [(f"time limit {d_} days", {**LIVE_, "mhs": d_}) for d_ in (2, 3, 4, 7)]
            V += [("first buy check 10:30", {**LIVE_, "buy_start": 630}), ("first buy check 11:00", {**LIVE_, "buy_start": 660})]
            V += [("LIVE now | 2x costs", {**LIVE_, **C2}), ("time limit 3 days | 2x costs", {**LIVE_, **C2, "mhs": 3}), ("time limit 4 days | 2x costs", {**LIVE_, **C2, "mhs": 4}),
                  ("first buy check 10:30 | 2x costs", {**LIVE_, **C2, "buy_start": 630}), ("first buy check 11:00 | 2x costs", {**LIVE_, **C2, "buy_start": 660})]
        if MODE33 == "NW":   # Dec 12 (Sai: "can we increase the win rate?"): skip dips that have a REASON behind them, on the LIVE rules (v3.2 + earnings filter).
            # Ideas: (1) company news in SEC 8-K filings in the last 5 days (major = restructuring, impairment, delisting, auditor change, restatement,
            #  officer/director change, terminated deal, bankruptcy; any = major + material agreement, acquisition, new debt, Reg FD, other events);
            # (2) one-day crashes (any day in the 5-day dip, today included, down 5/7/10%+); (3) at most 2/3/4/5 new dip buys a day.
            # Rules fixed BEFORE running - an idea is worth a PAPER twin only if: (a) it beats LIVE now by >= 0.3 pt/yr 2016-2026; (b) it still wins
            #  with 2x costs; (c) its worst drop is no more than 1 pt deeper; (d) it is better in at least 6 of the 11 years; (e) skip ideas beat BOTH
            #  placebos (random skips at the same rate) by >= 0.3 pt/yr, and a neighbour also beats LIVE now (crash 7%: 5% or 10%; cap 3: cap 4; cap 4: cap 3 or 5).
            CMB = ahead[5] | EARN; LIVE_ = {**V32, "skip": CMB}
            MAJOR = {"1.02", "1.03", "2.04", "2.05", "2.06", "3.01", "4.01", "4.02", "5.02"}; BROAD = MAJOR | {"1.01", "2.01", "2.03", "7.01", "8.01"}
            def newsmask(items):
                m = np.zeros(S.S_C.shape, bool)
                for j, tk in enumerate(S.tick):
                    for d, mi, it in ITe.get(tk) or []:
                        if not (set(x.strip() for x in (it or "").split(",")) & items): continue
                        i = int(np.searchsorted(dse, d))
                        if i >= len(dse): continue
                        if dse[i] == d and mi is not None and mi > 15 * 60 + 45: i += 1   # after-close filing -> the next day reacts
                        m[i:i + 5, j] = True                                              # the filing's reaction day and the 4 days after
                return m
            NM, NB = newsmask(MAJOR), newsmask(BROAD)
            rate_m, rate_b = float((NM & ~CMB)[tr0:].mean()), float((NB & ~CMB)[tr0:].mean())
            print(f"news masks: major {rate_m:.2%} of stock-days, any {rate_b:.2%} (beyond the earnings filter)", flush=True)
            def nplac(rate, seed): r_ = np.random.default_rng(300 + seed); return {"skip": CMB | (r_.random(S.S_C.shape) < rate)}
            Cc = S.S_C
            def crash_cf(th):
                def f(t, j, now, T):
                    p = Cc[t - 5:t, j]; r = np.r_[p[1:] / p[:-1] - 1, now / p[-1] - 1]
                    return not (np.nanmin(r) <= -th)
                return f
            c7 = [0, 0]; run(**LIVE_, cf=crash_cf(0.07), cfc=c7); rate_c = c7[1] / max(1, c7[0])
            print(f"one-day crash 7%+: skips {c7[1]} of {c7[0]} dip candidates ({rate_c:.1%}); placebo skips random candidates at that rate", flush=True)
            V = [("LIVE now", LIVE_),
                 ("skip dips with major company news", {**LIVE_, "skip": CMB | NM}), ("skip dips with any company news", {**LIVE_, "skip": CMB | NB}),
                 ("PLACEBO random skips at the major-news rate (seed 1)", {**LIVE_, **nplac(rate_m, 1)}), ("PLACEBO random skips at the major-news rate (seed 2)", {**LIVE_, **nplac(rate_m, 2)}),
                 ("PLACEBO random skips at the any-news rate (seed 1)", {**LIVE_, **nplac(rate_b, 1)}), ("PLACEBO random skips at the any-news rate (seed 2)", {**LIVE_, **nplac(rate_b, 2)}),
                 ("skip one-day crashes of 7%+", {**LIVE_, "cf": crash_cf(0.07)}), ("skip one-day crashes of 5%+", {**LIVE_, "cf": crash_cf(0.05)}),
                 ("skip one-day crashes of 10%+", {**LIVE_, "cf": crash_cf(0.10)}),
                 ("PLACEBO random skips at the 7%-crash rate (seed 1)", {**LIVE_, "rskip": rate_c, "seed": 11}), ("PLACEBO random skips at the 7%-crash rate (seed 2)", {**LIVE_, "rskip": rate_c, "seed": 12})]
            V += [(f"max {n_} new dip buys a day", {**LIVE_, "max_new": n_}) for n_ in (2, 3, 4, 5)]
            V += [("LIVE now | 2x costs", {**LIVE_, **C2}), ("skip dips with major company news | 2x costs", {**LIVE_, **C2, "skip": CMB | NM}),
                  ("skip dips with any company news | 2x costs", {**LIVE_, **C2, "skip": CMB | NB}), ("skip one-day crashes of 7%+ | 2x costs", {**LIVE_, **C2, "cf": crash_cf(0.07)}),
                  ("max 3 new dip buys a day | 2x costs", {**LIVE_, **C2, "max_new": 3}), ("max 4 new dip buys a day | 2x costs", {**LIVE_, **C2, "max_new": 4})]
    if MODE33 == "CF":   # Dec 4: Connors-style entry filters on the LIVE v3.2 rules (RSI(2), IBS, ConnorsRSI, cumulative RSI, Bollinger, down streak)
        Cdf = pd.DataFrame(S.S_C); dlt = Cdf.diff(); up_, dn_ = dlt.clip(lower=0), (-dlt).clip(lower=0)
        AU = {n_: up_.ewm(alpha=1 / n_, adjust=False).mean().values for n_ in (2, 3)}; AD = {n_: dn_.ewm(alpha=1 / n_, adjust=False).mean().values for n_ in (2, 3)}
        RSI2C = (100 - 100 / (1 + AU[2] / np.where(AD[2] > 0, AD[2], np.nan))); RSI2C = np.where(AD[2] > 0, RSI2C, 100.0)
        sgn = np.sign(np.nan_to_num(dlt.values)); STK = np.zeros_like(sgn)
        for t_ in range(1, D):
            st_ = STK[t_ - 1]; sg = sgn[t_]
            STK[t_] = np.where(sg > 0, np.where(st_ > 0, st_ + 1, 1), np.where(sg < 0, np.where(st_ < 0, st_ - 1, -1), 0))
        sd_ = pd.DataFrame(STK).diff(); SU = sd_.clip(lower=0).ewm(alpha=0.5, adjust=False).mean().values; SD = (-sd_).clip(lower=0).ewm(alpha=0.5, adjust=False).mean().values
        R1 = (Cdf / Cdf.shift(1) - 1).values; SC = S.S_C
        def wr(au, ad, d_, n_):                               # Wilder RSI with today's price as the newest close
            a_ = au * (1 - 1 / n_) + max(d_, 0) / n_; b_ = ad * (1 - 1 / n_) + max(-d_, 0) / n_
            return 100.0 if b_ <= 0 else 100 - 100 / (1 + a_ / b_)
        def rsi_now(t, j, now, n_=2):
            p0 = SC[t - 1, j]; return wr(AU[n_][t - 1, j], AD[n_][t - 1, j], now - p0, n_) if np.isfinite(p0) and np.isfinite(AU[n_][t - 1, j]) else 50.0
        def crsi_now(t, j, now):
            p0 = SC[t - 1, j]
            if not np.isfinite(p0): return 50.0
            st0 = STK[t - 1, j]; st1 = (st0 + 1 if st0 > 0 else 1) if now > p0 else (st0 - 1 if st0 < 0 else -1) if now < p0 else 0
            s_rsi = wr(SU[t - 1, j], SD[t - 1, j], st1 - st0, 2)
            hist = R1[max(0, t - 100):t, j]; hist = hist[np.isfinite(hist)]; pr_ = 100 * float(np.mean(hist < now / p0 - 1)) if len(hist) > 20 else 50.0
            return (rsi_now(t, j, now, 3) + s_rsi + pr_) / 3
        def ibs_now(t, j, now, T):
            s_ = series(t, asym(S.tick[j]), S.S_C[t, j], RAWC[t, j])
            if s_ is None: return None
            m_, c_ = s_; i = np.searchsorted(m_, T, side="right") - 1
            if i < 1: return None
            hi, lo = float(np.max(c_[:i + 1])), float(np.min(c_[:i + 1])); return (now - lo) / (hi - lo) if hi > lo else 0.5
        def bb_low(t, j, now):
            x_ = np.r_[SC[t - 19:t, j], now]; return now < np.nanmean(x_) - 2 * np.nanstd(x_)
        def down_days(t, j, now):
            k_ = 1 if now < SC[t - 1, j] else 0
            if not k_: return 0
            i = t - 1
            while i > 0 and SC[i, j] < SC[i - 1, j]: k_ += 1; i -= 1
            return k_
        F = {"RSI(2) < 5": lambda t, j, now, T: rsi_now(t, j, now) < 5, "RSI(2) < 10": lambda t, j, now, T: rsi_now(t, j, now) < 10,
             "RSI(2) < 20": lambda t, j, now, T: rsi_now(t, j, now) < 20,
             "IBS < 0.2 (near the day's low)": lambda t, j, now, T: (lambda v: v is None or v < 0.2)(ibs_now(t, j, now, T)),
             "IBS < 0.3": lambda t, j, now, T: (lambda v: v is None or v < 0.3)(ibs_now(t, j, now, T)),
             "IBS < 0.5": lambda t, j, now, T: (lambda v: v is None or v < 0.5)(ibs_now(t, j, now, T)),
             "RSI(2) < 10 and IBS < 0.3": lambda t, j, now, T: rsi_now(t, j, now) < 10 and (lambda v: v is None or v < 0.3)(ibs_now(t, j, now, T)),
             "ConnorsRSI < 15": lambda t, j, now, T: crsi_now(t, j, now) < 15, "ConnorsRSI < 25": lambda t, j, now, T: crsi_now(t, j, now) < 25,
             "2-day cumulative RSI(2) < 35": lambda t, j, now, T: (RSI2C[t - 1, j] + rsi_now(t, j, now)) < 35,
             "below the lower Bollinger band (20, 2)": lambda t, j, now, T: bb_low(t, j, now),
             "3+ down days in a row": lambda t, j, now, T: down_days(t, j, now) >= 3,
             "NOT near the day's low (IBS > 0.5) - opposite check": lambda t, j, now, T: (lambda v: v is None or v > 0.5)(ibs_now(t, j, now, T))}
        RK = {"rank by RSI(2), lowest first": lambda t, j, now, T, g5: rsi_now(t, j, now), "rank by IBS, lowest first": lambda t, j, now, T, g5: (lambda v: 0.5 if v is None else v)(ibs_now(t, j, now, T)),
              "rank by ConnorsRSI, lowest first": lambda t, j, now, T, g5: crsi_now(t, j, now)}
        b = dict(etf=True, bond=True, intraday_buy=True, bn=15, exit_mode="target", x=0.05, xn=15); C2 = dict(cs=0.001, ce=0.0004)
        CFC = {}
        V = [("LIVE v3.2", b)]
        for k_, f_ in F.items(): CFC[k_] = [0, 0]; V.append((f"v3.2 + only buy if {k_}", {**b, "cf": f_, "cfc": CFC[k_]}))
        for k_, r_ in RK.items(): V.append((f"v3.2 + {k_}", {**b, "rank": r_}))
        for p_ in (0.3, 0.5, 0.7):
            for sd in (1, 2): CFC[f"placebo {p_}/{sd}"] = [0, 0]; V.append((f"PLACEBO: skip {int(p_*100)}% of dips at random (seed {sd})", {**b, "rskip": p_, "seed": 10 + sd, "cfc": CFC[f"placebo {p_}/{sd}"]}))
        V += [("LIVE v3.2 | 2x costs", {**b, **C2}), ("v3.2 + RSI(2) < 10 | 2x costs", {**b, **C2, "cf": F["RSI(2) < 10"]}), ("v3.2 + IBS < 0.3 | 2x costs", {**b, **C2, "cf": F["IBS < 0.3"]})]
    if MODE33 == "ON":   # Dec 4: (1) where do dip-trade profits come from - overnight or during the day? (2) next-day limit-order entries (Connors style)
        b = dict(etf=True, bond=True, intraday_buy=True, bn=15, exit_mode="target", x=0.05, xn=15); b30 = dict(etf=True, bond=True); C2 = dict(cs=0.001, ce=0.0004)
        LST = {}
        V = [("LIVE v3.2", b), ("v3.0 (3:45 only)", b30)]
        for ref, ks in (("low", (0.0, 0.01, 0.02, 0.03)), ("close", (0.02, 0.04))):
            for k_ in ks:
                nm = f"3:45 dips -> limit buy tomorrow {int(k_*100)}% below today's {ref}"
                LST[nm + " | v3.2"] = [0, 0]; V.append((f"v3.2 + {nm}", {**b, "limit_k": k_, "limit_ref": ref, "lim_stats": LST[nm + " | v3.2"]}))
                if ref == "low": LST[nm + " | v3.0"] = [0, 0]; V.append((f"v3.0 (3:45 only) + {nm}", {**b30, "limit_k": k_, "limit_ref": ref, "lim_stats": LST[nm + " | v3.0"]}))
        V += [("LIVE v3.2 | 2x costs", {**b, **C2}), ("v3.2 + limit 1% below today's low | 2x costs", {**b, **C2, "limit_k": 0.01, "limit_ref": "low"})]
        def split_on(tl):                                  # per trade: buy -> close (day 0), nights, middle days, exit-day open -> sell
            rows = []
            for k, j, d0, t1, a0, e0, ret, px, c0, o1, f, c1, fin, final in tl:
                if k != "S" or t1 <= d0: continue
                Cx, Ox = S.S_C[:, j], S.S_O[:, j]
                if not (np.isfinite(px) and np.isfinite(f) and px > 0 and f > 0): continue
                d0i = np.log(Cx[d0] / px) if np.isfinite(Cx[d0]) else 0.0
                nights = sum(np.log(Ox[q] / Cx[q - 1]) for q in range(d0 + 1, t1 + 1) if np.isfinite(Ox[q]) and np.isfinite(Cx[q - 1]) and Ox[q] > 0)
                mids = sum(np.log(Cx[q] / Ox[q]) for q in range(d0 + 1, t1) if np.isfinite(Ox[q]) and np.isfinite(Cx[q]) and Ox[q] > 0)
                ex = np.log(f / Ox[t1]) if np.isfinite(Ox[t1]) and Ox[t1] > 0 else 0.0
                rows.append((d0i, nights, mids, ex, np.log(f / px), bool(fin)))
            a_ = np.array([r_[:5] for r_ in rows]) * 100; fins = np.array([r_[5] for r_ in rows])
            out = {"trades": len(rows), "avg_total_pct": round(float(a_[:, 4].mean()), 3), "avg_buy_to_close_day0_pct": round(float(a_[:, 0].mean()), 3),
                   "avg_overnight_pct": round(float(a_[:, 1].mean()), 3), "avg_middle_days_intraday_pct": round(float(a_[:, 2].mean()), 3), "avg_exit_day_open_to_sell_pct": round(float(a_[:, 3].mean()), 3),
                   "overnight_share_of_total_pct": round(100 * float(a_[:, 1].sum() / a_[:, 4].sum()), 1) if a_[:, 4].sum() else None}
            for lbl, m_ in (("bought at 3:45", fins), ("bought during the day", ~fins)):
                if m_.any(): out[lbl] = {"trades": int(m_.sum()), "avg_total_pct": round(float(a_[m_, 4].mean()), 3), "avg_buy_to_close_day0_pct": round(float(a_[m_, 0].mean()), 3), "avg_overnight_pct": round(float(a_[m_, 1].mean()), 3),
                                         "avg_middle_days_intraday_pct": round(float(a_[m_, 2].mean()), 3), "avg_exit_day_open_to_sell_pct": round(float(a_[m_, 3].mean()), 3)}
            return out
        L1, L0 = [], []; run(**b, tlog=L1); run(**b30, tlog=L0)
        ONSPLIT = {"LIVE v3.2": split_on(L1), "v3.0 (3:45 only)": split_on(L0)}
        print("OVERNIGHT SPLIT", json.dumps(ONSPLIT), flush=True)
    # Dec 5 (3): smaller dips and overnight-only holds on the live v3.2 machinery. Rules fixed BEFORE running: a variant replaces v3.2 only if it
    # beats v3.2 per year AND with 2x costs (vs v3.2 at 2x), is better in BOTH 2016-2020 and 2021-2026, and its worst drop is no more than 2 pts worse.
    # SM4 = random buy order among the same small dips (is 'deepest first' doing the work, or just being invested?).
    if MODE33 in ("OV", "SM1", "SM2", "SM3", "SM4"):
        b = dict(etf=True, bond=True, intraday_buy=True, bn=15, exit_mode="target", x=0.05, xn=15); C2 = dict(cs=0.001, ce=0.0004)
        if MODE33 == "OV":
            on1 = dict(etf=True, bond=True, exit_mode="target", x=9.0, xn=15, open_exit=("up", -1.0))
            V = [("LIVE v3.2", b), ("overnight only: buy at 3:45, sell everything at 9:35 next morning", on1),
                 ("v3.2 buys (day + 3:45), but sell everything at 9:35 next morning", {**b, "open_exit": ("up", -1.0)}),
                 ("v3.2 + sell at 9:35 if up at all, else normal rules", {**b, "open_exit": ("up", 0.0)}),
                 ("LIVE v3.2 | 2x costs", {**b, **C2}), ("overnight only (3:45 buy, 9:35 sell) | 2x costs", {**on1, **C2}),
                 ("v3.2 buys, sell all at 9:35 | 2x costs", {**b, "open_exit": ("up", -1.0), **C2})]
        if MODE33 == "SM1":
            V = [("LIVE v3.2", b), ("dip 7% | target +5%", {**b, "dip": 0.07}), ("dip 7% | target +3%", {**b, "dip": 0.07, "x": 0.03}),
                 ("LIVE v3.2 | 2x costs", {**b, **C2}), ("dip 7% | target +5% | 2x costs", {**b, "dip": 0.07, **C2}), ("dip 7% | target +3% | 2x costs", {**b, "dip": 0.07, "x": 0.03, **C2})]
        if MODE33 == "SM2":
            V = [(f"dip 5% | target +{int(x_*100)}%", {**b, "dip": 0.05, "x": x_}) for x_ in (0.05, 0.03, 0.02)] + \
                [(f"dip 5% | target +{int(x_*100)}% | 2x costs", {**b, "dip": 0.05, "x": x_, **C2}) for x_ in (0.05, 0.03, 0.02)]
        if MODE33 == "SM3":
            V = [(f"dip 3% | target +{int(x_*100)}%", {**b, "dip": 0.03, "x": x_}) for x_ in (0.03, 0.02)] + \
                [(f"dip 3% | target +{int(x_*100)}% | 2x costs", {**b, "dip": 0.03, "x": x_, **C2}) for x_ in (0.03, 0.02)]
        if MODE33 == "SM4":
            V = [("PLACEBO dip 3% | target +2% | random buy order (seed 1)", {**b, "dip": 0.03, "x": 0.02, "rank": (lambda t, j, now, T, g5, _r=np.random.default_rng(101): _r.random())}),
                 ("PLACEBO dip 3% | target +2% | random buy order (seed 2)", {**b, "dip": 0.03, "x": 0.02, "rank": (lambda t, j, now, T, g5, _r=np.random.default_rng(102): _r.random())}),
                 ("PLACEBO dip 5% | target +3% | random buy order (seed 1)", {**b, "dip": 0.05, "x": 0.03, "rank": (lambda t, j, now, T, g5, _r=np.random.default_rng(103): _r.random())}),
                 ("PLACEBO dip 7% | target +3% | random buy order (seed 1)", {**b, "dip": 0.07, "x": 0.03, "rank": (lambda t, j, now, T, g5, _r=np.random.default_rng(104): _r.random())})]
    if MODE33 == "TS":   # Dec 5: the live v3.2 replay curve, then a trend-following overlay stacked on top (analysis after the runs)
        b = dict(etf=True, bond=True, intraday_buy=True, bn=15, exit_mode="target", x=0.05, xn=15); C2 = dict(cs=0.001, ce=0.0004)
        V = [("LIVE v3.2", b), ("LIVE v3.2 | 2x costs", {**b, **C2})]
    if MODE33 == "PM":   # Dec 4: daytime dip buys only in the afternoon (keeps more of the overnight edge?) - sells still checked all day
        b = dict(etf=True, bond=True, intraday_buy=True, bn=15, exit_mode="target", x=0.05, xn=15); C2 = dict(cs=0.001, ce=0.0004)
        V = [("LIVE v3.2 (daytime buys from 10:00)", b)]
        for st, lbl in ((660, "11:00"), (720, "12:00"), (780, "1:00 pm"), (840, "2:00 pm"), (900, "3:00 pm")): V.append((f"daytime buys only from {lbl}", {**b, "buy_start": st}))
        V += [("daytime buys only before 12:00 (opposite check)", {**b, "buy_end": 720}), ("no daytime buys (3:45 only) + 15-min +5% sells", {**b, "intraday_buy": False}),
              ("LIVE v3.2 | 2x costs", {**b, **C2}), ("daytime buys only from 1:00 pm | 2x costs", {**b, **C2, "buy_start": 780}), ("daytime buys only from 2:00 pm | 2x costs", {**b, **C2, "buy_start": 840})]
    if MODE33 == "EB":   # Dec 3 (live now skips ahead + earnings dips): buy an after-earnings dip anyway when the results BEAT estimates?
        SRCF = "data/earnings_surprise.json" if os.path.exists("data/earnings_surprise.json") else "data/av_earnings.json"   # Nasdaq calendar history (else Alpha Vantage)
        AV = json.load(open(SRCF))["tickers"] if os.path.exists(SRCF) else {}
        def surp_rows(tk):   # old reused symbols carry a -YYYYMM suffix (the month the old company stopped using it): take the base symbol's rows before then
            m_ = re.match(r"^(.*)-(\d{6})$", tk)
            if not m_: return AV.get(tk) or []
            lim = m_.group(2)[:4] + "-" + m_.group(2)[4:] + "-31"
            return [r for r in AV.get(m_.group(1)) or [] if r[0] <= lim]
        BEAT = {c: np.zeros(S.S_C.shape, bool) for c in (0.0, 5.0)}; NOTB = np.zeros(S.S_C.shape, bool); evs = []; lab = {"beat": 0, "miss/in-line": 0, "unknown": 0}
        for j, tk in enumerate(S.tick):
            av = [(pd.Timestamp(r[0]), r[2]) for r in surp_rows(tk)]
            for d, mi, it in ITe.get(tk) or []:
                if not ({"2.02", "12"} & set((it or "").split(","))): continue
                i = int(np.searchsorted(dse, d))
                if i >= len(dse): continue
                if dse[i] == d and mi is not None and mi > 15 * 60 + 45: i += 1
                if i < tr0: continue
                dt = pd.Timestamp(d); m = [(abs((a - dt).days), sp) for a, sp in av if abs((a - dt).days) <= 3]
                sp = min(m)[1] if m else None
                k = "unknown" if sp is None else "beat" if sp > 0 else "miss/in-line"; lab[k] += 1; evs.append((i, j, sp))
                if sp is None or sp <= 0: NOTB[i:i + 5, j] = True
                for c, mk in BEAT.items():
                    if sp is not None and sp > c: mk[i:i + 5, j] = True
        OK0 = BEAT[0.0] & ~NOTB; OK5 = BEAT[5.0] & ~NOTB          # a second release in the window that did not beat keeps the skip
        cand = NEAR & EARN; cand[:tr0] = False
        print(f"beat test: av tickers {len(AV)} | releases since start: {lab} | earnings-dip stock-days {int(cand.sum())}: beat {int((cand & OK0).sum())}, beat 5%+ {int((cand & OK5).sum())}", flush=True)
        BEATINFO = {"source": SRCF, "releases": lab, "earnings_dip_stock_days": int(cand.sum()), "of_which_beat": int((cand & OK0).sum()), "of_which_beat_5pct": int((cand & OK5).sum()), "av_tickers": len(AV)}
        CMB = ahead[5] | EARN
        pb = lab["beat"] / max(1, sum(lab.values()))
        def bplac(seed):                                   # same share of releases let through, picked at random (not by beat/miss)
            r_ = np.random.default_rng(300 + seed); ok = np.zeros(S.S_C.shape, bool); bad = np.zeros(S.S_C.shape, bool)
            for i, j, _ in evs: (ok if r_.random() < pb else bad)[i:i + 5, j] = True
            return dict(skip=ahead[5] | (EARN & ~(ok & ~bad)))
        V = [("v3.2 (old live)", V32), ("LIVE now: skip earnings ahead + earnings dips", {**V32, "skip": CMB}),
             ("live + buy earnings dips that beat", {**V32, "skip": ahead[5] | (EARN & ~OK0)}),
             ("live + buy earnings dips that beat by 5%+", {**V32, "skip": ahead[5] | (EARN & ~OK5)}),
             ("v3.2 + skip only earnings dips that missed (no ahead skip)", {**V32, "skip": EARN & ~OK0}),
             ("LIVE now | 2x costs", {**V32, **C2, "skip": CMB}), ("live + beat | 2x costs", {**V32, **C2, "skip": ahead[5] | (EARN & ~OK0)})]
        V += [(f"PLACEBO live + random releases let through at the beat share (seed {k_})", {**V32, **bplac(k_)}) for k_ in range(1, 7)]
        L_ = []; run(**V32, tlog=L_)                         # old v3.2 trades: how did earnings dips do, beat vs miss?
        X_ = pd.DataFrame(L_, columns=["k", "j", "d0", "t1", "a0", "e0", "ret", "buy", "buy_close", "next_open", "sell", "sell_close", "buy_345", "sell_345"])
        X_ = X_[(X_.k == "S") & (X_.d0 >= tr0)]
        di_, dj_ = X_.d0.values, X_.j.values
        grp = np.where(OK0[di_, dj_], "earnings dip, beat", np.where(EARN[di_, dj_], "earnings dip, missed/in-line/unknown", np.where(ahead[5][di_, dj_], "earnings due during hold", "no earnings")))
        X_ = X_.assign(g=grp, pnl=X_.a0 / X_.e0 * X_.ret * 100)
        BEATINFO["v3.2 stock trades by group"] = {g: {"trades": int(len(x)), "avg_trade_pct": round(float(x.ret.mean() * 100), 2), "win_pct": round(float((x.ret > 0).mean() * 100)),
                                                       "worst_trade_pct": round(float(x.ret.min() * 100), 1), "total_pct_of_account": round(float(x.pnl.sum()), 1)} for g, x in X_.groupby("g")}
        print("beat test trades:", json.dumps(BEATINFO["v3.2 stock trades by group"]), flush=True)
    if MODE33 == "Q":   # v3.4 test: v3.3-lite (skip earnings + sector-wide 1.5x) + dip quality score, vs v3.2 / v3.3
        import quality_model as QM
        mom12 = S.Cs.shift(5) / S.Cs.shift(257) - 1; MR = np.nan_to_num(mom12.where(S.M).rank(axis=1, pct=True).values, nan=0.5)
        ITq = json.load(open("data/sec_8k_items.json"))["tickers"] if os.path.exists("data/sec_8k_items.json") else {}
        dstr_ = np.array(ds); BADN = np.zeros(S.S_C.shape, bool); BADI = {"5.02", "2.05", "2.06", "4.01", "4.02", "3.01", "2.04", "1.03", "1.02"}
        for j, tk in enumerate(S.tick):
            for d, mi, it in ITq.get(tk) or []:
                if not (BADI & set((it or "").split(","))): continue
                i = int(np.searchsorted(dstr_, d))
                if i >= len(dstr_): continue
                if dstr_[i] == d and mi is not None and mi > 15 * 60 + 45: i += 1
                BADN[i:i + 5, j] = True
        QA = QM.base_arrays(S); QMOD, _ = QM.walk_forward(S, QA, MR, EARN, BADN, SECT)
        Tn, Jn = np.nonzero(NEAR); kk = Tn >= tr0; Tn, Jn = Tn[kk], Jn[kk]
        Xc = QM.feat_rows(QA, MR, EARN, BADN, SECT, Tn, Jn, lag=0); Xl = QM.feat_rows(QA, MR, EARN, BADN, SECTL, Tn, Jn, lag=1)
        QS = {q: (QM.skip_mask(QMOD, S, Xc, Tn, Jn, q, S.S_C.shape), QM.skip_mask(QMOD, S, Xl, Tn, Jn, q, S.S_C.shape)) for q in (0.25, 0.35)}
        for q, (a1, a2) in QS.items(): print(f"quality skip {q:.0%}: candidate stock-days flagged {int(a1[NEAR].sum())} (3:45 facts) / {int(a2[NEAR].sum())} (yesterday's facts) of {int(NEAR[tr0:].sum())}", flush=True)
        LITE = dict(skip=EARN, sect=SECT, sect_lag=SECTL, wmul=np.ones_like(WM))
        def QK(q): return dict(qskip=QS[q][0], qskip_lag=None)            # score at the 3:45 step only (the dip is known then); buys during the day unscored
        def QKL(q): return dict(qskip=QS[q][0], qskip_lag=QS[q][1])       # also score buys during the day with yesterday's facts
        SGm = S.SIG.copy(); SGm[:tr0] = False; rate = float(QS[0.35][0][SGm].mean()); print(f"quality 35%: share of real dip signals skipped at 3:45 = {rate:.1%} (placebo uses this rate)", flush=True)
        def qplacebo(seed): r_ = np.random.default_rng(seed); m_ = r_.random(S.S_C.shape) < rate; return dict(qskip=m_, qskip_lag=None)
        V = [("v3.2", V32), ("v3.3", {**V32, **B33}), ("v3.3-lite: v3.2 + skip earnings dips + sector-wide 1.5x", {**V32, **LITE}),
             ("v3.2 + quality: skip worst 25%", {**V32, **QK(0.25)}), ("v3.4: v3.3-lite + quality skip worst 25%", {**V32, **LITE, **QK(0.25)}),
             ("v3.4: v3.3-lite + quality skip worst 35%", {**V32, **LITE, **QK(0.35)}), ("v3.3 + quality skip worst 35%", {**V32, **B33, **QK(0.35)}), ("v3.4 25%, also scoring buys during the day (yesterday's facts)", {**V32, **LITE, **QKL(0.25)}),
             ("v3.2 | 2x costs", {**V32, **C2}), ("v3.3-lite | 2x costs", {**V32, **LITE, **C2}), ("v3.4 25% | 2x costs", {**V32, **LITE, **QK(0.25), **C2}), ("v3.4 35% | 2x costs", {**V32, **LITE, **QK(0.35), **C2}),
             ("PLACEBO v3.3-lite + random skip like 35% (seed 1)", {**V32, **LITE, **qplacebo(1)}), ("PLACEBO v3.3-lite + random skip like 35% (seed 2)", {**V32, **LITE, **qplacebo(2)})]
    if MODE33 in ("T", "F"):   # job 3 (is 2026 a fluke?) and job 5 (3:45 fills vs close vs next open), from per-trade logs
        SICm = {t_: (v.get("sic") or "")[:2] for t_, v in json.load(open("data/sec_events_sic.json"))["tickers"].items()} if os.path.exists("data/sec_events_sic.json") else {}
        def tl_df(tl):
            X_ = pd.DataFrame(tl, columns=["k", "j", "d0", "t1", "a0", "e0", "ret", "buy", "buy_close", "next_open", "sell", "sell_close", "buy_345", "sell_345"])
            X_["sym"] = [S.tick[j] if k != "E" else S.EN[j] for k, j in zip(X_.k, X_.j)]; X_["date"] = [ds[i] for i in X_.d0]; X_["year"] = X_.date.str[:4]; X_["month"] = X_.date.str[:7]
            X_["pnl_pct"] = X_.a0 / X_.e0 * X_.ret * 100; X_["sector"] = [SICm.get(sy, "") if k == "S" else "ETF" for k, sy in zip(X_.k, X_.sym)]; return X_
        OUTX = {"note": "Nov 28 research. pnl_pct = trade size / account x trade return (percent of the account at entry)."}
        if MODE33 == "T":
            L2, L3 = [], []; R2 = run(**V32, tlog=L2); R3 = run(**{**V32, **B33}, tlog=L3); A_, B_ = tl_df(L2), tl_df(L3)
            OUTX["v3.2"] = {k: v for k, v in R2.items() if k != "_months"}; OUTX["v3.3"] = {k: v for k, v in R3.items() if k != "_months"}
            yrs = sorted(set(R2["years"]))
            OUTX["by year: return v3.2 / v3.3 / gap"] = {y: [R2["years"][y], R3["years"].get(y), round(R3["years"].get(y, 0) - R2["years"][y], 1)] for y in yrs}
            g = lambda y: np.prod([1 + R3["years"][x] / 100 for x in yrs if x != y]) ** (1 / (len(yrs) - 1)) - np.prod([1 + R2["years"][x] / 100 for x in yrs if x != y]) ** (1 / (len(yrs) - 1))
            OUTX["per-year gain if one year is left out"] = {y: round(g(y) * 100, 1) for y in yrs}
            OUTX["2025-2026 by month: v3.2 / v3.3 (%)"] = {m: [round(R2["_months"][m] * 100, 1), round(R3["_months"].get(m, 0) * 100, 1)] for m in sorted(R2["_months"]) if m >= "2025-01"}
            for lab, f_ in (("2026", lambda X: X[X.year == "2026"]), ("2016-2025", lambda X: X[X.year < "2026"])):
                a_, b_ = f_(A_), f_(B_)
                sec = (b_.groupby("sector").pnl_pct.sum() - a_.groupby("sector").pnl_pct.sum().reindex(b_.groupby("sector").pnl_pct.sum().index).fillna(0)).sort_values()
                OUTX[f"{lab}: gap v3.3 - v3.2 by SIC sector (pct points of account)"] = {k: round(float(v), 1) for k, v in sec.items()}
                sy = (b_.groupby("sym").pnl_pct.sum().sub(a_.groupby("sym").pnl_pct.sum(), fill_value=0)).sort_values()
                OUTX[f"{lab}: symbols that helped v3.3 most"] = {k: round(float(v), 1) for k, v in sy.tail(12)[::-1].items()}
                OUTX[f"{lab}: symbols that hurt v3.3 most"] = {k: round(float(v), 1) for k, v in sy.head(8).items()}
                OUTX[f"{lab}: trades v3.2 / v3.3"] = [len(a_), len(b_)]
            top = list(OUTX["2026: symbols that helped v3.3 most"])[:5]; mk = np.zeros(S.S_C.shape, bool)
            for t_ in top:
                if t_ in S.TI: mk[:, S.TI[t_]] = True
            R2x = run(**{**V32, "skip": mk}); R3x = run(**{**V32, **B33, "skip": EARN | mk})
            OUTX[f"without 2026's top 5 helpers ({', '.join(top)}) in BOTH versions"] = {"v3.2": {k: R2x[k] for k in ("per_year_pct", "worst_drop_pct", "years")}, "v3.3": {k: R3x[k] for k in ("per_year_pct", "worst_drop_pct", "years")}}
            print(json.dumps({k: v for k, v in OUTX.items() if "symbols" not in k and "month" not in k}, default=float)[:3000], flush=True)
        else:
            L2 = []; R2 = run(**V32, tlog=L2); A_ = tl_df(L2); Sx = A_[A_.k == "S"].copy()
            def st(x): x = x[np.isfinite(x)]; return {"avg_pct": round(float(x.mean()) * 100, 3), "median_pct": round(float(x.median()) * 100, 3), "n": int(len(x))}
            for lab, m_ in (("bought at the 3:45 step", Sx.buy_345), ("bought during the day", ~Sx.buy_345)):
                b = Sx[m_]
                OUTX[f"buys, {lab}: close vs our fill (+ = close was higher, backtest 'expected' too pessimistic)"] = st(b.buy_close / b.buy - 1)
                OUTX[f"buys, {lab}: next open vs our fill (+ = next open was higher, backtest 'worst case' too pessimistic)"] = st(b.next_open / b.buy - 1)
            for lab, m_ in (("sold at the 3:45 step", Sx.sell_345), ("sold during the day (+5% target)", ~Sx.sell_345)):
                b = Sx[m_]; OUTX[f"sells, {lab}: our fill vs close (+ = we sold above the close)"] = st(b.sell / b.sell_close - 1)
            n_yr = len(Sx) / (len(ds[tr0:]) / 252)
            OUTX["stock trades per year"] = round(n_yr, 1)
            bb = Sx[Sx.buy_345]; ss = Sx[Sx.sell_345]
            drag = (np.nanmean(bb.buy_close / bb.buy - 1) * len(bb) + np.nanmean(ss.sell / ss.sell_close - 1) * len(ss)) / len(Sx) if len(Sx) else 0
            OUTX["3:45 fills vs close fills: avg effect per trade (percent)"] = round(float(drag) * 100, 3)
            OUTX["v3.2 run"] = {k: v for k, v in R2.items() if k != "_months"}
            print(json.dumps(OUTX, default=float)[:3000], flush=True)
        json.dump(OUTX, open(OUT, "w"), indent=1, default=float); print("wrote", OUT, flush=True); sys.exit(0)
if os.environ.get("VOLTEST") == "1":                    # Nov 24: skip or half-size busy dips (volume ratio known at that moment), v3.0 3:45 only and v3.2
    V = []
    for bot, kw in (("v3.0 (3:45 only)", dict(etf=True, bond=True)), ("v3.2 (15 min + target +5%)", dict(etf=True, bond=True, intraday_buy=True, bn=15, exit_mode="target", x=0.05))):
        V += [(f"{bot} | today (skip > 2x)", dict(**kw)), (f"{bot} | skip > 1.6x", dict(vcut=1.6, **kw)), (f"{bot} | skip > 1.4x", dict(vcut=1.4, **kw)),
              (f"{bot} | half size > 1.4x", dict(vhalf=1.4, **kw)), (f"{bot} | half size > 1.2x", dict(vhalf=1.2, **kw))]
if os.environ.get("HOLD") == "1":                       # Nov 23: how long to hold + target size, previous live rules (v1) and v3.0
    V = []
    for bot, kw in (("previous live (v1)", {}), ("v3.0", dict(etf=True, bond=True))):
        for mh in (3, 5, 7, 10, 15, 40): V.append((f"{bot} | 3:45 only | max hold {'40 (= until it bounces)' if mh == 40 else str(mh) + ' days'}", dict(mhs=mh, **kw)))
        i32 = dict(intraday_buy=True, bn=15, exit_mode="target", **kw)
        for x in (0.03, 0.05, 0.07, 0.10): V.append((f"{bot} | v3.2 (15 min) target +{int(x*100)}% | max hold 5 days", dict(x=x, **i32)))
        for mh in (7, 10, 40): V.append((f"{bot} | v3.2 (15 min) target +5% | max hold {'40 (= until it bounces)' if mh == 40 else str(mh) + ' days'}", dict(x=0.05, mhs=mh, **i32)))
RES = {}; CURVES = {}
for name, kw in V:
    RES[name] = run(**kw); CURVES[name] = globals().get("LASTCV"); a = RES[name]
    print(f"{name:62s} {a['per_year_pct']}%/yr same-day {a['same_day_sells_per_month']}/mo | worst {a['worst_drop_pct']}% | 16-20 {a['2016-2020']} 21-26 {a['2021-2026']} | {a['trades_per_month']}/mo avg {a['avg_trade_pct']}% win {a['win_pct']}% | early sells {a['sold_during_day_per_month']}/mo buys {a['bought_during_day_per_month']}/mo", flush=True)
print(f"5-minute series: {BAD[1]} looked up, {BAD[0]} fell back to the daily close", flush=True)
print(f"idle-money value by time of day: {PSTAT[0]} from the parked ETF's own bars, {PSTAT[1]} SPY stand-in, {PSTAT[2]} straight line | half-days: {sum(v != 945 for v in FINC.values())}", flush=True)
PAIRS = tuple((("LIVE now | 2x costs" if n_.endswith("2x costs") else "LIVE now | time limit 5 days | buys from 10:00"), n_) for n_, _ in V[1:] if n_ != "LIVE now | 2x costs") if os.environ.get("V33") == "MH" else \
        tuple((("LIVE now | 2x costs" if n_.endswith("2x costs") else "LIVE now"), n_) for n_, _ in V[1:] if n_ != "LIVE now | 2x costs") if os.environ.get("V33") == "NW" else \
        (("LIVE now | stock above its 200-day", "LIVE now | stock above its 150-day"), ("LIVE now | stock above its 200-day | 2x costs", "LIVE now | stock above its 150-day | 2x costs"), ("LIVE now | stock above its 200-day", "LIVE now | stock above its 125-day"), ("LIVE now | stock above its 200-day", "LIVE now | stock above its 175-day")) if os.environ.get("V33") == "TR" else \
        tuple((V[0][0], n_) for n_, _ in V[1:]) if os.environ.get("V33") in ("OV", "SM1", "SM2", "SM3", "SM4") else (("LIVE v3.2", "LIVE v3.2 | 2x costs"),) if os.environ.get("V33") == "TS" else (("LIVE v3.2 (daytime buys from 10:00)", "daytime buys only from 1:00 pm"), ("LIVE v3.2 (daytime buys from 10:00)", "daytime buys only from 2:00 pm"), ("LIVE v3.2 | 2x costs", "daytime buys only from 1:00 pm | 2x costs")) if os.environ.get("V33") == "PM" else \
        (("LIVE v3.2", "v3.2 + 3:45 dips -> limit buy tomorrow 1% below today's low"), ("LIVE v3.2", "v3.2 + 3:45 dips -> limit buy tomorrow 0% below today's low"), ("LIVE v3.2 | 2x costs", "v3.2 + limit 1% below today's low | 2x costs")) if os.environ.get("V33") == "ON" else \
        (("LIVE v3.2", "v3.2 + only buy if RSI(2) < 10"), ("LIVE v3.2", "v3.2 + only buy if IBS < 0.3"), ("LIVE v3.2", "v3.2 + only buy if ConnorsRSI < 25"), ("LIVE v3.2 | 2x costs", "v3.2 + IBS < 0.3 | 2x costs")) if os.environ.get("V33") == "CF" else \
        (("LIVE now: skip earnings ahead + earnings dips", "live + buy earnings dips that beat"), ("LIVE now | 2x costs", "live + beat | 2x costs"), ("LIVE now: skip earnings ahead + earnings dips", "live + buy earnings dips that beat by 5%+")) if os.environ.get("V33") == "EB" else \
        (("v3.2", "v3.2 + skip earnings ahead (5 days) + skip earnings dips"), ("v3.2 | 2x costs", "combo | 2x costs"), ("v3.2", "v3.2 + skip earnings dips only")) if os.environ.get("V33") == "E2" else \
        (("v3.2", "v3.2 + skip dips with earnings in the next 5 days (during the hold)"), ("v3.2 | 2x costs", "v3.2 + skip earnings in the next 5 days | 2x costs")) if os.environ.get("V33") == "E" else \
        (("v3.2", "v3.3 = v3.2 + strength sizing + skip earnings dips + sector-wide 1.5x"), ("v3.0 | 3:45 only", "v3.0 + v3.3 changes | 3:45 only")) if os.environ.get("V33") == "1" else \
        (("v3.2", "v3.3 (1.5x / 0.5x)"), ("v3.2", "v3.2 + skip earnings dips + sector-wide 1.5x (no strength)")) if os.environ.get("V33") == "B" else \
        (("v3.2", "v3.2 + no re-buy 31 days after a losing sale"), ("v3.3-lite", "v3.3-lite + no re-buy 31 days")) if os.environ.get("V33") == "C" else \
        (("v3.2", "v3.2 + no re-buy 31 days after a loss worse than -5%"), ("v3.3", "v3.3 + no re-buy 31 days after a loss worse than -5%")) if os.environ.get("V33") == "D" else \
        (("LIVE v3.2 (+5% target, checks every 15 min)", "+ sell at 9:35 if above its 5-day average"), ("v3.0 (3:45 only)", "v3.0 + sell at 9:35 if above its 5-day average")) if os.environ.get("EX3") == "1" else \
        (("LIVE v3.2: target +5%, checks every 15 min", "give back 15% of the profit after +3% | same-day sells max 3 per 5 days | every 5 min"), ("LIVE v3.2: target +5%, checks every 15 min", "target +5% (live) | same-day sells max 3 per 5 days | every 5 min")) if os.environ.get("EX2") == "1" else \
        (("target +5% (live) | same-day max 3 per 5 days | every 15 min", "target +5% (live) | same-day max 3 per 5 days | every 1 min"), ("target +5% (live) | same-day max 3 per 5 days | every 15 min", "give back 15% of the profit after +3% | same-day max 3 per 5 days | every 1 min")) if os.environ.get("EX2") == "M1" else \
        (("v3.2", "v3.4: v3.3-lite + quality skip worst 25%"), ("v3.3-lite: v3.2 + skip earnings dips + sector-wide 1.5x", "v3.4: v3.3-lite + quality skip worst 25%"), ("v3.3", "v3.4: v3.3-lite + quality skip worst 35%")) if os.environ.get("V33") == "Q" else \
        (("v3.2 live-exact | daily step at 3:45 (today)", "v3.2 live-exact | daily step at 3:30"),) if os.environ.get("TIMING") == "1" else \
        (("v3.2 | dip 10% | target +5%", "v3.2 | dip 10% | target +3%"),) if os.environ.get("WF") == "1" else \
        (("v3.2 live: target +5%, checks every 15 min from 10:00", "v3.2 trailing: arm +5%, sell 1% below high, every 15 min"), ("v3.2 live: target +5%, checks every 15 min from 10:00", "v3.2 trailing: arm +5%, sell 1% below high, every 5 min")) if os.environ.get("TRAIL") == "1" else \
        (("v3.2 (15 min + target +5%) | today (skip > 2x)", "v3.2 (15 min + target +5%) | skip > 1.4x"), ("v3.2 (15 min + target +5%) | today (skip > 2x)", "v3.2 (15 min + target +5%) | half size > 1.4x")) if os.environ.get("VOLTEST") == "1" else \
        (("v3.0 | 3:45 only | max hold 5 days", "v3.0 | 3:45 only | max hold 10 days"), ("v3.0 | v3.2 (15 min) target +5% | max hold 5 days", "v3.0 | v3.2 (15 min) target +10% | max hold 5 days")) if os.environ.get("HOLD") == "1" else \
        (("v3.2", "v3.2 + 2 drift slots"), ("v3.0 | 3:45 only", "v3.1 = v3.0 + 2 drift slots (3:45 only)")) if os.environ.get("COMBO") == "1" else \
        (("v3.0 | v3.2 rules (no same-day sells)", "v3.0 | + same-day +5% sells, unlimited"), ("Robinhood rules | v3.2 rules (no same-day sells)", "Robinhood rules | + same-day +5% sells, unlimited")) if os.environ.get("SAME_DAY") == "1" else \
        (("v3.0 | base: 3:45 only", "v3.0 | buy during the day (15 min) + target +5%"), ("Robinhood rules | base: 3:45 only", "Robinhood rules | buy during the day (15 min) + target +5%"))
for a_, b_ in PAIRS:
    ya, yb = RES[a_]["years"], RES[b_]["years"]; d = {y: round(yb[y] - ya[y], 1) for y in ya}
    RES[f"YEARS: {b_} minus base"] = {"by_year": d, "years_better": sum(v > 0 for v in d.values()), "years": len(d), "best_year_share_of_gain_pct": round(100 * max(d.values()) / max(1e-9, sum(v for v in d.values() if v > 0)))}
    print("YEARS", b_, "vs base:", " ".join(f"{y}:{ya[y]}->{yb[y]}" for y in ya), "| better in", RES[f"YEARS: {b_} minus base"]["years_better"], "of", len(d), flush=True)
if FAIR: print(f"fair volume filter: {VSTAT[0]} checks, {VSTAT[1]} used today's volume so far, {VSTAT[2]} had no 5-minute volume (full-day filter)", flush=True)
WFR = None
if os.environ.get("WF") == "1":                          # pick each year's setting from earlier years only, chain the years
    names = [n for n, v in RES.items() if isinstance(v, dict) and isinstance(v.get("years"), dict)]; yrs = sorted({y for n in names for y in RES[n]["years"]})
    yr = lambda n, y: (RES[n].get("years") or {}).get(y)
    sc = lambda n, ys: np.prod([1 + (yr(n, y) or 0) / 100 for y in ys])
    fixed = "v3.2 | dip 10% | target +5%"; out = {}
    for lbl, win in (("all earlier years", 99), ("last 3 years", 3)):
        ch, picks = [], {}
        for i, y in enumerate(yrs):
            if i == 0: continue
            past = yrs[max(0, i - win):i]; n = max(names, key=lambda n: sc(n, past)); picks[y] = n; ch.append(yr(n, y) or 0)
        out[lbl] = {"per_year_pct": round((np.prod([1 + c / 100 for c in ch]) ** (1 / len(ch)) - 1) * 100, 1), "picks": picks}
    fx = [yr(fixed, y) or 0 for y in yrs[1:]]; out["fixed today (dip 10%, +5%)"] = round((np.prod([1 + c / 100 for c in fx]) ** (1 / len(fx)) - 1) * 100, 1)
    out["years_scored"] = f"{yrs[1]}-{yrs[-1]} (first year only used for picking)"; WFR = out; print("walk-forward", json.dumps(out)[:600], flush=True)
TSRES = None
if os.environ.get("V33") == "TS":
    # Trend overlay = the same 8-asset sleeve as round 9 'newideas' (each asset held when its 12-month return beats T-bills, inverse-vol,
    # ~10% vol budget, monthly), as an EXCESS return over T-bills (that is what futures / a return-stacked fund add on top).
    # Rules fixed BEFORE running: worth adding only if the 50% stack, after a 1%/yr cost on the overlay, beats v3.2 by >= 1 pt/yr,
    # its worst drop is no more than 2 pts worse, it is better in BOTH 2016-2020 and 2021-2026, it still wins with 2x trading costs,
    # and it beats >= 90% of 500 placebo overlays (same assets, same vol budget, random on/off each month at the real on-rate).
    TA = {"US stocks": ("SPY",), "Intl stocks": ("EFA", "VDMIX"), "EM stocks": ("EEM", "VEIEX"), "Long Treasuries": ("TLT", "VUSTX"), "10y Treasuries": ("IEF", "VFITX"),
          "Gold": ("GLD", "GC=F"), "Commodities": ("DBC", "^SPGSCI"), "US dollar": ("UUP", "DX-Y.NYB")}
    TRd = pd.DataFrame({k: S.chain(*v) for k, v in TA.items()}).reindex(S.dates); TB = S.TBILL_R
    lv = (1 + TRd.fillna(0)).cumprod().where(TRd.notna().cumsum() > 0); r12a = lv / lv.shift(252) - 1
    tb12 = pd.Series(TB, index=S.dates).add(1).rolling(252).apply(np.prod, raw=True) - 1; vol63 = TRd.rolling(63, min_periods=40).std() * np.sqrt(252)
    ms = set(i for i in range(1, D) if S.dates[i].month != S.dates[i - 1].month)
    R_ = np.nan_to_num(TRd.values); X_ = R_ - TB[:, None]
    def sleeve(onfn):
        W = np.zeros(TRd.shape); w_ = np.zeros(TRd.shape[1]); ons = []
        for t in range(1, D):
            if t in ms:
                fin = np.isfinite(vol63.values[t - 1]); on = onfn(t) & fin; ons.append(on[fin].mean() if fin.any() else 0)
                iv = np.where(on, 1 / np.maximum(vol63.values[t - 1], 0.03), 0.0); n_av = fin.sum()
                w_ = iv / max(1, n_av) * 0.10 if n_av else np.zeros_like(iv)
            W[t] = w_
        ex = np.nansum(W * X_, axis=1); ex -= 0.0005 / 21 * (np.abs(np.diff(np.vstack([W[:1], W]), axis=0)).sum(1) > 0)
        return ex, float(np.mean(ons[-150:])) if ons else 0.0
    ex, onrate = sleeve(lambda t: (r12a.values[t - 1] > tb12.values[t - 1]))
    EX = pd.Series(ex, index=pd.DatetimeIndex(S.dates))
    def st(c):
        c = c / c.iloc[0]; y_ = len(c) / 252; r = c.pct_change().dropna()
        o = {"per_year_pct": round(100 * (c.iloc[-1] ** (1 / y_) - 1), 1), "worst_drop_pct": round(100 * float((c / c.cummax() - 1).min()), 1), "sharpe": round(float(r.mean() / r.std() * np.sqrt(252)), 2)}
        for nm, a_, b_ in (("2016-2020", "2016-01-01", "2020-12-31"), ("2021-2026", "2021-01-01", "2100-01-01")):
            q = c[(c.index >= a_) & (c.index <= b_)]; o[nm] = round(100 * ((q.iloc[-1] / q.iloc[0]) ** (252 / len(q)) - 1), 1)
        yr = c.resample("YE").last(); prev = np.r_[1.0, yr.values[:-1]]; o["years"] = {str(k.year): round(100 * (v / p_ - 1), 1) for k, v, p_ in zip(yr.index, yr.values, prev)}
        return o
    out = {"note": "Live v3.2 5-minute replay (2016-2026) with a trend-following overlay. Overlay = excess return over T-bills of an 8-asset trend sleeve "
                   "(~10% vol). 'cost 1%' charges 1%/yr on the overlay amount for a return-stacked fund / futures. Research only, not financial advice.",
           "trend_on_share_recent": round(onrate, 2), "versions": {}}
    for base_name in ("LIVE v3.2", "LIVE v3.2 | 2x costs"):
        cv = CURVES[base_name]; dr = cv.pct_change().fillna(0); e_ = EX.reindex(cv.index).fillna(0)
        out["versions"][base_name] = st(cv)
        for k_ in (0.25, 0.5, 1.0):
            for fee in (0.0, 0.01):
                c = (1 + dr + k_ * (e_ - fee / 252)).cumprod(); out["versions"][f"{base_name} + trend stacked {int(k_ * 100)}%" + (" | cost 1%" if fee else "")] = st(c)
        tc = (1 + pd.Series(TB, index=pd.DatetimeIndex(S.dates)).reindex(cv.index).fillna(0) + e_).cumprod()
        if base_name == "LIVE v3.2": out["versions"]["trend sleeve alone (T-bills + overlay)"] = st(tc)
        trr = tc.pct_change().fillna(0); a_, b_ = 0.7, 0.3; vals = []
        for i, d in enumerate(cv.index):
            a_ *= 1 + dr.iloc[i]; b_ *= 1 + trr.iloc[i]; vals.append(a_ + b_)
            if i + 1 < len(cv.index) and cv.index[i + 1].month != d.month: tot = a_ + b_; a_, b_ = 0.7 * tot, 0.3 * tot
        out["versions"][f"{base_name} 70% + trend 30% (carved out, monthly)"] = st(pd.Series(vals, index=cv.index))
    m1 = CURVES["LIVE v3.2"].resample("ME").last().pct_change().dropna(); m2 = (1 + EX.reindex(CURVES["LIVE v3.2"].index).fillna(0)).cumprod().resample("ME").last().pct_change().dropna()
    out["monthly_corr_v32_vs_overlay"] = round(float(m1.corr(m2)), 2)
    rng = np.random.default_rng(7); cv = CURVES["LIVE v3.2"]; dr = cv.pct_change().fillna(0); base_py = out["versions"]["LIVE v3.2"]["per_year_pct"]; gains = []
    for _ in range(500 if not DRY else 30):
        exp_, _r = sleeve(lambda t: rng.random(TRd.shape[1]) < onrate)
        e_ = pd.Series(exp_, index=pd.DatetimeIndex(S.dates)).reindex(cv.index).fillna(0); c = (1 + dr + 0.5 * (e_ - 0.01 / 252)).cumprod()
        gains.append(round(100 * ((c.iloc[-1] / c.iloc[0]) ** (252 / len(c)) - 1), 2) - base_py)
    real = out["versions"]["LIVE v3.2 + trend stacked 50% | cost 1%"]; g_real = real["per_year_pct"] - base_py
    out["placebo_50pct_cost1"] = {"n": len(gains), "real_gain_pts": round(g_real, 1), "placebo_gain_p10": round(float(np.percentile(gains, 10)), 1), "placebo_gain_median": round(float(np.median(gains)), 1),
                                  "placebo_gain_p90": round(float(np.percentile(gains, 90)), 1), "real_beats_pct": round(100 * float(np.mean(np.array(gains) < g_real)), 1)}
    b0 = out["versions"]["LIVE v3.2"]; b2 = out["versions"]["LIVE v3.2 | 2x costs"]; r2 = out["versions"]["LIVE v3.2 | 2x costs + trend stacked 50% | cost 1%"]
    v = {"gain_pts_per_year": round(g_real, 1), "gain_at_least_1pt": bool(g_real >= 1.0), "worst_drop_change_pts": round(real["worst_drop_pct"] - b0["worst_drop_pct"], 1),
         "worst_drop_ok": bool(real["worst_drop_pct"] >= b0["worst_drop_pct"] - 2), "better_both_halves": bool(real["2016-2020"] > b0["2016-2020"] and real["2021-2026"] > b0["2021-2026"]),
         "wins_with_2x_costs": bool(r2["per_year_pct"] > b2["per_year_pct"]), "beats_90pct_placebos": bool(out["placebo_50pct_cost1"]["real_beats_pct"] >= 90)}
    v["worth_adding"] = all(v[k] for k in ("gain_at_least_1pt", "worst_drop_ok", "better_both_halves", "wins_with_2x_costs", "beats_90pct_placebos")); out["verdict"] = v
    for k_, o_ in out["versions"].items(): print(f"TS {k_:62s} {o_['per_year_pct']}%/yr worst {o_['worst_drop_pct']} sharpe {o_['sharpe']} | 16-20 {o_['2016-2020']} 21-26 {o_['2021-2026']}", flush=True)
    print("TS placebo", out["placebo_50pct_cost1"], "| verdict", v, flush=True)
    # ---- Dec 5 (2): REAL managed-futures funds instead of the home-made long-or-cash sleeve (real funds also go SHORT, fees already in the price).
    # Overlay = fund daily return minus T-bills (what stacking adds on top). 'extra 1%' = 1%/yr more for the stacking itself.
    # Rules fixed BEFORE running: worth adding only if, with BOTH full-window funds (AQMIX and ASFYX, 2016-2026), the 50% stack with the extra 1%
    # adds >= 1 pt/yr, the worst drop is no more than 2 pts worse, it is better in both 2016-2020 and 2021-2026, and it still wins with 2x trading costs.
    # DBMF (2019+) and KMLM (2021+) are shown over their own shorter windows as supporting evidence.
    def st2(c):
        c = c / c.iloc[0]; y_ = len(c) / 252; r = c.pct_change().dropna()
        o = {"per_year_pct": round(100 * (c.iloc[-1] ** (1 / y_) - 1), 1), "worst_drop_pct": round(100 * float((c / c.cummax() - 1).min()), 1), "sharpe": round(float(r.mean() / r.std() * np.sqrt(252)), 2), "from": str(c.index[0].date())}
        for nm, a_, b_ in (("2016-2020", "2016-01-01", "2020-12-31"), ("2021-2026", "2021-01-01", "2100-01-01")):
            q = c[(c.index >= a_) & (c.index <= b_)]; o[nm] = round(100 * ((q.iloc[-1] / q.iloc[0]) ** (252 / len(q)) - 1), 1) if len(q) > 120 else None
        yr = c.resample("YE").last(); prev = np.r_[1.0, yr.values[:-1]]; o["years"] = {str(k.year): round(100 * (v / p_ - 1), 1) for k, v, p_ in zip(yr.index, yr.values, prev)}
        return o
    TBs = pd.Series(TB, index=pd.DatetimeIndex(S.dates)); real = {}
    for sym, lbl in (("AQMIX", "AQR Managed Futures fund"), ("ASFYX", "AlphaSimplex Managed Futures fund"), ("DBMF", "iMGP DBi Managed Futures ETF"), ("KMLM", "KFA Mount Lucas Managed Futures ETF")):
        fr = pd.Series(S.chain(sym).values, index=pd.DatetimeIndex(S.dates))
        if fr.notna().sum() < 250: print("TS real fund missing", sym, flush=True); continue
        first = fr.first_valid_index(); rr = {"fund": lbl, "data_from": str(first.date())}
        for base_name in ("LIVE v3.2", "LIVE v3.2 | 2x costs"):
            cv = CURVES[base_name]; cv = cv[cv.index > first]; dr = cv.pct_change().fillna(0); fx = fr.reindex(cv.index).fillna(0) - TBs.reindex(cv.index).fillna(0)
            rr[base_name] = st2(cv)
            for k_ in (0.5, 1.0):
                for fee in (0.0, 0.01):
                    rr[f"{base_name} + {sym} stacked {int(k_ * 100)}%" + (" | extra 1%" if fee else "")] = st2((1 + dr + k_ * (fx - fee / 252)).cumprod())
            if base_name == "LIVE v3.2":
                rr["fund alone"] = st2((1 + fr.reindex(cv.index).fillna(0)).cumprod())
                m1 = cv.resample("ME").last().pct_change().dropna(); m2 = (1 + fr.reindex(cv.index).fillna(0)).cumprod().resample("ME").last().pct_change().dropna(); rr["monthly_corr_with_v32"] = round(float(m1.corr(m2)), 2)
        b0, s0 = rr["LIVE v3.2"], rr[f"LIVE v3.2 + {sym} stacked 50% | extra 1%"]; b2, s2 = rr["LIVE v3.2 | 2x costs"], rr[f"LIVE v3.2 | 2x costs + {sym} stacked 50% | extra 1%"]
        halves_ok = all(s0[h] is not None and b0[h] is not None and s0[h] > b0[h] for h in ("2016-2020", "2021-2026")) if b0["2016-2020"] is not None else None
        rr["check_50pct_extra1"] = {"gain_pts": round(s0["per_year_pct"] - b0["per_year_pct"], 1), "worst_drop_change_pts": round(s0["worst_drop_pct"] - b0["worst_drop_pct"], 1),
                                    "better_both_halves": halves_ok, "wins_with_2x_costs": bool(s2["per_year_pct"] > b2["per_year_pct"]),
                                    "passes": bool(s0["per_year_pct"] - b0["per_year_pct"] >= 1.0 and s0["worst_drop_pct"] >= b0["worst_drop_pct"] - 2 and halves_ok is not False and s2["per_year_pct"] > b2["per_year_pct"])}
        real[sym] = rr
        print(f"TS REAL {sym} from {rr['data_from']}: v3.2 {b0['per_year_pct']}/{b0['worst_drop_pct']} -> +50% {s0['per_year_pct']}/{s0['worst_drop_pct']} | fund alone {rr['fund alone']['per_year_pct']}/{rr['fund alone']['worst_drop_pct']} corr {rr['monthly_corr_with_v32']} | {rr['check_50pct_extra1']}", flush=True)
    full = [real[k]["check_50pct_extra1"]["passes"] for k in ("AQMIX", "ASFYX") if k in real]
    out["real_funds"] = real; out["real_funds_verdict"] = {"full_window_funds_tested": [k for k in ("AQMIX", "ASFYX") if k in real], "worth_adding": bool(full) and all(full)}
    print("TS REAL verdict", out["real_funds_verdict"], flush=True); TSRES = out
json.dump({"note": __doc__, "trend_stack": TSRES, "walk_forward": WFR, "beat_info": globals().get("BEATINFO"), "overnight_split": globals().get("ONSPLIT"), "limit_fill_stats": {k_: {"orders": v_[0], "filled": v_[1], "fill_pct": round(100 * v_[1] / max(1, v_[0]), 1)} for k_, v_ in (globals().get("LST") or {}).items()}, "connors_block_rates": {k_: {"dips_seen": v_[0], "blocked_pct": round(100 * v_[1] / max(1, v_[0]), 1)} for k_, v_ in (globals().get("CFC") or {}).items()}, "built": str(pd.Timestamp.today().date()), "dry": DRY or None, "period_start": ds[tr0], "fallbacks": BAD, "park_value_lookups": PSTAT, "half_days": sum(v != 945 for v in FINC.values()), "fair_volume": FAIR, "fair_volume_stats": VSTAT, "alpaca_calls": CALLS[0], "results": RES},
          open(OUT, "w"), indent=1, default=float)
print("wrote", OUT, flush=True)
if os.environ.get("V33") == "NW":
    try:
        B, B2 = RES["LIVE now"], RES["LIVE now | 2x costs"]
        yrs = lambda n_: RES.get(f"YEARS: {n_} minus base", {})
        py = lambda n_: RES[n_]["per_year_pct"]
        CANDS = [("skip dips with major company news", ["PLACEBO random skips at the major-news rate (seed 1)", "PLACEBO random skips at the major-news rate (seed 2)"], []),
                 ("skip dips with any company news", ["PLACEBO random skips at the any-news rate (seed 1)", "PLACEBO random skips at the any-news rate (seed 2)"], []),
                 ("skip one-day crashes of 7%+", ["PLACEBO random skips at the 7%-crash rate (seed 1)", "PLACEBO random skips at the 7%-crash rate (seed 2)"], ["skip one-day crashes of 5%+", "skip one-day crashes of 10%+"]),
                 ("max 3 new dip buys a day", [], ["max 4 new dip buys a day"]), ("max 4 new dip buys a day", [], ["max 3 new dip buys a day", "max 5 new dip buys a day"])]
        L = ["", "=" * 100, "PLAIN-ENGLISH SUMMARY (Dec 12 2026) - dip bot: can skipping 'reasoned' dips raise the win rate AND the return?",
             "Test: 5-minute replay 2016-2026 of the LIVE rules (v3.2 + earnings filter). One change at a time. PLACEBO = skip random dips at the same rate.",
             "Research only, not financial advice.", "", f"{'version':<56}{'per year':>9}{'worst':>8}{'win %':>7}{'avg trade':>10}{'trades/mo':>10}"]
        for n_ in [k for k in RES if not k.startswith("YEARS") and "2x costs" not in k]:
            r_ = RES[n_]; L.append(f"{n_[:55]:<56}{r_['per_year_pct']:>8}%{r_['worst_drop_pct']:>7}%{str(r_.get('win_pct', '')):>7}{str(r_.get('avg_trade_pct', '')) + '%':>10}{r_['trades_per_month']:>10}")
        L.append("2x costs: " + " | ".join(f"{k.replace(' | 2x costs', '')}: {v['per_year_pct']}%" for k, v in RES.items() if k.endswith("2x costs") and not k.startswith("YEARS")))
        good = []
        for n_, plac, nbr in CANDS:
            x, x2 = RES[n_], RES.get(n_ + " | 2x costs")
            c = {"a) beats LIVE now by >= 0.3 pt/yr": py(n_) - B["per_year_pct"] >= 0.3,
                 "b) still wins with 2x costs": bool(x2) and x2["per_year_pct"] > B2["per_year_pct"],
                 "c) worst drop no more than 1 pt deeper": x["worst_drop_pct"] >= B["worst_drop_pct"] - 1.0,
                 "d) better in at least 6 of the 11 years": yrs(n_).get("years_better", 0) >= 6}
            if plac: c["e1) beats both placebos by >= 0.3 pt/yr"] = all(py(n_) - py(p_) >= 0.3 for p_ in plac)
            if nbr: c["e2) a neighbour (" + " / ".join(nbr) + ") also beats LIVE now"] = any(py(q_) > B["per_year_pct"] for q_ in nbr)
            ok = all(c.values()); good += [n_] if ok else []
            L += ["", f"{n_}: " + ("PASSES every rule" if ok else "does not pass") + f"  ({py(n_)}% vs {B['per_year_pct']}%, win {x.get('win_pct')}% vs {B.get('win_pct')}%)",
                  "  year by year vs LIVE now (pts): " + "  ".join(f"{y}: {v:+}" for y, v in yrs(n_).get("by_year", {}).items())]
            L += [f"  [{'PASS' if v else 'FAIL'}] {k}" for k, v in c.items()]
        L += ["", "VERDICT: " + (f"Worth a PAPER twin: {', '.join(good)}. Do not change the live bot until it holds up on paper." if good else
                                "Keep today's rules. None of the three ideas beat today's rules reliably over 2016-2026."),
              f"Full numbers: {OUT}; this summary: {OUT.replace('.json', '_summary.txt')} (branch research/dip-trend150).", "=" * 100]
        print("\n".join(L), flush=True); open(OUT.replace(".json", "_summary.txt"), "w").write("\n".join(L) + "\n")
    except Exception as e: print("summary failed:", e, flush=True)

if os.environ.get("V33") == "MH":
    try:
        B, B2 = RES["LIVE now | time limit 5 days | buys from 10:00"], RES["LIVE now | 2x costs"]
        yrs = lambda n_: RES.get(f"YEARS: {n_} minus base", {})
        def check(n_, nb):
            x, x2 = RES[n_], RES.get(n_ + " | 2x costs")
            c = {"a) beats LIVE now by >= 0.3 pt/yr": x["per_year_pct"] - B["per_year_pct"] >= 0.3,
                 "b) still wins with 2x costs": bool(x2) and x2["per_year_pct"] > B2["per_year_pct"],
                 "c) worst drop no more than 1 pt deeper": x["worst_drop_pct"] >= B["worst_drop_pct"] - 1.0,
                 "d) better in at least 6 of the 11 years": yrs(n_).get("years_better", 0) >= 6,
                 f"e) neighbour '{nb}' also beats LIVE now": RES[nb]["per_year_pct"] > B["per_year_pct"]}
            return c, all(c.values())
        L = ["", "=" * 100, "PLAIN-ENGLISH SUMMARY (Dec 12 2026) - dip bot: shorter/longer time limit, later first buy check",
             "Why: in Sai's 22 live trades, all 16 that bounced within 2 days won; 4 of the 5 that hit the 5-day limit lost; every loser was a 10:00/10:15 buy.",
             "Test: 5-minute replay 2016-2026 of the LIVE rules (v3.2 + earnings filter). One change at a time. Research only, not financial advice.", "",
             f"{'version':<48}{'per year':>10}{'worst drop':>12}{'2016-20':>9}{'2021-26':>9}{'trades/mo':>11}{'win %':>7}"]
        for n_ in [k for k in RES if not k.startswith("YEARS") and "2x costs" not in k]:
            r_ = RES[n_]; L.append(f"{n_[:47]:<48}{r_['per_year_pct']:>9}%{r_['worst_drop_pct']:>11}%{r_['2016-2020']:>9}{r_['2021-2026']:>9}{r_['trades_per_month']:>11}{r_.get('win_pct', ''):>7}")
        L.append("2x costs: " + " | ".join(f"{k.replace(' | 2x costs', '')}: {v['per_year_pct']}%" for k, v in RES.items() if k.endswith("2x costs") and not k.startswith("YEARS")))
        verdicts = []
        for n_, nb in (("time limit 3 days", "time limit 4 days"), ("time limit 4 days", "time limit 3 days"), ("first buy check 10:30", "first buy check 11:00"), ("first buy check 11:00", "first buy check 10:30")):
            c, ok = check(n_, nb); verdicts.append((n_, ok))
            L += ["", f"{n_}: " + ("PASSES every rule" if ok else "does not pass"), "  year by year vs LIVE now (pts): " + "  ".join(f"{y}: {v:+}" for y, v in yrs(n_).get("by_year", {}).items())]
            L += [f"  [{'PASS' if v else 'FAIL'}] {k}" for k, v in c.items()]
        good = [n_ for n_, ok in verdicts if ok]
        L += ["", "VERDICT: " + (f"Worth a PAPER twin: {', '.join(good)}. Do not change the live bot until it holds up on paper." if good else
                                "Keep today's rules (5-day limit, buys from 10:00). The pattern in the 22 live trades does not hold up over 2016-2026."),
              f"Full numbers: {OUT}; this summary: {OUT.replace('.json', '_summary.txt')} (branch research/dip-trend150).", "=" * 100]
        print("\n".join(L), flush=True); open(OUT.replace(".json", "_summary.txt"), "w").write("\n".join(L) + "\n")
    except Exception as e: print("summary failed:", e, flush=True)

if os.environ.get("V33") == "TR":
    try:
        g = lambda m_, c="": RES[f"LIVE now | stock above its {m_}-day" + c]
        b, t15, b2, t2 = g(200), g(150), g(200, " | 2x costs"), g(150, " | 2x costs")
        yb = RES["YEARS: LIVE now | stock above its 150-day minus base"]
        chk = {"a) 150-day beats 200-day by >= 0.3 pt/yr": t15["per_year_pct"] - b["per_year_pct"] >= 0.3,
               "b) still wins with 2x costs": t2["per_year_pct"] > b2["per_year_pct"],
               "c) worst drop no more than 1 pt deeper": t15["worst_drop_pct"] >= b["worst_drop_pct"] - 1.0,
               "d) better in at least 6 of the 11 years": yb["years_better"] >= 6,
               "e) 125-day and 175-day not worse than 200-day by > 0.2": all(g(m_)["per_year_pct"] >= b["per_year_pct"] - 0.2 for m_ in (125, 175))}
        ok = all(chk.values())
        L = ["", "=" * 100, "PLAIN-ENGLISH SUMMARY (Dec 10 2026) - dip bot: which average should the stock's own uptrend check use?",
             "Test: 5-minute replay 2016-2026 of the LIVE rules (v3.2: 15-minute checks, +5% target, 3:45 step, earnings filter, parking).",
             "Only change: a dip stock must be above its own N-day average (today N = 200). ETFs keep 200. Research only, not financial advice.", ""]
        L.append(f"{'average':<10}{'per year':>10}{'worst drop':>12}{'Sharpe':>8}{'2016-20':>9}{'2021-26':>9}{'trades/mo':>11}")
        for m_ in (100, 125, 150, 175, 200, 250):
            r_ = g(m_); L.append(f"{str(m_) + '-day':<10}{r_['per_year_pct']:>9}%{r_['worst_drop_pct']:>11}%{str(r_.get('sharpe', '')):>8}{r_['2016-2020']:>9}{r_['2021-2026']:>9}{r_['trades_per_month']:>11}" + ("   <- today" if m_ == 200 else ""))
        L += [f"2x costs: 200-day {b2['per_year_pct']}% vs 150-day {t2['per_year_pct']}%",
              "Year by year, 150-day minus 200-day (pts): " + "  ".join(f"{y}: {v:+}" for y, v in yb["by_year"].items()), "",
              "Pass rules (written before the run):"] + [f"  [{'PASS' if v else 'FAIL'}] {k}" for k, v in chk.items()]
        L += ["", "VERDICT: " + ("150-day passed every rule. Next step: add a PAPER twin with the 150-day rule; change the live bot only if it holds up on paper."
                                if ok else "Keep the 200-day average. The 150-day did not pass every rule on the live-rules replay, so the daily-test gain is not reliable enough."),
              f"Full numbers: {OUT}; this summary: {OUT.replace('.json', '_summary.txt')} (branch research/dip-trend150).", "=" * 100]
        print("\n".join(L), flush=True)
        open(OUT.replace(".json", "_summary.txt"), "w").write("\n".join(L) + "\n")
    except Exception as e: print("summary failed:", e, flush=True)
