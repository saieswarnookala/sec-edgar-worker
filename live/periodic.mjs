// Weekly / monthly summaries for the live dip bot: a small trade ledger kept in the state file + the daily account values from 'verify'.
import { fillReport } from './report.mjs';

export const mondayOf = (d) => { const t = new Date(d + 'T12:00:00Z'), k = (t.getUTCDay() + 6) % 7; t.setUTCDate(t.getUTCDate() - k); return t.toISOString().slice(0, 10); };
export const weekKey = (d) => mondayOf(d);
export const monthKey = (d) => d.slice(0, 7);

/** add one day's sells/buys (from fillReport) to the ledger; idempotent */
export function addToLedger(ledger, date, R) {
  const key = (x) => `${x.date}:${x.side}:${x.symbol}:${(+x.price).toFixed(4)}`, have = new Set(ledger.map(key));
  const rows = [...R.sells.map((s) => ({ date, side: 'sell', symbol: s.symbol, reason: s.reason, buy: s.buy, sell: s.sell, price: s.sell, qty: s.qty, pl: s.pl, plPct: s.plPct })),
    ...R.buys.map((b) => ({ date, side: 'buy', symbol: b.symbol, reason: b.reason, price: b.price, amount: b.amount }))];
  for (const r of rows) if (!have.has(key(r))) { ledger.push(r); have.add(key(r)); }
  return ledger.sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0));
}

/** merge rows into the ledger without duplicates */
export function mergeLedger(ledger, rows) {
  const key = (x) => `${x.date}:${x.side}:${x.symbol}:${(+x.price).toFixed(4)}`, have = new Set(ledger.map(key));
  for (const r of rows) if (!have.has(key(r))) { ledger.push(r); have.add(key(r)); }
  return ledger.sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0));
}
/** rebuild past days from Robinhood's order list (first run only). dateOf(order) -> 'YYYY-MM-DD' (New York). */
export function backfillLedger({ orders, before, dateOf, whysFor, isParkingFor, etfs = [] }) {
  const byDay = {};
  for (const o of orders) { if (!/fill/.test(o.state) || !(+o.avg_price > 0)) continue; const d = dateOf(o); if (d && d < before) (byDay[d] ||= []).push(o); }
  const ledger = [];
  for (const d of Object.keys(byDay).sort()) {
    const whys = whysFor(d), whyOf = (s, side) => { const w = whys[s + ':' + side] || []; return w.find((x) => !/parking/i.test(x)) ?? w[0] ?? ''; };
    addToLedger(ledger, d, fillReport({ today: d, orders, todayFills: byDay[d], isParking: isParkingFor(whys), whyOf, etfs }));
  }
  return ledger;
}

const eqBefore = (verify, d) => [...verify].filter((v) => v.today < d && v.equity > 0).at(-1)?.equity ?? null;
const eqFirstFrom = (verify, d) => verify.find((v) => v.today >= d && v.equity > 0)?.equity ?? null;
const dayFirstFrom = (verify, d) => verify.find((v) => v.today >= d && v.equity > 0)?.today ?? d;
/** SPY start: the close before the period, or (if the bot started mid-period) the close of the bot's first day */
const spyStart = (spy, verify, d) => (eqBefore(verify, d) != null ? closeBefore(spy, d) : closeUpTo(spy, dayFirstFrom(verify, d)));
const eqLastUpTo = (verify, d) => [...verify].filter((v) => v.today <= d && v.equity > 0).at(-1)?.equity ?? null;
const closeUpTo = (spy, d) => { const k = Object.keys(spy).filter((x) => x <= d).sort().at(-1); return k ? spy[k] : null; };
const closeBefore = (spy, d) => { const k = Object.keys(spy).filter((x) => x < d).sort().at(-1); return k ? spy[k] : null; };

// ---- deposits / withdrawals: returns are time-weighted, so adding money is not counted as profit
// A day's flow is worked out from Robinhood data (snapFlow: account change vs holdings change and fills). Older days without
// snapshots: a >25% one-day jump counts as money moved. 'deposit <amount> [date]' still overrides a day if ever needed.
export const FLOW_JUMP = 0.25;
/** money moved in/out between two verify days, from Robinhood data alone:
 *  account change - change in holdings value (shares x close) + $ bought - $ sold = deposits - withdrawals (+ small dividends/interest).
 *  null if a snapshot is missing or any holding has no close. Noise (marks vs closes) is ignored below max($10, 0.5% of the account). */
