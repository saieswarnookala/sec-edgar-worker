"""US value + quality backtest (Dec 5 2026). Research only, not financial advice.

Rules FIXED BEFORE RUNNING:
- Universe: S&P 500 members on the formation day (point-in-time, incl. later-delisted names; Johnbrick123/sp500-data),
  minus SIC 6000-6799 (banks, insurers, REITs, other financials).
- Company numbers: SEC XBRL company facts. Only numbers FILED BEFORE the formation day are used (the latest filing known then).
  Ticker -> SEC company id history: SEC financial statement data sets (XBRL instance file names carry the ticker) + today's SEC list.
- Value = EBIT (trailing 12 months) / TEV (market cap + debt + preferred + minority interest - cash). Market cap uses the previous close.
- Main rule: cheapest 20% by EBIT/TEV -> rank by quality (average percentile of gross profit/assets and EBIT/(net working capital + net PP&E))
  -> top 25, at most 6 per sector, equal weight. Junk screen: drop the 5% with the highest accruals ((net income - operating cash flow)/assets)
  and anything with EBIT <= 0 or TEV <= 0.
- Formation: first trading day of May, held 12 months, bought at that day's close. Cost 0.10% per side on traded amounts.
- Variants are CHOSEN on May 2010 - Apr 2018 only: switch from the main rule only if a one-change variant beats main's 2010-2018 per-year
  return by >= 1 pt with a worst drop no more than 2 pts worse.
- Then checked ONCE on May 2018 - Oct 2026 vs SPY, the equal-weight eligible universe, and 1000 random baskets (same size, same universe).
- Worth paper trading only if, on 2018-2026, it beats SPY AND equal weight AND is at or above the 90th percentile of random baskets.
DRY=1: real prices and membership, fake SEC data (tests the code path only)."""
import os, sys, io, json, time, re, gzip, zipfile, urllib.request, urllib.error, urllib.parse
import numpy as np, pandas as pd

DRY = os.environ.get("DRY") == "1"
UA = os.environ.get("SEC_USER_AGENT", "")
if not DRY and not UA: sys.exit("SEC_USER_AGENT is not set")
OUT = "/tmp/us_value_quality_dry.json" if DRY else "data/us_value_quality.json"
REL = "https://github.com/Johnbrick123/sp500-data/releases/download/snapshot-2026-11/"
for f in ["prices.parquet", "membership_intervals.parquet"]:
    if not os.path.exists("/tmp/" + f): urllib.request.urlretrieve(REL + f, "/tmp/" + f)
try:
    import r2cache
except Exception:
    r2cache = None
if DRY: r2cache = None
def log(*a): print(*a, flush=True)
EPOCH = np.datetime64("1970-01-01")
def dnum(s): return int((np.datetime64(str(s)[:10]) - EPOCH).astype(int))
def dstr(n): return str(EPOCH + np.timedelta64(int(n), "D"))

# ---------------------------------------------------------------- prices and membership
px = pd.read_parquet("/tmp/prices.parquet", columns=["date", "ticker", "close", "adj_close", "stock_splits", "source", "volume"])
px["date"] = pd.to_datetime(px.date); px = px[px.date >= "2008-06-01"]
mem = pd.read_parquet("/tmp/membership_intervals.parquet"); mem["start"] = pd.to_datetime(mem.start); mem["end"] = pd.to_datetime(mem.end)
mem = mem[(mem.end.isna() | (mem.end > "2010-04-01")) & (mem.start < "2026-11-01")].copy()
px = px[px.ticker.isin(set(mem.ticker) | {"SPY"})].sort_values(["ticker", "date"])
px = px[~px.duplicated(["ticker", "date"], keep="last")]
# 'close' is split-adjusted to today's shares in Yahoo rows but raw in the other sources (checked on split days) -> rebuild a raw close.
sp = px.stock_splits.fillna(0).where(px.stock_splits.fillna(0) > 0, 1.0)
px["sp"] = sp
suffix = px.groupby("ticker").sp.transform(lambda s: s[::-1].cumprod()[::-1]) / px.sp     # product of splits strictly after each day
px["raw"] = px.close * np.where(px.source == "yahoo", suffix, 1.0)
dates = pd.DatetimeIndex(sorted(px[px.ticker == "SPY"].date.unique())); D = len(dates)
T = sorted(px.ticker.unique()); TI = {t: i for i, t in enumerate(T)}
piv = lambda col: px.pivot(index="date", columns="ticker", values=col).reindex(index=dates, columns=T)
px["dv"] = px.volume * px.close                       # dollar volume (volume and close share the same split basis in every source)
A = piv("adj_close"); RAW = piv("raw"); SPL = piv("sp").fillna(1.0); DVv = piv("dv").values
del px
V = A.notna().values; Af = A.ffill().values; RAWv = RAW.values
CS = np.cumprod(SPL.values, axis=0)                     # cumulative split product (to move share counts between dates)
lastv = np.array([np.where(V[:, j])[0][-1] if V[:, j].any() else D - 1 for j in range(len(T))])
MEMB = np.zeros((D, len(T)), bool)
for t, s, e in mem[["ticker", "start", "end"]].itertuples(index=False):
    if t not in TI: continue
    a = np.searchsorted(dates.values, np.datetime64(s)); b = np.searchsorted(dates.values, np.datetime64(e)) if pd.notna(e) else D
    MEMB[a:b, TI[t]] = True
log("prices", D, "days", dates[0].date(), "->", dates[-1].date(), "| tickers", len(T))

# ---------------------------------------------------------------- SEC access
def sec(url, raw=False, tries=6):
    for a in range(tries):
        try:
            time.sleep(0.12)
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=180) as r:
                b = r.read()
                if r.headers.get("Content-Encoding") == "gzip": b = gzip.decompress(b)
            return b if raw else json.loads(b)
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            time.sleep(min(60, 3 * 2 ** a))
        except Exception:
            time.sleep(3 * (a + 1))
    return None

QS = [f"{y}q{q}" for y in range(2009, 2027) for q in range(1, 5)]
QS = [q for q in QS if "2009q2" <= q <= "2026q3"]
def subtxt(q):
    url = f"https://www.sec.gov/files/dera/data/financial-statement-data-sets/{q}.zip"
    err = None
    try:
        from remotezip import RemoteZip
        for suf in (True, False):
            try:
                time.sleep(0.3)
                with RemoteZip(url, headers={"User-Agent": UA}, support_suffix_range=suf) as z: return z.read("sub.txt")
            except Exception as e: err = e
    except ImportError as e: err = e
    log("  range read failed", q, str(err)[:150], "-> full download")
    b = sec(url, raw=True)
    return zipfile.ZipFile(io.BytesIO(b)).read("sub.txt") if b else None

