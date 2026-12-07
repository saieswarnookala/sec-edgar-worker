"""Build the dashboard tab 'India: real numbers (NSE data)' from data/india_pit.json and insert it into site/dashboard/page.html
between <!-- INDIA-PIT START --> and <!-- INDIA-PIT END -->. Re-run after each new india_pit run."""
import json, html, re
D = json.load(open("data/india_pit.json")); P = "site/dashboard/page.html"
e = html.escape
def pct(x, sign=False):
    if x is None: return "—"
    s = f"{x:+.1f}%" if sign else f"{x:.1f}%"; return s.replace("-", "−")
def yrs():  # years covered
    return 17.9
def nifty_after(c):  # buy & hold: 12.5% long-term tax once at the end
    m = (1 + c / 100) ** yrs(); return round(((1 + (m - 1) * 0.875) ** (1 / yrs()) - 1) * 100, 1)
def tx(o, hold=False):
    b = o["cagr"]; a = nifty_after(b) if hold else o.get("after_tax_rough_cagr")
    return f'<span class="ip-bt">{pct(b)}</span><span class="ip-at">{pct(a)}</span>'
def per(o, k): return pct(o["per"].get(k))
def row(name, o, extra="", hold=False, bold=False):
    b = (lambda s: f"<b>{s}</b>") if bold else (lambda s: s)
    t = o["test_2019_2026"]
    return (f"<tr><td>{b(name)}</td><td>{b(tx(o, hold))}</td><td>{pct(o['dd'])}</td><td>{per(o, '2009-2009')}</td><td>{per(o, '2010-2015')}</td>"
            f"<td>{per(o, '2016-2020')}</td><td>{per(o, '2021-2026')}</td><td>{pct(t['cagr'])} / {pct(t['dd'])}</td><td>{extra}</td></tr>")
HEAD = ("<thead><tr><th>Strategy</th><th>Per year<br><span class='ip-bt'>before tax</span><span class='ip-at'>after tax (est.)</span></th><th>Worst drop</th>"
        "<th>2009</th><th>2010–15</th><th>2016–20</th><th>2021–26</th><th>2019–26<br>per yr / worst</th><th>Trading</th></tr></thead>")
def table(rows): return f'<div class="sx-tablewrap"><table class="sx-scr sx-wrap">{HEAD}<tbody>{"".join(rows)}</tbody></table></div>'
dip = D["dip"]; mom = D["momentum"]; pick = D["momentum_picked_on_2009_2018"]; mix = D["mixes"]; nif = D["nifty50_with_dividends"]; dual = D["dual_momentum_nifty_gold_liquid"]
def find(u, sc, n, fr, fl, hd): return next(r for r in mom if r["universe"] == u and r["score"] == sc and r["stocks"] == n and r["rebalance"] == fr and r["crash_filter"] == fl and r["hide_in"] == hd)
idx = find("top 200", "(6m+12m)/volatility", 30, "semi-annual", "none", "liquid"); t500 = find("top 500", "(6m+12m)/volatility", 30, "semi-annual", "none", "liquid")
tr = lambda o: f"{o.get('trades_per_year')} trades/yr" if o.get("trades_per_year") else (f"turnover {o.get('turnover_per_year')}×/yr" if o.get("turnover_per_year") else "")
summary = [row("Nifty 50 buy &amp; hold (with dividends)", nif, "none", hold=True),
           row("India dip bot (today's rules)", dip["dip bot today (5d, 12%, top 200)"], tr(dip["dip bot today (5d, 12%, top 200)"]), bold=True),
           row("Momentum ≈ real Nifty200 Momentum 30 index", idx, tr(idx)),
           row("Momentum, top 500, 30 stocks, every 6 months", t500, tr(t500)),
           row("Momentum, best version (picked on 2009–2018 only)", pick, tr(pick), bold=True)]
