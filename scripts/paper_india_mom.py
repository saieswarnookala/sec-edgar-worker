"""India momentum basket - VIRTUAL paper bot (from Nov 2026). Research only, not financial advice. India only: alerts go to NTFY_TOPIC_INDIA.
Rules = the version picked on 2009-2018 data in scripts/india_pit.py (survivorship-free NSE backtest 2009-2026: 30.6%/yr before tax,
worst -37.5%; 2019-2026 unseen check 28.4%; expect less live):
  * Universe: the 500 most-traded NSE stocks (120-day median traded value, ETFs excluded, price > Rs 20), re-picked in January and July.
  * Score: (6-month return + 12-month return) / annualised volatility of the last 120 days.
  * First trading day of each month, at the close: hold the top 20, equal weight. A held stock stays while it ranks in the top 30.
  * Crash filter at each reshuffle (CRASH_FILTER, default 'strict' from Dec 5 2026): stay invested only while BOTH the Nifty 50 AND the
    equal-weight average of the 500 most-traded stocks are above their FILTER_MA-day (100) averages; otherwise sell everything and hold
    GOLDBEES while gold is above its 100-day average, else a liquid fund (~6%/yr). Dec 5 check (realistic: 4 buy days, next-day fills,
    slippage, circuits): 29.7%/yr, worst -26.2% vs 24.9% / -34.6% for the Nifty-only filter; passed all 18 start days, 80/120/150-day
    neighbours, 2x costs and 300 random timings. Picked partly with hindsight and no 2008-style crash in the data: expect a few points
    more than the Nifty-only filter, not the full gap. CRASH_FILTER=nifty = the old Nifty-only rule.
    Twins (no alerts): data/paper_india_mom_nifty_state.json (old Nifty-only rule), data/paper_india_mom200_state.json (200-day Nifty).
  * Costs 0.30% per buy and per sell. Prices from NSE's daily archive (bhavcopy, cached in R2), splits/bonuses fixed as in the backtest.
Paper bot 20 (Dec 6 2026; alerts on the India channel from Dec 8 2026; data/paper_india_top5_state.json) = the Rs 2-10 lakh pick from the guide: TOP_N=5 of UNIVERSE=200
most-traded, KEEP_RANK=7.5 (kept while ranked in the top 8, the backtest's 1.5x buffer), strict filter, DAILY_EXIT=1 (between reshuffles,
the first evening the filter is off, sell everything at that close and wait in gold/liquid until the next monthly reshuffle),
START_EQ=200000 (Rs 3 lakh until Dec 7 2026, before it bought anything) with WHOLE_SHARES=1 (whole shares at the close, kept stocks not topped up or trimmed, Rs 18 per sale). Dec 6 robustness
battery (scripts/india_pit.py s2check): 27.0%/yr 1998-2026, worst -47.8%, 18 of 21 checks passed (trust: medium). Defaults = bot 13.
MONDAY EXIT (Dec 7 2026, from the January 2027 reshuffle: WEEKLY_EXIT=1 EXIT_FROM=2027-01-01): between reshuffles, only on Mondays, if the crash
filter is off (as of the previous close), sell everything at that close and wait in gold/liquid until the next monthly reshuffle. A Monday that is
an NSE holiday is skipped, as tested. Bot 13 had no mid-month exit before; bot 20 checked every day (daily exit). Test (india_pit.py timing,
rules fixed first, corrected NSE data 1998-2026): bot 13 31.4%/yr, worst -31.9% (was 29.6%, -43.6%); bot 20 30.6%/yr, worst -44.8% (was 26.6%,
-45.3%). Silent twins keep the old rules: data/paper_india_mom_oldexit_state.json (13, no mid-month exit), data/paper_india_top5_daily_state.json (20).
Runs every weekday evening IST; catches up any missed days. Paper fills at the rebalance day's close (friends would place orders next day).
State: data/paper_india_mom_state.json. DRY=1: fake data (tests)."""
import os, sys, json, urllib.request
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
DRY = os.environ.get("DRY") == "1"
import india_pit as IP
STATE = os.environ.get("STATE", "data/paper_india_mom_state.json")
N, BUF, K, COST = int(os.environ.get("TOP_N", "20")), float(os.environ.get("KEEP_RANK", "30")), int(os.environ.get("UNIVERSE", "500")), 0.003
START_EQ = float(os.environ.get("START_EQ", "1000000")); EW_K = 500   # the strict filter's equal-weight index always uses the 500 most-traded
BOT_NAME = os.environ.get("BOT_NAME") or ("India 20 stocks (bot 13)" if N == 20 else f"India top {N}")   # Dec 8: starts every alert (several bots share the India channel)
DAILY_EXIT = os.environ.get("DAILY_EXIT") == "1"; WEEKLY_EXIT = os.environ.get("WEEKLY_EXIT") == "1"; EXIT_FROM = os.environ.get("EXIT_FROM", ""); WHOLE = os.environ.get("WHOLE_SHARES") == "1"; SALE_FEE = 18.0 if WHOLE else 0.0
FILTER_MA = int(os.environ.get("FILTER_MA", "100"))
CRASH_FILTER = os.environ.get("CRASH_FILTER", "strict")   # "strict" = Nifty AND equal-weight top-500; "nifty" = Nifty only
LIQ = (1.06) ** (1 / 248) - 1
def load_recent():
    """last ~2.5 years of NSE daily data (C, PC, O, V) with today's days fetched into the R2 cache if missing"""
    if DRY: return fake()
    import r2cache
    days = [d for d in IP.yahoo("^NSEI", "2023-01-01").index]
    now = pd.Timestamp.today(); rows = {}
    for y in range(now.year - 2, now.year + 1):
        key = f"nse/bhav/{y}.json.gz"; cache = r2cache.load(key) or {}
        miss = [d for d in days if d.year == y and str(d.date()) not in cache and d >= now - pd.Timedelta(days=40)]
        for d in miss:
            x = IP.bhav(d)
            if x: cache[str(d.date())] = x
        if miss: r2cache.save(key, cache)
        rows.update({k: v for k, v in cache.items() if v})
    dates = sorted(rows); ix = pd.to_datetime(dates); syms = sorted({s for d in dates for s in rows[d]}); si = {s: i for i, s in enumerate(syms)}
    A = np.full((6, len(dates), len(syms)), np.nan, dtype=np.float64)
    for t, d in enumerate(dates):
        for s, v in rows[d].items(): A[:, t, si[s]] = v
    mk = lambda k: pd.DataFrame(A[k], index=ix, columns=syms)
    return mk(3), mk(4), mk(0), mk(5)