PRE = re.compile(r"^([a-z][a-z0-9.]*?)[-_](?:19|20)\d{6}")
def load_sub():
    key = "vq/sec_sub_v1.json.gz"
    c = r2cache.load(key) if r2cache else None
    if c and c.get("quarters") == QS: return c
    pref, sic, names, got = {}, {}, {}, []
    for q in QS:
        b = subtxt(q)
        if not b: log("  sub.txt missing", q); continue
        df = pd.read_csv(io.BytesIO(b), sep="\t", dtype=str, usecols=["cik", "name", "sic", "form", "filed", "instance"], encoding="latin-1", on_bad_lines="skip")
        df = df[df.form.str.match(r"^10-[KQ]", na=False)]
        for cik, nm, sc, filed, inst in df[["cik", "name", "sic", "filed", "instance"]].itertuples(index=False):
            fd = int(filed); m = PRE.match(str(inst or "").lower())
            if m:
                k = f"{m.group(1)}|{cik}"; r = pref.get(k)
                pref[k] = [min(r[0], fd), max(r[1], fd), r[2] + 1] if r else [fd, fd, 1]
            if sc and sc == sc: sic.setdefault(cik, {})[fd] = int(float(sc))
            names[cik] = nm
        got.append(q); log("  sub", q, len(df), "filings | prefixes", len(pref))
    sicc = {}
    for cik, d in sic.items():
        rows, last = [], None
        for fd in sorted(d):
            if d[fd] != last: rows.append([fd, d[fd]]); last = d[fd]
        sicc[cik] = rows
    obj = {"quarters": QS if len(got) == len(QS) else got, "got": got, "pref": pref, "sic": sicc, "names": names}
    if r2cache and len(got) == len(QS): r2cache.save(key, obj)
    return obj

WANT_USD = ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet", "SalesRevenueGoodsNet", "RevenueFromContractWithCustomerIncludingAssessedTax",
            "SalesRevenueServicesNet", "CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold", "CostOfServices", "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization",
            "GrossProfit", "OperatingIncomeLoss", "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments", "InterestExpense", "NetIncomeLoss",
            "NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations", "Assets", "AssetsCurrent", "LiabilitiesCurrent",
            "CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "Cash", "ShortTermInvestments", "MarketableSecuritiesCurrent",
            "AvailableForSaleSecuritiesDebtSecuritiesCurrent", "LongTermDebtNoncurrent", "LongTermDebt", "LongTermDebtCurrent", "DebtCurrent", "ShortTermBorrowings", "CommercialPaper",
            "LongTermDebtAndCapitalLeaseObligations", "LongTermDebtAndCapitalLeaseObligationsCurrent", "PreferredStockValue", "MinorityInterest", "PropertyPlantAndEquipmentNet",
            "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization", "StockholdersEquity"]