summary += [row(e(k), v, "rebalanced daily", bold=k.startswith("30%")) for k, v in mix.items()]
summary += [row("Nifty / gold / liquid switch (drop it)", dual, f"{dual.get('switches_per_year')} switches/yr")]
dips = [row(e(k), v, tr(v), bold=k.startswith("dip bot today")) for k, v in dip.items()]
same = lambda r: all(r[k] == pick[k] for k in ("universe", "score", "stocks", "rebalance", "crash_filter", "hide_in"))
mrows = [row(("★ PICKED · " if same(r) else "") + f"{r['universe']} · {e(r['score'])} · {r['stocks']} stocks · {r['rebalance']} · filter: {r['crash_filter']}{' (' + r['hide_in'] + ')' if r['crash_filter'] != 'none' else ''}", r, tr(r),
             bold=same(r)) for r in sorted(mom, key=lambda r: -r["cagr"])]
mixes = [row(e(k), v, "", bold=k.startswith("30%")) for k, v in mix.items()] + [row("Dip bot only (for comparison)", dip["dip bot today (5d, 12%, top 200)"], "")]
RULES = f"""
<div class="sx-pb-cols">
<div><h4>India dip bot (today's rules)</h4><ul>
<li>Universe: the 200 most-traded NSE stocks (re-picked every 6 months), price above Rs 20.</li>
<li>Buy when a stock fell <b>12%+ more than Nifty over 5 days</b>, is above its 200-day average, and trading volume isn't more than 2× normal.</li>
<li>Up to 10 stocks, 10% each, biggest dips first; bought at the next morning's open.</li>
<li>Sell when it closes back above its 5-day average, or after 5 days.</li>
<li>Idle money: Nifty while Nifty is above its 100-day average, else a liquid fund.</li>
<li>Optional NSE filters: skip stocks stuck at circuit limits on 20%+ of days, and the least-traded 10%.</li></ul></div>
<div><h4>Momentum basket (best version)</h4><ul>
<li>Universe: the {e(pick['universe'])} most-traded NSE stocks (ETFs excluded), price above Rs 20.</li>
<li>Rank by <b>{e(pick['score'])}</b>{' (6-month + 12-month gain, divided by volatility, like NSE\'s momentum indices)' if 'volatility' in pick['score'] else ''}.</li>
<li>Hold the top <b>{pick['stocks']}</b>, equal amounts; reshuffle <b>{e(pick['rebalance'])}</b>. A held stock stays while it ranks within the top {int(pick['stocks'] * 1.5)} (fewer trades).</li>
<li>Crash filter ({e(pick['crash_filter'])}): if Nifty is below its 200-day average at a reshuffle, sell everything and hold <b>{e(pick['hide_in'])}</b> (gold only while gold is above its 100-day average).</li>
<li><b>The live rules are different:</b> 20 stocks, reshuffled monthly, with the strict 100-day crash filter: Nifty 50 and the average stock (see "Rules we use now" below).</li>
<li>Simpler alternative with a real track record: a <b>Nifty200 Momentum 30 index fund</b> (≈ the {pct(idx['cagr'])} row).</li></ul></div>
<div><h4>Mix</h4><ul>
<li>Split money between the momentum basket and the dip bot (30/70 or 50/50); top back up to the split about once a month.</li>
<li>They only partly move together (monthly correlation {D.get('correlation_monthly_momentum_vs_dip')}), so the mix has a smaller worst drop than momentum alone.</li></ul></div>
<div><h4>How the test was done</h4><ul>
<li>Data: NSE's daily price archive for <b>every</b> stock traded each day (including ones later delisted or merged), 2009 – Nov 2026. No survivorship bias.</li>
<li>Splits and bonuses fixed (gaps of −18% or worse treated as corporate actions); checked against Yahoo for 6 large stocks.</li>
<li>Costs: 0.30% per buy and per sell (charges + slippage). Prices exclude stock dividends (~1–1.5%/yr), so numbers are slightly conservative.</li>
<li>After tax (est.): 20% Indian short-term tax (+cess ≈ 20.8%) on each year's net gain, losses carried forward; Nifty buy &amp; hold taxed 12.5% once at the end. Indian-resident rules; not tax advice.</li>
<li>The best momentum version was picked from 96 using 2009–2018 only; 2019–2026 is the unseen check. Expect a bit less live.</li>
<li>For Sai (US tax resident): Indian funds/ETFs (NIFTYBEES, GOLDBEES, index funds) are PFICs — avoid; this tab is for friends in India.</li></ul></div>
</div>"""
MONEY = """<div class="sx-card" id="ip-money" style="border-left:4px solid var(--color-ok)"><h3>Which strategy for your money (NSE data 1998–2026, tested Dec 2026)</h3>
<p class="sx-cap">How much you start with decides the strategy. Below ₹2 lakh, whole shares and fees eat too much of a stock basket; from ₹2 lakh a 5-stock basket works; from ₹10 lakh the 20-stock basket works best.</p>
<div class="sx-tablewrap"><table class="sx-scr sx-wrap"><thead><tr><th>Money to invest</th><th>Strategy</th><th>Per year</th><th>Usual bad patch (3 years)</th><th>Worst fall since 1998</th><th>Typical value after 3 years</th><th>Trust</th></tr></thead><tbody>
<tr><td>₹50,000 to ₹2 lakh</td><td><b>Nifty 50 ETF + crash filter</b>: hold a Nifty 50 ETF (such as NIFTYBEES) while the Nifty 50 and the average stock are above their 100-day averages, else gold or a liquid fund</td><td>14%</td><td>−19%</td><td>−30%</td><td>₹1 lakh → ₹1,46,400</td><td>High: the index plus one rule</td></tr>
<tr><td>₹2 lakh to ₹10 lakh</td><td><b>Top 5 of the 200 most-traded + daily exit</b> (paper bot 20, "India top 5" tab)</td><td>23–25%</td><td>−23%</td><td>−49%</td><td>₹3 lakh → ₹5,64,300</td><td>Medium: passed 18 of 21 checks; paper-trade first</td></tr>
<tr><td>₹10 lakh and up</td><td><b>20-stock basket, money in 4 parts</b> (paper bot 13, "this month's 20" tab)</td><td>about 28%</td><td>−26%</td><td>−44%</td><td>₹10 lakh → ₹20,78,600</td><td>Good: the most-tested</td></tr></tbody></table></div>
<p class="sx-cap">Returns: middle result of 3-year stretches starting every January 1998–2024, whole shares, ₹18 per sale, before tax; after the 20% short-term tax expect roughly a fifth less. Worst fall = biggest drop from a peak; it isn't a floor, and a future crash can go deeper. For the 20-stock basket the 3-year figures come from single accounts; −44% is the 4-part basket over 1998–2026.</p>
<details style="margin-top:8px"><summary><b>Every setup by account size</b> (per year, typical 3-year stretch, real rupees)</summary><div class="sx-tablewrap"><table class="sx-scr"><thead><tr><th>Setup</th><th>₹50k</th><th>₹1L</th><th>₹2L</th><th>₹3L</th><th>₹5L</th><th>₹10L</th><th>₹20L</th><th>Worst fall since 1998</th></tr></thead><tbody>
<tr><td>Nifty 50 ETF + filter</td><td>14.0</td><td>14.0</td><td>14.0</td><td>14.0</td><td>14.0</td><td>14.0</td><td>14.0</td><td>−30.5%</td></tr>
<tr><td>Top 5, daily exit</td><td>16.8</td><td>23.0</td><td>25.6</td><td>27.5</td><td>29.3</td><td>29.6</td><td>29.9</td><td>−62%</td></tr>
<tr><td><b>Top 5 of 200, daily exit</b></td><td>15.3</td><td>22.3</td><td>23.0</td><td>23.7</td><td>24.6</td><td>24.6</td><td>24.6</td><td>−48%</td></tr>
<tr><td>Top 10, daily exit</td><td>10.8</td><td>16.7</td><td>23.6</td><td>24.9</td><td>25.9</td><td>26.0</td><td>26.1</td><td>−55%</td></tr>
<tr><td>20 stocks, daily exit</td><td>7.1</td><td>10.6</td><td>20.3</td><td>22.4</td><td>24.7</td><td>25.6</td><td>26.1</td><td>−41%</td></tr>
<tr><td>20 stocks, daily exit, 4 parts</td><td>2.9</td><td>3.9</td><td>8.4</td><td>9.8</td><td>14.8</td><td>21.6</td><td>24.4</td><td>−34%</td></tr>
<tr><td><b>20 stocks (current plan)</b></td><td>13.6</td><td>18.0</td><td>23.2</td><td>25.2</td><td>26.9</td><td>28.2</td><td>28.4</td><td>−64% one account; −44% in 4 parts</td></tr></tbody></table></div>
<p class="sx-cap">Small accounts lose to rounding: at ₹1 lakh the top 5 of 200 gives up 2.3 points a year and the 20-stock basket 7 points. Also tested and dropped: top 3 (typical worst fall −69%), top 1 (−89%), half ETF / half top 5 (18.7–19.4%, −65%), and the real Nifty 200 Momentum 30 ETFs (7–10% a year vs 19–26% for the test's version on the same days).</p></details></div>"""
S2CARD = """<div class="sx-card" id="ip-s2"><h3>Top 5 of 200 + daily exit: full test (Dec 6 2026)</h3>
<div class="sx-stats"><div class="sx-stat"><span>Per year, 1998–2026</span><b>27.0%</b></div><div class="sx-stat"><span>After tax (est.)</span><b>~21.7%</b></div><div class="sx-stat"><span>Worst drop</span><b>−47.8%</b></div><div class="sx-stat"><span>Checks passed</span><b>18 of 21</b></div><div class="sx-stat"><span>Trust</span><b>Medium</b></div></div>
<div class="sx-pb-cols"><div><h4>Passed</h4><ul class="sx-notes">
<li>Beat all 100 versions picking 5 random stocks (they averaged 11.7%, best 14.3%). The 5 weakest stocks instead made 5.0%.</li>
<li>Both halves: 31.1% vs 12.1% for the ETF + filter in 1998–2008, 24.6% vs 14.9% in 2009–2026. Ahead in 5 of 6 five-year periods.</li>
<li>All 18 start days: 25.0–30.5% a year, worst fall −50%. All 16 rule changes stayed within 5 points (24.2–32.2%).</li>
<li>Double costs 23.7%, triple 20.5%; trades 2 days late 27.4%; 10% of orders failing 26.2%; a random 20% of stocks deleted: 25.8%+ in 95 of 100 runs; without its 10 biggest winners 23.3%.</li>
<li>Fell less than the Nifty in 8 of 10 crashes: 2000–01 −20% vs −55%, 2008–09 −35% vs −59%, Covid −12% vs −38%. It fell more in 2006 (−32% vs −29%) and in the 2018 midcap crash (−28% vs −14%).</li></ul></div>
<div><h4>Missed high trust</h4><ul class="sx-notes">
<li><b>Luck from searching:</b> after counting the ~500 setups tried, the deflated Sharpe is 0.52 (0.95 needed; 0.81 counting 100 tries).</li>
<li><b>Ahead of the ETF + filter too rarely:</b> 67% of 3-year stretches at ₹2 lakh (75% needed), 68–70% at ₹3–10 lakh. It trails mostly in broad bull runs (2005–06, 2017, 2025).</li>
<li>Losing years: 2006 −4%, 2008 −25%, 2015 −20%, 2018 −18%, 2022 −7%.</li>
<li><b>No outside confirmation:</b> the same rules on US stocks (S&amp;P 500, 1998–2026) made 9.0% a year vs 9.2% for SPY and passed 2 of 9 core checks. US large caps lack India's mid caps and momentum has been weaker there, so this doesn't prove luck, but it doesn't help either.</li></ul>
<h4>After a daily exit</h4><ul class="sx-notes"><li>Holding a Nifty 50 ETF (25.0%, −58%) or an Alpha 50 ETF (26.2%, −66%) instead of gold or a liquid fund, or buying back as soon as the filter turns on (30.2%, but all of the gain came before 2009), all failed the rules. The real Kotak Alpha 50 ETF made 9.8% a year from Dec 2021 vs 17.5% for the test's version.</li></ul></div></div>
<p class="sx-cap">Rules fixed before the test: high trust needed all 9 core checks and 10 of 12 supporting ones. Paper bot 20 tracks it from December 2026 (₹3 lakh, whole shares, no alerts); plan on about 20% a year live. Research only, not financial advice.</p></div>"""
PANEL = f"""<!-- INDIA-PIT START -->
    <div class="sx-tr-panel" data-panel="indiapit" id="trading-indiapit" hidden>
    <div class="sx-card im-discipline" style="border-left:4px solid var(--color-ok)"><h3>Discipline beats emotion</h3><ul class="sx-notes"><li><b>Follow the rules every month, even when it feels wrong.</b> The returns come from a handful of big winners and from staying in through dull or scary months. Consistency is the strategy.</li><li><b>Don't act on feelings:</b> don't sell a stock because it fell this week, don't buy extra because it jumped, don't skip a reshuffle, and don't swap in your own favorites.</li><li><b>Bad stretches will come.</b> Drops of 30–40% happened in the tests, and some years trail the Nifty. People who quit after a bad year usually miss the recovery.</li><li><b>The crash filter is the only exit.</b> Let it decide when to step aside; don't override it by guessing the market.</li><li><b>Use money you won't need for 5+ years</b>, so a bad year never forces you to sell.</li></ul></div>
    {MONEY}
    {S2CARD}
    <div class="sx-card ip-wrap" data-tax="bt"><div class="sx-ch"><h3>India: real numbers on survivorship-free NSE data (2009–2026)</h3></div>
    <p class="sx-cap">Every strategy tested on NSE's own daily archive of all stocks, including ones later delisted. Built {e(D.get('built', ''))} from data/india_pit.json. Research only, not financial or tax advice.</p>
    <div class="ip-ctl"><div class="sx-seg ip-tax" role="group" aria-label="Tax"><button type="button" data-v="bt" aria-pressed="true">Before tax</button><button type="button" data-v="at" aria-pressed="false">After tax (est.)</button></div>
    <select class="sx-exch ip-show" aria-label="Show"><option value="sum">Summary</option><option value="dip">Dip bot versions</option><option value="mom">Momentum: all 96 versions</option><option value="mix">Mixes</option><option value="rules">Rules and method</option></select></div>
    <div class="ip-sec" data-s="sum"><h4>Summary</h4>{table(summary)}
    <p class="sx-cap"><b>Takeaways:</b> the dip bot only matches Nifty (about 14% a year) with half the worst drop; after tax, plain Nifty buy &amp; hold wins (it's taxed once at 12.5%). Corrected Nov 22: Nifty was shown as 11.9% because of a calculation bug. Momentum is real and stronger, but drops 35–45% in bad stretches. <b>30% momentum + 70% dip</b> earned about 5 points a year more than the dip bot with a smaller worst drop. The Nifty/gold/liquid switch lost to plain Nifty.</p></div>
    <div class="ip-sec" data-s="dip" hidden><h4>Dip bot versions</h4>{table(dips)}</div>
    <div class="ip-sec" data-s="mom" hidden><h4>Momentum basket: all 96 versions (sorted by return; ★ = picked using 2009–2018 only)</h4>{table(mrows)}</div>
    <div class="ip-sec" data-s="mix" hidden><h4>Mixes: best momentum version + dip bot</h4>{table(mixes)}</div>
    <div class="ip-sec" data-s="rules" hidden><h4>Rules and method</h4>{RULES}</div>
    </div>
    <div class="sx-card" id="ip-rules"><h3>Rules we use now: India momentum basket (paper bot 13 / "this month's 20" tab)</h3><ol class="sx-notes"><li><b>Which stocks:</b> the 500 most-traded NSE stocks (highest median daily traded value over the last 120 days). No ETFs, price above ₹20. This list is refreshed every January and July.</li>
<li><b>Ranking:</b> (6-month gain + 12-month gain) ÷ volatility (how much the price swings, over 120 days). Rewards stocks that rose a lot <i>and</i> steadily.</li>
<li><b>Hold the top 20</b>, equal amounts (5% each).</li>
<li><b>Reshuffle once a month</b>, on the first NSE trading day, using that day's closing prices. A stock you hold stays while it ranks in the top 30; otherwise sell it and buy the best-ranked stock you don't own. Then top up or trim so each is about 5% again.</li>
<li><b>Crash filter (checked at each reshuffle, stricter from Dec 5 2026):</b> stay in only while <i>both</i> the Nifty 50 and the equal-weight average of the 500 most-traded stocks are above their 100-day averages. If either is below, sell all 20 and hold GOLDBEES if gold is above its own 100-day average, else a liquid fund. Buy the basket again at the first reshuffle where both are back above.</li>
<li><b>Nothing in between:</b> no trades between reshuffles and no stop-losses (both made results worse in tests). Exception: if a stock is suspended or delisted, it's sold.</li>
<li><b>Orders:</b> delivery (CNC), not intraday. Assume about 0.3% per buy and per sell for charges and slippage. Usually 4–6 swaps a month (8–12 orders).</li></ol>
    <p class="sx-cap">Realistic backtest on NSE data 1998–2026 (money split over 4 buy days, next-day fills, slippage, circuit limits): 31.1%/yr before tax (~25.1% after tax), worst drop −43.7% in 2000–01; in 2008 it lost 24.9% while the index lost 51.2%. Plan on low-to-mid 20s a year live and a fall of 40–45% at some point. Needs about ₹10 lakh or more; for smaller accounts see "Which strategy for your money" above.</p></div>
    <style>.ip-ctl{{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:6px 0 12px}} .ip-wrap[data-tax="bt"] .ip-at,.ip-wrap[data-tax="at"] .ip-bt{{display:none}}</style>
    <script>(function(){{const w=document.querySelector('#trading-indiapit .ip-wrap');if(!w)return;
      w.querySelectorAll('.ip-tax button').forEach(b=>b.addEventListener('click',()=>{{w.dataset.tax=b.dataset.v;w.querySelectorAll('.ip-tax button').forEach(x=>x.setAttribute('aria-pressed',x===b?'true':'false'));}}));
      const sel=w.querySelector('.ip-show');sel.addEventListener('change',()=>w.querySelectorAll('.ip-sec').forEach(s=>s.hidden=s.dataset.s!==sel.value));}})();</script>
    </div>
<!-- INDIA-PIT END -->"""
s = open(P).read()
if "<!-- INDIA-PIT START -->" in s: s = re.sub(r"<!-- INDIA-PIT START -->.*?<!-- INDIA-PIT END -->", lambda m: PANEL, s, flags=re.S)
else:
    a = '    <div class="sx-tr-panel" data-panel="v3all" id="trading-v3all" hidden>'; assert a in s; s = s.replace(a, PANEL + "\n" + a, 1)
b = '      <button type="button" data-sub="indiadip">India: dip + Nifty trend</button>'
if 'data-sub="indiapit"' not in s: assert b in s; s = s.replace(b, '      <button type="button" data-sub="indiapit">India: real numbers (NSE data)</button>\n' + b, 1)
s = s.replace("'indiadip', 'india', 'calc', 'live'];", "'indiapit', 'indiadip', 'india', 'calc', 'live'];", 1) if "'indiapit'" not in s else s
open(P, "w").write(s); print("ok", len(mrows), "momentum rows")
