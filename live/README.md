# Live dip bot on Robinhood (Oracle Cloud VM)

Runs the **dip + smart exit + parking** strategy with real money in a Robinhood **agentic (MCP) account**.
The strategy code (`scripts/paper-dip.mjs`) decides every order, the same code the backtest and the Alpaca paper bot use.
This folder only checks limits, places that exact list through Robinhood's official MCP tools, and verifies it.
No AI picks stocks or sizes orders. Not financial advice; you can lose the money in the account.

## Lessons from other people's bots, and what this does about them

| What went wrong for others | What this bot does |
|---|---|
| Bot silently didn't run (laptop asleep, app closed) | Always-on Oracle VM, systemd timers, healthchecks.io dead-man alert if the VM goes quiet |
| Cash account stuck waiting for settlement | Open the agentic account as **limited margin**; buys are sized to real buying power after sells |
| Login expired mid-day, bot opened 67 sign-in tabs | Refreshes the token itself; if sign-in is needed it **never opens a browser**, places nothing and alerts you |
| AI picked stocks, sizing bugs | Plain code places orders; hard limits: max $ per order, stock universe only, can't sell more than held, max 25 orders |
| Double orders from overlapping runs | One run at a time (lock), once per day, skips any order Robinhood already has for today |
| "Success" reply but nothing happened | Verify step after the close reads Robinhood's order history; unfilled orders and fill vs closing price are reported |
| Unknown orders appear | Verify halts the bot if the account has orders it didn't place |
| A bad day keeps going | Drawdown breaker: halts if the account falls 35% from its peak (backtest worst was -28%) |