WANT_SH = ["EntityCommonStockSharesOutstanding", "CommonStockSharesOutstanding", "WeightedAverageNumberOfDilutedSharesOutstanding"]
def facts(cik):
    j = sec(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json")
    if not j: return None
    out = {}
    for tax in ("us-gaap", "dei"):
        for tag, d in ((j.get("facts") or {}).get(tax) or {}).items():
            if tag not in WANT_USD and tag not in WANT_SH: continue
            unit = "shares" if tag in WANT_SH else "USD"
            rows = []
            for x in (d.get("units") or {}).get(unit, []):
                fm = x.get("form") or ""
                if not (fm.startswith("10-K") or fm.startswith("10-Q")) or "filed" not in x or "end" not in x: continue
                e = dnum(x["end"]); s = dnum(x["start"]) if x.get("start") else e
                rows.append((s, e, dnum(x["filed"]), float(x["val"])))
            rows.sort(); keep, prev = [], None
            for s, e, f, v in rows:                       # keep only value changes per period (first filing of each value)
                if prev and prev[0] == s and prev[1] == e and prev[3] == v: continue
                keep.append([s, e, f, v]); prev = (s, e, f, v)
            if keep: out[tag] = keep
    return {"name": j.get("entityName"), "t": out}

# ---------------------------------------------------------------- DRY fake SEC data
def fake_sub(tickers):
    pref, sic = {}, {}
    rng = np.random.default_rng(5)
    for i, t in enumerate(tickers):
        b = t.rsplit("-", 1)[0] if re.search(r"-\d{6}$", t) else t; cik = str(100000 + i)
        pref[f"{b.lower()}|{cik}"] = [20090301, 20261101, 70]; sic[cik] = [[20090301, int(rng.choice([2834, 3674, 7372, 2911, 4911, 6021, 5331, 3711, 2080, 4813, 3560, 6798]))]]
    return {"quarters": QS, "got": QS, "pref": pref, "sic": sic, "names": {c.split("|")[1]: "FAKE " + c.split("|")[0] for c in pref}}
def fake_facts(cik, t):
    rng = np.random.default_rng(int(cik)); j = TI.get(t); out = {}
    base = float(np.nanmedian(RAWv[:, j])) if j is not None and np.isfinite(RAWv[:, j]).any() else 50.0
    sh = rng.uniform(2e8, 3e9); rev = sh * base * rng.uniform(0.3, 1.5); gm = rng.uniform(0.2, 0.7); om = rng.uniform(-0.05, 0.3)
    def add(tag, s, e, f, v): out.setdefault(tag, []).append([dnum(s), dnum(e), dnum(f), float(v)])
    for y in range(2007, 2027):
        g = rng.normal(1.05, 0.1); rev *= g
        q = [rev / 4 * rng.uniform(0.9, 1.1) for _ in range(4)]
        ytd = np.cumsum(q); ends = [f"{y}-03-31", f"{y}-06-30", f"{y}-09-30", f"{y}-12-31"]
        files = [f"{y}-05-05", f"{y}-08-05", f"{y}-11-05", f"{y + 1}-02-20"]
        for k in range(4):
            if dnum(files[k]) > dnum("2026-11-15"): break
            rv, op = ytd[k], ytd[k] * om
            for tag, v in (("Revenues", rv), ("GrossProfit", rv * gm), ("OperatingIncomeLoss", op), ("NetIncomeLoss", op * 0.75), ("NetCashProvidedByUsedInOperatingActivities", op * rng.uniform(0.7, 1.3))):
                add(tag, f"{y}-01-01", ends[k], files[k], v)
                if y > 2007: add(tag, f"{y - 1}-01-01", f"{y - 1}" + ends[k][4:], files[k], v / g)   # comparative (approx.)
            for tag, v in (("Assets", rev * 1.2), ("AssetsCurrent", rev * 0.4), ("LiabilitiesCurrent", rev * 0.3), ("CashAndCashEquivalentsAtCarryingValue", rev * 0.1),
                           ("LongTermDebtNoncurrent", rev * rng.uniform(0, 0.6)), ("PropertyPlantAndEquipmentNet", rev * 0.5), ("StockholdersEquity", rev * 0.5)):
                add(tag, ends[k], ends[k], files[k], v)
            add("EntityCommonStockSharesOutstanding", files[k], files[k], files[k], sh)
    return {"name": "FAKE " + t, "t": out}

# ---------------------------------------------------------------- ticker -> CIK
sub = fake_sub(T) if DRY else load_sub()
log("sub quarters", len(sub["got"]), "of", len(QS), "| prefixes", len(sub["pref"]))
ppref = {}
for k, (a, b, n) in sub["pref"].items():
    p, c = k.split("|"); ppref.setdefault(p, []).append((c, a, b, n))
cur = {} if DRY else {v["ticker"].upper().replace(".", "-"): str(v["cik_str"]) for v in (sec("https://www.sec.gov/files/company_tickers.json") or {}).values()}
CIK, how = {}, {}
for t in T:
    if t == "SPY": continue
    delisted = bool(re.search(r"-\d{6}$", t)); base = t.rsplit("-", 1)[0] if delisted else t
    rows = mem[mem.ticker == t]
    s0 = max(rows.start.min(), pd.Timestamp("2009-06-01")); e0 = pd.Timestamp("2026-11-01") if rows.end.isna().any() else rows.end.max()
    lo, hi = int((s0 - pd.Timedelta(days=400)).strftime("%Y%m%d")), int((e0 + pd.Timedelta(days=120)).strftime("%Y%m%d"))
    b = base.lower(); keys = {b, b.replace("-", ""), b.replace(".", ""), b.split("-")[0], b.split(".")[0]}
    cand = {}
    for k in keys:
        for c, a, z, n in ppref.get(k, []):
            if z >= lo and a <= hi: cand[c] = cand.get(c, 0) + n
    if not delisted and base in cur: cand[cur[base]] = cand.get(cur[base], 0) + 1000
    if cand: CIK[t] = max(cand, key=cand.get); how[t] = "both" if (not delisted and base in cur and len(cand) == 1) else ("today's list" if (not delisted and base in cur and cand[CIK[t]] >= 1000) else "filings")
log("tickers mapped to SEC ids:", len(CIK), "of", len(T) - 1)

# ---------------------------------------------------------------- company facts (cached)
need = sorted(set(CIK.values()))
FC = None if DRY or not r2cache else r2cache.load("vq/facts_v1.json.gz")
FC = FC if isinstance(FC, dict) else {}
miss = [c for c in need if c not in FC]
log("company facts: cached", len(need) - len(miss), "| to download", len(miss))
for i, c in enumerate(miss):
    FC[c] = fake_facts(c, next(t for t, x in CIK.items() if x == c)) if DRY else (facts(c) or {"name": None, "t": {}})
    if i % 100 == 0: log("  facts", i, "/", len(miss))
if miss and r2cache: r2cache.save("vq/facts_v1.json.gz", FC)
NAMES = {c: (FC.get(c) or {}).get("name") for c in need}
TAG = {}
for c in need:
    TAG[c] = {}
    for tag, rows in ((FC.get(c) or {}).get("t") or {}).items():
        a = np.array(sorted(rows, key=lambda r: r[2]), dtype=float)
        TAG[c][tag] = (a[:, 0], a[:, 1], a[:, 2], a[:, 3])
del FC

def inst(c, tags, A, maxage=400):
    """latest balance-sheet value known at day A: (value, period end) from the tag with the most recent period."""
    best = (np.nan, -1)
    for tag in tags:
        x = TAG[c].get(tag)
        if x is None: continue
        s, e, f, v = x; k = np.searchsorted(f, A, "right")
        if k == 0: continue
        e_ = e[:k]; E = e_.max()
        if A - E > maxage or E <= best[1]: continue
        i = np.where(e_ == E)[0][-1]; best = (v[i], E)
    return best
def ttm(c, tags, A):
    """trailing-12-month value known at day A: last fiscal year + this year's year-to-date - last year's same year-to-date."""
    best = (np.nan, -1)
    for tag in tags:
        x = TAG[c].get(tag)
        if x is None: continue
        s, e, f, v = x; k = np.searchsorted(f, A, "right")
        if k == 0: continue
        s, e, v = s[:k], e[:k], v[:k]; dur = e - s
        fy = (dur >= 350) & (dur <= 380)
        if not fy.any(): continue
        E = e[fy].max()
        if A - E > 460: continue
        i = np.where(fy & (e == E))[0][-1]; val, end = v[i], E
        ytd = (s >= E - 4) & (s <= E + 8) & (e > E) & (dur > 70) & (dur < 350)
        if ytd.any():
            Eq = e[ytd].max(); j = np.where(ytd & (e == Eq))[0][-1]; d = dur[j]
            pr = (np.abs(e - (Eq - 364)) <= 8) & (np.abs(dur - d) <= 10) & (e < Eq - 300)
            if pr.any(): m = np.where(pr)[0][-1]; val, end = v[i] + v[j] - v[m], Eq
        if end > best[1]: best = (val, end)
    return best
def lastdur(c, tag, A):
    x = TAG[c].get(tag)
    if x is None: return (np.nan, -1)
    s, e, f, v = x; k = np.searchsorted(f, A, "right")
    if k == 0: return (np.nan, -1)
    E = e[:k].max(); i = np.where(e[:k] == E)[0][-1]; return (v[i], E)

REV = WANT_USD[0:6]; COGS = WANT_USD[6:11]
PRETAX = ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest", "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"]
CASH = ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "Cash"]
STI = ["ShortTermInvestments", "MarketableSecuritiesCurrent", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"]
PPE = ["PropertyPlantAndEquipmentNet", "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization"]
def sicof(c, A):
    rows = sub["sic"].get(c) or []; ymd = int(dstr(A).replace("-", "")); s = None
    for fd, x in rows:
        if fd <= ymd: s = x
    return s if s is not None else (rows[0][1] if rows else None)
def sector(s):
    if s is None: return "Unknown"
    if 6000 <= s <= 6799: return "Financials"
    if 1300 <= s <= 1399 or 2900 <= s <= 2999: return "Energy"
    if 4900 <= s <= 4999: return "Utilities"
    if 2830 <= s <= 2836 or 3840 <= s <= 3851 or 8000 <= s <= 8099 or 5120 <= s <= 5122: return "Health Care"
    if 3570 <= s <= 3579 or 3600 <= s <= 3629 or 3640 <= s <= 3699 or 3800 <= s <= 3839 or 7370 <= s <= 7379: return "Tech"
    if 4800 <= s <= 4899 or 2700 <= s <= 2799 or 7800 <= s <= 7899: return "Communication"
    if s < 1000 or 2000 <= s <= 2199 or 2840 <= s <= 2844 or 5140 <= s <= 5149 or 5400 <= s <= 5499 or s == 5912: return "Staples"
    if 1000 <= s <= 1499 or 2400 <= s <= 2499 or 2600 <= s <= 2699 or 2800 <= s <= 2899 or 3000 <= s <= 3099 or 3200 <= s <= 3399: return "Materials"
    if 2200 <= s <= 2399 or 2500 <= s <= 2599 or 3100 <= s <= 3199 or 3630 <= s <= 3639 or 3710 <= s <= 3716 or 3900 <= s <= 3999 or 5200 <= s <= 5999 or 7000 <= s <= 7299 or 7900 <= s <= 7999: return "Discretionary"
    return "Industrials"

def feats(t, t0):
    """features for ticker t at formation day index t0 (numbers filed before that day, market cap at the previous close)."""
    c = CIK.get(t); j = TI[t]; tp = t0 - 1; A = dnum(dates[t0].date()) - 1
    if c is None: return {"t": t, "cik": None, "ok": False, "why": "no SEC id"}
    r = {"t": t, "cik": c, "sic": sicof(c, A)}; r["sector"] = sector(r["sic"])
    rawp = RAWv[tp, j] if np.isfinite(RAWv[tp, j]) else (RAWv[tp - 1, j] if tp > 0 else np.nan)
    sh, she = inst(c, ["EntityCommonStockSharesOutstanding"], A, maxage=220)
    sh2, she2 = inst(c, ["CommonStockSharesOutstanding"], A, maxage=220)
    sh3, she3 = lastdur(c, "WeightedAverageNumberOfDilutedSharesOutstanding", A)
    alt = sh3 if np.isfinite(sh3) and A - she3 < 220 else sh2
    if not np.isfinite(sh) or (np.isfinite(alt) and sh < 0.6 * alt): sh, she = (sh3, she3) if np.isfinite(sh3) and A - she3 < 220 else (sh2, she2)   # one share class only -> use the total
    if not (np.isfinite(sh) and sh > 0 and np.isfinite(rawp) and rawp > 0): r.update(ok=False, why="no shares or price"); return r
    ke = int(np.searchsorted(dates.values, EPOCH + np.timedelta64(int(she), "D"), "right")) - 1
    sh = sh * (CS[tp, j] / CS[max(ke, 0), j])            # splits between the share-count date and the formation day
    mcap = sh * rawp
    ebit, ee = ttm(c, ["OperatingIncomeLoss"], A)
    if not np.isfinite(ebit):
        pt, _ = ttm(c, PRETAX, A); ie, _ = ttm(c, ["InterestExpense"], A); ebit = pt + (ie if np.isfinite(ie) else 0.0) if np.isfinite(pt) else np.nan
    assets, ea = inst(c, ["Assets"], A)
    g = lambda tags: inst(c, tags, A)
    def at(tags):                                          # balance-sheet value for the same period as total assets (else 0)
        v, e = g(tags); return v if np.isfinite(v) and abs(e - ea) <= 5 else 0.0
    debt = max(at(["LongTermDebtNoncurrent"]) + (at(["DebtCurrent"]) or at(["LongTermDebtCurrent"]) + at(["ShortTermBorrowings"]) + at(["CommercialPaper"])),
               at(["LongTermDebt"]) + at(["ShortTermBorrowings"]) + at(["CommercialPaper"]),
               at(["LongTermDebtAndCapitalLeaseObligations"]) + at(["LongTermDebtAndCapitalLeaseObligationsCurrent"]) + at(["ShortTermBorrowings"]))
    cash = at(CASH) + at(STI)
    tev = mcap + debt + at(["PreferredStockValue"]) + at(["MinorityInterest"]) - cash
    gp, _ = ttm(c, ["GrossProfit"], A)
    if not np.isfinite(gp):
        rv, _ = ttm(c, REV, A); cg, _ = ttm(c, COGS, A); gp = rv - cg if np.isfinite(rv) and np.isfinite(cg) else np.nan
    ni, _ = ttm(c, ["NetIncomeLoss"], A); ocf, _ = ttm(c, ["NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"], A)
    ca, cl, ppe = at(["AssetsCurrent"]), at(["LiabilitiesCurrent"]), at(PPE)
    cap = max(ca - at(CASH) - at(STI) - cl, 0.0) + ppe
    ok = np.isfinite(ebit) and np.isfinite(assets) and assets > 0 and mcap > 3e8 and mcap < 6e12
    r.update(ok=bool(ok), why="" if ok else "missing EBIT/assets or odd market cap", mcap=mcap, tev=tev, ebit=ebit, assets=assets, debt=debt, cash=cash,
             ebit_tev=ebit / tev if ok and tev > 0 else np.nan, gpa=gp / assets if ok and np.isfinite(gp) else np.nan,
             roc=ebit / max(cap, 0.05 * assets) if ok else np.nan, accr=(ni - ocf) / assets if ok and np.isfinite(ni) and np.isfinite(ocf) else np.nan,
             ebit_age=int(A - ee) if ee > 0 else None)
    return r

# ---------------------------------------------------------------- formations and tables
def fday(y, m): return int(np.searchsorted(dates.values, np.datetime64(f"{y}-{m:02d}-01")))
TAB, COV = {}, {}
def table(t0):
    if t0 in TAB: return TAB[t0]
    rows = []; seen = set()
    mem_t = [T[j] for j in np.where(MEMB[t0] & V[max(0, t0 - 5):t0 + 1].any(0))[0] if T[j] != "SPY"]
    for t in mem_t:
        r = feats(t, t0)
        if r.get("cik") and r["cik"] in seen: r.update(ok=False, why="second share class")
        if r.get("cik"): seen.add(r["cik"])
        rows.append(r)
    df = pd.DataFrame(rows).set_index("t")
    fin = df.get("sector", pd.Series(index=df.index, dtype=object)) == "Financials"
    COV[str(dates[t0].date())] = {"members": len(df), "financials": int(fin.sum()), "mapped": int(df.cik.notna().sum()),
                                  "scorable_ex_fin": int((df.ok & ~fin).sum()), "ex_fin": int((~fin).sum())}
    df["elig"] = df.ok & ~fin
    e = df[df.elig]
    df["q_gpa"] = e.gpa.rank(pct=True); df["q_roc"] = e.roc.rank(pct=True)
    df["accr_hi"] = e.accr >= e.accr.quantile(0.95)
    TAB[t0] = df; return df

def pick(df, cut=0.2, qual="gpa+roc", N=25, cap=6, accr=True):
    e = df[df.elig & (df.ebit > 0) & (df.tev > 0)]
    if accr: e = e[~e.accr_hi.fillna(False).astype(bool)]
    if e.empty: return []
    cheap = e[e.ebit_tev >= e.ebit_tev.quantile(1 - cut)]
    if qual == "none": sc = cheap.ebit_tev
    else:
        parts = [cheap.q_gpa.fillna(0.5)] if qual in ("gpa", "gpa+roc") else []
        parts += [cheap.q_roc.fillna(0.5)] if qual in ("roc", "gpa+roc") else []
        sc = sum(parts) / len(parts)
    out, per = [], {}
    for t in sc.sort_values(ascending=False).index:
        s = df.at[t, "sector"]
        if per.get(s, 0) >= cap: continue
        out.append(t); per[s] = per.get(s, 0) + 1
        if len(out) == N: break
    return out

COST = 0.001
def sim(month=5, years=range(2010, 2027), rule=None, names_fn=None):
    """daily curve: rebalance once a year in `month`, equal weight, 0.10% per side on traded amounts, delisted names keep their last price."""
    fs = [fday(y, month) for y in years]; fs = [f for f in fs if 0 < f < D - 5]
    curve = np.full(D, np.nan); eq = 1.0; w_old = {}; picks = {}
    for k, t0 in enumerate(fs):
        t1 = fs[k + 1] if k + 1 < len(fs) else D - 1
        df = table(t0); names = names_fn(df, t0) if names_fn else pick(df, **(rule or {}))
        if not names: names = ["SPY"]
        picks[str(dates[t0].date())] = names
        tgt = {t: 1 / len(names) for t in names}
        eq *= 1 - COST * sum(abs(tgt.get(t, 0) - w_old.get(t, 0)) for t in set(tgt) | set(w_old))
        idx = [TI[t] for t in names]; base = Af[t0, idx]
        path = (Af[t0:t1 + 1, idx] / base).mean(1)
        curve[t0:t1 + 1] = eq * path
        endv = Af[t1, idx] / base; eq *= path[-1]; w_old = {t: endv[i] / endv.sum() for i, t in enumerate(names)}
    return pd.Series(curve, index=dates).dropna(), picks

def stats(c, a=None, b=None):
    c = c[(c.index >= (a or c.index[0])) & (c.index <= (b or c.index[-1]))]
    if len(c) < 30: return None
    yrs = (c.index[-1] - c.index[0]).days / 365.25; r = c.pct_change().dropna()
    yr = c.resample("YE").last(); g = yr.pct_change(); g.iloc[0] = yr.iloc[0] / c.iloc[0] - 1
    return {"per_year": round(100 * ((c.iloc[-1] / c.iloc[0]) ** (1 / yrs) - 1), 1), "worst_drop": round(100 * float((c / c.cummax() - 1).min()), 1),
            "sharpe": round(float(r.mean() / r.std() * np.sqrt(252)), 2), "worst_year": round(100 * float(g.min()), 1), "from": str(c.index[0].date()), "to": str(c.index[-1].date())}
TR = ("2010-05-01", "2018-05-01"); TE = ("2018-05-01", "2026-12-31")
def three(c): return {"train_2010_2018": stats(c, *TR), "test_2018_2026": stats(c, *TE), "all": stats(c)}

STM_NOTE = "US short-term momentum with the paper's turnover (volume / shares outstanding from SEC filings), point-in-time S&P 500, 2010-2026. Choose on 2010-2017, check once on 2018-2026. Research only, not financial advice."
if os.environ.get("MODE") == "stmom":
    # Dec 5 2026: SHORT-TERM MOMENTUM with the paper's own turnover (Medhat & Schmeling 2022): turnover = traded shares / shares outstanding
    # (here: 21-day average dollar volume / market cap, shares from SEC filings known at the time). The Nov 24 test used a 60-day dollar-volume
    # proxy (it picks mega caps) and failed; this is the proper definition. Research only, not financial advice.
    # Rules fixed BEFORE running: month-end; signal on the day BEFORE the last trading day; buy at the last day's close; hold one month.
    # Universe: point-in-time S&P 500, price >= $5, SEC shares known. Choose (turnover cut 20%/30%) x (10/20 stocks) on 2010-2017 formations,
    # check ONCE on 2018-2026. Pass (report's pre-set bar): beats equal-weight S&P by >= 2 pts/yr net, beats >= 95% of 1000 random baskets
    # from the same turnover bucket, worst drop <= 1.2x equal weight's, and monthly correlation with the dip bot <= 0.2 (as stated; also shown).
    def shares_at(t, j, tk):
        c = CIK.get(tk)
        if c is None: return np.nan
        A_ = dnum(dates[t].date())
        sh, she = inst(c, ["EntityCommonStockSharesOutstanding"], A_, maxage=220); sh2, she2 = inst(c, ["CommonStockSharesOutstanding"], A_, maxage=220)
        sh3, she3 = lastdur(c, "WeightedAverageNumberOfDilutedSharesOutstanding", A_)
        alt = sh3 if np.isfinite(sh3) and A_ - she3 < 220 else sh2
        if not np.isfinite(sh) or (np.isfinite(alt) and sh < 0.6 * alt): sh, she = (sh3, she3) if np.isfinite(sh3) and A_ - she3 < 220 else (sh2, she2)
        if not (np.isfinite(sh) and sh > 0): return np.nan
        ke = int(np.searchsorted(dates.values, EPOCH + np.timedelta64(int(she), "D"), "right")) - 1
        return sh * (CS[t, j] / CS[max(ke, 0), j])
    ME = [t for t in range(fday(2010, 1), D - 1) if dates[t].month != dates[t + 1].month]
    COST = float(os.environ.get("COST", "0.001"))
    TURN, R21, ELIG, DV60 = {}, {}, {}, {}
    seen_cik = {}
    for t in ME:
        s_ = t - 1; members = [j for j in np.where(MEMB[t] & V[t])[0] if T[j] != "SPY"]
        tu, rr, dv6 = {}, {}, {}
        for j in members:
            tk = T[j]; raw = RAWv[s_, j]
            if not (np.isfinite(raw) and raw >= 5 and np.isfinite(Af[s_ - 21, j]) and Af[s_ - 21, j] > 0): continue
            c = CIK.get(tk)
            if c is not None and seen_cik.get((t, c)) is not None: continue          # one share class per company
            if c is not None: seen_cik[(t, c)] = tk
            rr[j] = Af[s_, j] / Af[s_ - 21, j] - 1
            dv = np.nanmean(DVv[s_ - 20:s_ + 1, j]); dv6[j] = np.nanmean(DVv[max(0, s_ - 59):s_ + 1, j])
            sh = shares_at(s_, j, tk)
            if np.isfinite(sh) and sh > 0 and np.isfinite(dv): tu[j] = dv / (sh * raw)
        TURN[t], R21[t], ELIG[t], DV60[t] = tu, rr, members, dv6
    cov = [len(TURN[t]) / max(1, len(R21[t])) for t in ME]
    log("short-term momentum: months", len(ME), "| share of names with SEC turnover: min", round(min(cov), 3), "median", round(float(np.median(cov)), 3))
    def pick(t, cut=0.3, N=10, how="turnover"):
        if how == "turnover": base = TURN[t]
        elif how == "dollar volume (Nov 24 proxy)": base = {j: v for j, v in DV60[t].items() if np.isfinite(v)}
        else: base = {j: 1.0 for j in R21[t]}
        if not base: return [], []
        ks = sorted(base, key=lambda j: -base[j]); bucket = ks[: max(1, int(round(cut * len(ks))))] if how != "all" else ks
        top = sorted([j for j in bucket if j in R21[t] and np.isfinite(R21[t][j])], key=lambda j: -R21[t][j])[:N]
        return top, bucket
    def simm(choose, cost=COST):
        curve = np.full(D, np.nan); eq = 1.0; w_old = {}; nm = 0
        for k, t0 in enumerate(ME):
            t1 = ME[k + 1] if k + 1 < len(ME) else D - 1
            names = choose(t0)
            if not names: names = [TI["SPY"]]
            tgt = {j: 1 / len(names) for j in names}
            eq *= 1 - cost * sum(abs(tgt.get(j, 0) - w_old.get(j, 0)) for j in set(tgt) | set(w_old))
            idx = list(names); base = Af[t0, idx]; path = (Af[t0:t1 + 1, idx] / base).mean(1)
            curve[t0:t1 + 1] = eq * path; endv = Af[t1, idx] / base; eq *= path[-1]; w_old = {j: endv[i] / endv.sum() for i, j in enumerate(idx)}
        return pd.Series(curve, index=dates).dropna()
    TR2, TE2 = ("2010-01-01", "2018-01-01"), ("2018-01-01", "2026-12-31")
    def three2(c): return {"train_2010_2017": stats(c, *TR2), "test_2018_2026": stats(c, *TE2), "all": stats(c)}
    OUTS = {"note": STM_NOTE, "built": str(pd.Timestamp.today().date()), "dry_run": DRY, "turnover_coverage_min": round(min(cov), 3), "variants": {}}
    CURV = {}
    for cut in (0.2, 0.3):
        for N in (10, 20):
            nm = f"turnover top {int(cut*100)}% | best 10 last month" if N == 10 else f"turnover top {int(cut*100)}% | best 20 last month"
            c = simm(lambda t, cut=cut, N=N: pick(t, cut, N)[0]); CURV[nm] = c; OUTS["variants"][nm] = three2(c)
            log(f"{nm:44s} train {OUTS['variants'][nm]['train_2010_2017']} | test {OUTS['variants'][nm]['test_2018_2026']}")
    best = max(OUTS["variants"], key=lambda k: OUTS["variants"][k]["train_2010_2017"]["per_year"]); OUTS["chosen_on_2010_2017"] = best
    bcut = 0.2 if "20%" in best else 0.3; bN = 20 if "best 20" in best else 10
    refs = {"Nov 24 proxy: 60-day dollar volume top 30% | best 10": lambda t: pick(t, 0.3, 10, "dollar volume (Nov 24 proxy)")[0],
            "all members | best 10 last month": lambda t: pick(t, 1.0, 10, "all")[0],
            "LOW turnover bottom 30% | best 10 (paper says these reverse)": lambda t: sorted([j for j in sorted(TURN[t], key=lambda j: TURN[t][j])[: max(1, int(0.3 * len(TURN[t])))] if j in R21[t]], key=lambda j: -R21[t][j])[:10],
            "equal weight, all members (monthly)": lambda t: list(R21[t].keys())}
    for nm, f in refs.items(): c = simm(f); CURV[nm] = c; OUTS["variants"][nm] = three2(c); log(f"{nm:44s} test {OUTS['variants'][nm]['test_2018_2026']}")
    c2 = simm(lambda t: pick(t, bcut, bN)[0], cost=2 * COST); OUTS["chosen_2x_costs"] = three2(c2)
    spy_ = pd.Series(Af[:, TI["SPY"]], index=dates); OUTS["spy"] = three2(spy_[spy_.index >= dates[ME[0]]])
    rng = np.random.default_rng(5); NR = 1000 if not DRY else 50; rt = []
    for _ in range(NR):
        c = simm(lambda t: list(rng.choice(pick(t, bcut, bN)[1], size=min(bN, len(pick(t, bcut, bN)[1])), replace=False)) if pick(t, bcut, bN)[1] else [])
        rt.append(stats(c, *TE2)["per_year"])
    ch = OUTS["variants"][best]["test_2018_2026"]; ew = OUTS["variants"]["equal weight, all members (monthly)"]["test_2018_2026"]
    OUTS["random_same_bucket_test"] = {"n": NR, "p10": round(float(np.percentile(rt, 10)), 1), "median": round(float(np.median(rt)), 1), "p90": round(float(np.percentile(rt, 90)), 1),
                                       "p95": round(float(np.percentile(rt, 95)), 1), "chosen_beats_pct": round(100 * float(np.mean(np.array(rt) < ch["per_year"])), 1)}
    try:
        dipr = pd.read_csv("data/r9_series.csv.gz", index_col=0, parse_dates=True)["dip_live"]
        m1 = CURV[best].resample("ME").last().pct_change().dropna(); m2 = (1 + dipr).cumprod().resample("ME").last().pct_change().dropna()
        cc = pd.concat([m1, m2], axis=1).dropna(); cct = cc[cc.index >= TE2[0]]
        OUTS["monthly_corr_with_dip_bot"] = {"all": round(float(cc.corr().iloc[0, 1]), 2), "test_2018_2026": round(float(cct.corr().iloc[0, 1]), 2)}
    except Exception as e: OUTS["monthly_corr_with_dip_bot"] = {"error": str(e)[:120]}
    corr_ok = (OUTS["monthly_corr_with_dip_bot"].get("test_2018_2026") is not None and OUTS["monthly_corr_with_dip_bot"]["test_2018_2026"] <= 0.2)
    v = {"chosen": best, "test_per_year": ch["per_year"], "equal_weight_test": ew["per_year"], "beats_equal_weight_by_2pts": bool(ch["per_year"] >= ew["per_year"] + 2),
         "beats_95pct_random": bool(OUTS["random_same_bucket_test"]["chosen_beats_pct"] >= 95), "worst_drop_ok": bool(ch["worst_drop"] >= 1.2 * ew["worst_drop"]),
         "corr_with_dip_bot_ok": bool(corr_ok), "still_wins_2x_costs": bool(OUTS["chosen_2x_costs"]["test_2018_2026"]["per_year"] >= ew["per_year"] + 2)}
    v["worth_paper_trading"] = all(v[k] for k in ("beats_equal_weight_by_2pts", "beats_95pct_random", "worst_drop_ok", "corr_with_dip_bot_ok", "still_wins_2x_costs")); OUTS["verdict"] = v
    log("STMOM VERDICT", v, "| random", OUTS["random_same_bucket_test"], "| corr", OUTS["monthly_corr_with_dip_bot"])
    OUTF = "/tmp/us_stmom_turnover_dry.json" if DRY else "data/us_stmom_turnover.json"
    json.dump(OUTS, open(OUTF, "w"), indent=1, default=lambda o: float(o) if isinstance(o, (np.floating, np.integer)) else (bool(o) if isinstance(o, np.bool_) else str(o)))
    log("wrote", OUTF); sys.exit(0)
OUTJ = {"note": "US value + quality on point-in-time S&P 500 (incl. delisted), SEC filings known at each date. Research only, not financial advice.",
        "rules": __doc__, "built": str(pd.Timestamp.today().date()), "dry_run": DRY}
spy = pd.Series(Af[:, TI["SPY"]], index=dates)
OUTJ["spy"] = three(spy[spy.index >= "2010-05-01"])
log("SPY", OUTJ["spy"])

# sanity rows for well-known names
san = {}
for y in (2011, 2016, 2021, 2025):
    t0 = fday(y, 5); df = table(t0)
    for t in ("AAPL", "MSFT", "XOM", "INTC", "F", "WMT", "JNJ", "GOOGL"):
        if t in df.index:
            r = df.loc[t]; san[f"{t} {y}"] = {k: (round(float(r[k]) / 1e9, 1) if k in ("mcap", "tev", "ebit", "debt", "cash") else round(float(r[k]), 3)) if isinstance(r.get(k), (int, float, np.floating)) and pd.notna(r.get(k)) else (None if k != "sector" else r.get(k))
                                     for k in ("mcap", "tev", "ebit", "debt", "cash", "ebit_tev", "gpa", "roc", "accr", "sector", "ebit_age")}
OUTJ["sanity_billions"] = san
for k, v in list(san.items())[:12]: log("SANITY", k, v)

VARS = {"main": {}, "cheapest 10%": {"cut": 0.1}, "cheapest 30%": {"cut": 0.3}, "quality = gross profit/assets only": {"qual": "gpa"},
        "quality = return on capital only": {"qual": "roc"}, "no quality step (cheapest 25)": {"qual": "none"}, "15 stocks": {"N": 15}, "40 stocks": {"N": 40},
        "no sector cap": {"cap": 99}, "no accruals screen": {"accr": False}}
RES, CUR, PICKS = {}, {}, {}
for nm, kw in VARS.items():
    c, pk = sim(rule=kw); RES[nm] = three(c); CUR[nm] = c; PICKS[nm] = pk
    log(f"{nm:38s} train {RES[nm]['train_2010_2018']} | test {RES[nm]['test_2018_2026']}")
main_tr = RES["main"]["train_2010_2018"]
good = {k: v for k, v in RES.items() if k != "main" and v["train_2010_2018"]["per_year"] >= main_tr["per_year"] + 1.0 and v["train_2010_2018"]["worst_drop"] >= main_tr["worst_drop"] - 2}
chosen = max(good, key=lambda k: good[k]["train_2010_2018"]["per_year"]) if good else "main"
OUTJ["variants"] = RES; OUTJ["chosen_on_2010_2018"] = chosen; ckw = VARS[chosen]; cN = ckw.get("N", 25)
log("CHOSEN on 2010-2018:", chosen)

# benchmarks: equal weight of the eligible universe; equal weight of all members
ew = lambda df, t0: list(df[df.elig].index)
ewall = lambda df, t0: list(df.index)
c_ew, _ = sim(names_fn=ew); c_ewall, _ = sim(names_fn=ewall)
OUTJ["equal_weight_eligible"] = three(c_ew); OUTJ["equal_weight_all_members"] = three(c_ewall)
log("EW eligible", OUTJ["equal_weight_eligible"]["test_2018_2026"], "| EW all", OUTJ["equal_weight_all_members"]["test_2018_2026"])

# random baskets from the same universe (eligible, EBIT > 0), same size
rng = np.random.default_rng(42); NR = 1000 if not DRY else 100
fs = [f for f in (fday(y, 5) for y in range(2010, 2027)) if 0 < f < D - 5]
segs = []
for k, t0 in enumerate(fs):
    t1 = fs[k + 1] if k + 1 < len(fs) else D - 1; df = table(t0)
    u = [TI[t] for t in df[df.elig & (df.ebit > 0) & (df.tev > 0)].index]
    segs.append((t0, t1, np.array(u), Af[t0:t1 + 1][:, u] / Af[t0, u]))
def rand_curve():
    out = np.full(D, np.nan); eq = 1.0
    for t0, t1, u, M in segs:
        idx = rng.choice(len(u), size=min(cN, len(u)), replace=False); eq *= 1 - 2 * COST
        p = M[:, idx].mean(1); out[t0:t1 + 1] = eq * p; eq *= p[-1]
    return pd.Series(out, index=dates).dropna()
rr = {"train": [], "test": []}
for _ in range(NR):
    c = rand_curve(); rr["train"].append(stats(c, *TR)["per_year"]); rr["test"].append(stats(c, *TE)["per_year"])
cc = CUR[chosen]; ct = RES[chosen]
pct = lambda arr, x: round(100 * float(np.mean(np.array(arr) < x)), 1)
OUTJ["random_baskets"] = {"n": NR, "size": cN,
                          "train_2010_2018": {"p10": round(float(np.percentile(rr["train"], 10)), 1), "median": round(float(np.median(rr["train"])), 1), "p90": round(float(np.percentile(rr["train"], 90)), 1),
                                              "chosen_beats_pct": pct(rr["train"], ct["train_2010_2018"]["per_year"])},
                          "test_2018_2026": {"p10": round(float(np.percentile(rr["test"], 10)), 1), "median": round(float(np.median(rr["test"])), 1), "p90": round(float(np.percentile(rr["test"], 90)), 1),
                                             "chosen_beats_pct": pct(rr["test"], ct["test_2018_2026"]["per_year"])}}
log("RANDOM", OUTJ["random_baskets"])

# timing luck: 4 sleeves rebalanced in Feb / May / Aug / Nov (each yearly), money split equally
sl = [sim(month=m, years=range(2010 if m >= 5 else 2011, 2027), rule=ckw)[0] for m in (2, 5, 8, 11)]
start = max(s.index[0] for s in sl); sl = [s[s.index >= start] / s[s.index >= start].iloc[0] for s in sl]
c4 = sum(sl) / 4; OUTJ["four_sleeves_feb_may_aug_nov"] = three(c4)
OUTJ["each_month_alone"] = {m: three(s) for m, s in zip(("Feb", "May", "Aug", "Nov"), sl)}

# yearly table and correlation with SPY (test window)
yt = {}
for y in range(2010, 2027):
    a, b = f"{y}-01-01", f"{y}-12-31"
    s1, s2 = cc[(cc.index >= a) & (cc.index <= b)], spy[(spy.index >= a) & (spy.index <= b)]
    if len(s1) > 20: yt[y] = {"strategy": round(100 * (s1.iloc[-1] / s1.iloc[0] - 1), 1), "spy": round(100 * (s2.iloc[-1] / s2.iloc[0] - 1), 1)}
OUTJ["calendar_years_chosen_vs_spy_partial_first_last"] = yt
rt = cc.pct_change(); rs = spy.pct_change().reindex(rt.index); m = (rt.index >= TE[0])
OUTJ["test_corr_with_spy"] = round(float(rt[m].corr(rs[m])), 2); OUTJ["test_beta_vs_spy"] = round(float(rt[m].cov(rs[m]) / rs[m].var()), 2)

# outside ETFs (Yahoo), test window only
def yahoo(sym):
    try:
        u = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?period1=1262304000&period2={int(time.time())}&interval=1d"
        j = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=60).read())["chart"]["result"][0]
        adj = j["indicators"]["adjclose"][0]["adjclose"]; s = pd.Series(adj, index=pd.to_datetime(j["timestamp"], unit="s").normalize()).dropna()
        return s[~s.index.duplicated(keep="last")]
    except Exception as e:
        log("yahoo fail", sym, str(e)[:80]); return None