FAKE_SEED = int(os.environ.get("FAKE_SEED", "5"))
def fake(n=700):
    full = pd.bdate_range("2024-09-02", "2026-12-31"); ix = full[full <= pd.Timestamp(os.environ.get("FAKE_END", "2026-11-20"))]; days = len(ix)
    rng = np.random.default_rng(FAKE_SEED); syms = [f"S{i:03d}" for i in range(n)]
    drift = rng.normal(0.0004, 0.0008, n)
    C = pd.DataFrame(100 * np.exp(np.cumsum(rng.normal(drift, 0.02, (len(full), n)), axis=0))[:days], index=ix, columns=syms)
    if os.environ.get("FAKE_EW_CRASH"): C.iloc[-60:] = C.iloc[-60:].mul(np.linspace(1, 0.7, 60), axis=0)   # broad market falls, Nifty does not
    PC = C.shift(1); O = PC * (1 + rng.normal(0, 0.005, (len(full), n))[:days]); V = pd.DataFrame(rng.lognormal(18, 1.0, (len(full), n))[:days], index=ix, columns=syms)
    return C, PC, O, V
def market(C, PC, O, V):
    keep = [s for s in C.columns if not pd.Series([s]).str.contains(IP.ETF_RX, regex=True).iloc[0]]
    C, PC, O, V = (x[keep] for x in (C, PC, O, V))
    R = (C / PC - 1).where(C.notna() & PC.notna() & (PC > 0))
    gap = (O / PC - 1).where((O > 0) & (PC > 0)); ca = ((gap <= -0.18) | (gap >= 0.8) | (R <= -0.30) | (R >= 0.8)).fillna(False)
    R = R.mask(ca, ((C / O - 1).where(O > 0)).clip(-0.2, 0.2)).where(lambda x: x.abs() < 0.6)
    P = (1 + R.fillna(0)).cumprod().where(C.notna()).ffill()
    vol = R.rolling(120, min_periods=80).std() * np.sqrt(248)
    score = (P.pct_change(126) + P.pct_change(252)) / vol
    glitch = (R.abs() > 0.35).rolling(6, min_periods=1).max().fillna(0).astype(bool)
    tv = V.rolling(120, min_periods=60).median()
    return dict(C=C, R=R, score=score, glitch=glitch, tv=tv)
