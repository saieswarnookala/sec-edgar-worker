"""Numbers-only table of every strategy with a tested return (Dec 5 2026; India rows added Dec 7), for the 'strategies by the numbers' dashboard.
Figures copied from the results files named in each note group (data/*.json on main and research branches) and ideas/catalog.json.
Sharpe only where the test recorded it (or computed here from a saved daily curve). Research only, not financial advice.
Columns: per_year / worst_drop in %, sharpe annualised; cmp = what the test compared it with, over the same years and basis."""
import csv
N = None
R = [  # id, name, market, status, test, per_year, worst_drop, sharpe, cmp, cmp_per_year, cmp_sharpe, note
 # --- US dip bot: 5-minute replay 2016-2026, costs in (intraday_final / v33 / v34 / overnight / dipsize / trendstack / ex2 json)
 ("us_v32", "Dip bot v3.2 (live)", "US", "LIVE", "2016-26 replay", 30.3, -16.8, 1.54, "SPY", 14.7, 0.87, "Live since Nov 25. Double costs 27.7%. Plan on 20-25%."),
 ("us_skip_earn", "Skip dips around earnings (live in v3.2 since Dec 3)", "US", "LIVE", "2016-26 replay", 31.2, -15.6, N, "v3.2", 30.5, N, "Smaller worst drop too."),
 ("us_v33", "v3.3: strength sizing + skip earnings + sector-wide 1.5x (paper bot 19)", "US", "WATCH", "2016-26 replay", 33.9, -16.9, 1.59, "v3.2", 30.5, 1.54, "Long test 2013-26 about even (18.0 vs 17.8%). Decide late January."),
 ("us_v33_lite", "v3.3-lite: skip earnings + sector-wide 1.5x", "US", "WATCH", "2016-26 replay", 31.5, -15.6, 1.59, "v3.2", 30.5, 1.54, "Twin inside paper bot 19."),
 ("us_v33_sizing", "Strength sizing alone (part of v3.3)", "US", "WATCH", "2016-26 replay", 31.0, -19.7, N, "v3.2", 30.5, N, "Deeper worst drop."),
 ("us_v34", "v3.4: v3.3-lite + dip quality score", "US", "DROPPED", "2016-26 replay", 31.2, -15.5, 1.58, "v3.3-lite", 31.5, 1.59, "Random skips gave 30.1-31.3% (Sharpe 1.54-1.59)."),
 ("us_v31", "v3.1: + 2 earnings-drift slots", "US", "WATCH", "2016-26 replay", 31.0, N, N, "v3.2", 30.5, N, "Worse in 2021-26."),
 ("us_sameday", "Same-day +5% sells", "US", "DROPPED", "2016-26 replay", 31.1, -16.8, N, "v3.2", 30.5, N, "Better in only 3 of 11 years."),
 ("us_sell935_up", "Sell at 9:35 if up at all", "US", "DROPPED", "2016-26 replay", 30.6, -17.0, N, "v3.2", 30.3, N, "Worse in 2016-20."),
 ("us_sell935_all", "v3.2 buys, sell everything at 9:35 next morning", "US", "DROPPED", "2016-26 replay", 26.1, -16.8, N, "v3.2", 30.3, N, ""),
 ("us_overnight_only", "Overnight only (buy 3:45, sell 9:35)", "US", "DROPPED", "2016-26 replay", 19.9, -16.2, N, "v3.2", 30.3, N, "Double costs 16.8%."),
 ("us_dip7", "Smaller dips: 7% dip, +3% target", "US", "DROPPED", "2016-26 replay", 20.7, -26.2, N, "v3.2", 30.3, N, "Double costs 14.8%."),
 ("us_dip5", "Smaller dips: 5% dip, +3% target", "US", "DROPPED", "2016-26 replay", 15.7, -34.6, N, "v3.2", 30.3, N, "Double costs 7.0%."),
 ("us_dip3", "Smaller dips: 3% dip, +3% target", "US", "DROPPED", "2016-26 replay", 15.2, -32.6, N, "v3.2", 30.3, N, "Double costs 5.3%."),
 ("us_connors", "Connors IBS < 0.3 entry filter", "US", "DROPPED", "2016-26 replay", 29.1, N, N, "v3.2", 30.3, N, "Random skips 27.6-30.0%."),
 ("us_limits", "Next-day limit-price entries (best)", "US", "DROPPED", "2016-26 replay", 26.8, N, N, "v3.2", 30.3, N, "Only 6-24% of limits fill."),
 ("us_afternoon", "Afternoon-only daytime buys (best)", "US", "DROPPED", "2016-26 replay", 29.3, N, N, "v3.2", 30.3, N, ""),
 ("us_earn_beat", "Buy earnings-beat dips, skip misses", "US", "DROPPED", "2016-26 replay", 31.0, N, N, "skip all earnings dips", 31.8, N, "Random 29.9-32.7%."),
 ("us_trend50", "Home-made trend stacked 50% on v3.2 (1% cost)", "US", "DROPPED", "2016-26 replay", 31.2, -16.5, 1.49, "v3.2", 30.5, 1.55, "Beat only 69% of random overlays."),
 ("us_aqmix50", "AQMIX fund stacked 50% on v3.2 (+1% cost)", "US", "DROPPED", "2016-26 replay", 31.3, -17.8, 1.49, "v3.2", 30.5, 1.55, ""),
 ("us_asfyx50", "ASFYX fund stacked 50% on v3.2 (+1% cost)", "US", "DROPPED", "2016-26 replay", 30.2, -22.7, 1.36, "v3.2", 30.5, 1.55, ""),
 ("us_dbmf50", "DBMF fund stacked 50% on v3.2 (+1% cost)", "US", "DROPPED", "2019-26 replay", 40.9, -18.2, 1.59, "v3.2 same years", 37.4, 1.65, "Short history that includes 2022."),
 ("us_kmlm50", "KMLM fund stacked 50% on v3.2 (+1% cost)", "US", "DROPPED", "Dec 2020-26 replay", 40.4, -16.3, 1.61, "v3.2 same years", 38.5, 1.65, "Short history that includes 2022."),
 ("us_v32_7030", "v3.2 70% + trend 30% (carved out)", "US", "DROPPED", "2016-26 replay", 22.6, -11.4, 1.58, "v3.2", 30.5, 1.55, "Smaller drops, much less return."),
 ("us_v30_replay", "v3.0 (live Nov 23-25)", "US", "REPLACED", "2016-26 replay", 27.2, -15.8, N, "SPY", 14.7, 0.87, "Replaced by v3.2."),
 # --- US dip bot: daily engine, long tests, costs in
 ("us_v30_long", "v3.0, long test", "US", "REPLACED", "1999-2026 daily", 16.6, -27.3, 0.95, "SPY", 8.6, 0.53, "Same rules as the replay row above."),
 ("us_orig_live", "Original live rules (Nov 9-23)", "US", "REPLACED", "1998-2026 daily", 14.9, -25.4, 0.87, "SPY (from 1999)", 8.6, 0.53, "Replaced by v3.0."),
 ("us_v30_15x", "v3.0 at 1.5x leverage", "US", "WATCH", "1999-2026 daily", 20.2, -34.0, N, "v3.0 at 1x", 16.6, 0.95, "Return and drops scale together."),
 ("us_v30_2x", "v3.0 at 2x leverage", "US", "WATCH", "1999-2026 daily", 23.7, -41.0, N, "v3.0 at 1x", 16.6, 0.95, ""),
 ("us_vol_sizing", "Volatility sizing", "US", "WATCH", "1998-2026 daily", 16.1, -25.0, N, "original rules", 14.9, 0.87, "Gain mostly 2008-09."),
 ("us_etf_sleeve", "Dip bot + ETF dips sleeve (now in v3.0)", "US", "REPLACED", "1998-2026 daily", 17.1, -22.4, N, "original rules", 14.9, 0.87, ""),
 ("us_close_low", "Close-at-low filter", "US", "DROPPED", "1998-2026 daily", 17.4, N, N, "dip + ETF sleeve", 17.1, N, "Deeper worst drop."),
 ("us_52w_rank", "Rank dips by 52-week high", "US", "DROPPED", "1998-2026 daily", 14.4, N, N, "original rules", 14.9, 0.87, ""),
 ("us_3slots", "3 slots instead of 10", "US", "DROPPED", "1998-2026 daily", 7.8, -57.0, N, "original rules", 14.9, 0.87, "10 slots and a 10% dip are the peak."),
 ("us_drift_mix", "Dip 6 slots + earnings drift 4 slots", "US", "REPLACED", "2004-2026 daily", 15.8, -24.0, N, "SPY", 10.8, 0.64, ""),
 ("us_mf_slice", "20% AQMIX carved out of v3.0", "US", "DROPPED", "2010-2026 daily", 17.2, -12.3, 1.26, "v3.0 alone", 20.2, 1.23, "Next to SPY it helps a lot."),
 ("us_credit_gate", "Credit-spread risk gate (best)", "US", "DROPPED", "daily", 16.2, -20.3, N, "", N, N, "Lagged 2013-26 by 2.8 pts."),
 ("us_tuned", "Tuned dips (8% dip, 150-day, 7 days)", "US", "WATCH", "1999-2026, no costs", 20.9, -19.0, N, "", N, N, "Ideal fills only."),
 # --- other US
 ("us_earn_drift", "Earnings drift (buy after big beats)", "US", "WATCH", "2016-26, before tax", 13.2, -42.0, 0.67, "SPY", 14.6, 0.87, "Best version 21.3%; faded since 2021."),
 ("us_value_quality", "Value + quality (cheap, high return on capital)", "US", "DROPPED", "2018-26 unseen years", 13.3, -35.4, 0.69, "SPY", 14.9, 0.83, "QVAL fund 11.5%."),
 ("us_stmom", "Short-term momentum, high-turnover stocks", "US", "DROPPED", "2018-26 unseen years", 12.1, -38.8, 0.55, "SPY", 14.1, 0.79, "Equal weight 11.0%."),
 ("us_spy2x", "SPY 2x with 200-day trend (2% band)", "US", "WATCH", "1994-2026", 14.4, -42.2, N, "SPY", 10.4, N, "SPY worst drop -55%."),
 ("us_single2x", "Single-stock 2x with trend", "US", "DROPPED", "2000-26, 317 stocks", 4.8, N, N, "1x hold", 4.8, N, "43 stocks wiped out."),
 ("us_clear_leader", "Clear Leader (ETF momentum, parks idle cash)", "US", "TOOL", "1998-2026", 13.5, -43.0, N, "SPY", 10.9, N, "Used for idle cash in the dip bot."),
 ("us_quality_screener", "Quality screener", "US", "TOOL", "2013-2026", 15.8, N, N, "SPY", 14.0, N, "9 of 11 nearby versions beat SPY."),
 ("us_buybacks", "Net share buybacks", "US", "WATCH", "about 2010-26", 17.8, -43.0, N, "SPY", 13.9, N, "One stock (WDC) added ~30 pts."),
 ("us_putwrite", "Put-writing", "US", "DROPPED", "1996-2026", 8.6, -37.0, N, "SPY", 10.3, N, "SPY worst drop -55%."),
 ("us_future_leaders", "Future leaders", "US", "DROPPED", "2012-26 unseen years", 12.8, N, N, "SPY", 14.7, N, ""),
 ("us_insider", "Insider buying clusters", "US", "DROPPED", "2016-26 unseen years", 12.3, N, N, "SPY", 14.9, N, ""),
 ("us_52w_mom", "52-week-high momentum (best)", "US", "DROPPED", "", 11.0, N, N, "SPY", 9.2, N, "Range 6-11%."),
 ("us_jepi", "Covered-call ETF (JEPI)", "US", "DROPPED", "2020-2026", 10.2, N, N, "SPY", 15.5, N, "QYLD 8.5%."),
 ("us_ath", "All-time-high breakout (best)", "US", "DROPPED", "", 7.8, N, N, "random picks (best)", 7.9, N, ""),
 ("us_overnight_spy", "Overnight effect (SPY)", "US", "DROPPED", "after costs", 0.0, N, N, "", N, N, "About 0 after costs; 9.9% before."),
 ("us_options_buy", "Options buying (best)", "US", "DROPPED", "", -1.0, N, N, "", N, N, "Range -1 to -14%."),
 ("us_short", "Short selling (best)", "US", "DROPPED", "", -4.0, N, N, "", N, N, "Range -4 to -25%."),
 ("us_orb", "Opening-range breakout", "US", "DROPPED", "intraday, zero cost", -8.0, N, N, "", N, N, "Loses even with no costs."),
 # --- crypto / cross-market
 ("gl_btc_trend", "Bitcoin 10-month trend", "Crypto & other", "WATCH", "2014-2026", 60.0, -72.0, N, "Bitcoin hold", 49.0, N, "Hold worst drop -83%; 2022 +2% vs -65%."),
 ("gl_inda", "India via US ETFs (INDA)", "Crypto & other", "DROPPED", "2013-2026", 6.7, N, N, "SPY", 13.4, N, ""),
 # --- India: realistic engine 2009-2026 (4 buy days, next-day fills, slippage, circuits), Nifty with dividends 14.5 / -38.3 / Sharpe 0.51
 ("in_strict", "Momentum, strict crash filter (bot 13 from January)", "India", "KEEP", "2009-26 realistic", 29.7, -26.2, 1.17, "Nifty", 14.5, 0.51, "Double costs 26.3%. Passed every check."),
 ("in_nifty_only", "Momentum, Nifty-only filter (bot 13 now)", "India", "KEEP", "2009-26 realistic", 24.9, -34.6, 0.97, "Nifty", 14.5, 0.51, "Switches to the strict filter in January."),
 ("in_strict_liquid", "Strict filter, liquid fund instead of gold", "India", "REF", "2009-26 realistic", 23.8, -20.9, 1.09, "Nifty", 14.5, 0.51, "Version for a US person."),
 ("in_nifty_liquid", "Nifty-only filter, liquid fund instead of gold", "India", "REF", "2009-26 realistic", 21.4, -35.6, 0.90, "Nifty", 14.5, 0.51, ""),
 ("in_combo", "Combination (top 750, quarterly, breadth filter)", "India", "DROPPED", "2009-26 realistic", 33.5, -41.6, 1.23, "Nifty", 14.5, 0.51, "Unlucky start day -53.5%."),
 ("in_combo_strict", "Combination + strict filter", "India", "DROPPED", "2009-26 realistic", 31.8, -28.2, 1.26, "Nifty", 14.5, 0.51, "Typical start-day worst drop -36% vs -30%; behind strict in 2019-26."),
 ("in_alpha50", "Alpha 50 (paper bot 14)", "India", "WATCH", "2009-26, no costs", 22.0, -47.0, N, "Nifty", 14.5, 0.51, "Plan 17-20%."),
 ("in_monday13", "India 20 stocks + Monday exit (bot 13 from Jan 2027)", "India", "KEEP", "1998-2026 corrected", 31.4, -31.9, N, "same, no mid-month exit", 29.6, N, "After tax 24.7% vs 23.7%. 18 start days 30.7%; double costs 27.7%."),
 ("in_top5_monday", "India top 5 of 200 + Monday exit (bot 20 from Jan 2027)", "India", "KEEP", "1998-2026 corrected", 30.6, -44.8, 1.04, "same, daily exit", 26.6, 0.92, "After tax 24.3% vs 21.1% at Rs 2 lakh. Double costs 27.5%."),
 ("in_momfund", "India momentum index fund + strict filter (bot 21)", "India", "KEEP", "1998-2026 index copy", 24.1, -42.0, N, "Nifty ETF + filter", 13.8, N, "Real fund + filter 20.8% (2021-26)."),
 ("in_etf_filter", "India Nifty 50 ETF + strict filter", "India", "REF", "1998-2026", 13.8, -30.5, N, "Nifty hold", 13.1, N, "Pick for under Rs 2 lakh."),
 ("in_buyback_on", "India: buy back the day the filter turns on (20 stocks)", "India", "DROPPED", "1998-2026 corrected", 30.7, -49.5, N, "old rule", 29.6, N, "24.0% since 2016 vs 29.5%."),
 ("in_dip", "India dip bot", "India", "DROPPED", "2009-2026", 14.0, -19.5, N, "Nifty", 14.5, 0.51, "Loses after tax."),
 ("in_value_iima", "30% value mix (IIMA factor data)", "India", "DROPPED", "2009-2025", 22.9, -40.4, N, "basket alone", 21.4, N, "Basket alone worst -31%."),
 ("in_200d", "200-day crash filter (old engine, best case)", "India", "DROPPED", "2009-26, no slippage", 30.6, -37.5, N, "100-day filter", 32.6, N, ""),
 ("in_lowvol", "Low-volatility basket (best)", "India", "DROPPED", "2009-2026", 15.6, N, N, "Nifty", 14.5, 0.51, ""),
 ("in_nifty_gold", "Nifty / gold switch", "India", "WATCH", "2009-2026", 15.3, -26.0, N, "Nifty", 14.1, N, "After tax 12.2% vs 13.3%."),
 ("in_size", "Size switch (best)", "India", "DROPPED", "2009-2026", 9.0, N, N, "Nifty", 14.5, 0.51, ""),
 ("in_dualmom", "Dual momentum: Nifty / gold / liquid", "India", "DROPPED", "2009-2026", 7.9, -30.2, N, "Nifty", 14.5, 0.51, ""),
 ("in_every2_3", "Reshuffle every 2-3 months (best)", "India", "DROPPED", "2009-26, after tax", 22.7, N, N, "monthly, after tax", 22.6, N, "Quarterly worst drop -41%."),
 ("in_skip_month", "Skip the latest month in the score", "India", "DROPPED", "2009-26, after tax", 21.7, N, N, "monthly, after tax", 22.6, N, ""),
 ("in_smooth", "Smooth-trend score", "India", "DROPPED", "2009-26, after tax", 21.6, -27.0, N, "monthly, after tax", 22.6, N, ""),
 ("in_6m", "Heavier 6-month weight", "India", "DROPPED", "2009-26, after tax", 21.3, N, N, "monthly, after tax", 22.6, N, ""),
 ("in_novol", "No volatility divisor", "India", "DROPPED", "2009-26, after tax", 20.0, N, N, "monthly, after tax", 22.6, N, ""),
 ("in_residual", "Residual momentum", "India", "DROPPED", "2009-26, after tax", 19.6, -26.0, N, "monthly, after tax", 22.6, N, ""),
 ("in_clenow", "Clenow-style score", "India", "DROPPED", "2009-26, after tax", 14.8, N, N, "monthly, after tax", 22.6, N, ""),
]
COLS = ["id", "name", "market", "status", "test", "per_year", "worst_drop", "sharpe", "cmp", "cmp_per_year", "cmp_sharpe", "note"]
LBL = {"LIVE": "Live", "KEEP": "Paper, keep", "WATCH": "Watching", "TOOL": "Tool", "REF": "Reference", "REPLACED": "Replaced", "DROPPED": "Dropped"}
ids = [r[0] for r in R]; assert len(ids) == len(set(ids)), "duplicate id"
with open("data/strategies_numbers.csv", "w", newline="") as fh:
    w = csv.writer(fh); w.writerow(COLS + ["status_label"])
    for r in R:
        assert len(r) == len(COLS), r[0]
        w.writerow(["" if v is None else v for v in r] + [LBL[r[3]]])
print(len(R), "rows;", sum(r[7] is not None for r in R), "with Sharpe;", sum(r[9] is not None for r in R), "with a comparison")