etf = {}
if not DRY:
    for sym in ("RSP", "IWD", "IVE", "RPV", "QVAL", "VLUE", "QUAL", "SPHQ", "COWZ"):
        s = yahoo(sym)
        if s is not None and len(s) > 100: s = s[s.index <= dates[-1]]; etf[sym] = {"test_2018_2026": stats(s, *TE), "train_2010_2018": stats(s, *TR)}
OUTJ["etfs"] = etf

ewt, spt = OUTJ["equal_weight_eligible"]["test_2018_2026"]["per_year"], OUTJ["spy"]["test_2018_2026"]["per_year"]
v = {"chosen": chosen, "test_per_year": ct["test_2018_2026"]["per_year"], "spy_test": spt, "equal_weight_test": ewt,
     "beats_spy": bool(ct["test_2018_2026"]["per_year"] > spt), "beats_equal_weight": bool(ct["test_2018_2026"]["per_year"] > ewt),
     "random_pct": OUTJ["random_baskets"]["test_2018_2026"]["chosen_beats_pct"]}
v["at_or_above_90th_pct_random"] = bool(v["random_pct"] >= 90); v["worth_paper_trading"] = bool(v["beats_spy"] and v["beats_equal_weight"] and v["at_or_above_90th_pct_random"])
OUTJ["verdict"] = v; log("VERDICT", v)