def ew_index(M):
    """equal-weight index of the 500 most-traded stocks (re-picked each January and July, as in the backtest's MEM[500])"""
    C, R, tv = M["C"], M["R"], M["tv"]; dates = C.index
    halves = [i for i in range(1, len(dates)) if dates[i].month in (1, 7) and dates[i - 1].month not in (1, 7)]
    mem = np.zeros(C.shape, bool); b = halves + [len(dates)]
    for a, z in zip(b[:-1], b[1:]):
        row = tv.iloc[a - 1]; row = row[(C.iloc[a - 1] > 20)].dropna().sort_values(ascending=False)
        mem[a:z, C.columns.get_indexer(row.index[:EW_K])] = True
    mem = mem & C.notna().values
    prev = np.vstack([np.zeros((1, C.shape[1]), bool), mem[:-1]]) & C.notna().values   # members known the day before, traded today
    r = np.where(prev, np.nan_to_num(R.values, nan=0.0), np.nan); cnt = prev.sum(1)
    ew_r = np.where(cnt > 0, np.nansum(r, axis=1) / np.maximum(cnt, 1), 0.0)
    return pd.Series(np.cumprod(1 + ew_r), index=dates), (dates[halves[0]] if halves else None)
def ext(dates):
    if DRY:
        rng = np.random.default_rng(FAKE_SEED + 9); L = 600; n = pd.Series(100 * np.exp(np.cumsum(rng.normal(0.0004, 0.011, L)))[:len(dates)], index=dates)
        g = pd.Series(100 * np.exp(np.cumsum(rng.normal(0.0003, 0.009, L)))[:len(dates)], index=dates)
        if os.environ.get("FAKE_CRASH"): n.iloc[-60:] = n.iloc[-61] * np.linspace(1, 0.7, 60)
        return n, g
    n = IP.yahoo("^NSEI", "2023-01-01").reindex(dates).ffill(); g = IP.yahoo("GOLDBEES.NS", "2023-01-01").reindex(dates).ffill()
    return n, g
def notify(title, body, bot=None):
    if os.environ.get("NO_NOTIFY"): print("[no ntfy]", title, "\n" + body); return
    if os.environ.get("ALERT_FILE"):    # Dec 2: sent as an image card by scripts/india-card.mjs after the run
        f = os.environ["ALERT_FILE"]; a = json.load(open(f)) if os.path.exists(f) else []
        json.dump(a + [{"title": title, "body": body, "bot": bot or title.split(":")[0]}], open(f, "w")); print("[alert queued]", title); return
    topic = os.environ.get("NTFY_TOPIC_INDIA")
    if not topic: print("[no ntfy]", title, "\n" + body); return
    try: urllib.request.urlopen(urllib.request.Request(f"https://ntfy.sh/{topic}", data=body.encode(), headers={"Title": title.encode("ascii", "ignore").decode(), "Priority": "high", "Tags": "india,rocket"}), timeout=30); print("ntfy sent")
    except Exception as e: print("ntfy failed", e)