export function snapFlow(prev, cur) {
  if (!prev?.snap || !cur?.snap || !cur.traded) return null;
  const val = (sn) => { let t = 0; for (const [q, c] of Object.values(sn)) { if (!(c > 0)) return null; t += q * c; } return t; };
  const h0 = val(prev.snap), h1 = val(cur.snap);
  if (h0 == null || h1 == null) return null;
  const f = (cur.equity - prev.equity) - (h1 - h0) + cur.traded.buy - cur.traded.sell;
  return Math.abs(f) >= Math.max(10, 0.005 * cur.equity) ? +f.toFixed(2) : 0;
}
export function dayFlows(verify, manual = []) {
  const v = verify.filter((x) => x.equity > 0), out = {};
  for (const m of manual) out[m.date] = (out[m.date] || 0) + m.amount;
  for (let i = 1; i < v.length; i++) {
    const d = v[i].today, prev = v[i - 1].equity, eq = v[i].equity;
    if (out[d] != null) continue;                     // a recorded amount wins
    const sf = snapFlow(v[i - 1], v[i]);
    if (sf != null) { if (sf) out[d] = sf; }          // worked out from Robinhood positions + fills
    else if (Math.abs(eq / prev - 1) > FLOW_JUMP) out[d] = eq - prev;   // older days without snapshots: a >25% jump = money moved
  }
  return out;
}
/** time-weighted return % and money flows between the close before `from` (or the first day) and the last close up to `to` */
export function periodReturn(verify, from, to, flows) {
  const v = verify.filter((x) => x.equity > 0 && x.today <= to), before = v.filter((x) => x.today < from).at(-1), inP = v.filter((x) => x.today >= from);
  if (!inP.length) return { retPct: null, flows: 0, gain: null };
  let prev = before ? before.equity : inP[0].equity, g = 1, net = 0;
  for (const [i, x] of inP.entries()) {
    if (!before && i === 0) continue;   // bot started mid-period: the first day is the base
    const f = flows[x.today] || 0; net += f;
    if (prev + f > 0) g *= x.equity / (prev + f);   // money arrives at the start of the day (Robinhood instant deposits), so it earns that day's return
    prev = x.equity;
  }
  const start = before ? before.equity : inP[0].equity, end = inP.at(-1).equity;
  return { retPct: (g - 1) * 100, flows: net, gain: end - start - net };
}

export function weeklyData({ ledger, verify, today, holding = [], spy = {}, manualFlows = [] }) {
  const from = mondayOf(today), sells = ledger.filter((x) => x.side === 'sell' && x.date >= from && x.date <= today);
  const s0 = spyStart(spy, verify, from), s1 = closeUpTo(spy, today);
  return { from, to: today, startEq: eqBefore(verify, from) ?? eqFirstFrom(verify, from), endEq: eqLastUpTo(verify, today), spyPct: s0 && s1 ? (s1 / s0 - 1) * 100 : null,
    ...periodReturn(verify, from, today, dayFlows(verify, manualFlows)), sells, buys: ledger.filter((x) => x.side === 'buy' && x.date >= from && x.date <= today).length, holding };
}

export function monthlyData({ ledger, verify, today, spy = {}, manualFlows = [], taxRate = 0.24, roth = false }) {
  const F = dayFlows(verify, manualFlows);
  const months = [...new Set([...verify.filter((v) => v.equity > 0).map((v) => monthKey(v.today)), ...ledger.map((x) => monthKey(x.date))])].filter((m) => m <= monthKey(today)).sort();
  const rows = months.map((m) => {
    const first = m + '-01', last = m + '-31', sells = ledger.filter((x) => x.side === 'sell' && monthKey(x.date) === m);
    const s0 = spyStart(spy, verify, first), s1 = closeUpTo(spy, last);
    return { month: m, startEq: eqBefore(verify, first) ?? eqFirstFrom(verify, first), endEq: eqLastUpTo(verify, last), spyPct: s0 && s1 ? (s1 / s0 - 1) * 100 : null, ...periodReturn(verify, first, last, F),
      realized: sells.reduce((a, x) => a + (x.pl || 0), 0), trades: sells.length, wins: sells.filter((x) => x.pl > 0).length };
  });
  return { month: monthKey(today), rows, tax: roth ? null : taxYTD({ ledger, today, rate: taxRate }) };
}

// ---- tax estimate (Dec 2026): year-to-date realized short-term gains from the bot's closed trades, and how much to set aside.
// Every dip trade is short-term (held days), taxed at the ordinary rate (TAX_RATE in config.env, default 24%; Texas has no state tax).
// Possible wash sales: a loss whose stock was bought again within 30 days after the sale (or another lot within 30 days before)
// doesn't offset gains this year, so the estimate leaves it out (conservative). Parking ETF moves are not in the ledger.
const dnum = (d) => Date.parse(d + 'T12:00:00Z') / 864e5;
export function taxYTD({ ledger, today, rate = 0.24 }) {
  const y = today.slice(0, 4), sells = ledger.filter((x) => x.side === 'sell' && x.date.slice(0, 4) === y && x.pl != null);
  const buys = ledger.filter((x) => x.side === 'buy');
  let gains = 0, losses = 0, washed = 0; const washList = [];
  for (const s of sells) {
    if (s.pl >= 0) { gains += s.pl; continue; }
    const t = dnum(s.date), same = buys.filter((b) => b.symbol === s.symbol);
    const opening = same.filter((b) => dnum(b.date) <= t).sort((a, b) => (a.date < b.date ? 1 : -1))[0];   // the lot this sale closed
    const wash = same.some((b) => b !== opening && Math.abs(dnum(b.date) - t) <= 30);
    if (wash) { washed += -s.pl; washList.push(s.symbol); } else losses += -s.pl;
  }
  const net = gains - losses;
  return { year: y, rate, gains: +gains.toFixed(2), losses: +losses.toFixed(2), washed: +washed.toFixed(2), wash_symbols: [...new Set(washList)],
           net: +net.toFixed(2), set_aside: +Math.max(0, net * rate).toFixed(2), trades: sells.length };
}
