# Foresight DCF module (Nov 29 2026): standard DCF, reverse DCF, scenario DCF, 3-year value and a sensitivity grid.
# Research only, not financial advice. Data: SEC EDGAR XBRL companyfacts (free) + Alpaca daily prices + FRED 10-year yield.
#   python scripts/foresight_dcf.py                 -> fetch live data (needs SEC_USER_AGENT, APCA keys), write data/foresight_dcf.json
#   FIXTURE=tests/foresight_fixture.json python ...  -> offline dry run on saved inputs (no network)
import os, json, math, time, datetime as dt, urllib.request, urllib.parse

OUT, LOG = "data/foresight_dcf.json", "data/foresight_dcf_log.json"
ERP, TERM_G, YEARS = 0.050, 0.030, 10            # equity risk premium, long-run growth, forecast years
R_MIN, R_MAX, G_MIN, G_MAX = 0.075, 0.130, -0.05, 0.35

# Five test companies. Scenario multipliers act on the base growth path (g) and FCF margin (m).
# Probabilities are placeholders until the progress tracker sets them from evidence.
CO = {
    "NVDA": {"cik": 1045810, "name": "NVIDIA", "why": "Fast grower, AI chips",
             "story": {"bear": "AI spending slows, margins fall back", "base": "Growth fades from today's pace to 3% over 10 years", "bull": "AI build-out runs much longer"}},
    "TSLA": {"cik": 1318605, "name": "Tesla", "why": "Moonshot: robotaxi + robots",
             "story": {"bear": "Car business only, slow growth", "base": "Cars plus some robotaxi revenue", "bull": "Robotaxi and robots at scale"},
             "scen": {"bear": (0.5, 0.8, 0.40), "base": (1.0, 1.0, 0.45), "bull": (None, None, 0.15)},
             "bull_abs": {"g": 0.40, "m": 0.20}},
    "MSFT": {"cik": 789019, "name": "Microsoft", "why": "Steady compounder, cloud + AI",
             "story": {"bear": "Cloud growth halves", "base": "Recent growth fades to 3%", "bull": "AI lifts cloud growth for longer"}},
    "COST": {"cik": 909832, "name": "Costco", "why": "Steady, low growth, 'safe' stock",
             "story": {"bear": "Same-store sales slow", "base": "Recent growth fades to 3%", "bull": "Faster store openings abroad"}},
    "LLY":  {"cik": 59478, "name": "Eli Lilly", "why": "Pharma with a big new product (GLP-1)",
             "story": {"bear": "GLP-1 prices fall, rivals catch up", "base": "Recent growth fades to 3%", "bull": "New obesity pills widen the market"}},
}
DEFAULT_SCEN = {"bear": (0.5, 0.8, 0.25), "base": (1.0, 1.0, 0.50), "bull": (1.5, 1.15, 0.25)}

T = {
    "rev": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet", "RevenueFromContractWithCustomerIncludingAssessedTax"],
    "ocf": ["NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets", "PaymentsToAcquirePropertyPlantAndEquipmentAndIntangibleAssets", "PaymentsToAcquireOtherPropertyPlantAndEquipment"],
    "sbc": ["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "sti": ["MarketableSecuritiesCurrent", "ShortTermInvestments", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"],
    "debt": ["LongTermDebt", "LongTermDebtAndCapitalLeaseObligations"],
    "debt_nc": ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligationsNoncurrent"],
    "debt_c": ["LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"],
    "cp": ["CommercialPaper", "ShortTermBorrowings"],
    "dil": ["WeightedAverageNumberOfDilutedSharesOutstanding"],
}

# ---------------- data ----------------
def _get(url, headers, tries=5, timeout=60):
    for i in range(tries):
        try: return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout).read()
        except Exception as e:
            print("retry", i + 1, url[:80], str(e)[:100], flush=True); time.sleep(3 * (i + 1))
    raise RuntimeError("fetch failed: " + url[:120])

