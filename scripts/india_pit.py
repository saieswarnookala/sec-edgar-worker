"""India strategies on SURVIVORSHIP-FREE data (Nov 21 2026). Research only, not financial advice.
Source: NSE daily bhavcopy archives (every stock traded each day, including ones later delisted / merged / suspended), 2006-2026,
cached privately in R2 (nse/bhav/<year>.json.gz). Daily return = CLOSE / PREVCLOSE - 1 (NSE adjusts PREVCLOSE on ex-dates for splits and
bonuses; checked below on known events). Prices exclude dividends (~1.3%/yr for Nifty), same for the Nifty 50 benchmark.
MODE fetch: download/cache missing days. MODE run: the tests (see run()). DRY=1: fake data."""
import os, sys, io, json, time, zipfile, urllib.request, urllib.parse
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
DRY = os.environ.get("DRY") == "1"
WKX = os.environ.get("WEEKLY") == "1"   # Dec 7: rerun a battery on the Monday-only exit version (timing test winner)
DEEP = os.environ.get("MODE") in ("deep", "deepguide", "smallacct", "etffilter", "smallacct2", "smallacct3", "sizegrid", "dexitcheck", "s2check", "s2exit", "s2more", "s2morefix", "small", "timing", "taxtiming", "smallweekly", "alphaweekly", "taxsmart", "taxdiag", "lowattn", "liqonly", "realpark", "pbo", "copygap", "monitor", "fundmatch", "filtvar", "rebalcal", "malen")                      # Dec 6 2026: use NSE's archive back to 1995 (index = Sensex before Nifty's Yahoo start)
DEEP_START = os.environ.get("DEEP_START", "1998-01-01")
if not DRY: import r2cache
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0 Safari/537.36", "Accept": "*/*", "Referer": "https://www.nseindia.com/"}
MON = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
SERIES = {"EQ", "BE", "BZ"}
def get(u, tries=4):
    for a in range(tries):
        try: return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40).read()
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            time.sleep(3 * (a + 1))
        except Exception: time.sleep(3 * (a + 1))
    return None
KEEP_YAHOO = ("^NSEI", "^BSESN", "^CRSLDX", "GOLDBEES.NS", "NIFTYBEES.NS", "LIQUIDBEES.NS", "GC=F", "INR=X")   # Dec 6 2026: saved in R2 (yahoo/<sym>.json.gz)
def yahoo_live(sym, start="2006-01-01"):
    p1 = int(pd.Timestamp(start).timestamp())
    b = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?period1={p1}&period2={int(time.time())}&interval=1d")
    j = json.loads(b)["chart"]["result"][0]; q = j["indicators"]["quote"][0]
    adj = (j["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q["close"]
    s = pd.Series(adj, index=pd.to_datetime(j["timestamp"], unit="s").normalize()).dropna(); return s[~s.index.duplicated(keep="last")]
def yahoo(sym, start="2006-01-01"):
    """Yahoo daily series. For the index / gold / FX series in KEEP_YAHOO a copy lives in R2: refreshed on each good fetch
    (old days Yahoo no longer returns are kept), used instead when Yahoo fails."""
    if DRY or sym not in KEEP_YAHOO: return yahoo_live(sym, start)
    key = "yahoo/" + sym.replace("^", "IDX_").replace("=", "_") + ".json.gz"
    try: live = yahoo_live(sym, "1990-01-01")
    except Exception as e: live = None; print("yahoo live failed for", sym, str(e)[:80], "- using the R2 copy", flush=True)
    old = r2cache.load(key) or {}
    if live is not None and len(live):
        merged = {**old, **{str(k.date()): float(v) for k, v in live.items()}}
        if len(merged) != len(old) or str(live.index[-1].date()) not in old: r2cache.save(key, merged)
    else: merged = old
    if not merged: raise RuntimeError(f"no Yahoo data and no R2 copy for {sym}")
    s = pd.Series(merged); s.index = pd.to_datetime(s.index); s = s.sort_index()
    return s[s.index >= pd.Timestamp(start)]
def cache_yahoo():
    for sym in KEEP_YAHOO:
        s = yahoo(sym, "1990-01-01"); print("YAHOO SAVED", sym, s.index[0].date(), "->", s.index[-1].date(), len(s), "days", flush=True)
def bhav(d):
    """{symbol: [open, high, low, close, prevclose, traded value Rs]} for EQ/BE/BZ series on date d"""
    if d < pd.Timestamp("2024-07-08"):
        u = f"https://nsearchives.nseindia.com/content/historical/EQUITIES/{d.year}/{MON[d.month-1]}/cm{d.day:02d}{MON[d.month-1]}{d.year}bhav.csv.zip"
    else: u = f"https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{d:%Y%m%d}_F_0000.csv.zip"
    b = get(u)
    if not b: return None
    z = zipfile.ZipFile(io.BytesIO(b)); df = pd.read_csv(io.BytesIO(z.read(z.namelist()[0])))
    df.columns = [c.strip() for c in df.columns]
    if "TckrSymb" in df.columns:
        df = df.rename(columns={"TckrSymb": "SYMBOL", "SctySrs": "SERIES", "OpnPric": "OPEN", "HghPric": "HIGH", "LwPric": "LOW", "ClsPric": "CLOSE", "PrvsClsgPric": "PREVCLOSE", "TtlTrfVal": "TOTTRDVAL"})
    df = df[df.SERIES.astype(str).str.strip().isin(SERIES)]
    return {str(r.SYMBOL).strip(): [float(r.OPEN), float(r.HIGH), float(r.LOW), float(r.CLOSE), float(r.PREVCLOSE), float(r.TOTTRDVAL)] for r in df.itertuples()}
def fetch():
    days = [d for d in yahoo("^NSEI").index if d >= pd.Timestamp("2006-06-01")]
    for y in sorted({d.year for d in days}):
        key = f"nse/bhav/{y}.json.gz"; cache = r2cache.load(key) or {}; miss = [d for d in days if d.year == y and str(d.date()) not in cache]
        print(y, "cached", len(cache), "missing", len(miss), flush=True); n = 0
        for d in miss:
            x = bhav(d); cache[str(d.date())] = x or {}; n += 1; time.sleep(0.4)
            if n % 60 == 0: r2cache.save(key, cache); print(" ", y, n, "of", len(miss), flush=True)
        if miss: r2cache.save(key, cache)
        print(y, "done:", sum(1 for v in cache.values() if v), "days with data", flush=True)
def fetch_deep(a="1995-01-02", z="2007-09-14"):
    """every weekday a..z from NSE's archive (holidays come back 404 and are stored empty). Our old calendar came from Yahoo's Nifty (from 2007-09-17)."""
    days = pd.bdate_range(a, z)
    for y in sorted({d.year for d in days}):
        key = f"nse/bhav/{y}.json.gz"; cache = r2cache.load(key) or {}; miss = [d for d in days if d.year == y and str(d.date()) not in cache]
        print("DEEP FETCH", y, "cached", len(cache), "missing", len(miss), flush=True); n = 0
        for d in miss:
            x = bhav(d); cache[str(d.date())] = x or {}; n += 1; time.sleep(0.35)
            if n % 80 == 0: r2cache.save(key, cache)
        if miss: r2cache.save(key, cache)
        print("DEEP FETCH", y, "done:", sum(1 for v in cache.values() if v), "days with data", flush=True)
def load():
    """daily DataFrames (dates x symbols): close, prevclose, open, high, low, traded value"""
    if DRY:
        rng = np.random.default_rng(2); ix = pd.bdate_range("2006-06-01", "2026-11-20"); syms = [f"S{i}" for i in range(300)]
        C = pd.DataFrame(100 * np.exp(np.cumsum(rng.normal(0.0003, 0.022, (len(ix), len(syms))), axis=0)), index=ix, columns=syms)
        for i in range(0, 300, 7): C.iloc[rng.integers(500, len(ix)):, i] = np.nan          # delistings
        PC = C.shift(1); O = PC * (1 + rng.normal(0, 0.006, C.shape)); V = pd.DataFrame(rng.lognormal(18, 1.0, C.shape), index=ix, columns=syms).where(C.notna())
        return C, PC, O, C * 1.01, C * 0.99, V
    rows = {}
    for y in range(1995 if DEEP else 2006, pd.Timestamp.today().year + 1):
        c = r2cache.load(f"nse/bhav/{y}.json.gz") or {}; rows.update({d: v for d, v in c.items() if v})
    dates = sorted(rows); ix = pd.to_datetime(dates); syms = sorted({s for d in dates for s in rows[d]}); si = {s: i for i, s in enumerate(syms)}
    A = np.full((6, len(dates), len(syms)), np.nan, dtype=np.float32)
    for t, d in enumerate(dates):
        for s, v in rows[d].items(): A[:, t, si[s]] = v
    mk = lambda k: pd.DataFrame(A[k], index=ix, columns=syms)
    return mk(3), mk(4), mk(0), mk(1), mk(2), mk(5)
def probe():
    """Dec 6 2026: what NSE / free sources serve BEFORE Sep 2007 (our calendar came from Yahoo's Nifty, which starts 2007-09-17)."""
    out = {"bhav": {}, "yahoo_first_day": {}, "other": {}}
    for d in ["1994-11-14", "1995-06-01", "1998-06-01", "2000-01-03", "2001-06-01", "2003-01-02", "2005-06-01", "2006-01-02", "2007-06-01", "2007-09-03"]:
        dd = pd.Timestamp(d); u = f"https://nsearchives.nseindia.com/content/historical/EQUITIES/{dd.year}/{MON[dd.month-1]}/cm{dd.day:02d}{MON[dd.month-1]}{dd.year}bhav.csv.zip"
        b = get(u, tries=2); r = {"ok": bool(b)}
        if b:
            try:
                z = zipfile.ZipFile(io.BytesIO(b)); df = pd.read_csv(io.BytesIO(z.read(z.namelist()[0]))); df.columns = [c.strip() for c in df.columns]
                r.update(cols=list(df.columns), rows=len(df), eq=int(df.SERIES.astype(str).str.strip().isin(SERIES).sum()),
                         parsed=len(bhav(dd) or {}), sample=df[df.SERIES.astype(str).str.strip() == "EQ"].head(2).to_dict("records"))
            except Exception as e: r["err"] = str(e)[:200]
        out["bhav"][d] = r; print("BHAV", d, json.dumps(r, default=str)[:700], flush=True); time.sleep(1)
    for sym in ("^NSEI", "^BSESN", "^CRSLDX", "NIFTYBEES.NS", "GOLDBEES.NS", "GC=F", "INR=X"):
        try: s = yahoo(sym, "1990-01-01"); out["yahoo_first_day"][sym] = [str(s.index[0].date()), len(s)]
        except Exception as e: out["yahoo_first_day"][sym] = "fail " + str(e)[:80]
        print("YAHOO", sym, out["yahoo_first_day"][sym], flush=True)
    for nm, u in (("nse_index_close_2005", "https://nsearchives.nseindia.com/content/indices/ind_close_all_03012005.csv"),
                  ("nse_index_close_2008", "https://nsearchives.nseindia.com/content/indices/ind_close_all_02012008.csv"),
                  ("fred_usdinr", "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DEXINUS"),
                  ("fred_gold_lbma", "https://fred.stlouisfed.org/graph/fredgraph.csv?id=GOLDPMGBD228NLBM")):
        b = get(u, tries=2); txt = b.decode("utf-8", "ignore") if b else ""
        out["other"][nm] = {"ok": bool(b), "bytes": len(b or b""), "head": txt[:300], "lines": txt.count("\n")}
        print("OTHER", nm, json.dumps(out["other"][nm])[:500], flush=True)
    os.makedirs("data", exist_ok=True); json.dump(out, open("data/india_probe.json", "w"), indent=1, default=str)
if __name__ == "__main__" and (sys.argv[1:2] or ["run"])[0] == "probe": probe(); sys.exit(0)
if __name__ == "__main__" and (sys.argv[1:2] or ["run"])[0] == "cacheyahoo": cache_yahoo(); sys.exit(0)
if __name__ == "__main__" and (sys.argv[1:2] or ["run"])[0] == "fetch": fetch(); sys.exit(0)

IIMA = "https://faculty.iima.ac.in/iffm/Indian-Fama-French-Momentum/DATA/"
def iima_check(dates, START, curves, nifty_daily):
    """Dec 5 2026: is Indian VALUE worth buying company data for? Uses the free IIMA (Agarwalla, Jacob, Varma) factor library,
    survivorship-bias adjusted, monthly. Rules fixed BEFORE running: value is worth pursuing only if
      (a) HML (value factor) earned > 0 in BOTH 2009-2018 and 2019-latest,
      (b) our realistic momentum basket's monthly excess return correlates < 0.2 with HML, and
      (c) a 30% big-value / 70% basket blend (monthly rebalance, value leg charged 1%/yr for fund costs) has a better
          return-to-worst-drop ratio than the basket alone in BOTH halves.
    IIMA portfolios are paper portfolios (no costs, not directly investable)."""
    import re
    def fetch(kind):
        if DRY:
            rng = np.random.default_rng(len(kind)); ms = pd.period_range("1993-10", "2025-12", freq="M")
            cols = {"FourFactors_and_Market_Returns": ["SMB %", "HML %", "WML %", "MF %", "RF %"], "Size_Value_Portfolio_Returns": ["SL %", "SM %", "SH %", "BL %", "BM %", "BH %"],
                    "Size_Momentum_Portfolio_Returns": ["SL %", "SW %", "BL %", "BW %"]}[kind]
            df = pd.DataFrame(rng.normal(1.0, 6.0, (len(ms), len(cols))), columns=cols); df.insert(0, "Month", [p.strftime("%Y%m") for p in ms])
            return "dry", df.to_csv(index=False)
        for rel in ("2026-12", "2026-09", "2026-06", "2026-03", "2025-12"):
            b = get(f"{IIMA}{rel}_{kind}_Monthly_SurvivorshipBiasAdjusted.csv", tries=2)
            if b and b[:400].count(b",") >= 2 and b"<html" not in b[:400].lower(): return rel, b.decode("utf-8", "replace")
        return None, None
    def parse(txt):
        df = pd.read_csv(io.StringIO(txt)); c0 = df.columns[0]; s = df[c0].astype(str).str.strip()
        idx = None
        for fmt in ("%Y%m", "%Y-%m", "%b-%Y", "%b %Y", "%Y-%m-%d", "%d-%m-%Y", "%m/%d/%Y", "%d/%m/%Y"):
            try: idx = pd.to_datetime(s, format=fmt); break
            except Exception: pass
        if idx is None: idx = pd.to_datetime(s, errors="coerce")
        df.index = pd.PeriodIndex(idx, freq="M"); df = df.drop(columns=[c0]).apply(pd.to_numeric, errors="coerce")
        df = df[df.index.notna()].dropna(how="all")
        out = {}
        for c in df.columns:
            x = df[c]; nm = re.sub(r"\s*%\s*", "", str(c)).strip()
            out[nm] = x / 100 if ("%" in str(c) or x.abs().median() > 0.25) else x
        return pd.DataFrame(out)
    R, raw = {}, {}
    for kind in ("FourFactors_and_Market_Returns", "Size_Value_Portfolio_Returns", "Size_Momentum_Portfolio_Returns"):
        rel, txt = fetch(kind)
        if not txt: print("IIMA download failed:", kind, flush=True); continue
        raw[kind] = {"release": rel, "first_lines": txt.splitlines()[:4]}; R[kind] = parse(txt)
        print("IIMA", kind, rel, list(R[kind].columns), R[kind].index[0], "->", R[kind].index[-1], flush=True)
    OUT = {"note": iima_check.__doc__, "built": str(pd.Timestamp.today().date()), "files": raw}
    if "FourFactors_and_Market_Returns" not in R:
        json.dump(OUT, open("data/india_iima.json" if not DRY else "/tmp/india_iima_dry.json", "w"), indent=1, default=str); return
    F = R["FourFactors_and_Market_Returns"]
    col = lambda df, *keys: next((c for c in df.columns if any(re.fullmatch(k, c, re.I) for k in keys)), None)
    cS, cH, cW, cM, cR = col(F, "SMB.*"), col(F, "HML.*", "VMG.*"), col(F, "WML.*", "UMD.*", "MOM.*"), col(F, "MF.*", "RM.?RF.*", "MKT.*", "RMRF.*"), col(F, "RF.*")
    OUT["columns_used"] = {"SMB": cS, "HML": cH, "WML": cW, "market_minus_rf": cM, "RF": cR}
    rf = F[cR] if cR else pd.Series(1.06 ** (1 / 12) - 1, index=F.index)
    SV, SM = R.get("Size_Value_Portfolio_Returns"), R.get("Size_Momentum_Portfolio_Returns")
    bigval = col(SV, "BH", "BV", r".*\bBV\b.*", r".*\bBH\b.*", "BIG.*HIGH.*") if SV is not None else None
    bigwin = col(SM, "BW", r".*\bBW\b.*", "BIG.*WIN.*") if SM is not None else None
    OUT["columns_used"].update({"big_value": bigval, "big_winners": bigwin})
    def mret(curve):
        s = pd.Series(curve, index=dates).iloc[START - 1:]; m = s.resample("ME").last(); r = m.pct_change().dropna(); r.index = r.index.to_period("M"); return r
    B = {k: mret(c) for k, c in curves.items()}
    nif = mret(np.cumprod(1 + nifty_daily))
    last = min(F.index[-1], max(b.index[-1] for b in B.values())); first = pd.Period("2009-01", "M")
    win = lambda x, a=first, b=last: x[(x.index >= a) & (x.index <= b)]
    def ann(x): x = x.dropna(); return round(100 * ((1 + x).prod() ** (12 / max(len(x), 1)) - 1), 1)
    def dd(x): c = (1 + x.dropna()).cumprod(); return round(100 * float((c / c.cummax() - 1).min()), 1)
    halves = {"2009_2018": (first, pd.Period("2018-12", "M")), "2019_latest": (pd.Period("2019-01", "M"), last)}
    fac = {"SMB (small minus big)": F[cS], "HML (value minus growth)": F[cH], "WML (momentum)": F[cW], "market minus risk-free": F[cM], "risk-free": rf}
    if bigval: fac["big value portfolio (long only)"] = SV[bigval]
    if bigwin: fac["big winners portfolio (long only)"] = SM[bigwin]
    OUT["window"] = f"{first} to {last}"
    OUT["per_year_pct"] = {k: {"all_since_1993": ann(v), "2009_latest": ann(win(v)), **{h: ann(win(v, *ab)) for h, ab in halves.items()}} for k, v in fac.items() if v is not None}
    key = "basket (liquid hide, realistic)"; b = win(B[key]); ex = b - rf.reindex(b.index)
    OUT["our_basket_per_year_pct"] = {k: {"2009_latest": ann(win(v)), **{h: ann(win(v, *ab)) for h, ab in halves.items()}, "worst_drop_monthly": dd(win(v))} for k, v in B.items()}
    OUT["nifty_per_year_pct"] = {"2009_latest": ann(win(nif)), **{h: ann(win(nif, *ab)) for h, ab in halves.items()}}
    cm = pd.DataFrame({"basket excess": ex, "HML": F[cH], "WML": F[cW], "SMB": F[cS], "market": F[cM]}).dropna()
    OUT["monthly_correlations"] = cm.corr().round(2).to_dict()
    OUT["corr_basket_vs_hml_by_half"] = {h: round(float(win(cm["basket excess"], *ab).corr(win(cm["HML"], *ab))), 2) for h, ab in halves.items()}
    OUT["corr_hml_vs_wml_by_half"] = {h: round(float(win(cm["WML"], *ab).corr(win(cm["HML"], *ab))), 2) for h, ab in halves.items()}
    X = np.column_stack([np.ones(len(cm)), cm["market"], cm["SMB"], cm["HML"], cm["WML"]]); y = cm["basket excess"].values
    beta, *_ = np.linalg.lstsq(X, y, rcond=None); res = y - X @ beta; s2 = res @ res / (len(y) - X.shape[1]); se = np.sqrt(np.diag(s2 * np.linalg.inv(X.T @ X)))
    OUT["four_factor_regression_of_basket"] = {"months": int(len(y)), "alpha_per_year_pct": round(100 * ((1 + beta[0]) ** 12 - 1), 1), "alpha_t": round(float(beta[0] / se[0]), 2),
                                               **{n: {"loading": round(float(beta[i]), 2), "t": round(float(beta[i] / se[i]), 2)} for i, n in enumerate(["market", "SMB", "HML", "WML"], 1)},
                                               "r2": round(float(1 - res.var() / y.var()), 2)}
    if bigval:
        vleg = SV[bigval] - 0.01 / 12; bl = {}
        OUT["value_leg_missing_months"] = [str(x) for x in b.index[vleg.reindex(b.index).isna()]]
        for wv in (0.0, 0.2, 0.3, 0.5, 1.0):
            vl = vleg.reindex(b.index); r_ = (1 - wv) * b + wv * vl.fillna(b); o = {"per_year": ann(r_), "worst_drop": dd(r_)}   # months with no big-value data: that slice stays in the basket
            for h, ab in halves.items(): x = win(r_, *ab); o[h] = {"per_year": ann(x), "worst_drop": dd(x), "return_per_unit_drop": round(ann(x) / max(abs(dd(x)), 0.1), 2)}
            bl[f"{int(100 * wv)}% big value / {int(100 * (1 - wv))}% basket"] = o
        OUT["blends_basket_liquid_hide_with_big_value"] = bl
        b0, b3 = bl["0% big value / 100% basket"], bl["30% big value / 70% basket"]
        better = all(b3[h]["return_per_unit_drop"] > b0[h]["return_per_unit_drop"] for h in halves)
    else: better = None
    hml_pos = all(ann(win(F[cH], *ab)) > 0 for ab in halves.values()); low_corr = float(cm["basket excess"].corr(cm["HML"])) < 0.2
    OUT["verdict"] = {"hml_positive_both_halves": bool(hml_pos), "basket_hml_corr_below_0.2": bool(low_corr), "blend_30pct_better_ratio_both_halves": better,
                      "value_worth_buying_data_for": bool(hml_pos and low_corr and bool(better))}
    print("IIMA RESULT", json.dumps({k: OUT[k] for k in ("per_year_pct", "four_factor_regression_of_basket", "corr_basket_vs_hml_by_half", "verdict")}, default=float), flush=True)
    os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_iima.json" if not DRY else "/tmp/india_iima_dry.json", "w"), indent=1, default=float); print("wrote", flush=True)

ETF_RX = r"(BEES|ETF|IETF|NIFTY|SENSEX|GOLD|SILVER|LIQUID|^SETF|^MON100|^MAFANG|BHARAT22|^MID150|^MOM\d|^ALPHA|^LOWVOL|^QUAL|^NV20|^MAHKTECH|^MASPTOP|^MAKEINDIA|^CONSUM|^INFRA|^PSUBNK|^ESG|^EBBETF|^HDFCSML|^HDFCMID|^ICICIB22|^GILT|^LTGILT|^SDL|^CPSE|^MOREALTY|^MODEFENCE|^AXIS|^TATSILV|^TATAGOLD|^EQUAL)"
def run():
    if DEEP and not DRY: fetch_deep()
    C, PC, O, H, L, V = load()
    keep = [s for s in C.columns if not pd.Series([s]).str.contains(ETF_RX, regex=True).iloc[0]]
    C, PC, O, H, L, V = (x[keep] for x in (C, PC, O, H, L, V))
    dates = C.index; D = len(dates); tick = list(C.columns)
    if DRY: n = pd.Series(100 * np.exp(np.cumsum(np.random.default_rng(3).normal(0.0003, 0.011, D))), index=dates); gold = n * 0 + 100 * np.exp(np.cumsum(np.random.default_rng(4).normal(0.0003, 0.009, D)))
    elif DEEP:
        # index: Nifty 50 from Yahoo's first day (2007-09-17); before that the Sensex's daily moves (Yahoo from 1997-07-01), chained
        ni, se = yahoo("^NSEI", "1990-01-01"), yahoo("^BSESN", "1990-01-01"); f0 = ni.index[0]
        r_ = pd.Series(np.where(dates >= f0, ni.reindex(dates).ffill().pct_change().values, se.reindex(dates).ffill().pct_change().values), index=dates).fillna(0)
        n = 100 * (1 + r_).cumprod()
        # gold in rupees: GOLDBEES from 2009; Dec 2003 - 2008 gold futures x USD/INR less 1%/yr; before Dec 2003 no gold (money parks in the liquid fund)
        gb, gc, fx = yahoo("GOLDBEES.NS", "1990-01-01"), yahoo("GC=F", "1990-01-01"), yahoo("INR=X", "1990-01-01")
        gi = (gc.reindex(dates).ffill() * fx.reindex(dates).ffill()).pct_change() - 0.01 / 248
        gr0 = pd.Series(np.where(dates >= gb.index[0], gb.reindex(dates).ffill().pct_change().values, np.where(dates >= fx.index[0], gi.values, 0.0)), index=dates).fillna(0)
        gold = 100 * (1 + gr0).cumprod()
        print("DEEP index: Sensex until", f0.date(), "then Nifty | gold: none until", fx.index[0].date(), "proxy until", gb.index[0].date(), "then GOLDBEES", flush=True)
    else: n = yahoo("^NSEI").reindex(dates).ffill(); gold = yahoo("GOLDBEES.NS").reindex(dates).ffill()
    print("stocks (ex ETFs):", len(tick), "| days", D, dates[0].date(), "->", dates[-1].date(), flush=True)
    R = (C / PC - 1).where(C.notna() & PC.notna() & (PC > 0))
    # NSE bhavcopy PREVCLOSE is NOT adjusted for splits/bonuses. Price bands cap real moves at 20% for most stocks, so an overnight gap of
    # -18% or worse (or +80% or more: reverse split) is treated as a corporate action: that day keeps only its open -> close move.
    gap = (O / PC - 1).where((O > 0) & (PC > 0))
    ca = ((gap <= -0.18) | (gap >= 0.8) | (R <= -0.30) | (R >= 0.8)).fillna(False)
    rawR = R.copy()
    R = R.mask(ca, ((C / O - 1).where(O > 0)).clip(-0.2, 0.2))
    print("corporate-action days fixed:", int(ca.values.sum()), flush=True)
    if os.environ.get("MODE", "").endswith("fix") or os.environ.get("CAFIX", "1") == "1":   # Dec 7 2026: on by default for every mode (CAFIX=0 = old data)
        # Dec 7 2026 data fix: a masked day whose close-to-close move is normal-sized (> -15% and < +80%) was not a split/bonus (those move
        # the price by -17% or more); the open print was just far below the previous close. Keep the real close-to-close move, not open->close.
        fixm = ca & (rawR > -0.15) & (rawR < 0.8); R = R.mask(fixm, rawR); print("corporate-action fix: real close-to-close moves restored on", int(fixm.values.sum()), "days", flush=True)
    R = R.where(R.abs() < 0.6)
    Rt = R.fillna(0).values
    # validation vs Yahoo adjusted prices (splits/bonuses) for big names
    if not DRY:
        for s in ("RELIANCE", "INFY", "TCS", "HDFCBANK", "ITC", "SBIN"):
            try:
                y = yahoo(s + ".NS", "2010-01-01"); a = (1 + R[s].loc["2010-01-04":].fillna(0)).prod(); b = y.iloc[-1] / y.loc["2010-01-04":].iloc[0]
                print(f"CHECK {s}: NSE growth x{a:.2f} vs Yahoo adjusted x{b:.2f} (Yahoo includes dividends: expect NSE ~15-35% lower)", flush=True)
            except Exception as e: print("CHECK", s, "failed", e)
    tv = V.rolling(120, min_periods=60).median(); RC = C
    halves = [i for i in range(1, D) if dates[i].month in (1, 7) and dates[i - 1].month not in (1, 7)]
    START = int(np.searchsorted(dates.values, np.datetime64(DEEP_START if DEEP else "2009-01-01")))   # NSE archive has only ~72 days of 2007 -> start once 12-month look-backs exist
    traded = C.notna().values
    def members(k):
        M = np.zeros((D, len(tick)), bool); b = halves + [D]
        for a, z in zip(b[:-1], b[1:]):
            row = tv.iloc[a - 1]; row = row[(RC.iloc[a - 1] > 20)].dropna().sort_values(ascending=False)
            M[a:z, [tick.index(s) for s in row.index[:k]]] = True
        return M & traded
    # cumulative (adjusted) price from returns, for averages and look-backs
    P = (1 + R.fillna(0)).cumprod().where(C.notna()); Pf = P.ffill()
    glitch = (R.abs() > 0.35).rolling(6, min_periods=1).max().fillna(0).astype(bool).values
    above = (Pf > Pf.rolling(200, min_periods=180).mean()).values
    over5 = (Pf > Pf.rolling(5).mean()).values
    nr = n.pct_change().fillna(0); nr = nr.where(nr.abs() < 0.2, 0).values
    gr = gold.pct_change().fillna(0); print("gold days dropped (bad prints):", int((gr.abs() >= 0.15).sum()), flush=True); gr = gr.where(gr.abs() < 0.15, 0).values
    gold = pd.Series(np.cumprod(1 + gr), index=dates)
    liq = np.full(D, (1.06) ** (1 / 248) - 1); dv = (1.013) ** (1 / 248) - 1
    ntr = (n > n.rolling(100).mean()).shift(1, fill_value=False).values
    park_dip = np.where(ntr, nr + dv, liq)
    OCr = ((C / O) - 1).where(O > 0).fillna(0).values                  # open -> close return on the buy day
    vr = (V.rolling(5, min_periods=3).mean() / V.rolling(50, min_periods=30).mean().shift(5)).values
    locked = ((H == L) & C.notna()).rolling(60, min_periods=20).mean().values     # share of days stuck at a circuit (high == low)
    def summ(curve, tr=None):
        base = curve[START - 1] if START > 0 and np.isfinite(curve[START - 1]) and curve[START - 1] > 0 else curve[START]
        c = pd.Series(curve[START:] / base, index=dates[START:]); p = c.pct_change().fillna(0); p.iloc[0] = c.iloc[0] - 1; yrs = len(p) / 248   # Nov 22 fix: measure from START, not from the curve's own start (benchmarks started in 2007)
        per = {}
        for a, b in (("2009", "2009"), ("2010", "2015"), ("2016", "2020"), ("2021", "2026")):
            q = p[(p.index >= a) & (p.index <= b + "-12-31")]; per[f"{a}-{b}"] = round(100 * ((1 + q).prod() ** (248 / max(len(q), 1)) - 1), 1)
        o = {"cagr": round(100 * (c.iloc[-1] ** (1 / yrs) - 1), 1), "dd": round(100 * float((c / c.cummax() - 1).min()), 1), "per": per}
        for nm_, a, b in (("train_2009_2018", "2009", "2018-12-31"), ("test_2019_2026", "2019", "2100")):
            q = c[(c.index >= a) & (c.index <= b)]; o[nm_] = {"cagr": round(100 * ((q.iloc[-1] / q.iloc[0]) ** (248 / len(q)) - 1), 1), "dd": round(100 * float((q / q.cummax() - 1).min()), 1)}
        yr = c.resample("YE").last(); g = yr.pct_change(); g.iloc[0] = yr.iloc[0] / c.iloc[0] - 1
        at, carry = 1.0, 0.0                                            # rough after-tax: 20.8% on each year's net gain, losses carried
        for x in g.values:
            gain = at * x; net = gain + carry; tax = 0.208 * net if net > 0 else 0.0; carry = 0.0 if net > 0 else net; at += gain - tax
        o["after_tax_rough_cagr"] = round(100 * (at ** (1 / yrs) - 1), 1)
        if tr: o["trades_per_year"] = round(len(tr) / yrs); o["avg_trade_pct"] = round(100 * float(np.mean(tr)), 2); o["win_pct"] = round(100 * float(np.mean(np.array(tr) > 0)), 1)
        return o
    def dip(lb=5, th=0.12, k=200, mx=5, cost=0.003, filters=False, slots=10):
        M = members(k); rel = (Pf.pct_change(lb).values - n.pct_change(lb).values[:, None])
        S = (rel <= -th) & M & above & ~glitch & ~(np.nan_to_num(vr, nan=9) > 2.0)
        if filters:
            S &= ~(np.nan_to_num(locked, nan=0) >= 0.2)
            tvv = tv.values; S &= ~(tvv < np.nanpercentile(np.where(M, tvv, np.nan), 10, axis=1)[:, None])
        eq = 1.0; curve = np.ones(D); pos = []; tr = []
        for t in range(START, D):
            used = sum(p[2] for p in pos); day = 0.0
            for p in pos:
                g = OCr[t, p[0]] if p[1] == 0 else Rt[t, p[0]]; p[3] *= 1 + g; day += p[2] * g
            day += max(0.0, 1 - used) * park_dip[t]; eq *= 1 + day; keep_ = []
            for p in pos:
                g = OCr[t, p[0]] if p[1] == 0 else Rt[t, p[0]]; p[1] += 1; p[2] *= (1 + g) / (1 + day)
                if p[1] >= mx or over5[t, p[0]] or not traded[t, p[0]]: eq *= 1 - cost * p[2]; tr.append(p[3] - 1 - 2 * cost)
                else: keep_.append(p)
            pos = keep_; used = sum(p[2] for p in pos); held = {p[0] for p in pos}
            if t + 1 < D:                                                # signal at t's close, buy at t+1's open (realistic)
                new = [c for c in sorted(np.where(S[t])[0], key=lambda c: rel[t, c]) if c not in held and traded[t + 1, c]][: max(0, slots - len(pos))]
                for c in new:
                    w = min(1.0 / slots, max(0.0, 1 - used)); used += w
                    if w > 0: pos.append([c, 0, w, 1.0]); eq *= 1 - cost * w
            curve[t] = eq
        return summ(curve, tr), curve
    vol = R.rolling(120, min_periods=80).std()
    SC = {"12-1 month": (Pf.shift(21) / Pf.shift(252) - 1), "6 month": Pf.pct_change(126), "(6m+12m)/volatility": (Pf.pct_change(126) + Pf.pct_change(252)) / (vol * np.sqrt(248))}
    months = [i for i in range(START, D) if dates[i].month != dates[i - 1].month]
    nifty_ok = (n > n.rolling(200).mean()).shift(1, fill_value=False).values
    gtr = (gold > gold.rolling(100).mean()).shift(1, fill_value=False).values
    def mom(k, score, N, freq, filt, hide, cost=0.003):
        Mk = members(k); sc = SC[score].values; ok = Mk & ~glitch & np.isfinite(sc)
        rebal = set(months if freq == "monthly" else [i for i in months if dates[i].month in (1, 7)])
        w = {}; eq = 1.0; curve = np.ones(D); turn = 0.0; inside = True
        hide_r = liq if hide == "liquid" else np.where(gtr, gr, liq)
        for t in range(START, D):
            day = sum(wi * Rt[t, j] for j, wi in w.items()); cash = 1 - sum(w.values())
            day += cash * (hide_r[t] if not inside else liq[t]); eq *= 1 + day
            w = {j: wi * (1 + Rt[t, j]) / (1 + day) for j, wi in w.items()}
            gone = [j for j in w if not traded[t, j]]                     # delisted / suspended: out at the last price
            for j in gone: w.pop(j)
            if t in rebal or (filt == "daily" and inside != bool(nifty_ok[t])):
                inside = bool(nifty_ok[t]) if filt != "none" else True
                if inside:
                    cand = np.where(ok[t])[0]; order = cand[np.argsort(-sc[t, cand])]; rank = {j: r for r, j in enumerate(order)}
                    kept = [j for j in w if rank.get(j, 1e9) < 1.5 * N][:N]; new = kept + [j for j in order if j not in kept][: N - len(kept)]
                    tgt = {j: 1.0 / N for j in new}
                else: tgt = {}
                tv_ = sum(abs(tgt.get(j, 0) - w.get(j, 0)) for j in set(tgt) | set(w)); eq *= 1 - cost * tv_; turn += tv_; w = dict(tgt)
            curve[t] = eq
        o = summ(curve); o.update(universe=f"top {k}", score=score, stocks=N, rebalance=freq, crash_filter=filt, hide_in=hide, turnover_per_year=round(turn / ((D - START) / 248), 1))
        return o, curve
    def pr(lbl, o): print(f"{lbl:64s} {o['cagr']:6.1f}%/yr (after tax ~{o['after_tax_rough_cagr']}) dd {o['dd']:6.1f} | 2009 {o['per']['2009-2009']} 10-15 {o['per']['2010-2015']} 16-20 {o['per']['2016-2020']} 21-26 {o['per']['2021-2026']} | train {o['train_2009_2018']['cagr']} test {o['test_2019_2026']['cagr']}/{o['test_2019_2026']['dd']}" + (f" | {o.get('trades_per_year')} tr/yr avg {o.get('avg_trade_pct')}%" if 'trades_per_year' in o else f" | turn {o.get('turnover_per_year')}x"), flush=True)
    MODE = os.environ.get("MODE", "all")
    if MODE == "factor":
        # Test #5 (factor rotation) + #7 (large vs mid/small switch), Nov 22 2026. niftyindices.com's TRI download now needs a login, so the
        # price-based factor indices are REBUILT here from survivorship-free NSE data (equal weight; NSE's own indices are cap/score weighted).
        # Value and Quality need company financials -> not possible with price data. Index funds: 0.4%/yr fee; switching 0.2% per buy/sell.
        mstarts = [i for i in range(1, D) if dates[i].month != dates[i - 1].month]
        qtr = [i for i in mstarts if dates[i].month in (1, 4, 7, 10)]
        mret = n.pct_change().fillna(0).values
        def build(memb, score, N, rebal, low=False):
            """equal-weight factor index; score(t, cols) -> values (higher = better unless low)"""
            rb = set(i for i in rebal if i >= START - 260); w = {}; eq = 1.0; curve = np.full(D, np.nan); started = False
            for t in range(min(rb), D):
                if w:
                    day = sum(wi * Rt[t, j] for j, wi in w.items()); eq *= 1 + day; w = {j: wi * (1 + Rt[t, j]) / (1 + day) for j, wi in w.items()}
                    for j in [j for j in w if not traded[t, j]]: w.pop(j)
                    if w: s_ = sum(w.values()); w = {j: wi / s_ for j, wi in w.items()}
                if t in rb:
                    cols = np.where(memb[t] & ~glitch[t])[0]
                    v = score(t, cols); okc = np.isfinite(v); cols, v = cols[okc], v[okc]
                    if len(cols) >= N: pick_ = cols[np.argsort(v if low else -v)[:N]]; w = {j: 1.0 / N for j in pick_}; started = True
                if started: curve[t] = eq
            return curve
        M100, M200, M250, M300, M500 = members(100), members(200), members(250), members(300), members(500)
        momsc = SC["(6m+12m)/volatility"].values
        def s_mom(t, cols): return momsc[t, cols]
        def s_lv(t, cols): return np.nanstd(np.where(np.isfinite(R.values[t - 251:t + 1, cols]), R.values[t - 251:t + 1, cols], np.nan), axis=0) if t >= 251 else np.full(len(cols), np.nan)
        def s_alpha(t, cols):
            if t < 251: return np.full(len(cols), np.nan)
            X = R.values[t - 251:t + 1, cols]; m = mret[t - 251:t + 1]; good = np.isfinite(X).sum(0) >= 200
            Xf = np.where(np.isfinite(X), X, 0.0); mm = m - m.mean(); b = (mm[:, None] * (Xf - Xf.mean(0))).sum(0) / (mm ** 2).sum()
            a = (Xf.mean(0) - b * m.mean()) * 248; a[~good] = np.nan; return a
        def s_eq(t, cols): return np.zeros(len(cols))
        print("building factor indices ...", flush=True)
        FX = {"Momentum 30 (top 200, (6m+12m)/vol, 6-monthly)": build(M200, s_mom, 30, halves),
              "Low Vol 30 (top 100, lowest 1-yr volatility, quarterly)": build(M100, s_lv, 30, qtr, low=True),
              "Alpha 50 (top 300, highest 1-yr alpha vs Nifty, quarterly)": build(M300, s_alpha, 50, qtr),
              "Large 100 (top 100, equal weight)": build(M100, s_eq, 100, halves),
              "Mid 150 (ranks 101-250, equal weight)": build(M250 & ~M100, s_eq, 150, halves),
              "Small 250 (ranks 251-500, equal weight)": build(M500 & ~M250, s_eq, 250, halves)}
        FX["Nifty 50 (+1.3% dividends)"] = np.cumprod(1 + nr + dv)
        keys = list(FX); short = {k: k.split(" (")[0] for k in keys}
        IR = {k: np.nan_to_num(np.r_[0, FX[k][1:] / FX[k][:-1] - 1], nan=0.0) for k in keys}
        n_on = (n > n.rolling(100).mean()).values; g_on = (gold > gold.rolling(100).mean()).values
        me = [i - 1 for i in mstarts if i - 1 >= START]                    # month-end rows
        FEE = 0.004 / 248; CST = 0.002
        def engine(pick, freq="M", filt=False):
            reb = set(me if freq == "M" else [i for i in me if dates[i].month in (6, 12)])
            w = {}; pend = None; eq = 1.0; curve = np.full(D, np.nan); sw = 0; turn = 0.0
            for t in range(START, D):
                day = sum(wi * (gr[t] if k == "gold" else liq[t] if k == "liq" else IR[k][t] - FEE) for k, wi in w.items()); eq *= 1 + day
                w = {k: wi * (1 + (gr[t] if k == "gold" else liq[t] if k == "liq" else IR[k][t] - FEE)) / (1 + day) for k, wi in w.items()}
                if pend is not None:
                    tv_ = sum(abs(pend.get(k, 0) - w.get(k, 0)) for k in set(pend) | set(w)); eq *= 1 - CST * tv_; turn += tv_
                    if set(pend) != set(w): sw += 1
                    w = dict(pend); pend = None
                curve[t] = eq if w else np.nan
                if t in reb:
                    tg = pick(t)
                    if tg is None: continue
                    if filt and not n_on[t]: tg = {"gold": 1.0} if g_on[t] else {"liq": 1.0}
                    pend = tg
            c = np.where(np.isfinite(curve), curve, np.nan); first = int(np.argmax(np.isfinite(c))); c[:first] = c[first]
            o = summ(c); yrs_ = (D - START) / 248; o.update(switches_per_year=round(sw / yrs_, 1), turnover_per_year=round(turn / yrs_, 1)); return o
        tr_ = lambda k, t, lb: FX[k][t] / FX[k][t - 21 * lb] - 1 if t - 21 * lb >= 0 and np.isfinite(FX[k][t]) and np.isfinite(FX[k][t - 21 * lb]) else np.nan
        OUTF = {"note": "India factor rotation (#5) and size switch (#7) on factor indices REBUILT from survivorship-free NSE data (equal weight), 2009-2026. "
                        "Signal at month-end close, trade next day. Index-fund fee 0.4%/yr, 0.2% per buy/sell. After-tax rough = 20.8% on each year's net gain. "
                        "No Value/Quality (needs company financials). Paper bot 13 basket for comparison: 32.6%/yr best case, ~27% realistic.",
                "built": str(pd.Timestamp.today().date()), "hold": {}, "blend": {}, "rotation": {}, "size_switch": {}}
        FAC = keys[:3]; SIZE = [keys[6], keys[4], keys[5]]
        for k in keys:
            o = engine(lambda t, k=k: {k: 1.0} if np.isfinite(FX[k][t]) else None); OUTF["hold"][k] = o; pr("HOLD " + k, o)
        for lbl, ks in (("Momentum + Low Vol (50/50)", [keys[0], keys[1]]), ("Momentum + Alpha (50/50)", [keys[0], keys[2]]), ("Momentum + Low Vol + Alpha (1/3 each)", FAC)):
            for filt in (False, True):
                o = engine(lambda t, ks=ks: {k: 1 / len(ks) for k in ks}, "S", filt); kk = lbl + (" + crash filter" if filt else ""); OUTF["blend"][kk] = o; pr("BLEND " + kk, o)
        for uni_l, uni in (("3 factors", FAC), ("3 factors + Nifty 50", FAC + [keys[6]])):
            for lb in (6, 12):
                for top in (1, 2):
                    for freq in ("M", "S"):
                        for filt in (False, True):
                            def pick(t, uni=uni, lb=lb, top=top):
                                sc_ = {k: tr_(k, t, lb) for k in uni}; sc_ = {k: v for k, v in sc_.items() if np.isfinite(v)}
                                b_ = sorted(sc_, key=lambda k: -sc_[k])[:top]; return {k: 1 / len(b_) for k in b_} if b_ else None
                            o = engine(pick, freq, filt); kk = f"{uni_l} | top {top} by {lb}-month return | {'monthly' if freq == 'M' else 'every 6 months'}{' | crash filter' if filt else ''}"
                            OUTF["rotation"][kk] = o; pr("ROT " + kk, o)
        for lbl, uni in (("Large vs Mid", [keys[3], keys[4]]), ("Large vs Mid vs Small", [keys[3], keys[4], keys[5]]), ("Nifty 50 vs Mid vs Small", SIZE)):
            for lb in (6, 12):
                def pick(t, uni=uni, lb=lb):
                    sc_ = {k: tr_(k, t, lb) for k in uni}; sc_ = {k: v for k, v in sc_.items() if np.isfinite(v)}
                    if not sc_: return None
                    b_ = max(sc_, key=sc_.get); return {b_: 1.0} if sc_[b_] > 1.06 ** (lb / 12) - 1 else {"liq": 1.0}
                o = engine(pick); kk = f"{lbl} | best {lb}-month return, liquid fund if none beats 6%/yr | monthly"; OUTF["size_switch"][kk] = o; pr("SIZE " + kk, o)
        mo = pd.DataFrame({short[k]: FX[k] for k in keys}, index=dates).iloc[START:].resample("ME").last().pct_change().dropna()
        OUTF["monthly_correlation"] = mo.corr().round(2).to_dict()
        last = int(np.searchsorted(dates.values, np.datetime64("2026-10-31"), side="right")) - 1
        def win(k, y_):
            a_ = int(np.searchsorted(dates.values, np.datetime64(dates[last] - pd.DateOffset(years=y_)))); v0, v1 = FX[k][a_], FX[k][last]
            return round(100 * ((v1 / v0) ** (1 / y_) - 1), 1) if np.isfinite(v0) and np.isfinite(v1) else None
        OUTF["validation_to_2026_10_31"] = {"official_nse_tri": {"Momentum 30": {"3y": 9.41, "5y": 7.93}, "Low Vol 30": {"3y": 9.79, "5y": 9.13}, "Alpha 50": {"3y": 14.88, "5y": 11.56}, "Nifty 50": {"3y": 7.74, "5y": 6.70}},
                                            "rebuilt_here_no_fees_no_dividends": {short[k]: {"3y": win(k, 3), "5y": win(k, 5)} for k in keys}, "as_of": str(dates[last].date())}
        print("VALIDATION", OUTF["validation_to_2026_10_31"], flush=True)
        rot = OUTF["rotation"]; best = max(rot, key=lambda k: rot[k]["cagr"]); OUTF["best_rotation_hindsight"] = {"version": best, "of": len(rot), **rot[best]}
        os.makedirs("data", exist_ok=True); json.dump(OUTF, open("data/india_factor.json" if not DRY else "/tmp/india_factor_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
    if MODE == "momrobust":
        # Is the India momentum basket (paper bot 13: top 500, (6m+12m)/vol, 20 stocks, monthly, Nifty-100-day filter, gold/liquid) solid or lucky?
        # 1) nearby settings, one at a time and a 3x3x3 grid  2) reshuffle on the 1st/5th/10th/15th trading day of the month
        # 3) different start years  4) 2x and 3x costs  5) placebo: 20 RANDOM stocks from the same top 500, same filter (200 runs).
        Mk = members(500); hide_r = np.where(gtr, gr, liq)
        def score(a_, b_):
            if b_ is None: return (Pf.pct_change(a_) / (vol * np.sqrt(248))).values
            return ((Pf.pct_change(a_) + Pf.pct_change(b_)) / (vol * np.sqrt(248))).values
        SCR = {"(6m+12m)/vol": score(126, 252), "(3m+6m)/vol": score(63, 126), "(3m+12m)/vol": score(63, 252), "(9m+12m)/vol": score(189, 252), "12m/vol": score(252, None), "6m/vol": score(126, None)}
        nma = {m: (n > n.rolling(m).mean()).shift(1, fill_value=False).values for m in (60, 80, 100, 120, 150, 200)}
        mstarts = [i for i in range(1, D) if dates[i].month != dates[i - 1].month]
        def rebal_days(k):
            out = []
            for m0 in mstarts:
                i = m0 + k - 1
                if i < D and dates[i].month == dates[m0].month and i >= START: out.append(i)
            return set(out)
        RB = {k: rebal_days(k) for k in (1, 5, 10, 15)}
        def mom3(sc_key="(6m+12m)/vol", N=20, ma=100, day=1, cost=0.003, rand=None):
            sc = SCR[sc_key]; ok = Mk & ~glitch & np.isfinite(sc); rebal = RB[day]; rng = np.random.default_rng(rand) if rand is not None else None
            w = {}; eq = 1.0; curve = np.ones(D); turn = 0.0; inside = True
            for t in range(START, D):
                day_r = sum(wi * Rt[t, j] for j, wi in w.items()); cash = 1 - sum(w.values())
                day_r += cash * (hide_r[t] if not inside else liq[t]); eq *= 1 + day_r
                w = {j: wi * (1 + Rt[t, j]) / (1 + day_r) for j, wi in w.items()}
                for j in [j for j in w if not traded[t, j]]: w.pop(j)
                if t in rebal:
                    inside = bool(nma[ma][t])
                    if inside:
                        cand = np.where(ok[t])[0]
                        if rng is not None: new = list(rng.choice(cand, size=min(N, len(cand)), replace=False))
                        else:
                            order = cand[np.argsort(-sc[t, cand])]; rank = {j: r for r, j in enumerate(order)}
                            kept = [j for j in w if rank.get(j, 1e9) < 1.5 * N][:N]; new = kept + [j for j in order if j not in kept][: N - len(kept)]
                        tgt = {j: 1.0 / N for j in new}
                    else: tgt = {}
                    tv_ = sum(abs(tgt.get(j, 0) - w.get(j, 0)) for j in set(tgt) | set(w)); eq *= 1 - cost * tv_; turn += tv_; w = dict(tgt)
                curve[t] = eq
            o = summ(curve); o["turnover_per_year"] = round(turn / ((D - START) / 248), 1); return o, curve
        OUTR = {"note": "India momentum basket robustness, NSE survivorship-free 2009-2026, before tax (after-tax rough).", "built": str(pd.Timestamp.today().date()), "one_at_a_time": {}, "grid": [], "start_years": {}, "costs": {}, "placebo": {}}
        base, bc = mom3(); OUTR["base"] = base; pr("BASE paper bot 13 rules", base)
        for lbl, kw in ([(f"stocks {x}", dict(N=x)) for x in (10, 15, 25, 30)] + [(f"score {k}", dict(sc_key=k)) for k in SCR if k != "(6m+12m)/vol"] +
                        [(f"filter {m}-day", dict(ma=m)) for m in (60, 80, 120, 150, 200)] + [(f"reshuffle on trading day {k} of the month", dict(day=k)) for k in (5, 10, 15)]):
            o, _ = mom3(**kw); OUTR["one_at_a_time"][lbl] = o; pr("NEAR " + lbl, o)
        for sk in ("(6m+12m)/vol", "(3m+12m)/vol", "12m/vol"):
            for Nn in (15, 20, 25):
                for m in (80, 100, 150):
                    o, _ = mom3(sc_key=sk, N=Nn, ma=m); OUTR["grid"].append({"score": sk, "stocks": Nn, "filter": m, "cagr": o["cagr"], "dd": o["dd"], "test": o["test_2019_2026"]["cagr"], "after_tax": o["after_tax_rough_cagr"]})
        g = OUTR["grid"]; cs = np.array([x["cagr"] for x in g]); ds = np.array([x["dd"] for x in g])
        OUTR["grid_summary"] = {"versions": len(g), "per_year_min": float(cs.min()), "per_year_median": float(np.median(cs)), "per_year_max": float(cs.max()), "worst_drop_median": float(np.median(ds)), "worst_drop_worst": float(ds.min()), "share_beating_nifty_by_5pts": round(float(np.mean(cs > OUTR.get("nifty", 11.9) + 5)) * 100)}
        print("GRID 27 nearby versions:", OUTR["grid_summary"], flush=True)
        cser = pd.Series(bc, index=dates); nser = pd.Series(np.cumprod(1 + nr + dv), index=dates)
        for y in (2009, 2012, 2015, 2018, 2021, 2023):
            a_ = cser[cser.index >= f"{y}-01-01"]; b_ = nser[nser.index >= f"{y}-01-01"]; yrs_ = len(a_) / 248
            OUTR["start_years"][str(y)] = {"basket": round(100 * ((a_.iloc[-1] / a_.iloc[0]) ** (1 / yrs_) - 1), 1), "nifty": round(100 * ((b_.iloc[-1] / b_.iloc[0]) ** (1 / yrs_) - 1), 1), "basket_worst": round(100 * float((a_ / a_.cummax() - 1).min()), 1)}
            print(f"START {y}: basket {OUTR['start_years'][str(y)]}", flush=True)
        for c_ in (0.006, 0.009):
            o, _ = mom3(cost=c_); OUTR["costs"][f"{c_*100:.1f}% per side"] = o; pr(f"COST {c_*100:.1f}% per side", o)
        pl = [mom3(rand=s_)[0] for s_ in range(200)]; pc = np.array([x["cagr"] for x in pl]); pd_ = np.array([x["dd"] for x in pl])
        OUTR["placebo"] = {"runs": 200, "random_median": float(np.median(pc)), "random_p95": float(np.percentile(pc, 95)), "random_max": float(pc.max()), "share_beating_base_pct": round(float(np.mean(pc >= base["cagr"])) * 100, 1), "random_median_worst_drop": float(np.median(pd_))}
        print("PLACEBO 20 random stocks (same universe, same filter):", OUTR["placebo"], flush=True)
        os.makedirs("data", exist_ok=True); json.dump(OUTR, open("data/india_momrobust.json" if not DRY else "/tmp/india_momrobust_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
    if MODE in ("slowtax", "taxexec"):
        # Nov 22: (A) slower reshuffles / wider buffers / letting winners run, judged AFTER TAX with lot-level Indian tax (current rules applied to the whole
        # period: held < 12 months 20% + cess = 20.8%; >= 12 months 12.5% + cess = 13% above Rs 1.25 lakh a year; FIFO lots; short-term losses offset both,
        # long-term losses only long-term, carried forward; calendar years; start Rs 10 lakh). (B) score tweaks on bot 13's settings, same tax engine.
        # best = reshuffle day 1 at that close; honest = money split over days 1/6/11/16, trade next day (each part Rs 2.5 lakh, exemption split 4 ways).
        M500 = members(500); hide_r = np.where(gtr, gr, liq); nma = (n > n.rolling(100).mean()).shift(1, fill_value=False).values
        r6, r12 = Pf.pct_change(126), Pf.pct_change(252); vv = vol * np.sqrt(248)
        Ps = Pf.shift(21); r6s, r12s = Ps / Pf.shift(126) - 1, Ps / Pf.shift(252) - 1
        SCX = {"bot 13: (6m+12m)/vol": ((r6 + r12) / vv).values, "skip last month: (6-1 + 12-1)/vol": ((r6s + r12s) / vv).values,
               "more weight on 6m: (2x6m + 12m)/vol": ((2 * r6 + r12) / vv).values, "no volatility divisor: 6m+12m": (r6 + r12).values}
        mser = n.pct_change().fillna(0); mm_ = mser.rolling(252).mean(); mv_ = mser.rolling(252).var()
        beta = ((R.mul(mser, axis=0)).rolling(252, min_periods=200).mean() - R.rolling(252, min_periods=200).mean().mul(mm_, axis=0)).div(mv_, axis=0)
        resid = R - beta.mul(mser, axis=0); del beta
        rs = resid.shift(21).rolling(231, min_periods=180); SCX["residual momentum: 12-1 residual return / residual vol"] = (rs.sum() / (rs.std() * np.sqrt(231))).values; del resid, rs
        lp = np.log(Pf); nW = 90; I = pd.Series(np.arange(D, dtype=float), index=dates)
        Sy = lp.rolling(nW, min_periods=nW).sum(); Syy = (lp ** 2).rolling(nW, min_periods=nW).sum(); Sxy_g = lp.mul(I, axis=0).rolling(nW, min_periods=nW).sum()
        Sxy = Sxy_g - Sy.mul(I - nW + 1, axis=0); Sx = nW * (nW - 1) / 2; Sxx = (nW - 1) * nW * (2 * nW - 1) / 6
        den = nW * Sxx - Sx ** 2; slope = (nW * Sxy - Sx * Sy) / den; r2 = (slope ** 2 * den / (nW * Syy - Sy ** 2)).clip(0, 1)
        SCX["Clenow: 90-day trend slope x R-squared"] = ((np.exp(slope * 248) - 1) * r2).values; del Sy, Syy, Sxy_g, Sxy, slope, r2, lp
        pos = (R > 0).rolling(252, min_periods=200).mean(); neg = (R < 0).rolling(252, min_periods=200).mean()
        smooth = (pos - neg).values; del pos, neg                               # higher = smoother climb (frog-in-the-pan)
        mstarts = [i for i in range(1, D) if dates[i].month != dates[i - 1].month]
        MONTHS = {"monthly": None, "every 2 months": (1, 3, 5, 7, 9, 11), "every 3 months": (1, 4, 7, 10)}
        def plan(k, lag, months):
            out = {}
            for m0 in mstarts:
                if months and dates[m0].month not in months: continue
                s_ = m0 + k - 1
                if s_ < D and dates[s_].month == dates[m0].month and s_ >= START and s_ + lag < D: out[s_ + lag] = s_
            return out
        STR, LTR, EX, SLAB = 0.208, 0.13, 125000.0, float(os.environ.get("SLAB", "0.312"))
        def sleeve_tax(k, lag, cfg, cap):
            sc = SCX[cfg.get("score", "bot 13: (6m+12m)/vol")]; N = 20; buf = cfg.get("buf", 1.5); reset = cfg.get("reset", True); two = cfg.get("smooth", False)
            P_ = plan(k, lag, MONTHS[cfg.get("freq", "monthly")]); ex = EX * cap / 1e6
            fy = cfg.get("fy", False); h366 = cfg.get("hold366", 0); hv_lt = cfg.get("harvest_lt", False); hv_st = cfg.get("harvest_st", False); ptax = cfg.get("parktax", None)
            slab = 0.0; ltnx = 0.0; pg = 0.0; pg_t0 = None; pg_gold = None   # park leg: realised gains taxed at slab (short) or 13% without the exemption (gold held >= 12m)
            lots = {}; cash = cap; inside = True; st = lt = carry = 0.0; taxes = 0.0; pre = np.full(D, cap); post = np.full(D, cap); pre_eq = cap; tv_sum = 0.0
            def sell(j, amt, t):                       # sell amt rupees of stock j, FIFO; returns proceeds before costs
                nonlocal st, lt
                got = 0.0; L_ = lots[j]
                while amt > 1e-6 and L_:
                    d0, cost, val = L_[0]; take = min(amt, val); f = take / val
                    g = take - cost * f
                    if t - d0 >= 248: lt += g
                    else: st += g
                    if take >= val - 1e-9: L_.pop(0)
                    else: L_[0] = [d0, cost * (1 - f), val - take]
                    amt -= take; got += take
                if not L_: lots.pop(j)
                return got
            def park_realise(t):
                nonlocal pg, pg_t0, pg_gold, slab, ltnx, st
                if pg_t0 is None: return
                if pg_gold and t - pg_t0 >= 248: ltnx += pg
                elif ptax == "arb" and not pg_gold: st += pg          # arbitrage fund instead of liquid: equity-taxed (20.8% short-term)
                else: slab += pg
                pg = 0.0; pg_t0 = None
            def settle():
                nonlocal st, lt, carry, cash, taxes, slab, ltnx
                s_, l_ = st, lt
                if s_ < 0: l_ += s_; s_ = 0.0
                if carry < 0:
                    use = min(-carry, s_); s_ -= use; carry += use; use = min(-carry, max(l_, 0)); l_ -= use; carry += use
                if l_ < 0: carry += l_; l_ = 0.0
                tax = STR * s_ + LTR * max(0.0, l_ - ex) + (SLAB * max(slab, 0.0) + LTR * max(ltnx, 0.0) if ptax else 0.0); cash -= tax; taxes += tax; st = lt = 0.0; slab = ltnx = 0.0
            pre_cash_ratio = 1.0
            for t in range(START, D):
                park = hide_r[t] if not inside else liq[t]
                if ptax and not inside:
                    g_ = bool(gtr[t])
                    if pg_t0 is not None and g_ != pg_gold: park_realise(t)
                    if pg_t0 is None: pg_t0, pg_gold = t, g_
                    if ptax == "arb" and not g_: park = park - 0.005 / 248          # arbitrage fund ~0.5%/yr below liquid
                    pg += cash * park
                for j, L_ in lots.items():
                    r_ = Rt[t, j]
                    for l in L_: l[2] *= 1 + r_
                cash *= 1 + park
                for j in [j for j in lots if not traded[t, j]]:
                    cash += sell(j, sum(l[2] for l in lots[j]), t)
                if t in P_:
                    s_ = P_[t]; inside = bool(nma[s_] if lag == 0 else nma[s_ + 1])
                    if ptax and inside: park_realise(t)
                    held = {j: sum(l[2] for l in L_) for j, L_ in lots.items()}; eq = cash + sum(held.values())
                    if inside:
                        okm = M500[s_] & ~glitch[s_] & np.isfinite(sc[s_])
                        if lag: okm &= traded[t]
                        cand = np.where(okm)[0]; order = cand[np.argsort(-sc[s_, cand])]
                        if two:
                            top = order[: 2 * N]; top = top[np.argsort(-np.nan_to_num(smooth[s_, top], nan=-9))]; order = np.r_[top, order[2 * N:]]
                        rank = {j: r for r, j in enumerate(order)}
                        near = lambda j: h366 and any(203 <= t - l[0] < 248 and l[2] > l[1] for l in lots[j]) and rank.get(j, 1e9) < 4 * N   # a winner within ~45 days of long-term: wait
                        kept = [j for j in held if rank.get(j, 1e9) < buf * N or near(j)][:N]; new = kept + [j for j in order if j not in kept][: N - len(kept)]
                    else: new = []
                    tgt = {}
                    if reset or not inside: tgt = {j: eq / N for j in new}
                    else:
                        free = eq - sum(held[j] for j in new if j in held); buys = [j for j in new if j not in held]
                        tgt = {j: held[j] for j in new if j in held}
                        for j in buys: tgt[j] = max(0.0, free) / max(len(buys), 1) if len(buys) else 0.0
                        tgt = {j: min(v, eq / N * 1.0) if j not in held else v for j, v in tgt.items()}
                    traded_amt = 0.0
                    for j in list(held):
                        d_ = held[j] - tgt.get(j, 0.0)
                        if d_ > 1e-6: cash += sell(j, d_, t); traded_amt += d_
                    for j, v in tgt.items():
                        d_ = v - held.get(j, 0.0)
                        if d_ > 1e-6: lots.setdefault(j, []).append([t, d_, d_]); cash -= d_; traded_amt += d_
                    cash -= 0.003 * traded_amt; tv_sum += traded_amt / max(eq, 1)
                yend = (t + 1 >= D) or ((dates[t + 1].month == 4 and dates[t].month == 3) if fy else (dates[t + 1].year != dates[t].year))
                if yend and t + 1 < D and (hv_lt or hv_st):          # last trading day of the tax year: sell and rebuy at the same price (0.3%/side)
                    room = ex - max(lt, 0.0) if hv_lt else 0.0; need = max(st, 0.0) if hv_st else 0.0
                    for j, L_ in list(lots.items()):
                        add = []
                        for l in L_:
                            g = l[2] - l[1]; f = 0.0
                            if hv_lt and room > 1 and t - l[0] >= 248 and g > 0:
                                f = min(1.0, room / g); lt += g * f; room -= g * f
                            elif hv_st and need > 1 and t - l[0] < 248 and g < 0:
                                f = min(1.0, need / -g); st += g * f; need += g * f
                            if f > 0:                      # the rebought part is a NEW lot (new cost, holding clock restarts)
                                v = l[2] * f; cash -= 0.006 * v; add.append([t, v, v]); l[1] *= 1 - f; l[2] -= v
                        L_[:] = [l for l in L_ if l[2] > 1e-9] + add
                if ptax and yend and t + 1 >= D: park_realise(t)
                if yend: settle()
                post[t] = cash + sum(l[2] for L_ in lots.values() for l in L_)
            # sell everything at the end and settle (what you'd keep if you cashed out)
            for j in list(lots): cash += sell(j, sum(l[2] for l in lots[j]), D - 1)
            settle(); post[-1] = cash
            return post, taxes, tv_sum
        def run_tax(cfg, days, lag):
            cap = 1e6 / len(days); res = [sleeve_tax(k, lag, cfg, cap) for k in days]
            post = sum(r[0] for r in res) / 1e6; o = summ(post)
            yrs_ = (D - START) / 248
            return {"after_tax_cagr": o["cagr"], "after_tax_dd": o["dd"], "after_tax_2019_2026": o["test_2019_2026"]["cagr"],
                    "tax_paid_lakh": round(sum(r[1] for r in res) / 1e5, 1), "turnover_per_year": round(sum(r[2] for r in res) / len(days) / yrs_, 1)}
        def both(lbl, cfg):
            nonlocal STR, LTR, SLAB
            out = {}
            for nm, days, lag in (("best_day1", (1,), 0), ("honest_4days_nextday", (1, 6, 11, 16), 1)):
                a = run_tax(cfg, days, lag); s0, l0, k0 = STR, LTR, SLAB; STR, LTR, SLAB = 0.0, 0.0, 0.0; b = run_tax(cfg, days, lag); STR, LTR, SLAB = s0, l0, k0
                out[nm] = {"before_tax_cagr": b["after_tax_cagr"], "before_tax_dd": b["after_tax_dd"], **a}
                print(f"{nm[:6].upper():6s} {lbl:78s} pre {b['after_tax_cagr']:>5}/{b['after_tax_dd']:>6} | AFTER TAX {a['after_tax_cagr']:>5} (tax Rs {a['tax_paid_lakh']}L, turnover {a['turnover_per_year']}x/yr)", flush=True)
            return out
        OUTS = {"note": "India momentum (bot 13 family) with LOT-LEVEL Indian tax, current rules over 2009-2026: <12m 20.8%, >=12m 13% above Rs 1.25 lakh/yr, FIFO, losses carried; "
                        "start Rs 10 lakh; final value after selling everything and paying tax. best = day-1 reshuffle; honest = days 1/6/11/16 next-day. 0.3%/side.",
                "built": str(pd.Timestamp.today().date()), "A_reshuffle": {}, "B_score": {}}
        if MODE == "taxexec":
            # Nov 24: tax-aware EXECUTION of bot 13 (same picks). Indian tax year Apr-Mar. Park leg (gold ETF / liquid fund while the crash filter is out)
            # taxed: gold < 12 months and liquid at slab (SLAB, default 30% + cess = 31.2%), gold >= 12 months 13% (no Rs 1.25 lakh exemption).
            OUTS = {"note": "Bot 13 (top 500, (6m+12m)/vol, 20 stocks, monthly, top-30 buffer, Nifty 100-day filter -> gold/liquid) with lot-level tax. "
                            "hold366 = a winner within ~45 days of 12 months is kept (while still top 80); harvest_lt = sell+rebuy on the last trading day of March "
                            "to use the Rs 1.25 lakh long-term exemption; harvest_st = sell+rebuy short-term losers to offset that year's short-term gains; "
                            "parktax = tax the gold/liquid leg (slab " + str(SLAB) + "); arb = arbitrage fund instead of liquid (equity tax, 0.5%/yr lower return). 0.3%/side; harvest 0.3%/side x2.",
                    "built": str(pd.Timestamp.today().date()), "variants": {}}
            V = [("0 old engine (calendar year, park leg untaxed)", {}),
                 ("1 base: tax year Apr-Mar, park leg taxed at slab", dict(fy=True, parktax="slab")),
                 ("2 + hold winners to 12 months (hold366)", dict(fy=True, parktax="slab", hold366=1)),
                 ("3 + March long-term harvest (Rs 1.25 lakh)", dict(fy=True, parktax="slab", harvest_lt=True)),
                 ("4 + March short-term loss harvest", dict(fy=True, parktax="slab", harvest_st=True)),
                 ("5 all three (hold366 + both harvests)", dict(fy=True, parktax="slab", hold366=1, harvest_lt=True, harvest_st=True)),
                 ("6 all three + arbitrage fund instead of liquid", dict(fy=True, parktax="arb", hold366=1, harvest_lt=True, harvest_st=True)),
                 ("7 all three, no trims (let winners run)", dict(fy=True, parktax="slab", hold366=1, harvest_lt=True, harvest_st=True, reset=False))]
            for lbl, cfg in V: OUTS["variants"][lbl] = both(lbl, cfg)
            os.makedirs("data", exist_ok=True); json.dump(OUTS, open("data/india_taxexec.json" if not DRY else "/tmp/india_taxexec_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
        for fr in ("monthly", "every 2 months", "every 3 months"):
            for bf in (1.5, 2.0, 2.5):
                for rs_ in (True, False):
                    lbl = f"{fr} | keep while in top {int(bf * 20)} | {'trim/top up to equal' if rs_ else 'let winners run (no trims)'}"
                    OUTS["A_reshuffle"][lbl] = both("A " + lbl, dict(freq=fr, buf=bf, reset=rs_))
        for sk in SCX:
            if sk.startswith("bot 13"): continue
            OUTS["B_score"][sk] = both("B " + sk, dict(score=sk))
        OUTS["B_score"]["smooth-trend filter: top 40 by bot-13 score, keep the 20 smoothest climbers"] = both("B smooth-trend filter", dict(smooth=True))
        os.makedirs("data", exist_ok=True); json.dump(OUTS, open("data/india_slowtax.json" if not DRY else "/tmp/india_slowtax_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
    if MODE == "ideas3":
        # Nov 22 research shortlist #1-3 on paper bot 13 (momentum: top 500, (6m+12m)/vol, 20 stocks, monthly, 1.5N buffer, Nifty 100-day filter):
        #  1) low-volatility basket beside momentum  2) junk/tradability exclusions  3) per-slot absolute check (12m > liquid AND above own 200-day avg).
        # Each version: "best" = reshuffle day 1, trade at that close (paper bot 13 = 32.6%) and "honest" = money split over days 1/6/11/16, trade next day (26.7%).
        # Not testable with price data: ASM/GSM lists, promoter pledge, insider selling (no history) -> proxies only (circuit-lock share, low turnover, big down days).
        M500, M200 = members(500), members(200); hide_r = np.where(gtr, gr, liq)
        scm = ((Pf.pct_change(126) + Pf.pct_change(252)) / (vol * np.sqrt(248))).values
        v252 = R.rolling(252, min_periods=200).std().values; sclv = -v252
        r12 = Pf.pct_change(252).values
        lock120 = ((H == L) & C.notna()).rolling(120, min_periods=40).mean().values
        drop10 = (R <= -0.10).rolling(63, min_periods=1).max().fillna(0).astype(bool).values
        vspike = (V > 3 * V.rolling(50, min_periods=20).median())
        drop10v = ((R <= -0.10) & vspike).rolling(63, min_periods=1).max().fillna(0).astype(bool).values
        tvv = tv.values
        nma = (n > n.rolling(100).mean()).shift(1, fill_value=False).values
        mstarts = [i for i in range(1, D) if dates[i].month != dates[i - 1].month]
        def excl_fn(kind):
            if kind is None: return None
            def f(s_, M):
                x = np.zeros(len(tick), bool)
                if "circ60" in kind: x |= np.nan_to_num(locked[s_], nan=0) >= 0.2
                if "circ120" in kind: x |= np.nan_to_num(lock120[s_], nan=0) >= 0.1
                if "lowturn" in kind:
                    th = np.nanpercentile(np.where(M[s_], tvv[s_], np.nan), 10); x |= ~(tvv[s_] >= th)
                if "drop10v" in kind: x |= drop10v[s_]
                elif "drop10" in kind: x |= drop10[s_]
                return x
            return f
        def plan(k, lag, months):
            out = {}
            for m0 in mstarts:
                if months and dates[m0].month not in months: continue
                s_ = m0 + k - 1
                if s_ < D and dates[s_].month == dates[m0].month and s_ >= START and s_ + lag < D: out[s_ + lag] = s_
            return out
        def sleeve(k, lag, cfg):
            sc = cfg["score"]; M = cfg["M"]; N = cfg["N"]; buf = cfg.get("buf", 1.5); filt = cfg.get("filt", True); slot = cfg.get("slot"); ex = excl_fn(cfg.get("excl"))
            P_ = plan(k, lag, {"M": None, "Q": (1, 4, 7, 10), "S": (1, 7)}[cfg.get("freq", "M")])
            w = {}; eq = 1.0; curve = np.ones(D); turn = 0.0; inside = True; slots_cash = 0.0; nslot = 0; nreb = 0
            for t in range(START, D):
                day_r = sum(wi * Rt[t, j] for j, wi in w.items()); cash = 1 - sum(w.values())
                park = hide_r[t] if (not inside or slot == "cash") else liq[t]
                day_r += cash * park; eq *= 1 + day_r
                w = {j: wi * (1 + Rt[t, j]) / (1 + day_r) for j, wi in w.items()}
                for j in [j for j in w if not traded[t, j]]: w.pop(j)
                if t in P_:
                    s_ = P_[t]; inside = bool(nma[s_] if lag == 0 else nma[s_ + 1]) if filt else True
                    if inside:
                        okm = M[s_] & ~glitch[s_] & np.isfinite(sc[s_])
                        if lag: okm &= traded[t]
                        if ex is not None: okm &= ~ex(s_, M)
                        qual = (np.nan_to_num(r12[s_], nan=-9) > 0.06) & above[s_]
                        if slot == "fill": okm &= qual
                        cand = np.where(okm)[0]; order = cand[np.argsort(-sc[s_, cand])]; rank = {j: r for r, j in enumerate(order)}
                        kept = [j for j in w if rank.get(j, 1e9) < buf * N][:N]; new = kept + [j for j in order if j not in kept][: N - len(kept)]
                        if slot == "cash": nslot += len(new); new = [j for j in new if qual[j]]; slots_cash += 1
                        tgt = {j: 1.0 / N for j in new}; nreb += 1
                    else: tgt = {}
                    tv_ = sum(abs(tgt.get(j, 0) - w.get(j, 0)) for j in set(tgt) | set(w)); eq *= 1 - 0.003 * tv_; turn += tv_; w = dict(tgt)
                curve[t] = eq
            return curve, turn, (nreb, nslot)
        def runv(cfg, days, lag):
            cs = [sleeve(k, lag, cfg) for k in days]; curve = sum(c for c, _, _ in cs) / len(days)
            o = summ(curve); o["turnover_per_year"] = round(sum(t_ for _, t_, _ in cs) / len(days) / ((D - START) / 248), 1); return o, curve
        def both(lbl, cfg):
            b_, cb = runv(cfg, (1,), 0); h_, ch = runv(cfg, (1, 6, 11, 16), 1)
            pr("BEST   " + lbl, b_); pr("HONEST " + lbl, h_); return {"best_day1": b_, "honest_4days_nextday": h_}, ch
        OUT3 = {"note": "Shortlist #1-3 on India momentum (paper bot 13). best = day-1 reshuffle at that close; honest = split over days 1/6/11/16, trade next day. "
                        "Survivorship-free NSE 2009-2026, 0.3%/side, before tax (after-tax rough = 20.8% on each year's net gain).", "built": str(pd.Timestamp.today().date()),
                "base": {}, "junk_filters": {}, "slot_check": {}, "low_vol": {}, "blends": {}}
        BASE = dict(score=scm, M=M500, N=20)
        OUT3["base"]["paper bot 13 rules"], c_base = both("BASE momentum (paper bot 13)", BASE)
        if os.environ.get("VALUEPROXY") == "1":
            # Nov 24: no point-in-time book values / earnings in our data, so 'value' is proxied by LONG-TERM LOSERS (De Bondt-Thaler reversal: the
            # cheapest stocks are usually the ones that fell most over 3-5 years). Plain, and 'turnaround' (also back above its own 200-day average).
            r36, r60 = Pf.pct_change(744).values, Pf.pct_change(1240).values
            VP = {"3-year losers": -r36, "5-year losers": -r60, "3-year losers now above their 200-day (turnaround)": np.where(above, -r36, np.nan)}
            OUTV = {"note": "India 'value' proxy = long-term losers (prices only; no point-in-time fundamentals). Honest = split days 1/6/11/16, next-day trades, 0.3%/side, before tax. "
                            "Blends = honest curves rebalanced monthly. Base = paper bot 13.", "built": str(pd.Timestamp.today().date()), "base": OUT3["base"], "value_proxy": {}, "blends": {}}
            vcur = {}
            for nm, sc_ in VP.items():
                for uni, M_ in (("top 200", M200), ("top 500", M500)):
                    for fr, frl in (("S", "every 6 months"), ("M", "monthly, 1.5N buffer")):
                        for filt in (False, True):
                            lbl = f"{nm} | {uni}, 30 stocks, {frl}" + (" | Nifty crash filter" if filt else "")
                            OUTV["value_proxy"][lbl], vcur[lbl] = both("VALUE " + lbl, dict(score=sc_, M=M_, N=30, freq=fr, filt=filt))
            bestv = max(OUTV["value_proxy"], key=lambda k: OUTV["value_proxy"][k]["honest_4days_nextday"]["cagr"]); OUTV["best_value_proxy"] = bestv
            def blendv(c1, c2, w1):
                r1 = np.r_[0, c1[1:] / c1[:-1] - 1]; r2 = np.r_[0, c2[1:] / c2[:-1] - 1]; a_, b_ = w1, 1 - w1; out = np.ones(D)
                for t in range(START, D):
                    if t in mstarts: tot = a_ + b_; a_, b_ = w1 * tot, (1 - w1) * tot
                    a_ *= 1 + r1[t]; b_ *= 1 + r2[t]; out[t] = a_ + b_
                return out
            mo = lambda c: pd.Series(c[START:], index=dates[START:]).resample("ME").last().pct_change().dropna()
            OUTV["blends"]["monthly_correlation_momentum_vs_best_value_proxy"] = round(float(mo(c_base).corr(mo(vcur[bestv]))), 2)
            for w1 in (0.8, 0.7, 0.5):
                o = summ(blendv(c_base, vcur[bestv], w1)); kk = f"{int(w1 * 100)}% momentum + {100 - int(w1 * 100)}% value proxy ({bestv}), honest"; OUTV["blends"][kk] = o; pr("BLEND " + kk, o)
            os.makedirs("data", exist_ok=True); json.dump(OUTV, open("data/india_valueproxy.json" if not DRY else "/tmp/india_valueproxy_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
        for lbl, ex in (("circuit-locked 20%+ of last 60 days", "circ60"), ("circuit-locked 10%+ of last 120 days", "circ120"), ("bottom 10% turnover of the universe", "lowturn"),
                        ("any -10% day in last 3 months", "drop10"), ("any -10% day on 3x volume in last 3 months (results-crash proxy)", "drop10v"),
                        ("all three: circuit60 + low turnover + -10% on 3x volume", "circ60+lowturn+drop10v")):
            OUT3["junk_filters"][lbl], _ = both("JUNK " + lbl, dict(BASE, excl=ex))
        for lbl, cfg in (("skip stocks failing the check, fill with the next qualifying (Nifty filter kept)", dict(BASE, slot="fill")),
                         ("failing slots go to gold/liquid (Nifty filter kept)", dict(BASE, slot="cash")),
                         ("failing slots go to gold/liquid, NO Nifty filter", dict(BASE, slot="cash", filt=False)),
                         ("skip failing stocks, fill next qualifying, NO Nifty filter", dict(BASE, slot="fill", filt=False))):
            OUT3["slot_check"][lbl], _ = both("SLOT " + lbl, cfg)
        lv_curves = {}
        for uni, M_ in (("top 200", M200), ("top 500", M500)):
            for N_ in (30, 50):
                for fr, frl in (("S", "every 6 months (Jan/Jul)"), ("M", "monthly, 1.5N buffer")):
                    lbl = f"{uni}, lowest 1-yr volatility, {N_} stocks, {frl}"
                    OUT3["low_vol"][lbl], lv_curves[lbl] = both("LOWVOL " + lbl, dict(score=sclv, M=M_, N=N_, freq=fr, filt=False))
        bestlv = max(OUT3["low_vol"], key=lambda k: OUT3["low_vol"][k]["honest_4days_nextday"]["cagr"])
        OUT3["low_vol"][bestlv + " + Nifty crash filter"], _ = both("LOWVOL+FILTER " + bestlv, dict(score=sclv, M=M500 if "500" in bestlv else M200, N=int(bestlv.split(", ")[2].split()[0]),
                                                                                       freq="S" if "6 months" in bestlv else "M", filt=True))
        # blends of the honest curves, rebalanced monthly back to the split
        def blend(c1, c2, w1):
            r1 = np.r_[0, c1[1:] / c1[:-1] - 1]; r2 = np.r_[0, c2[1:] / c2[:-1] - 1]; a, b = w1, 1 - w1; eq = 1.0; out = np.ones(D)
            for t in range(START, D):
                if t in mstarts: tot = a + b; a, b = w1 * tot, (1 - w1) * tot
                a *= 1 + r1[t]; b *= 1 + r2[t]; out[t] = a + b
            return out
        mo = lambda c: pd.Series(c[START:], index=dates[START:]).resample("ME").last().pct_change().dropna()
        OUT3["blends"]["monthly_correlation_momentum_vs_best_lowvol"] = round(float(mo(c_base).corr(mo(lv_curves[bestlv]))), 2)
        for w1 in (0.7, 0.5, 0.3):
            o = summ(blend(c_base, lv_curves[bestlv], w1)); kk = f"{int(w1 * 100)}% momentum + {100 - int(w1 * 100)}% low vol ({bestlv}), honest"; OUT3["blends"][kk] = o; pr("BLEND " + kk, o)
        os.makedirs("data", exist_ok=True); json.dump(OUT3, open("data/india_ideas3.json" if not DRY else "/tmp/india_ideas3_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
    if MODE == "momsplit":
        # Reshuffle-day luck check for paper bot 13 (Nov 21): 1) every reshuffle day 1..18 of the month, same day and 1 day late
        # (friends see the 7:15 pm IST alert and trade next day)  2) split money into 2/3/4 parts, each reshuffled on a different day.
        Mk = members(500); hide_r = np.where(gtr, gr, liq)
        sc = ((Pf.pct_change(126) + Pf.pct_change(252)) / (vol * np.sqrt(248))).values; ok = Mk & ~glitch & np.isfinite(sc)
        nma = {m: (n > n.rolling(m).mean()).shift(1, fill_value=False).values for m in (100, 200)}
        mstarts = [i for i in range(1, D) if dates[i].month != dates[i - 1].month]
        def plan(k, lag):
            out = {}
            for m0 in mstarts:
                s_ = m0 + k - 1
                if s_ < D and dates[s_].month == dates[m0].month and s_ >= START and s_ + lag < D: out[s_ + lag] = s_
            return out
        def sleeve(k, lag, ma, N=20, cost=0.003):
            P = plan(k, lag); w = {}; eq = 1.0; curve = np.ones(D); turn = 0.0; inside = True
            for t in range(START, D):
                day_r = sum(wi * Rt[t, j] for j, wi in w.items()); cash = 1 - sum(w.values())
                day_r += cash * (hide_r[t] if not inside else liq[t]); eq *= 1 + day_r
                w = {j: wi * (1 + Rt[t, j]) / (1 + day_r) for j, wi in w.items()}
                for j in [j for j in w if not traded[t, j]]: w.pop(j)
                if t in P:
                    s_ = P[t]; inside = bool(nma[ma][s_] if lag == 0 else nma[ma][s_ + 1])   # filter as of the signal day's close
                    if inside:
                        cand = np.where(ok[s_] & (traded[t] if lag else True))[0]; order = cand[np.argsort(-sc[s_, cand])]; rank = {j: r for r, j in enumerate(order)}
                        kept = [j for j in w if rank.get(j, 1e9) < 1.5 * N][:N]; new = kept + [j for j in order if j not in kept][: N - len(kept)]
                        tgt = {j: 1.0 / N for j in new}
                    else: tgt = {}
                    tv_ = sum(abs(tgt.get(j, 0) - w.get(j, 0)) for j in set(tgt) | set(w)); eq *= 1 - cost * tv_; turn += tv_; w = dict(tgt)
                curve[t] = eq
            return curve, turn
        def runs(days, lag=0, ma=100):
            cs = [sleeve(k, lag, ma) for k in days]; curve = sum(c for c, _ in cs) / len(days)   # each part starts with 1/K of the money
            o = summ(curve); o.update(days=list(days), lag=lag, filter=ma, turnover_per_year=round(sum(t_ for _, t_ in cs) / len(days) / ((D - START) / 248), 1)); return o
        OUTS = {"note": "India momentum: reshuffle-day luck and split reshuffles. NSE survivorship-free 2009-2026, before tax (after-tax rough). lag=1: trade the day after the signal.",
                "built": str(pd.Timestamp.today().date()), "single_day": {}, "split": {}}
        DAYS = range(1, 19) if not DRY else (1, 5, 10)
        for lag in (0, 1):
            rows = {}
            for k in DAYS:
                o = runs([k], lag); rows[str(k)] = o; pr(f"DAY {k:2d} lag {lag}", o)
            c_ = np.array([r["cagr"] for r in rows.values()]); d_ = np.array([r["dd"] for r in rows.values()])
            OUTS["single_day"][f"lag{lag}"] = {"rows": rows, "summary": {"per_year_min": float(c_.min()), "per_year_median": float(np.median(c_)), "per_year_mean": float(c_.mean()),
                                                "per_year_max": float(c_.max()), "worst_drop_median": float(np.median(d_)), "worst_drop_worst": float(d_.min())}}
            print(f"SUMMARY lag {lag}:", OUTS["single_day"][f"lag{lag}"]["summary"], flush=True)
        for lbl, days in (("1 part, day 1", (1,)), ("2 parts, days 1 and 11", (1, 11)), ("3 parts, days 1, 8, 15", (1, 8, 15)), ("4 parts, days 1, 6, 11, 16", (1, 6, 11, 16))):
            for lag in (0, 1):
                for ma in ((100, 200) if len(days) > 1 else (100,)):
                    o = runs(days, lag, ma); key = f"{lbl} | lag {lag} | filter {ma}"; OUTS["split"][key] = o; pr("SPLIT " + key, o)
        os.makedirs("data", exist_ok=True); json.dump(OUTS, open("data/india_momsplit.json" if not DRY else "/tmp/india_momsplit_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
    if MODE == "brain":
        # Nov 25 2026 "brain" research, India momentum (paper bot 13 rules: top 500, (6m+12m)/vol, 20 stocks, monthly day 1, keep top 30,
        # Nifty 100-day filter at reshuffle, hide in gold-if-trending else liquid). Price-only ideas from the literature, no LLM:
        #  (a) momentum-crash flag (Daniel & Moskowitz): after a bear market the rebound is when momentum crashes -> half size / stay out
        #  (b) frog-in-the-pan (Da, Gurun & Warachka): prefer stocks that rose in many small steps over ones that rose in a few jumps
        #  (c) volatility target re-check on today's 100-day bot (Nov 21 test used the old 200-day base)
        Mk = members(500); sc = SC["(6m+12m)/volatility"].values; ok = Mk & ~glitch & np.isfinite(sc)
        n100 = (n > n.rolling(100).mean()).shift(1, fill_value=False).values; hide_r = np.where(gtr, gr, liq)
        sh = lambda x: pd.Series(x, index=dates).shift(1).fillna(False).astype(bool).values
        r2y = n.pct_change(496); r1y = n.pct_change(248); r1m = n.pct_change(21); ddn = n / n.rolling(248, min_periods=100).max() - 1
        FLAG = {"Nifty 2-year return < 0": sh((r2y < 0).values),
                "Nifty 1-year < 0 and last month > +5% (rebound under way)": sh(((r1y < 0) & (r1m > 0.05)).values),
                "Nifty 1-year < 0": sh((r1y < 0).values),
                "Nifty still 15%+ below its 1-year high": sh((ddn < -0.15).values)}
        Rd = R.where(pd.DataFrame(traded, index=R.index, columns=R.columns))
        pos = (Rd > 0).rolling(248, min_periods=180).mean(); neg = (Rd < 0).rolling(248, min_periods=180).mean()
        ID = (np.sign(Pf.pct_change(248)) * (neg - pos)).values          # lower = smoother rise ("frog in the pan" information discreteness)
        def mom3(N=20, cost=0.003, voltgt=None, flag=None, flag_mode="half", fip=None):
            w = {}; eq = 1.0; curve = np.ones(D); turn = 0.0; hist = []; nflag = 0; rebal = set(months); inside = True
            for t in range(START, D):
                day = sum(wi * Rt[t, j] for j, wi in w.items()); cash = 1 - sum(w.values())
                day += cash * (hide_r[t] if not inside else liq[t]); eq *= 1 + day; hist.append(day)
                w = {j: wi * (1 + Rt[t, j]) / (1 + day) for j, wi in w.items()}
                for j in list(w):
                    if not traded[t, j]: eq *= 1 - cost * w[j]; turn += w[j]; w.pop(j)
                if t in rebal:
                    inside = bool(n100[t])
                    if inside:
                        cand = np.where(ok[t])[0]; order = cand[np.argsort(-sc[t, cand])]
                        if fip:
                            top = order[: 3 * N]; idv = np.nan_to_num(ID[t, top], nan=0.0)
                            if fip == "filter": cut = np.quantile(idv, 2 / 3); top = top[idv <= cut]
                            elif fip == "blend":
                                rk = np.argsort(np.argsort(-sc[t, top])) + np.argsort(np.argsort(idv)); top = top[np.argsort(rk, kind="stable")]
                            order = np.r_[top, [j for j in order if j not in set(top)]].astype(int)
                        rank = {j: r for r, j in enumerate(order)}
                        kept = [j for j in w if rank.get(j, 1e9) < 1.5 * N][:N]; new = kept + [j for j in order if j not in kept][: N - len(kept)]
                        scale = 1.0
                        if voltgt and len(hist) > 60: rv = float(np.std(hist[-60:]) * np.sqrt(248)); scale = min(1.0, voltgt / max(rv, 1e-6))
                        if flag and FLAG[flag][t]: scale *= 0.5 if flag_mode == "half" else 0.0; nflag += 1
                        tgt = {j: scale / N for j in new} if scale > 0 else {}
                    else: tgt = {}
                    tv_ = sum(abs(tgt.get(j, 0) - w.get(j, 0)) for j in set(tgt) | set(w)); eq *= 1 - cost * tv_; turn += tv_; w = dict(tgt)
                curve[t] = eq
            o = summ(curve); o["turnover_per_year"] = round(turn / ((D - START) / 248), 1); o["months_flagged"] = nflag; return o, curve
        def mom2ref():   # same loop as MODE momrisk mom2(ma=100): the check that mom3 reproduces today's bot
            w = {}; eq = 1.0; curve = np.ones(D); inside = True
            for t in range(START, D):
                day = sum(wi * Rt[t, j] for j, wi in w.items()); cash = 1 - sum(w.values()); day += cash * (hide_r[t] if not inside else liq[t]); eq *= 1 + day
                w = {j: wi * (1 + Rt[t, j]) / (1 + day) for j, wi in w.items()}
                for j in list(w):
                    if not traded[t, j]: eq *= 1 - 0.003 * w[j]; w.pop(j)
                if t in set(months):
                    inside = bool(n100[t])
                    if inside:
                        cand = np.where(ok[t])[0]; order = cand[np.argsort(-sc[t, cand])]; rank = {j: r for r, j in enumerate(order)}
                        kept = [j for j in w if rank.get(j, 1e9) < 30][:20]; new = kept + [j for j in order if j not in kept][: 20 - len(kept)]; tgt = {j: 1 / 20 for j in new}
                    else: tgt = {}
                    eq *= 1 - 0.003 * sum(abs(tgt.get(j, 0) - w.get(j, 0)) for j in set(tgt) | set(w)); w = dict(tgt)
                curve[t] = eq
            return summ(curve)
        V = [("TODAY: paper bot 13 (100-day filter)", {})]
        for f in FLAG: V += [(f"crash flag HALF size when: {f}", dict(flag=f)), (f"crash flag OUT (hide) when: {f}", dict(flag=f, flag_mode="out"))]
        V += [("steady risers: drop the jumpiest third of the top 60", dict(fip="filter")), ("steady risers: rank = momentum rank + smoothness rank (top 60)", dict(fip="blend")),
              ("volatility target 20%", dict(voltgt=0.20)), ("volatility target 25%", dict(voltgt=0.25)),
              ("combo: steady filter + crash HALF (2-year < 0)", dict(fip="filter", flag="Nifty 2-year return < 0")),
              ("combo: steady blend + crash HALF (2-year < 0)", dict(fip="blend", flag="Nifty 2-year return < 0")),
              ("check: 2x costs, today", dict(cost=0.006)), ("check: 2x costs, steady filter", dict(cost=0.006, fip="filter"))]
        OUTB = {"note": "India momentum brain ideas (price-only), survivorship-free NSE 2009-2026, 0.30%/side, before tax. Research only.", "built": str(pd.Timestamp.today().date()), "variants": {},
                "flag_months": {f: [str(dates[i].date()) for i in months if FLAG[f][i] and n100[i]] for f in FLAG}}
        ref = mom2ref(); chk, _ = mom3(); print("CHECK mom3 == reference:", ref["cagr"], chk["cagr"], ref["dd"], chk["dd"], flush=True); assert abs(ref["cagr"] - chk["cagr"]) < 0.25, "engine mismatch"
        for lbl, kw in V:
            o, c = mom3(**kw); OUTB["variants"][lbl] = o; pr("BRAIN " + lbl, o)
        os.makedirs("data", exist_ok=True); json.dump(OUTB, open("data/india_brain.json" if not DRY else "/tmp/india_brain_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
    if MODE == "review":
        # Dec 4 2026: answers to an outside reviewer's 21 questions on the India momentum basket (paper bot 13). Research only.
        import statistics, math
        ND = statistics.NormalDist()
        Mk = members(500); sc = ((Pf.pct_change(126) + Pf.pct_change(252)) / (vol * np.sqrt(248))).values; ok = Mk & ~glitch & np.isfinite(sc)
        sc6 = (Pf.pct_change(126) / (vol * np.sqrt(248))).values; ok6 = Mk & ~glitch & np.isfinite(sc6)
        MAS = (80, 100, 120, 150, 200)
        nma = {m: (n > n.rolling(m).mean()).shift(1, fill_value=False).values for m in MAS}
        Hv, Lv, Cv = H.values, L.values, C.values; Rv = R.values
        lockup = ((Hv == Lv) & (Rv > 0) & np.isfinite(Cv)); lockdn = ((Hv == Lv) & (Rv < 0) & np.isfinite(Cv))
        tvr = tv.where(RC > 20).rank(axis=1, ascending=False).shift(1).values; tvv = tv.shift(1).values
        mstarts = [i for i in range(1, D) if dates[i].month != dates[i - 1].month]
        wk = [i for i in range(1, D) if dates[i].weekday() < dates[i - 1].weekday() or (dates[i] - dates[i - 1]).days > 3]
        HIDE = {"gold": np.where(gtr, gr, liq), "liquid": liq, "cash0": np.zeros(D)}
        def plan(k, lag, weekly=False, S0=START):
            out = {}
            for m0 in (wk if weekly else mstarts):
                s_ = m0 + (0 if weekly else k - 1)
                if s_ < D and (weekly or dates[s_].month == dates[m0].month) and s_ >= S0 and s_ + lag < D: out[s_ + lag] = s_
            return out
        def tiered(rk): return 0.003 if not np.isfinite(rk) or rk <= 100 else 0.0045 if rk <= 250 else 0.006
        def sleeve(k=1, lag=0, ma=100, N=20, cost=0.003, hide="gold", filt="rebal", weekly=False, circuit=False, tier=False, cap=None, Rx=None, track=False, S0=START, six=False):
            P = plan(k, lag, weekly, S0); MS = set(plan(k, lag, False, S0)) if filt == "monthly" else set()
            RR = Rt if Rx is None else Rx; SCx, OKx = (sc6, ok6) if six else (sc, ok); hr = HIDE[hide]
            w = {}; eq = 1.0; curve = np.ones(D); turn = 0.0; inside = True; flips = 0; skips = 0; pend = set(); held_lock = 0
            spells = {}; done = []; part = {"stocks": 0.0, "gold": 0.0, "liquid": 0.0}; share = {"stocks": 0.0, "gold": 0.0, "liquid": 0.0}; buys = []
            for t in range(S0, D):
                cash = 1 - sum(w.values()); sr = sum(wi * RR[t, j] for j, wi in w.items())
                hret = (hr[t] if not inside else liq[t]); day_r = sr + cash * hret
                if track:
                    for j, wi in w.items(): spells[j][1] += eq * wi * RR[t, j]
                    part["stocks"] += eq * sr; share["stocks"] += 1 - cash
                    gk = "gold" if (not inside and hide == "gold" and gtr[t]) else "liquid"; part[gk] += eq * cash * hret; share[gk] += cash
                eq *= 1 + day_r
                w = {j: wi * (1 + RR[t, j]) / (1 + day_r) for j, wi in w.items()}
                for j in [j for j in w if not traded[t, j]]:
                    w.pop(j); pend.discard(j)
                    if track: done.append(spells.pop(j) + [t, "not traded"])
                for j in [j for j in pend if j in w and not lockdn[t, j]]:     # sells delayed by a lower circuit go through now
                    c_ = tiered(tvr[t, j]) if tier else cost; eq *= 1 - c_ * w[j]; turn += w[j]; w.pop(j); pend.discard(j)
                    if track: done.append(spells.pop(j) + [t, "sold"])
                if filt == "monthly" and t in MS:
                    nw = bool(nma[ma][t]); flips += nw != inside; inside = nw
                go = t in P; s_ = P.get(t, t)
                if filt == "daily" and bool(nma[ma][t]) != inside: go = True; s_ = t
                if go:
                    was = inside
                    if filt == "rebal": inside = bool(nma[ma][s_ + 1] if t > s_ else nma[ma][s_])
                    elif filt == "daily": inside = bool(nma[ma][t])
                    elif filt == "none": inside = True
                    flips += was != inside
                    if inside:
                        cand = np.where(OKx[s_] & traded[t])[0]; order = cand[np.argsort(-SCx[s_, cand])]; rank = {j: r for r, j in enumerate(order)}
                        kept = [j for j in w if rank.get(j, 1e9) < 1.5 * N][:N]
                        fresh = [j for j in order if j not in kept and not (circuit and lockup[t, j])]
                        if circuit: skips += sum(1 for j in order[: N - len(kept)] if j not in kept and lockup[t, j])
                        new = kept + fresh[: N - len(kept)]; tgt = {j: 1.0 / N for j in new}
                        if cap:
                            tgt = {j: (math.floor(eq * cap / N / Cv[t, j]) * Cv[t, j] / (eq * cap) if Cv[t, j] > 0 else 0.0) for j in new}
                            tgt = {j: x for j, x in tgt.items() if x > 0}
                    else: tgt = {}
                    for j in set(tgt) | set(w):
                        d_ = tgt.get(j, 0) - w.get(j, 0)
                        if circuit and d_ < 0 and j in w and lockdn[t, j]:      # can't sell at a lower circuit: keep it, sell when it trades freely
                            tgt[j] = w[j]; pend.add(j); held_lock += 1; continue
                        c_ = tiered(tvr[t, j]) if tier else cost; eq *= 1 - c_ * abs(d_); turn += abs(d_)
                    if track:
                        for j in tgt:
                            if j not in w: spells[j] = [j, 0.0, t]; buys.append((t, j, tvr[t, j], tvv[t, j]))
                        for j in [j for j in w if j not in tgt]: done.append(spells.pop(j) + [t, "sold"])
                    w = dict(tgt)
                curve[t] = eq
            ex = {"turnover_per_year": round(turn / ((D - S0) / 248), 1), "filter_flips": flips, "circuit_buys_skipped": skips, "sells_delayed_by_lower_circuit": held_lock}
            if track:
                for j in list(spells): done.append(spells.pop(j) + [D - 1, "open"])
                tot = sum(part.values()); days_ = D - S0
                ex["parts"] = {k_: {"share_of_time_pct": round(100 * v / days_, 1), "gain_share_pct": round(100 * part[k_] / tot, 1) if tot else None} for k_, v in share.items()}
                ex["spells"] = done; ex["buys"] = buys
            return curve, ex
        def sharpe(curve, S0=START):
            r = curve[S0 + 1:] / curve[S0:-1] - 1; x = r - liq[S0 + 1:]
            return float(x.mean() / x.std() * np.sqrt(248)), r
        def stats(curve, ex=None, S0=START):
            o = summ(curve); s_, r = sharpe(curve, S0); o["sharpe"] = round(s_, 2)
            c = pd.Series(curve[S0:], index=dates[S0:]); yr = c.resample("YE").last(); g = yr.pct_change(); g.iloc[0] = yr.iloc[0] / curve[S0 - 1] - 1 if S0 > 0 else yr.iloc[0] - 1
            o["years"] = {str(i.year): round(100 * v, 1) for i, v in g.items()}
            if ex: o.update({k_: v for k_, v in ex.items() if k_ not in ("spells", "buys")})
            return o
        def runs(days, lag=0, ma=100, **kw):
            cs = [sleeve(k, lag, ma, **kw) for k in days]; curve = sum(c for c, _ in cs) / len(days)
            ex = {"turnover_per_year": round(np.mean([e["turnover_per_year"] for _, e in cs]), 1), "filter_flips": int(np.mean([e["filter_flips"] for _, e in cs])),
                  "circuit_buys_skipped": int(sum(e["circuit_buys_skipped"] for _, e in cs)), "sells_delayed_by_lower_circuit": int(sum(e["sells_delayed_by_lower_circuit"] for _, e in cs))}
            return curve, ex
        OUT = {"note": "Answers to an outside review of the India momentum basket (paper bot 13), Dec 4 2026. NSE survivorship-free data, before tax unless noted. Research only, not financial advice.",
               "built": str(pd.Timestamp.today().date()), "data_first_day": str(dates[0].date()), "backtest_start": str(dates[START].date())}
        SH = []                                                                   # every Sharpe computed here, for the deflated Sharpe
        def keep(o): SH.append(o["sharpe"]); return o
        # base check: matches the momsplit engine (day 1, lag 0, 100-day) = 32.6% / -23.8%
        bc, bex = sleeve(track=True); base = keep(stats(bc, bex)); OUT["base"] = base; pr("BASE", base)
        # Q1, Q2, Q13: 18 reshuffle days x 5 filters x lag 0/1
        DAYS = range(1, 19) if not DRY else (1, 5, 10)
        grid = {}; yearsd = {}
        for lag in (0, 1):
            for ma in MAS:
                rows = {}
                for k in DAYS:
                    c, e = sleeve(k, lag, ma); o = keep(stats(c, e)); rows[str(k)] = {x: o[x] for x in ("cagr", "dd", "sharpe", "filter_flips")}
                    rows[str(k)]["test_2019_2026"] = o["test_2019_2026"]["cagr"]; rows[str(k)]["train_2009_2018"] = o["train_2009_2018"]["cagr"]
                    if lag == 0 and ma in (100, 200): yearsd[(ma, k)] = o["years"]
                cs_ = np.array([r["cagr"] for r in rows.values()]); ds_ = np.array([r["dd"] for r in rows.values()])
                tr_ = np.array([r["train_2009_2018"] for r in rows.values()]); te_ = np.array([r["test_2019_2026"] for r in rows.values()])
                grid[f"filter {ma} | lag {lag}"] = {"day1": rows[str(DAYS[0])], "per_year_mean": round(float(cs_.mean()), 1), "per_year_median": round(float(np.median(cs_)), 1), "per_year_min": float(cs_.min()), "per_year_max": float(cs_.max()),
                    "worst_drop_median": round(float(np.median(ds_)), 1), "worst_drop_worst": float(ds_.min()), "train_2009_2018_mean": round(float(tr_.mean()), 1), "test_2019_2026_mean": round(float(te_.mean()), 1), "days": rows}
                print(f"Q1 filter {ma} lag {lag}: mean {cs_.mean():.1f} median {np.median(cs_):.1f} [{cs_.min()}..{cs_.max()}] dd median {np.median(ds_):.1f} worst {ds_.min()} | train mean {tr_.mean():.1f} test mean {te_.mean():.1f}", flush=True)
        OUT["q1_filters_over_all_reshuffle_days"] = grid
        for ma in (100, 200):
            yrs_ = sorted(yearsd[(ma, DAYS[0])]); med = {y: float(np.median([yearsd[(ma, k)][y] for k in DAYS])) for y in yrs_}
            gap = {y: round(yearsd[(ma, DAYS[0])][y] - med[y], 1) for y in yrs_}
            OUT[f"q2_years_day1_vs_median_day_filter{ma}"] = {"day1": yearsd[(ma, DAYS[0])], "median_day": {y: round(v, 1) for y, v in med.items()}, "day1_minus_median": gap,
                                                               "biggest_gaps": sorted(gap.items(), key=lambda x: -abs(x[1]))[:5]}
            print(f"Q2 filter {ma}: day1 - median by year {gap}", flush=True)
        msy = [i for i in mstarts if i >= START]
        def flips_in(ma, y0, y1): return int(sum(1 for a_, b_ in zip(msy[:-1], msy[1:]) if y0 <= dates[b_].year <= y1 and nma[ma][a_] != nma[ma][b_]))
        def out_share(ma, y0, y1): xs = [i for i in msy if y0 <= dates[i].year <= y1]; return round(100 * float(np.mean([not nma[ma][i] for i in xs])), 1) if xs else None
        OUT["q13_years_filter100_vs_200_day1"] = {"filter100": yearsd[(100, DAYS[0])], "filter200": yearsd[(200, DAYS[0])],
            "monthly_filter_flips_2010_2015": {str(ma): flips_in(ma, 2010, 2015) for ma in (100, 200)}, "months_out_of_stocks_pct_2010_2015": {str(ma): out_share(ma, 2010, 2015) for ma in (100, 200)},
            "monthly_filter_flips_all_years": {str(ma): flips_in(ma, 2009, 2100) for ma in (100, 200)}}
        # Q3: filter checked daily vs at the monthly reshuffle; with and without costs
        q3 = {}
        for lbl, kw in (("monthly check, 100-day", dict(ma=100)), ("daily check, 100-day", dict(ma=100, filt="daily")), ("daily check, 100-day, zero costs", dict(ma=100, filt="daily", cost=0.0)),
                        ("monthly check, 100-day, zero costs", dict(ma=100, cost=0.0)), ("monthly check, 200-day", dict(ma=200)), ("daily check, 200-day", dict(ma=200, filt="daily")), ("daily check, 200-day, zero costs", dict(ma=200, filt="daily", cost=0.0))):
            c, e = sleeve(**kw); o = keep(stats(c, e)); q3[lbl] = {x: o[x] for x in ("cagr", "dd", "sharpe", "filter_flips", "turnover_per_year")}; pr("Q3 " + lbl, o)
        OUT["q3_daily_vs_monthly_filter"] = q3
        # Q4: weekly reshuffle - filter flipping vs extra trading
        q4 = {}
        for lbl, kw in (("weekly, filter checked weekly (as tested)", dict(weekly=True, ma=200)), ("weekly, filter checked monthly only", dict(weekly=True, ma=200, filt="monthly")),
                        ("weekly, no filter", dict(weekly=True, filt="none")), ("weekly, filter weekly, zero costs", dict(weekly=True, ma=200, cost=0.0)), ("weekly, no filter, zero costs", dict(weekly=True, filt="none", cost=0.0)),
                        ("monthly, no filter", dict(filt="none")), ("monthly, 200-day filter", dict(ma=200))):
            c, e = sleeve(**kw); o = keep(stats(c, e)); q4[lbl] = {x: o[x] for x in ("cagr", "dd", "sharpe", "filter_flips", "turnover_per_year")}; pr("Q4 " + lbl, o)
        OUT["q4_weekly_breakdown"] = q4
        # Q5: earliest possible start; the Nifty filter in 2008
        cnt = np.isfinite(np.where(ok, sc, np.nan)).sum(1); cnt6 = np.isfinite(np.where(ok6, sc6, np.nan)).sum(1)
        e12 = int(np.argmax(cnt >= 200)); e6 = int(np.argmax(cnt6 >= 200)); e12m = min(i for i in mstarts if i >= e12); e6m = min(i for i in mstarts if i >= e6)
        q5 = {"first_day_with_12m_scores": str(dates[e12].date()), "first_day_with_6m_scores": str(dates[e6].date())}
        nraw = n.copy() if DRY else yahoo("^NSEI"); q5["nifty_data_from"] = str(nraw.index[0].date())
        for ma in (100, 200):
            m_ = nraw.rolling(ma).mean()
            first_ms = next((d for d in nraw.index if d >= pd.Timestamp("2008-01-01") and (d.month != nraw.index[nraw.index.get_loc(d) - 1].month) and np.isfinite(m_.loc[d]) and nraw.loc[d] < m_.loc[d]), None)
            pk = nraw.loc["2007-09-01":"2008-06-30"].max()
            q5[f"filter_{ma}_first_month_start_out_in_2008"] = None if first_ms is None else {"date": str(first_ms.date()), "nifty_drop_from_peak_by_then_pct": round(100 * (nraw.loc[first_ms] / pk - 1), 1)}
        q5["nifty_peak_to_trough_2008_09_pct"] = round(100 * (nraw.loc["2008-01-01":"2009-06-30"].min() / nraw.loc["2007-09-01":"2008-06-30"].max() - 1), 1)
        for lbl, S0, six in (("12-month score, from the earliest month possible", e12m, False), ("6-month score only, from the earliest month possible (covers more of 2008)", e6m, True)):
            c, e = sleeve(S0=S0, six=six); cc = pd.Series(c[S0:] / c[S0 - 1], index=dates[S0:]); n_ = pd.Series(np.asarray(n)[S0:] / np.asarray(n)[S0 - 1], index=dates[S0:])
            seg = lambda s, a, b: s[(s.index >= a) & (s.index <= b)]
            o = {"start": str(dates[S0].date()), "cagr_to_now": round(100 * (cc.iloc[-1] ** (248 / len(cc)) - 1), 1), "worst_drop": round(100 * float((cc / cc.cummax() - 1).min()), 1),
                 "to_2009_06_30_pct": round(100 * (seg(cc, "2000", "2009-06-30").iloc[-1] - 1), 1), "nifty_to_2009_06_30_pct": round(100 * (seg(n_, "2000", "2009-06-30").iloc[-1] - 1), 1),
                 "worst_drop_to_2009_06_30": round(100 * float((seg(cc, "2000", "2009-06-30") / seg(cc, "2000", "2009-06-30").cummax() - 1).min()), 1), "filter_flips": e["filter_flips"]}
            q5[lbl] = o; print("Q5", lbl, o, flush=True)
        OUT["q5_2008"] = q5
        # Q6: calendar years, best 2 years / best 10 months removed (base and median-day-like split)
        def drop_best(curve, S0=START):
            c = pd.Series(curve[S0:], index=dates[S0:]); yr = c.resample("YE").last().pct_change().dropna(); mo = c.resample("ME").last().pct_change().dropna()
            gy = lambda xs, per: round(100 * (float(np.prod(1 + xs)) ** (per / len(xs)) - 1), 1)
            return {"all_years_cagr": gy(yr.values, 1), "without_best_2_years": gy(np.sort(yr.values)[:-2], 1), "best_2_years": {str(i.year): round(100 * v, 1) for i, v in yr.nlargest(2).items()},
                    "all_months_cagr": gy(mo.values, 12), "without_best_10_months": gy(np.sort(mo.values)[:-10], 12), "best_10_months": {str(i.date())[:7]: round(100 * v, 1) for i, v in mo.nlargest(10).items()}}
        sc4, se4 = runs((1, 6, 11, 16), 0, 100)
        OUT["q6_years"] = {"base_day1": base["years"], "base_day1_drop_best": drop_best(bc), "split_4_days": stats(sc4, se4)["years"], "split_4_days_drop_best": drop_best(sc4)}
        print("Q6", OUT["q6_years"]["base_day1_drop_best"], flush=True)
        # Q7: the 10 best single-stock holding spells
        bex2 = bex; sp = sorted(bex2["spells"], key=lambda x: -x[1]); tot_gain = bc[-1] - 1
        top = sp[:10]; Rx = Rt.copy()
        for j, g_, t0, t1, why in top: Rx[t0 + 1:t1 + 1, j] = liq[t0 + 1:t1 + 1]
        cx, ex_ = sleeve(Rx=Rx); o7 = stats(cx, ex_)
        OUT["q7_top10_trades"] = {"spells_total": len(sp), "top10": [{"stock": tick[j], "bought": str(dates[t0].date()), "until": str(dates[t1].date()), "gain_in_start_money_units": round(g_, 3), "how_it_ended": why} for j, g_, t0, t1, why in top],
                                  "top10_share_of_total_gain_pct": round(100 * sum(x[1] for x in top) / tot_gain, 1), "cagr_if_top10_earned_liquid_rate_instead": o7["cagr"], "dd_then": o7["dd"], "base_cagr": base["cagr"],
                                  "exits_because_not_traded": sum(1 for x in sp if x[4] == "not traded")}
        print("Q7", {k_: v for k_, v in OUT["q7_top10_trades"].items() if k_ != "top10"}, flush=True)
        # Q8, Q9: time and return share in stocks / gold / liquid; cash instead of gold
        OUT["q8_parts_base"] = bex2["parts"]
        c2, e2 = sleeve(ma=200, track=True); OUT["q8_parts_filter200"] = e2["parts"]
        q9 = {}
        for ma in (100, 200):
            for hide in ("gold", "liquid", "cash0"):
                c, e = sleeve(ma=ma, hide=hide); o = keep(stats(c, e)); q9[f"filter {ma} | hide in {hide} | day 1"] = {x: o[x] for x in ("cagr", "dd", "sharpe")} | {"test_2019_2026": o["test_2019_2026"], "train_2009_2018": o["train_2009_2018"]}
                pr(f"Q9 filter {ma} hide {hide}", o)
            cs_ = [stats(*sleeve(k, 0, ma, hide="liquid"))["cagr"] for k in DAYS]; q9[f"filter {ma} | hide in liquid | mean of 18 days"] = round(float(np.mean(cs_)), 1)
        OUT["q9_gold_vs_cash"] = q9
        # Q10: equal-weight 'average stock' of the top 500 (no filter / same filter), for the placebo's -50.9%
        ew = np.ones(D); ewf = np.ones(D); eq_, eqf = 1.0, 1.0; ins = True; MSET = set(mstarts)
        for t in range(START, D):
            m_ = Mk[t - 1] & traded[t]; r_ = float(np.nanmean(Rt[t, m_])) if m_.any() else 0.0
            if t in MSET: ins = bool(nma[100][t])
            eq_ *= 1 + r_; eqf *= 1 + (r_ if ins else HIDE["gold"][t]); ew[t] = eq_; ewf[t] = eqf
        OUT["q10_equal_weight_top500"] = {"no_filter": {x: stats(ew)[x] for x in ("cagr", "dd")}, "with_100day_filter_and_gold": {x: stats(ewf)[x] for x in ("cagr", "dd")},
                                            "nifty_with_1.3pct_dividends": {x: stats(np.r_[np.ones(START), np.cumprod(1 + nr[START:] + dv)])[x] for x in ("cagr", "dd")}}
        print("Q10", OUT["q10_equal_weight_top500"], flush=True)
        # Q15, Q16: circuits, slippage by size, next-day fills, split days - combined
        q16 = {}
        for ma in (100, 200):
            for hide in ("gold", "liquid"):
                for lbl, days in (("day 1", (1,)), ("4 parts (days 1, 6, 11, 16)", (1, 6, 11, 16))):
                    c, e = runs(days, 1, ma, hide=hide, circuit=True, tier=True); o = keep(stats(c, e))
                    q16[f"{lbl} | next-day fills + size-based slippage + circuit limits | filter {ma} | hide {hide}"] = {x: o[x] for x in ("cagr", "dd", "sharpe", "after_tax_rough_cagr", "test_2019_2026", "train_2009_2018", "circuit_buys_skipped", "sells_delayed_by_lower_circuit", "turnover_per_year")}
                    pr(f"Q16 {lbl} f{ma} {hide}", o)
            cs_ = []; ds_ = []
            for k in DAYS:
                o = stats(*sleeve(k, 1, ma, circuit=True, tier=True)); cs_.append(o["cagr"]); ds_.append(o["dd"])
            q16[f"all 18 days, same penalties | filter {ma} | hide gold"] = {"per_year_mean": round(float(np.mean(cs_)), 1), "per_year_median": round(float(np.median(cs_)), 1), "per_year_min": min(cs_), "per_year_max": max(cs_), "worst_drop_median": round(float(np.median(ds_)), 1), "worst_drop_worst": min(ds_)}
            print(f"Q16 all days f{ma}:", q16[f"all 18 days, same penalties | filter {ma} | hide gold"], flush=True)
        c, e = sleeve(circuit=True); o = stats(c, e); OUT["q15_circuit_only_day1"] = {x: o[x] for x in ("cagr", "dd", "circuit_buys_skipped", "sells_delayed_by_lower_circuit")}
        OUT["q16_combined_realistic"] = q16
        # Q17: size of what it buys (traded-value rank) and capacity
        B = bex2["buys"]; rk = np.array([b[2] for b in B], float); tvb = np.array([b[3] for b in B], float)
        cap17 = {}
        for cap_ in (1e6, 1e7, 1e8):
            pos = cap_ / 20; ratio = 100 * pos / tvb[np.isfinite(tvb) & (tvb > 0)]
            cap17[f"Rs {int(cap_):,}"] = {"position_as_pct_of_daily_traded_value_median": round(float(np.median(ratio)), 2), "p90": round(float(np.percentile(ratio, 90)), 2), "share_of_buys_over_1pct": round(float(np.mean(ratio > 1) * 100), 1), "share_of_buys_over_5pct": round(float(np.mean(ratio > 5) * 100), 1)}
        OUT["q17_size_and_capacity"] = {"buys": len(B), "rank_by_traded_value": {"1-100": round(float(np.mean(rk <= 100) * 100), 1), "101-250": round(float(np.mean((rk > 100) & (rk <= 250)) * 100), 1), "251-500+": round(float(np.mean(rk > 250) * 100), 1)},
                                        "capacity": cap17, "sector": "not available: the NSE archive has no sector field"}
        print("Q17", OUT["q17_size_and_capacity"], flush=True)
        # Q19: whole shares
        q19 = {}
        for cap_ in (1e6, 2e5):
            c, e = sleeve(cap=cap_); o = stats(c, e); q19[f"Rs {int(cap_):,} whole shares"] = {x: o[x] for x in ("cagr", "dd")}
        OUT["q19_whole_shares"] = q19; print("Q19", q19, flush=True)
        # Q11: Sharpe and deflated Sharpe
        s0, rb = sharpe(bc); T = len(rb); x = rb - liq[START + 1:]; sk = float(pd.Series(x).skew()); ku = float(pd.Series(x).kurt()) + 3
        srd = s0 / np.sqrt(248); vs = float(np.var(np.array(SH) / np.sqrt(248), ddof=1)); g_ = 0.5772156649
        def dsr(ntr):
            sr0 = math.sqrt(vs) * ((1 - g_) * ND.inv_cdf(1 - 1 / ntr) + g_ * ND.inv_cdf(1 - 1 / (ntr * math.e)))
            z = (srd - sr0) * math.sqrt(T - 1) / math.sqrt(1 - sk * srd + (ku - 1) / 4 * srd ** 2); return round(sr0 * math.sqrt(248), 2), round(ND.cdf(z), 3)
        OUT["q11_sharpe"] = {"sharpe_base_vs_liquid_6pct": round(s0, 2), "nifty_sharpe": round(sharpe(np.r_[np.ones(START), np.cumprod(1 + nr[START:] + dv)])[0], 2),
                             "trials_sharpe_spread_sd": round(math.sqrt(vs) * math.sqrt(248), 2), "trials_counted_here": len(SH), "skew": round(sk, 2), "kurtosis": round(ku, 2),
                             "deflated": {str(nt): dict(zip(("sharpe_needed_by_luck_alone", "prob_real_skill"), dsr(nt))) for nt in (50, 150, 300, 1000)}}
        for lbl, (c_, e_) in (("4 parts, next-day, penalties, filter 200, gold", runs((1, 6, 11, 16), 1, 200, circuit=True, tier=True)),):
            OUT["q11_sharpe"]["realistic_combined_sharpe"] = round(sharpe(c_)[0], 2)
        print("Q11", OUT["q11_sharpe"], flush=True)
        # Q21: how bad can it look vs Nifty (rolling 12 / 24 months), realistic combined version
        cr, _ = runs((1, 6, 11, 16), 1, 200, circuit=True, tier=True); cn = np.r_[np.ones(START), np.cumprod(1 + nr[START:] + dv)]
        cs = pd.Series(cr[START:], index=dates[START:]); ns = pd.Series(cn[START:], index=dates[START:])
        q21 = {}
        for m in (6, 12, 24):
            L_ = int(248 * m / 12); ex_ = (cs / cs.shift(L_) - 1) - (ns / ns.shift(L_) - 1); ex_ = ex_.dropna() * 100
            q21[f"{m}m_vs_nifty_pts"] = {"worst": round(float(ex_.min()), 1), "worst_when": str(ex_.idxmin().date()), "p5": round(float(ex_.quantile(0.05)), 1), "median": round(float(ex_.median()), 1)}
        q21["worst_drop"] = round(100 * float((cs / cs.cummax() - 1).min()), 1); q21["longest_below_peak_days"] = int(max((g.size for _, g in (cs / cs.cummax() < 1).astype(int).groupby(((cs / cs.cummax()) >= 1).cumsum()) ), default=0))
        OUT["q21_stop_rule_calibration"] = q21; print("Q21", q21, flush=True)
        OUT["q18"] = "Worst drop is measured on the DAILY equity curve (every trading day), not month-ends."
        os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_momreview.json" if not DRY else "/tmp/india_momreview_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
    if MODE in ("search", "iima", "filtcheck", "combocheck", "guidestats", "deep", "deepguide", "smallacct", "etffilter", "smallacct2", "smallacct3", "sizegrid", "dexitcheck", "s2check", "s2exit", "s2more", "s2morefix", "small", "timing", "taxtiming", "smallweekly", "alphaweekly", "taxsmart", "taxdiag", "lowattn", "liqonly", "realpark", "pbo", "copygap", "monitor", "fundmatch", "filtvar", "rebalcal", "malen"):
        # Dec 4 2026: strict search for a better India momentum basket. Rules fixed BEFORE running:
        #  - every idea is scored REALISTICALLY: money split over reshuffle days 1/6/11/16, next-day fills, slippage by size
        #    (0.30/0.45/0.60/0.80% for traded-value rank <=100/250/500/more), upper-circuit buys skipped, lower-circuit sells delayed
        #  - ideas are CHOSEN on 2009-2018 only: best 2009-2018 per-year return whose 2009-2018 worst drop is no worse than -35%
        #  - the combination is then checked ONCE on 2019-2026, on the average of all 18 single reshuffle days, and with a deflated Sharpe
        #  - it replaces today's rules only if it beats them on 2019-2026 AND on the 18-day average, without a worse worst drop
        import statistics, math
        ND = statistics.NormalDist()
        Rdf = R; vol60 = R.rolling(60, min_periods=40).std()
        MEM = {k: members(k) for k in (300, 500, 750)}
        Hv, Lv, Cv = H.values, L.values, C.values; Rv = R.values
        lockup = ((Hv == Lv) & (Rv > 0) & np.isfinite(Cv)); lockdn = ((Hv == Lv) & (Rv < 0) & np.isfinite(Cv))
        tvr = tv.where(RC > 20).rank(axis=1, ascending=False).shift(1).values
        def tiered(rk): return 0.003 if not np.isfinite(rk) or rk <= 100 else 0.0045 if rk <= 250 else 0.006 if rk <= 500 else 0.008
        print("building scores...", flush=True)
        a = vol * np.sqrt(248); a6 = vol60 * np.sqrt(248)
        r12 = Pf.pct_change(252); r6 = Pf.pct_change(126); r3 = Pf.pct_change(63)
        SCS = {"(6m+12m)/vol (today)": ((r6 + r12) / a),
               "12-1 month/vol (skip last month)": ((Pf.shift(21) / Pf.shift(252) - 1) / a),
               "(6m+12m) skip last month/vol": (((Pf.shift(21) / Pf.shift(126) - 1) + (Pf.shift(21) / Pf.shift(252) - 1)) / a),
               "(3m+6m+12m)/vol": ((r3 + r6 + r12) / a),
               "(6m+12m)/60-day vol": ((r6 + r12) / a6),
               "52-week-high closeness": (Pf / Pf.rolling(252, min_periods=200).max())}
        pos = (Rdf > 0).astype(float).rolling(252, min_periods=200).mean(); idisc = np.sign(r12) * (1 - 2 * pos)   # frog-in-the-pan: smooth climbs score better
        SCS["(6m+12m)/vol + smooth climb (rank mix)"] = ((r6 + r12) / a).rank(axis=1, pct=True) + (-idisc).rank(axis=1, pct=True)
        nS = pd.Series(nr, index=dates); beta = Rdf.rolling(252, min_periods=200).cov(nS).div(nS.rolling(252, min_periods=200).var(), axis=0)
        res = Rdf.sub(beta.shift(1).mul(nS, axis=0)); SCS["residual momentum (vs Nifty)"] = (res.rolling(231, min_periods=180).sum() / res.rolling(231, min_periods=180).std()).shift(21)
        if os.environ.get("MODE") == "alphaweekly":   # Dec 8: bot 14's score, annualised 1-year Jensen's alpha vs the Nifty (paper_india_alpha.py alpha_scores)
            SCS["1-year alpha vs Nifty"] = (Rdf.rolling(252, min_periods=200).mean() - beta.mul(nS.rolling(252, min_periods=200).mean(), axis=0)) * 248
        SCV = {k: v.values.astype(np.float32) for k, v in SCS.items()}; del res, beta, pos, idisc, SCS["(6m+12m)/vol (today)"]
        SCS = {k: None for k in SCV}
        r1m = Pf.pct_change(21).values; lk = np.nan_to_num(locked, nan=0.0); invv = (1 / vol).values
        # market filters (state known at the previous close)
        nmaS = {m: (n > n.rolling(m).mean()).shift(1, fill_value=False).values for m in (60, 80, 100, 120, 150, 200)}
        ewr = np.zeros(D)
        for t in range(1, D):
            m_ = MEM[500][t - 1] & traded[t]; ewr[t] = float(np.nanmean(Rt[t, m_])) if m_.any() else 0.0
        ewi = pd.Series(np.cumprod(1 + ewr), index=dates)
        ewmaS = {m: (ewi > ewi.rolling(m).mean()).shift(1, fill_value=False).values for m in (60, 80, 100, 120, 150, 200)}
        MI = np.array([d_.year * 12 + d_.month for d_ in dates]); RS = {}; CMUL = [1.0]   # Dec 5: random-timing placebos, cost multiplier
        abv = np.where(MEM[500], above, False); br = pd.Series(abv.sum(1) / np.maximum(MEM[500].sum(1), 1), index=dates)
        brS = {x: (br > x).shift(1, fill_value=False).values for x in (0.4, 0.5)}
        def fstate(f, t):
            kind, x = f
            if kind == "nifty": return bool(nmaS[x][t])
            if kind == "ew": return bool(ewmaS[x][t])
            if kind == "breadth": return bool(brS[x][t])
            if kind == "nifty+ew": return bool(nmaS[x][t]) and bool(ewmaS[100][t])
            if kind == "nifty|ew": return bool(nmaS[x][t]) or bool(ewmaS[100][t])
            if kind == "both": return bool(nmaS[x][t]) and bool(ewmaS[x][t])
            if kind == "rand": return bool(RS[x][MI[t]])
            return True
        HID = {"gold if trending, else liquid (today)": np.where(gtr, gr, liq), "liquid fund": liq, "half gold, half liquid": 0.5 * gr + 0.5 * liq}
        mstarts = [i for i in range(1, D) if dates[i].month != dates[i - 1].month]
        POFF = [0]   # Dec 9: month offset for every>1 plans (copygap mode: June/December like the real index); 0 = unchanged
        PKM = [None]   # Dec 9: per-month signal day override, e.g. {1: 6, 7: 6} (rebalcal mode); None = unchanged
        def plan(k, lag, every=1):
            out = {}; ms = [m for m in mstarts if m >= START]
            for i, m0 in enumerate(ms):
                if (i - POFF[0]) % every: continue
                s_ = m0 + (PKM[0].get(dates[m0].month, k) if PKM[0] else k) - 1
                if s_ < D and dates[s_].month == dates[m0].month and s_ + lag < D: out[s_ + lag] = s_
            return out
        TVV = tv.values; ATT = [None]; RKEY = {}   # Dec 8: less-traded tilt (6-month median traded value) and attention spikes (lowattn mode)
        def tilt_order(order, s_, c_, N, mrow):
            tl = c_.get("tilt")
            if tl is None or len(order) == 0: return order
            if tl[0] in ("lowtv", "rand"):   # from the top M = tl[1] x N by score, the least-traded first (rand: a fixed random stand-in per stock)
                M_ = max(N, int(round(tl[1] * N))); top, rest = order[:M_], order[M_:]
                if tl[0] == "lowtv": key = np.nan_to_num(TVV[s_, top], nan=np.inf)
                else:
                    if tl[2] not in RKEY: RKEY[tl[2]] = np.random.default_rng(int(tl[2])).random(TVV.shape[1])
                    key = RKEY[tl[2]][top]
                return np.concatenate([top[np.argsort(key, kind="stable")], rest])
            if tl[0] == "calm":   # leave out the tl[1] share of the universe with the biggest last-month / 1-year traded-value jump
                a_ = ATT[0][s_]; uv = a_[np.where(mrow)[0]]; uv = uv[np.isfinite(uv)]
                if len(uv) < 20: return order
                thr = np.percentile(uv, 100 * (1 - tl[1])); return order[~(np.nan_to_num(a_[order], nan=0.0) > thr)]
            if tl[0] == "randdrop": return order[np.random.default_rng(int(tl[2]) * 100003 + int(s_)).random(len(order)) >= tl[1]]
            return order
        BASE = dict(score="(6m+12m)/vol (today)", uni=500, N=20, buf=1.5, weight="equal", filt=("nifty", 100), hide="gold if trending, else liquid (today)", rev=None, lock=None, every=1, pcap=None, dexit=False, park=None, reent=None)
        NLEV = n.values   # Dec 6: price caps are in TODAY's rupees, scaled back by the index level
        def sleeve(k, lag, cfg, real=True):
            c_ = {**BASE, **cfg}; P = plan(k, lag, c_["every"]); sc = SCV[c_["score"]]; Mk = MEM[c_["uni"]]; N = c_["N"]; hr = HID[c_["hide"]]
            ok = Mk & ~glitch & np.isfinite(sc)
            w = {}; eq = 1.0; curve = np.ones(D); turn = 0.0; inside = True; pend = set(); dxout = False; plab = None
            for t in range(START, D):
                cash = 1 - sum(w.values()); pr_ = hr[t] if plab is None else (nr[t] + dv if plab == "nifty" else ALR[0][t])
                day_r = sum(wi * Rt[t, j] for j, wi in w.items()) + cash * (pr_ if not inside else liq[t]); eq *= 1 + day_r
                if CTR[0] is not None:
                    for j, wi in w.items(): CTR[0][j] = CTR[0].get(j, 0.0) + wi * Rt[t, j]
                if HELD[0] is not None: HELD[0].update((t, j) for j in w)
                w = {j: wi * (1 + Rt[t, j]) / (1 + day_r) for j, wi in w.items()}
                for j in [j for j in w if not traded[t, j]]: w.pop(j); pend.discard(j)
                for j in [j for j in pend if j in w and not lockdn[t, j]]:
                    eq *= 1 - CMUL[0] * tiered(tvr[t, j]) * w[j]; turn += w[j]; w.pop(j); pend.discard(j)
                dx_ = c_["dexit"]
                if dx_ and inside and w and t not in P:
                    DXC[1] += 1
                    if dx_ is True: trig = not fstate(c_["filt"], t)
                    elif dx_ == "lag2": trig = not fstate(c_["filt"], t - 1)
                    elif dx_ == "weekly": trig = dates[t].weekday() == 0 and not fstate(c_["filt"], t)
                    elif isinstance(dx_, tuple) and dx_[0] == "wday": trig = dates[t].weekday() == dx_[1] and not fstate(c_["filt"], t)   # Dec 7: weekday neighbours of the Monday exit
                    elif dx_ == "weekly0": trig = dates[t].weekday() == 0 and ((not fstate(c_["filt"], t + 1)) if t + 1 < D else False)   # Dec 7: Monday exit at the signal-day close
                    elif dx_ == "lag0": trig = (not fstate(c_["filt"], t + 1)) if t + 1 < D else False   # Dec 7: sell at the same close the filter turns off (timing bracket)
                    else: trig = bool(RX[dx_[1]][t])
                else: trig = False
                if trig and CH[0] is not None and CH[0]["rng"].random() < CH[0]["exit"]: trig = False   # chaos: bot missed this exit day
                if trig:
                    DXC[0] += 1
                    for j in list(w):
                        if real and lockdn[t, j]: pend.add(j); continue
                        eq *= 1 - CMUL[0] * tiered(tvr[t, j]) * w[j]; turn += w[j]; w.pop(j)
                    inside = False; dxout = True
                ren = False
                if c_["reent"] and not inside and t not in P and t - c_["reent"] >= START: ren = all(fstate(c_["filt"], t - i) for i in range(c_["reent"]))
                if t in P or ren:
                    s_ = P[t] if t in P else t - 1; dxout = False; inside = fstate(c_["filt"], s_ + 1 if t > s_ else s_)
                    if inside:
                        okk = ok[s_] & traded[t]
                        if c_["rev"] is not None: okk = okk & ~(r1m[s_] > c_["rev"])
                        if c_["lock"] is not None: okk = okk & ~(lk[s_] > c_["lock"])
                        if c_["pcap"] is not None: okk = okk & (np.nan_to_num(Cv[s_], nan=1e12) <= c_["pcap"] * NLEV[s_] / NLEV[-1])
                        cand = np.where(okk)[0]; order = tilt_order(cand[np.argsort(-sc[s_, cand])], s_, c_, N, Mk[s_]); rank = {j: r for r, j in enumerate(order)}
                        kept = [j for j in w if rank.get(j, 1e9) < c_["buf"] * N][:N]
                        fresh = [j for j in order if j not in kept and not (real and lockup[t, j])]
                        new = kept + fresh[: N - len(kept)]
                        if CH[0] is not None: new = kept + [j for j in new[len(kept):] if CH[0]["rng"].random() >= CH[0]["buy"]]   # chaos: failed buys stay cash
                        if c_["weight"] == "inverse vol":
                            iv = {j: invv[s_, j] if np.isfinite(invv[s_, j]) else 0.0 for j in new}; z = sum(iv.values()) or 1.0; tgt = {j: v / z for j, v in iv.items()}
                        elif c_["weight"] == "scoresize":
                            sv = {j: max(float(sc[s_, j]), 0.0) * float(np.nan_to_num(TVV[s_, j], nan=0.0)) for j in new}; z = sum(sv.values()) or 1.0; tgt = {j: v / z for j, v in sv.items()}
                            for _ in range(10):
                                over = {j for j, v in tgt.items() if v > 0.05}
                                if not over: break
                                fixed = 0.05 * len(over); rest = sum(v for j, v in tgt.items() if j not in over) or 1.0
                                tgt = {j: (0.05 if j in over else v * (1 - fixed) / rest) for j, v in tgt.items()}
                        elif c_["weight"] == "score":
                            sv = {j: max(float(sc[s_, j]), 0.0) for j in new}; z = sum(sv.values()) or 1.0; tgt = {j: v / z for j, v in sv.items()}
                            tgt = {j: min(v, 0.10) for j, v in tgt.items()}; z = sum(tgt.values()) or 1.0; tgt = {j: v / z for j, v in tgt.items()}
                        else: tgt = {j: 1.0 / N for j in new}
                    else: tgt = {}
                    for j in set(tgt) | set(w):
                        d_ = tgt.get(j, 0) - w.get(j, 0)
                        if real and d_ < 0 and j in w and lockdn[t, j]: tgt[j] = w[j]; pend.add(j); continue
                        eq *= 1 - CMUL[0] * (tiered(tvr[t, j]) if real else 0.003) * abs(d_); turn += abs(d_)
                    w = dict(tgt)
                    if REC[0] is not None: REC[0].append((t, tuple(sorted(w))))
                if c_["park"] is not None:   # Dec 6: where idle money waits while out of stocks (Nifty / Alpha 50 ETF instead of gold/liquid)
                    pk = c_["park"]
                    if inside: nl = None
                    elif pk == "nifty_after_exit": nl = "nifty" if dxout else None
                    elif pk == "alpha_after_exit": nl = "alpha" if dxout else None
                    elif pk == "nifty_if_up": nl = "nifty" if nmaS[100][t] else None
                    else: nl = "alpha" if nmaS[100][t] else None
                    if nl != plab:
                        lc_ = {None: 0.0, "nifty": 0.0015, "alpha": 0.003}; eq *= 1 - CMUL[0] * (lc_[plab] + lc_[nl]) * max(cash, 1 - sum(w.values())); plab = nl
                curve[t] = eq
            return curve, turn / ((D - START) / 248)
        DXC = [0, 0]; RX = {}; CTR = [None]; CH = [None]; ALR = [None]; HELD = [None]   # CTR: per-stock return contribution; CH: chaos (failed buys, missed exits)   # Dec 6: daily-exit counters (exits, invested non-reshuffle days) and random-exit placebo days
        REC = [None]   # Dec 6: guidestats records each sleeve's holdings after every reshuffle
        def sharpe(curve):
            r = curve[START + 1:] / curve[START:-1] - 1; x = r - liq[START + 1:]; return float(x.mean() / x.std() * np.sqrt(248)), x
        NTR = [0]; SH = []
        def ev(cfg, days=(1, 6, 11, 16), lag=1):
            cs = [sleeve(k, lag, cfg) for k in days]; curve = sum(c for c, _ in cs) / len(days); o = summ(curve); s_, _ = sharpe(curve)
            NTR[0] += 1; SH.append(s_)
            return {"per_year": o["cagr"], "worst_drop": o["dd"], "train_2009_2018": o["train_2009_2018"], "test_2019_2026": o["test_2019_2026"], "sharpe": round(s_, 2),
                    "after_tax_rough": o["after_tax_rough_cagr"], "turnover_per_year": round(float(np.mean([t_ for _, t_ in cs])), 1)}, curve
        def okpick(o): return o["train_2009_2018"]["dd"] >= -35.0
        OUT = {"note": "Strict search for a better India momentum basket (Dec 4 2026). Realistic scoring (4-part split days 1/6/11/16, next-day fills, size-based slippage, circuits). "
                       "Ideas chosen on 2009-2018 only (best 2009-18 per-year with 2009-18 worst drop no worse than -35%); 2019-2026 checked once at the end. Research only, not financial advice.",
               "built": str(pd.Timestamp.today().date()), "rules_fixed_before_running": True}
        base, bcurve = ev({}); OUT["today_realistic"] = base
        print(f"TODAY (realistic): {base['per_year']}%/yr dd {base['worst_drop']} | train {base['train_2009_2018']} | test {base['test_2019_2026']} | sharpe {base['sharpe']}", flush=True)
        if MODE == "combocheck":
            # Dec 5 2026 (2): the Dec 4 search's rejected 'combination' (top 750, quarterly, keep while in top 50, score-weighted capped 10%,
            # skip >50% risers, breadth filter) had 33.5%/yr but -41.6% worst drop. Swap its crash filter for the strict one (Nifty AND
            # equal-weight top-500 above 100-day). Another hindsight choice, so rules fixed BEFORE running - run it as a SECOND paper bot only if:
            #  (a) it passes the same 5 checks vs today's bot (realistic; 18 start days; 80/120/150-day neighbours; 2x costs; 90% of random timings), AND
            #  (b) it clearly beats the strict filter alone: 18-day average >= +2 pts/yr, 18-day median worst drop no more than 3 pts worse,
            #      better in BOTH 2009-2018 and 2019-2026, and still ahead with 2x costs.
            COMBO = {"every": 3, "uni": 750, "buf": 2.5, "weight": "score", "rev": 0.5}
            A_, S_ = {}, {"filt": ("nifty+ew", 100)}
            C0, CS = {**COMBO, "filt": ("breadth", 0.4)}, {**COMBO, "filt": ("nifty+ew", 100)}
            def d18(cfg):
                cs_, ds_ = [], []
                for k in (range(1, 19) if not DRY else (1, 5, 10)):
                    c, _ = sleeve(k, 1, cfg); o = summ(c); cs_.append(o["cagr"]); ds_.append(o["dd"])
                return {"per_year_mean": round(float(np.mean(cs_)), 1), "per_year_min": float(min(cs_)), "per_year_max": float(max(cs_)), "worst_drop_median": round(float(np.median(ds_)), 1), "worst_drop_worst": float(min(ds_))}
            names = {"today": A_, "strict alone": S_, "combination (breadth filter, Dec 4)": C0, "combination + strict filter": CS}
            OUT["realistic"] = {k: ev(c)[0] for k, c in names.items()}
            for k, o in OUT["realistic"].items(): print("COMBO", k, o["per_year"], o["worst_drop"], o["train_2009_2018"], o["test_2019_2026"], flush=True)
            OUT["all_18_days"] = {k: d18(c) for k, c in names.items()}; print("COMBO 18", OUT["all_18_days"], flush=True)
            OUT["neighbours"] = {str(m): ev({**COMBO, "filt": ("both", m)})[0] for m in (80, 100, 120, 150)}
            CMUL[0] = 2.0; OUT["double_costs"] = {k: ev(c)[0] for k, c in names.items()}; CMUL[0] = 1.0
            mids = sorted(set(MI.tolist())); rng_ = np.random.default_rng(12); pl = []
            st_ = [fstate(("nifty+ew", 100), m) for m in mstarts if m >= START]; p_in = float(np.mean(st_))
            for i in range(200 if not DRY else 5):
                RS[1000 + i] = np.array([True] * (max(mids) + 1)); RS[1000 + i][mids] = rng_.random(len(mids)) < p_in
                o, _ = ev({**COMBO, "filt": ("rand", 1000 + i)}); pl.append(o["per_year"] / max(abs(o["worst_drop"]), 0.1))
            cs = OUT["realistic"]["combination + strict filter"]; r_cs = cs["per_year"] / max(abs(cs["worst_drop"]), 0.1)
            OUT["random_timing_placebo"] = {"n": len(pl), "ratio_p90": round(float(np.percentile(pl, 90)), 2), "combo_strict_ratio": round(r_cs, 2), "beats_pct": round(100 * float(np.mean(np.array(pl) < r_cs)), 1)}
            a, s_ = OUT["realistic"]["today"], OUT["realistic"]["strict alone"]; d = OUT["all_18_days"]; dc = OUT["double_costs"]
            k_ = "combination + strict filter"
            v = {"a1_realistic_vs_today": bool(cs["per_year"] >= a["per_year"] and cs["worst_drop"] >= a["worst_drop"] + 3),
                 "a2_18_days_vs_today": bool(d[k_]["per_year_mean"] > d["today"]["per_year_mean"] and d[k_]["worst_drop_median"] > d["today"]["worst_drop_median"]),
                 "a3_neighbours_vs_today": bool(all(o["per_year"] > a["per_year"] and o["worst_drop"] >= a["worst_drop"] for m, o in OUT["neighbours"].items() if m != "100")),
                 "a4_2x_costs_vs_today": bool(dc[k_]["per_year"] > dc["today"]["per_year"]), "a5_random_timing": bool(OUT["random_timing_placebo"]["beats_pct"] >= 90),
                 "b1_18_day_avg_2pts_over_strict": bool(d[k_]["per_year_mean"] >= d["strict alone"]["per_year_mean"] + 2),
                 "b2_18_day_drop_not_3pts_worse": bool(d[k_]["worst_drop_median"] >= d["strict alone"]["worst_drop_median"] - 3),
                 "b3_both_halves_over_strict": bool(cs["train_2009_2018"]["cagr"] > s_["train_2009_2018"]["cagr"] and cs["test_2019_2026"]["cagr"] > s_["test_2019_2026"]["cagr"]),
                 "b4_2x_costs_over_strict": bool(dc[k_]["per_year"] > dc["strict alone"]["per_year"])}
            v["run_as_second_paper_bot"] = all(v.values()); OUT["verdict"] = v
            OUT["note"] = "Combination (Dec 4 search) with the strict crash filter vs today's bot and the strict filter alone. Realistic engine (4 buy days, next-day fills, slippage, circuits, gold parking). Research only, not financial advice."
            print("COMBO VERDICT", v, flush=True)
            os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_combocheck.json" if not DRY else "/tmp/india_combocheck_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
        if MODE in ("sizegrid", "dexitcheck", "s2check", "s2exit", "s2more", "s2morefix", "small", "timing", "taxtiming", "smallweekly", "alphaweekly", "taxsmart", "taxdiag", "lowattn", "liqonly", "realpark", "pbo", "copygap", "monitor", "fundmatch", "filtvar", "rebalcal", "malen"):
            S_ = {"filt": ("nifty+ew", 100)}; hrv = HID["gold if trending, else liquid (today)"]; fee_ = 18.0; MEM[200] = members(200)
            ra_nif = nr + dv - 0.0005 / 248
            def wst(curve, a, b):
                c = pd.Series(curve, index=dates); q = c[(c.index >= a) & (c.index <= b)]
                if len(q) < 20: return {"per_year": float("nan"), "worst_drop": float("nan")}
                yrs = len(q) / 248; return {"per_year": round(100 * ((q.iloc[-1] / q.iloc[0]) ** (1 / yrs) - 1), 1), "worst_drop": round(100 * float((q / q.cummax() - 1).min()), 1)}
            def yearly(curve):
                c = pd.Series(curve[START - 1:], index=dates[START - 1:]); yr = c.resample("YE").last(); prev = np.r_[c.iloc[0], yr.values[:-1]]
                return {str(k.year): round(100 * (v / p - 1), 1) for k, v, p in zip(yr.index, yr.values, prev)}
            pyr = lambda c, yrs: 100 * ((c[-1] / c[0]) ** (1 / yrs) - 1) if c[0] > 0 else float("nan")
            def etf_path(a_i, b_i, days):
                parts = []
                for k in days:
                    P = plan(k, 1, 1); state = True; eq = 1.0; cur = np.empty(b_i - a_i)
                    for t in range(a_i, b_i):
                        eq *= 1 + (ra_nif[t] if state else hrv[t])
                        if t in P:
                            s_ = P[t]; new = fstate(("nifty+ew", 100), s_ + 1 if t > s_ else s_)
                            if new != state: eq *= 1 - 0.0025; state = new
                        cur[t - a_i] = eq
                    parts.append(cur)
                return sum(parts) / len(parts)
            def cash_sleeve(k, cfg, a_i, b_i, cap, integer=True):
                c_ = {**BASE, **cfg}; P = plan(k, 1, 1); sc = SCV[c_["score"]]; Mk = MEM[c_["uni"]]; N = c_["N"]; hr = HID[c_["hide"]]
                ok = Mk & ~glitch & np.isfinite(sc); pos = {}; cash = float(cap); inside = False; uns = []
                curve = np.empty(b_i - a_i)
                def sell(j, t):
                    nonlocal cash
                    v = pos.pop(j); cash += v * (1 - tiered(tvr[t, j])) - (fee_ if integer else 0.0)
                for t in range(a_i, b_i):
                    cash *= 1 + (liq[t] if inside else hr[t]); pos = {j: v * (1 + Rt[t, j]) for j, v in pos.items()}
                    for j in [j for j in pos if not traded[t, j]]: cash += pos.pop(j)
                    if c_["dexit"] and inside and pos and t not in P and (c_["dexit"] != "weekly" or dates[t].weekday() == 0) and not (isinstance(c_["dexit"], tuple) and c_["dexit"][0] == "wday" and dates[t].weekday() != c_["dexit"][1]) and not fstate(c_["filt"], t):   # Dec 7: whole-share sim honours the Monday-only exit
                        for j in [j for j in pos if not lockdn[t, j]]: sell(j, t)
                        inside = False
                    if not inside and pos and t not in P:
                        for j in [j for j in pos if not lockdn[t, j]]: sell(j, t)
                    if t in P:
                        s_ = P[t]; inside = fstate(c_["filt"], s_ + 1 if t > s_ else s_); new = []
                        if inside:
                            okk = ok[s_] & traded[t]; cand = np.where(okk)[0]; order = tilt_order(cand[np.argsort(-sc[s_, cand])], s_, c_, N, Mk[s_]); rank = {j: r for r, j in enumerate(order)}
                            kept = [j for j in pos if rank.get(j, 1e9) < c_["buf"] * N][:N]; fresh = [j for j in order if j not in kept and not lockup[t, j]]
                            new = kept + fresh[: N - len(kept)]
                        for j in [j for j in pos if j not in new and not lockdn[t, j]]: sell(j, t)
                        eqv = cash + sum(pos.values()); tv_ = eqv / N
                        for j in new:
                            if j in pos: continue
                            cst = tiered(tvr[t, j]); room = min(tv_, cash / (1 + cst))
                            if integer:
                                px = Cv[t, j]
                                if not np.isfinite(px) or px <= 0: continue
                                v = int(room // px) * px
                            else: v = room
                            if v <= 0: continue
                            cash -= v * (1 + cst); pos[j] = v
                        if inside: uns.append(cash / max(cash + sum(pos.values()), 1e-9))
                    curve[t - a_i] = cash + sum(pos.values())
                return curve, (float(np.mean(uns)) if uns else 0.0)
        if MODE in ("s2more", "s2morefix"):
            # Dec 7 2026: four more real-world checks on STRATEGY 2 (top 5 of 200, strict filter, daily exit), after the US test failed.
            # Rules fixed BEFORE running:
            #  T1 DATA: every day a held stock's move was rewritten as a 'corporate action' (gap <= -18%, move <= -30% or >= +80%) or moved 20%+
            #     is checked against Yahoo's adjusted prices; the strategy is rerun with Yahoo's moves where Yahoo has the stock (2 passes), and
            #     with a worst case (masked days with a gap of -35% to -18% and no Yahoo data treated as real falls). Scores are not recomputed.
            #     PASS: Yahoo-corrected per year >= ETF+filter + 5 and worst fall (worst of 4 accounts) >= -50%; worst case per year >= ETF+filter + 3.
            #     The same reruns for the 20-stock basket are reported.
            #  T2 TIMING: orders placed at the next morning's open fill between the signal day's close and the next close. Bracket: fills and
            #     daily exit at the signal-day close (lag 0) vs the next close (as tested). PASS: both >= ETF+filter + 5 with worst fall >= -50%.
            #  T3 WALK-FORWARD PICK: each January 2003-2026, using only data up to the previous December, pick among 20 setups (top 1/3/5/10/20
            #     x 200/500 most-traded x daily exit off/on) the highest per year so far whose worst fall so far is >= -45% (else the Nifty ETF +
            #     filter), hold it that year, 0.5% per switch. PASS: per year >= ETF+filter + 5 over 2003-2026 and worst fall >= -50%.
            #  T4 ODDS: 20,000 block-bootstrap paths (6-month blocks of monthly returns, strategy and ETF together). PASS: >= 80% chance to beat
            #     the ETF + filter over 10 years.
            #  Trust: T1 fails -> LOW; T1, T2, T3 and T4 all pass -> GOOD (up from MEDIUM); otherwise stays MEDIUM.
            import collections
            Rt = np.array(Rt, dtype=np.float64, copy=True)   # newer pandas hands back read-only arrays; sleeve() reads this same name
            S2 = {**S_, "dexit": "weekly" if WKX else True, "N": 5, "uni": 200}; M20 = dict(S_); D4 = (1, 6, 11, 16) if not DRY else (1, 6); avg = lambda cs: sum(cs) / len(cs)
            etf = np.r_[np.ones(START), etf_path(START, D, (1, 6, 11, 16))]; E = wst(etf, "1998-01-01", "2100-01-01"); RES = {"etf_filter": E}; V = {}
            def st(cs, a="1998-01-01", b="2100-01-01"):
                o = [wst(c, a, b) for c in cs]
                return {"per_year": round(float(np.mean([x["per_year"] for x in o])), 1), "worst_typical": round(float(np.median([x["worst_drop"] for x in o])), 1), "worst_worst": round(float(np.min([x["worst_drop"] for x in o])), 1)}
            base_c = [sleeve(k, 1, S2)[0] for k in D4]; B = st(base_c); RES["base"] = B; RES["main_20_stock_as_tested"] = st([sleeve(k, 1, M20)[0] for k in D4])
            # ---- T1 data check against Yahoo
            cav = ca.values; raw = (C / PC - 1).values; gapv = gap.values; ych = {}; rows = {}; CHY = {}; CHW = {}
            def yfast(s):
                b_ = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(s + '.NS')}?period1={int(pd.Timestamp('1996-01-01').timestamp())}&period2={int(time.time())}&interval=1d", tries=2)
                if not b_: return None
                try:
                    j_ = json.loads(b_)["chart"]["result"][0]; q_ = j_["indicators"]["quote"][0]; adj = (j_["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q_["close"]
                    y_ = pd.Series(adj, index=pd.to_datetime(j_["timestamp"], unit="s").normalize()).dropna(); return y_[~y_.index.duplicated(keep="last")]
                except Exception: return None
            def held_flags(cfgs):
                HELD[0] = set()
                for cfg in cfgs:
                    for k in D4: sleeve(k, 1, cfg)
                h_ = HELD[0]; HELD[0] = None
                return {(t, j) for (t, j) in h_ if cav[t, j] or abs(Rt[t, j]) >= 0.2}
            def verify(pairs):
                for s in sorted({tick[j] for _, j in pairs} - set(ych)):
                    ych[s] = None if DRY else yfast(s); time.sleep(0.2)
                for (t, j) in pairs:
                    if (t, j) in rows: continue
                    s = tick[j]; y_ = ych.get(s); yr_ = None
                    if y_ is not None and dates[t] in y_.index:
                        i = y_.index.get_loc(dates[t])
                        if i > 0 and (dates[t] - y_.index[i - 1]).days <= 7: yr_ = float(y_.iloc[i] / y_.iloc[i - 1] - 1)
                    used = float(Rt[t, j]); rw = float(raw[t, j]) if np.isfinite(raw[t, j]) else None; gp = float(gapv[t, j]) if np.isfinite(gapv[t, j]) else None
                    yok = yr_ is not None and abs(yr_) <= 0.30   # Yahoo's adjusted series is wrong around some old splits (e.g. +900%): use it only when plausible
                    if cav[t, j] and rw is not None and -0.35 <= rw <= -0.15:   # ambiguous: a real lower-circuit fall or a small bonus
                        if yok and abs(yr_ - rw) <= 0.03: CHY[(t, j)] = rw         # Yahoo confirms a real fall
                        CHW[(t, j)] = rw                                           # worst case: treat as a real fall
                    elif yok and not cav[t, j] and abs(yr_ - used) > 0.05: CHY[(t, j)] = CHW[(t, j)] = yr_
                    cl = "no usable Yahoo data" if not yok else ("matches" if abs(yr_ - used) <= 0.05 else "real fall missed" if yr_ < used else "real rise missed")
                    rows[(t, j)] = {"day": str(dates[t].date()), "stock": s, "masked_as_corporate_action": bool(cav[t, j]), "used": round(used, 4), "raw_nse": None if rw is None else round(rw, 4),
                                    "gap": None if gp is None else round(gp, 4), "yahoo": None if yr_ is None else round(yr_, 4), "class": cl}
            def apply(ch):
                old = {k: Rt[k] for k in ch}
                for k, v in ch.items(): Rt[k] = v
                return old
            verify(held_flags([S2, M20])); old = apply(CHY); verify(held_flags([S2, M20])); [Rt.__setitem__(k, v) for k, v in old.items()]
            def rerun(ch):
                old = apply(ch); a = st([sleeve(k, 1, S2)[0] for k in D4]); b = st([sleeve(k, 1, M20)[0] for k in D4]); [Rt.__setitem__(k, v) for k, v in old.items()]; return a, b
            RES["t1_yahoo_corrected"], RES["t1_yahoo_corrected_20_stock"] = rerun(CHY); RES["t1_worst_case"], RES["t1_worst_case_20_stock"] = rerun(CHW)
            rl = list(rows.values()); RES["t1_flagged_days"] = {"n": len(rl), "by_class": dict(collections.Counter(r["class"] for r in rl)), "stocks": len(ych), "stocks_on_yahoo": sum(v is not None for v in ych.values()),
                                                               "masked_days": sum(r["masked_as_corporate_action"] for r in rl)}
            RES["t1_biggest_misses"] = sorted([r for r in rl if r["yahoo"] is not None and r["class"] != "matches"], key=lambda r: -abs(r["yahoo"] - r["used"]))[:20]
            yc, wc = RES["t1_yahoo_corrected"], RES["t1_worst_case"]
            V["T1_data"] = yc["per_year"] >= E["per_year"] + 5 and yc["worst_worst"] >= -50 and wc["per_year"] >= E["per_year"] + 3
            print("S2M T1", RES["t1_flagged_days"], "| corrected", yc, "| worst case", wc, "| 20-stock", RES["t1_yahoo_corrected_20_stock"], RES["t1_worst_case_20_stock"], flush=True)
            # ---- T2 order timing bracket
            t2 = st([sleeve(k, 0, {**S2, "dexit": "weekly0" if WKX else "lag0"})[0] for k in D4]); RES["t2_fills_and_exit_at_signal_close"] = t2; RES["t2_fills_and_exit_next_close_as_tested"] = B
            V["T2_timing"] = t2["per_year"] >= E["per_year"] + 5 and t2["worst_worst"] >= -50 and B["per_year"] >= E["per_year"] + 5 and B["worst_worst"] >= -50
            print("S2M T2", t2, B, flush=True)
            # ---- T3 walk-forward pick
            CAND = {f"top {Nn} of {U}" + ((", Monday exit" if WKX else ", daily exit") if dxx else ""): {**S_, "N": Nn, "uni": U, "dexit": ("weekly" if WKX else True) if dxx else False} for Nn in (1, 3, 5, 10, 20) for U in (200, 500) for dxx in (False, True)}
            cur = {nm: avg([sleeve(k, 1, cfg)[0] for k in D4]) for nm, cfg in CAND.items()}
            a0 = int(np.searchsorted(dates.values, np.datetime64("2003-01-01"))); wf = np.ones(D); eq = 1.0; picks = {}; prev = None
            for Y in range(2003, dates[-1].year + 1):
                a_i = int(np.searchsorted(dates.values, np.datetime64(f"{Y}-01-01"))); b_i = min(int(np.searchsorted(dates.values, np.datetime64(f"{Y + 1}-01-01"))), D)
                best, bestv = None, -1e9
                for nm, c in cur.items():
                    q = c[START - 1:a_i]
                    if len(q) < 250: continue
                    py = (q[-1] / q[0]) ** (248 / len(q)) - 1; dd_ = float((q / np.maximum.accumulate(q) - 1).min())
                    if dd_ >= -0.45 and py > bestv: best, bestv = nm, py
                pick = best or "Nifty ETF + filter"; picks[str(Y)] = pick; c = cur.get(pick, etf)
                if prev is not None and pick != prev: eq *= 1 - 0.005
                for t in range(a_i, b_i): eq *= c[t] / c[t - 1]; wf[t] = eq
                prev = pick
            wr = wst(wf, "2003-01-01", "2100-01-01"); e03 = wst(etf, "2003-01-01", "2100-01-01")
            RES["t3_walk_forward"] = {"result": wr, "etf_filter_same_years": e03, "fixed_strategy2_same_years": st(base_c, "2003-01-01"), "picks": picks,
                                      "candidates_1998_2026": {nm: wst(c, "1998-01-01", "2100-01-01") for nm, c in cur.items()}}
            V["T3_walk_forward"] = wr["per_year"] >= e03["per_year"] + 5 and wr["worst_drop"] >= -50
            print("S2M T3", wr, e03, picks, flush=True)
            # ---- T4 odds (block bootstrap)
            sel = dates >= pd.Timestamp("1998-01-01")
            ms = pd.Series(avg(base_c)[sel], index=dates[sel]).resample("ME").last().pct_change().dropna(); me = pd.Series(etf[sel], index=dates[sel]).resample("ME").last().pct_change().dropna()
            ms, me = ms.align(me, join="inner"); la_, lb_ = np.log1p(ms.values), np.log1p(me.values); n_ = len(la_); rng_ = np.random.default_rng(5); PATHS = 20000 if not DRY else 500; odds = {}
            for yrs_, h in ((5, 60), (10, 120)):
                nb = -(-h // 6); stt = rng_.integers(0, n_, size=(PATHS, nb)); idx = ((stt[:, :, None] + np.arange(6)) % n_).reshape(PATHS, -1)[:, :h]
                a_, b_ = la_[idx].sum(1), lb_[idx].sum(1)
                odds[f"{yrs_}_years"] = {"chance_beats_etf_filter": round(float(np.mean(a_ > b_)), 3), "chance_loses_money": round(float(np.mean(a_ < 0)), 3), "median_multiple": round(float(np.exp(np.median(a_))), 2),
                                         "bad_case_multiple_p10": round(float(np.exp(np.percentile(a_, 10))), 2), "etf_median_multiple": round(float(np.exp(np.median(b_))), 2)}
            RES["t4_odds"] = odds; V["T4_odds_10_years"] = odds["10_years"]["chance_beats_etf_filter"] >= 0.8; print("S2M T4", odds, flush=True)
            V = {k: bool(v) for k, v in V.items()}
            trust = "LOW" if not V["T1_data"] else ("GOOD" if all(V.values()) else "MEDIUM")
            OUT["results"] = RES; OUT["checks"] = V; OUT["verdict"] = {"trust": trust, "passed": f"{sum(V.values())} of {len(V)}"}; print("S2M VERDICT", OUT["verdict"], json.dumps(V), flush=True)
            OUT["rules"] = "Fixed before running: T1 data (Yahoo-corrected >= ETF+filter+5 and worst >= -50%; worst case >= ETF+filter+3), T2 timing bracket (both >= ETF+filter+5, worst >= -50%), T3 walk-forward pick 2003-2026 (>= ETF+filter+5, worst >= -50%), T4 bootstrap (>= 80% chance to beat the ETF+filter over 10 years). T1 fails -> LOW; all pass -> GOOD; else MEDIUM."
            OUT["note"] = "More real-world checks on the India Rs 2-10 lakh pick (Dec 7 2026): data errors vs Yahoo, order timing, walk-forward picking, odds. Research only, not financial advice."
            os.makedirs("data", exist_ok=True); json.dump(OUT, open(("data/india_s2more_weekly.json" if WKX else "data/india_s2more_fix.json" if MODE.endswith("fix") else "data/india_s2more.json") if not DRY else "/tmp/india_s2more_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
        if MODE in ("small", "smallweekly"):
            # Dec 7 2026: options for SMALL amounts (under about Rs 1-3 lakh), where whole shares and Rs 18 per sale hurt a 5- or 20-stock basket.
            # Everything here can be bought in any rupee amount (mutual-fund units, or ETF units of a few hundred rupees). Rules fixed BEFORE running:
            #  Candidates (fund fee 0.45%/yr inside the factor funds; Nifty ETF 0.05%/yr; 0.25% per switch; dividends: Nifty ETF +1.3%/yr as
            #  everywhere in this file, the stock-built proxies +1.3%/yr too):
            #   N0 Nifty 50 ETF, buy and hold        N1 Nifty 50 ETF + strict filter (today's small-account pick, monthly check)
            #   M1 momentum index fund = proxy of NIFTY200 MOMENTUM 30: top 30 of the 200 most-traded by (6m+12m)/vol, reshuffled Jan + Jul, equal weight
            #   M2 M1 + the strict filter (gold-if-trending / liquid when off)
            #   L1 low-volatility index fund = proxy of NIFTY100 LOW VOLATILITY 30: the 30 calmest of the 100 most-traded (1-year volatility),
            #      reshuffled every 3 months, weight 1/volatility        L2 L1 + the strict filter
            #   G1 Nifty / gold / cash monthly switch: hold whichever of the Nifty ETF and gold rose more over 6 months, if that beat cash; else liquid
            #  REAL DATA: proxies are compared with the official index (NSE Indices total-return series, less the 0.45% fee) and the real fund NAV
            #  (data/india_small_real.json). A proxy more than 4 points a year off the official index over the shared years is NOT TRUSTED.
            #  Where the official index exists, the real-index version (from its first full year) is judged too, and both must pass.
            #  PASS = better than N1 for small amounts, all of:
            #    P1 per year >= N1 + 2 (same years) and worst fall >= -50%      P2 ahead of N1 in both halves (to 2008 / 2009 on; real index: 2005-15 / 2016 on)
            #    P3 ahead of N1 in >= 60% of 3-year stretches                     P4 after tax (tax only when you sell, rough) ahead of N1
            #  Research only, not financial advice.
            Rt = np.array(Rt, dtype=np.float64, copy=True)
            MEM[100] = members(100); MEM[200] = members(200)
            v252 = R.rolling(252, min_periods=200).std(); SCV["calm (1/1-year vol)"] = (1 / v252).values.astype(np.float32)
            D4 = (1, 6, 11, 16) if not DRY else (1, 6); avg = lambda cs: sum(cs) / len(cs)
            FEE, DIV = 0.0045 / 248, dv
            def daily(curve, extra=0.0):
                r = np.zeros(D); r[START:] = curve[START:] / np.r_[curve[START - 1] if START > 0 else 1.0, curve[START:-1]] - 1; r[START:] += extra; return r
            def grow(r, a_i):
                c = np.ones(D); c[a_i:] = np.cumprod(1 + np.nan_to_num(r[a_i:])); return c
            # ---- proxies (fund's own trading costs are inside the engine; investor pays nothing per trade)
            M1c = avg([sleeve(k, 1, {"uni": 200, "N": 30, "every": 6, "filt": ("none", 0), "weight": "equal", "buf": 1.0})[0] for k in D4])
            L1c = avg([sleeve(k, 1, {"uni": 100, "N": 30, "every": 3, "filt": ("none", 0), "weight": "inverse vol", "buf": 1.0, "score": "calm (1/1-year vol)"})[0] for k in D4])
            S2 = {**S_, "dexit": True, "N": 5, "uni": 200}; S2c = avg([sleeve(k, 1, S2)[0] for k in D4])
            A = {"nifty": ra_nif.copy(), "mom": daily(M1c, DIV - FEE), "low": daily(L1c, DIV - FEE), "gold": gr.copy(), "liquid": liq.copy(), "out": hrv.copy()}
            # ---- real series
            REAL = {}; RJ = {}
            if not DRY and os.path.exists("data/india_small_real.json"):
                RJ = json.load(open("data/india_small_real.json"))["series"]
                for kk, s in RJ.items():
                    x = pd.Series(s["v"], index=pd.to_datetime(s["d"])); x = x[~x.index.duplicated()].sort_index()
                    xr = x.reindex(dates).ffill(); r = np.array(xr.pct_change().to_numpy(), dtype=np.float64, copy=True); first = int(np.searchsorted(dates.values, np.datetime64(x.index[0]))) + 1
                    r[:first] = np.nan; r = np.where(np.abs(r) < 0.25, r, 0.0); REAL[kk] = (r, first, s["label"], s["source"])
            if "idx_mom30_tri" in REAL: A["mom_real"] = REAL["idx_mom30_tri"][0] - FEE
            if "idx_lowvol30_tri" in REAL: A["low_real"] = REAL["idx_lowvol30_tri"][0] - FEE
            # ---- one engine for every path: monthly decision on 4 split days, 0.25% per switch, optional tax only when you sell
            RATE = {"nifty": (0.208, 0.13), "mom": (0.208, 0.13), "low": (0.208, 0.13), "mom_real": (0.208, 0.13), "low_real": (0.208, 0.13), "gold": (0.312, 0.13), "liquid": (0.312, 0.312), "out": (0.312, 0.312)}
            def path(choose, a_i, days=D4, tax=False):
                parts, sws = [], []
                for k in days:
                    P = plan(k, 1, 1); stt = choose(a_i - 1); eq = 1.0; seg = 1.0; segt = a_i; cur = np.ones(D); nsw = 0
                    for t in range(a_i, D):
                        eq *= 1 + np.nan_to_num(A[stt][t])
                        if t in P and P[t] >= a_i - 1:
                            new = choose(P[t])
                            if new != stt:
                                if tax and eq > seg: lo, hi = RATE[stt]; eq -= (eq - seg) * (lo if t - segt < 248 else hi)
                                eq *= 1 - 0.0025; nsw += 1; stt = new; seg = eq; segt = t
                        cur[t] = eq
                    if tax and eq > seg: eq_ = eq - (eq - seg) * RATE[stt][1]; cur[-1] = eq_   # cashed out at the end (long-term rate: rough)
                    parts.append(cur); sws.append(nsw)
                return avg(parts), float(np.mean(sws)) / ((D - a_i) / 248)
            filt_on = lambda s_: fstate(("nifty+ew", 100), s_ + 1)
            def hold(asset): return lambda s_: asset
            def with_filter(asset): return lambda s_: asset if filt_on(s_) else "out"
            def switch(lb):
                def ch(s_):
                    if s_ - lb < 0: return "liquid"
                    rn, rg = n.values[s_] / n.values[s_ - lb] - 1, gold.values[s_] / gold.values[s_ - lb] - 1; rc = 1.06 ** (lb / 248) - 1
                    best, rb = ("nifty", rn) if rn >= rg else ("gold", rg)
                    return best if rb > rc else "liquid"
                return ch
            STRATS = {"N0": ("Nifty 50 ETF, buy and hold", hold("nifty")), "N1": ("Nifty 50 ETF + strict filter (today's pick)", with_filter("nifty")),
                      "M1": ("Momentum index fund (Nifty200 Momentum 30 proxy), buy and hold", hold("mom")), "M2": ("Momentum index fund + strict filter", with_filter("mom")),
                      "L1": ("Low-volatility index fund (Nifty100 Low Vol 30 proxy), buy and hold", hold("low")), "L2": ("Low-volatility index fund + strict filter", with_filter("low")),
                      "G1": ("Nifty / gold / cash monthly switch (6-month)", switch(126))}
            if "mom_real" in A: STRATS["M1r"] = ("Momentum index fund, REAL index (from its start)", hold("mom_real")); STRATS["M2r"] = ("Momentum, REAL index + strict filter", with_filter("mom_real"))
            if "low_real" in A: STRATS["L1r"] = ("Low-volatility fund, REAL index (from its start)", hold("low_real")); STRATS["L2r"] = ("Low-vol, REAL index + strict filter", with_filter("low_real"))
            # real fund NAVs (fees already inside): the same hold / filter paths, from the first full month of each fund
            for fk, ak, lab in (("mf_mom30", "mom_fund", "Momentum"), ("etf_lowvolietf", "low_fund", "Low-volatility")):
                if fk in REAL:
                    A[ak] = np.nan_to_num(REAL[fk][0]); RATE[ak] = (0.208, 0.13)
                    STRATS[ak + "_hold"] = (f"{lab}: REAL fund ({REAL[fk][2]}), buy and hold", hold(ak)); STRATS[ak + "_filt"] = (f"{lab}: REAL fund + strict filter", with_filter(ak))
            def start_of(key):
                if key.startswith(("mom_fund", "low_fund")):
                    fk = "mf_mom30" if key.startswith("mom") else "etf_lowvolietf"; first = REAL[fk][1]; d = dates[first]
                    return int(np.searchsorted(dates.values, np.datetime64(f"{d.year + (d.month == 12)}-{d.month % 12 + 1:02d}-01")))
                if key.endswith("r"): first = REAL["idx_mom30_tri" if key.startswith("M") else "idx_lowvol30_tri"][1]; y = dates[first].year + 1; return int(np.searchsorted(dates.values, np.datetime64(f"{y}-01-01")))
                return START
            def threeyr(c, cb, a_i):
                s = pd.Series(c[a_i:], index=dates[a_i:]).resample("ME").last(); b = pd.Series(cb[a_i:], index=dates[a_i:]).resample("ME").last()
                g, gb = (s.shift(-36) / s).dropna(), (b.shift(-36) / b).dropna(); return round(float((g > gb).mean()), 2) if len(g) else float("nan")
            if MODE == "smallweekly":
                # Dec 8 2026 (Sai asked): does the Monday-only exit also help the SMALL-MONEY picks, which today check the filter only monthly?
                #  N1 Nifty 50 ETF + strict filter, M2 momentum index fund (index copy) + strict filter, plus the REAL UTI fund (2021-26) and the
                #  real NIFTYBEES ETF where available. Weekly version: on a Monday between monthly checks, if the strict filter is off, switch to
                #  gold (if trending) / liquid until the next monthly check (0.25% per switch, tax when selling as in the small test).
                # Rules fixed BEFORE running (weekly vs the same pick checked monthly); ADOPT only if ALL hold:
                #  W1 1998-2026: (per year >= base + 1.0 and worst >= base - 2) OR (worst >= base + 4 and per year >= base - 1)
                #  W2 halves 1998-2008 / 2009-2026: per year >= base - 1 and worst >= base - 3; 2009-2026 per year >= base - 0.5
                #  W3 after tax (tax only when selling): >= base - 0.5
                #  W4 18 split days: mean per year >= base - 0.5
                #  W5 the other weekdays (Tue-Fri) pass W1 in at least 3 of 4
                #  W6 2016-2026 per year >= base - 1.5
                #  W7 real data (each real series available): per year >= monthly - 1.0 and worst >= monthly - 2
                FD = ("nifty+ew", 100); RISKY = {"nifty", "mom", "mom_fund", "niftybees", "mom_real"}
                def pathw(choose, a_i, days=D4, tax=False, wk=None):
                    parts = []
                    for k in days:
                        P = plan(k, 1, 1); stt = choose(a_i - 1); eq = 1.0; seg = 1.0; segt = a_i; cur = np.ones(D)
                        for t in range(a_i, D):
                            eq *= 1 + np.nan_to_num(A[stt][t]); new = None
                            if t in P and P[t] >= a_i - 1: new = choose(P[t])
                            elif wk is not None and stt in RISKY and dates[t].weekday() == wk and not fstate(FD, t): new = "out"
                            if new is not None and new != stt:
                                if tax and eq > seg: lo, hi = RATE[stt]; eq -= (eq - seg) * (lo if t - segt < 248 else hi)
                                eq *= 1 - 0.0025; stt = new; seg = eq; segt = t
                            cur[t] = eq
                        if tax and eq > seg: cur[-1] = eq - (eq - seg) * RATE[stt][1]
                        parts.append(cur)
                    return avg(parts)
                if "etf_niftybees" in REAL: A["niftybees"] = np.nan_to_num(REAL["etf_niftybees"][0]); RATE["niftybees"] = (0.208, 0.13)
                def real_start(fk):
                    d = dates[REAL[fk][1]]; return int(np.searchsorted(dates.values, np.datetime64(f"{d.year + (d.month == 12)}-{d.month % 12 + 1:02d}-01")))
                def W1(r, b): return bool((r["per_year"] >= b["per_year"] + 1.0 and r["worst_drop"] >= b["worst_drop"] - 2) or (r["worst_drop"] >= b["worst_drop"] + 4 and r["per_year"] >= b["per_year"] - 1))
                RESW, VW = {}, {}
                for key, ak in (("N1 Nifty 50 ETF + strict filter", "nifty"), ("M2 momentum index fund (index copy) + strict filter", "mom")):
                    ch = with_filter(ak); a_i = START; d0 = str(dates[a_i].date())
                    bm, wm = pathw(ch, a_i), pathw(ch, a_i, wk=0)
                    o = {}
                    for lab, c in (("monthly", bm), ("monday", wm)):
                        o[lab] = {**wst(c, d0, "2100-01-01"), "1998-2008": wst(c, d0, "2008-12-31"), "2009-2026": wst(c, "2009-01-01", "2100-01-01"), "2016-2026": wst(c, "2016-01-01", "2100-01-01")["per_year"], "yearly": yearly(c)}
                    o["monthly"]["after_tax"] = wst(pathw(ch, a_i, tax=True), d0, "2100-01-01")["per_year"]; o["monday"]["after_tax"] = wst(pathw(ch, a_i, tax=True, wk=0), d0, "2100-01-01")["per_year"]
                    D18 = list(range(1, 19)) if not DRY else [1, 6]
                    o["monthly"]["d18"] = wst(pathw(ch, a_i, days=D18), d0, "2100-01-01")["per_year"]; o["monday"]["d18"] = wst(pathw(ch, a_i, days=D18, wk=0), d0, "2100-01-01")["per_year"]
                    o["other_weekdays"] = {nm: wst(pathw(ch, a_i, wk=w), d0, "2100-01-01") for w, nm in ((1, "Tue"), (2, "Wed"), (3, "Thu"), (4, "Fri"))}
                    real = {}
                    for rk, fk, rlab in (("mom_fund", "mf_mom30", "real UTI Nifty200 Momentum 30 fund"), ("niftybees", "etf_niftybees", "real NIFTYBEES ETF")):
                        if (ak == "mom" and rk == "mom_fund" or ak == "nifty" and rk == "niftybees") and rk in A and fk in REAL:
                            r_i = real_start(fk); rd = str(dates[r_i].date()); chr_ = with_filter(rk)
                            real[rlab] = {"from": rd, "monthly": wst(pathw(chr_, r_i), rd, "2100-01-01"), "monday": wst(pathw(chr_, r_i, wk=0), rd, "2100-01-01")}
                    o["real"] = real
                    b, w = o["monthly"], o["monday"]
                    v = {"W1_whole_period": W1(w, b),
                         "W2_halves": bool(all(w[h]["per_year"] >= b[h]["per_year"] - 1 and w[h]["worst_drop"] >= b[h]["worst_drop"] - 3 for h in ("1998-2008", "2009-2026")) and w["2009-2026"]["per_year"] >= b["2009-2026"]["per_year"] - 0.5),
                         "W3_after_tax": bool(w["after_tax"] >= b["after_tax"] - 0.5), "W4_18_days": bool(w["d18"] >= b["d18"] - 0.5),
                         "W5_other_weekdays": bool(sum(W1(x, b) for x in o["other_weekdays"].values()) >= 3), "W6_since_2016": bool(w["2016-2026"] >= b["2016-2026"] - 1.5),
                         "W7_real_data": bool(all(x["monday"]["per_year"] >= x["monthly"]["per_year"] - 1.0 and x["monday"]["worst_drop"] >= x["monthly"]["worst_drop"] - 2 for x in real.values()))}
                    v["adopt"] = all(v.values()); RESW[key] = o; VW[key] = v
                    print("SW", key, json.dumps({k_: {kk: x[kk] for kk in ("per_year", "worst_drop", "after_tax", "d18", "2016-2026")} for k_, x in (("monthly", b), ("monday", w))}), json.dumps(real)[:400], v, flush=True)
                OUT.update({"note": "Monday-only exit for the small-money India picks (Dec 8 2026; corrected NSE data 1998-2026, real fund/ETF where available). Research only, not financial advice.",
                            "results": RESW, "checks": VW, "verdict": {k_: ("ADOPT" if v_["adopt"] else "keep monthly") for k_, v_ in VW.items()},
                            "rules": "Weekly vs monthly, fixed before running: W1 +1 pt/yr without a deeper fall (or 4 pts smaller fall within 1 pt); W2 halves within 1 pt / 3 pts and 2009-2026 within 0.5; W3 after tax within 0.5; W4 18 days within 0.5; W5 3 of 4 other weekdays pass W1; W6 2016-2026 within 1.5; W7 real fund/ETF within 1 pt and 2 pts of fall. All must hold."})
                os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_smallweekly.json" if not DRY else "/tmp/india_smallweekly_dry.json", "w"), indent=1, default=float); print("SW VERDICT", OUT["verdict"], flush=True); return
            RES = {}; CUR = {}
            for key, (label, ch) in STRATS.items():
                a_i = start_of(key); c, swy = path(ch, a_i); ct, _ = path(ch, a_i, tax=True); nb, _ = path(STRATS["N1"][1], a_i); nbt, _ = path(STRATS["N1"][1], a_i, tax=True)
                d0 = str(dates[a_i].date()); mid = "2009-01-01" if a_i == START else "2016-01-01" if key.endswith("r") else str(dates[(a_i + D) // 2].date())
                o = {"label": label, "from": d0, **wst(c, d0, "2100-01-01"), "switches_per_year": round(swy, 1),
                     "after_tax_sell_only": wst(ct, d0, "2100-01-01")["per_year"], "after_tax_every_year_rule": summ(c)["after_tax_rough_cagr"] if a_i == START else None,
                     "first_half": wst(c, d0, mid)["per_year"], "second_half": wst(c, mid, "2100-01-01")["per_year"],
                     "N1_same_years": {**wst(nb, d0, "2100-01-01"), "after_tax_sell_only": wst(nbt, d0, "2100-01-01")["per_year"], "first_half": wst(nb, d0, mid)["per_year"], "second_half": wst(nb, mid, "2100-01-01")["per_year"]},
                     "beats_N1_3yr_share": threeyr(c, nb, a_i), "yearly": yearly(c) if a_i == START else {k_: v_ for k_, v_ in yearly(c).items() if int(k_) >= dates[a_i].year}}
                if a_i != START: o["N0_same_years"] = {**wst(path(STRATS["N0"][1], a_i)[0], d0, "2100-01-01"), "after_tax_sell_only": wst(path(STRATS["N0"][1], a_i, tax=True)[0], d0, "2100-01-01")["per_year"]}
                if key not in ("N0", "N1"):
                    b = o["N1_same_years"]
                    o["checks"] = {"P1_return_and_worst": bool(o["per_year"] >= b["per_year"] + 2 and o["worst_drop"] >= -50), "P2_both_halves": bool(o["first_half"] > b["first_half"] and o["second_half"] > b["second_half"]),
                                   "P3_3yr_stretches": bool(o["beats_N1_3yr_share"] >= 0.6), "P4_after_tax": bool(o["after_tax_sell_only"] > b["after_tax_sell_only"])}
                    o["pass"] = all(o["checks"].values())
                RES[key] = o; CUR[key] = c
                print(f"{key:4s} {label[:62]:62s} {o['per_year']:5.1f}%/yr worst {o['worst_drop']:6.1f} | after tax {o['after_tax_sell_only']} | N1 same yrs {o['N1_same_years']['per_year']} | pass {o.get('pass')}", flush=True)
            # ---- sensitivity of the switch (look-back fixed at 6 months above; 3 and 12 shown, not picked)
            SEN = {f"G1_{lb}m": wst(path(switch(lb * 21), START)[0], "1998-01-01", "2100-01-01") for lb in (3, 12)}
            SEN["M1_buffer_2x"] = wst(avg([sleeve(k, 1, {"uni": 200, "N": 30, "every": 6, "filt": ("none", 0), "weight": "equal", "buf": 2.0})[0] for k in D4]), "1998-01-01", "2100-01-01")
            SEN["M1_score_weighted"] = wst(avg([sleeve(k, 1, {"uni": 200, "N": 30, "every": 6, "filt": ("none", 0), "weight": "score", "buf": 1.0})[0] for k in D4]), "1998-01-01", "2100-01-01")
            # ---- real-data check: proxy vs official index vs real fund over shared years
            CHK = {}
            def cmp(name, proxy_r, real_key, limit):
                if real_key not in REAL: CHK[name] = {"real": None, "note": "no real series"}; return
                r, first, lab, src = REAL[real_key]; a_i = max(first + 5, START); ok = np.isfinite(r[a_i:])
                if ok.sum() < 200: CHK[name] = {"real": lab, "note": "too short"}; return
                rr = np.nan_to_num(r) - (FEE if real_key.startswith("idx_") else 0.0); cp, cr = grow(proxy_r, a_i), grow(rr, a_i); d0 = str(dates[a_i].date())
                mp = pd.Series(cp[a_i:], index=dates[a_i:]).resample("ME").last().pct_change().dropna(); mr = pd.Series(cr[a_i:], index=dates[a_i:]).resample("ME").last().pct_change().dropna()
                P_, Q_ = wst(cp, d0, "2100-01-01"), wst(cr, d0, "2100-01-01")
                CHK[name] = {"real": lab, "source": src, "from": d0, "proxy": P_, "real_series": Q_, "gap_per_year": round(P_["per_year"] - Q_["per_year"], 1),
                             "monthly_correlation": round(float(mp.corr(mr)), 2), "trusted": bool(abs(P_["per_year"] - Q_["per_year"]) <= limit)}
                print("CHECK", name, json.dumps(CHK[name])[:240], flush=True)
            cmp("momentum proxy vs official index", A["mom"], "idx_mom30_tri", 4); cmp("momentum proxy vs real fund NAV", A["mom"], "mf_mom30", 6)
            cmp("low-vol proxy vs official index", A["low"], "idx_lowvol30_tri", 4); cmp("low-vol proxy vs real fund NAV", A["low"], "mf_lowvol30", 6)
            cmp("Nifty ETF model vs official Nifty 50 TRI", A["nifty"], "idx_nifty50_tri", 1.5); cmp("Nifty ETF model vs NIFTYBEES", A["nifty"], "etf_niftybees", 1.5)
            for kk in sorted(REAL):
                if kk.startswith(("etf_", "mf_")): r, first, lab, src = REAL[kk]; a_i = max(first + 5, START); CHK["real only: " + lab] = {"from": str(dates[a_i].date()), **wst(grow(np.nan_to_num(r), a_i), str(dates[a_i].date()), "2100-01-01")}
            # the real Nifty over each real fund's own years (is the factor fund ahead of plain Nifty in real life?)
            for kk in ("mf_mom30", "mf_lowvol30", "idx_mom30_tri", "idx_lowvol30_tri"):
                if kk in REAL:
                    r, first, lab, src = REAL[kk]; a_i = max(first + 5, START); d0 = str(dates[a_i].date())
                    CHK["real vs Nifty ETF, same years: " + lab] = {"from": d0, "real": wst(grow(np.nan_to_num(r), a_i), d0, "2100-01-01"), "nifty_etf": wst(grow(A["nifty"], a_i), d0, "2100-01-01"), "nifty_etf_with_filter": wst(path(STRATS["N1"][1], a_i)[0], d0, "2100-01-01")}
            # official long-run numbers (NSE Indices' 2026 momentum whitepaper, Exhibits 05/06: Nifty200 Momentum 30 TRI 19.19%/yr from 1 Apr 2005 to
            # 27 Feb 2026, worst fall -67.7% in Oct 2008). The proxy is compared before the fund fee, with the same dividend estimate.
            a_i = int(np.searchsorted(dates.values, np.datetime64("2005-04-01"))); z_i = int(np.searchsorted(dates.values, np.datetime64("2026-02-28")))
            pw = wst(grow(A["mom"] + FEE, a_i), "2005-04-01", "2026-02-27")
            CHK["momentum proxy vs official index (NSE whitepaper 2026)"] = {"official": {"per_year": 19.19, "worst_drop": -67.7, "from": "2005-04-01", "to": "2026-02-27"}, "proxy": pw,
                "gap_per_year": round(pw["per_year"] - 19.19, 1), "trusted": bool(abs(pw["per_year"] - 19.19) <= 4)}
            print("CHECK official momentum", json.dumps(CHK["momentum proxy vs official index (NSE whitepaper 2026)"]), flush=True)
            cmp("low-vol proxy vs real ETF (LOWVOLIETF)", A["low"], "etf_lowvolietf", 4)
            trust = {"M": CHK["momentum proxy vs official index (NSE whitepaper 2026)"]["trusted"], "L": CHK.get("low-vol proxy vs real ETF (LOWVOLIETF)", {}).get("trusted")}
            VERD = {}
            for key in ("M1", "M2", "L1", "L2", "G1"):
                fam = key[0]; real_key = key + "r"; ok = RES[key]["pass"]; why = []
                if fam in trust and trust[fam] is False: ok = False; why.append("proxy not trusted (off the official index)")
                if real_key in RES: ok = ok and RES[real_key]["pass"]; why.append(f"real index from {RES[real_key]['from'][:4]}: {'pass' if RES[real_key]['pass'] else 'fail'}")
                VERD[key] = {"pass": bool(ok), "notes": why}
            RES["S2_reference"] = {"label": "Strategy 2 (top 5 of 200 + daily exit), needs Rs 1 lakh+ (whole shares)", **wst(S2c, "1998-01-01", "2100-01-01"), "after_tax_every_year_rule": summ(S2c)["after_tax_rough_cagr"]}
            OUT.update({"note": "Small-amount India options (Dec 7 2026): momentum index fund, low-volatility index fund, Nifty/gold/cash switch vs the Nifty 50 ETF with and without the strict filter. "
                                "Proxies built from NSE data 1998-2026 and checked against the official indices and real fund NAVs. Rules fixed before running. Research only, not financial advice.",
                        "results": RES, "sensitivity": SEN, "real_data_check": CHK, "verdict": VERD,
                        "rules": "PASS vs Nifty ETF + strict filter (same years): P1 per year >= +2 and worst >= -50%; P2 ahead in both halves; P3 ahead in >= 60% of 3-year stretches; P4 after tax (tax only when selling) ahead. Proxy NOT TRUSTED if > 4 pts/yr off the official index; where the official index exists its version must pass too."})
            os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_small.json" if not DRY else "/tmp/india_small_dry.json", "w"), indent=1, default=float); print("VERDICT", json.dumps(VERD), flush=True); return
        if MODE == "s2exit":
            # Dec 6 2026: what to do AFTER the daily exit, to catch more of the rebounds (Sai's idea). Base = strategy 2 (top 5 of the 200
            # most-traded, strict filter, daily exit, gold/liquid when out, back in only at the monthly check). Variants fixed BEFORE running:
            #  P1 after a daily exit, hold the Nifty 50 ETF until the next monthly check (gold/liquid if that check is off)
            #  P2 same with an Alpha 50 ETF (proxy: top 50 of the 300 most-traded by 1-year alpha vs the Nifty, quarterly, 0.30%/yr fee
            #     + its own trading costs; the real Kotak Nifty Alpha 50 ETF, ALPHA.NS, swapped in from 2022 as a check)
            #  P3 whenever out of stocks, hold the Nifty 50 ETF while the Nifty is above its 100-day average, else gold/liquid
            #  P4 same with the Alpha 50 ETF
            #  R1 buy the stocks back the day the filter turns back on (instead of waiting for the monthly check)
            #  R2 buy back once the filter has been on 5 days in a row
            #  C1 R2 + P3
            # ETF switches cost 0.15% (Nifty) / 0.30% (Alpha 50) each way.
            # A variant is a CANDIDATE only if ALL hold vs the current version: A1 per year (4 accounts, 1998-2026) >= +1.5 pts; A2 typical worst
            # fall no more than 2 pts deeper; A3 better per year in BOTH 1998-2008 and 2009-2026; A4 18 start days: mean per year >= +1 pt and median
            # worst fall no more than 2 pts deeper; A5 double costs: per year >= the current version's at double costs; A6 beats the Nifty ETF+filter
            # in >= 5 pts more of the 3-year stretches (starting every quarter, 1998-2023). Several pass -> the pick = highest per year, which then
            # gets the full s2check battery before anything changes.
            S2 = {**S_, "dexit": True, "N": 5, "uni": 200}; D4 = (1, 6, 11, 16) if not DRY else (1, 6); ALL18 = list(range(1, 19)) if not DRY else [1, 6]
            etf = np.r_[np.ones(START), etf_path(START, D, (1, 6, 11, 16))]; avg = lambda cs: sum(cs) / len(cs); RES = {}
            def st(cs, a="1998-01-01", b="2100-01-01"):
                o = [wst(c, a, b) for c in cs]
                return {"per_year": round(float(np.mean([x["per_year"] for x in o])), 1), "worst_typical": round(float(np.median([x["worst_drop"] for x in o])), 1), "worst_worst": round(float(np.min([x["worst_drop"] for x in o])), 1)}
            ap, _ = sleeve(1, 1, {"N": 50, "uni": 300, "score": "residual momentum (vs Nifty)", "every": 3, "filt": ("none", 0), "dexit": False})
            alr = np.r_[0.0, ap[1:] / ap[:-1] - 1] - 0.003 / 248; alr[:START + 1] = 0.0; ALR[0] = alr
            RES["alpha50_proxy_alone"] = wst(np.cumprod(1 + alr), "1998-01-01", "2100-01-01"); RES["nifty_hold"] = wst(np.cumprod(1 + nr + dv), "1998-01-01", "2100-01-01")
            alrh = None
            try:
                ys = yahoo_live("ALPHA.NS", "2021-12-01"); r_y = ys.pct_change().dropna(); r_y = r_y.where(r_y.abs() < 0.2, 0.0)
                pm = pd.Series(alr, index=dates).reindex(r_y.index).dropna(); r_y = r_y.reindex(pm.index)
                RES["real_alpha50_etf_check"] = {"symbol": "ALPHA.NS", "first_day": str(ys.index[0].date()), "days": int(len(r_y)),
                    "corr_with_proxy": round(float(np.corrcoef(r_y.values, pm.values)[0, 1]), 2) if len(pm) > 60 else None,
                    "per_year_real": round(100 * float((1 + r_y).prod() ** (248 / max(len(r_y), 1)) - 1), 1) if len(r_y) > 60 else None,
                    "per_year_proxy_same_days": round(100 * float((1 + pm).prod() ** (248 / max(len(pm), 1)) - 1), 1) if len(pm) > 60 else None}
                alrh = alr.copy(); pos_ = {d_: i for i, d_ in enumerate(dates)}
                for d_, v_ in r_y.items():
                    if d_ in pos_: alrh[pos_[d_]] = v_
            except Exception as e: RES["real_alpha50_etf_check"] = {"error": str(e)[:120]}
            print("S2X alpha", RES["alpha50_proxy_alone"], RES["real_alpha50_etf_check"], flush=True)
            wins = []
            for y in range(1998, 2024):
                for mth in (1, 4, 7, 10):
                    a_i = int(np.searchsorted(dates.values, np.datetime64(f"{y}-{mth:02d}-01"))); b_i = min(int(np.searchsorted(dates.values, np.datetime64(f"{y + 3}-{mth:02d}-01"))), D)
                    if b_i - a_i > 600 and a_i >= START: wins.append((a_i, b_i))
            def beat_share(cs):
                hits = [c[b_i - 1] / c[a_i] > etf[b_i - 1] / etf[a_i] for (a_i, b_i) in wins for c in cs]; return round(100 * float(np.mean(hits)), 1) if hits else float("nan")
            VAR = {"current (gold/liquid, back in at the monthly check)": S2,
                   "P1 Nifty ETF after a daily exit": {**S2, "park": "nifty_after_exit"},
                   "P2 Alpha 50 ETF after a daily exit": {**S2, "park": "alpha_after_exit"},
                   "P3 Nifty ETF when out, if the Nifty is above its 100-day": {**S2, "park": "nifty_if_up"},
                   "P4 Alpha 50 ETF when out, if the Nifty is above its 100-day": {**S2, "park": "alpha_if_up"},
                   "R1 buy back the day the filter turns on": {**S2, "reent": 1},
                   "R2 buy back after 5 days of filter on": {**S2, "reent": 5},
                   "C1 R2 + P3": {**S2, "reent": 5, "park": "nifty_if_up"}}
            for nm, cfg in VAR.items():
                DXC[0] = DXC[1] = 0; c18 = {k: sleeve(k, 1, cfg)[0] for k in ALL18}; ex_yr = DXC[0] / len(ALL18) / ((D - START) / 248); cs = [c18[k] for k in D4]
                o = st(cs); o18 = [wst(c18[k], "1998-01-01", "2100-01-01") for k in ALL18]
                CMUL[0] = 2.0; dc = st([sleeve(k, 1, cfg)[0] for k in D4]); CMUL[0] = 1.0; yr = yearly(avg(cs))
                RES[nm] = {**o, "1998-2008": st(cs, "1998-01-01", "2008-12-31")["per_year"], "2009-2026": st(cs, "2009-01-01", "2100-01-01")["per_year"],
                           "d18_mean": round(float(np.mean([x["per_year"] for x in o18])), 1), "d18_worst_median": float(np.median([x["worst_drop"] for x in o18])),
                           "double_costs_per_year": dc["per_year"], "beats_etf_3yr_pct": beat_share(cs), "daily_exits_per_year": round(ex_yr, 2),
                           "crash_2008": st(cs, "2008-01-01", "2009-03-31")["worst_typical"], "covid_2020": st(cs, "2020-01-15", "2020-04-30")["worst_typical"], "years": yr}
                print("S2X", nm, json.dumps({k: v for k, v in RES[nm].items() if k != "years"}), flush=True)
            RES["etf_filter"] = {**wst(etf, "1998-01-01", "2100-01-01"), "years": yearly(etf)}
            if alrh is not None:
                ALR[0] = alrh; rh = {}
                for nm in ("P2 Alpha 50 ETF after a daily exit", "P4 Alpha 50 ETF when out, if the Nifty is above its 100-day"):
                    rh[nm] = {"real_etf_from_2022": st([sleeve(k, 1, VAR[nm])[0] for k in D4], "2022-01-01", "2100-01-01"), "proxy_same_years": None}
                ALR[0] = alr
                for nm in rh: rh[nm]["proxy_same_years"] = st([sleeve(k, 1, VAR[nm])[0] for k in D4], "2022-01-01", "2100-01-01")
                rh["current, same years"] = st([sleeve(k, 1, S2)[0] for k in D4], "2022-01-01", "2100-01-01"); RES["alpha50_real_vs_proxy_2022_2026"] = rh
            b0 = RES["current (gold/liquid, back in at the monthly check)"]; V = {}
            for nm in VAR:
                if nm.startswith("current"): continue
                r = RES[nm]
                a = {"A1_per_year_plus_1_5": r["per_year"] >= b0["per_year"] + 1.5, "A2_worst_fall_within_2": r["worst_typical"] >= b0["worst_typical"] - 2,
                     "A3_both_halves_better": r["1998-2008"] > b0["1998-2008"] and r["2009-2026"] > b0["2009-2026"],
                     "A4_18_days": r["d18_mean"] >= b0["d18_mean"] + 1 and r["d18_worst_median"] >= b0["d18_worst_median"] - 2,
                     "A5_double_costs": r["double_costs_per_year"] >= b0["double_costs_per_year"], "A6_beats_etf_more_often": r["beats_etf_3yr_pct"] >= b0["beats_etf_3yr_pct"] + 5}
                a = {k: bool(v) for k, v in a.items()}; a["candidate"] = all(a.values()); V[nm] = a
            cands = [nm for nm, a in V.items() if a["candidate"]]; pick = max(cands, key=lambda nm: RES[nm]["per_year"]) if cands else None
            OUT["results"] = RES; OUT["checks"] = V; OUT["verdict"] = {"candidates": cands, "pick": pick or "none: keep the current version"}
            print("S2X VERDICT", OUT["verdict"], flush=True)
            OUT["rules"] = "Fixed before running: a variant is a candidate only if A1-A6 all hold vs the current version (see scripts/india_pit.py, mode s2exit); several -> highest per year, which then gets the full s2check battery."
            OUT["note"] = "What to hold after strategy 2's daily exit, and when to buy back (Dec 6 2026). NSE data 1998-2026; Alpha 50 = proxy, real ETF from 2022 as a check. Research only, not financial advice."
            os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_s2exit.json" if not DRY else "/tmp/india_s2exit_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
        if MODE == "alphaweekly":
            # Dec 8 2026 (Sai asked): Alpha 50 (paper bot 14: top 50 of the 300 most-traded by 1-year alpha vs the Nifty, equal weight, quarterly, no filter)
            # with the strict crash filter and the Monday-only exit. A0 = bot 14 today. A1 = + strict filter checked at the quarterly reshuffle.
            # A2 = A1 + Monday exit (out on a Monday when the filter is off; back in only at the next quarterly reshuffle). A3 = the same basket
            # re-picked MONTHLY + strict filter + Monday exit (so it can get back in within a month). A4 = old Nifty-only filter at the reshuffle (bot 14's twin).
            # Rules fixed BEFORE running, each of A1-A4 vs A0 (bot 14 today); ADOPT only if ALL hold:
            #  R1 1998-2026: (per year >= A0 + 1.0 and worst >= A0 - 2) OR (worst >= A0 + 4 and per year >= A0 - 1)
            #  R2 halves: per year >= A0 - 1 and worst >= A0 - 3; 2009-2026 per year >= A0 - 0.5;  R3 18 start days: mean >= A0 - 0.5
            #  R4 double costs: >= A0 (double costs) - 1;  R5 2016-2026 >= A0 - 1.5
            #  and a Monday-exit version (A2/A3) must also beat A1 (same filter, no Monday exit) by R1 to count as "the Monday exit helps".
            AL = {"uni": 300, "N": 50, "every": 3, "score": "1-year alpha vs Nifty", "weight": "equal", "buf": 1.0, "filt": ("none", 0)}
            D4 = (1, 6, 11, 16) if not DRY else (1, 6); ALL18 = list(range(1, 19)) if not DRY else [1, 6]
            V_ = {"A0 Alpha 50 today (no filter)": AL, "A1 + strict filter at the quarterly reshuffle": {**AL, "filt": ("nifty+ew", 100)},
                  "A2 + strict filter + Monday exit": {**AL, "filt": ("nifty+ew", 100), "dexit": "weekly"},
                  "A3 re-picked monthly + strict filter + Monday exit": {**AL, "filt": ("nifty+ew", 100), "dexit": "weekly", "every": 1},
                  "A4 + Nifty-only filter at the reshuffle (bot 14's twin)": {**AL, "filt": ("nifty", 100)}}
            def st(cs, a="1998-01-01", b="2100-01-01"):
                o = [wst(c, a, b) for c in cs]; return {"per_year": round(float(np.mean([x["per_year"] for x in o])), 1), "worst": round(float(np.median([x["worst_drop"] for x in o])), 1)}
            RES = {}
            for nm, cfg in V_.items():
                cs = [sleeve(k, 1, cfg)[0] for k in D4]
                o = {**st(cs), "1998-2008": st(cs, "1998-01-01", "2008-12-31"), "2009-2026": st(cs, "2009-01-01"), "2016-2026": st(cs, "2016-01-01")["per_year"], "years": yearly(sum(cs) / len(cs))}
                o["d18"] = round(float(np.mean([wst(sleeve(k, 1, cfg)[0], "1998-01-01", "2100-01-01")["per_year"] for k in ALL18])), 1)
                CMUL[0] = 2.0; o["double_costs"] = st([sleeve(k, 1, cfg)[0] for k in D4])["per_year"]; CMUL[0] = 1.0
                RES[nm] = o; print("AW", nm, json.dumps({k_: v_ for k_, v_ in o.items() if k_ != "years"}), flush=True)
            def R1(r, b): return bool((r["per_year"] >= b["per_year"] + 1.0 and r["worst"] >= b["worst"] - 2) or (r["worst"] >= b["worst"] + 4 and r["per_year"] >= b["per_year"] - 1))
            b = RES["A0 Alpha 50 today (no filter)"]; a1 = RES["A1 + strict filter at the quarterly reshuffle"]; VV = {}
            for nm, r in RES.items():
                if nm.startswith("A0"): continue
                v = {"R1_whole_period": R1(r, b), "R2_halves": bool(all(r[h]["per_year"] >= b[h]["per_year"] - 1 and r[h]["worst"] >= b[h]["worst"] - 3 for h in ("1998-2008", "2009-2026")) and r["2009-2026"]["per_year"] >= b["2009-2026"]["per_year"] - 0.5),
                     "R3_18_days": bool(r["d18"] >= b["d18"] - 0.5), "R4_double_costs": bool(r["double_costs"] >= b["double_costs"] - 1), "R5_since_2016": bool(r["2016-2026"] >= b["2016-2026"] - 1.5)}
                if "Monday" in nm: v["R6_beats_filter_without_Monday_exit"] = R1(r, a1)
                v["adopt"] = all(v.values()); VV[nm] = v; print("AW CHECK", nm, v, flush=True)
            OUT.update({"results": RES, "checks": VV, "verdict": {k_: ("ADOPT" if v_["adopt"] else "no") for k_, v_ in VV.items()},
                        "note": "Alpha 50 (bot 14) with the strict filter and the Monday exit (Dec 8 2026, corrected NSE data 1998-2026). Research only, not financial advice.",
                        "rules": "vs A0 (bot 14 today), fixed before running: R1 +1 pt/yr without a deeper fall (or 4 pts smaller fall within 1 pt); R2 halves; R3 18 days; R4 double costs; R5 2016-2026; Monday versions must also beat A1 by R1."})
            os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_alphaweekly.json" if not DRY else "/tmp/india_alphaweekly_dry.json", "w"), indent=1, default=float); print("AW VERDICT", OUT["verdict"], flush=True); return
        if MODE == "timing":
            # Dec 7 2026: two timing ideas, on BOTH India baskets (corrected data). Sai asked to test them.
            #  (a) BUY BACK the day the strict filter turns back on (reent=1), instead of waiting for the next monthly reshuffle;
            #  (b) MONDAY-ONLY EXIT: between reshuffles, check the filter only on Mondays (sell all if off) instead of daily / never.
            # Bases: 20-stock basket (no daily exit, 4 parts) and strategy 2 (top 5 of 200 + daily exit, one account, days 1/6/11/16).
            # Rules fixed BEFORE running - a variant is ADOPTED over its base only if ALL hold:
            #  T1 1998-2026: (per year >= base + 1.0 and typical worst fall >= base - 2) OR (worst fall >= base + 4 and per year >= base - 1);
            #  T2 each half (1998-2008, 2009-2026): per year >= base - 1 and worst fall >= base - 3; AND 2009-2026 per year >= base - 0.5;
            #  T3 18 single start days: mean per year >= base - 0.5 and median worst fall >= base - 2;
            #  T4 double costs: per year >= base (double costs) - 1;
            #  T5 neighbours pass T1 too: Monday exit -> at least 3 of the 4 other weekdays; buy-back -> buy back after 2 and after 3 days;
            #  T6 2016-2026: per year >= base - 1.5.
            S2 = {**S_, "dexit": True, "N": 5, "uni": 200}; D4 = (1, 6, 11, 16) if not DRY else (1, 6); ALL18 = list(range(1, 19)) if not DRY else [1, 6]
            def st(cs, a="1998-01-01", b="2100-01-01"):
                o = [wst(c, a, b) for c in cs]
                return {"per_year": round(float(np.mean([x["per_year"] for x in o])), 1), "worst": round(float(np.median([x["worst_drop"] for x in o])), 1)}
            def curves(cfg, kind): return [ev(cfg)[1]] if kind == "20" else [sleeve(k, 1, cfg)[0] for k in D4]
            def core(cfg, kind):
                cs = curves(cfg, kind); o = st(cs)
                return {**o, "1998-2008": st(cs, "1998-01-01", "2008-12-31"), "2009-2026": st(cs, "2009-01-01", "2100-01-01"), "2016-2026": st(cs, "2016-01-01", "2100-01-01")["per_year"], "years": yearly(sum(cs) / len(cs))}
            def full(cfg, kind):
                DXC[0] = DXC[1] = 0; o = core(cfg, kind); o["exits_per_year"] = round(DXC[0] / (4 if kind == "20" else len(D4)) / ((D - START) / 248), 2)
                one = [wst(sleeve(k, 1, cfg)[0], "1998-01-01", "2100-01-01") for k in ALL18]
                o["d18_mean"] = round(float(np.mean([x["per_year"] for x in one])), 1); o["d18_worst_median"] = round(float(np.median([x["worst_drop"] for x in one])), 1)
                CMUL[0] = 2.0; o["double_costs_per_year"] = st(curves(cfg, kind))["per_year"]; CMUL[0] = 1.0
                return o
            def t1(r, b): return bool((r["per_year"] >= b["per_year"] + 1.0 and r["worst"] >= b["worst"] - 2) or (r["worst"] >= b["worst"] + 4 and r["per_year"] >= b["per_year"] - 1))
            BASES = {"20": ("20-stock basket (no daily exit, 4 parts)", S_), "5": ("top 5 of 200 + daily exit (strategy 2)", S2)}
            VAR = {"20": {"20: Monday-only exit": ({**S_, "dexit": "weekly"}, "wday"), "20: buy back the day the filter turns on": ({**S_, "reent": 1}, "reent"),
                          "20: Monday-only exit + buy back the day it turns on": ({**S_, "dexit": "weekly", "reent": 1}, "both")},
                   "5": {"5: buy back the day the filter turns on": ({**S2, "reent": 1}, "reent"), "5: Monday-only exit instead of daily": ({**S2, "dexit": "weekly"}, "wday"),
                         "5: Monday-only exit + buy back the day it turns on": ({**S2, "dexit": "weekly", "reent": 1}, "both")}}
            RES, V = {}, {}
            for kind, (bl, bcfg) in BASES.items():
                b = full(bcfg, kind); RES[bl] = b; print("TIM base", bl, json.dumps({k: v for k, v in b.items() if k != "years"}), flush=True)
                for nm, (cfg, fam) in VAR[kind].items():
                    r = full(cfg, kind); RES[nm] = r; print("TIM", nm, json.dumps({k: v for k, v in r.items() if k != "years"}), flush=True)
                    nb = {}
                    if fam in ("wday", "both"):
                        for wd, wn in ((1, "Tue"), (2, "Wed"), (3, "Thu"), (4, "Fri")): nb[f"exit on {wn}"] = core({**cfg, "dexit": ("wday", wd)}, kind)
                    if fam in ("reent", "both"):
                        for rd in (2, 3): nb[f"buy back after {rd} days"] = core({**cfg, "reent": rd}, kind)
                    for k_ in nb: nb[k_].pop("years", None)
                    r["neighbours"] = nb
                    wd_ok = sum(t1(nb[k_], b) for k_ in nb if k_.startswith("exit on")); rd_ok = all(t1(nb[k_], b) for k_ in nb if k_.startswith("buy back"))
                    v = {"T1_whole_period": t1(r, b),
                         "T2_halves": bool(all(r[h]["per_year"] >= b[h]["per_year"] - 1 and r[h]["worst"] >= b[h]["worst"] - 3 for h in ("1998-2008", "2009-2026")) and r["2009-2026"]["per_year"] >= b["2009-2026"]["per_year"] - 0.5),
                         "T3_18_days": bool(r["d18_mean"] >= b["d18_mean"] - 0.5 and r["d18_worst_median"] >= b["d18_worst_median"] - 2),
                         "T4_double_costs": bool(r["double_costs_per_year"] >= b["double_costs_per_year"] - 1),
                         "T5_neighbours": bool((fam not in ("wday", "both") or wd_ok >= 3) and (fam not in ("reent", "both") or rd_ok)),
                         "T6_since_2016": bool(r["2016-2026"] >= b["2016-2026"] - 1.5)}
                    v["adopt"] = all(v.values()); V[nm] = v; print("TIM CHECK", nm, v, flush=True)
            OUT["results"] = RES; OUT["checks"] = V; OUT["verdict"] = {nm: ("ADOPT" if v["adopt"] else "keep the current rule") for nm, v in V.items()}
            OUT["rules"] = "Fixed before running (vs the same basket's current rule): T1 whole period +1 pt/yr without a worse fall (or 4 pts smaller fall within 1 pt/yr); T2 both halves within 1 pt and 3 pts, 2009-2026 within 0.5; T3 18 start days within 0.5 / 2; T4 double costs within 1; T5 neighbours (other weekdays 3 of 4; buy back after 2 and 3 days) pass T1; T6 2016-2026 within 1.5. All must hold."
            OUT["note"] = "Buy back the day the crash filter turns on, and a Monday-only exit, on both India baskets (Dec 7 2026, corrected NSE data 1998-2026). Research only, not financial advice."
            os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_timing.json" if not DRY else "/tmp/india_timing_dry.json", "w"), indent=1, default=float); print("TIM VERDICT", OUT["verdict"], flush=True); return
        if MODE in ("taxtiming", "taxsmart", "taxdiag", "lowattn", "liqonly", "realpark", "pbo", "copygap", "monitor", "fundmatch", "filtvar", "rebalcal", "malen"):
            # Dec 7 2026: what Indian TAX does to the Monday-only exit, and how many exits were false alarms (Sai asked).
            # Lot-level simulator, same picks as the backtest (fractional shares), 1998-2026, one account per start day (1/6/11/16), averaged:
            #  * tax year April-March; short-term (<12 months = 248 trading days) 20.8%, long-term 13% above Rs 1.25 lakh a year (4% cess included);
            #    short-term losses offset both, long-term losses only long-term, carried forward; gold/liquid gains 31.2% (30% slab) when sold;
            #  * TODAY's tax rules over the whole history; account size and the Rs 1.25 lakh in today's rupees, scaled back by the Nifty level;
            #  * at the end everything is sold and the tax paid, so tax put off is not counted as a free gain;
            #  * 20-stock basket: trimmed/topped back to equal weight each month (as paper bot 13); top 5: not (as bot 20, whole shares);
            #  * the tax bill is paid from the account in April (cash can dip below zero until the next sale).
            # FALSE ALARM = a mid-month exit after which the stocks it sold, held to the next monthly check, would have beaten the gold/liquid it went into.
            STR, LTR, PKR, EX = 0.208, 0.13, 0.312, 125000.0
            PKX = {"g": PKR, "o": PKR, "gm": None, "load": 0.0, "load_days": 21}   # Dec 9: park tax gold / other, gold-day mask, exit load on short non-gold parks
            D4 = (1, 6, 11, 16) if not DRY else (1, 6)
            def tsim(k, cfg, capR, tax=True, reset=False, ltw=0, loose=None):   # Dec 8: ltw/loose = tax-smart wait (taxsmart mode)
                c_ = {**BASE, **cfg}; P = plan(k, 1, 1); sc = SCV[c_["score"]]; Mk = MEM[c_["uni"]]; N = c_["N"]; hr = HID[c_["hide"]]
                ok = Mk & ~glitch & np.isfinite(sc); a_i, b_i = START, D; cap = capR * NLEV[a_i] / NLEV[-1]
                lots = {}; S = {"cash": float(cap), "park": float(cap), "st": 0.0, "lt": 0.0, "pk": 0.0, "cs": 0.0, "cl": 0.0, "tax": 0.0, "pg": 0.0, "pkg": 0.0, "out0": a_i, "outg": False}
                inside = False; curve = np.empty(b_i - a_i); evs = []; oev = None; nex = 0
                def val(j): return sum(l[0] for l in lots[j])
                def realise(j, t, frac=1.0):
                    cs = tiered(tvr[t, j]); got = 0.0
                    for l in lots[j]:
                        v, c = l[0] * frac, l[1] * frac; pr = v * (1 - cs); S["lt" if t - l[2] >= 248 else "st"] += pr - c; l[0] -= v; l[1] -= c; got += pr
                        if v > 0: S.setdefault("sales", []).append((t - l[2], pr - c, pr))   # Dec 8: holding time of every sale (taxdiag)
                    if frac >= 1 - 1e-12: lots.pop(j)
                    S["cash"] += got; return got
                def buy(j, t, v):
                    cs = tiered(tvr[t, j]); S["cash"] -= v * (1 + cs); lots.setdefault(j, []).append([v, v * (1 + cs), t])
                def settle(t):
                    if not tax: S["st"] = S["lt"] = S["pk"] = S["pkg"] = 0.0; return
                    s, l = S["st"] + S["cs"], S["lt"] + S["cl"]
                    if s < 0 and l > 0: m = min(-s, l); s += m; l -= m
                    S["cs"], S["cl"] = min(s, 0.0), min(l, 0.0)
                    tx = STR * max(s, 0.0) + LTR * max(0.0, l - EX * NLEV[t] / NLEV[-1]) + PKX["g"] * max(S["pkg"], 0.0) + PKX["o"] * max(S["pk"] - S["pkg"], 0.0)
                    S["cash"] -= tx; S["tax"] += tx; S["st"] = S["lt"] = S["pk"] = S["pkg"] = 0.0
                for t in range(a_i, b_i):
                    if t > a_i and dates[t].month == 4 and dates[t - 1].month == 3: settle(t)
                    if not inside and PKX["gm"] is not None and PKX["gm"][t]: S["pg"] += S["cash"] * hr[t]
                    S["cash"] *= 1 + (liq[t] if inside else hr[t])
                    for j, L in lots.items():
                        for l in L: l[0] *= 1 + Rt[t, j]
                    if oev is not None:
                        oev["park"] *= 1 + hr[t]; oev["hyp"] = {j: v * (1 + Rt[t, j]) for j, v in oev["hyp"].items()}
                    for j in [j for j in lots if not traded[t, j]]:
                        g = realise(j, t)
                        if not inside: S["park"] += g
                    dx = c_["dexit"]
                    if dx and inside and lots and t not in P and (dx is True or (dx == "weekly" and dates[t].weekday() == 0)) and not fstate(c_["filt"], t):
                        sold = {j: val(j) for j in lots if not lockdn[t, j]}
                        for j in sold: realise(j, t)
                        inside = False; S["park"] = S["cash"]; S["pg"] = 0.0; S["out0"] = t; S["outg"] = bool(PKX["gm"] is not None and PKX["gm"][t]); nex += 1; oev = {"t": t, "sold": sum(sold.values()), "hyp": dict(sold), "park": sum(sold.values())}
                    elif not inside and lots and t not in P:
                        for j in [j for j in lots if not lockdn[t, j]]: S["park"] += realise(j, t)
                    if t in P:
                        if oev is not None:
                            hv = sum(oev["hyp"].values()); evs.append({"day": str(dates[oev["t"]].date()), "stay_minus_exit_pct": round(100 * (hv - oev["park"]) / oev["sold"], 2)}); oev = None
                        s_ = P[t]; was = inside; inside = fstate(c_["filt"], s_ + 1 if t > s_ else s_); new = []
                        if inside:
                            okk = ok[s_] & traded[t]; cand = np.where(okk)[0]; order = tilt_order(cand[np.argsort(-sc[s_, cand])], s_, c_, N, Mk[s_]); rank = {j: r for r, j in enumerate(order)}
                            kept = [j for j in lots if rank.get(j, 1e9) < c_["buf"] * N][:N]; wait = []
                            if ltw:   # tax-smart: keep a still-decent winner whose oldest lot turns long-term within ltw trading days
                                for j in lots:
                                    if j in kept or rank.get(j, 1e9) >= (loose or 2 * c_["buf"] * N): continue
                                    if 248 - ltw <= t - min(l[2] for l in lots[j]) < 248 and sum(l[0] - l[1] for l in lots[j]) > 0: wait.append(j)
                                S["waits"] = S.get("waits", 0) + len(wait)
                            fresh = [j for j in order if j not in kept and j not in wait and not lockup[t, j]]
                            new = kept + wait + fresh[: max(0, N - len(kept) - len(wait))]
                        for j in [j for j in lots if j not in new and not lockdn[t, j]]:
                            g = realise(j, t)
                            if not was: S["park"] += g
                        if inside and not was:
                            if PKX["load"] and t - S["out0"] < PKX["load_days"] and not S["outg"]: S["cash"] -= PKX["load"] * max(S["park"], 0.0)   # Dec 9: exit load on a short non-gold park
                            S["pk"] += S["cash"] - S["park"]; S["pkg"] += S["pg"]; S["pg"] = 0.0
                        if not inside and was: S["park"] = S["cash"]; S["pg"] = 0.0; S["out0"] = t; S["outg"] = bool(PKX["gm"] is not None and PKX["gm"][t])
                        if inside:
                            tv_ = (S["cash"] + sum(val(j) for j in lots)) / max(N, len(new))
                            if reset:
                                for j in [j for j in lots if val(j) > tv_ * 1.0001]: realise(j, t, (val(j) - tv_) / val(j))
                                for j in [j for j in lots if val(j) < tv_ * 0.9999]:
                                    add = min(tv_ - val(j), S["cash"] / (1 + tiered(tvr[t, j])))
                                    if add > 0: buy(j, t, add)
                            for j in new:
                                if j in lots: continue
                                v = min(tv_, S["cash"] / (1 + tiered(tvr[t, j])))
                                if v > 0: buy(j, t, v)
                    curve[t - a_i] = S["cash"] + sum(val(j) for j in lots)
                t = b_i - 1
                for j in list(lots): g = realise(j, t)
                if not inside: S["pk"] += S["cash"] - S["park"]; S["pkg"] += S["pg"]
                settle(t); curve[-1] = S["cash"]; yrs = (b_i - a_i) / 248
                return {"per_year": 100 * ((S["cash"] / cap) ** (1 / yrs) - 1), "worst": 100 * float((curve / np.maximum.accumulate(curve) - 1).min()),
                        "tax_share_pct": 100 * S["tax"] / max(S["cash"] + S["tax"], 1e-9), "exits": nex / yrs, "events": evs,
                        "curve": np.concatenate([np.full(a_i, curve[0]), curve]) / curve[0], "waits": S.get("waits", 0) / yrs, "sales": S.get("sales", [])}
            if MODE == "taxdiag":
                # Dec 8: why did tax-smart selling never trigger? How long are positions held when sold, and where do the gains come from?
                B = {"20 stocks + Monday exit (bot 13), Rs 10 lakh": ({**S_, "dexit": "weekly"}, 1000000, True), "top 5 + Monday exit (bot 20), Rs 2 lakh": ({**S_, "dexit": "weekly", "N": 5, "uni": 200}, 200000, False),
                     "20 stocks, old rule (no mid-month exit)": ({**S_}, 1000000, True)}
                BK = [(0, 63, "under 3 months"), (63, 126, "3-6 months"), (126, 189, "6-9 months"), (189, 227, "9-11 months"), (227, 248, "11-12 months"), (248, 10 ** 6, "over 12 months")]
                RES = {}
                for nm, (cfg, capR, rs) in B.items():
                    sales = [x for k in D4 for x in tsim(k, cfg, capR, reset=rs)["sales"]]
                    g_tot = sum(g for a, g, p in sales if g > 0) or 1.0; p_tot = sum(p for a, g, p in sales) or 1.0
                    RES[nm] = {lab: {"share_of_money_sold_pct": round(100 * sum(p for a, g, p in sales if lo <= a < hi) / p_tot, 1),
                                     "share_of_gains_pct": round(100 * sum(g for a, g, p in sales if lo <= a < hi and g > 0) / g_tot, 1),
                                     "sales_in_profit_pct": round(100 * float(np.mean([g > 0 for a, g, p in sales if lo <= a < hi])) if any(lo <= a < hi for a, g, p in sales) else 0.0, 1)} for lo, hi, lab in BK}
                    RES[nm]["median_days_held"] = int(np.median([a for a, g, p in sales])); print("TD", nm, json.dumps(RES[nm]), flush=True)
                OUT.update({"results": RES, "note": "Holding time of every sale (lot by lot, 4 accounts, 1998-2026): share of money sold and of gains by holding time. Explains the tax-smart test. Research only."})
                os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_taxdiag.json" if not DRY else "/tmp/india_taxdiag_dry.json", "w"), indent=1, default=float); return
            if MODE == "taxsmart":
                # Dec 8 2026 (Sai asked): TAX-SMART SELLING. At a reshuffle, a stock that would be sold is KEPT a little longer if
                #  (a) its oldest purchase turns long-term (12 months = 248 trading days) within the next W trading days,
                #  (b) it is in profit, and (c) it still ranks inside a looser cut (2x the keep rank: top 60 for 20 stocks, top 15 for top 5).
                #  It is then sold at a later reshuffle as normal (taxed at 13% instead of 20.8%). Monday exits still sell everything.
                #  Bases are TODAY's rules: 20 stocks + Monday exit (Rs 10 lakh, monthly trim to equal weight) and top 5 + Monday exit (Rs 2 lakh, whole-share style).
                # Rules fixed BEFORE running (main version: W = 21 days, 2x cut); ADOPT only if ALL hold:
                #  X1 after tax >= base + 0.3 pt/yr; X2 before tax >= base - 0.5; X3 after-tax worst fall >= base - 2;
                #  X4 after tax in each half (1998-2008, 2009-2026) >= base - 0.2; X5 the neighbours (W = 42, and a 1.5x cut) are each >= base + 0.1 after tax.
                B = {"20 stocks + Monday exit (bot 13), Rs 10 lakh": ({**S_, "dexit": "weekly"}, 1000000, True, 60),
                     "top 5 + Monday exit (bot 20), Rs 2 lakh": ({**S_, "dexit": "weekly", "N": 5, "uni": 200}, 200000, False, 15)}
                def summ_(pre, aft):
                    c = sum(x["curve"] for x in aft) / len(aft)
                    return {"before_tax": round(float(np.mean([x["per_year"] for x in pre])), 1), "after_tax": round(float(np.mean([x["per_year"] for x in aft])), 1),
                            "after_tax_worst": round(float(np.median([x["worst"] for x in aft])), 1), "tax_share_pct": round(float(np.mean([x["tax_share_pct"] for x in aft])), 1),
                            "halves_after_tax": {"1998-2008": wst(c, "1998-01-01", "2008-12-31")["per_year"], "2009-2026": wst(c, "2009-01-01", "2100-01-01")["per_year"]},
                            "waits_per_year": round(float(np.mean([x.get("waits", 0) for x in aft])), 2)}
                RES, V = {}, {}
                for nm, (cfg, capR, rs, lr) in B.items():
                    bo = summ_([tsim(k, cfg, capR, tax=False, reset=rs) for k in D4], [tsim(k, cfg, capR, reset=rs) for k in D4]); RES[nm] = {"base (today's rules)": bo}
                    print("TS", nm, "base", json.dumps(bo), flush=True)
                    for w, lrr in ((21, lr), (42, lr), (21, int(lr * 0.75))):
                        o = summ_([tsim(k, cfg, capR, tax=False, reset=rs, ltw=w, loose=lrr) for k in D4], [tsim(k, cfg, capR, reset=rs, ltw=w, loose=lrr) for k in D4])
                        RES[nm][f"wait up to {w} days, rank < {lrr}"] = o; print("TS", nm, w, lrr, json.dumps(o), flush=True)
                    main = RES[nm][f"wait up to 21 days, rank < {lr}"]; nb = [v_ for k_, v_ in RES[nm].items() if k_.startswith("wait") and v_ is not main]
                    v = {"X1_after_tax_gain": bool(main["after_tax"] >= bo["after_tax"] + 0.3), "X2_before_tax": bool(main["before_tax"] >= bo["before_tax"] - 0.5),
                         "X3_worst_fall": bool(main["after_tax_worst"] >= bo["after_tax_worst"] - 2),
                         "X4_halves": bool(all(main["halves_after_tax"][h] >= bo["halves_after_tax"][h] - 0.2 for h in ("1998-2008", "2009-2026"))),
                         "X5_neighbours": bool(all(x["after_tax"] >= bo["after_tax"] + 0.1 for x in nb))}
                    v["adopt"] = all(v.values()); V[nm] = v; print("TS CHECK", nm, v, flush=True)
                OUT.update({"results": RES, "checks": V, "verdict": {k_: ("ADOPT" if v_["adopt"] else "no") for k_, v_ in V.items()},
                            "note": "Tax-smart selling: hold a still-decent winner until it turns long-term (Dec 8 2026; lot-by-lot Indian tax, today's rules, corrected NSE data 1998-2026). Research only, not tax or financial advice.",
                            "rules": "Main version: wait up to 21 trading days, rank inside 2x the keep rank, in profit. X1 after tax +0.3 pt/yr; X2 before tax within 0.5; X3 after-tax worst within 2; X4 each half within 0.2 after tax; X5 neighbours (42 days; 1.5x cut) each +0.1 after tax. All must hold."})
                os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_taxsmart.json" if not DRY else "/tmp/india_taxsmart_dry.json", "w"), indent=1, default=float); print("TS VERDICT", OUT["verdict"], flush=True); return
            if MODE == "lowattn":
                # Dec 8 2026 (Sai asked): LESS-TRADED momentum stocks. Evidence: freefincal / BacktestIndia (Dec 2006 - Jun 2025, after costs and tax):
                #  the top 30 momentum stocks split by turnover (traded value / market cap): low half 19.4%/yr vs high half 8.5%/yr.
                #  Our data has traded value but no market cap, so two price-and-volume stand-ins are tested inside TODAY's rules
                #  (strict filter + Monday exit; gold-if-trending / liquid when out):
                #   L1 LESS-TRADED HALF: rank by today's score, take the top 2N, buy the N with the LOWEST 6-month median traded value (Rs).
                #   L2 SKIP ATTENTION SPIKES: leave out the 20% of the universe whose last-month average traded value jumped most vs its own 1-year average.
                #  Baskets: bot 13 (20 of the 500 most-traded, 4-part split) and bot 20 (top 5 of 200, one account per start day 1/6/11/16).
                # Rules fixed BEFORE running; ADOPT only if ALL hold (vs today's rules, same basket):
                #  Q1 1998-2026 per year >= base + 1.0 and typical worst fall >= base - 2
                #  Q2 each half (1998-2008, 2009-2026): per year >= base + 0.5 and worst fall >= base - 3
                #  Q3 after tax (lot by lot; Rs 10 lakh for 20 stocks, Rs 2 lakh for top 5) >= base + 0.5
                #  Q4 beats at least 90% of 40 random versions of the same kind (L1: a fixed random N of the top 2N; L2: a random 20% left out)
                #  Q5 18 single start days: mean per year >= base + 0.5        Q6 double costs: per year >= base (double costs)
                #  Q7 neighbours (L1: top 1.5N and top 3N; L2: 10% and 30% left out) each per year >= base + 0.5
                #  Q8 2016-2026 per year >= base                               Q9 real rupees, whole shares, Rs 18 a sale (3-year windows): median >= base - 0.5
                ATT[0] = (V.rolling(21, min_periods=15).mean() / V.rolling(252, min_periods=200).mean()).values.astype(np.float32)
                ALL18 = list(range(1, 19)) if not DRY else [1, 6]; NPL = 40 if not DRY else 3
                def st(cs, a="1998-01-01", b="2100-01-01"):
                    o = [wst(c, a, b) for c in cs]
                    return {"per_year": round(float(np.mean([x["per_year"] for x in o])), 1), "worst": round(float(np.median([x["worst_drop"] for x in o])), 1)}
                def curves(cfg, kind): return [ev(cfg)[1]] if kind == "20" else [sleeve(k, 1, cfg)[0] for k in D4]
                def core(cfg, kind):
                    cs = curves(cfg, kind); o = st(cs); ac = sum(cs) / len(cs)
                    o.update({"1998-2008": st(cs, "1998-01-01", "2008-12-31"), "2009-2026": st(cs, "2009-01-01"), "2016-2026": st(cs, "2016-01-01")["per_year"],
                              "fall_sep2024_to_jun2025": wst(ac, "2024-09-01", "2025-06-30")["worst_drop"], "years": yearly(ac)})
                    return o
                wins = []
                for y in range(1998, 2024):
                    for mth in (1, 4, 7, 10):
                        a_i = int(np.searchsorted(dates.values, np.datetime64(f"{y}-{mth:02d}-01"))); b_i = min(int(np.searchsorted(dates.values, np.datetime64(f"{y + 3}-{mth:02d}-01"))), D)
                        if b_i - a_i > 600 and a_i >= START: wins.append((a_i, b_i))
                if DRY: wins = wins[-3:]
                def rupees(cfg, capR):
                    rl = []
                    for a_i, b_i in wins:
                        cap = capR * NLEV[a_i] / NLEV[-1]; yrs = (b_i - a_i) / 248
                        for k in D4: rl.append(pyr(cash_sleeve(k, cfg, a_i, b_i, cap, True)[0], yrs))
                    return {"windows": len(rl), "median_3yr_per_year": round(float(np.median(rl)), 1), "p10_3yr_per_year": round(float(np.percentile(rl, 10)), 1)}
                def pick_rank(cfg):   # how traded the picks are: median traded-value rank (1 = most traded) of the holdings, over all reshuffles of one account
                    REC[0] = []; sleeve(1, 1, cfg); recs = REC[0]; REC[0] = None
                    rk = [float(np.nanmedian(tvr[t, list(h)])) for t, h in recs if h]
                    return round(float(np.median(rk)), 0) if rk else None
                def full(cfg, kind, capR, rs):
                    o = core(cfg, kind)
                    o["d18"] = round(float(np.mean([wst(sleeve(k, 1, cfg)[0], "1998-01-01", "2100-01-01")["per_year"] for k in ALL18])), 1)
                    CMUL[0] = 2.0; o["double_costs"] = st(curves(cfg, kind))["per_year"]; CMUL[0] = 1.0
                    o["after_tax"] = round(float(np.mean([tsim(k, cfg, capR, reset=rs)["per_year"] for k in D4])), 1)
                    o["rupees"] = rupees(cfg, capR); o["picks_traded_value_rank_median"] = pick_rank(cfg)
                    return o
                BASES = {"20": ("20 stocks + Monday exit (bot 13)", {**S_, "dexit": "weekly"}, 1000000, True),
                         "5": ("top 5 + Monday exit (bot 20)", {**S_, "dexit": "weekly", "N": 5, "uni": 200}, 200000, False)}
                FAM = {"L1 less-traded half (lowest 6-month traded value of the top 2N)": (("lowtv", 2.0), [("lowtv", 1.5), ("lowtv", 3.0)], lambda i: ("rand", 2.0, 7000 + i)),
                       "L2 skip attention spikes (leave out the top 20% last-month jump)": (("calm", 0.2), [("calm", 0.1), ("calm", 0.3)], lambda i: ("randdrop", 0.2, 9000 + i))}
                RES, VV = {}, {}
                for kind, (bl, bcfg, capR, rs) in BASES.items():
                    b = full(bcfg, kind, capR, rs); RES[bl] = {"base (today's rules)": b}
                    print("LA base", bl, json.dumps({k_: v_ for k_, v_ in b.items() if k_ != "years"}, default=float), flush=True)
                    for fn, (tl, nbs, mk) in FAM.items():
                        r = full({**bcfg, "tilt": tl}, kind, capR, rs)
                        r["neighbours"] = {str(x): st(curves({**bcfg, "tilt": x}, kind)) for x in nbs}
                        pl = [st(curves({**bcfg, "tilt": mk(i)}, kind))["per_year"] for i in range(NPL)]
                        r["placebo"] = {"n": len(pl), "median": round(float(np.median(pl)), 1), "p90": round(float(np.percentile(pl, 90)), 1), "beats_pct": round(100 * float(np.mean(np.array(pl) < r["per_year"])), 1)}
                        RES[bl][fn] = r; print("LA", bl, fn, json.dumps({k_: v_ for k_, v_ in r.items() if k_ != "years"}, default=float), flush=True)
                        v = {"Q1_whole_period": bool(r["per_year"] >= b["per_year"] + 1.0 and r["worst"] >= b["worst"] - 2),
                             "Q2_both_halves": bool(all(r[h]["per_year"] >= b[h]["per_year"] + 0.5 and r[h]["worst"] >= b[h]["worst"] - 3 for h in ("1998-2008", "2009-2026"))),
                             "Q3_after_tax": bool(r["after_tax"] >= b["after_tax"] + 0.5), "Q4_beats_90pct_random": bool(r["placebo"]["beats_pct"] >= 90),
                             "Q5_18_days": bool(r["d18"] >= b["d18"] + 0.5), "Q6_double_costs": bool(r["double_costs"] >= b["double_costs"]),
                             "Q7_neighbours": bool(all(x["per_year"] >= b["per_year"] + 0.5 for x in r["neighbours"].values())),
                             "Q8_since_2016": bool(r["2016-2026"] >= b["2016-2026"]),
                             "Q9_real_rupees": bool(r["rupees"]["median_3yr_per_year"] >= b["rupees"]["median_3yr_per_year"] - 0.5)}
                        v["adopt"] = all(v.values()); VV[f"{bl}: {fn}"] = v; print("LA CHECK", bl, fn, v, flush=True)
                OUT.update({"results": RES, "checks": VV, "verdict": {k_: ("ADOPT" if v_["adopt"] else "no") for k_, v_ in VV.items()},
                            "note": "Less-traded momentum stocks inside today's India rules (Dec 8 2026; corrected NSE data 1998-2026; traded value used because market cap is not in the data). Research only, not financial advice.",
                            "rules": "vs today's rules, fixed before running: Q1 +1 pt/yr, worst within 2; Q2 both halves +0.5, worst within 3; Q3 after tax +0.5; Q4 beats 90% of 40 random versions; Q5 18 days +0.5; Q6 double costs not worse; Q7 neighbours +0.5; Q8 2016-2026 not worse; Q9 whole-share rupees within 0.5. All must hold."})
                os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_lowattn.json" if not DRY else "/tmp/india_lowattn_dry.json", "w"), indent=1, default=float); print("LA VERDICT", OUT["verdict"], flush=True); return
            if MODE == "liqonly":
                # Dec 8 2026 (Sai asked): FILTER HEALTH CHECK and PARKING WITHOUT GOLD. When the strict filter is off, every India pick parks in gold if gold
                #  is above its 100-day average, else a liquid fund (6%/yr here). Gold is now unusually expensive vs the Nifty, so: how much of each pick's
                #  return came from gold, and does it still work if it parks ONLY in a liquid fund?
                #  Picks (today's rules, Monday exit): bot 13 (20 stocks), bot 20 (top 5), N1 Nifty 50 ETF + filter, M2 momentum fund (index copy) + filter,
                #  and the real NIFTYBEES ETF (2009-) and real UTI Nifty200 Momentum 30 fund (2021-). Versions: no filter / gold-or-liquid (today) /
                #  liquid only / half gold, half liquid (shown, not picked).
                # Rules fixed BEFORE running:
                #  DEPENDS ON GOLD if, over 1998-2026 or 2009-2026, liquid-only keeps less than half of today's per-year edge over no filter
                #     (if today's edge is not positive: if liquid-only's worst fall is more than 3 points deeper than today's).
                #  SWITCH TO LIQUID ONLY if, in BOTH halves (1998-2008, 2009-2026), liquid-only per year >= today - 0.5 and worst fall >= today - 1,
                #     and for N1 / M2 the real ETF / fund passes the same test over its own years. Otherwise keep gold-or-liquid.
                #  Also counted: days each year when the Nifty 50 and the equal-weight top 500 disagree (one above its 100-day average, the other below),
                #  days the strict filter was off, how often gold was the parking choice, and gold vs Nifty price ratio today vs its history.
                FD = ("nifty+ew", 100); FEE, DIV = 0.0045 / 248, dv; TODAY_, LIQ_, HALF_ = "gold if trending, else liquid (today)", "liquid fund only", "half gold, half liquid"
                def st(cs, a="1998-01-01", b="2100-01-01"):
                    o = [wst(c, a, b) for c in cs]
                    return {"per_year": round(float(np.mean([x["per_year"] for x in o])), 1), "worst": round(float(np.median([x["worst_drop"] for x in o])), 1)}
                def curves(cfg, kind): return [ev(cfg)[1]] if kind == "20" else [sleeve(k, 1, cfg)[0] for k in D4]
                def core(cfg, kind):
                    cs = curves(cfg, kind); o = st(cs); ac = sum(cs) / len(cs)
                    o.update({"1998-2008": st(cs, "1998-01-01", "2008-12-31"), "2009-2026": st(cs, "2009-01-01"), "2016-2026": st(cs, "2016-01-01")["per_year"], "years": yearly(ac)})
                    return o
                RES = {}
                BOTS = {"20": ("20 stocks + Monday exit (bot 13)", {**S_, "dexit": "weekly"}, 1000000, True), "5": ("top 5 + Monday exit (bot 20)", {**S_, "dexit": "weekly", "N": 5, "uni": 200}, 200000, False)}
                for kind, (bl, bcfg, capR, rs) in BOTS.items():
                    o = {}
                    for lab, cfg in (("no filter", {**bcfg, "filt": ("none", 0), "dexit": False}), (TODAY_, bcfg), (LIQ_, {**bcfg, "hide": "liquid fund"}), (HALF_, {**bcfg, "hide": "half gold, half liquid"})):
                        o[lab] = {**core(cfg, kind), "after_tax": round(float(np.mean([tsim(k, cfg, capR, reset=rs)["per_year"] for k in D4])), 1)}
                        print("LQ", bl, lab, json.dumps({k_: v_ for k_, v_ in o[lab].items() if k_ != "years"}), flush=True)
                    RES[bl] = o
                # ---- small-money picks: monthly decision on 4 split days + Monday exit, 0.25% per switch, tax only when selling (as in the small tests)
                M1c = sum(sleeve(k, 1, {"uni": 200, "N": 30, "every": 6, "filt": ("none", 0), "weight": "equal", "buf": 1.0})[0] for k in D4) / len(D4)
                mom_r = np.zeros(D); mom_r[START:] = M1c[START:] / np.r_[M1c[START - 1] if START > 0 else 1.0, M1c[START:-1]] - 1 + DIV - FEE
                REAL = {}
                if not DRY and os.path.exists("data/india_small_real.json"):
                    for kk, s in json.load(open("data/india_small_real.json"))["series"].items():
                        if kk not in ("etf_niftybees", "mf_mom30"): continue
                        x = pd.Series(s["v"], index=pd.to_datetime(s["d"])); x = x[~x.index.duplicated()].sort_index()
                        xr = x.reindex(dates).ffill(); r = np.array(xr.pct_change().to_numpy(), dtype=np.float64, copy=True); first = int(np.searchsorted(dates.values, np.datetime64(x.index[0]))) + 1
                        r[:first] = np.nan; r = np.where(np.abs(r) < 0.25, r, 0.0); d = dates[min(first, D - 1)]
                        REAL[kk] = (np.nan_to_num(r), int(np.searchsorted(dates.values, np.datetime64(f"{d.year + (d.month == 12)}-{d.month % 12 + 1:02d}-01"))))
                RT_ = {"r": (0.208, 0.13), "o": (0.312, 0.312)}
                def spath(rr, orr, a_i, tax=False, filt=True, days=D4):
                    ch = lambda s_: "r" if (not filt or fstate(FD, s_ + 1)) else "o"; parts = []
                    for k in days:
                        P = plan(k, 1, 1); stt = ch(a_i - 1); eq = 1.0; seg = 1.0; segt = a_i; cur = np.ones(D)
                        for t in range(a_i, D):
                            eq *= 1 + np.nan_to_num(rr[t] if stt == "r" else orr[t]); new = None
                            if t in P and P[t] >= a_i - 1: new = ch(P[t])
                            elif filt and stt == "r" and dates[t].weekday() == 0 and not fstate(FD, t): new = "o"   # Monday exit
                            if new is not None and new != stt:
                                if tax and eq > seg: lo, hi = RT_[stt]; eq -= (eq - seg) * (lo if t - segt < 248 else hi)
                                eq *= 1 - 0.0025; stt = new; seg = eq; segt = t
                            cur[t] = eq
                        if tax and eq > seg: cur[-1] = eq - (eq - seg) * RT_[stt][1]
                        parts.append(cur)
                    return sum(parts) / len(parts)
                def w2(c, a, b): x = wst(c, a, b); return {"per_year": x["per_year"], "worst": x["worst_drop"]}
                PARK = {TODAY_: hrv, LIQ_: liq, HALF_: HID["half gold, half liquid"]}
                SM = {"N1 Nifty 50 ETF + filter (Monday exit)": (ra_nif, START), "M2 momentum fund (index copy) + filter (Monday exit)": (mom_r, START)}
                if "etf_niftybees" in REAL: SM["real NIFTYBEES ETF + filter (Monday exit)"] = REAL["etf_niftybees"]
                if "mf_mom30" in REAL: SM["real UTI Nifty200 Momentum 30 fund + filter (Monday exit)"] = REAL["mf_mom30"]
                for nm, (rr, a_i) in SM.items():
                    d0 = str(dates[a_i].date()); o = {"from": d0}
                    for lab, pr, fl in (("no filter", liq, False), (TODAY_, PARK[TODAY_], True), (LIQ_, PARK[LIQ_], True), (HALF_, PARK[HALF_], True)):
                        c = spath(rr, pr, a_i, filt=fl); x = {**w2(c, d0, "2100-01-01"), "after_tax": wst(spath(rr, pr, a_i, tax=True, filt=fl), d0, "2100-01-01")["per_year"]}
                        if a_i == START: x.update({"1998-2008": w2(c, "1998-01-01", "2008-12-31"), "2009-2026": w2(c, "2009-01-01", "2100-01-01"), "2016-2026": wst(c, "2016-01-01", "2100-01-01")["per_year"], "years": yearly(c)})
                        o[lab] = x
                    RES[nm] = o; print("LQ", nm, json.dumps({k_: {kk: vv for kk, vv in v_.items() if kk != "years"} if isinstance(v_, dict) else v_ for k_, v_ in o.items()}), flush=True)
                # ---- verdicts
                def dep(o, h=None):
                    g = lambda lab: o[lab] if h is None else o[lab][h]
                    t_, l_, nf = g(TODAY_), g(LIQ_), g("no filter"); edge = t_["per_year"] - nf["per_year"]
                    return bool(l_["per_year"] - nf["per_year"] < 0.5 * edge) if edge > 0 else bool(l_["worst"] < t_["worst"] - 3)
                def sw(o, hs):
                    return bool(all((o[LIQ_] if h is None else o[LIQ_][h])["per_year"] >= (o[TODAY_] if h is None else o[TODAY_][h])["per_year"] - 0.5 and
                                    (o[LIQ_] if h is None else o[LIQ_][h])["worst"] >= (o[TODAY_] if h is None else o[TODAY_][h])["worst"] - 1 for h in hs))
                VV = {}
                for nm, o in RES.items():
                    long_ = "1998-2008" in o[TODAY_]
                    v = {"gold_added_per_year": round(o[TODAY_]["per_year"] - o[LIQ_]["per_year"], 1), "gold_added_after_tax": round(o[TODAY_]["after_tax"] - o[LIQ_]["after_tax"], 1)}
                    if long_:
                        v["gold_added_2009_2026"] = round(o[TODAY_]["2009-2026"]["per_year"] - o[LIQ_]["2009-2026"]["per_year"], 1); v["gold_added_2016_2026"] = round(o[TODAY_]["2016-2026"] - o[LIQ_]["2016-2026"], 1)
                        v["depends_on_gold"] = bool(dep(o) or dep(o, "2009-2026")); v["liquid_only_passes"] = sw(o, ("1998-2008", "2009-2026"))
                    else:
                        v["depends_on_gold"] = dep(o); v["liquid_only_passes"] = sw(o, (None,))
                    VV[nm] = v
                REALOF = {"N1 Nifty 50 ETF + filter (Monday exit)": "real NIFTYBEES ETF + filter (Monday exit)", "M2 momentum fund (index copy) + filter (Monday exit)": "real UTI Nifty200 Momentum 30 fund + filter (Monday exit)"}
                VERD = {}
                for nm, v in VV.items():
                    if nm.startswith("real "): continue
                    ok = v["liquid_only_passes"] and (nm not in REALOF or REALOF[nm] not in VV or VV[REALOF[nm]]["liquid_only_passes"])
                    VERD[nm] = ("SWITCH TO LIQUID ONLY" if ok else "KEEP GOLD-OR-LIQUID") + ("; depends on gold" if v["depends_on_gold"] else "; works without gold")
                # ---- filter health: disagreement days, time out, gold as the parking choice, gold vs Nifty
                yr = np.array([d_.year for d_ in dates]); a_n, a_e = nmaS[100].astype(bool), ewmaS[100].astype(bool); off = ~(a_n & a_e)
                FH = {}
                for y in sorted(set(yr[START:].tolist())):
                    m_ = (yr == y) & (np.arange(D) >= START)
                    FH[str(y)] = {"days": int(m_.sum()), "disagree_days": int((m_ & (a_n != a_e)).sum()), "nifty_up_rest_down": int((m_ & a_n & ~a_e).sum()),
                                  "nifty_down_rest_up": int((m_ & ~a_n & a_e).sum()), "strict_filter_off_days": int((m_ & off).sum()), "off_days_parked_in_gold": int((m_ & off & gtr.astype(bool)).sum())}
                rt_ = gold.values / n.values; hist = rt_[START:]; nma_ = n.rolling(100).mean(); ema_ = ewi.rolling(100).mean(); gma_ = gold.rolling(100).mean()
                last10 = rt_[max(START, D - 2480):]
                NOW = {"date": str(dates[-1].date()), "nifty_above_100_day": bool(n.iloc[-1] > nma_.iloc[-1]), "equal_weight_top500_above_100_day": bool(ewi.iloc[-1] > ema_.iloc[-1]),
                       "gold_above_100_day": bool(gold.iloc[-1] > gma_.iloc[-1]), "gold_vs_nifty_ratio_percentile_since_1998": round(100 * float(np.mean(hist <= rt_[-1])), 1),
                       "gold_vs_nifty_ratio_vs_10yr_median": round(float(rt_[-1] / np.median(last10)), 2),
                       "gold_1yr_pct": round(100 * float(gold.iloc[-1] / gold.iloc[-249] - 1), 1), "nifty_1yr_pct": round(100 * float(n.iloc[-1] / n.iloc[-249] - 1), 1),
                       "share_of_off_days_in_gold_1998_2026_pct": round(100 * float((off & gtr.astype(bool))[START:].sum() / max(off[START:].sum(), 1)), 1)}
                print("LQ HEALTH", json.dumps(FH.get(str(dates[-1].year))), json.dumps(NOW), flush=True)
                OUT.update({"results": RES, "checks": VV, "verdict": VERD, "filter_health_by_year": FH, "now": NOW,
                            "note": "Filter health check and parking without gold (Dec 8 2026; corrected NSE data 1998-2026, real NIFTYBEES / UTI fund where available). Research only, not financial advice.",
                            "rules": "Fixed before running: DEPENDS ON GOLD if liquid-only keeps < half of today's per-year edge over no filter (1998-2026 or 2009-2026); SWITCH TO LIQUID ONLY if in both halves liquid-only is within 0.5 pt/yr and 1 pt of worst fall of today's (and the real ETF/fund passes the same over its years). Half-half shown, not picked."})
                os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_liqonly.json" if not DRY else "/tmp/india_liqonly_dry.json", "w"), indent=1, default=float); print("LQ VERDICT", VERD, flush=True); return
            if MODE in ("realpark", "copygap", "pbo", "fundmatch", "filtvar", "rebalcal", "malen"):
                # ---- Dec 9 2026 overnight: shared helpers (small-money paths with a parking asset, gold/other tax split, exit load)
                FD = ("nifty+ew", 100); FEE, DIV = 0.0045 / 248, dv
                def st2(cs, a="1998-01-01", b="2100-01-01"):
                    o = [wst(c, a, b) for c in cs]
                    return {"per_year": round(float(np.mean([x["per_year"] for x in o])), 1), "worst": round(float(np.median([x["worst_drop"] for x in o])), 1)}
                def w2(c, a, b): x = wst(c, a, b); return {"per_year": x["per_year"], "worst": x["worst_drop"]}
                def daily_from(curve):
                    r = np.zeros(D); r[START:] = curve[START:] / np.r_[curve[START - 1] if START > 0 else 1.0, curve[START:-1]] - 1; return r
                REALS = {}
                if not DRY and os.path.exists("data/india_small_real.json"):
                    for kk, s in json.load(open("data/india_small_real.json"))["series"].items():
                        if kk not in ("etf_niftybees", "mf_mom30"): continue
                        x = pd.Series(s["v"], index=pd.to_datetime(s["d"])); x = x[~x.index.duplicated()].sort_index()
                        xr = x.reindex(dates).ffill(); r = np.array(xr.pct_change().to_numpy(), dtype=np.float64, copy=True); first = int(np.searchsorted(dates.values, np.datetime64(x.index[0]))) + 1
                        r[:first] = np.nan; r = np.where(np.abs(r) < 0.25, r, 0.0); d = dates[min(first, D - 1)]
                        REALS[kk] = (np.nan_to_num(r), int(np.searchsorted(dates.values, np.datetime64(f"{d.year + (d.month == 12)}-{d.month % 12 + 1:02d}-01"))), r)
                def spath2(rr, orr, a_i, tax=False, filt=True, gm=None, rg=0.312, ro=0.312, load=0.0, days=D4, wk=True):
                    """monthly decision on split days + Monday exit; 0.25% per switch; tax when a holding is sold: stocks/fund 20.8% (<1 yr) or 13%;
                    the park's gain split by day into gold days (rate rg) and other days (rate ro); exit load on short non-gold parks"""
                    ch = lambda s_: "r" if (not filt or fstate(FD, s_ + 1)) else "o"; parts = []
                    for k in days:
                        P = plan(k, 1, 1); stt = ch(a_i - 1); eq = 1.0; seg = 1.0; segt = a_i; pg = 0.0; outg = False; cur = np.ones(D)
                        for t in range(a_i, D):
                            g_ = np.nan_to_num(rr[t] if stt == "r" else orr[t])
                            if stt == "o" and gm is not None and gm[t]: pg += eq * g_
                            eq *= 1 + g_; new = None
                            if t in P and P[t] >= a_i - 1: new = ch(P[t])
                            elif filt and wk and stt == "r" and dates[t].weekday() == 0 and not fstate(FD, t): new = "o"
                            if new is not None and new != stt:
                                if stt == "o" and load and t - segt < 21 and not outg: eq -= load * seg
                                gain = eq - seg
                                if tax and gain > 0:
                                    if stt == "r": eq -= gain * (0.208 if t - segt < 248 else 0.13)
                                    else: eq -= rg * max(min(pg, gain), 0.0) + ro * max(gain - max(pg, 0.0), 0.0)
                                eq *= 1 - 0.0025; stt = new; seg = eq; segt = t; pg = 0.0; outg = bool(gm is not None and gm[t])
                            cur[t] = eq
                        if tax and eq > seg:
                            gain = eq - seg; cur[-1] = eq - (gain * 0.208 if stt == "r" else rg * max(min(pg, gain), 0.0) + ro * max(gain - max(pg, 0.0), 0.0))
                        parts.append(cur)
                    return sum(parts) / len(parts)
                MOMCFG = {"uni": 200, "N": 30, "every": 6, "filt": ("none", 0), "weight": "equal", "buf": 1.0}
            if MODE == "realpark":
                # Dec 9 2026 overnight (Sai asked for solutions): WHERE THE MONEY WAITS, with REAL data instead of a flat 6%.
                #  Every earlier test assumed a liquid fund earns 6%/yr in every year since 1998. Here: India's real short-term rates (FRED,
                #  minus 0.25%/yr fund costs) before fund data exists, then real liquid-fund NAVs (average of big AMCs; Regular plans before
                #  2013 lifted by their measured cost gap to Direct). Arbitrage funds (taxed like equity: 20.8% short-term instead of the
                #  income slab) from real NAVs; before they exist, the real liquid series plus their measured average gap. Arbitrage funds
                #  usually charge 0.25% if sold within 30 days: charged on any non-gold park shorter than 21 trading days.
                # Rules fixed BEFORE running:
                #  A. Report how far the flat 6% was off, per period, and gold's share of the return with real rates.
                #  B. SWITCH the non-gold parking from a liquid fund to an arbitrage fund if, at the 30% slab (31.2%), after tax it adds
                #     >= 0.2 pt/yr for BOTH the 20-stock basket (bot 13) and the momentum fund + filter (test's copy), and before tax it costs
                #     <= 0.5 pt/yr for both. At the 20% and 5% slabs: reported only.
                #  C. ARBITRAGE ONLY (never gold) replaces gold-or-liquid only if it is not worse after tax (30% slab) in BOTH halves for bot 13.
                PR = json.load(open("data/india_park_real.json")) if (not DRY and os.path.exists("data/india_park_real.json")) else {"funds": {}, "rates": {}}
                def dser(ds, vs):
                    x = pd.Series(vs, index=pd.to_datetime(ds)); x = x[~x.index.duplicated()].sort_index()
                    r = x.reindex(dates).ffill().pct_change().to_numpy(dtype=np.float64, copy=True); first = int(np.searchsorted(dates.values, np.datetime64(x.index[0]))) + 1
                    r[:first] = np.nan; return np.where(np.abs(r) < 0.05, r, np.nan)
                def cat_series(cat):
                    per = {k: dser(f["d"], f["v"]) for k, f in PR["funds"].items() if f["cat"] == cat}
                    def avg(keys):
                        if not keys: return None
                        M_ = np.vstack([per[k] for k in keys]); cnt = np.isfinite(M_).sum(0); return np.where(cnt > 0, np.nansum(np.nan_to_num(M_), 0) / np.maximum(cnt, 1), np.nan)
                    d_, r_ = avg([k for k in per if k.endswith("|direct")]), avg([k for k in per if k.endswith("|regular")])
                    info = {"funds": sorted(per)}
                    if d_ is None and r_ is None: return None, info
                    if d_ is not None and r_ is not None:
                        both = np.isfinite(d_) & np.isfinite(r_); gap = float(np.mean(d_[both] - r_[both])) if both.sum() > 250 else 0.0
                        out = np.where(np.isfinite(d_), d_, r_ + gap); info["direct_minus_regular_pct_yr"] = round(100 * gap * 248, 2)
                    else: out = d_ if d_ is not None else r_
                    fin = np.isfinite(out); info["first"] = str(dates[int(np.argmax(fin))].date()) if fin.any() else None; return out, info
                flat = liq.copy(); INFO = {}
                mm = flat.copy(); INFO["rate_source"] = "flat 6% (no FRED data)"
                for sid in ("IR3TIB01INM156N", "INTGSTINM193N", "IRSTCI01INM156N", "INTDSRINM193N"):
                    if sid in PR["rates"]:
                        rs = pd.Series(PR["rates"][sid]["v"], index=pd.to_datetime(PR["rates"][sid]["d"])).sort_index()
                        rm = rs.reindex(rs.index.union(dates)).ffill().reindex(dates).values
                        mm = np.where(np.isfinite(rm), (1 + (rm / 100.0 - 0.0025)) ** (1 / 248) - 1, flat); INFO["rate_source"] = PR["rates"][sid]["label"] + " minus 0.25%/yr"; break
                lq, INFO["liquid"] = cat_series("liquid"); ab, INFO["arbitrage"] = cat_series("arbitrage")
                liqR = np.where(np.isfinite(lq), lq, mm) if lq is not None else mm
                if ab is not None:
                    both = np.isfinite(ab) & np.isfinite(lq if lq is not None else np.full(D, np.nan))
                    agap = float(np.mean(ab[both] - lq[both])) if both.sum() > 250 else -0.005 / 248
                    arbR = np.where(np.isfinite(ab), ab, liqR + agap)
                else: agap = -0.005 / 248; arbR = liqR + agap
                INFO["arbitrage_minus_liquid_pct_yr"] = round(100 * agap * 248, 2)
                yrs_ = np.array([d_.year for d_ in dates])
                def ann(x, a, b): m_ = (yrs_ >= a) & (yrs_ <= b) & (np.arange(D) >= START); return round(100 * (float(np.prod(1 + x[m_])) ** (248 / max(m_.sum(), 1)) - 1), 2)
                INFO["per_period_pct_yr"] = {p: {"flat_6pct": ann(flat, *ab_), "real_liquid": ann(liqR, *ab_), "arbitrage": ann(arbR, *ab_), "gold": ann(gr, *ab_)}
                                             for p, ab_ in (("1998-2008", (1998, 2008)), ("2009-2026", (2009, 2026)), ("2016-2026", (2016, 2026)))}
                print("RP INFO", json.dumps(INFO, default=str)[:1500], flush=True)
                gm_ = gtr.astype(bool); SL = {"30% slab": 0.312, "20% slab": 0.208, "5% slab": 0.052}
                VARS = {"V0 gold or liquid, flat 6% (old assumption)": ("flat", None),
                        "V1 gold or liquid (today's rule, real rates)": ("P1", "liq"), "V2 liquid only (real)": ("P2", "liq"),
                        "V3 gold or arbitrage fund": ("P3", "arb"), "V4 arbitrage fund only": ("P4", "arb"), "V5 half gold, half arbitrage": ("P5", "half")}
                def pkx(kind, slab):
                    if kind in (None, "liq"): return {"g": slab, "o": slab, "gm": gm_ if kind else None, "load": 0.0}
                    if kind == "arb": return {"g": slab, "o": 0.208, "gm": gm_, "load": 0.0025}
                    return {"g": (slab + 0.208) / 2, "o": (slab + 0.208) / 2, "gm": None, "load": 0.00125}
                RES = {}; BOTS = {"20 stocks + Monday exit (bot 13), Rs 10 lakh": ({**S_, "dexit": "weekly"}, 1000000, True), "top 5 + Monday exit (bot 20), Rs 2 lakh": ({**S_, "dexit": "weekly", "N": 5, "uni": 200}, 200000, False)}
                M1c = sum(sleeve(k, 1, MOMCFG)[0] for k in D4) / len(D4); mom_r = daily_from(M1c) + DIV - FEE
                SM = {"N1 Nifty 50 ETF + filter + Monday exit": (nr + dv - 0.0005 / 248, START), "M2 momentum fund + filter + Monday exit (test's copy)": (mom_r, START)}
                if "etf_niftybees" in REALS: SM["real NIFTYBEES + filter + Monday exit"] = REALS["etf_niftybees"][:2]
                if "mf_mom30" in REALS: SM["real UTI momentum fund + filter + Monday exit"] = REALS["mf_mom30"][:2]
                for vn, (pk_, kind) in VARS.items():
                    if pk_ == "flat": liq[:] = flat; hk = "gold if trending, else liquid (today)"; orr = HID[hk]
                    else:
                        liq[:] = liqR
                        orr = {"P1": np.where(gm_, gr, liqR), "P2": liqR, "P3": np.where(gm_, gr, arbR), "P4": arbR, "P5": 0.5 * gr + 0.5 * arbR}[pk_]; hk = "__" + pk_; HID[hk] = orr
                    for bl, (bcfg, capR, rs_) in BOTS.items():
                        cfg = {**bcfg, "hide": hk}; o = {}
                        PKX.update(pkx(kind, 0.312)); pre = [tsim(k, cfg, capR, tax=False, reset=rs_) for k in D4]
                        o.update(st2([p["curve"] for p in pre])); o.update({"1998-2008": st2([p["curve"] for p in pre], "1998-01-01", "2008-12-31"), "2009-2026": st2([p["curve"] for p in pre], "2009-01-01"),
                                                                           "2016-2026": st2([p["curve"] for p in pre], "2016-01-01")["per_year"]})
                        o["after_tax"] = {}
                        for sn, sv_ in SL.items():
                            PKX.update(pkx(kind, sv_)); aft = [tsim(k, cfg, capR, tax=True, reset=rs_) for k in D4]
                            o["after_tax"][sn] = round(float(np.mean([a_["per_year"] for a_ in aft])), 1)
                            if sn == "30% slab": o["after_tax_halves_30"] = {"1998-2008": st2([a_["curve"] for a_ in aft], "1998-01-01", "2008-12-31")["per_year"], "2009-2026": st2([a_["curve"] for a_ in aft], "2009-01-01")["per_year"]}
                        PKX.update({"g": PKR, "o": PKR, "gm": None, "load": 0.0}); RES.setdefault(bl, {})[vn] = o
                        print("RP", bl, vn, json.dumps(o)[:600], flush=True)
                    for nm, (rr, a_i) in SM.items():
                        d0 = str(dates[a_i].date()); px = pkx(kind, 0.312); o = {"from": d0}
                        c = spath2(rr, orr, a_i, gm=px["gm"], load=px["load"]); o.update(w2(c, d0, "2100-01-01"))
                        if a_i == START: o.update({"1998-2008": w2(c, "1998-01-01", "2008-12-31"), "2009-2026": w2(c, "2009-01-01", "2100-01-01"), "2016-2026": wst(c, "2016-01-01", "2100-01-01")["per_year"]})
                        o["after_tax"] = {}
                        for sn, sv_ in SL.items():
                            px = pkx(kind, sv_); o["after_tax"][sn] = wst(spath2(rr, orr, a_i, tax=True, gm=px["gm"], rg=px["g"], ro=px["o"], load=px["load"]), d0, "2100-01-01")["per_year"]
                        RES.setdefault(nm, {})[vn] = o; print("RP", nm, vn, json.dumps(o)[:500], flush=True)
                liq[:] = flat
                b13, m2 = RES["20 stocks + Monday exit (bot 13), Rs 10 lakh"], RES["M2 momentum fund + filter + Monday exit (test's copy)"]
                V1, V3, V4 = "V1 gold or liquid (today's rule, real rates)", "V3 gold or arbitrage fund", "V4 arbitrage fund only"
                VER = {"B_switch_to_arbitrage": bool(all(x[V3]["after_tax"]["30% slab"] >= x[V1]["after_tax"]["30% slab"] + 0.2 and x[V3]["per_year"] >= x[V1]["per_year"] - 0.5 for x in (b13, m2))),
                       "C_arbitrage_only": bool(all(b13[V4]["after_tax_halves_30"][h] >= b13[V1]["after_tax_halves_30"][h] for h in ("1998-2008", "2009-2026"))),
                       "gold_share_real_rates_pts_yr": {nm: {"whole": round(x[V1]["per_year"] - x["V2 liquid only (real)"]["per_year"], 1),
                                                              "2009-2026": round(x[V1]["2009-2026"]["per_year"] - x["V2 liquid only (real)"]["2009-2026"]["per_year"], 1) if "2009-2026" in x[V1] else None} for nm, x in RES.items()}}
                OUT.update({"info": INFO, "results": RES, "verdict": VER, "note": "Real parking data (Dec 9 2026 overnight). Research only, not financial or tax advice.",
                            "rules": "A report; B switch non-gold parking to arbitrage if +0.2 pt/yr after tax at 30% slab for bot 13 AND the momentum fund copy, and <= 0.5 pt/yr worse before tax; C arbitrage-only only if not worse after tax in both halves for bot 13."})
                os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_realpark.json" if not DRY else "/tmp/india_realpark_dry.json", "w"), indent=1, default=float); print("RP VERDICT", VER, flush=True); return
            if MODE == "pbo":
                # Dec 9 2026 overnight: HOW LIKELY IS IT THAT OUR CHOSEN INDIA SETUP IS AN OVERFIT?
                #  Combinatorially symmetric cross-validation (Bailey, Borwein, Lopez de Prado, Zhu 2017) over a grid of reasonable variants:
                #  top N 5/10/20/30 x universe 200/500 x score (6m+12m)/vol / (3m+6m+12m)/vol / 12-1 month/vol x
                #  filter (strict + Monday exit, strict, Nifty-only + Monday exit, Nifty-only, none) = 120 setups; monthly returns over a
                #  6%/yr liquid fund, 1998-2026, 4-part split, realistic costs, gold or liquid when out. 16 blocks, all 12,870 splits.
                #  Plus the deflated Sharpe ratio (Bailey & Lopez de Prado 2014) of the chosen setups for 120 and 1,000 trials.
                # Rules fixed BEFORE running: PBO < 0.2 = low overfitting risk; 0.2-0.5 = moderate (haircut the numbers); > 0.5 = serious.
                #  A chosen setup "survives" if its deflated Sharpe ratio is > 0.95 with 1,000 trials.
                import statistics, math
                from itertools import combinations
                NDs = statistics.NormalDist()
                me = [i for i in range(START, D) if i == D - 1 or dates[i + 1].month != dates[i].month]
                lm = (1.06) ** (1 / 12) - 1
                GRID = []
                for N_ in ((5, 10) if DRY else (5, 10, 20, 30)):
                    for U_ in (200, 500):
                        for sco in (("(6m+12m)/vol (today)",) if DRY else ("(6m+12m)/vol (today)", "(3m+6m+12m)/vol", "12-1 month/vol (skip last month)")):
                            for fl, dx in ((("nifty+ew", 100), "weekly"), (("nifty+ew", 100), False), (("nifty", 100), "weekly"), (("nifty", 100), False), (("none", 0), False)):
                                GRID.append({**S_, "N": N_, "uni": U_, "score": sco, "filt": fl, "dexit": dx})
                MEM[200] = members(200); rets = []; names = []
                for cfg in GRID:
                    c = ev(cfg)[1]; mv = c[me]; r_ = mv[1:] / mv[:-1] - 1 - lm; rets.append(r_)
                    names.append(f"N{cfg['N']}|u{cfg['uni']}|{cfg['score'][:12]}|{cfg['filt'][0]}|{cfg['dexit']}")
                Mx = np.array(rets).T; T_ = Mx.shape[0] - Mx.shape[0] % 16; Mx = Mx[-T_:]; nC = Mx.shape[1]
                blocks = np.array_split(np.arange(T_), 16); bs = np.array([Mx[b].sum(0) for b in blocks]); bq = np.array([(Mx[b] ** 2).sum(0) for b in blocks]); bn = np.array([len(b) for b in blocks])
                def srm(mask):
                    n_ = bn[mask].sum(); mu = bs[mask].sum(0) / n_; var = bq[mask].sum(0) / n_ - mu ** 2; return mu / np.sqrt(np.maximum(var, 1e-12))
                lam = []; pairs = []; neg = 0; combs = list(combinations(range(16), 8))
                for cb in combs:
                    m_ = np.zeros(16, bool); m_[list(cb)] = True; a_, b_ = srm(m_), srm(~m_); bi = int(np.argmax(a_))
                    rk = 1 + int((b_ < b_[bi]).sum()); w_ = rk / (nC + 1); lam.append(math.log(w_ / (1 - w_))); pairs.append((float(a_[bi]), float(b_[bi]))); neg += b_[bi] < 0
                lam = np.array(lam); pa = np.array(pairs); slope = float(np.polyfit(pa[:, 0], pa[:, 1], 1)[0])
                full = Mx.mean(0) / Mx.std(0); vsr = float(np.var(full))
                def dsr(r_, ntr):
                    sr = float(r_.mean() / r_.std()); sk = float(((r_ - r_.mean()) ** 3).mean() / r_.std() ** 3); ku = float(((r_ - r_.mean()) ** 4).mean() / r_.std() ** 4); Tn = len(r_)
                    sr0 = math.sqrt(vsr) * ((1 - 0.5772) * NDs.inv_cdf(1 - 1 / ntr) + 0.5772 * NDs.inv_cdf(1 - 1 / (ntr * math.e)))
                    z = (sr - sr0) * math.sqrt(Tn - 1) / math.sqrt(max(1 - sk * sr + (ku - 1) / 4 * sr ** 2, 1e-9))
                    return {"sharpe_yr": round(sr * math.sqrt(12), 2), "luck_bar_sharpe_yr": round(sr0 * math.sqrt(12), 2), "dsr": round(NDs.cdf(z), 3)}
                CH = {"bot 13: 20 of 500, today's score, strict + Monday exit": "N20|u500|(6m+12m)/vol|nifty+ew|weekly", "bot 20: 5 of 200, today's score, strict + Monday exit": "N5|u200|(6m+12m)/vol|nifty+ew|weekly",
                      "best of the grid: 30 of 500, (3m+6m+12m)/vol, strict + Monday exit": "N30|u500|(3m+6m+12m)/|nifty+ew|weekly"}
                order = np.argsort(-full); rank_of = {names[i]: r + 1 for r, i in enumerate(order)}
                OUT.update({"setups": nC, "months": int(T_), "pbo": round(float((lam <= 0).mean()), 3), "median_logit": round(float(np.median(lam)), 2),
                            "oos_vs_is_sharpe_slope": round(slope, 2), "prob_best_in_sample_loses_out_of_sample": round(neg / len(combs), 3),
                            "top10_full_sample": [{"setup": names[i], "sharpe_yr": round(float(full[i] * math.sqrt(12)), 2)} for i in order[:10]],
                            "chosen": {k: ({"rank_of_" + str(nC): rank_of.get(v), **{f"trials_{n}": dsr(Mx[:, names.index(v)], n) for n in (nC, 1000)}} if v in names else None) for k, v in CH.items()},
                            "verdict": "low" if (lam <= 0).mean() < 0.2 else ("moderate" if (lam <= 0).mean() <= 0.5 else "serious"),
                            "note": "Probability of backtest overfitting (CSCV) and deflated Sharpe for the India momentum setups (Dec 9 2026 overnight). Research only.",
                            "rules": "PBO < 0.2 low, 0.2-0.5 moderate (haircut), > 0.5 serious; a chosen setup survives if DSR > 0.95 with 1,000 trials."})
                print("PBO", json.dumps({k: OUT[k] for k in ("setups", "months", "pbo", "median_logit", "oos_vs_is_sharpe_slope", "prob_best_in_sample_loses_out_of_sample", "chosen", "verdict")}, default=float), flush=True)
                os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_pbo.json" if not DRY else "/tmp/india_pbo_dry.json", "w"), indent=1, default=float); return
            if MODE == "copygap":
                # Dec 9 2026 overnight: WHY does our copy of the Nifty200 Momentum 30 index beat the real UTI fund by ~8 pts/yr since 2021?
                #  Copies, just held (no filter), 4 split days, realistic costs, plus dividends and minus the fund's 0.45%/yr fee as before:
                #   C0 today's copy: 30 of the 200 most-traded by (6m+12m)/vol, equal weight, reshuffled January/July at the month start.
                #   C1 real-index timing: data at the start of June/December (~end of May/November), trades ~20 trading days later.
                #   C2 C1 + weights by score x size (6-month traded value stands in for market cap), capped at 5% (index: score x free-float cap).
                #   C3 C2 + keep a holding while it ranks in the top 60 (a buffer like the index's).
                #   C4 C0 + score x size weights (timing unchanged), to split the two effects.
                #  Compared with the real fund (UTI Nifty200 Momentum 30 Index Fund, Direct, from Apr 2021): per year, correlation, tracking error.
                # Rules fixed BEFORE running: the copy with the smallest absolute per-year gap to the real fund over its life, and a daily
                #  correlation >= 0.9, becomes the "closer copy"; its 1998-2026 / 2009-2026 results with the strict filter + Monday exit
                #  (gold or liquid; and liquid only) are the planning numbers for the momentum fund strategy.
                if "mf_mom30" not in REALS and not DRY: print("copygap: no real fund data", flush=True)
                COP = {"C0 today's copy": (MOMCFG, 1, 0), "C1 index timing (June/December)": (MOMCFG, 20, 5),
                       "C2 timing + score x size weights": ({**MOMCFG, "weight": "scoresize"}, 20, 5), "C3 C2 + top-60 buffer": ({**MOMCFG, "weight": "scoresize", "buf": 2.0}, 20, 5),
                       "C4 today's timing + score x size weights": ({**MOMCFG, "weight": "scoresize"}, 1, 0)}
                RES = {}; CUR = {}; yrs_ = np.array([d_.year for d_ in dates])
                for nm, (cfg, lag, off) in COP.items():
                    POFF[0] = off; c = sum(sleeve(k, lag, cfg)[0] for k in D4) / len(D4); POFF[0] = 0
                    r_ = daily_from(c) + DIV - FEE; CUR[nm] = r_; o = {"1998-2026": w2(np.cumprod(1 + r_), "1998-01-01", "2100-01-01"), "2009-2026": w2(np.cumprod(1 + r_), "2009-01-01", "2100-01-01")}
                    if "mf_mom30" in REALS:
                        rf, a_i, raw = REALS["mf_mom30"]; m_ = np.isfinite(raw) & (np.arange(D) >= a_i)
                        o["vs_real_fund"] = {"from": str(dates[a_i].date()), "copy_per_year": round(100 * (float(np.prod(1 + r_[m_])) ** (248 / m_.sum()) - 1), 1),
                                             "fund_per_year": round(100 * (float(np.prod(1 + raw[m_])) ** (248 / m_.sum()) - 1), 1),
                                             "corr_daily": round(float(np.corrcoef(r_[m_], raw[m_])[0, 1]), 3), "tracking_error_pct_yr": round(float(np.std(r_[m_] - raw[m_]) * np.sqrt(248) * 100), 1),
                                             "years": {str(y): [round(100 * (float(np.prod(1 + r_[m_ & (yrs_ == y)])) - 1), 1), round(100 * (float(np.prod(1 + raw[m_ & (yrs_ == y)])) - 1), 1)] for y in range(2021, 2027)}}
                        o["vs_real_fund"]["gap_pts"] = round(o["vs_real_fund"]["copy_per_year"] - o["vs_real_fund"]["fund_per_year"], 1)
                    RES[nm] = o; print("CG", nm, json.dumps(o)[:700], flush=True)
                ok_ = {k: v for k, v in RES.items() if "vs_real_fund" in v and v["vs_real_fund"]["corr_daily"] >= 0.9}
                best = min(ok_, key=lambda k: abs(ok_[k]["vs_real_fund"]["gap_pts"])) if ok_ else None
                PLAN = {}
                if best:
                    rb = CUR[best]; hrv_ = HID["gold if trending, else liquid (today)"]
                    for lab, orr in (("filter + Monday exit, gold or liquid", hrv_), ("filter + Monday exit, liquid only", liq), ("just held (no filter)", None)):
                        c = spath2(rb, orr if orr is not None else liq, START, filt=orr is not None); ct = spath2(rb, orr if orr is not None else liq, START, tax=True, filt=orr is not None)
                        PLAN[lab] = {"1998-2026": w2(c, "1998-01-01", "2100-01-01"), "2009-2026": w2(c, "2009-01-01", "2100-01-01"), "2016-2026": w2(c, "2016-01-01", "2100-01-01"),
                                     "after_tax_1998_2026": wst(ct, "1998-01-01", "2100-01-01")["per_year"]}
                OUT.update({"copies": RES, "closer_copy": best, "planning_numbers_with_closer_copy": PLAN,
                            "note": "Why the momentum-index copy beats the real fund, and planning numbers from a closer copy (Dec 9 2026 overnight). Research only.",
                            "rules": "closer copy = smallest absolute per-year gap to the real fund with daily correlation >= 0.9; its filter + Monday exit results are the planning numbers."})
                print("CG BEST", best, json.dumps(PLAN)[:800], flush=True)
                os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_copygap.json" if not DRY else "/tmp/india_copygap_dry.json", "w"), indent=1, default=float); return
            if MODE == "monitor":
                # Dec 9 2026 overnight: WHAT IS NORMAL, AND WHEN TO WORRY? For each India setup Sai runs or plans to run, the backtest's own
                #  spread of outcomes, so live results can be judged without guessing: rolling 1/3/6/12-month returns (worst 1% / 5% / 10% /
                #  median), every fall from a peak (how deep, how long to recover), and the share of 12-month stretches that trail the
                #  plain Nifty. Each setup is run from all 18 single start days (one account each, the way a real account runs), plus a
                #  "liquid only" version (no help from gold) as the cautious case. Review / cut / pause levels follow the governance notes:
                #  review at the backtest's typical worst fall, halve at 1.5x it, pause at 2x (or 12-month return below the backtest's worst 1%).
                ALL18 = list(range(1, 19)) if not DRY else [1, 6]
                me = [i for i in range(START, D) if i == D - 1 or dates[i + 1].month != dates[i].month]
                ncurve = np.r_[np.ones(START), np.cumprod(1 + nr[START:] + dv)]
                def roll(curve, m):
                    v = curve[me]; return v[m:] / v[:-m] - 1
                def dds(curve):
                    c = curve[START:]; pk = np.maximum.accumulate(c); dd = c / pk - 1; out = []; i = 0
                    while i < len(c):
                        if dd[i] < 0:
                            j = i
                            while j < len(c) and dd[j] < 0: j += 1
                            out.append((float(dd[i:j].min()), j - i, j < len(c))); i = j
                        else: i += 1
                    return out
                SET = {"20 stocks + Monday exit (bot 13 rules), one account": {**S_, "dexit": "weekly"},
                       "top 5 + Monday exit (bot 20 rules)": {**S_, "dexit": "weekly", "N": 5, "uni": 200}}
                RES = {}
                for nm, base in SET.items():
                    for park in ("gold if trending, else liquid (today)", "liquid fund"):
                        cfg = {**base, "hide": park}; cs = [sleeve(k, 1, cfg)[0] for k in ALL18]; o = {}
                        for m in (1, 3, 6, 12):
                            rr = np.concatenate([roll(c, m) for c in cs]) * 100
                            o[f"{m}m"] = {q: round(float(np.percentile(rr, p)), 1) for q, p in (("worst_1pct", 1), ("worst_5pct", 5), ("worst_10pct", 10), ("median", 50), ("best_10pct", 90))}
                        n12 = roll(ncurve, 12); tr = np.concatenate([roll(c, 12) - n12 for c in cs]); o["share_12m_trailing_nifty_pct"] = round(100 * float((tr < 0).mean()), 0)
                        o["share_12m_trailing_nifty_by_10pts_pct"] = round(100 * float((tr < -0.10).mean()), 0)
                        allf = [d for c in cs for d in dds(c)]; deep = sorted([d for d in allf if d[0] <= -0.10], key=lambda x: x[0])
                        worst_each = [min([d[0] for d in dds(c)] or [0.0]) for c in cs]
                        o["worst_fall_typical_pct"] = round(100 * float(np.median(worst_each)), 1); o["worst_fall_max_pct"] = round(100 * float(min(worst_each)), 1)
                        o["falls_over_10pct_per_decade"] = round(len(deep) / len(cs) / ((D - START) / 248) * 10, 1)
                        o["falls_over_20pct_per_decade"] = round(len([d for d in deep if d[0] <= -0.20]) / len(cs) / ((D - START) / 248) * 10, 1)
                        rec = [d[1] for d in deep if d[2]]; o["recovery_days_for_10pct_falls"] = {"median": int(np.median(rec)) if rec else None, "p90": int(np.percentile(rec, 90)) if rec else None}
                        wt = o["worst_fall_typical_pct"]
                        o["levels"] = {"review_at_fall_pct": wt, "halve_size_at_fall_pct": round(1.5 * wt, 1), "pause_at_fall_pct": round(max(2 * wt, -60.0), 1),
                                       "pause_if_12m_return_below_pct": o["12m"]["worst_1pct"]}
                        RES.setdefault(nm, {})[park] = o; print("MON", nm, park, json.dumps(o)[:900], flush=True)
                OUT.update({"results": RES, "note": "Normal ranges and review / cut / pause levels for the India setups, from 18 single start days 1998-2026 (Dec 9 2026 overnight). Research only, not financial advice.",
                            "rules": "review at the backtest's typical worst fall, halve size at 1.5x, pause at 2x or when the 12-month return is below the backtest's worst 1%."})
                os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_monitor.json" if not DRY else "/tmp/india_monitor_dry.json", "w"), indent=1, default=float); return
            if MODE == "fundmatch":
                # Dec 9 2026 overnight: WHICH REAL INDIAN MOMENTUM FUND MATCHES WHAT OUR BACKTESTS SAY WORKS? Our copy of the Nifty200 Momentum 30
                #  beat the real fund by ~7-8 pts/yr since 2021 because it picks from the 200 MOST-TRADED stocks (a mid-cap tilt), not the 200
                #  biggest. Here every real momentum/alpha index fund with NAV history (Direct Growth, AMFI) is compared with four copies:
                #   K1 30 of the 200 most-traded, every 6 months (our fund copy)   K2 50 of the 500 most-traded, every 6 months
                #   K3 50 of the most-traded ranks 101-250 (a mid-cap stand-in), every 6 months   K4 20 of 500, monthly (the bot 13 basket, no filter)
                #  and each fund is also run with the strict filter + Monday exit (gold or liquid; and liquid only) on its own NAV.
                # Rules fixed BEFORE running: a fund "matches" a copy if daily correlation >= 0.9 and the per-year gap is within 3 points.
                #  A fund other than the Nifty200 Momentum 30 becomes the CANDIDATE small-money momentum fund (to test further; changes need
                #  Sai's OK) if it matches some copy better (smaller absolute gap) than the Mom30 fund matches K1, AND, over the years both funds
                #  exist, it made more with the filter + Monday exit (gold or liquid) without a worst fall more than 5 points deeper.
                FM = json.load(open("data/india_fundmatch_real.json")) if (not DRY and os.path.exists("data/india_fundmatch_real.json")) else {"funds": {}}
                MEM[250] = members(250); MEM[100] = members(100); MEM["mid101_250"] = MEM[250] & ~MEM[100]
                COPIES = {"K1 30 of 200 most-traded, 6-monthly": dict(MOMCFG), "K2 50 of 500 most-traded, 6-monthly": {**MOMCFG, "uni": 500, "N": 50},
                          "K3 50 of most-traded ranks 101-250, 6-monthly": {**MOMCFG, "uni": "mid101_250", "N": 50}, "K4 20 of 500 monthly (bot 13 basket, no filter)": {**S_, "filt": ("none", 0), "dexit": False}}
                CR = {}
                for nm, cfg in COPIES.items():
                    c = sum(sleeve(k, 1, cfg)[0] for k in D4) / len(D4); CR[nm] = daily_from(c) + DIV - FEE
                    print("FM copy", nm, json.dumps(w2(np.cumprod(1 + CR[nm]), "1998-01-01", "2100-01-01")), flush=True)
                def fser(f):
                    x = pd.Series(f["v"], index=pd.to_datetime(f["d"])); x = x[~x.index.duplicated()].sort_index()
                    r = x.reindex(dates).ffill().pct_change().to_numpy(dtype=np.float64, copy=True); first = int(np.searchsorted(dates.values, np.datetime64(x.index[0]))) + 1
                    r[:first] = np.nan; return np.where(np.abs(r) < 0.25, r, np.nan), first
                KF = {}
                for key, f in FM["funds"].items():
                    r, first = fser(f); KF.setdefault(f["kind"], []).append((first, r, f["name"]))
                FUNDS = {}
                for kind, lst in KF.items():
                    lst.sort(key=lambda z: z[0]); first, r, name = lst[0]   # the fund with the longest history for each kind
                    m_ = np.isfinite(r) & (np.arange(D) >= first)
                    if m_.sum() < 120: continue
                    d0 = dates[first]; a_i = int(np.searchsorted(dates.values, np.datetime64(f"{d0.year + (d0.month == 12)}-{d0.month % 12 + 1:02d}-01")))
                    o = {"fund": name, "from": str(dates[first].date()), "funds_found": len(lst),
                         "held_per_year": round(100 * (float(np.prod(1 + r[m_])) ** (248 / m_.sum()) - 1), 1)}
                    o["vs_copies"] = {}
                    for cn, cr in CR.items():
                        o["vs_copies"][cn] = {"gap_pts": round(100 * (float(np.prod(1 + cr[m_])) ** (248 / m_.sum()) - 1) - o["held_per_year"], 1),
                                              "corr_daily": round(float(np.corrcoef(cr[m_], r[m_])[0, 1]), 3), "tracking_error_pct_yr": round(float(np.std(cr[m_] - r[m_]) * np.sqrt(248) * 100), 1)}
                    rr = np.nan_to_num(r)
                    for lab, orr in (("filter + Monday exit, gold or liquid", HID["gold if trending, else liquid (today)"]), ("filter + Monday exit, liquid only", liq)):
                        c = spath2(rr, orr, a_i); o[lab] = w2(c, str(dates[a_i].date()), "2100-01-01")
                    o["held_from_first_month"] = w2(spath2(rr, liq, a_i, filt=False), str(dates[a_i].date()), "2100-01-01")
                    FUNDS[kind] = {"o": o, "r": rr, "a_i": a_i}; print("FM fund", kind, json.dumps(o)[:900], flush=True)
                VER = {}
                if "mom30_200" in FUNDS:
                    base = FUNDS["mom30_200"]; bgap = abs(base["o"]["vs_copies"]["K1 30 of 200 most-traded, 6-monthly"]["gap_pts"])
                    for kind, F in FUNDS.items():
                        if kind == "mom30_200": continue
                        ok_m = {cn: v for cn, v in F["o"]["vs_copies"].items() if v["corr_daily"] >= 0.9 and abs(v["gap_pts"]) <= 3}
                        best_c = min(ok_m, key=lambda cn: abs(ok_m[cn]["gap_pts"])) if ok_m else None
                        a_i = max(F["a_i"], base["a_i"]); d0 = str(dates[a_i].date()); hv = HID["gold if trending, else liquid (today)"]
                        mine, theirs = w2(spath2(F["r"], hv, a_i), d0, "2100-01-01"), w2(spath2(base["r"], hv, a_i), d0, "2100-01-01")
                        cand = bool(best_c and abs(ok_m[best_c]["gap_pts"]) < bgap and mine["per_year"] > theirs["per_year"] and mine["worst"] >= theirs["worst"] - 5)
                        VER[kind] = {"best_matching_copy": best_c, "shared_from": d0, "this_fund_filter_monday": mine, "mom30_fund_filter_monday": theirs, "candidate": cand}
                OUT.update({"funds": {k: v["o"] for k, v in FUNDS.items()}, "verdict": VER,
                            "note": "Which real Indian momentum fund matches our backtests (Dec 9 2026 overnight). Research only, not financial advice.",
                            "rules": "match = daily corr >= 0.9 and |gap| <= 3 pts/yr; candidate = matches better than Mom30 matches K1 AND more with filter + Monday exit over shared years, worst fall within 5 pts."})
                print("FM VERDICT", json.dumps(VER)[:1500], flush=True)
                os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_fundmatch.json" if not DRY else "/tmp/india_fundmatch_dry.json", "w"), indent=1, default=float); return
            if MODE == "filtvar":
                # Dec 9 2026 overnight: does a different crash-filter signal beat 'both above' (strict)? Prompted by 2026, when the Nifty 50 stayed
                #  weak while smaller stocks rose and the strict filter kept the bots out 178 of 229 days. Hindsight risk is high, so the bar is high.
                #  Variants (all with the Monday exit, gold or liquid when out):
                #   F0 strict: Nifty AND equal-weight top 500 above their 100-day averages (today)   F1 equal-weight top 500 only
                #   F2 either one (Nifty OR equal-weight)   F3 half in when exactly one is on (average of F0 and F2)   F4 Nifty only (the old rule)
                # Rules fixed BEFORE running: a variant replaces F0 only if, for BOTH bots (20 stocks; top 5), it beats F0 by >= 0.5 pt/yr in ALL
                #  THREE periods (1998-2008, 2009-2018, 2019-2026), its typical worst fall over 1998-2026 is no more than 2 points deeper, and it
                #  beats F0 on the 18-single-start-day average. 2026 alone is reported but never decides.
                ALL18 = list(range(1, 19)) if not DRY else [1, 6]
                FV = {"F0 strict (today)": [("nifty+ew", 100)], "F1 equal-weight only": [("ew", 100)], "F2 either one": [("nifty|ew", 100)],
                      "F3 half in when one is on": [("nifty+ew", 100), ("nifty|ew", 100)], "F4 Nifty only (old)": [("nifty", 100)]}
                BOTS = {"20 stocks + Monday exit": {**S_, "dexit": "weekly"}, "top 5 + Monday exit": {**S_, "dexit": "weekly", "N": 5, "uni": 200}}
                PER = (("1998-2008", "1998-01-01", "2008-12-31"), ("2009-2018", "2009-01-01", "2018-12-31"), ("2019-2026", "2019-01-01", "2100-01-01"), ("2026 only", "2026-01-01", "2100-01-01"))
                RES = {}
                for bn, base in BOTS.items():
                    for fn, fl in FV.items():
                        def one(k): return sum(sleeve(k, 1, {**base, "filt": f})[0] for f in fl) / len(fl)
                        cs = [one(k) for k in D4]; avgc = sum(cs) / len(cs); o = w2(avgc, "1998-01-01", "2100-01-01")
                        for pn, a, b in PER: o[pn] = w2(avgc, a, b)
                        o["d18"] = round(float(np.mean([wst(one(k), "1998-01-01", "2100-01-01")["per_year"] for k in ALL18])), 1)
                        RES.setdefault(bn, {})[fn] = o; print("FV", bn, fn, json.dumps(o), flush=True)
                VER = {}
                for fn in FV:
                    if fn.startswith("F0"): continue
                    ok = all(all(RES[bn][fn][pn]["per_year"] >= RES[bn]["F0 strict (today)"][pn]["per_year"] + 0.5 for pn, _, _ in PER[:3]) and
                             RES[bn][fn]["worst"] >= RES[bn]["F0 strict (today)"]["worst"] - 2 and RES[bn][fn]["d18"] > RES[bn]["F0 strict (today)"]["d18"] for bn in BOTS)
                    VER[fn] = "REPLACES F0" if ok else "no"
                OUT.update({"results": RES, "verdict": VER, "note": "Crash-filter signal variants (Dec 9 2026 overnight). Research only, not financial advice.",
                            "rules": "replace F0 only if, for both bots, +0.5 pt/yr in all three periods, worst within 2 pts, and better 18-day average; 2026 alone never decides."})
                print("FV VERDICT", VER, flush=True)
                os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_filtvar.json" if not DRY else "/tmp/india_filtvar_dry.json", "w"), indent=1, default=float); return
            if MODE == "rebalcal":
                # Dec 9 2026 overnight: INDEX-REBALANCE CALENDAR. NSE's momentum indices (Nifty200 Momentum 30 and others) are reshuffled
                #  semi-annually around the end of June and December; index funds (about Rs 16,000 crore in one day, per research notes) buy the
                #  added names then. Bots 13/20 reshuffle on the first NSE trading day of each month, so the January and July reshuffles land just
                #  after, possibly buying the same names at flow-inflated prices. Test: delay ONLY the January and July reshuffles by 5 or 10
                #  trading days (other months unchanged). Index-fund money in Indian momentum indices is a 2021+ phenomenon, so 1998-2020 is a
                #  placebo period where no effect is expected.
                # Rules fixed BEFORE running: ADOPT a delay only if, for BOTH bots (one account, start day 1 like the paper bots, and the 4-day
                #  average), it beats today's timing by >= 1 pt/yr in 2021-2026 AND costs no more than 0.3 pt/yr in 1998-2020.
                VARS = {"today (day 1 every month)": None, "Jan/Jul reshuffle on day 6": {1: 6, 7: 6}, "Jan/Jul reshuffle on day 11": {1: 11, 7: 11}}
                BOTS = {"20 stocks + Monday exit": {**S_, "dexit": "weekly"}, "top 5 + Monday exit": {**S_, "dexit": "weekly", "N": 5, "uni": 200}}
                RES = {}
                for bn, cfg in BOTS.items():
                    for vn, pm in VARS.items():
                        PKM[0] = pm
                        c1 = sleeve(1, 1, cfg)[0]; c4 = [sleeve(k, 1, cfg)[0] for k in D4]; PKM[0] = None
                        o = {"start_day_1": {p: w2(c1, a, b) for p, a, b in (("1998-2026", "1998-01-01", "2100-01-01"), ("1998-2020", "1998-01-01", "2020-12-31"), ("2021-2026", "2021-01-01", "2100-01-01"))},
                             "4_day_avg": {p: st2(c4, a, b) for p, a, b in (("1998-2026", "1998-01-01", "2100-01-01"), ("1998-2020", "1998-01-01", "2020-12-31"), ("2021-2026", "2021-01-01", "2100-01-01"))}}
                        RES.setdefault(bn, {})[vn] = o; print("RC", bn, vn, json.dumps(o), flush=True)
                VER = {}
                for vn in list(VARS)[1:]:
                    ok = True
                    for bn in BOTS:
                        for kk in ("start_day_1", "4_day_avg"):
                            b_, v_ = RES[bn]["today (day 1 every month)"][kk], RES[bn][vn][kk]
                            ok &= v_["2021-2026"]["per_year"] >= b_["2021-2026"]["per_year"] + 1.0 and v_["1998-2020"]["per_year"] >= b_["1998-2020"]["per_year"] - 0.3
                    VER[vn] = "ADOPT" if ok else "no"
                OUT.update({"results": RES, "verdict": VER, "note": "Index-rebalance calendar test for the January/July reshuffles (Dec 9 2026 overnight). Research only, not financial advice.",
                            "rules": "adopt a Jan/Jul delay only if, for both bots (start day 1 and 4-day average), >= +1 pt/yr in 2021-2026 and >= -0.3 pt/yr in 1998-2020."})
                print("RC VERDICT", VER, flush=True)
                os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_rebalcal.json" if not DRY else "/tmp/india_rebalcal_dry.json", "w"), indent=1, default=float); return
            if MODE == "malen":
                # Dec 9 2026 morning: ROBUSTNESS of the strict filter's 100-day average. If the rule is real, nearby lengths should work about as
                #  well; if only 100 works, it is fragile. Strict filter (Nifty AND equal-weight top 500 above their m-day averages) + Monday exit,
                #  gold or liquid when out, m = 60/80/100/120/150/200; bots 13 (20 of 500) and 20 (top 5 of 200).
                # Rules fixed BEFORE running (diagnostic, no rule change either way): ROBUST if, for both bots, every length from 80 to 150 is within
                #  3 pts/yr of the 100-day result over 1998-2026 AND within 5 pts/yr in each period (1998-2008, 2009-2018, 2019-2026), with typical
                #  worst fall within 6 pts. Otherwise FRAGILE.
                BOTS = {"20 stocks + Monday exit": {**S_, "dexit": "weekly"}, "top 5 + Monday exit": {**S_, "dexit": "weekly", "N": 5, "uni": 200}}
                PER = (("1998-2008", "1998-01-01", "2008-12-31"), ("2009-2018", "2009-01-01", "2018-12-31"), ("2019-2026", "2019-01-01", "2100-01-01"))
                RES = {}
                for bn, base in BOTS.items():
                    for m in (60, 80, 100, 120, 150, 200):
                        cs = [sleeve(k, 1, {**base, "filt": ("both", m)})[0] for k in D4]; o = st2(cs)
                        for pn, a, b in PER: o[pn] = st2(cs, a, b)["per_year"]
                        RES.setdefault(bn, {})[str(m)] = o; print("MA", bn, m, json.dumps(o), flush=True)
                ok = True
                for bn in BOTS:
                    b0 = RES[bn]["100"]
                    for m in ("80", "120", "150"):
                        x = RES[bn][m]
                        ok &= abs(x["per_year"] - b0["per_year"]) <= 3 and all(abs(x[p] - b0[p]) <= 5 for p, _, _ in PER) and abs(x["worst"] - b0["worst"]) <= 6
                OUT.update({"results": RES, "verdict": "ROBUST" if ok else "FRAGILE", "note": "Strict-filter average length robustness (Dec 9 2026). Research only, not financial advice.",
                            "rules": "robust if every length 80-150 is within 3 pts/yr of 100 over 1998-2026, within 5 pts/yr in each period, worst within 6 pts, for both bots."})
                print("MA VERDICT", OUT["verdict"], flush=True)
                os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_malen.json" if not DRY else "/tmp/india_malen_dry.json", "w"), indent=1, default=float); return
            VAR = {"20-stock, now (no mid-month exit), Rs 10 lakh": ({**S_}, 1000000, True), "20-stock + Monday exit, Rs 10 lakh": ({**S_, "dexit": "weekly"}, 1000000, True),
                   "20-stock + daily exit (for reference), Rs 10 lakh": ({**S_, "dexit": True}, 1000000, True),
                   "top 5, now (daily exit), Rs 2 lakh": ({**S_, "dexit": True, "N": 5, "uni": 200}, 200000, False), "top 5 + Monday exit instead, Rs 2 lakh": ({**S_, "dexit": "weekly", "N": 5, "uni": 200}, 200000, False)}
            RES = {}
            for nm, (cfg, capR, rs) in VAR.items():
                pre = [tsim(k, cfg, capR, tax=False, reset=rs) for k in D4]; aft = [tsim(k, cfg, capR, tax=True, reset=rs) for k in D4]
                ev_ = [e for x in aft for e in x["events"]]; fa = [e for e in ev_ if e["stay_minus_exit_pct"] > 0]; gd = [e for e in ev_ if e["stay_minus_exit_pct"] <= 0]
                RES[nm] = {"before_tax_per_year": round(float(np.mean([x["per_year"] for x in pre])), 1), "after_tax_per_year": round(float(np.mean([x["per_year"] for x in aft])), 1),
                           "before_tax_worst": round(float(np.median([x["worst"] for x in pre])), 1), "after_tax_worst": round(float(np.median([x["worst"] for x in aft])), 1),
                           "tax_share_of_final_pct": round(float(np.mean([x["tax_share_pct"] for x in aft])), 1), "mid_month_exits_per_year": round(float(np.mean([x["exits"] for x in aft])), 2),
                           "exits_total_4_accounts": len(ev_), "false_alarms": len(fa), "false_alarm_pct": round(100 * len(fa) / len(ev_), 1) if ev_ else None,
                           "false_alarm_median_cost_pct": round(float(np.median([e["stay_minus_exit_pct"] for e in fa])), 1) if fa else None,
                           "good_exit_median_saving_pct": round(float(-np.median([e["stay_minus_exit_pct"] for e in gd])), 1) if gd else None,
                           "biggest_saves": sorted(gd, key=lambda e: e["stay_minus_exit_pct"])[:5], "worst_false_alarms": sorted(fa, key=lambda e: -e["stay_minus_exit_pct"])[:5],
                           "day1_account_exits": aft[0]["events"]}
                RES[nm]["tax_cost_pts_per_year"] = round(RES[nm]["before_tax_per_year"] - RES[nm]["after_tax_per_year"], 1)
                print("TAX", nm, json.dumps({k: v for k, v in RES[nm].items() if k not in ("biggest_saves", "worst_false_alarms", "day1_account_exits")}), flush=True)
            OUT["results"] = RES
            OUT["rules"] = ("Lot-level Indian tax, today's rules over 1998-2026: tax year Apr-Mar; under 12 months 20.8%, over 12 months 13% above Rs 1.25 lakh/yr; "
                            "losses set off and carried; gold/liquid gains 31.2% when sold; everything sold at the end and the tax paid. Account and exemption in today's rupees, scaled back "
                            "by the Nifty level. 4 single accounts (start days 1/6/11/16), fractional shares, 0.3-0.8% per trade by liquidity. "
                            "False alarm = a mid-month exit after which the stocks sold, held to the next monthly check, would have beaten the gold/liquid they went into.")
            OUT["note"] = "Tax effect and false alarms of the Monday-only exit (Dec 7 2026, corrected NSE data). Research only, not tax or financial advice."
            os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_taxtiming.json" if not DRY else "/tmp/india_taxtiming_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
        if MODE == "s2check":
            # Dec 6 2026: full robustness battery for STRATEGY 2 (Rs 2-10 lakh accounts): top 5 of the 200 most-traded stocks by (6m+12m)/vol,
            # keep while in the top 7, strict filter (Nifty 50 AND the average stock above their 100-day averages), daily exit, gold/liquid when out.
            # One account, one fixed trading day a month; measured on 4 single accounts (days 1/6/11/16) unless said.
            # ETF+filter = Nifty 50 ETF with the same strict filter (the Rs <2 lakh pick). Rules fixed BEFORE running:
            # TRUST = HIGH if all 9 CORE checks pass AND >= 10 of 12 SUPPORTING pass; GOOD if <= 1 core fails AND >= 8 supporting pass;
            #         LOW if >= 3 core fail; otherwise MEDIUM.
            # CORE K1 beats ETF+filter per year in >= 5 of 6 periods (1998-02, 2003-07, 2008-12, 2013-17, 2018-22, 2023-26)
            #      K2 both halves (1998-2008, 2009-2026): per year >= ETF+filter + 5 pts, worst fall (worst of the 4 accounts) >= -50%
            #      K3 all 18 start days: every per year >= 18%, every worst fall >= -55%, median worst fall >= -50%
            #      K4 16 neighbours (top 3/4/6/7; 150/250/300 stocks; keep while top 5 / top 10; filter 80/120/150 days; 4 other momentum scores):
            #         >= 13 within 5 pts of base per year with typical worst fall >= -55%, and all 16 beat ETF+filter per year
            #      K5 double trading costs: per year >= ETF+filter + 5 pts
            #      K6 beats >= 95% of 100 random-stock pickers (5 random stocks of the 200 each month, same filter, exit and costs) on per year
            #      K7 monthly return over ETF+filter, 1998-2026: t-stat >= 3.0
            #      K8 deflated Sharpe >= 0.95, counting 500 tries
            #      K9 Rs 2 lakh in real rupees, 3-year windows starting every quarter 1998-2023: median >= 18%/yr, beats ETF+filter in >= 75%, loses money in <= 10%
            # SUPPORTING S1 all fills 2 days late; S2 daily exit 2 days late (each: per year >= base - 4, typical worst fall >= -55%)
            #      S3 beats >= 90% of 100 random-exit-day placebos; S4 beats >= 90% of 100 random-filter-timing placebos (per year / |worst fall|, day-1 account)
            #      S5 100 runs with a random 20% of stocks deleted: 5th percentile per year >= ETF+filter + 5, >= 90% of runs typical worst >= -55%
            #      S6 without its 10 biggest winners ever: per year >= ETF+filter + 3
            #      S7 50 chaos runs, 10% of buys fail (cash stays idle) and 10% of exit days missed: median per year >= base - 3, >= 90% typical worst >= -55%
            #      S8 10 crash windows: typical fall no deeper than the Nifty's in >= 7, and never deeper by more than 15 pts
            #      S9 the 5 WEAKEST stocks instead: per year <= ETF+filter (the ranking must matter)
            #      S10 regression: base matches the Dec 6 size test (27.0%, typical -44.4%, worst -47.8%) and the main bot 31.1% / -43.7%, within 0.3
            #      S11 triple trading costs: per year >= ETF+filter
            #      S12 Rs 3 / 5 / 10 lakh real rupees: each median >= 18%/yr and beats ETF+filter in >= 75% of windows
            S2 = {**S_, "dexit": "weekly" if WKX else True, "N": 5, "uni": 200}; D4 = (1, 6, 11, 16) if not DRY else (1, 6)
            nif = np.cumprod(1 + nr + dv); etf = np.r_[np.ones(START), etf_path(START, D, (1, 6, 11, 16))]
            avg = lambda cs: sum(cs) / len(cs); SHS = []; RES = {}; V = {}; rng_ = np.random.default_rng(77)
            def curves(cfg, days=None, lag=1): return [sleeve(k, lag, cfg)[0] for k in (days or D4)]
            def st(cs, a="1998-01-01", b="2100-01-01"):
                o = [wst(c, a, b) for c in cs]
                return {"per_year": round(float(np.mean([x["per_year"] for x in o])), 1), "worst_typical": round(float(np.median([x["worst_drop"] for x in o])), 1), "worst_worst": round(float(np.min([x["worst_drop"] for x in o])), 1)}
            def shp(cs): SHS.append(sharpe(avg(cs))[0])
            ALL18 = list(range(1, 19)) if not DRY else [1, 6]
            c18 = {k: sleeve(k, 1, S2)[0] for k in ALL18}; base_c = [c18[k] for k in D4]; B = st(base_c); E = wst(etf, "1998-01-01", "2100-01-01"); shp(base_c)
            RES["base"] = B; RES["etf_filter"] = E; RES["nifty_hold"] = wst(nif, "1998-01-01", "2100-01-01"); print("S2 base", B, "etf", E, flush=True)
            RES["years"] = {"strategy": yearly(avg(base_c)), "etf_filter": yearly(etf), "nifty_hold": yearly(nif)}
            # K1 periods, K2 halves
            pr = []
            for a, b in (("1998-01-01", "2002-12-31"), ("2003-01-01", "2007-12-31"), ("2008-01-01", "2012-12-31"), ("2013-01-01", "2017-12-31"), ("2018-01-01", "2022-12-31"), ("2023-01-01", "2100-01-01")):
                s2_ = st(base_c, a, b); e_ = wst(etf, a, b); pr.append({"period": a[:4] + "-" + (b[:4] if b < "2100" else "2026"), "strategy": s2_, "etf_filter": e_, "beats": bool(s2_["per_year"] > e_["per_year"])})
            RES["periods"] = pr; V["K1_beats_etf_in_5_of_6_periods"] = sum(x["beats"] for x in pr) >= 5
            hv = {nm: {"strategy": st(base_c, a, b), "etf_filter": wst(etf, a, b)} for nm, (a, b) in {"1998-2008": ("1998-01-01", "2008-12-31"), "2009-2026": ("2009-01-01", "2100-01-01")}.items()}
            RES["halves"] = hv; V["K2_both_halves"] = all(h["strategy"]["per_year"] >= h["etf_filter"]["per_year"] + 5 and h["strategy"]["worst_worst"] >= -50 for h in hv.values())
            # K3 all 18 start days
            o18 = [wst(c18[k], "1998-01-01", "2100-01-01") for k in ALL18]; py18 = [x["per_year"] for x in o18]; dd18 = [x["worst_drop"] for x in o18]
            RES["18_days"] = {"per_year_min": min(py18), "per_year_mean": round(float(np.mean(py18)), 1), "per_year_max": max(py18), "worst_median": float(np.median(dd18)), "worst_worst": min(dd18), "by_day": {str(k): x for k, x in zip(ALL18, o18)}}
            V["K3_all_18_days"] = min(py18) >= 18 and min(dd18) >= -55 and float(np.median(dd18)) >= -50; print("S2 18 days", RES["18_days"]["per_year_min"], RES["18_days"]["worst_worst"], flush=True)
            # K4 neighbours
            MEM[150] = members(150); MEM[250] = members(250)
            NB = {"top 3": {**S2, "N": 3}, "top 4": {**S2, "N": 4}, "top 6": {**S2, "N": 6}, "top 7": {**S2, "N": 7},
                  "150 most-traded": {**S2, "uni": 150}, "250 most-traded": {**S2, "uni": 250}, "300 most-traded": {**S2, "uni": 300},
                  "keep while in top 5": {**S2, "buf": 1.0}, "keep while in top 10": {**S2, "buf": 2.0},
                  "filter 80 days": {**S2, "filt": ("both", 80)}, "filter 120 days": {**S2, "filt": ("both", 120)}, "filter 150 days": {**S2, "filt": ("both", 150)},
                  "score (3m+6m+12m)/vol": {**S2, "score": "(3m+6m+12m)/vol"}, "score (6m+12m)/60-day vol": {**S2, "score": "(6m+12m)/60-day vol"},
                  "score skipping last month": {**S2, "score": "(6m+12m) skip last month/vol"}, "score 12-1 month/vol": {**S2, "score": "12-1 month/vol (skip last month)"}}
            nb = {}
            for k_, cfg in NB.items():
                cs = curves(cfg); nb[k_] = st(cs); shp(cs); print("S2 NB", k_, nb[k_], flush=True)
            good = [k_ for k_, o in nb.items() if o["per_year"] >= B["per_year"] - 5 and o["worst_typical"] >= -55]
            RES["neighbours"] = nb; RES["neighbours_close"] = len(good); V["K4_neighbours"] = len(good) >= 13 and all(o["per_year"] > E["per_year"] for o in nb.values())
            # K5 / S11 costs
            CMUL[0] = 2.0; dc = st(curves(S2)); CMUL[0] = 3.0; tc = st(curves(S2)); CMUL[0] = 1.0
            RES["double_costs"] = dc; RES["triple_costs"] = tc; V["K5_double_costs"] = dc["per_year"] >= E["per_year"] + 5; V["S11_triple_costs"] = tc["per_year"] >= E["per_year"]
            # S1 / S2 delays
            l2 = st(curves(S2, lag=2)); x2 = st(curves({**S2, "dexit": ("wday", 1) if WKX else "lag2"})); RES["fills_2_days_late"] = l2; RES["exit_2_days_late"] = x2
            V["S1_fills_2_days_late"] = l2["per_year"] >= B["per_year"] - 4 and l2["worst_typical"] >= -55; V["S2_exit_2_days_late"] = x2["per_year"] >= B["per_year"] - 4 and x2["worst_typical"] >= -55
            print("S2 costs/delays", dc, tc, l2, x2, flush=True)
            # K6 random stock pickers
            SC0 = SCV["(6m+12m)/vol (today)"]; fin0 = np.isfinite(SC0); pk = []
            for i in range(100 if not DRY else 3):
                rr = rng_.random(SC0.shape, dtype=np.float32); rr[~fin0] = np.nan; SCV["__rand"] = rr; cs = curves({**S2, "score": "__rand"}); pk.append(st(cs)["per_year"]); shp(cs)
            SCV.pop("__rand", None); rr = None
            RES["random_stock_pickers"] = {"n": len(pk), "median": round(float(np.median(pk)), 1), "p95": round(float(np.percentile(pk, 95)), 1), "best": max(pk), "beats_pct": round(100 * float(np.mean(np.array(pk) < B["per_year"])), 1)}
            V["K6_beats_random_stock_pickers"] = RES["random_stock_pickers"]["beats_pct"] >= 95; print("S2 random stocks", RES["random_stock_pickers"], flush=True)
            # S9 weakest 5
            SCV["__neg"] = -SC0; rv = st(curves({**S2, "score": "__neg"})); SCV.pop("__neg", None); RES["weakest_5_instead"] = rv; V["S9_weakest_5_do_worse"] = rv["per_year"] <= E["per_year"]
            # S3 random exit days, S4 random filter timing (day-1 account)
            DXC[0] = DXC[1] = 0; c1 = sleeve(1, 1, S2)[0]; p_ex = DXC[0] / max(DXC[1], 1); o1 = wst(c1, "1998-01-01", "2100-01-01"); r1 = o1["per_year"] / max(abs(o1["worst_drop"]), 0.1)
            px = []
            for i in range(100 if not DRY else 3):
                RX[500 + i] = rng_.random(D) < p_ex; o = wst(sleeve(1, 1, {**S2, "dexit": ("rand", 500 + i)})[0], "1998-01-01", "2100-01-01"); px.append(o["per_year"] / max(abs(o["worst_drop"]), 0.1))
            mids = sorted(set(MI.tolist())); p_in = float(np.mean([fstate(S_["filt"], m) for m in mstarts if m >= START])); pf = []
            for i in range(100 if not DRY else 3):
                RS[5000 + i] = np.array([True] * (max(mids) + 1)); RS[5000 + i][mids] = rng_.random(len(mids)) < p_in
                c_ = sleeve(1, 1, {**S2, "filt": ("rand", 5000 + i)})[0]; o = wst(c_, "1998-01-01", "2100-01-01"); pf.append(o["per_year"] / max(abs(o["worst_drop"]), 0.1)); SHS.append(sharpe(c_)[0])
            RES["random_exit_days"] = {"n": len(px), "exit_chance_per_day": round(p_ex, 4), "real_ratio": round(r1, 3), "placebo_p90": round(float(np.percentile(px, 90)), 3), "beats_pct": round(100 * float(np.mean(np.array(px) < r1)), 1)}
            RES["random_filter_timing"] = {"n": len(pf), "share_of_months_in": round(p_in, 3), "real_ratio": round(r1, 3), "placebo_p90": round(float(np.percentile(pf, 90)), 3), "beats_pct": round(100 * float(np.mean(np.array(pf) < r1)), 1)}
            V["S3_beats_random_exit_days"] = RES["random_exit_days"]["beats_pct"] >= 90; V["S4_beats_random_filter_timing"] = RES["random_filter_timing"]["beats_pct"] >= 90
            print("S2 placebos", RES["random_exit_days"], RES["random_filter_timing"], flush=True)
            # S5 knock out a random 20% of stocks
            Sn = MEM[200].shape[1]; ko = []
            for i in range(100 if not DRY else 3):
                keep = rng_.random(Sn) >= 0.2; MEM["__ko"] = MEM[200] & keep[None, :]; cs = curves({**S2, "uni": "__ko"}); ko.append(st(cs)); shp(cs)
            MEM.pop("__ko", None); kpy = [x["per_year"] for x in ko]; kwt = [x["worst_typical"] for x in ko]
            RES["random_20pct_stocks_deleted"] = {"n": len(ko), "per_year_p5": round(float(np.percentile(kpy, 5)), 1), "per_year_median": round(float(np.median(kpy)), 1), "worst_typical_p5": round(float(np.percentile(kwt, 5)), 1), "share_worst_ok": round(float(np.mean(np.array(kwt) >= -55)), 3)}
            V["S5_random_stocks_deleted"] = RES["random_20pct_stocks_deleted"]["per_year_p5"] >= E["per_year"] + 5 and RES["random_20pct_stocks_deleted"]["share_worst_ok"] >= 0.9
            # S6 without the 10 biggest winners
            CTR[0] = {}; curves(S2); top = sorted(CTR[0].items(), key=lambda kv: -kv[1])[:10]; CTR[0] = None
            mk_ = np.ones(Sn, bool); mk_[[j for j, _ in top]] = False; MEM["__no10"] = MEM[200] & mk_[None, :]; n10 = st(curves({**S2, "uni": "__no10"})); MEM.pop("__no10", None)
            RES["without_10_biggest_winners"] = {**n10, "removed": [tick[j] for j, _ in top]}; V["S6_without_10_biggest_winners"] = n10["per_year"] >= E["per_year"] + 3
            # S7 chaos: failed buys, missed exit days
            chs = []
            for i in range(50 if not DRY else 2):
                CH[0] = {"rng": np.random.default_rng(900 + i), "buy": 0.10, "exit": 0.10}; chs.append(st(curves(S2)))
            CH[0] = None; cpy = [x["per_year"] for x in chs]; cwt = [x["worst_typical"] for x in chs]
            RES["chaos_failed_buys_missed_exits"] = {"n": len(chs), "per_year_median": round(float(np.median(cpy)), 1), "per_year_min": min(cpy), "worst_typical_min": min(cwt), "share_worst_ok": round(float(np.mean(np.array(cwt) >= -55)), 3)}
            V["S7_chaos_orders"] = float(np.median(cpy)) >= B["per_year"] - 3 and RES["chaos_failed_buys_missed_exits"]["share_worst_ok"] >= 0.9
            print("S2 chaos", RES["random_20pct_stocks_deleted"], RES["without_10_biggest_winners"], RES["chaos_failed_buys_missed_exits"], flush=True)
            # S8 crash windows
            CRW = {"2000-01 tech bust": ("2000-02-01", "2001-09-30"), "May 2004 election": ("2004-04-01", "2004-06-30"), "May-Jul 2006": ("2006-05-01", "2006-07-31"),
                   "2008-09 crisis": ("2008-01-01", "2009-03-31"), "2010-11 slide": ("2010-11-01", "2011-12-31"), "2013 taper": ("2013-05-01", "2013-09-30"),
                   "2015-16 slide": ("2015-03-01", "2016-02-29"), "2018 midcap crash": ("2018-01-01", "2018-12-31"), "2020 Covid": ("2020-01-15", "2020-04-30"),
                   "2024-25 correction": ("2024-09-15", "2025-03-31")}
            crs = {}
            for k_, (a, b) in CRW.items():
                s2_ = st(base_c, a, b); crs[k_] = {"strategy_typical": s2_["worst_typical"], "strategy_worst": s2_["worst_worst"], "nifty": wst(nif, a, b)["worst_drop"]}
            RES["crash_windows"] = crs; nbt = sum(bool(c["strategy_typical"] >= c["nifty"]) for c in crs.values())
            V["S8_crash_windows"] = nbt >= 7 and all(bool(c["strategy_typical"] >= c["nifty"] - 15) for c in crs.values())
            # S10 regression
            mb = ev({"filt": ("nifty+ew", 100)})[0]; RES["regression"] = {"base": B, "expected_base": {"per_year": 27.0, "worst_typical": -44.4, "worst_worst": -47.8}, "main_bot": {"per_year": mb["per_year"], "worst_drop": mb["worst_drop"]}, "expected_main_bot": {"per_year": 31.1, "worst_drop": -43.7}}
            V["S10_regression"] = abs(B["per_year"] - 27.0) <= 0.3 and abs(B["worst_typical"] + 44.4) <= 0.3 and abs(B["worst_worst"] + 47.8) <= 0.3 and abs(mb["per_year"] - 31.1) <= 0.3 and abs(mb["worst_drop"] + 43.7) <= 0.3
            # K7 t-stat over ETF+filter (monthly)
            sel = dates >= pd.Timestamp("1998-01-01")
            ms_ = pd.Series(avg(base_c)[sel], index=dates[sel]).resample("ME").last().pct_change().dropna(); me_ = pd.Series(etf[sel], index=dates[sel]).resample("ME").last().pct_change().dropna()
            ex_ = (ms_ - me_).dropna(); t_ = float(ex_.mean() / ex_.std() * np.sqrt(len(ex_))) if len(ex_) > 2 else float("nan")
            RES["edge_over_etf_filter"] = {"months": int(len(ex_)), "avg_extra_per_month_pct": round(100 * float(ex_.mean()), 2), "t_stat": round(t_, 2), "months_ahead_pct": round(100 * float((ex_ > 0).mean()), 1)}
            V["K7_t_stat"] = bool(t_ >= 3.0)
            # K9 / S12 real rupees, 3-year windows starting every quarter
            wins = []
            for y in range(1998, 2024):
                for mth in (1, 4, 7, 10):
                    a_i = int(np.searchsorted(dates.values, np.datetime64(f"{y}-{mth:02d}-01"))); b_i = min(int(np.searchsorted(dates.values, np.datetime64(f"{y + 3}-{mth:02d}-01"))), D)
                    if b_i - a_i > 600 and a_i >= START: wins.append((f"{y}-{mth:02d}", a_i, b_i))
            if DRY: wins = wins[-3:]
            ew_ = {w_[0]: etf_path(w_[1], w_[2], (1, 6, 11, 16)) for w_ in wins}; RR = {}
            for capR in (200000, 300000, 500000, 1000000):
                rows = []
                for (nm, a_i, b_i) in wins:
                    cap = capR * NLEV[a_i] / NLEV[-1]; yrs = (b_i - a_i) / 248; ey = pyr(ew_[nm], yrs)
                    for k in D4:
                        rc, un = cash_sleeve(k, S2, a_i, b_i, cap, True); rl = pyr(rc, yrs)
                        rows.append({"real": rl, "etf": ey, "mult": rc[-1] / rc[0], "dd": 100 * float((rc / np.maximum.accumulate(rc) - 1).min()), "un": un,
                                     "ideal": pyr(cash_sleeve(k, S2, a_i, b_i, cap, False)[0], yrs) if capR == 200000 else float("nan")})
                rl_ = np.array([r_["real"] for r_ in rows])
                RR[f"Rs {capR:,}"] = {"windows": len(rows), "real_per_year_median": round(float(np.median(rl_)), 1), "real_per_year_p10": round(float(np.percentile(rl_, 10)), 1),
                                      "value_after_3_years_median": int(round(capR * float(np.median([r_["mult"] for r_ in rows])), -2)), "beats_etf_filter_pct": round(100 * float(np.mean([r_["real"] > r_["etf"] for r_ in rows])), 1),
                                      "lost_money_pct": round(100 * float(np.mean(rl_ < 0)), 1), "worst_drop_median": round(float(np.median([r_["dd"] for r_ in rows])), 1), "worst_drop_worst": round(float(min(r_["dd"] for r_ in rows)), 1),
                                      "unspent_pct": round(100 * float(np.mean([r_["un"] for r_ in rows])), 1), "rounding_cost_pts_median": round(float(np.nanmedian([r_["ideal"] - r_["real"] for r_ in rows])), 2) if capR == 200000 else None}
                print("S2 RUPEES", capR, RR[f"Rs {capR:,}"], flush=True)
            RES["real_rupees_quarterly_windows"] = RR; r2 = RR["Rs 200,000"]
            V["K9_rs2_lakh_real"] = r2["real_per_year_median"] >= 18 and r2["beats_etf_filter_pct"] >= 75 and r2["lost_money_pct"] <= 10
            V["S12_rs3_5_10_lakh_real"] = all(RR[k]["real_per_year_median"] >= 18 and RR[k]["beats_etf_filter_pct"] >= 75 for k in ("Rs 300,000", "Rs 500,000", "Rs 1,000,000"))
            # K8 deflated Sharpe (variance taken over every config run here, placebos included = harsher)
            s0, x = sharpe(avg(base_c)); T = len(x); sk = float(pd.Series(x).skew()); ku = float(pd.Series(x).kurt()) + 3; srd = s0 / np.sqrt(248)
            vs = float(np.var(np.array(SHS) / np.sqrt(248), ddof=1)); g_ = 0.5772156649
            def dsr(ntr):
                sr0 = math.sqrt(vs) * ((1 - g_) * ND.inv_cdf(1 - 1 / ntr) + g_ * ND.inv_cdf(1 - 1 / (ntr * math.e)))
                z = (srd - sr0) * math.sqrt(T - 1) / math.sqrt(max(1e-9, 1 - sk * srd + (ku - 1) / 4 * srd ** 2)); return {"sharpe_luck_alone_would_reach": round(sr0 * math.sqrt(248), 2), "prob_real": round(ND.cdf(z), 3)}
            RES["deflated_sharpe"] = {"sharpe": round(s0, 2), "configs_in_variance": len(SHS), **{str(n_): dsr(n_) for n_ in (100, 500, 1000)}}; V["K8_deflated_sharpe"] = RES["deflated_sharpe"]["500"]["prob_real"] >= 0.95
            V = {k: bool(v) for k, v in V.items()}; core = [k for k in V if k.startswith("K")]; sup = [k for k in V if k.startswith("S")]
            cf = sum(not V[k] for k in core); sp = sum(V[k] for k in sup)
            trust = "HIGH" if cf == 0 and sp >= 10 else "GOOD" if cf <= 1 and sp >= 8 else "LOW" if cf >= 3 else "MEDIUM"
            OUT["results"] = RES; OUT["checks"] = V; OUT["verdict"] = {"core_passed": f"{len(core) - cf} of {len(core)}", "supporting_passed": f"{sp} of {len(sup)}", "trust": trust}
            print("S2 CHECKS", json.dumps(V), flush=True); print("S2 VERDICT", OUT["verdict"], flush=True)
            OUT["rules"] = "Fixed before running: HIGH = all 9 core checks AND >= 10 of 12 supporting; GOOD = <= 1 core fail AND >= 8 supporting; LOW = >= 3 core fail; else MEDIUM. Checks as listed in scripts/india_pit.py (mode s2check)."
            OUT["note"] = "Full robustness battery for the India Rs 2-10 lakh pick: top 5 of the 200 most-traded, strict filter, daily exit (Dec 6 2026). NSE data 1998-2026. Research only, not financial advice."
            os.makedirs("data", exist_ok=True); json.dump(OUT, open(("data/india_s2check_weekly.json" if WKX else "data/india_s2check.json") if not DRY else "/tmp/india_s2check_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
        if MODE == "sizegrid":
            # Dec 6 2026: returns by ACCOUNT SIZE (Rs 50k - 20 lakh, today's rupees) for the best small-account ideas, all with the strict filter.
            # Real rupees: whole shares at the close, Rs 18 per sale, 3-year windows starting every January 1998-2024 (includes 2000, 2006, 2008).
            # Rule fixed BEFORE running - recommended setup for a size = the highest real-rupee median among setups whose long-run typical worst fall
            # (1998-2026, ideal shares) is no worse than -45% and whose rounding + fees cost <= 1.5 pts/yr; if none, the Nifty 50 ETF + filter.
            DX = {**S_, "dexit": "weekly" if WKX else True}   # WEEKLY=1: every "daily exit" row below is the Monday-only exit instead
            G = {"Top 5, daily exit": ({**DX, "N": 5}, None), "Top 5 of the 200 most-traded, daily exit": ({**DX, "N": 5, "uni": 200}, None),
                 "Top 10, daily exit": ({**DX, "N": 10}, None), "20 stocks, daily exit": ({**DX, "N": 20}, None),
                 "20 stocks, daily exit, 2 parts": ({**DX, "N": 20}, (1, 11)), "20 stocks, daily exit, 4 parts": ({**DX, "N": 20}, (1, 6, 11, 16)),
                 "20 stocks, no daily exit (current plan)": ({**S_, "N": 20}, None)}
            DAYS = (1, 6, 11, 16) if not DRY else (1, 6)
            LR = {}
            for gn, (cfg, parts) in G.items():
                if parts:
                    c = sum(sleeve(k, 1, cfg)[0] for k in parts) / len(parts); o = wst(c, "1998-01-01", "2100-01-01")
                    LR[gn] = {"per_year": o["per_year"], "worst_drop_typical": o["worst_drop"], "worst_drop_worst": o["worst_drop"]}
                else:
                    one = [wst(sleeve(k, 1, cfg)[0], "1998-01-01", "2100-01-01") for k in DAYS]
                    LR[gn] = {"per_year": round(float(np.mean([o["per_year"] for o in one])), 1), "worst_drop_typical": float(np.median([o["worst_drop"] for o in one])), "worst_drop_worst": min(o["worst_drop"] for o in one)}
                print("GRID LONG", gn, LR[gn], flush=True)
            e = np.r_[np.ones(START), etf_path(START, D, (1, 6, 11, 16))]; o = wst(e, "1998-01-01", "2100-01-01")
            LR["Nifty 50 ETF + filter"] = {"per_year": o["per_year"], "worst_drop_typical": o["worst_drop"], "worst_drop_worst": o["worst_drop"]}
            OUT["long_run_1998_2026_ideal_shares"] = LR
            wins = []
            for y in range(1998, 2025):
                a_i = int(np.searchsorted(dates.values, np.datetime64(f"{y}-01-01"))); b_i = min(int(np.searchsorted(dates.values, np.datetime64(f"{y + 3}-01-01"))), D)
                if b_i - a_i > 300 and a_i >= START: wins.append((y, a_i, b_i))
            if DRY: wins = wins[-3:]
            etfw = {y: etf_path(a_i, b_i, (1, 6, 11, 16)) for (y, a_i, b_i) in wins}
            SIZES = (50000, 100000, 200000, 300000, 500000, 1000000, 2000000); T = {}
            for capR in SIZES:
                row = {}
                ev_ = [etfw[y][-1] / etfw[y][0] for (y, a_i, b_i) in wins]; ey = [pyr(etfw[y], (b_i - a_i) / 248) for (y, a_i, b_i) in wins]
                row["Nifty 50 ETF + filter"] = {"real_per_year_median": round(float(np.median(ey)), 1), "value_after_3_years_median": int(round(capR * float(np.median(ev_)), -2)),
                                                "worst_drop_median_window": round(float(np.median([100 * float((etfw[y] / np.maximum.accumulate(etfw[y]) - 1).min()) for (y, a, b) in wins])), 1),
                                                "losing_windows_pct": round(100 * float(np.mean(np.array(ey) < 0)), 1), "cost_pts_median": 0.0}
                for gn, (cfg, parts) in G.items():
                    rows = []
                    for (y, a_i, b_i) in wins:
                        cap = capR * NLEV[a_i] / NLEV[-1]; yrs = (b_i - a_i) / 248
                        accts = [parts] if parts else [(k,) for k in (1, 6, 11, 16)]
                        for ks in accts:
                            res = [cash_sleeve(k, cfg, a_i, b_i, cap / len(ks), True) for k in ks]; rc = sum(r_[0] for r_ in res)
                            ic = sum(cash_sleeve(k, cfg, a_i, b_i, cap / len(ks), False)[0] for k in ks)
                            rows.append({"real": pyr(rc, yrs), "ideal": pyr(ic, yrs), "mult": rc[-1] / rc[0], "un": float(np.mean([r_[1] for r_ in res])),
                                         "dd": 100 * float((rc / np.maximum.accumulate(rc) - 1).min())})
                    row[gn] = {"real_per_year_median": round(float(np.median([r["real"] for r in rows])), 1), "value_after_3_years_median": int(round(capR * float(np.median([r["mult"] for r in rows])), -2)),
                               "cost_pts_median": round(float(np.median([r["ideal"] - r["real"] for r in rows])), 2), "unspent_pct": round(100 * float(np.mean([r["un"] for r in rows])), 1),
                               "worst_drop_median_window": round(float(np.median([r["dd"] for r in rows])), 1), "worst_drop_worst_window": round(float(min(r["dd"] for r in rows)), 1),
                               "losing_windows_pct": round(100 * float(np.mean([r["real"] < 0 for r in rows])), 1)}
                    print("GRID", capR, gn, json.dumps(row[gn]), flush=True)
                ok_ = [g for g in G if LR[g]["worst_drop_typical"] >= -45 and row[g]["cost_pts_median"] <= 1.5]
                row["recommended"] = max(ok_, key=lambda g: row[g]["real_per_year_median"]) if ok_ else "Nifty 50 ETF + filter"
                T[f"Rs {capR:,}"] = row; print("GRID PICK", capR, row["recommended"], flush=True)
            OUT["by_account_size"] = T
            OUT["rules"] = "Fixed before running: for each size, the pick is the highest real-rupee median among setups with long-run typical worst fall >= -45% and rounding + fees <= 1.5 pts/yr; if none, the Nifty 50 ETF + filter."
            OUT["note"] = "Returns by account size for the India basket's small-account setups (Dec 6 2026). Today's rupees; 3-year windows 1998-2024; whole shares; Rs 18 per sale. Top N by the India basket's own score. Research only, not financial advice."
            os.makedirs("data", exist_ok=True); json.dump(OUT, open(("data/india_sizegrid_weekly.json" if WKX else "data/india_sizegrid.json") if not DRY else "/tmp/india_sizegrid_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
        if MODE == "dexitcheck":
            # Dec 6 2026: is the DAILY EXIT real or luck? Main bot: 20 stocks, 4 parts, strict filter. Daily exit = between reshuffles, if the strict
            # filter turns off, sell everything next day; come back only at a reshuffle. Idea found on the small-account search (Dec 6).
            # Rules fixed BEFORE running - the daily exit is REAL only if ALL hold:
            #  R1 1998-2026: worst drop >= 5 pts smaller than without it, per year >= without - 2;
            #  R2 1998-2008 AND 2009-2026 each: worst drop no worse than without it, per year >= without - 3;
            #  R3 18 single start days: median worst drop >= 5 pts better, mean per year >= without - 3;
            #  R4 filter lengths 80 / 120 / 150 (both indices): worst drop better with the daily exit at every length;
            #  R5 double costs: worst drop better, per year >= without (double costs) - 3;
            #  R6 exit 2 days late: worst drop still >= 3 pts better than without;
            #  R7 beats >= 90% of 100 random-exit placebos (same number of exits, random days; single day-1 account) on per year / |worst drop|.
            DX = {**S_, "dexit": "weekly" if WKX else True}; W = {"1998-2026": ("1998-01-01", "2100-01-01"), "1998-2008": ("1998-01-01", "2008-12-31"), "2009-2026": ("2009-01-01", "2100-01-01"),
                 "2000-2003 tech bust": ("2000-01-01", "2003-04-30"), "May-Sep 2006": ("2006-05-01", "2006-09-30"), "2008": ("2008-01-01", "2008-12-31"), "Feb-Mar 2020": ("2020-02-01", "2020-03-31")}
            def full(cfg):
                DXC[0] = DXC[1] = 0; o, c = ev(cfg); ex = DXC[0] / 4 / ((D - START) / 248)
                return {"windows": {k: wst(c, a, b) for k, (a, b) in W.items()}, "years": yearly(c), "sharpe": o["sharpe"], "after_tax_rough": o["after_tax_rough"],
                        "turnover_per_year": o["turnover_per_year"], "exits_per_year": round(ex, 2)}, c
            R = {}
            R["without daily exit"], c0 = full(S_); R["with daily exit"], c1 = full(DX)
            for k_ in ("without daily exit", "with daily exit"): print("DX", k_, json.dumps(R[k_]["windows"]), "exits/yr", R[k_]["exits_per_year"], flush=True)
            R["with daily exit, liquid only (no gold)"] = full({**DX, "hide": "liquid fund"})[0]
            R["daily exit 2 days late"] = full({**S_, "dexit": ("wday", 1) if WKX else "lag2"})[0]; R["weekly exit (Mondays)"] = full({**S_, "dexit": "weekly"})[0]
            CMUL[0] = 2.0; R["double costs, without"] = full(S_)[0]; R["double costs, with"] = full(DX)[0]; CMUL[0] = 1.0
            for m in (80, 120, 150):
                R[f"filter {m}-day, without"] = full({"filt": ("both", m)})[0]; R[f"filter {m}-day, with"] = full({"filt": ("both", m), "dexit": "weekly" if WKX else True})[0]
            def d18(cfg):
                one = [wst(sleeve(k, 1, cfg)[0], "1998-01-01", "2100-01-01") for k in (range(1, 19) if not DRY else (1, 6))]
                return {"per_year_mean": round(float(np.mean([o["per_year"] for o in one])), 1), "per_year_min": min(o["per_year"] for o in one),
                        "worst_drop_median": float(np.median([o["worst_drop"] for o in one])), "worst_drop_worst": min(o["worst_drop"] for o in one)}
            R["18 days, without"] = d18(S_); R["18 days, with"] = d18(DX); print("DX 18", R["18 days, without"], R["18 days, with"], flush=True)
            DXC[0] = DXC[1] = 0; c1k, _ = sleeve(1, 1, DX); p_ex = DXC[0] / max(DXC[1], 1); o1 = wst(c1k, "1998-01-01", "2100-01-01"); r1 = o1["per_year"] / max(abs(o1["worst_drop"]), 0.1)
            rng_ = np.random.default_rng(31); pl = []
            for i in range(100 if not DRY else 4):
                RX[i] = rng_.random(D) < p_ex; o = wst(sleeve(1, 1, {**S_, "dexit": ("rand", i)})[0], "1998-01-01", "2100-01-01"); pl.append(o["per_year"] / max(abs(o["worst_drop"]), 0.1))
            R["random-exit placebo (day-1 account)"] = {"n": len(pl), "exit_chance_per_day": round(p_ex, 4), "real_ratio": round(r1, 3), "placebo_p50": round(float(np.median(pl)), 3), "placebo_p90": round(float(np.percentile(pl, 90)), 3), "beats_pct": round(100 * float(np.mean(np.array(pl) < r1)), 1)}
            print("DX placebo", R["random-exit placebo (day-1 account)"], flush=True)
            w0, w1 = R["without daily exit"]["windows"], R["with daily exit"]["windows"]
            v = {"R1_whole_period": bool(w1["1998-2026"]["worst_drop"] - w0["1998-2026"]["worst_drop"] >= 5 and w1["1998-2026"]["per_year"] >= w0["1998-2026"]["per_year"] - 2),
                 "R2_both_halves": bool(all(w1[h]["worst_drop"] >= w0[h]["worst_drop"] and w1[h]["per_year"] >= w0[h]["per_year"] - 3 for h in ("1998-2008", "2009-2026"))),
                 "R3_18_days": bool(R["18 days, with"]["worst_drop_median"] - R["18 days, without"]["worst_drop_median"] >= 5 and R["18 days, with"]["per_year_mean"] >= R["18 days, without"]["per_year_mean"] - 3),
                 "R4_neighbours": bool(all(R[f"filter {m}-day, with"]["windows"]["1998-2026"]["worst_drop"] > R[f"filter {m}-day, without"]["windows"]["1998-2026"]["worst_drop"] for m in (80, 120, 150))),
                 "R5_double_costs": bool(R["double costs, with"]["windows"]["1998-2026"]["worst_drop"] > R["double costs, without"]["windows"]["1998-2026"]["worst_drop"] and R["double costs, with"]["windows"]["1998-2026"]["per_year"] >= R["double costs, without"]["windows"]["1998-2026"]["per_year"] - 3),
                 "R6_two_days_late": bool(R["daily exit 2 days late"]["windows"]["1998-2026"]["worst_drop"] - w0["1998-2026"]["worst_drop"] >= 3),
                 "R7_beats_random_exits": bool(R["random-exit placebo (day-1 account)"]["beats_pct"] >= 90)}
            v["daily_exit_is_real"] = all(v.values()); OUT["results"] = R; OUT["verdict"] = v; print("DX VERDICT", v, flush=True)
            OUT["rules"] = "Fixed before running: R1 whole period drop >= 5 pts smaller & per year within 2; R2 both halves drop no worse & per year within 3; R3 18 single days median drop >= 5 pts better & mean within 3; R4 better drop at 80/120/150-day filters; R5 better drop with double costs & per year within 3; R6 still >= 3 pts better when 2 days late; R7 beats >= 90% of 100 random-exit placebos."
            OUT["note"] = "Daily-exit robustness check on the main India basket (20 stocks, 4 parts, strict filter), NSE data 1998-2026 (Dec 6 2026). Research only, not financial advice."
            os.makedirs("data", exist_ok=True); json.dump(OUT, open(("data/india_dexitcheck_weekly.json" if WKX else "data/india_dexitcheck.json") if not DRY else "/tmp/india_dexitcheck_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
        if MODE == "smallacct3":
            # Dec 6 2026: ideas to make SMALL accounts (Rs 50k-3L) work: the top-5 basket beat the Nifty ETF + filter by ~11 pts/yr at Rs 1-2 lakh
            # but one account could typically fall 60%+. Ideas (all strict filter, one reshuffle day a month):
            #  - DAILY EXIT: between reshuffles, if the strict filter turns off, sell everything the next day; come back only at a reshuffle;
            #  - bigger stocks: top 5 picked only from the 200 most-traded;
            #  - top 10 (between 5 and 20);
            #  - MIX: half Nifty 50 ETF + strict filter, half top 5 (no rebalancing inside a 3-year window);
            #  - the Nifty ETF + strict filter with the daily exit too.
            # Rules fixed BEFORE running - an idea WINS at an account size if: (1) its real-rupee median (3-year windows 1998-2024) beats the Nifty
            # ETF + strict filter (4 checks a month) by >= 5 pts/yr; (2) long-run worst fall (median of 4 single-day accounts, 1998-2026) no worse
            # than -45%; (3) whole shares + Rs 18/sale cost <= 1.5 pts/yr with <= 10% unspent.
            S_ = {"filt": ("nifty+ew", 100)}; hrv = HID["gold if trending, else liquid (today)"]; fee_ = 18.0; MEM[200] = members(200)
            ra_nif = nr + dv - 0.0005 / 248
            def wst(curve, a, b):
                c = pd.Series(curve, index=dates); q = c[(c.index >= a) & (c.index <= b)]
                if len(q) < 20: return {"per_year": float("nan"), "worst_drop": float("nan")}
                yrs = len(q) / 248; return {"per_year": round(100 * ((q.iloc[-1] / q.iloc[0]) ** (1 / yrs) - 1), 1), "worst_drop": round(100 * float((q / q.cummax() - 1).min()), 1)}
            def etf_path(a_i, b_i, days, dexit=False):
                parts = []
                for k in days:
                    P = plan(k, 1, 1); state = True; eq = 1.0; cur = np.empty(b_i - a_i)
                    for t in range(a_i, b_i):
                        eq *= 1 + (ra_nif[t] if state else hrv[t])
                        if t in P:
                            s_ = P[t]; new = fstate(("nifty+ew", 100), s_ + 1 if t > s_ else s_)
                            if new != state: eq *= 1 - 0.0025; state = new
                        elif dexit and state and not fstate(("nifty+ew", 100), t): eq *= 1 - 0.0025; state = False
                        cur[t - a_i] = eq
                    parts.append(cur)
                return sum(parts) / len(parts)
            def cash_sleeve(k, cfg, a_i, b_i, cap, integer=True):
                c_ = {**BASE, **cfg}; P = plan(k, 1, 1); sc = SCV[c_["score"]]; Mk = MEM[c_["uni"]]; N = c_["N"]; hr = HID[c_["hide"]]
                ok = Mk & ~glitch & np.isfinite(sc); pos = {}; cash = float(cap); inside = False; fees = 0.0; uns = []; skipped = 0; buys = 0
                curve = np.empty(b_i - a_i)
                def sell(j, t):
                    nonlocal cash, fees
                    v = pos.pop(j); cash += v * (1 - tiered(tvr[t, j])) - (fee_ if integer else 0.0); fees += fee_ if integer else 0.0
                for t in range(a_i, b_i):
                    cash *= 1 + (liq[t] if inside else hr[t]); pos = {j: v * (1 + Rt[t, j]) for j, v in pos.items()}
                    for j in [j for j in pos if not traded[t, j]]: cash += pos.pop(j)
                    if c_["dexit"] and inside and pos and t not in P and (c_["dexit"] != "weekly" or dates[t].weekday() == 0) and not (isinstance(c_["dexit"], tuple) and c_["dexit"][0] == "wday" and dates[t].weekday() != c_["dexit"][1]) and not fstate(c_["filt"], t):   # Dec 7: whole-share sim honours the Monday-only exit
                        for j in [j for j in pos if not lockdn[t, j]]: sell(j, t)
                        inside = False
                    if not inside and pos and t not in P:
                        for j in [j for j in pos if not lockdn[t, j]]: sell(j, t)
                    if t in P:
                        s_ = P[t]; inside = fstate(c_["filt"], s_ + 1 if t > s_ else s_); new = []
                        if inside:
                            okk = ok[s_] & traded[t]
                            if c_["pcap"] is not None: okk = okk & (np.nan_to_num(Cv[s_], nan=1e12) <= c_["pcap"] * NLEV[s_] / NLEV[-1])
                            cand = np.where(okk)[0]; order = tilt_order(cand[np.argsort(-sc[s_, cand])], s_, c_, N, Mk[s_]); rank = {j: r for r, j in enumerate(order)}
                            kept = [j for j in pos if rank.get(j, 1e9) < c_["buf"] * N][:N]; fresh = [j for j in order if j not in kept and not lockup[t, j]]
                            new = kept + fresh[: N - len(kept)]
                        for j in [j for j in pos if j not in new and not lockdn[t, j]]: sell(j, t)
                        eqv = cash + sum(pos.values()); tv_ = eqv / N
                        for j in new:
                            if j in pos: continue
                            cst = tiered(tvr[t, j]); room = min(tv_, cash / (1 + cst))
                            if integer:
                                px = Cv[t, j]
                                if not np.isfinite(px) or px <= 0: continue
                                sh = int(room // px); v = sh * px
                                if sh == 0: skipped += 1
                            else: v = room
                            if v <= 0: continue
                            cash -= v * (1 + cst); pos[j] = v; buys += 1
                        if inside: uns.append(cash / max(cash + sum(pos.values()), 1e-9))
                    curve[t - a_i] = cash + sum(pos.values())
                return curve, fees, (float(np.mean(uns)) if uns else 0.0), skipped, buys
            STOCK = {"top 5": {"N": 5}, "top 5, daily exit": {"N": 5, "dexit": True}, "top 5 of the 200 most-traded": {"N": 5, "uni": 200},
                     "top 5 of the 200 most-traded, daily exit": {"N": 5, "uni": 200, "dexit": True}, "top 10": {"N": 10}, "top 10, daily exit": {"N": 10, "dexit": True},
                     "20 stocks under Rs 1,000, daily exit": {"N": 20, "pcap": 1000, "dexit": True}, "20 stocks, daily exit": {"N": 20, "dexit": True}}
            MIX = {"half Nifty ETF + filter, half top 5": "top 5", "half Nifty ETF + filter, half top 5 with daily exit": "top 5, daily exit"}
            DAYS = (1, 6, 11, 16) if not DRY else (1, 6)
            LR = {}; full = {}
            for sn, sc_ in STOCK.items():
                cs = [sleeve(k, 1, {**S_, **sc_})[0] for k in DAYS]; full[sn] = cs
                one = [wst(c, "1998-01-01", "2100-01-01") for c in cs]
                LR[sn] = {"per_year_avg": round(float(np.mean([o["per_year"] for o in one])), 1), "worst_drop_median": float(np.median([o["worst_drop"] for o in one])), "worst_drop_worst": min(o["worst_drop"] for o in one)}
                print("SA3 LONG", sn, LR[sn], flush=True)
            for mn, base_ in MIX.items():
                one = []
                for i, k in enumerate(DAYS):
                    e = np.r_[np.ones(START), etf_path(START, D, (k,))]; s2 = full[base_][i]
                    re_ = np.r_[0.0, e[1:] / e[:-1] - 1]; rs_ = np.r_[0.0, s2[1:] / s2[:-1] - 1]; m_ = np.cumprod(1 + 0.5 * re_ + 0.5 * rs_)   # daily-rebalanced 50/50 (long run)
                    one.append(wst(m_, "1998-01-01", "2100-01-01"))
                LR[mn] = {"per_year_avg": round(float(np.mean([o["per_year"] for o in one])), 1), "worst_drop_median": float(np.median([o["worst_drop"] for o in one])), "worst_drop_worst": min(o["worst_drop"] for o in one)}
                print("SA3 LONG", mn, LR[mn], flush=True)
            for en, dx in (("Nifty ETF + strict filter (4 checks)", False), ("Nifty ETF + strict filter (4 checks), daily exit", True)):
                e = np.r_[np.ones(START), etf_path(START, D, (1, 6, 11, 16), dx)]; LR[en] = {**wst(e, "1998-01-01", "2100-01-01"), "sharpe": round(sharpe(e)[0], 2)}; print("SA3 LONG", en, LR[en], flush=True)
            OUT["long_run_1998_2026"] = LR
            wins = []
            for y in range(1998, 2025):
                a_i = int(np.searchsorted(dates.values, np.datetime64(f"{y}-01-01"))); b_i = min(int(np.searchsorted(dates.values, np.datetime64(f"{y + 3}-01-01"))), D)
                if b_i - a_i > 300 and a_i >= START: wins.append((y, a_i, b_i))
            if DRY: wins = wins[-3:]
            pyr = lambda c, yrs: 100 * ((c[-1] / c[0]) ** (1 / yrs) - 1) if c[0] > 0 else float("nan")
            etf4 = {y: pyr(etf_path(a_i, b_i, (1, 6, 11, 16)), (b_i - a_i) / 248) for (y, a_i, b_i) in wins}
            etf4x = {y: pyr(etf_path(a_i, b_i, (1, 6, 11, 16), True), (b_i - a_i) / 248) for (y, a_i, b_i) in wins}
            etf_med = round(float(np.median(list(etf4.values()))), 1)
            OUT["nifty_etf_filter_window_median"] = etf_med; OUT["nifty_etf_filter_daily_exit_window_median"] = round(float(np.median(list(etf4x.values()))), 1)
            print("SA3 ETF", etf_med, OUT["nifty_etf_filter_daily_exit_window_median"], flush=True)
            B = {}
            for capR in (50000, 100000, 200000, 300000):
                for sn in list(STOCK) + list(MIX):
                    rows = []
                    for (y, a_i, b_i) in wins:
                        cap = capR * NLEV[a_i] / NLEV[-1]; yrs = (b_i - a_i) / 248
                        for k in (1, 6, 11, 16):
                            if sn in MIX:
                                sc_ = STOCK[MIX[sn]]; rc, fees, un, sk, bu = cash_sleeve(k, {**S_, **sc_}, a_i, b_i, cap / 2, True)
                                ic = cash_sleeve(k, {**S_, **sc_}, a_i, b_i, cap / 2, False)[0]; e = etf_path(a_i, b_i, (k,)) * cap / 2
                                rc = rc + e; ic = ic + e
                            else:
                                sc_ = STOCK[sn]; rc, fees, un, sk, bu = cash_sleeve(k, {**S_, **sc_}, a_i, b_i, cap, True); ic = cash_sleeve(k, {**S_, **sc_}, a_i, b_i, cap, False)[0]
                            rows.append({"real": pyr(rc, yrs), "ideal": pyr(ic, yrs), "un": un, "sk": sk / max(sk + bu, 1), "dd": 100 * float((rc / np.maximum.accumulate(rc) - 1).min()), "vs": pyr(rc, yrs) - etf4[y]})
                    o = {"real_per_year_median": round(float(np.median([r["real"] for r in rows])), 1), "cost_pts_median": round(float(np.median([r["ideal"] - r["real"] for r in rows])), 2),
                         "unspent_pct": round(100 * float(np.mean([r["un"] for r in rows])), 1), "too_expensive_pct": round(100 * float(np.mean([r["sk"] for r in rows])), 1),
                         "vs_nifty_etf_filter_pts_median": round(float(np.median([r["vs"] for r in rows])), 1), "worst_drop_median_window": round(float(np.median([r["dd"] for r in rows])), 1),
                         "worst_drop_worst_window": round(float(min(r["dd"] for r in rows)), 1), "losing_windows_pct": round(100 * float(np.mean([r["real"] < 0 for r in rows])), 1)}
                    lr = LR[sn]; o["wins"] = bool(o["vs_nifty_etf_filter_pts_median"] >= 5 and lr["worst_drop_median"] >= -45 and o["cost_pts_median"] <= 1.5 and o["unspent_pct"] <= 10)
                    B[f"Rs {capR:,} | {sn}"] = o; print("SA3", capR, sn, json.dumps(o), flush=True)
            OUT["real_rupees_3yr_windows_1998_2024"] = B
            OUT["rules"] = "Fixed before running: an idea wins at an account size if its real-rupee median beats the Nifty 50 ETF + strict filter by >= 5 pts/yr, its long-run worst fall (median of 4 single-day accounts, 1998-2026) is no worse than -45%, and whole shares + Rs 18/sale cost <= 1.5 pts/yr with <= 10% unspent."
            OUT["note"] = "Small-account ideas for the India basket (Dec 6 2026): daily exit, bigger stocks, top 10, ETF/top-5 mix. Top N by the India basket's own score (not Frontrunner's rules). Research only, not financial advice."
            os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_smallacct3.json" if not DRY else "/tmp/india_smallacct3_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
        if MODE == "smallacct2":
            # Dec 6 2026: SMALL accounts (Rs 50,000 - 2 lakh, Rs 3 lakh for comparison). Setups, all one part (one reshuffle day a month):
            #  - the 20-stock basket with no price cap, or skipping shares priced above Rs 3,000 / 2,000 / 1,000 (today's rupees);
            #  - concentrated: top 1, 3 or 5 by the SAME India score (not Frontrunner's private rules);
            #  each with the strict crash filter and with no filter.
            # (a) long run 1998-2026, ideal fractional shares, average of 4 single-day accounts (days 1/6/11/16);
            # (b) real rupees: whole shares at the close, Rs 18 per sale, kept stocks not topped up, cash in the liquid fund; capital and price caps in
            #     today's money; 3-year windows starting every January 1998-2024 (includes 2000, 2006, 2008); compared with the same setup using
            #     fractional shares, and with the Nifty 50 ETF + strict filter (4 checks a month) over the same windows.
            # Rules fixed BEFORE running - a setup is worth it at an account size if: (1) whole shares + fees cost <= 1.5 pts/yr (median window) and
            # <= 10% sits unspent; (2) its real-rupee median beats the Nifty ETF + strict filter by >= 3 pts/yr; (3) long-run worst fall (median
            # of the 4 single-day accounts) no worse than -60%.
            S_ = {"filt": ("nifty+ew", 100)}; NF = {"filt": ("none", 0)}
            hrv = HID["gold if trending, else liquid (today)"]; fee_ = 18.0
            def wst(curve, a, b):
                c = pd.Series(curve, index=dates); q = c[(c.index >= a) & (c.index <= b)]
                if len(q) < 20: return {"per_year": float("nan"), "worst_drop": float("nan")}
                yrs = len(q) / 248; return {"per_year": round(100 * ((q.iloc[-1] / q.iloc[0]) ** (1 / yrs) - 1), 1), "worst_drop": round(100 * float((q / q.cummax() - 1).min()), 1)}
            SETUPS = {"20 stocks, no price cap": {"N": 20}, "20 stocks, shares under Rs 3,000": {"N": 20, "pcap": 3000}, "20 stocks, shares under Rs 2,000": {"N": 20, "pcap": 2000},
                      "20 stocks, shares under Rs 1,000": {"N": 20, "pcap": 1000}, "top 5": {"N": 5}, "top 3": {"N": 3}, "top 1": {"N": 1}}
            FL = {"strict filter": S_, "no filter": NF}
            LR = {}
            for sn, sc_ in SETUPS.items():
                for fn, f_ in FL.items():
                    one = [wst(sleeve(k, 1, {**f_, **sc_})[0], "1998-01-01", "2100-01-01") for k in ((1, 6, 11, 16) if not DRY else (1, 6))]
                    LR[f"{sn} | {fn}"] = {"per_year_avg": round(float(np.mean([o["per_year"] for o in one])), 1), "per_year_min": min(o["per_year"] for o in one),
                                          "worst_drop_median": float(np.median([o["worst_drop"] for o in one])), "worst_drop_worst": min(o["worst_drop"] for o in one)}
                    print("SA2 LONG", sn, "|", fn, LR[f"{sn} | {fn}"], flush=True)
            OUT["long_run_1998_2026_ideal_shares"] = LR
            ra_nif = nr + dv - 0.0005 / 248
            def etf_win(a_i, b_i):
                parts = []
                for k in (1, 6, 11, 16):
                    P = plan(k, 1, 1); state = True; eq = 1.0; cur = np.empty(b_i - a_i)
                    for t in range(a_i, b_i):
                        eq *= 1 + (ra_nif[t] if state else hrv[t])
                        if t in P:
                            s_ = P[t]; new = fstate(("nifty+ew", 100), s_ + 1 if t > s_ else s_)
                            if new != state: eq *= 1 - 0.0025; state = new
                        cur[t - a_i] = eq
                    parts.append(cur)
                return sum(parts) / 4
            def cash_sleeve(k, cfg, a_i, b_i, cap, integer=True):
                c_ = {**BASE, **cfg}; P = plan(k, 1, 1); sc = SCV[c_["score"]]; Mk = MEM[c_["uni"]]; N = c_["N"]; hr = HID[c_["hide"]]
                ok = Mk & ~glitch & np.isfinite(sc); pos = {}; cash = float(cap); inside = False; fees = 0.0; uns = []; skipped = 0; buys = 0
                curve = np.empty(b_i - a_i)
                for t in range(a_i, b_i):
                    cash *= 1 + (liq[t] if inside else hr[t]); pos = {j: v * (1 + Rt[t, j]) for j, v in pos.items()}
                    for j in [j for j in pos if not traded[t, j]]: cash += pos.pop(j)
                    if t in P:
                        s_ = P[t]; inside = fstate(c_["filt"], s_ + 1 if t > s_ else s_); new = []
                        if inside:
                            okk = ok[s_] & traded[t]
                            if c_["pcap"] is not None: okk = okk & (np.nan_to_num(Cv[s_], nan=1e12) <= c_["pcap"] * NLEV[s_] / NLEV[-1])
                            cand = np.where(okk)[0]; order = tilt_order(cand[np.argsort(-sc[s_, cand])], s_, c_, N, Mk[s_]); rank = {j: r for r, j in enumerate(order)}
                            kept = [j for j in pos if rank.get(j, 1e9) < c_["buf"] * N][:N]; fresh = [j for j in order if j not in kept and not lockup[t, j]]
                            new = kept + fresh[: N - len(kept)]
                        for j in [j for j in pos if j not in new]:
                            if lockdn[t, j]: continue
                            v = pos.pop(j); cash += v * (1 - tiered(tvr[t, j])) - (fee_ if integer else 0.0); fees += fee_ if integer else 0.0
                        eqv = cash + sum(pos.values()); tv_ = eqv / N
                        for j in new:
                            if j in pos: continue
                            cst = tiered(tvr[t, j]); room = min(tv_, cash / (1 + cst))
                            if integer:
                                px = Cv[t, j]
                                if not np.isfinite(px) or px <= 0: continue
                                sh = int(room // px); v = sh * px
                                if sh == 0: skipped += 1
                            else: v = room
                            if v <= 0: continue
                            cash -= v * (1 + cst); pos[j] = v; buys += 1
                        if inside: uns.append(cash / max(cash + sum(pos.values()), 1e-9))
                    curve[t - a_i] = cash + sum(pos.values())
                return curve, fees, (float(np.mean(uns)) if uns else 0.0), skipped, buys
            wins = []
            for y in range(1998, 2025):
                a_i = int(np.searchsorted(dates.values, np.datetime64(f"{y}-01-01"))); b_i = min(int(np.searchsorted(dates.values, np.datetime64(f"{y + 3}-01-01"))), D)
                if b_i - a_i > 300 and a_i >= START: wins.append((y, a_i, b_i))
            if DRY: wins = wins[-3:]
            pyr = lambda c, yrs: 100 * ((c[-1] / c[0]) ** (1 / yrs) - 1) if c[0] > 0 else float("nan")
            etfw = {y: pyr(etf_win(a_i, b_i), (b_i - a_i) / 248) for (y, a_i, b_i) in wins}
            etf_med = round(float(np.median(list(etfw.values()))), 1); OUT["nifty_etf_strict_filter_window_median"] = etf_med; print("SA2 ETF median", etf_med, flush=True)
            B = {}
            for capR in (50000, 100000, 150000, 200000, 300000):
                for sn, sc_ in SETUPS.items():
                    for fn, f_ in FL.items():
                        rows = []
                        for (y, a_i, b_i) in wins:
                            cap = capR * NLEV[a_i] / NLEV[-1]; yrs = (b_i - a_i) / 248
                            for k in (1, 6, 11, 16):
                                rc, fees, un, sk, bu = cash_sleeve(k, {**f_, **sc_}, a_i, b_i, cap, True)
                                ic = cash_sleeve(k, {**f_, **sc_}, a_i, b_i, cap, False)[0]
                                rows.append({"y": y, "real": pyr(rc, yrs), "ideal": pyr(ic, yrs), "fees": 100 * fees / cap / yrs, "un": un, "sk": sk / max(sk + bu, 1),
                                             "dd": 100 * float((rc / np.maximum.accumulate(rc) - 1).min()), "vs_etf": pyr(rc, yrs) - etfw[y]})
                        gap = [r["ideal"] - r["real"] for r in rows]; lr = LR[f"{sn} | {fn}"]
                        o = {"real_per_year_median": round(float(np.median([r["real"] for r in rows])), 1), "ideal_per_year_median": round(float(np.median([r["ideal"] for r in rows])), 1),
                             "cost_pts_median": round(float(np.median(gap)), 2), "unspent_pct": round(100 * float(np.mean([r["un"] for r in rows])), 1),
                             "too_expensive_pct": round(100 * float(np.mean([r["sk"] for r in rows])), 1), "fees_pct_per_year": round(float(np.mean([r["fees"] for r in rows])), 2),
                             "vs_nifty_etf_filter_pts_median": round(float(np.median([r["vs_etf"] for r in rows])), 1),
                             "worst_drop_median_window": round(float(np.median([r["dd"] for r in rows])), 1), "worst_drop_worst_window": round(float(min(r["dd"] for r in rows)), 1),
                             "losing_windows_pct": round(100 * float(np.mean([r["real"] < 0 for r in rows])), 1)}
                        o["worth_it"] = bool(o["cost_pts_median"] <= 1.5 and o["unspent_pct"] <= 10 and o["vs_nifty_etf_filter_pts_median"] >= 3 and lr["worst_drop_median"] >= -60)
                        B[f"Rs {capR:,} | {sn} | {fn}"] = o; print("SA2", capR, sn, "|", fn, json.dumps(o), flush=True)
            OUT["real_rupees_3yr_windows_1998_2024"] = B
            OUT["rules"] = "Fixed before running: worth it at an account size if whole shares + Rs 18/sale cost <= 1.5 pts/yr (median window) with <= 10% unspent, the real-rupee median beats the Nifty 50 ETF + strict filter by >= 3 pts/yr over the same windows, and the long-run worst fall (median of 4 single-day accounts, 1998-2026) is no worse than -60%."
            OUT["note"] = "Small-account India check (Dec 6 2026): price caps and concentrated top 1/3/5 by the India basket's own score (not Frontrunner's rules). NSE data 1998-2026; capital and caps in today's rupees. Research only, not financial advice."
            os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_smallacct2.json" if not DRY else "/tmp/india_smallacct2_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
        if MODE == "etffilter":
            # Dec 6 2026: the crash filter on ONE fund, for accounts too small for the 20-stock basket. Funds:
            #  (a) Nifty 50 ETF = index daily moves (Sensex before 2007-09-17) + ~1.3%/yr dividends - 0.05%/yr fee;
            #  (b) momentum-index fund (proxy for Nifty200 Momentum 30): top 30 of the 200 most-traded stocks by (6m+12m)/vol, equal weight,
            #      re-picked every 6 months, trading costs in, - 0.4%/yr fee.
            # Filter checked monthly on the previous close, switch next day, 0.25% per switch: none (buy & hold), Nifty-only 100-day, strict
            # (Nifty AND equal-weight 500 above 100-day). 1 check a month (1st trading day) or 4 (days 1/6/11/16, a quarter of the money each).
            # Out of stocks: GOLDBEES if gold is above its 100-day average, else the liquid fund.
            # Rules fixed BEFORE running - the filter is worth using on a fund if, 1998-2026 (4 checks):
            #  (1) worst drop at least 15 pts smaller than buy & hold; (2) per year no more than 2 pts below buy & hold;
            #  (3) in BOTH 1998-2008 and 2009-2026, per year no more than 3 pts below buy & hold;
            #  (4) return / worst-drop beats 90% of 200 random in/out timings with the same share of time invested.
            hrv = HID["gold if trending, else liquid (today)"]
            def wst(curve, a, b):
                c = pd.Series(curve, index=dates); q = c[(c.index >= a) & (c.index <= b)]
                if len(q) < 20: return {"per_year": float("nan"), "worst_drop": float("nan"), "total_pct": float("nan")}
                yrs = len(q) / 248; return {"per_year": round(100 * ((q.iloc[-1] / q.iloc[0]) ** (1 / yrs) - 1), 1), "worst_drop": round(100 * float((q / q.cummax() - 1).min()), 1), "total_pct": round(100 * (q.iloc[-1] / q.iloc[0] - 1), 1)}
            WE = {"1998-2026": ("1998-01-01", "2100-01-01"), "1998-2008": ("1998-01-01", "2008-12-31"), "2009-2026": ("2009-01-01", "2100-01-01"), "2008 calendar year": ("2008-01-01", "2008-12-31"),
                  "2000-2003 tech bust": ("2000-01-01", "2003-04-30"), "2020 covid crash (Feb-Mar)": ("2020-02-01", "2020-03-31")}
            def etf_curve(ra, filt, days, cost=0.0025):
                parts = []
                for k in days:
                    P = plan(k, 1, 1); state = True; eq = 1.0; cur = np.ones(D); sw = 0; ins = []
                    for t in range(START, D):
                        eq *= 1 + (ra[t] if state else hrv[t])
                        if filt is not None and t in P:
                            s_ = P[t]; new = fstate(filt, s_ + 1 if t > s_ else s_)
                            if new != state: eq *= 1 - cost; sw += 1; state = new
                            ins.append(state)
                        cur[t] = eq
                    parts.append((cur, sw, float(np.mean(ins)) if ins else 1.0))
                yrs = (D - START) / 248
                return sum(c for c, _, _ in parts) / len(parts), round(float(np.mean([s for _, s, _ in parts])) / yrs, 2), round(float(np.mean([i for _, _, i in parts])), 3)
            MEM[200] = members(200)
            cm, _ = sleeve(1, 1, {"uni": 200, "N": 30, "every": 6, "filt": ("none", 0)})
            ra_mom = np.r_[0.0, cm[1:] / cm[:-1] - 1] - 0.004 / 248; ra_mom[:START + 1] = 0.0
            ra_nif = nr + dv - 0.0005 / 248
            FUNDS = {"Nifty 50 ETF": ra_nif, "Momentum-index fund (proxy)": ra_mom}
            FILTS = {"buy and hold": None, "Nifty-only filter": ("nifty", 100), "strict filter": ("nifty+ew", 100)}
            R_ = {}
            for fn, ra in FUNDS.items():
                R_[fn] = {}
                for ftn, fl in FILTS.items():
                    for dn, dd_ in (("4 checks a month", (1, 6, 11, 16)), ("1 check a month", (1,))):
                        if fl is None and dn == "1 check a month": continue
                        c, sw, ins = etf_curve(ra, fl, dd_); s_, _ = sharpe(c)
                        nm = ftn if fl is None else f"{ftn}, {dn}"
                        R_[fn][nm] = {"windows": {k: wst(c, a, b) for k, (a, b) in WE.items()}, "sharpe": round(s_, 2), "switches_per_year": sw, "share_invested": ins}
                        print("ETF", fn, "|", nm, json.dumps(R_[fn][nm]["windows"]["1998-2026"]), "sharpe", round(s_, 2), "switches/yr", sw, "invested", ins, flush=True)
            OUT["results"] = R_
            mids = sorted(set(MI.tolist())); rng_ = np.random.default_rng(21); V = {}
            for fn, ra in FUNDS.items():
                st = R_[fn]["strict filter, 4 checks a month"]; bh = R_[fn]["buy and hold"]; p_in = st["share_invested"]; pl = []
                for i in range(200 if not DRY else 5):
                    RS[3000 + i] = np.array([True] * (max(mids) + 1)); RS[3000 + i][mids] = rng_.random(len(mids)) < p_in
                    c, _, _ = etf_curve(ra, ("rand", 3000 + i), (1, 6, 11, 16)); w_ = wst(c, *WE["1998-2026"]); pl.append(w_["per_year"] / max(abs(w_["worst_drop"]), 0.1))
                a_, b_ = st["windows"], bh["windows"]; r_ = a_["1998-2026"]["per_year"] / max(abs(a_["1998-2026"]["worst_drop"]), 0.1)
                v = {"1_drop_15pts_smaller": bool(a_["1998-2026"]["worst_drop"] - b_["1998-2026"]["worst_drop"] >= 15),
                     "2_per_year_within_2pts": bool(a_["1998-2026"]["per_year"] >= b_["1998-2026"]["per_year"] - 2),
                     "3_both_halves_within_3pts": bool(all(a_[h]["per_year"] >= b_[h]["per_year"] - 3 for h in ("1998-2008", "2009-2026"))),
                     "4_beats_90pct_random_timings": bool(np.mean(np.array(pl) < r_) >= 0.9)}
                v["worth_using"] = all(v.values()); v["random_beaten_pct"] = round(100 * float(np.mean(np.array(pl) < r_)), 1); V[fn] = v
                print("ETF VERDICT", fn, v, flush=True)
            OUT["verdict_strict_4_checks"] = V
            # sanity: the real Nifty200 Momentum 30 index / ETFs on Yahoo, if any, vs our proxy
            chk = {}
            for q in ("Nifty200 Momentum 30", "Momentum 30 ETF", "Nifty 500 Momentum 50"):
                try:
                    j = json.loads(get("https://query2.finance.yahoo.com/v1/finance/search?q=" + urllib.parse.quote(q) + "&quotesCount=10&newsCount=0", tries=2))
                    for qq in j.get("quotes", []):
                        sym = qq.get("symbol", "")
                        if sym in chk or not (sym.endswith(".NS") or sym.startswith("^")): continue
                        try:
                            ys = yahoo_live(sym, "2000-01-01"); r_y = ys.pct_change().dropna(); pm = pd.Series(ra_mom, index=dates).reindex(r_y.index).dropna(); r_y = r_y.reindex(pm.index)
                            chk[sym] = {"name": qq.get("longname") or qq.get("shortname"), "first_day": str(ys.index[0].date()), "days": len(ys),
                                        "corr_with_proxy": round(float(np.corrcoef(r_y.values, pm.values)[0, 1]), 2) if len(pm) > 60 else None,
                                        "per_year_real": round(100 * float((1 + r_y).prod() ** (248 / max(len(r_y), 1)) - 1), 1) if len(r_y) > 60 else None,
                                        "per_year_proxy_same_days": round(100 * float((1 + pm).prod() ** (248 / max(len(pm), 1)) - 1), 1) if len(pm) > 60 else None}
                        except Exception as e: chk[sym] = {"error": str(e)[:80]}
                except Exception as e: chk[q] = {"search_error": str(e)[:80]}
            OUT["real_momentum_index_check"] = chk; print("ETF REAL CHECK", json.dumps(chk)[:1500], flush=True)
            OUT["rules"] = "Fixed before running: the filter is worth using on a fund if, over 1998-2026 with 4 checks a month, its worst drop is at least 15 pts smaller than buy & hold, its per-year return is no more than 2 pts below, it is no more than 3 pts below in BOTH 1998-2008 and 2009-2026, and its return/worst-drop beats 90% of 200 random timings."
            OUT["note"] = "Crash filter on a single fund (Dec 6 2026), NSE data 1998-2026; index = Sensex before 2007-09-17. Research only, not financial advice."
            os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_etffilter.json" if not DRY else "/tmp/india_etffilter_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
        if MODE == "smallacct":
            # Dec 6 2026: can a SMALL account (Rs 3 lakh) run the basket? Two parts.
            # A) fewer stocks / fewer parts, ideal fractional shares, 1998-2026: N = 10, 15, 20 with 4 parts, 2 parts (days 1 & 11), 1 part (all 18 days).
            # B) real rupees: whole shares at the raw close, Rs 18 per stock sold (DP Rs 15.34 + GST), kept stocks not topped up, leftover cash in the
            #    liquid fund. Capital in TODAY's money (scaled by the index level, so capital vs share prices matches today). 3-year windows starting
            #    every January 2010-2024; each compared with the same setup using fractional shares and no fixed fee (isolates rounding + fees).
            # Rule fixed before running: a setup is fine for Rs 3 lakh if rounding + fees cost <= 1 pt/yr (median over windows) AND <= 10% of the
            # money sits unspent on average while invested.
            S_ = {"filt": ("nifty+ew", 100)}
            def wst(curve, a, b):
                c = pd.Series(curve, index=dates); q = c[(c.index >= a) & (c.index <= b)]
                yrs = len(q) / 248; return {"per_year": round(100 * ((q.iloc[-1] / q.iloc[0]) ** (1 / yrs) - 1), 1), "worst_drop": round(100 * float((q / q.cummax() - 1).min()), 1)}
            WA = {"1998-2008": ("1998-01-01", "2008-12-31"), "2009-2026": ("2009-01-01", "2100-01-01"), "1998-2026": ("1998-01-01", "2100-01-01")}
            A = {}
            for N in (10, 15, 20):
                cfg = {**S_, "N": N}; _, c4 = ev(cfg); _, c2 = ev(cfg, days=(1, 11))
                one = [wst(sleeve(k, 1, cfg)[0], *WA["1998-2026"]) for k in (range(1, 19) if not DRY else (1, 6))]
                A[f"{N} stocks"] = {"4 parts": {k: wst(c4, *v) for k, v in WA.items()}, "2 parts": {k: wst(c2, *v) for k, v in WA.items()},
                                    "1 part (18 days tried), 1998-2026": {"per_year_avg": round(float(np.mean([o["per_year"] for o in one])), 1), "per_year_min": min(o["per_year"] for o in one),
                                                                          "worst_drop_median": float(np.median([o["worst_drop"] for o in one])), "worst_drop_worst": min(o["worst_drop"] for o in one)}}
                print("SMALL A", N, json.dumps(A[f"{N} stocks"], default=float), flush=True)
            OUT["A_fewer_stocks_and_parts_ideal_shares"] = A
            Cv_ = C.values; nlev = n.values; fee_ = 18.0
            def cash_sleeve(k, cfg, a_i, b_i, cap, integer=True):
                c_ = {**BASE, **cfg}; P = plan(k, 1, 1); sc = SCV[c_["score"]]; Mk = MEM[c_["uni"]]; N = c_["N"]; hr = HID[c_["hide"]]
                ok = Mk & ~glitch & np.isfinite(sc); pos = {}; cash = float(cap); inside = False; fees = 0.0; uns = []; skipped = 0; buys = 0
                curve = np.empty(b_i - a_i)
                for t in range(a_i, b_i):
                    cash *= 1 + (liq[t] if inside else hr[t]); pos = {j: v * (1 + Rt[t, j]) for j, v in pos.items()}
                    for j in [j for j in pos if not traded[t, j]]: cash += pos.pop(j)
                    if t in P:
                        s_ = P[t]; inside = fstate(c_["filt"], s_ + 1 if t > s_ else s_); new = []
                        if inside:
                            okk = ok[s_] & traded[t]; cand = np.where(okk)[0]; order = tilt_order(cand[np.argsort(-sc[s_, cand])], s_, c_, N, Mk[s_]); rank = {j: r for r, j in enumerate(order)}
                            kept = [j for j in pos if rank.get(j, 1e9) < c_["buf"] * N][:N]; fresh = [j for j in order if j not in kept and not lockup[t, j]]
                            new = kept + fresh[: N - len(kept)]
                        for j in [j for j in pos if j not in new]:
                            if lockdn[t, j]: continue
                            v = pos.pop(j); cash += v * (1 - CMUL[0] * tiered(tvr[t, j])) - (fee_ if integer else 0.0); fees += fee_ if integer else 0.0
                        eqv = cash + sum(pos.values()); tv_ = eqv / N
                        for j in new:
                            if j in pos: continue
                            cst = CMUL[0] * tiered(tvr[t, j]); room = min(tv_, cash / (1 + cst))
                            if integer:
                                px = Cv_[t, j]
                                if not np.isfinite(px) or px <= 0: continue
                                sh = int(room // px); v = sh * px
                                if sh == 0: skipped += 1
                            else: v = room
                            if v <= 0: continue
                            cash -= v * (1 + cst); pos[j] = v; buys += 1
                        if inside: uns.append(cash / max(cash + sum(pos.values()), 1e-9))
                    curve[t - a_i] = cash + sum(pos.values())
                return curve, fees, (float(np.mean(uns)) if uns else 0.0), skipped, buys
            SET = {"20 stocks, 4 parts": (20, (1, 6, 11, 16), True), "20 stocks, 2 parts": (20, (1, 11), True), "20 stocks, 1 part": (20, (1, 6, 11, 16), False),
                   "15 stocks, 1 part": (15, (1, 6, 11, 16), False), "10 stocks, 1 part": (10, (1, 6, 11, 16), False)}
            wins = []
            for y in range(2010, 2025):
                a_i = int(np.searchsorted(dates.values, np.datetime64(f"{y}-01-01"))); b_i = min(int(np.searchsorted(dates.values, np.datetime64(f"{y + 3}-01-01"))), D)
                if b_i - a_i > 300: wins.append((y, a_i, b_i))
            if DRY: wins = wins[-3:]
            B = {}
            for capR in (300000, 500000, 1000000):
                for nm, (N, days, split) in SET.items():
                    rows = []
                    for (y, a_i, b_i) in wins:
                        cap = capR * nlev[a_i] / nlev[-1]
                        accts = [days] if split else [(d,) for d in days]
                        for dd_ in accts:
                            res = [cash_sleeve(k, {**S_, "N": N}, a_i, b_i, cap / len(dd_), True) for k in dd_]
                            rc = sum(r_[0] for r_ in res); info = [r_[1:] for r_ in res]
                            ic = sum(cash_sleeve(k, {**S_, "N": N}, a_i, b_i, cap / len(dd_), False)[0] for k in dd_)
                            yrs = (b_i - a_i) / 248; py = lambda c: 100 * ((c[-1] / c[0]) ** (1 / yrs) - 1) if c[0] > 0 else float("nan")
                            rows.append({"start": y, "real": py(rc), "ideal": py(ic), "fees_pct_per_year": 100 * sum(i[0] for i in info) / cap / yrs,
                                         "unspent": float(np.mean([i[1] for i in info])), "skipped_per_buy": sum(i[2] for i in info) / max(sum(i[3] + i[2] for i in info), 1),
                                         "worst_drop": round(100 * float((rc / np.maximum.accumulate(rc) - 1).min()), 1)})
                    gap = [r["ideal"] - r["real"] for r in rows]
                    o = {"windows": len(rows), "real_per_year_median": round(float(np.median([r["real"] for r in rows])), 1),
                         "ideal_per_year_median": round(float(np.median([r["ideal"] for r in rows])), 1),
                         "cost_of_rounding_and_fees_pts_median": round(float(np.median(gap)), 2), "cost_pts_worst_window": round(float(max(gap)), 2),
                         "fees_pct_per_year_avg": round(float(np.mean([r["fees_pct_per_year"] for r in rows])), 2),
                         "unspent_cash_avg_pct": round(100 * float(np.mean([r["unspent"] for r in rows])), 1),
                         "share_of_buys_too_expensive_pct": round(100 * float(np.mean([r["skipped_per_buy"] for r in rows])), 1),
                         "worst_drop_median_window": float(np.median([r["worst_drop"] for r in rows])), "worst_drop_worst_window": float(min(r["worst_drop"] for r in rows))}
                    o["fine_for_this_size"] = bool(o["cost_of_rounding_and_fees_pts_median"] <= 1.0 and o["unspent_cash_avg_pct"] <= 10.0)
                    B[f"Rs {capR // 100000} lakh | {nm}"] = o; print("SMALL B", capR, nm, json.dumps(o, default=float), flush=True)
            OUT["B_real_rupees_3yr_windows_2010_2024"] = B
            OUT["rules"] = "Fixed before running: a setup is fine for an account size if whole shares + Rs 18 per sale cost <= 1 pt/yr (median over 3-year windows) and <= 10% of the money sits unspent on average while invested."
            OUT["note"] = "Small-account check for the India momentum basket, strict crash filter (Dec 6 2026). Part A: NSE data 1998-2026, ideal fractional shares. Part B: whole shares at the close, Rs 18 per sale, capital in today's money. Research only, not financial advice."
            os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_smallacct.json" if not DRY else "/tmp/india_smallacct_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
        if MODE == "deep":
            # Dec 6 2026: the rules were chosen on 2009-2026 data. NSE's archive goes back to Nov 1994, so 1998-2008 is UNSEEN data with the
            # 2000 tech bust, the May 2004 and May 2006 crashes and 2008. Index = Sensex before 2007-09-17 (Nifty after); gold proxy from Dec 2003.
            # Rules fixed BEFORE running - the strict-filter basket 'holds up' on 1998-2008 only if ALL hold:
            #  (1) per year 1998-2008 above the index (+1.3% dividends) over the same years;
            #  (2) worst drop 1998-2008 no worse than -40%;
            #  (3) strict filter's worst drop 1998-2008 smaller than the old Nifty-only filter's;
            #  (4) calendar 2008: loses less than half of what the index lost.
            def wstats(curve, a, b):
                c = pd.Series(curve, index=dates); q = c[(c.index >= a) & (c.index <= b)]
                if len(q) < 30: return None
                yrs = len(q) / 248; return {"per_year": round(100 * ((q.iloc[-1] / q.iloc[0]) ** (1 / yrs) - 1), 1), "worst_drop": round(100 * float((q / q.cummax() - 1).min()), 1), "total_pct": round(100 * (q.iloc[-1] / q.iloc[0] - 1), 1)}
            def yearly(curve):
                c = pd.Series(curve[START - 1:], index=dates[START - 1:]); yr = c.resample("YE").last(); prev = np.r_[c.iloc[0], yr.values[:-1]]
                return {str(k.year): round(100 * (v / p - 1), 1) for k, v, p in zip(yr.index, yr.values, prev)}
            W = {"1998-2008 (unseen)": ("1998-01-01", "2008-12-31"), "2009-2026 (used to pick rules)": ("2009-01-01", "2100-01-01"), "whole 1998-2026": ("1998-01-01", "2100-01-01"),
                 "2000-2003 tech bust": ("2000-01-01", "2003-04-30"), "2008 calendar year": ("2008-01-01", "2008-12-31"), "Jan 2008 - Mar 2009 crash": ("2008-01-01", "2009-03-31"),
                 "May-Jun 2006 crash": ("2006-05-01", "2006-06-30")}
            ncurve = np.cumprod(1 + nr + dv)
            CF = {"strict (gold or liquid)": {"filt": ("nifty+ew", 100), **({"dexit": "weekly"} if WKX else {})}, "strict, liquid only": {"filt": ("nifty+ew", 100), "hide": "liquid fund"},
                  "old Nifty-only filter": {}, "no crash filter": {"filt": ("none", 0)}}
            OUT["data"] = {"first_day": str(dates[0].date()), "test_start": str(dates[START].date()), "last_day": str(dates[-1].date()),
                           "stocks_per_year": {str(y): int(C.loc[str(y)].notna().any().sum()) for y in range(1995, dates[-1].year + 1) if str(y) in C.index.year.astype(str)},
                           "index_note": "Sensex daily moves before 2007-09-17, Nifty 50 after; +1.3%/yr dividends for the benchmark", "gold_note": "no gold before Dec 2003 (liquid); Dec 2003-2008 gold futures x USD/INR less 1%/yr; GOLDBEES from 2009"}
            OUT["index"] = {"windows": {k: wstats(ncurve, a, b) for k, (a, b) in W.items()}, "years": yearly(ncurve)}
            curves = {}
            for nm, cfg in CF.items():
                o, c = ev(cfg); curves[nm] = c
                OUT[nm] = {"summary": o, "windows": {k: wstats(c, a, b) for k, (a, b) in W.items()}, "years": yearly(c)}
                print("DEEP", nm, json.dumps(OUT[nm]["windows"], default=float), flush=True)
            ms = [m for m in mstarts if m >= START]
            OUT["strict_in_or_out_by_month_2007_2009"] = {str(dates[m].date())[:7]: bool(fstate(("nifty+ew", 100), m)) for m in ms if "2007-06-01" <= str(dates[m].date()) <= "2009-12-31"}
            OUT["strict_months_invested_share_1998_2008"] = round(float(np.mean([fstate(("nifty+ew", 100), m) for m in ms if str(dates[m].date()) < "2009-01-01"])), 3)
            def d18w(cfg):
                rows = []
                for k in (range(1, 19) if not DRY else (1, 5)):
                    c, _ = sleeve(k, 1, cfg); rows.append((wstats(c, *W["1998-2008 (unseen)"]), wstats(c, *W["whole 1998-2026"])))
                return {"1998-2008 per_year min / mean / max": [min(r[0]["per_year"] for r in rows), round(float(np.mean([r[0]["per_year"] for r in rows])), 1), max(r[0]["per_year"] for r in rows)],
                        "1998-2008 worst_drop median / worst": [float(np.median([r[0]["worst_drop"] for r in rows])), min(r[0]["worst_drop"] for r in rows)],
                        "whole period worst_drop median / worst": [float(np.median([r[1]["worst_drop"] for r in rows])), min(r[1]["worst_drop"] for r in rows)]}
            OUT["strict_all_18_days"] = d18w(CF["strict (gold or liquid)"]); print("DEEP 18 days", OUT["strict_all_18_days"], flush=True)
            CMUL[0] = 2.0; o2, c2 = ev(CF["strict (gold or liquid)"]); CMUL[0] = 1.0
            OUT["strict_double_costs"] = {k: wstats(c2, a, b) for k, (a, b) in W.items()}
            s_, t_, x_ = OUT["strict (gold or liquid)"]["windows"], OUT["index"]["windows"], OUT["old Nifty-only filter"]["windows"]
            u = "1998-2008 (unseen)"; y8 = "2008 calendar year"
            v = {"1_beats_index_1998_2008": bool(s_[u]["per_year"] > t_[u]["per_year"]), "2_worst_drop_1998_2008_not_below_-40": bool(s_[u]["worst_drop"] >= -40),
                 "3_strict_drop_smaller_than_nifty_only": bool(s_[u]["worst_drop"] > x_[u]["worst_drop"]), "4_2008_loss_under_half_of_index": bool(s_[y8]["total_pct"] > 0.5 * t_[y8]["total_pct"])}
            v["holds_up_on_unseen_years"] = all(v.values()); OUT["verdict"] = v
            OUT["rules"] = "Fixed before running: holds up only if 1998-2008 per year beats the index, worst drop 1998-2008 >= -40%, strict's 1998-2008 worst drop smaller than the Nifty-only filter's, and 2008 loss less than half the index's."
            OUT["note"] = "India momentum basket on NSE's archive back to 1995 (Dec 6 2026). Realistic engine (4 parts, next-day fills, size-based slippage, circuits). Research only, not financial advice."
            print("DEEP VERDICT", v, flush=True)
            os.makedirs("data", exist_ok=True); json.dump(OUT, open(("data/india_deep_weekly.json" if WKX else "data/india_deep.json") if not DRY else "/tmp/india_deep_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
        if MODE in ("guidestats", "deepguide"):
            # Dec 6 2026: plain-language numbers for the India bot guide (strict filter, realistic engine): monthly returns, losing streaks,
            # drawdowns and recovery times, holdings per month, vs Nifty 50 with ~1.3% dividends. Nothing is chosen here. Research only.
            B_ = {"filt": ("nifty+ew", 100)}; o, c = ev(B_)
            def mstats(curve):
                s = pd.Series(curve[START - 1:], index=dates[START - 1:]); m = s.resample("ME").last(); r = m.pct_change().dropna()
                r = r[r.index <= dates[-1]]
                y12 = m.pct_change(12).dropna(); y36 = (m.pct_change(36).dropna() + 1) ** (1 / 3) - 1
                lose = (r < 0).astype(int).values; run_, best_run = 0, 0
                for v in lose: run_ = run_ + 1 if v else 0; best_run = max(best_run, run_)
                dd = s / s.cummax() - 1; spells = []; i = 0; vals = s.values; idx = s.index; peak_i = 0
                while i < len(vals):
                    if vals[i] >= vals[peak_i]: peak_i = i; i += 1; continue
                    j = i; trough = i
                    while j < len(vals) and vals[j] < vals[peak_i]:
                        if vals[j] < vals[trough]: trough = j
                        j += 1
                    spells.append({"peak": str(idx[peak_i].date()), "bottom": str(idx[trough].date()), "drop_pct": round(100 * (vals[trough] / vals[peak_i] - 1), 1),
                                   "recovered": str(idx[j].date()) if j < len(vals) else None,
                                   "months_down": round((idx[trough] - idx[peak_i]).days / 30.44, 1), "months_to_recover_from_bottom": round(((idx[j] if j < len(vals) else idx[-1]) - idx[trough]).days / 30.44, 1),
                                   "months_peak_to_recovery": round(((idx[j] if j < len(vals) else idx[-1]) - idx[peak_i]).days / 30.44, 1)})
                    i = j; peak_i = j if j < len(vals) else peak_i
                big = sorted([x for x in spells if x["drop_pct"] <= -10], key=lambda x: x["drop_pct"])
                return {"months": int(len(r)), "avg_month_pct": round(100 * float(r.mean()), 2), "median_month_pct": round(100 * float(r.median()), 2),
                        "compound_month_pct": round(100 * float((m.iloc[-1] / m.iloc[0]) ** (1 / len(r)) - 1), 2), "positive_months_pct": round(100 * float((r > 0).mean()), 1),
                        "best_month": [str(r.idxmax().date())[:7], round(100 * float(r.max()), 1)], "worst_month": [str(r.idxmin().date())[:7], round(100 * float(r.min()), 1)],
                        "months_down_5pct_or_more": int((r <= -0.05).sum()), "longest_losing_streak_months": int(best_run),
                        "worst_12_months": [str(y12.idxmin().date())[:7], round(100 * float(y12.min()), 1)], "best_12_months": [str(y12.idxmax().date())[:7], round(100 * float(y12.max()), 1)],
                        "share_of_12_month_windows_losing_pct": round(100 * float((y12 < 0).mean()), 1), "worst_3_year_per_year_pct": round(100 * float(y36.min()), 1),
                        "drops_10pct_or_more": big, "years_with_new_high_pct": None}
            OUT["strict"] = {"summary": o, "monthly": mstats(c)}
            ncurve = np.cumprod(1 + nr + dv); OUT["nifty_with_dividends"] = {"summary": summ(ncurve), "monthly": mstats(ncurve)}
            def yearly(curve):
                s = pd.Series(curve[START - 1:], index=dates[START - 1:]); yr = s.resample("YE").last(); prev = np.r_[s.iloc[0], yr.values[:-1]]
                return {str(k.year): round(100 * (v / p - 1), 1) for k, v, p in zip(yr.index, yr.values, prev)}
            OUT["years"] = {"strict": yearly(c), "nifty_with_dividends": yearly(ncurve)}
            hold = {}
            for k in (1, 6, 11, 16):
                REC[0] = []; sleeve(k, 1, B_); hold[k] = REC[0]
            REC[0] = None
            new_names, held_months, inside_n = [], {}, 0
            for k, recs in hold.items():
                prev = set(); start_t = {}
                for t, names in recs:
                    cur = set(names)
                    if cur: new_names.append(len(cur - prev)); inside_n += 1
                    for j in cur - prev: start_t[j] = t
                    for j in prev - cur:
                        if j in start_t: held_months.setdefault(k, []).append((t - start_t.pop(j)) / 21.0)
                    prev = cur
            hm = [x for v in held_months.values() for x in v]
            mends = [i for i in range(START, D - 1) if dates[i].month != dates[i + 1].month]
            distinct = []
            for i in mends:
                u = set()
                for k, recs in hold.items():
                    last = [names for t, names in recs if t <= i]
                    if last: u |= set(last[-1])
                if u: distinct.append(len(u))
            OUT["holdings"] = {"new_buys_per_part_per_reshuffle_avg": round(float(np.mean(new_names)), 1) if new_names else None,
                               "holding_months_median": round(float(np.median(hm)), 1) if hm else None, "holding_months_avg": round(float(np.mean(hm)), 1) if hm else None,
                               "distinct_stocks_when_invested_avg": round(float(np.mean(distinct)), 1) if distinct else None, "distinct_stocks_max": int(max(distinct)) if distinct else None,
                               "note": "4 parts of the money, each holding 20 stocks and reshuffled on its own trading day (1st, 6th, 11th, 16th); parts often share stocks."}
            OUT["note"] = "Numbers for the India bot guide (Dec 6 2026): strict crash filter, realistic engine (4 parts, next-day fills, size-based slippage, circuits, gold-or-liquid parking). Sharpe is above the ~6% liquid-fund rate. Research only, not financial advice."
            print("GUIDE", json.dumps({"summary": o, "monthly": OUT["strict"]["monthly"], "nifty": OUT["nifty_with_dividends"]["monthly"], "holdings": OUT["holdings"]}, default=float)[:6000], flush=True)
            os.makedirs("data", exist_ok=True); json.dump(OUT, open(("data/india_guidestats_deep.json" if MODE == "deepguide" else "data/india_guidestats.json") if not DRY else "/tmp/india_guidestats_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
        if MODE == "filtcheck":
            # Dec 5 2026: should paper bot 13 switch to the stricter crash filter (invested only when BOTH the Nifty and the equal-weight top-500
            # index are above their 100-day averages)? It looked good in BOTH halves of the Dec 4 search, but it was not the pick of that search's
            # rule, so choosing it now uses hindsight -> extra checks. Rules fixed BEFORE running: switch only if ALL hold:
            #  (1) realistic (4 days, next-day fills, slippage, circuits, gold parking): per year >= today's and worst drop >= 3 pts smaller;
            #  (2) all 18 single start days: higher average per year AND smaller median worst drop;
            #  (3) neighbours (both indices at 80 / 120 / 150 days) also beat today's per year with a worst drop no worse (not a lucky 100);
            #  (4) with 2x trading costs it still beats today (also at 2x);
            #  (5) its return per unit of worst drop beats >= 90% of 300 random in/out timings with the same share of months invested.
            # Data starts 2009, so there is no 2008-style crash in the sample. Research only, not financial advice.
            A_, B_ = {}, {"filt": ("nifty+ew", 100)}
            def yearly(curve):
                c = pd.Series(curve[START - 1:], index=dates[START - 1:]); yr = c.resample("YE").last(); prev = np.r_[c.iloc[0], yr.values[:-1]]
                return {str(k.year): round(100 * (v / p - 1), 1) for k, v, p in zip(yr.index, yr.values, prev)}
            def inout(f):
                ms = [m for m in mstarts if m >= START]; st = [fstate(f, m) for m in ms]
                return round(float(np.mean(st)), 3), round(sum(1 for a, b in zip(st, st[1:]) if a != b) / max(1, len(st) / 12), 2)
            R_ = {}
            for nm, cfg in (("today: Nifty 100-day", A_), ("strict: Nifty AND equal-weight 100-day", B_)):
                o, c = ev(cfg); o["years"] = yearly(c); o["months_invested_share"], o["switches_per_year"] = inout(cfg.get("filt", ("nifty", 100))); R_[nm] = (o, c)
                print("FILTCHECK", nm, {k: o[k] for k in ("per_year", "worst_drop", "train_2009_2018", "test_2019_2026", "after_tax_rough", "months_invested_share", "switches_per_year")}, flush=True)
            a, b = R_["today: Nifty 100-day"][0], R_["strict: Nifty AND equal-weight 100-day"][0]
            OUT["realistic"] = {k: v[0] for k, v in R_.items()}
            OUT["share_of_days_above_100d"] = {"nifty": round(float(nmaS[100][START:].mean()), 3), "equal_weight_500": round(float(ewmaS[100][START:].mean()), 3), "both": round(float((nmaS[100] & ewmaS[100])[START:].mean()), 3)}; print("FILTCHECK share above", OUT["share_of_days_above_100d"], flush=True)
            OUT["realistic_liquid_parking"] = {"today": ev({"hide": "liquid fund"})[0], "strict": ev({**B_, "hide": "liquid fund"})[0]}
            def d18(cfg):
                cs_, ds_ = [], []
                for k in (range(1, 19) if not DRY else (1, 5, 10)):
                    c, _ = sleeve(k, 1, cfg); o = summ(c); cs_.append(o["cagr"]); ds_.append(o["dd"])
                return {"per_year_mean": round(float(np.mean(cs_)), 1), "per_year_min": float(min(cs_)), "per_year_max": float(max(cs_)), "worst_drop_median": round(float(np.median(ds_)), 1), "worst_drop_worst": float(min(ds_))}
            OUT["all_18_days"] = {"today": d18(A_), "strict": d18(B_)}; print("FILTCHECK 18 days", OUT["all_18_days"], flush=True)
            OUT["neighbours_both_indices"] = {str(m): ev({"filt": ("both", m)})[0] for m in (80, 100, 120, 150)}
            for m, o in OUT["neighbours_both_indices"].items(): print("FILTCHECK both", m, o["per_year"], o["worst_drop"], flush=True)
            CMUL[0] = 2.0; OUT["double_costs"] = {"today": ev(A_)[0], "strict": ev(B_)[0]}; CMUL[0] = 1.0
            p_in = b["months_invested_share"]; rng_ = np.random.default_rng(11); pl = []
            mids = sorted(set(MI.tolist()))
            for i in range(300 if not DRY else 6):
                RS[i] = dict(zip(mids, (rng_.random(len(mids)) < p_in).tolist())); RS[i] = np.array([RS[i].get(k, True) for k in range(max(mids) + 1)])
                o, _ = ev({"filt": ("rand", i)}); pl.append((o["per_year"], o["worst_drop"]))
            ratio = lambda o: o["per_year"] / max(abs(o["worst_drop"]), 0.1); pr = [py / max(abs(dd), 0.1) for py, dd in pl]
            OUT["random_timing_placebo"] = {"n": len(pl), "months_invested_share": p_in, "per_year_median": round(float(np.median([x for x, _ in pl])), 1), "worst_drop_median": round(float(np.median([y for _, y in pl])), 1),
                                            "ratio_p90": round(float(np.percentile(pr, 90)), 2), "strict_ratio": round(ratio(b), 2), "strict_beats_pct": round(100 * float(np.mean(np.array(pr) < ratio(b))), 1), "today_ratio": round(ratio(a), 2)}
            print("FILTCHECK placebo", OUT["random_timing_placebo"], flush=True)
            d18a, d18b_ = OUT["all_18_days"]["today"], OUT["all_18_days"]["strict"]; dc = OUT["double_costs"]
            v = {"1_realistic": bool(b["per_year"] >= a["per_year"] and b["worst_drop"] >= a["worst_drop"] + 3),
                 "2_all_18_days": bool(d18b_["per_year_mean"] > d18a["per_year_mean"] and d18b_["worst_drop_median"] > d18a["worst_drop_median"]),
                 "3_neighbours": bool(all(o["per_year"] > a["per_year"] and o["worst_drop"] >= a["worst_drop"] for m, o in OUT["neighbours_both_indices"].items() if m != "100")),
                 "4_double_costs": bool(dc["strict"]["per_year"] > dc["today"]["per_year"]), "5_beats_90pct_random_timing": bool(OUT["random_timing_placebo"]["strict_beats_pct"] >= 90)}
            v["switch_paper_bot"] = all(v.values()); OUT["verdict"] = v
            OUT["note"] = "Stricter India crash filter check (Dec 5 2026): Nifty AND equal-weight top-500 both above their 100-day averages vs today's Nifty-only filter. Realistic engine. Research only, not financial advice."
            OUT["rules"] = "switch only if: realistic per year >= today and worst drop >= 3 pts smaller; 18 start days better on average and median worst drop; 80/120/150-day neighbours beat today; still wins at 2x costs; return per unit of worst drop beats 90% of 300 random timings. Data from 2009 only (no 2008 crash)."
            print("FILTCHECK VERDICT", v, flush=True)
            os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_filtcheck.json" if not DRY else "/tmp/india_filtcheck_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
        if MODE == "iima":
            _, lcurve = ev({"hide": "liquid fund"})
            iima_check(dates, START, {"basket (gold/liquid hide, realistic)": bcurve, "basket (liquid hide, realistic)": lcurve}, nr + dv); return
        DIMS = {"score": [{"score": k} for k in SCS if k != BASE["score"]],
                "universe": [{"uni": 300}, {"uni": 750}],
                "stocks": [{"N": 15}, {"N": 25}, {"N": 30}],
                "buffer": [{"buf": 1.0}, {"buf": 2.0}, {"buf": 2.5}],
                "weighting": [{"weight": "inverse vol"}, {"weight": "score"}],
                "market filter": [{"filt": ("nifty", m)} for m in (60, 80, 120, 150, 200)] + [{"filt": ("ew", 100)}, {"filt": ("ew", 200)}, {"filt": ("breadth", 0.5)}, {"filt": ("breadth", 0.4)},
                                  {"filt": ("nifty+ew", 100)}, {"filt": ("nifty|ew", 100)}, {"filt": ("none", 0)}],
                "where to hide": [{"hide": "liquid fund"}, {"hide": "half gold, half liquid"}],
                "skip stocks up >30% last month": [{"rev": 0.30}, {"rev": 0.50}],
                "skip stocks often stuck at circuit": [{"lock": 0.10}, {"lock": 0.05}],
                "reshuffle every": [{"every": 2}, {"every": 3}]}
        OUT["one_at_a_time"] = {}; picks = {}
        for dim, opts in DIMS.items():
            rows = {}
            for cfg in opts:
                o, _ = ev(cfg); lbl = json.dumps(cfg); rows[lbl] = o
                print(f"{dim:34s} {lbl:58s} train {o['train_2009_2018']['cagr']:5.1f}/{o['train_2009_2018']['dd']:6.1f} | all {o['per_year']:5.1f}/{o['worst_drop']:6.1f} | sharpe {o['sharpe']}", flush=True)
            good = {k: v for k, v in rows.items() if okpick(v) and v["train_2009_2018"]["cagr"] > base["train_2009_2018"]["cagr"]}
            best = max(good, key=lambda k: good[k]["train_2009_2018"]["cagr"]) if good else None
            if best: picks[dim] = json.loads(best)
            OUT["one_at_a_time"][dim] = {"options": rows, "picked_on_2009_2018": best}
            print(f"  -> {dim}: {'keep today' if not best else 'PICK ' + best}", flush=True)
        def cfg_of(dims):
            c_ = {}
            for d_ in dims:
                x = dict(picks[d_]); x.update({"filt": tuple(x["filt"])} if "filt" in x else {}); c_.update(x)
            return c_
        # greedy forward combination, judged on 2009-2018 only
        chosen, cur_cfg, cur = [], {}, base
        remaining = list(picks)
        while remaining:
            trial = {}
            for d_ in remaining:
                o, _ = ev(cfg_of(chosen + [d_])); trial[d_] = o
            ok_ = {d_: o for d_, o in trial.items() if okpick(o) and o["train_2009_2018"]["cagr"] > cur["train_2009_2018"]["cagr"] + 0.3}
            if not ok_: break
            d_best = max(ok_, key=lambda d_: ok_[d_]["train_2009_2018"]["cagr"]); chosen.append(d_best); remaining.remove(d_best); cur = ok_[d_best]
            print(f"COMBINE + {d_best}: train {cur['train_2009_2018']}", flush=True)
        final_cfg = cfg_of(chosen); final, fcurve = ev(final_cfg)
        OUT["combination"] = {"changes": {d_: picks[d_] for d_ in chosen}, "realistic": final}
        # once-only checks: 2019-2026 (in 'realistic'), all 18 single days, deflated Sharpe
        def days18(cfg):
            cs_, ds_ = [], []
            for k in (range(1, 19) if not DRY else (1, 5, 10)):
                c, _ = sleeve(k, 1, cfg); o = summ(c); cs_.append(o["cagr"]); ds_.append(o["dd"])
            return {"per_year_mean": round(float(np.mean(cs_)), 1), "per_year_min": float(min(cs_)), "per_year_max": float(max(cs_)), "worst_drop_median": round(float(np.median(ds_)), 1), "worst_drop_worst": float(min(ds_))}
        d18b = days18({}); d18f = days18(final_cfg) if chosen else d18b
        OUT["all_18_days"] = {"today": d18b, "combination": d18f}
        s0, x = sharpe(fcurve); T = len(x); sk = float(pd.Series(x).skew()); ku = float(pd.Series(x).kurt()) + 3; srd = s0 / np.sqrt(248)
        vs = float(np.var(np.array(SH) / np.sqrt(248), ddof=1)); g_ = 0.5772156649
        def dsr(ntr):
            sr0 = math.sqrt(vs) * ((1 - g_) * ND.inv_cdf(1 - 1 / ntr) + g_ * ND.inv_cdf(1 - 1 / (ntr * math.e)))
            z = (srd - sr0) * math.sqrt(T - 1) / math.sqrt(max(1e-9, 1 - sk * srd + (ku - 1) / 4 * srd ** 2)); return {"sharpe_luck_alone_would_reach": round(sr0 * math.sqrt(248), 2), "prob_real": round(ND.cdf(z), 3)}
        OUT["deflated_sharpe"] = {"tries_in_this_search": NTR[0], "earlier_tries_counted": 300, **{str(n_): dsr(n_) for n_ in (NTR[0], NTR[0] + 300, 1000)}}
        beats_test = final["test_2019_2026"]["cagr"] > base["test_2019_2026"]["cagr"]; beats_18 = d18f["per_year_mean"] > d18b["per_year_mean"]; dd_ok = final["worst_drop"] >= base["worst_drop"] - 2
        OUT["verdict"] = {"beats_today_on_2019_2026": bool(beats_test), "beats_today_on_18_day_average": bool(beats_18), "worst_drop_not_worse": bool(dd_ok),
                          "adopt": bool(chosen) and bool(beats_test and beats_18 and dd_ok)}
        print("FINAL", json.dumps({"changes": OUT["combination"]["changes"], "realistic": final, "18 days": d18f, "today 18 days": d18b, "verdict": OUT["verdict"], "dsr": OUT["deflated_sharpe"]}, default=float), flush=True)
        os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_momsearch.json" if not DRY else "/tmp/india_momsearch_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
    if MODE == "momrisk":
        # Ways to cut the momentum basket's worst drop (base = the picked version: top 500, (6m+12m)/vol, 20 stocks, monthly,
        # Nifty-200-day filter at reshuffles, hide in gold-if-trending else liquid).
        Mk = members(500); sc = SC["(6m+12m)/volatility"].values; ok = Mk & ~glitch & np.isfinite(sc)
        nma = {m: (n > n.rolling(m).mean()).shift(1, fill_value=False).values for m in (50, 100, 200)}
        hide_r = np.where(gtr, gr, liq)
        wk = [i for i in range(START, D) if dates[i].weekday() < dates[i - 1].weekday() or (dates[i] - dates[i - 1]).days > 3]
        def mom2(freq="monthly", ma=200, check="rebalance", stop=None, trail=None, ddstop=None, voltgt=None, N=20, cost=0.003):
            rebal = set(months if freq == "monthly" else wk if freq == "weekly" else wk[::2])
            w = {}; entry = {}; peakpx = {}; eq = 1.0; curve = np.ones(D); turn = 0.0; inside = True; peak = 1.0; stopped = False; hist = []
            for t in range(START, D):
                day = sum(wi * Rt[t, j] for j, wi in w.items()); cash = 1 - sum(w.values())
                day += cash * (hide_r[t] if not inside or stopped else liq[t]); eq *= 1 + day; hist.append(day)
                w = {j: wi * (1 + Rt[t, j]) / (1 + day) for j, wi in w.items()}
                for j in list(w):
                    entry[j] *= 1 + Rt[t, j]; peakpx[j] = max(peakpx[j], entry[j])
                    if not traded[t, j] or (stop and entry[j] <= 1 - stop) or (trail and entry[j] <= peakpx[j] * (1 - trail)):
                        eq *= 1 - cost * w[j]; turn += w[j]; w.pop(j)
                peak = max(peak, eq)
                if ddstop and not stopped and eq <= peak * (1 - ddstop):
                    turn += sum(w.values()); eq *= 1 - cost * sum(w.values()); w = {}; stopped = True
                go = t in rebal or (check == "daily" and inside != bool(nma[ma][t]))
                if go:
                    inside = bool(nma[ma][t]); stopped = False if t in rebal else stopped
                    if stopped: peak = eq
                    if inside and not stopped:
                        cand = np.where(ok[t])[0]; order = cand[np.argsort(-sc[t, cand])]; rank = {j: r for r, j in enumerate(order)}
                        kept = [j for j in w if rank.get(j, 1e9) < 1.5 * N][:N]; new = kept + [j for j in order if j not in kept][: N - len(kept)]
                        scale = 1.0
                        if voltgt and len(hist) > 60: rv = float(np.std(hist[-60:]) * np.sqrt(248)); scale = min(1.0, voltgt / max(rv, 1e-6))
                        tgt = {j: scale / N for j in new}
                    else: tgt = {}
                    tv_ = sum(abs(tgt.get(j, 0) - w.get(j, 0)) for j in set(tgt) | set(w)); eq *= 1 - cost * tv_; turn += tv_
                    for j in tgt:
                        if j not in w: entry[j] = 1.0; peakpx[j] = 1.0
                    w = dict(tgt); peak = max(peak, eq) if not stopped else peak
                curve[t] = eq
            o = summ(curve); o["turnover_per_year"] = round(turn / ((D - START) / 248), 1); return o, curve
        V = [("base: monthly reshuffle, 200-day filter at reshuffle (paper bot)", {}),
             ("reshuffle every 2 weeks", dict(freq="biweekly")), ("reshuffle weekly", dict(freq="weekly")),
             ("filter 100-day avg, at reshuffle", dict(ma=100)), ("filter 50-day avg, at reshuffle", dict(ma=50)),
             ("filter 200-day, checked daily", dict(check="daily")), ("filter 100-day, checked daily", dict(check="daily", ma=100)), ("filter 50-day, checked daily", dict(check="daily", ma=50)),
             ("stop-loss: sell a stock -15% from buy", dict(stop=0.15)), ("stop-loss: sell a stock -25% from buy", dict(stop=0.25)),
             ("trailing stop: sell a stock -20% from its high", dict(trail=0.20)), ("trailing stop: -30% from its high", dict(trail=0.30)),
             ("basket stop: all out if basket -15% from its peak (back in next month)", dict(ddstop=0.15)), ("basket stop: -20% from peak", dict(ddstop=0.20)),
             ("volatility target 20% (smaller basket when markets are wild)", dict(voltgt=0.20)), ("volatility target 25%", dict(voltgt=0.25)),
             ("30 stocks instead of 20", dict(N=30)),
             ("combo: 100-day filter daily + volatility target 25%", dict(check="daily", ma=100, voltgt=0.25)),
             ("combo: basket stop -15% + volatility target 25%", dict(ddstop=0.15, voltgt=0.25))]
        OUTR = {"note": "Momentum risk-control variants on survivorship-free NSE data, 2009-2026, 0.30%/side, before tax (after-tax rough)", "built": str(pd.Timestamp.today().date()), "variants": {}, "mix_50_50_with_dip": {}}
        _, dc = dip(); rd = np.r_[0, dc[1:] / dc[:-1] - 1]
        ref, _ = mom(500, "(6m+12m)/volatility", 20, "monthly", "rebalance", "gold or liquid"); chk, _ = mom2()
        print("CHECK base matches the 96-version engine:", ref["cagr"], chk["cagr"], ref["dd"], chk["dd"], flush=True); assert abs(ref["cagr"] - chk["cagr"]) < 0.25, "engine mismatch"
        for lbl, kw in V:
            o, c = mom2(**kw); OUTR["variants"][lbl] = o; pr("RISK " + lbl, o)
            rm = np.r_[0, c[1:] / c[:-1] - 1]; OUTR["mix_50_50_with_dip"][lbl] = summ(np.cumprod(1 + 0.5 * rm + 0.5 * rd))
            m = OUTR["mix_50_50_with_dip"][lbl]; print(f"     50/50 with dip bot: {m['cagr']}%/yr dd {m['dd']} test {m['test_2019_2026']}", flush=True)
        os.makedirs("data", exist_ok=True); json.dump(OUTR, open("data/india_momrisk.json" if not DRY else "/tmp/india_momrisk_dry.json", "w"), indent=1, default=float); print("wrote", flush=True); return
    OUT = {"note": __doc__, "built": str(pd.Timestamp.today().date()), "dry": DRY or None, "stocks": len(tick)}
    bench = summ(np.cumprod(1 + nr + dv)); OUT["nifty50_with_dividends"] = bench; pr("NIFTY 50 (+1.3% dividends)", bench)
    # 1) dip bot variants
    OUT["dip"] = {}; CUR = {}
    for lbl, kw in (("dip bot today (5d, 12%, top 200)", {}), ("dip bot + NSE filters (circuit-locked, low turnover)", dict(filters=True)),
                    ("dip 10-day look-back, 17%", dict(lb=10, th=0.17)), ("dip 10-day, 17% + NSE filters", dict(lb=10, th=0.17, filters=True)),
                    ("dip bot, top 500", dict(k=500)), ("dip bot, 2x costs", dict(cost=0.006))):
        o, c = dip(**kw); OUT["dip"][lbl] = o; CUR[lbl] = c; pr("DIP " + lbl, o)
    # 2) momentum grid
    rows, curves = [], {}
    for k in (200, 500):
        for score in SC:
            for N in (20, 30):
                for freq in ("monthly", "semi-annual"):
                    for filt, hide in (("none", "liquid"), ("rebalance", "liquid"), ("rebalance", "gold or liquid"), ("daily", "gold or liquid")):
                        o, c = mom(k, score, N, freq, filt, hide); rows.append(o); curves[len(rows) - 1] = c
                        pr(f"MOM {o['universe']} {score} N{N} {freq} filter {filt} hide {hide}", o)
    OUT["momentum"] = rows
    pi = max(range(len(rows)), key=lambda i: rows[i]["train_2009_2018"]["cagr"] / max(1, -rows[i]["train_2009_2018"]["dd"]) if rows[i]["crash_filter"] != "none" else -1)
    OUT["momentum_picked_on_2009_2018"] = rows[pi]; pr("PICKED (2009-2018 only) " + json.dumps({k_: rows[pi][k_] for k_ in ('universe', 'score', 'stocks', 'rebalance', 'crash_filter', 'hide_in')}), rows[pi])
    med = lambda key, f: float(np.median([r[key] if not isinstance(r[key], dict) else r[key]["cagr"] for r in rows if f(r)]))
    OUT["momentum_medians"] = {f"{k} | filter {fl}": {"cagr": med("cagr", lambda r: r["universe"] == k and r["crash_filter"] == fl), "dd": med("dd", lambda r: r["universe"] == k and r["crash_filter"] == fl),
                               "test_2019_2026": med("test_2019_2026", lambda r: r["universe"] == k and r["crash_filter"] == fl)} for k in ("top 200", "top 500") for fl in ("none", "rebalance", "daily")}
    for k_, v_ in OUT["momentum_medians"].items(): print("MEDIAN", k_, v_, flush=True)
    # 3) mixes: picked momentum + dip bot
    mc = curves[pi]; dc = CUR["dip bot today (5d, 12%, top 200)"]; rm = np.r_[0, mc[1:] / mc[:-1] - 1]; rd = np.r_[0, dc[1:] / dc[:-1] - 1]
    OUT["mixes"] = {}
    for wm in (0.3, 0.5, 0.7):
        o = summ(np.cumprod(1 + wm * rm + (1 - wm) * rd)); OUT["mixes"][f"{int(wm*100)}% momentum + {int(100-wm*100)}% dip"] = o; pr(f"MIX {int(wm*100)}% momentum + {int(100-wm*100)}% dip", o)
    OUT["correlation_monthly_momentum_vs_dip"] = round(float(pd.Series(mc[START:], index=dates[START:]).resample("ME").last().pct_change().corr(pd.Series(dc[START:], index=dates[START:]).resample("ME").last().pct_change())), 2)
    # 4) Nifty / gold / liquid dual momentum (monthly, best 12-month return, 1% switch buffer)
    lv = np.cumprod(1 + liq); ser = {"nifty": pd.Series(np.cumprod(1 + nr + dv), index=dates), "gold": pd.Series(np.cumprod(1 + gr), index=dates), "liquid": pd.Series(lv, index=dates)}
    rr = {"nifty": nr + dv, "gold": gr, "liquid": liq}; hold = "nifty"; eq = 1.0; curve = np.ones(D); sw = 0
    for t in range(START, D):
        eq *= 1 + rr[hold][t]
        if t in set(months):
            m12 = {a: ser[a].iloc[t] / ser[a].iloc[max(0, t - 252)] - 1 for a in ser}; best = max(m12, key=m12.get)
            if best != hold and m12[best] > m12[hold] + 0.01: eq *= 1 - 0.002; hold = best; sw += 1
        curve[t] = eq
    o = summ(curve); o["switches_per_year"] = round(sw / ((D - START) / 248), 1); OUT["dual_momentum_nifty_gold_liquid"] = o; pr("DUAL MOMENTUM nifty/gold/liquid", o)
    os.makedirs("data", exist_ok=True); json.dump(OUT, open("data/india_pit.json" if not DRY else "/tmp/india_pit_dry.json", "w"), indent=1, default=float); print("wrote", flush=True)
if __name__ == "__main__" and (sys.argv[1:2] or ["run"])[0] == "run": run()
