"""India paper bot 21 (from Dec 2026): momentum INDEX FUND + strict crash filter. VIRTUAL money, no broker, no alerts. Research only, not financial advice.
For small amounts (under about Rs 2 lakh), where buying 5-20 stocks in whole shares does not work; a mutual fund takes any amount.
Rules = 'M2' in scripts/india_pit.py MODE=small (research branch, tested Dec 7 2026 on corrected NSE data 1998-2026 with a copy of the index):
  * First NSE trading day of each month, at the close: if the strict crash filter is ON (Nifty 50 AND the equal-weight average of the 500
    most-traded stocks both above their 100-day averages at the previous close; the same signal as paper bots 13 and 20), hold the
    UTI Nifty200 Momentum 30 Index Fund (Direct, Growth; AMFI scheme 148703; nil exit load). Otherwise hold GOLDBEES while gold is above
    its 100-day average, else a liquid fund (~6%/yr).
  * Checked once a month; from the January 2027 check also every Monday (WEEKLY_EXIT=1 EXIT_FROM=2027-01-01, Dec 8 2026, Sai said yes):
    if the fund is held and the strict filter is off at the previous close, switch to GOLDBEES (if trending) or the liquid fund at Monday's NAV,
    and wait for the next monthly check. Tested Dec 8 (india_pit.py MODE=smallweekly): index copy 26.1% vs 24.1%/yr, worst -34% vs -42%;
    real fund Apr 2021-2026 20.9% vs 20.8%, worst -25% vs -27%. A silent twin (data/paper_india_momfund_monthly_state.json) keeps the monthly-only rule.
  * 0.25% per switch, the first buy included (as in the test). The fund is valued at its daily NAV (AMFI, via api.mfapi.in); a mutual-fund
    order placed before 3 pm gets that day's NAV. A day is processed only once the fund's NAV for it is out (it comes late in the evening),
    so the bot can trail the market by a day and catches up on the next run.
  Backtest (copy of the index, 1998-2026): 24.1%/yr before tax, worst -42%. Real fund Apr 2021-Dec 2026: held 13.6%/yr (worst -31.5%),
  with the filter 20.8%/yr (worst -27%), vs 14.1% for the Nifty ETF + filter. The index copy ran ~8 pts/yr above the real fund since 2021: plan on less.
State: data/paper_india_momfund_state.json (fund units; the 'fund_nav' column lets the dashboard show the fund held without the filter).
DRY=1: fake data (tests); FAKE_NAV_LATE=1 drops the fake NAV's last day."""
import os, sys, json, urllib.request, datetime as dt
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paper_india_mom as PM
STATE = os.environ.get("STATE", "data/paper_india_momfund_state.json")
START_EQ = float(os.environ.get("START_EQ", "100000")); SWITCH = 0.0025; FILTER_MA = 100
SCHEME, FUND = "148703", "UTI Nifty200 Momentum 30 Index Fund"
NAME = {"FUND": FUND, "GOLDBEES": "GOLDBEES", "LIQUID": "Liquid fund"}
def fund_nav(dates):
    if PM.DRY:
        rng = np.random.default_rng(PM.FAKE_SEED + 21); s = pd.Series(20 * np.exp(np.cumsum(rng.normal(0.0006, 0.014, len(dates)))), index=dates)
        return s.iloc[:-1] if os.environ.get("FAKE_NAV_LATE") else s
    j = json.loads(urllib.request.urlopen(urllib.request.Request(f"https://api.mfapi.in/mf/{SCHEME}", headers={"User-Agent": "Mozilla/5.0"}), timeout=60).read())
    pts = {}
    for r in j.get("data", []):
        try: pts[pd.Timestamp(dt.datetime.strptime(r["date"], "%d-%m-%Y"))] = float(r["nav"])
        except Exception: pass
    return pd.Series(pts, dtype=float).sort_index()
def value(st, P, t): return st["units"] * float(P[st["asset"]].iloc[t])
def check(st, P, t, day, inside, nifty_ok, ew_ok, gold_ok):
    """monthly check at the close of day t: fund while the filter is on, else gold if trending, else liquid"""
    eq0 = value(st, P, t) if st.get("asset") else st["cash0"]
    new = "FUND" if inside else ("GOLDBEES" if gold_ok else "LIQUID"); old = st.get("asset")
    eq = eq0 if new == old else eq0 * (1 - SWITCH)
    st["asset"] = new; st["units"] = eq / float(P[new].iloc[t]); st.pop("cash0", None)
    st["inside"] = bool(inside); st["hide"] = None if inside else new
    rec = {"day": str(day.date()), "inside": bool(inside), "hide": None if inside else NAME[new], "asset": NAME[new], "switched": new != old,
           "sells": [NAME[old]] if old and new != old else [], "buys": [NAME[new]] if new != old else [], "hold": [NAME[new]],
           "turnover_pct": 0.0 if new == old else (100.0 if old is None else 200.0), "cost": round(eq0 - eq, 0), "equity": round(eq, 0),
           "nav": round(float(P["FUND"].iloc[t]), 4), "nifty_ok": bool(nifty_ok), "ew_ok": bool(ew_ok), "gold_ok": bool(gold_ok)}
    st["checks"] = (st.get("checks") or [])[-36:] + [rec]; return rec