OUTJ["coverage"] = {k: COV[k] for k in sorted(COV) if k[5:7] == "05"}
cv = [x["scorable_ex_fin"] / max(x["ex_fin"], 1) for k, x in COV.items()]
OUTJ["coverage_min_share_scorable"] = round(min(cv), 3) if cv else None
mapped_del = [t for t in T if re.search(r"-\d{6}$", t) and t in CIK]; all_del = [t for t in T if re.search(r"-\d{6}$", t)]
OUTJ["mapping"] = {"tickers": len(T) - 1, "mapped": len(CIK), "delisted_mapped": f"{len(mapped_del)}/{len(all_del)}",
                   "sample_delisted": {t: [CIK[t], NAMES.get(CIK[t])] for t in mapped_del[:40]},
                   "unmapped": [t for t in T if t not in CIK and t != "SPY"][:80], "how": {k: sum(1 for x in how.values() if x == k) for k in set(how.values())}}
OUTJ["picks_chosen"] = PICKS[chosen]
t_last = D - 1; OUTJ["if_formed_on_last_price_day"] = {"date": str(dates[t_last].date()), "picks": pick(table(t_last), **ckw)}
os.makedirs(os.path.dirname(OUT) or ".", exist_ok=True)
json.dump(OUTJ, open(OUT, "w"), indent=1, default=lambda o: float(o) if isinstance(o, (np.floating, np.integer)) else (bool(o) if isinstance(o, np.bool_) else str(o)))
log("wrote", OUT)
