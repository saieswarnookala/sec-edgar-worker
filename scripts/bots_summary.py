"""One table of every bot (live + paper), Dec 5 2026 (India bots 20, 21 and the Monday-exit twins added Dec 7). Reads the paper bots' state files in data/ and writes data/bots_summary.json + .csv.
Returns are since each bot's start on its nominal starting money (costs included); the benchmark is SPY / Nifty 50 (price) / buy-and-hold
over the same days. The live Robinhood bot's money stays on the VM (private), so it shows trade stats only. Research only, not advice."""
import json, os, csv, sys
D = "data"
def load(f):
    p = os.path.join(D, f); return json.load(open(p)) if os.path.exists(p) else None
def pct(a, b): return round(100 * (b / a - 1), 2) if a and b else None
SPY, NIFTY = {}, {}
for f in os.listdir(D):
    if f.startswith("paper_") and f.endswith("_state.json"):
        for h in (load(f) or {}).get("history") or []:
            d = h.get("today") or h.get("day")
            if d and h.get("spy"): SPY.setdefault(d, h["spy"])
            if d and h.get("nifty"): NIFTY.setdefault(d, h["nifty"])
def bench(m, d0, d1):
    ks = sorted(m); a = [k for k in ks if k >= d0][:1]; b = [k for k in ks if k <= d1][-1:]
    return pct(m[a[0]], m[b[0]]) if a and b else None
ROWS = []
def add(id_, name, market, kind, status, what, f, key="equity", start_money=None, bench_kind="SPY", backtest="", twin_of=None, note="", first_filter=None, hold_key=None, py=None, dd=None):
    st = load(f); h = [x for x in ((st or {}).get("history") or []) if (first_filter or (lambda x: True))(x)]
    if not h or key not in h[-1]: ROWS.append(dict(id=id_, name=name, market=market, kind=kind, status=status, what=what, note=note or "no data yet", backtest=backtest, backtest_per_year=py, backtest_worst=dd)); return
    d0 = h[0].get("today") or h[0].get("day"); d1 = h[-1].get("today") or h[-1].get("day")
    v0 = start_money or h[0][key]; v1 = h[-1][key]; r = pct(v0, v1)
    if bench_kind == "SPY": b = bench(SPY, d0, d1); bn = "SPY"
    elif bench_kind == "NIFTY": b = bench(NIFTY, d0, d1); bn = "Nifty 50"
    else: b = pct(h[0][hold_key], h[-1][hold_key]) if hold_key else None; bn = bench_kind
    ROWS.append(dict(id=id_, name=name, market=market, kind=kind, status=status, what=what, started=d0, latest=d1, days=len({(x.get("today") or x.get("day")) for x in h}),
                     start_value=round(v0, 2), latest_value=round(v1, 2), return_pct=r, benchmark=bn, benchmark_pct=b, vs_benchmark_pts=round(r - b, 2) if r is not None and b is not None else None,
                     backtest=backtest, backtest_per_year=py, backtest_worst=dd, twin_of=twin_of, note=note))
# ---- live (values private)
ROWS.append(dict(id="LIVE", name="US dip bot v3.2 (Robinhood, real money)", market="US", kind="Live", status="Live",
    what="S&P 500 dips 10%+ vs SPY over 5 days, above 200-day avg; 15-min checks, sell at +5% or 3:47 bounce, max 5 days; 10 slots; earnings filter; idle money in Clear Leader / IEF / cash",
    started="2026-11-18", backtest="30.3%/yr, worst -16.8% (5-min replay 2016-2026; ~25%/yr without 2026)", backtest_per_year=30.3, backtest_worst=-16.8,
    note="Money stays on the VM (private). Audit Nov 19-Dec 5: 16 round trips, avg +3.96%/trade, 94% winners (replay avg +0.76%, 66%); every buy a real dip; 15/16 sells on time."))