def fetch_live():
    ua = os.environ.get("SEC_USER_AGENT") or "Sentinel research contact@example.com"
    facts = {}
    for s, c in CO.items():
        facts[s] = json.loads(_get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{c['cik']:010d}.json", {"User-Agent": ua}, timeout=90)); print("SEC", s, "ok", flush=True)
        time.sleep(0.25)
    H = {"APCA-API-KEY-ID": os.environ.get("APCA_API_KEY_ID", ""), "APCA-API-SECRET-KEY": os.environ.get("APCA_API_SECRET_KEY", "")}
    start = (dt.date.today() - dt.timedelta(days=5 * 366 + 40)).isoformat()
    p = {"symbols": ",".join(list(CO) + ["SPY"]), "timeframe": "1Day", "start": start, "adjustment": "all", "feed": "sip", "limit": "10000"}
    closes = {}
    while True:
        js = json.loads(_get("https://data.alpaca.markets/v2/stocks/bars?" + urllib.parse.urlencode(p), H))
        for s, bl in (js.get("bars") or {}).items(): closes.setdefault(s, []).extend([[b["t"][:10], b["c"]] for b in bl])
        if not js.get("next_page_token"): break
        p["page_token"] = js["next_page_token"]
    print("prices", {k: len(v) for k, v in closes.items()}, flush=True)
    try:
        rows = _get("https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10", {"User-Agent": "Mozilla/5.0"}, tries=2, timeout=20).decode().strip().splitlines()
        rf = next(float(r.split(",")[1]) / 100 for r in reversed(rows[1:]) if r.split(",")[1] not in (".", ""))
    except Exception as e:
        print("FRED failed, trying Treasury:", e)
        try:
            y = dt.date.today().year
            u = f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv"
            rows = _get(u, {"User-Agent": "Mozilla/5.0"}, tries=2, timeout=30).decode().strip().splitlines()
            hdr = [h.strip('"') for h in rows[0].split(",")]; i = hdr.index("10 Yr")
            rf = float(rows[1].split(",")[i]) / 100; print("Treasury 10 Yr", rows[1].split(",")[0], rf, flush=True)
        except Exception as e2:
            print("Treasury failed too, using 4.3%:", e2); rf = 0.043
    return facts, closes, rf

def items(f, tags, unit="USD", ns="us-gaap"):
    """All facts for the first tags that exist, merged; one row per (start, end), latest filing wins; earlier tags win ties."""
    g = f.get("facts", {}).get(ns, {}); seen = {}
    for rank, t in enumerate(tags):
        for x in (g.get(t, {}).get("units", {}).get(unit) or []):
            k = (x.get("start"), x["end"])
            old = seen.get(k)
            if old is None or (rank, -_d(x["filed"]).toordinal()) < (old[0], -_d(old[1]["filed"]).toordinal()): seen[k] = (rank, x)
    return [v[1] for v in seen.values()]

def _d(s): return dt.date.fromisoformat(s)
def _days(x): return (_d(x["end"]) - _d(x["start"])).days if x.get("start") else 0

def annual(f, tags):
    a = sorted([x for x in items(f, tags) if 350 <= _days(x) <= 380], key=lambda x: x["end"])
    out = {}
    for x in a: out[x["end"]] = x["val"]
    return sorted(out.items())

def ttm(f, tags):
    """Trailing 12 months: last fiscal year + current year-to-date - same period a year earlier."""
    return _ttm_items(items(f, tags))

def _ttm_items(its):
    ann = sorted([x for x in its if 350 <= _days(x) <= 380], key=lambda x: x["end"])
    if not ann: return None, None
    fy = ann[-1]
    ytd = sorted([x for x in its if x.get("start") == _next_day(fy["end"]) and 80 <= _days(x) < 350], key=lambda x: x["end"])
    if not ytd: return fy["val"], fy["end"]
    cur = ytd[-1]
    want_end = _d(cur["end"]) - dt.timedelta(days=364)
    prior = [x for x in its if x.get("start") and abs((_d(x["end"]) - want_end).days) <= 10 and abs(_days(x) - _days(cur)) <= 10]
    if not prior: return fy["val"], fy["end"]
    return fy["val"] + cur["val"] - prior[0]["val"], cur["end"]

def _next_day(s): return (_d(s) + dt.timedelta(days=1)).isoformat()

def instant(f, tags, unit="USD", ns="us-gaap"):
    its = [x for x in items(f, tags, unit, ns) if not x.get("start")]
    if not its: return None, None
    x = max(its, key=lambda x: (x["end"], x["filed"]))
    return x["val"], x["end"]

def instant_at(f, tags, end):
    v = [x["val"] for x in items(f, tags) if not x.get("start") and x["end"] == end]
    return v[0] if v else 0.0

def cagr(series, yrs):
    if len(series) < yrs + 1: yrs = len(series) - 1
    if yrs < 1: return None
    a, b = series[-1 - yrs][1], series[-1][1]
    return (b / a) ** (1 / yrs) - 1 if a > 0 and b > 0 else None

def capex_tags(f):
    """Listed capex tags first, then any other PaymentsToAcquire(Property|Productive)... tag, freshest annual data first."""
    import re
    g = f.get("facts", {}).get("us-gaap", {})
    extra = [t for t in g if re.match(r"^PaymentsToAcquire(Other)?(Property|Productive)", t) and t not in T["capex"] and "Held" not in t and "Sale" not in t]
    fresh = lambda t: max([x["end"] for x in g[t].get("units", {}).get("USD", []) if 350 <= _days(x) <= 380] or ["0"])
    return T["capex"] + sorted(extra, key=fresh, reverse=True)

def fundamentals(f):
    rev, rev_end = ttm(f, T["rev"]); ocf, _ = ttm(f, T["ocf"]); sbc, _ = ttm(f, T["sbc"])
    ctags = capex_tags(f); capex, cap_end = ttm(f, ctags)
    if capex is None or (rev_end and cap_end and cap_end[:7] < rev_end[:7]):   # missing or stale (tag changed)
        for t in ctags:
            v, e = ttm(f, [t])
            if v is not None and e and rev_end and e[:7] >= rev_end[:7]: capex, cap_end = v, e; break
    if capex is None:     # company-specific (non us-gaap) capex tags, e.g. lly:PurchaseOfPropertyAndEquipment
        for ns, g in f.get("facts", {}).items():
            if ns in ("us-gaap", "dei"): continue
            for t in g:
                if any(k in t for k in ("PropertyPlantAndEquipment", "PropertyAndEquipment", "CapitalExpenditure")) and ("Payment" in t or "Purchase" in t or "Expenditure" in t):
                    its = [x for x in items(f, [t], "USD", ns) if x.get("start")]
                    if its: print("capex from", ns, t, flush=True); capex, cap_end = _ttm_items(its); break
            if capex is not None: break
    if capex is None: print("WARN no capex tag; candidates:", sorted(t for g in f.get("facts", {}).values() for t in g if "Propert" in t or "Capital" in t), flush=True)
    cash, cend = instant(f, T["cash"])
    sti = instant_at(f, T["sti"], cend) if cend else 0.0
    debt_tot = instant_at(f, T["debt"], cend) if cend else 0.0
    if not debt_tot: debt_tot = (instant_at(f, T["debt_nc"], cend) + instant_at(f, T["debt_c"], cend)) if cend else 0.0
    debt = debt_tot + (instant_at(f, T["cp"], cend) if cend else 0.0)
    so, _ = instant(f, ["EntityCommonStockSharesOutstanding"], "shares", "dei")
    dq = sorted([x for x in items(f, T["dil"], "shares") if 80 <= _days(x) <= 100], key=lambda x: x["end"])
    dil = dq[-1]["val"] if dq else None
    shares = max([v for v in (so, dil) if v] or [0])
    ra, oa, ca = annual(f, T["rev"]), annual(f, T["ocf"]), annual(f, ctags)
    fcf_hist = [(e, o - dict(ca).get(e, 0)) for e, o in oa if e in dict(ca)]
    return {"revenue": rev, "as_of": rev_end, "ocf": ocf, "capex": capex, "capex_missing": capex is None, "sbc": sbc or 0.0, "fcf": (ocf or 0) - (capex or 0),
            "cash": (cash or 0) + sti, "debt": debt, "balance_as_of": cend, "shares": shares,
            "rev_cagr3": cagr(ra, 3), "rev_cagr5": cagr(ra, 5), "fcf_cagr5": cagr(fcf_hist, 5),
            "rev_hist": [[e, v] for e, v in ra[-6:]], "fcf_hist": [[e, v] for e, v in fcf_hist[-6:]]}

def beta_of(cl, spy):
    """5-year monthly beta vs SPY, shrunk toward 1 (Blume: 0.67*raw + 0.33)."""
    def monthly(c):
        m = {}
        for d, v in c: m[d[:7]] = v
        return m
    a, b = monthly(cl), monthly(spy); ks = sorted(set(a) & set(b))
    ra = [a[ks[i]] / a[ks[i - 1]] - 1 for i in range(1, len(ks))]; rb = [b[ks[i]] / b[ks[i - 1]] - 1 for i in range(1, len(ks))]
    if len(ra) < 24: return None, 1.0
    ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb)) / (len(ra) - 1); var = sum((y - mb) ** 2 for y in rb) / (len(rb) - 1)
    if var <= 0: return None, 1.0
    raw = cov / var
    return raw, 0.67 * raw + 0.33