def run():
    C, PC, O, V = PM.load_recent(); M = PM.market(C, PC, O, V); dates = M["C"].index
    n, g = PM.ext(dates)
    try: nav = fund_nav(dates)
    except Exception as e: print("bot 21: fund NAV not available today, nothing changed:", str(e)[:200]); return None
    if nav.empty: print("bot 21: fund NAV empty, nothing changed"); return None
    nifty_ok = (n > n.rolling(FILTER_MA).mean()).shift(1, fill_value=False); gold_ok = (g > g.rolling(100).mean()).shift(1, fill_value=False)
    ewi, ew_from = PM.ew_index(M); ew_ok = (ewi > ewi.rolling(FILTER_MA).mean()).shift(1, fill_value=False)
    if ew_from is not None: ew_ok[dates < ew_from + pd.Timedelta(days=FILTER_MA * 1.5)] = True   # same warm-up rule as bots 13 and 20
    inside = nifty_ok & ew_ok
    keep = dates <= nav.index.max(); dates = dates[keep]
    if not len(dates): print("bot 21: no NSE day with a fund NAV yet"); return None
    gr = g.pct_change().fillna(0).where(lambda x: x.abs() < 0.15, 0)
    P = {"FUND": nav.reindex(nav.index.union(dates)).ffill().reindex(dates), "GOLDBEES": (1 + gr).cumprod().reindex(dates),
         "LIQUID": pd.Series((1 + PM.LIQ) ** np.arange(len(dates)), index=dates)}
    st = json.load(open(STATE)) if os.path.exists(STATE) else {}
    def row(t): return {"day": str(dates[t].date()), "equity": round(value(st, P, t), 2), "nifty": float(n.iloc[t]), "fund_nav": round(float(P["FUND"].iloc[t]), 4)}
    if not st:
        t = len(dates) - 1; day = dates[t]
        st = {"start": str(day.date()), "start_eq": START_EQ, "filter_ma": FILTER_MA, "fund": FUND, "scheme": SCHEME, "cash0": START_EQ, "history": [], "last_day": str(day.date())}
        rec = check(st, P, t, day, inside.iloc[t], nifty_ok.iloc[t], ew_ok.iloc[t], gold_ok.iloc[t]); st["history"].append(row(t)); print("started:", json.dumps(rec))
    else:
        last = pd.Timestamp(st["last_day"]); todo = [i for i, d in enumerate(dates) if d > last]
        for t in todo:
            day = dates[t]
            if day.month != pd.Timestamp(st["last_day"]).month:
                rec = check(st, P, t, day, inside.iloc[t], nifty_ok.iloc[t], ew_ok.iloc[t], gold_ok.iloc[t]); print("monthly check:", json.dumps(rec))
            elif PM.WEEKLY_EXIT and PM.exit_rule(day) == "monday" and st.get("asset") == "FUND" and not bool(inside.iloc[t]):   # Dec 8: Monday exit
                rec = check(st, P, t, day, False, nifty_ok.iloc[t], ew_ok.iloc[t], gold_ok.iloc[t]); rec.update(daily_exit=True, exit_kind="monday"); print("monday exit:", json.dumps(rec))
            st["last_day"] = str(day.date()); st["history"] = (st.get("history") or [])[-800:] + [row(t)]
        print("processed", len(todo), "new day(s); equity", round(value(st, P, len(dates) - 1)), "in", NAME[st["asset"]], "| fund NAV through", str(nav.index.max().date()))
    t = len(dates) - 1; st["holdings"] = {NAME[st["asset"]]: round(value(st, P, t), 2)}; st["cash"] = 0.0
    st["filter_now"] = {"day": str(dates[t].date()), "nifty_ok": bool(nifty_ok.iloc[t]), "ew_ok": bool(ew_ok.iloc[t]), "gold_ok": bool(gold_ok.iloc[t])}
    st["exit_rule"] = ("Mondays only from " + PM.EXIT_FROM) if PM.WEEKLY_EXIT else "none (monthly check only)"
    st["updated"] = str(pd.Timestamp.now("UTC"))
    if not os.environ.get("NO_SAVE"):
        os.makedirs(os.path.dirname(STATE) or ".", exist_ok=True); json.dump(st, open(STATE, "w"), indent=1, default=float)
    return st
if __name__ == "__main__": run()