WHY = {}
def equity(st): return st["cash"] + sum(st["holdings"].values())
def rebalance(st, M, t, day, nifty_ok, gold_ok):
    C, sc = M["C"], M["score"]; eq0 = equity(st)
    if not st.get("universe") or (day.month in (1, 7) and st.get("universe_asof", "")[:7] != str(day)[:7]):
        row = M["tv"].iloc[t - 1]; row = row[(C.iloc[t - 1] > 20)].dropna().sort_values(ascending=False)
        st["universe"] = list(row.index[:K]); st["universe_asof"] = str(day.date())
    st["inside"] = bool(nifty_ok); st["hide"] = "GOLDBEES" if gold_ok else "LIQUID"
    if st["inside"]:
        s = sc.iloc[t][[x for x in st["universe"] if x in sc.columns]]
        ok = s[np.isfinite(s) & C.iloc[t][s.index].notna() & (C.iloc[t][s.index] > 20) & ~M["glitch"].iloc[t][s.index]].sort_values(ascending=False)
        rank = {x: i for i, x in enumerate(ok.index)}
        kept = [x for x in st["holdings"] if rank.get(x, 1e9) < BUF][:N]
        new = kept + [x for x in ok.index if x not in kept][: N - len(kept)]
    else: new = []
    if WHOLE:   # bot 20: whole shares at the close, kept stocks not topped up or trimmed, Rs 18 per sale
        sells = sorted(x for x in st["holdings"] if x not in new); cost = 0.0; traded = 0.0
        for x in sells:
            v = st["holdings"].pop(x); st["cash"] += v * (1 - COST) - SALE_FEE; cost += v * COST + SALE_FEE; traded += v
        slot = equity(st) / N; buys = []; nsh = {}
        for x in new:
            if x in st["holdings"]: continue
            px_ = float(C.iloc[t][x]); room = min(slot, st["cash"] / (1 + COST)); k_ = int(room // px_) if px_ > 0 else 0
            if k_ <= 0: continue
            v = k_ * px_; st["cash"] -= v * (1 + COST); cost += v * COST; traded += v; st["holdings"][x] = v; nsh[x] = k_; buys.append(x)
        tgt = st["holdings"]; px = {x: round(float(C.iloc[t][x]), 2) for x in tgt}
        rec = {"day": str(day.date()), "inside": st["inside"], "hide": None if st["inside"] else st["hide"], "sells": sells, "buys": sorted(buys), "hold": sorted(tgt),
               "turnover_pct": round(100 * traded / eq0, 1), "cost": round(cost, 0), "equity": round(equity(st), 0), "cash_left": round(st["cash"], 0),
               "shares_bought": nsh, "shares_per_1_lakh": {x: max(1, int(round((1e5 / N) / px[x]))) for x in buys}, "price": px}
        if WHY: rec.update(nifty_ok=bool(WHY["nifty"].iloc[t]), ew_ok=bool(WHY["ew"].iloc[t]), crash_filter=CRASH_FILTER)
        st["rebalances"] = (st.get("rebalances") or [])[-36:] + [rec]; return rec
    tgt = {x: eq0 / N for x in new}
    traded = sum(abs(tgt.get(x, 0) - st["holdings"].get(x, 0)) for x in set(tgt) | set(st["holdings"]))
    sells = sorted(x for x in st["holdings"] if x not in tgt); buys = sorted(x for x in tgt if x not in st["holdings"])
    if tgt and sum(tgt.values()) + COST * traded > eq0: tgt = {x: v * (eq0 - COST * traded) / sum(tgt.values()) for x, v in tgt.items()}   # Dec 2: costs come out of the buys, never negative cash
    st["holdings"] = tgt; st["cash"] = eq0 - sum(tgt.values()); st["cash"] -= COST * traded
    px = {x: round(float(C.iloc[t][x]), 2) for x in tgt}
    rec = {"day": str(day.date()), "inside": st["inside"], "hide": None if st["inside"] else st["hide"], "sells": sells, "buys": buys, "hold": sorted(tgt),
           "turnover_pct": round(100 * traded / eq0, 1), "cost": round(COST * traded, 0), "equity": round(equity(st), 0),
           "shares_per_1_lakh": {x: max(1, int(round((1e5 / N) / px[x]))) for x in buys}, "price": {x: px[x] for x in tgt}}
    if WHY: rec.update(nifty_ok=bool(WHY["nifty"].iloc[t]), ew_ok=bool(WHY["ew"].iloc[t]), crash_filter=CRASH_FILTER)
    st["rebalances"] = (st.get("rebalances") or [])[-36:] + [rec]; return rec
def exit_rule(day):
    """the mid-month exit that applies on this NSE day: 'monday' (from EXIT_FROM, Mondays only), 'daily' or None"""
    if WEEKLY_EXIT and str(day.date()) >= EXIT_FROM: return "monday" if day.weekday() == 0 else None
    return "daily" if DAILY_EXIT else None
def daily_exit(st, M, t, day, gold_ok, kind="daily"):
    """between reshuffles, when the crash filter is off on a checked day (every day, or Mondays only), sell everything at that close; back in only at the next monthly reshuffle"""
    eq0 = equity(st); sells = sorted(st["holdings"]); traded = sum(st["holdings"].values())
    st["cash"] += traded * (1 - COST) - SALE_FEE * len(sells); st["holdings"] = {}; st["inside"] = False; st["hide"] = "GOLDBEES" if gold_ok else "LIQUID"
    rec = {"day": str(day.date()), "inside": False, "daily_exit": True, "exit_kind": kind, "weekly_exit": kind == "monday", "hide": st["hide"], "sells": sells, "buys": [], "hold": [],
           "turnover_pct": round(100 * traded / eq0, 1), "cost": round(COST * traded + SALE_FEE * len(sells), 0), "equity": round(equity(st), 0)}
    if WHY: rec.update(nifty_ok=bool(WHY["nifty"].iloc[t]), ew_ok=bool(WHY["ew"].iloc[t]), crash_filter=CRASH_FILTER)
    st["rebalances"] = (st.get("rebalances") or [])[-36:] + [rec]; return rec
def alert(rec, st):
    if rec["inside"]:
        buy = (lambda x: f"\n  {x}: {rec['shares_bought'][x]} shares at about Rs {rec['price'][x]} in the paper account (about {rec['shares_per_1_lakh'][x]} per Rs 1 lakh)") if WHOLE and rec.get("shares_bought") \
            else (lambda x: f"\n  {x}: ~{rec['shares_per_1_lakh'][x]} shares per Rs 1 lakh (Rs {rec['price'][x]})")
        lines = [f"{BOT_NAME} · Monthly reshuffle ({rec['day']}): hold {len(rec['hold'])} stocks, about {100 / N:g}% each.",
                 "SELL: " + (", ".join(rec["sells"]) or "none"),
                 "BUY:" + ("".join(buy(x) for x in rec["buys"]) or " none"),
                 "KEEP: " + (", ".join(x for x in rec["hold"] if x not in rec["buys"]) or "none"),
                 "Keep held stocks as they are (no top-up or trim); whole shares only, leftover cash stays in the liquid fund." if WHOLE else f"Then top up / trim so each is ~{100 / N:g}% of the momentum money."]
    else:
        lo = [x for x, k in (("Nifty 50", "nifty_ok"), ("the equal-weight top-500 average", "ew_ok")) if rec.get(k) is False] or ["Nifty 50"]
        back = "both are back above" if CRASH_FILTER == "strict" else "Nifty is back above"
        lines = [f"{BOT_NAME} · " + ("MONDAY EXIT. " if rec.get("weekly_exit") else "DAILY EXIT. " if rec.get("daily_exit") else "") + f"Crash filter ON ({rec['day']}): {' and '.join(lo)} {'is' if len(lo) == 1 else 'are'} below the {FILTER_MA}-day average.", "SELL all momentum stocks: " + (", ".join(rec["sells"]) or "(already out)"),
                 f"Park the money in {'GOLDBEES (gold is trending up)' if rec['hide'] == 'GOLDBEES' else 'a liquid fund'} until {back} their {FILTER_MA}-day averages."]
    if rec.get("daily_exit"): lines.append(("Rule: every Monday between reshuffles the bot checks the filter; " if rec.get("weekly_exit") else "") + "stay out until the next monthly reshuffle (first NSE trading day of next month), even if the filter turns back on before then.")
    h = st.get("history") or []; base = h[0] if h else None
    if base: lines.append(f"Paper account: Rs {rec['equity']:,.0f} (start Rs {START_EQ:,.0f} on {st['start']}); Nifty {h[-1]['nifty'] / base['nifty'] * 100 - 100:+.1f}% since start.")
    lines.append("Place orders next trading day around 3 pm. Paper bot only, not advice.")
    park = "GOLDBEES" if rec.get("hide") == "GOLDBEES" else "a liquid fund"
    what = "monthly reshuffle" if rec["inside"] else ("MONDAY EXIT" if rec.get("weekly_exit") else "DAILY EXIT" if rec.get("daily_exit") else "CRASH FILTER") + f" - sell all, go to {park}"
    notify(f"{BOT_NAME}: {what}", "\n".join(lines), BOT_NAME)
def run():
    C, PC, O, V = load_recent(); M = market(C, PC, O, V); dates = M["C"].index
    n, g = ext(dates)
    nifty_ok = (n > n.rolling(FILTER_MA).mean()).shift(1, fill_value=False); gold_ok = (g > g.rolling(100).mean()).shift(1, fill_value=False)
    ewi, ew_from = ew_index(M); ew_ok = (ewi > ewi.rolling(FILTER_MA).mean()).shift(1, fill_value=False)
    if ew_from is not None: ew_ok[dates < ew_from + pd.Timedelta(days=FILTER_MA * 1.5)] = True   # not enough equal-weight history yet: Nifty decides
    WHY.update(nifty=nifty_ok, ew=ew_ok)
    if CRASH_FILTER == "strict": nifty_ok = nifty_ok & ew_ok   # 'inside' needs both
    gr = g.pct_change().fillna(0).where(lambda x: x.abs() < 0.15, 0)
    st = json.load(open(STATE)) if os.path.exists(STATE) else {}
    if not st:
        t = len(dates) - 1; day = dates[t]
        st = {"start": str(day.date()), "start_eq": START_EQ, "filter_ma": FILTER_MA, "cash": START_EQ, "holdings": {}, "history": [], "last_day": str(day.date())}
        rec = rebalance(st, M, t, day, nifty_ok.iloc[t], gold_ok.iloc[t]); st["history"].append({"day": str(day.date()), "equity": round(equity(st), 2), "nifty": float(n.iloc[t])})
        print("started:", json.dumps(rec)[:600]); alert(rec, st)
    else:
        last = pd.Timestamp(st["last_day"]); todo = [i for i, d in enumerate(dates) if d > last]
        for t in todo:
            day = dates[t]; R = M["R"].iloc[t]
            for x in list(st["holdings"]):
                r = R.get(x)
                if r is not None and np.isfinite(r): st["holdings"][x] *= 1 + r
                elif M["C"].iloc[max(0, t - 5):t + 1][x].isna().all(): st["cash"] += st["holdings"].pop(x) * (1 - COST)   # not traded for a week: out at last price
            hide_r = LIQ if st.get("inside", True) or st.get("hide") != "GOLDBEES" else float(gr.iloc[t])
            st["cash"] *= 1 + hide_r
            if day.month != pd.Timestamp(st["last_day"]).month:
                rec = rebalance(st, M, t, day, nifty_ok.iloc[t], gold_ok.iloc[t]); print("reshuffle:", json.dumps(rec)[:600]); alert(rec, st)
            elif exit_rule(day) and st.get("inside", True) and st["holdings"] and not bool(nifty_ok.iloc[t]):
                rec = daily_exit(st, M, t, day, gold_ok.iloc[t], exit_rule(day)); print(rec["exit_kind"], "exit:", json.dumps(rec)[:400]); alert(rec, st)
            st["last_day"] = str(day.date()); st["history"] = (st.get("history") or [])[-800:] + [{"day": str(day.date()), "equity": round(equity(st), 2), "nifty": float(n.iloc[t])}]
        print("processed", len(todo), "new day(s); equity", round(equity(st)), "holdings", len(st["holdings"]))
    st["crash_filter"] = CRASH_FILTER; st["exit_rule"] = ("Mondays only from " + EXIT_FROM + (", every day before" if DAILY_EXIT else ", none before")) if WEEKLY_EXIT else ("every day" if DAILY_EXIT else "none (monthly only)"); st["updated"] = str(pd.Timestamp.now("UTC"))
    if not os.environ.get("NO_SAVE"):
        os.makedirs(os.path.dirname(STATE) or ".", exist_ok=True); json.dump(st, open(STATE, "w"), indent=1, default=float)
    return st
if __name__ == "__main__": run()