# ---------------- valuation math ----------------
def path(g0, n=YEARS, tg=TERM_G):
    """Growth fades in a straight line from g0 (year 1) to the long-run rate (year n)."""
    return [g0 + (tg - g0) * (t / (n - 1)) for t in range(n)]

def dcf(rev0, margin, gpath, r, tg=TERM_G, start_t=0):
    """Enterprise value at time start_t (years from now) of FCF = revenue x margin along the growth path, plus a Gordon terminal value."""
    rev, flows = rev0, []
    for g in gpath: rev *= 1 + g; flows.append(rev * margin)
    pv = sum(cf / (1 + r) ** (t + 1 - start_t) for t, cf in enumerate(flows) if t + 1 > start_t)
    tv = flows[-1] * (1 + tg) / (r - tg)
    return pv + tv / (1 + r) ** (len(flows) - start_t), flows

def per_share(ev, fu): return (ev + fu["cash"] - fu["debt"]) / fu["shares"]

def reverse_growth(fu, price, r, tg=TERM_G):
    """Constant 10-year FCF growth the market price implies (then the long-run rate)."""
    target = price * fu["shares"] - fu["cash"] + fu["debt"]
    if fu["fcf"] <= 0 or target <= 0: return None
    def ev(g):
        v, f = 0.0, fu["fcf"]
        for t in range(1, YEARS + 1): f *= 1 + g; v += f / (1 + r) ** t
        return v + f * (1 + tg) / (r - tg) / (1 + r) ** YEARS
    lo, hi = -0.5, 3.0
    if ev(lo) > target: return lo
    for _ in range(200):
        mid = (lo + hi) / 2
        if ev(mid) < target: lo = mid
        else: hi = mid
    return (lo + hi) / 2