## Schedule (New York time, weekdays)
- 8:45 am  `health`: login + account check, phone alert if anything is wrong
- 3:47 pm  `trade` (backup run 3:52): sells first, then buys, all done before 3:58:45 so they fill near the close
  (on 1 pm half days, like the day after Thanksgiving, the same happens at 12:47 / 12:52, using the market calendar's real close)
- 4:35 pm  `verify`: fills vs close, unfilled orders, stranger orders

A missed run is never re-run late.

## Set up the VM (about 20 minutes)
1. **Oracle Cloud account** at cloud.oracle.com (Always Free). Pick a home region near Dallas (US East Ashburn or US West Phoenix are fine).
2. **Create instance**: Compute, Instances, Create. Image **Canonical Ubuntu 24.04**. Shape **VM.Standard.A1.Flex** (Ampere, 1 OCPU, 6 GB, free) or **VM.Standard.E2.1.Micro** if A1 is out of capacity. Add your SSH public key. Keep the default network (only SSH open).
3. **Connect**: `ssh ubuntu@<public-ip>`
4. **Install**: `curl -fsSL https://raw.githubusercontent.com/saieswarnookala/sec-edgar-worker/main/live/setup-vm.sh | bash`
5. **Config**: `nano ~/.sentinel-live/config.env` (Alpaca data keys, ntfy topic, optional healthchecks URL). Leave `LIVE_MODE=dry`.
6. **Dead-man alerts** (free, healthchecks.io, ntfy integration): check 1 "health" cron `45 8 * * 1-5`, time zone America/New_York, grace 1 h -> `HC_PING_URL`; check 2 "trade" cron `52 15 * * 1-5`, grace 30 min -> `HC_TRADE_URL` (every trade-step run pings, holidays too, so no false alarms; a crash pings /fail).

## Connect Robinhood (once)
1. On a computer: robinhood.com, open the **agentic / MCP account** as **limited margin**, fund it ($1,000 planned).
2. In the MCP account's Agent Settings turn **Trade approvals ON** for the first week.
3. From your laptop: `ssh -L 8765:localhost:8765 ubuntu@<public-ip>`, then on the VM: `cd ~/sec-edgar-worker/live && node live-dip.mjs login`, open the printed link on your laptop and sign in.
4. `node live-dip.mjs doctor`: put the agentic account number in `RH_ACCOUNT`, send Claude the `place_equity_order_schema` and the two mapping lines (no balances needed).

## Fallback: official Claude Code connection
If the direct connection has any trouble, switch every Robinhood call to the official Claude Code + Robinhood MCP route.
Our code still decides every order; each call runs Claude Code allowed to use exactly one Robinhood tool, and the bot checks
from Claude Code's own event log that it made exactly one call, to that tool, with exactly our arguments.
Any difference halts the bot. (It can only be caught after the call, so keep Robinhood trade approvals ON in this mode at first.)
1. On the VM: `claude` and sign in to your Claude account, then `/exit`.
2. `claude mcp add -s user --transport http robinhood https://agent.robinhood.com/mcp/trading`
3. `claude`, then `/mcp`, select robinhood, authenticate (use the SSH tunnel if it asks for a localhost callback), `/exit`.
4. In `config.env` set `EXECUTOR=claude`, then `node live-dip.mjs doctor`.
Each run makes about 15-30 short Claude Code calls, which count toward your Claude usage.

## Rollout
1. **Dry week**: `LIVE_MODE=dry`. Daily phone alerts show exactly what it would have traded. Compare with the paper bot.
2. **Approval week**: `LIVE_MODE=live` with Robinhood trade approvals ON: you tap approve on each order.
3. **Hands-off**: approvals OFF. Watch the 4:35 pm verify alerts.

## Strategy version (Nov 23 2026)
`LIVE_STRATEGY=v1` (default): S&P 500 dips + idle money in the Clear Leader ETF, cash when SPY is weak.
`LIVE_STRATEGY=v3`: paper bot 10 rules: same stock dips, plus ETF dips (29 index/sector/country ETFs down 5%+ in 5 days, max 10 days) in free
slots, and IEF bonds instead of cash when SPY is below its 100-day average (if IEF is above its own). An ETF that is today's parking ETF is never also an ETF dip.
Switch: `echo 'LIVE_STRATEGY=v3' >> ~/.sentinel-live/config.env`, then `node live-dip.mjs preview`. Back: delete that line.
`preview` = today's full plan on real data right now, sent to your phone as PREVIEW: places nothing, saves nothing, never halts.
Parking buys (Clear Leader / IEF) may be most of the account; only dip buys have the 20% per-order cap (fixed Nov 23: a parking switch used to halt the bot).
`LIVE_STRATEGY=v32`: v3 at 3:47 pm, plus `intraday` every 15 min (systemd `dip-intraday.timer`, 10:00 ET to 20 min before the close) = paper bot 12 rules:
sell a dip position at +5% over its buy price only if held >= 1 trading day (never a same-day round trip); buy new stock dips, then ETF dips,
into free slots (10% each), funded from cash, then by selling part of the parking ETF. Positions from v3.0 have no recorded buy price: Robinhood's
average buy price is used. The 3:47 run treats today's intraday orders as its own (not duplicates) and never sells what was bought today.
One error alert per problem per day; a dry day alerts only when the plan changes. `preview-intraday` = one check now, nothing placed or saved.
Dry day first: also add `INTRADAY_MODE=dry` (3:47 run stays live with v3.0 rules, daytime checks only send what they would do). Remove that line to go live.
Switch: `sed -i 's/^LIVE_STRATEGY=.*/LIVE_STRATEGY=v32/' ~/.sentinel-live/config.env`, re-run setup-vm.sh once (adds the timer). Logs: `journalctl --user -u dip-intraday -n 50`.

## Commands (on the VM, in ~/sec-edgar-worker/live)
`node live-dip.mjs status` · `exit SYM` (the bot sells that position at its next run, never on the day it was bought; `exit SYM now` allows a same-day sale at the next 15-minute check; `exit SYM cancel` undoes; use this instead of selling in the app, which halts the bot) · `preview` · `preview-intraday` · `health` · `doctor` · `login` · `ntfy-test` (send a test alert) · `report-test` (sample images) · `weekly` / `monthly` (send the summary now; also sent automatically on the last trading day of the week / month) · `watch` (morning watch list; timer 10:15) · `verify force` (send the fill report now) · `halt` (kill switch) · `resume` · `node test-live.mjs` (fake broker)
Instant stop from anywhere: disconnect the agent in the Robinhood app.
Logs: `journalctl --user -u dip-trade -n 100`

## If Oracle reclaims the free VM
Create a new one and repeat setup + login (about 15 minutes). Upgrading the Oracle account to pay-as-you-go (add a card, stay inside free limits, set a $1 budget alert) stops idle reclaiming.

## Shadow journal (private, stays on the VM)
`journal.mjs` runs from its own timer (`bash setup-journal.sh`, Mon-Fri 4:50 pm ET). It only READS `dip-state.json`, looks up each dip's
headlines (Alpaca news, same keys), SEC 8-K items (if `SEC_USER_AGENT=` is set) and, only if `ANTHROPIC_API_KEY=` is set, a Claude label
(cause / take-caution-avoid / reason). Later it fills the 5-day move and the live trade result. Output: `~/.sentinel-live/journal.md`
(readable) and `journal.json`. Never imports `live-dip.mjs`, never talks to Robinhood, never changes a decision.
`node journal.mjs report` prints the report; `node test-journal.mjs` runs the offline test.

## Second account as a Roth IRA (later, optional)
Run a second copy of the bot for the Roth with its own folder: `SENTINEL_HOME=~/.sentinel-roth` (own `config.env`, state, Robinhood login)
and `ACCOUNT_TYPE=roth` in that config. Wash-sale guard (`wash.mjs`): the regular-account bot writes its loss sales to
`~/.sentinel-shared/loss-sales.json`; the Roth bot skips buying any stock the regular account sold at a loss in the last 31 days
(a Roth buy inside that window would make the loss disappear for good). With one account nothing changes.

## Sell targets
`node live-dip.mjs targets` sends a read-only card: each holding's +5% price, 5-day average (4 prior closes + price now, as at 3:47), days held and whether it would sell at current prices. Don't run it 3:30-4:00 pm.

## Transactions ledger (opens in Excel)
Every filled order in the account is appended after the close (by `verify`) to `~/.sentinel-live/ledger/transactions.csv`:
date and time (ET), bot (`dip`, `frontrunner`, `other` = placed by hand), symbol, side, quantity, price, amount, realized P/L
(first in, first out, per bot), reason, run (15-min check / 3:47 close / Frontrunner), Robinhood order id. One row per order id.
`daily.csv` next to it has one row per day: account total, dip bot value and cash, Frontrunner slice, money added, positions.
`node live-dip.mjs ledger-backfill` adds older fills Robinhood still lists; `node live-dip.mjs ledger` shows the last rows.
For taxes, Robinhood's 1099 is the official record.
`node live-dip.mjs tax-export [year]` writes `ledger/tax-YEAR.csv` (Form 8949 style: date bought, date sold, proceeds,
cost, gain, short/long, possible wash sale) to check against Robinhood's 1099-B. The monthly card's tax set-aside
includes the Frontrunner slice's sales.

## Earnings filter (Dec 3, 2026)
The bot skips a dip when the stock's earnings reaction day is in the last 5 or the next 5 trading days (the drop is the
news, or results land during the hold). Backtest v3.2 2016-2026: 30.5%/yr, worst drop -16.8% -> 31.8%, -15.3%, about 25%
fewer trades, beat 6 random-skip placebos; better in 6 of 11 years; no gain in the 1999-2026 daily test (see
data/intraday_earncombo.json on research/earnings-ahead). Sources: Nasdaq's earnings calendar and SEC 8-K item 2.02
(set `SEC_USER_AGENT="Your Name your@email"` in config.env). No data -> nothing skipped + one alert that day.
Check: `node live-dip.mjs earnings HRL GDDY`. Off switch: `EARNINGS_FILTER=0`. The v3.2 paper bot keeps the old rules
(no filter) as the comparison.