ROWS.append(dict(id="CONF", name="Confidential momentum sleeve (live, $200)", market="US", kind="Live", status="Live", what="(kept confidential)", note="Values on the private dashboard only."))
# ---- US paper
ROWS[-2]["kind"] = "Live"
add("12", "Dip bot v3.2 (paper twin of the live rules)", "US", "Paper", "Keep", "Same rules as the live bot, virtual $10k", "paper_v32_state.json", start_money=10000, backtest="30.3%/yr, worst -16.8% (replay 2016-2026)", py=30.3, dd=-16.8)
add("12t", "  v3.0 twin (3:45 only, same days)", "US", "Twin", "Twin", "Plain v3.0 on the same prices", "paper_v32_state.json", key="twin_equity", start_money=10000, backtest="27.2%/yr, worst -15.8% (replay)", twin_of="12", py=27.2, dd=-15.8)
add("19", "Dip bot v3.3", "US", "Paper", "Watch", "v3.2 + strength sizing (1.5x/0.5x) + skip earnings dips + sector-wide dips 1.5x", "paper_v33_state.json", start_money=10000, backtest="33.9%/yr, worst -16.9% (replay); long test 2013-2026 ~even with v3.2", py=33.9, dd=-16.9)
add("19l", "  v3.3-lite", "US", "Twin", "Twin", "v3.2 + skip earnings dips + sector-wide 1.5x", "paper_v33_state.json", key="lite_equity", start_money=10000, backtest="31.6%/yr, worst -15.6% (replay)", twin_of="19", py=31.6, dd=-15.6)
add("19c", "  v3.3 + no re-buy 31 days after a -5% loss", "US", "Twin", "Twin", "cool-off rule", "paper_v33_state.json", key="cool_equity", start_money=10000, backtest="34.6%/yr, worst -17.0% (replay)", twin_of="19", py=34.6, dd=-17.0)
add("19t", "  v3.2 twin (same days as bot 19)", "US", "Twin", "Twin", "Plain v3.2 on the same prices", "paper_v33_state.json", key="twin_equity", start_money=10000, backtest="30.3%/yr (replay)", twin_of="19", py=30.3, dd=-16.8)
add("10", "Dip bot v3.0", "US", "Paper", "Merged", "Dip rules + ETF dips + IEF bonds when SPY is weak (3:45 only)", "paper_v3_state.json", start_money=10000, backtest="27.2%/yr, worst -15.8% (replay); 21.9% live-like 1999-2026", py=27.2, dd=-15.8)
add("11", "Dip bot v3.1", "US", "Paper", "Watch", "v3.0 + 2 earnings-drift slots", "paper_v31_state.json", start_money=10000, backtest="+0.5-1%/yr over v3.0 (1999-2026), faded since 2021")
add("1", "Original dip bot (Alpaca paper, own account)", "US", "Paper", "Merged", "Dip rules, 3:45 market-on-close, Clear Leader parking", "paper_dip_state.json", first_filter=lambda x: x.get("own_account") and not x.get("dry"), backtest="14.9%/yr realistic 1998-2026 (old rules)", py=14.9, dd=None)
add("2", "Volatility-sized dips", "US", "Paper", "Watch", "Position size 0.5x-1.5x with market jumpiness", "paper_dip_vol_state.json", start_money=10000, backtest="16.1%/yr, worst -25% (gain mostly 2008-09)", py=16.1, dd=-25.0)
add("5", "ETF dips in free slots", "US", "Paper", "Merged", "29 index/sector ETFs down 5%+ in 5 days fill free slots", "paper_dip_etf_state.json", start_money=10000, backtest="merged into v3.0")
add("5t", "  twin without ETF dips", "US", "Twin", "Twin", "same days, no ETFs", "paper_dip_etf_state.json", key="twin_equity", start_money=10000, twin_of="5")
add("6", "Tuned dips (8%, 150-day, hold 7) + ETF dips", "US", "Paper", "Watch", "looser dip settings", "paper_dip_tuned_state.json", start_money=10000, backtest="20.9%/yr, worst -19% (ideal fills 1999-2026)", py=20.9, dd=-19.0)
add("7", "6 dip + 4 earnings-drift slots", "US", "Paper", "Merged", "replaced by v3.1", "paper_mix_state.json", start_money=10000, backtest="15.8%/yr, worst -24% (2004-2026)", py=15.8, dd=-24.0)
add("8", "Skip heavily shorted dips", "US", "Paper", "Watch", "skip if days-to-cover >= 5", "paper_short_state.json", start_money=10000, backtest="small, noisy gain 2018-2026")
add("8t", "  twin without the short filter", "US", "Twin", "Twin", "same days", "paper_short_state.json", key="twin_equity", start_money=10000, twin_of="8")
add("9", "Bonds (IEF) instead of cash", "US", "Paper", "Merged", "IEF when SPY is weak", "paper_bond_state.json", start_money=10000, backtest="15.1%/yr vs 13.4% with cash (1999-2026)", py=15.1, dd=-19.0)
add("9t", "  twin that keeps cash", "US", "Twin", "Twin", "same days", "paper_bond_state.json", key="twin_equity", start_money=10000, twin_of="9", backtest="13.4%/yr, worst -28% with cash (1999-2026)", py=13.4, dd=-28.0)
add("3", "Earnings drift (Alpaca $100k)", "US", "Paper", "Watch", "buy after a 4-6%+ earnings-day beat vs SPY, hold 60 days", "paper_drift_state.json", start_money=100000, backtest="~13%/yr, worst -51%; faded since 2021", py=13.0, dd=-51.0)
add("15", "Crypto trend (BTC + ETH halves)", "Crypto", "Paper", "Watch", "hold each coin above its 50-day average, else T-bills", "paper_crypto_state.json", start_money=10000, bench_kind="Buy and hold BTC+ETH", hold_key="hold_both", backtest="see crypto lab rounds 1-3")
# ---- India paper
add("13", "India momentum basket (strict filter; Monday exit from Jan 2027)", "India", "Paper", "Keep", "Top 20 of 500 most-traded NSE by (6m+12m)/vol, monthly; out when Nifty OR equal-weight 500 below 100-day avg -> gold/liquid; from Jan 2027 also sells all on a Monday when the filter is off", "paper_india_mom_state.json", start_money=1_000_000, bench_kind="NIFTY", backtest="31.4%/yr, worst -31.9% with the Monday exit (29.6%, -43.6% without), NSE 1998-2026 corrected; liquid fund only, no gold: 28.2% (21.4% since 2009)", py=31.4, dd=-31.9)
add("13o", "  old exit rule: no mid-month exit (twin)", "India", "Twin", "Twin", "same book, never sells between reshuffles", "paper_india_mom_oldexit_state.json", start_money=1_000_000, bench_kind="NIFTY", backtest="29.6%/yr, worst -43.6% (1998-2026)", twin_of="13", py=29.6, dd=-43.6)
add("13n", "  old Nifty-only filter (twin)", "India", "Twin", "Twin", "same book, Nifty 100-day only", "paper_india_mom_nifty_state.json", start_money=1_000_000, bench_kind="NIFTY", backtest="24.9%/yr, worst -34.6% realistic", twin_of="13", py=24.9, dd=-34.6)
add("13x", "  200-day Nifty filter (twin)", "India", "Twin", "Twin", "original 200-day filter", "paper_india_mom200_state.json", start_money=1_000_000, bench_kind="NIFTY", backtest="22.5%/yr, worst -42.6% realistic", twin_of="13", py=22.5, dd=-42.6)
add("20", "India top 5 of 200 (Monday exit from Jan 2027; daily exit before)", "India", "Paper", "Keep", "Top 5 of the 200 most-traded, kept while in the top 8, whole shares, Rs 2 lakh; strict filter; mid-month exit", "paper_india_top5_state.json", start_money=200_000, bench_kind="NIFTY", backtest="30.6%/yr, worst -44.8% with the Monday exit (26.6%, -45.3% daily exit), 1998-2026; liquid fund only, no gold: 27.6% (21.8% since 2009)", py=30.6, dd=-44.8)
add("20d", "  old daily exit (twin)", "India", "Twin", "Twin", "same book, checks the filter every evening", "paper_india_top5_daily_state.json", start_money=200_000, bench_kind="NIFTY", backtest="26.6%/yr, worst -45.3% (1998-2026)", twin_of="20", py=26.6, dd=-45.3)
add("21", "India momentum index fund + strict filter (Monday exit from Jan 2027)", "India", "Paper", "Keep", "UTI Nifty200 Momentum 30 index fund while the strict filter is on, else gold/liquid; checked monthly, plus a Monday exit from Jan 2027; Rs 1 lakh", "paper_india_momfund_state.json", start_money=100_000, bench_kind="NIFTY", backtest="24.1%/yr, worst -42% (index copy 1998-2026); real fund + filter 20.8% (2021-26), 12.3% without gold", py=24.1, dd=-42.0)
add("14", "India Alpha 50 (our version; strict filter + Monday exit from Jan 2027)", "India", "Paper", "Watch", "top 50 by 1-year alpha vs Nifty, quarterly; from Jan 2027 strict filter at the reshuffle + Monday exit", "paper_india_alpha_state.json", start_money=1_000_000, bench_kind="NIFTY", backtest="22.0%/yr, worst -47% (no costs); plan 17-20%. 1998-2026: 19.3%, -79.7%; + strict filter + Monday exit 20.6%, -38.2% (passed Dec 8)", py=22.0, dd=-47.0)
add("14f", "  Alpha 50 + Nifty-only 100-day filter (twin)", "India", "Twin", "Twin", "same + Nifty-only filter (failed the Dec 8 test)", "paper_india_alpha_filter_state.json", start_money=1_000_000, bench_kind="NIFTY", twin_of="14")
add("14o", "  old rule: no crash filter (twin)", "India", "Twin", "Twin", "bot 14 before Jan 2027: no filter, quarterly", "paper_india_alpha_old_state.json", start_money=1_000_000, bench_kind="NIFTY", twin_of="14", backtest="19.3%/yr, worst -79.7% (1998-2026)", py=19.3, dd=-79.7)
add("14m", "  re-picked monthly + strict filter + Monday exit (twin)", "India", "Twin", "Twin", "same basket re-picked every month", "paper_india_alpha_monthly_state.json", start_money=1_000_000, bench_kind="NIFTY", twin_of="14", backtest="25.6%/yr, worst -37.3% (1998-2026)", py=25.6, dd=-37.3)
add("21m", "  old rule: monthly check only (twin)", "India", "Twin", "Twin", "bot 21 without the Monday exit", "paper_india_momfund_monthly_state.json", start_money=100_000, bench_kind="NIFTY", twin_of="21", backtest="24.1%/yr, worst -42% (index copy 1998-2026)", py=24.1, dd=-42.0)
add("IND", "India dip bot (before-close)", "India", "Paper", "Dropped", "US dip rules on NSE (12% vs Nifty, top 200)", "paper_india_close_state.json", start_money=1_000_000, bench_kind="NIFTY", backtest="14.0%/yr, worst -19.5% = Nifty; loses after tax", py=14.0, dd=-19.5)
out = {"built": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "note": __doc__, "rows": ROWS}
json.dump(out, open(os.path.join(D, "bots_summary.json"), "w"), indent=1)
cols = ["id", "name", "market", "kind", "status", "started", "latest", "days", "start_value", "latest_value", "return_pct", "benchmark", "benchmark_pct", "vs_benchmark_pts", "backtest_per_year", "backtest_worst", "backtest", "what", "note", "twin_of"]
with open(os.path.join(D, "bots_summary.csv"), "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore"); w.writeheader(); [w.writerow(r) for r in ROWS]
for r in ROWS: print(f"{r['id']:4s} {r['name'][:48]:48s} {r.get('started') or '':10s} {str(r.get('return_pct')):>7s}% vs {r.get('benchmark') or '':8s} {str(r.get('benchmark_pct')):>7s} | bt {r.get('backtest_per_year')} / {r.get('backtest_worst')}")