def value_company(sym, fu, price, r):
    c = CO[sym]; margin = fu["fcf"] / fu["revenue"] if fu["revenue"] else 0
    hist = [g for g in (fu["rev_cagr3"], fu["rev_cagr5"]) if g is not None]
    g0 = min(G_MAX, max(G_MIN, min(hist) if hist else 0.05))     # the lower of the 3- and 5-year revenue growth, capped
    out = {"price": price, "discount_rate": r, "fcf_margin": margin, "base_growth_y1": g0}
    ev, flows = dcf(fu["revenue"], margin, path(g0), r)
    out["base_value"] = per_share(ev, fu)
    out["base_fcf_y10"] = flows[-1]
    # reverse DCF
    gi = reverse_growth(fu, price, r)
    out["implied_growth"] = gi
    out["implied_fcf_y10"] = fu["fcf"] * (1 + gi) ** YEARS if gi is not None else None
    out["implied_rev_y10"] = out["implied_fcf_y10"] / margin if gi is not None and margin > 0 else None
    # scenarios
    sc, wv, wv3 = {}, 0.0, 0.0
    spec = {**DEFAULT_SCEN, **c.get("scen", {})}
    for k in ("bear", "base", "bull"):
        gm, mm, p = spec[k]
        if gm is None:      # absolute override (e.g. Tesla bull)
            g_, m_ = c["bull_abs"]["g"], c["bull_abs"]["m"]
        else:
            g_ = min(0.50, max(G_MIN, g0 * gm if g0 > 0 else g0 / gm)); m_ = margin * mm
        e0, fl = dcf(fu["revenue"], m_, path(g_), r)
        e3, _ = dcf(fu["revenue"], m_, path(g_), r, start_t=3)
        v0, v3 = per_share(e0, fu), per_share(e3 + sum(fl[:3]), fu)     # year-3 value keeps the cash made in years 1-3
        sc[k] = {"growth_y1": g_, "margin": m_, "prob": p, "value": v0, "value_3y": v3, "story": c["story"][k]}
        wv += p * v0; wv3 += p * v3
    out["scenarios"], out["weighted_value"], out["weighted_value_3y"] = sc, wv, wv3
    out["upside_now"] = wv / price - 1
    out["ret_3y_if_market_agrees"] = (wv3 / price) ** (1 / 3) - 1 if wv3 > 0 else None
    # sensitivity: base value across discount rate x long-run growth
    rs = [round(r + d, 4) for d in (-0.02, -0.01, 0, 0.01, 0.02)]; tgs = [0.02, 0.03, 0.04]
    out["sensitivity"] = {"rates": rs, "terminal": tgs,
                          "values": [[per_share(dcf(fu["revenue"], margin, path(g0, tg=tg), rr, tg=tg)[0], fu) for tg in tgs] for rr in rs]}
    # simple reading
    past = fu["rev_cagr5"]
    if gi is None: out["reading"] = "Free cash flow is negative or zero, so the reverse DCF can't be solved."
    elif past is not None and gi <= 0.7 * max(past, 0): out["reading"] = f"Price needs {gi:.0%}/yr cash-flow growth, below its {past:.0%}/yr 5-year sales growth: priced for less than its track record."
    elif past is not None and gi <= 1.2 * max(past, 0.01): out["reading"] = f"Price needs {gi:.0%}/yr, about its {past:.0%}/yr 5-year sales growth: priced for the track record to continue."
    else: out["reading"] = f"Price needs {gi:.0%}/yr for 10 years, well above its {(past or 0):.0%}/yr 5-year sales growth: priced for a big change (new products must deliver)."
    if fu.get("ocf") and fu.get("capex") and fu["capex"] / fu["ocf"] > 0.5:
        out["reading"] += f" Note: capex is {fu['capex'] / fu['ocf']:.0%} of operating cash flow (heavy build-out), so today's free cash flow is unusually low and the DCF may understate it."
    if fu.get("capex_missing"): out["reading"] += " Warning: capex not found in the filings, so free cash flow is overstated."
    return out

