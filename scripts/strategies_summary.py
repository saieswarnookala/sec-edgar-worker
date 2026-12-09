"""Every strategy we have tested, one row each (Dec 5 2026; India rows updated Dec 7; Dec 8 tests added): ideas/catalog.json (to Nov 22) + status updates + Nov 23 - Dec 5 tests.
Writes data/strategies_summary.csv for the 'all strategies' dashboard. Research only, not financial advice."""
import json, csv
C = json.load(open("ideas/catalog.json"))
UPD = {   # status / wording changes since the catalogue was built
 "us_dip_live_robinhood": dict(title="Original live dip rules (Robinhood, Nov 9-23)", status="MERGED", verdict="Replaced by v3.0 (Nov 23), then v3.2 (Nov 25)."),
 "us_dip_v3_0_etf_dips_bonds": dict(status="MERGED", verdict="Was live Nov 23-25; replaced by v3.2."),
 "us_dip_v3_2_intraday_target5": dict(status="LIVE", result="30.3%/yr, worst -16.8% (5-minute replay 2016-2026); ~25%/yr without 2026; double costs 27.7%.",
                                      verdict="Live since Nov 25 2026 (Robinhood). Plan on 20-25%/yr."),
 "in_momentum_bot13": dict(result="NSE 1998-2026 (corrected Dec 7, 4 parts, realistic fills): 29.6%/yr, worst -43.6% with the strict filter; with the Monday exit 31.4%, -31.9% (after tax 24.7% vs 23.7%).",
                           verdict="Paper bot 13; moves to the strict crash filter and the Monday exit at the January 2027 reshuffle."),
 "in_momentum_100day_filter": dict(status="MERGED", verdict="Superseded by the strict filter (Nifty AND equal-weight top 500), Dec 5."),
}
NEW = [  # (file, title, market, status, date, result, verdict)
 ("us_dip_earnings_filter", "Skip dips around earnings (live bot)", "US", "LIVE", "2026-12-03", "Skip-earnings-dips alone: 31.2%/yr, worst -15.6% vs v3.2 30.5% / -16.8% (replay).", "Live since Dec 3 (calendar + SEC check)."),
 ("us_dip_v3_3", "Dip bot v3.3: strength sizing + skip earnings + sector-wide 1.5x (paper bot 19)", "US", "WATCH", "2026-11-30", "33.9%/yr, worst -16.9% (replay); long test 2013-2026 ~even with v3.2 (18.0 vs 17.8%); strength sizing alone deepens the worst drop to -19.7%.", "Paper since Nov 30; decide late January."),
 ("us_dip_v3_3_lite", "v3.3-lite: skip earnings + sector-wide 1.5x", "US", "WATCH", "2026-11-28", "31.6%/yr, worst -15.6% (replay).", "Twin inside paper bot 19."),
 ("us_dip_v3_4_quality", "v3.4: v3.3-lite + dip quality score", "US", "DROPPED", "2026-11-28", "31.0-31.2%/yr; skipping the same share at random gave 30.1-31.3%.", "Score adds nothing."),
 ("us_dip_earnings_beat", "Buy earnings-beat dips / skip misses", "US", "DROPPED", "2026-12-03", "31.0% vs 31.8%; random placebos 29.9-32.7%.", "Noise."),
 ("us_dip_connors_filters", "Connors RSI(2) / IBS / ConnorsRSI entry filters", "US", "DROPPED", "2026-12-04", "Best (IBS < 0.3) 29.1% vs random skips 27.6-30.0%; none beat v3.2.", "Noise."),
 ("us_dip_next_day_limits", "Next-day limit-price entries", "US", "DROPPED", "2026-12-04", "25.7-26.8%/yr; only 6-24% of limits fill.", "Worse."),
 ("us_dip_afternoon_buys", "Afternoon-only daytime buys", "US", "DROPPED", "2026-12-04", "27.8-29.3%/yr vs 30.3%.", "Worse."),
 ("us_dip_smaller_dips", "Smaller dips (3/5/7%) with +2/3/5% targets", "US", "DROPPED", "2026-12-05", "7%: 20-21%/yr; 5%: 15-16%; 3%: 10-15%; double costs 0-15%. Random buy order worse still.", "Deeper dips bounce harder; 10% stays."),
 ("us_dip_overnight_only", "Overnight-only holds (buy 3:45, sell 9:35)", "US", "DROPPED", "2026-12-05", "19.9%/yr; v3.2 buys + sell all at 9:35 26.1%; sell at 9:35 if up 30.6% but worse in 2016-2020.", "Hold until the bounce."),
 ("us_ath_breakout", "All-time-high breakout", "US", "DROPPED", "2026-12-05", "6.9-7.8%/yr vs random 7.2-7.9%.", "No edge."),
 ("us_credit_gate", "Credit-spread (HY vs Treasury) risk gate", "US", "DROPPED", "2026-12-05", "Best 16.2%/yr, worst -20.3% but lagged 2013-2026 by 2.8 pts.", "Not robust."),
 ("us_trend_stack_daily", "Trend-following stacked 50% on the dip bot (home-made, daily test)", "US", "DROPPED", "2026-12-05", "16.6 -> 18.3%/yr, worst -27.3 -> -28.2% (1999-2026); real trend funds fall 17-27%, the home-made one 7%.", "Too small."),
 ("us_trend_stack_replay", "Trend stacked 50% on the v3.2 replay (home-made)", "US", "DROPPED", "2026-12-05", "+0.7 pt after a 1% cost; Sharpe 1.55 -> 1.49; beat only 69% of random overlays.", "Luck-sized."),
 ("us_trend_stack_real_funds", "Real managed-futures funds stacked 50% on v3.2", "US", "DROPPED", "2026-12-05", "2016-2026: AQMIX +0.8 pt, ASFYX -0.3 pt (worst -22.7%); DBMF +3.5 (2019+), KMLM +1.9 (2021+) only because 2022 is in their short history.", "Insurance for 2022-type years, not extra return."),
 ("us_value_quality", "US value + quality (cheap EBIT/TEV, high return on capital)", "US", "DROPPED", "2026-12-05", "Checked once on 2018-2026: 13.3%/yr vs SPY 14.9%, equal weight 12.9%; 65th percentile of random baskets. QVAL 11.5%.", "Value lagged; no edge."),
 ("us_short_term_momentum", "Short-term momentum in high-turnover stocks (proper turnover)", "US", "DROPPED", "2026-12-05", "2018-2026: 12.1%/yr vs equal weight 11.0%, SPY 14.1%; lost to equal weight even 2010-2017; 0.47 correlation with the dip bot.", "No edge in the S&P 500 after costs."),
 ("us_tbill_cash", "Earn T-bill interest on idle cash", "US", "WATCH", "2026-12-05", "+0.2 pt/yr.", "Switch on in Robinhood (to do)."),
 ("us_fill_cost_tracking", "Live fill-cost tracking", "US", "TOOL", "2026-12-03", "+0.03% round trip over 24 fills vs 0.16% assumed.", "Verdict at 100 trades (~late January)."),
 ("us_live_audit", "Live audit (decisions vs rules and replay)", "US", "TOOL", "2026-12-05", "Nov 19-Dec 5: every buy a real dip, no real misses, 15/16 sells on time.", "Run monthly: node live-dip.mjs audit."),
 ("us_confidential_sleeve", "Confidential momentum sleeve", "US", "LIVE", "2026-12-01", "(kept confidential)", "Live with $200."),
 ("in_momentum_strict_filter", "India momentum: strict crash filter (Nifty AND equal-weight 500 above 100-day)", "India", "KEEP", "2026-12-05", "Realistic 2009-2026: 29.7%/yr, worst -26.2% vs 24.9% / -34.6%; passed all 18 start days, 80/120/150-day versions, double costs and 300 random timings.", "Paper bot 13 from the January reshuffle; hindsight risk, expect a few points over the old rule."),
 ("in_momentum_combination", "India momentum 'combination' (top 750, quarterly, score-weighted, breadth filter)", "India", "DROPPED", "2026-12-04", "33.5%/yr but worst -41.6% (unlucky start day -53.5%).", "Drops too deep."),
 ("in_momentum_combo_strict", "Combination + strict crash filter", "India", "DROPPED", "2026-12-05", "31.8%/yr, worst -28.2%; typical start-day worst drop -36% vs -30% for the strict filter alone; behind it in 2019-2026 (30.2 vs 33.1%).", "+2 pts not worth the deeper drops."),
 ("in_momentum_realistic", "India momentum: realistic version for a US person (rupee cash / T-bills, no PFIC funds)", "India", "REF", "2026-12-04", "21.5%/yr, worst -35.6% (liquid parking) vs 24.9% with gold.", "For your own money; an India resident can use gold."),
 ("in_value_iima", "India value vs momentum (IIMA factor data)", "India", "DROPPED", "2026-12-05", "Value works (+2.1%/yr 2009-2018, +12.2% 2019-2025) but correlates 0.38 with the basket; a 30% value mix deepens the worst drop -31 -> -40%.", "Don't buy India company data."),
 ("in_monday_exit", "India momentum: Monday exit (sell all on a Monday when the strict filter is off; wait for the next reshuffle)", "India", "KEEP", "2026-12-07", "20 stocks: 31.4%/yr, worst -31.9% vs 29.6% / -43.6% without (NSE 1998-2026); after lot-by-lot tax 24.7% vs 23.7%; passed 6/6 timing, 6/7 exit and 4/4 long-history checks. About half the sells are false alarms (median cost 4.7% of the money sold); the good ones saved up to 34%.", "Paper bots 13 and 20 use it from the January 2027 reshuffle."),
 ("in_top5_of_200", "India top 5 of the 200 most-traded + Monday exit (paper bot 20)", "India", "KEEP", "2026-12-07", "Monday exit: 30.6%/yr, worst -44.8% (daily exit 26.6%, -45.3%); after tax 24.3% at Rs 2 lakh (21.1%); Rs 2 lakh whole shares 25.0% (20.9%); 17/21 + 4/4 real-world + 6/6 timing checks; trust medium.", "Paper bot 20 (Rs 2 lakh, whole shares); the pick for Rs 2-10 lakh."),
 ("in_momentum_fund_filter", "India momentum index fund (UTI Nifty200 Momentum 30) + strict filter (paper bot 21)", "India", "KEEP", "2026-12-07", "Index copy 1998-2026: 24.1%/yr, worst -42% (after tax 17.9% vs 9.6% for the ETF + filter); real fund + filter 20.8% (Apr 2021-Dec 2026) vs 14.1%.", "Paper bot 21 from Dec 7 2026 (Rs 1 lakh); idea for under Rs 2 lakh."),
 ("in_nifty_etf_filter", "India Nifty 50 ETF + strict crash filter", "India", "REF", "2026-12-07", "13.8%/yr, worst -30.5% (1998-2026) vs 13.1% / -59.5% for holding the index.", "The pick for under Rs 2 lakh; the yardstick for the others."),
 ("in_daily_exit_20", "India 20 stocks + daily exit", "India", "DROPPED", "2026-12-07", "27.6%/yr, worst -34.1% vs 29.6% / -43.6% without; cost 3.9 pts/yr since 2009; failed 1 of 7 checks.", "Replaced by the Monday exit."),
 ("in_buyback_filter_on", "India momentum: buy back the day the filter turns on", "India", "DROPPED", "2026-12-07", "20 stocks 30.7%/yr but worst -49.5% and 24.0% since 2016 (vs 29.5%); top 5 29.2%, all of the gain before 2009.", "Dropped."),
 ("in_monday_plus_buyback", "India momentum: Monday exit + quick buy-back", "India", "DROPPED", "2026-12-07", "33.2% (20 stocks) / 32.6% (top 5) overall but worse since 2009.", "Dropped."),
 ("in_lowvol_fund_filter", "India low-volatility index fund (+ filter) and Nifty/gold/cash 6-month switch", "India", "DROPPED", "2026-12-07", "14.5% / 13.8% and 12.4%/yr: no better than the Nifty ETF + filter.", "Dropped."),
 ("in_buyback_tenders", "India buyback tender offers", "India", "WATCH", "2026-12-05", "Not tested yet (needs hand-collected NSE/BSE data).", "Fits an India resident as a small shareholder."),
 ("in_small_monday", "India small-money picks + Monday exit (Nifty 50 ETF + filter; momentum index fund + filter)", "India", "KEEP", "2026-12-08", "Nifty ETF + filter 15.2%/yr vs 14.0% checked monthly (worst -31.6% vs -30.2%; real NIFTYBEES 2009-26 16.8% vs 14.6%); momentum fund copy 26.1% vs 24.1% (worst -34.2% vs -42.0%; real UTI fund 2021-26 20.9% vs 20.8%).", "Passed all 7 rules. Adopted Dec 8: bot 21 and the Nifty pick from the January 2027 check (bot 21 twin keeps the monthly-only rule)."),
 ("in_alpha_strict_monday", "India Alpha 50 + strict filter + Monday exit (bot 14 from Jan 2027)", "India", "KEEP", "2026-12-08", "20.6%/yr, worst -38.2% vs bot 14 today 19.3%, -79.7%; re-picked monthly 25.6%, -37.3%; Nifty-only filter twin 18.0%, -54.7% (failed).", "Passed. Adopted Dec 8: bot 14 switches at the January 2027 reshuffle; monthly version and the old rule run as silent twins."),
 ("in_lowattn", "India less-traded momentum stocks (least-traded 20 of the top 40; or skip last-month trading spikes)", "India", "DROPPED", "2026-12-08", "20 stocks 29.6% / 28.7% vs 31.4% today; top 5 30.2% / 30.3% vs 30.5%; beat only 40% of random picks; worse after tax.", "No gain. Published result (19% vs 9%) used turnover vs market cap; our data has traded value only."),
 ("in_taxsmart", "India tax-smart selling (keep a winner until it turns long-term)", "India", "DROPPED", "2026-12-08", "Never triggered in 28 years: 81% of money sold within 3 months; typical hold 35 days (top 5: 23). After tax unchanged 24.7% / 24.2%.", "Nothing to wait for."),
 ("in_liquid_only", "India: wait in a liquid fund only, never gold", "India", "REF", "2026-12-08", "20 stocks 28.2% vs 31.4% with gold (2009-26: 21.4% vs 28.4%); top 5 27.6% vs 30.5% (21.8% vs 28.5%); worst falls same or smaller. Real NIFTYBEES + filter 2009-26 10.9% vs 16.8%; real UTI fund + filter 2021-26 12.3% vs 20.9%.", "Kept gold (liquid only failed the switch rule), but plan as if gold won't help: since 2009 most of the extra return came from gold. 2026: filter off 178 of 229 days, Nifty and the rest disagreed 107 days (typical 27)."),
 ("us_tom_parking", "US turn-of-month parking for idle cash", "US", "DROPPED", "2026-12-08", "2003-2026: 4.2% (turn-of-month + trend) and 8.1% (turn-of-month only) vs 9.2% for today's parking rule; worse in every period incl. since June 2024.", "Dropped."),
]
rows = []
for e in C:
    e = {**e, **UPD.get(e["file"], {})}
    rows.append({k: e.get(k, "") for k in ("file", "title", "market", "status", "date", "result", "verdict")})
for f, t, m, s, d, r, v in NEW: rows.append(dict(file=f, title=t, market=m, status=s, date=d, result=r, verdict=v))
ORDER = ["LIVE", "KEEP", "NEXT", "WATCH", "TOOL", "REF", "MERGED", "DROPPED"]
rows.sort(key=lambda r: (ORDER.index(r["status"]) if r["status"] in ORDER else 99, {"US": 0, "India": 1, "Global": 2}.get(r["market"], 3), r["date"]), reverse=False)
LBL = {"LIVE": "Live", "KEEP": "Paper, keep", "NEXT": "Next live", "WATCH": "Watching", "TOOL": "Tool", "REF": "Reference", "MERGED": "Merged / replaced", "DROPPED": "Dropped"}
for r in rows: r["status_label"] = LBL.get(r["status"], r["status"])
with open("data/strategies_summary.csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=["file", "title", "market", "status", "status_label", "date", "result", "verdict"]); w.writeheader(); [w.writerow(r) for r in rows]
from collections import Counter
print(len(rows), Counter(r["status"] for r in rows))