### Fill cost (Dec 3)
Each 3:47 and 15-minute order now saves the price the run decided on plus Robinhood's bid/ask at that moment (one read-only
quote call, max 6 s; if it fails the order goes ahead without them). `verify` stores per fill: `exec_pct` = fill vs the decision
price (the real execution cost, + = worse) and, for 3:47 orders, the 3:47 -> close move (market noise, not a cost). The end-of-day
card shows "Fill cost vs decision price" and "3:47 to close move". `node live-dip.mjs fills` adds: execution cost for dip buys /
sells, round trip vs the backtest columns (live-like 0.16% · realistic 0.30% · 2x 0.60%), spread at decision and paid vs mid,
the 3:47 -> close move (all / last 10 days), and progress to 100 completed dip trades. Older fills use the decision prices already
in the run logs (3:47 `prices_at_order` since Nov 14; 15-min `seen_px` / entry price).

## Live audit (Dec 5, 2026)
`node live-dip.mjs audit` (monthly, ideally on a weekend; never 3:30-4:00 pm ET). Read-only: never talks to Robinhood, never changes state.
It rebuilds every live run since go-live from Alpaca SIP data and checks: (1) every buy was a real dip by the rules at that moment,
(2) no qualifying dip went unbought while a slot was free (after held names, earnings skips, the volume filter), (3) each sale happened
when the v3.2 rules say, (4) live round trips vs the 5-minute replay (avg trade +0.76%, 66% winners, 18.6/month).
Prints percentages only; details go to `~/.sentinel-live/audit.json` (stays on the VM). 'Borderline' = within 0.5 pt, usually the bot's
IEX price vs SIP bars. First run (Nov 19 - Dec 5): 21/22 buys clear dips (1 borderline), no real misses, 15/16 sells on time.
Offline test: `node test-audit.mjs`.