def main():
    fx = os.environ.get("FIXTURE")
    if fx:
        d = json.load(open(fx)); facts, closes, rf = d["facts"], d["closes"], d["rf"]
    else:
        facts, closes, rf = fetch_live()
    res, today = {}, dt.date.today().isoformat()
    for s in CO:
        fu = fundamentals(facts[s])
        price = closes[s][-1][1]; px_day = closes[s][-1][0]
        braw, b = beta_of(closes[s], closes["SPY"])
        r = min(R_MAX, max(R_MIN, rf + b * ERP))
        v = value_company(s, fu, price, r)
        res[s] = {"name": CO[s]["name"], "why": CO[s]["why"], "price_day": px_day, "beta_raw": braw, "beta": b,
                  "fundamentals": {k: fu[k] for k in ("revenue", "as_of", "ocf", "capex", "capex_missing", "sbc", "fcf", "cash", "debt", "balance_as_of", "shares", "rev_cagr3", "rev_cagr5", "fcf_cagr5", "rev_hist", "fcf_hist")},
                  "sbc_pct_fcf": fu["sbc"] / fu["fcf"] if fu["fcf"] > 0 else None, **v}
        print(f"{s:5s} px {price:8.2f} | r {r:.1%} b {b:.2f} | FCF ${fu['fcf']/1e9:6.1f}B m {v['fcf_margin']:.0%} g0 {v['base_growth_y1']:.0%} | base ${v['base_value']:8.2f} "
              f"weighted ${v['weighted_value']:8.2f} ({v['upside_now']:+.0%}) | implied {('%.0f%%' % (100*v['implied_growth'])) if v['implied_growth'] is not None else 'n/a'}", flush=True)
    doc = {"built": today, "note": "Foresight DCF module, research only, not financial advice. FCF = operating cash flow - capex (trailing 12 months, SEC XBRL). "
           "Discount rate = 10-yr Treasury + shrunk 5-yr beta x 5% (clamped 7.5-13%). Base growth = lower of 3- and 5-year sales growth (capped -5..35%), fading to 3% by year 10. "
           "Scenario chances are placeholders until the progress tracker sets them. Stock comp is not subtracted (see sbc_pct_fcf).",
           "risk_free": rf, "erp": ERP, "terminal_growth": TERM_G, "dry": bool(fx), "companies": res}
    if os.environ.get("NO_WRITE"): print("NO_WRITE set: not saving"); return doc
    json.dump(doc, open(OUT, "w"), indent=1)
    if not fx:
        log = json.load(open(LOG)) if os.path.exists(LOG) else []
        log = [x for x in log if x["day"] != today]
        log.append({"day": today, "rf": rf, "co": {s: {"price": v["price"], "base": round(v["base_value"], 2), "weighted": round(v["weighted_value"], 2),
                                                        "implied_growth": v["implied_growth"], "r": v["discount_rate"]} for s, v in res.items()}})
        json.dump(log, open(LOG, "w"), indent=1)
    print("wrote", OUT)
    return doc

if __name__ == "__main__":
    main()
