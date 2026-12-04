// Fill quality: real Robinhood fills vs the two backtest assumptions (Nov 28).
//   "expected" backtest = filled at the official close, cost 0.08% a side (stocks)
//   "worst case" backtest = buys filled at the NEXT open, cost 0.15% a side
// Input: state.verify (each verify saves fills with price + official close) and next-day opens.
// cost_vs_close_pct: + = worse than the close (paid more on a buy / got less on a sell).
// Dec 3: execution cost = fill vs the price the bot decided on (3:47 run and 15-min checks alike), split from the 3:47 -> close move
// (market noise). decided: optional {'date:SYM:side:run': {px, bid, ask}} for fills saved before verify recorded the decision price.
// Backtest columns, round trip on a dip trade: live-like 0.16% (0.08% a side), realistic 0.30% (+ next-open buys), 2x costs 0.60%.
export const COLUMNS = [[0.16, 'live-like (expected) column'], [0.30, 'between live-like and realistic'], [0.60, 'between realistic and 2x costs']];
export const VERDICT_TRADES = 100;
const r3 = (x) => +x.toFixed(3);
export function fillStats(verify, opens = {}, isParking = () => false, decided = {}) {
  const rows = [];
  for (const v of verify || []) for (const f of v.fills || []) {
    if (!(+f.price > 0)) continue;
    const no = opens[`${f.symbol}:${v.today}`];
    const chk = f.run === 'check';   // 15-minute orders: the backtest fills them at the price the check saw, not at the close
    const run = chk ? 'check' : 'close', d = decided[`${v.today}:${f.symbol}:${f.side}:${run}`] || {}, sg = f.side === 'buy' ? 100 : -100;
    const dec = +(f.decided ?? f.seen ?? d.px) || null, bid = +(f.bid ?? d.bid) || null, ask = +(f.ask ?? d.ask) || null, mid = bid && ask ? (bid + ask) / 2 : null;
    rows.push({ date: v.today, symbol: f.symbol, side: f.side, run, parking: isParking(f.symbol), price: +f.price, close: f.close ?? null,
      cost_vs_close_pct: chk ? null : f.vs_close_pct ?? null, cost_vs_seen_pct: chk ? f.vs_seen_pct ?? null : null,
      cost_vs_next_open_pct: !chk && f.side === 'buy' && no > 0 ? +(((f.price / no) - 1) * 100).toFixed(3) : null,
      decided: dec, exec_pct: dec ? r3((f.price / dec - 1) * sg) : null,                                   // + = paid more / got less than the decision price
      move_to_close_pct: !chk && dec && f.close > 0 ? r3((f.close / dec - 1) * 100) : null,               // price change 3:47 -> close (not a cost)
      spread_pct: mid ? r3((ask - bid) / mid * 100) : null, vs_mid_pct: mid ? r3((f.price / mid - 1) * sg) : null });
  }
  const avg = (xs) => { const a = xs.filter((x) => x != null && Number.isFinite(x)); return a.length ? { avg: +(a.reduce((s, x) => s + x, 0) / a.length).toFixed(3), n: a.length } : { avg: null, n: 0 }; };
  const g = (pred) => { const r = rows.filter(pred); return { vs_close: avg(r.map((x) => x.cost_vs_close_pct)), vs_next_open: avg(r.map((x) => x.cost_vs_next_open_pct)) }; };
  const dip = rows.filter((x) => !x.parking), eb = avg(dip.filter((x) => x.side === 'buy').map((x) => x.exec_pct)), es = avg(dip.filter((x) => x.side === 'sell').map((x) => x.exec_pct));
  const both = avg(dip.map((x) => x.exec_pct)), rt = eb.n && es.n ? r3(eb.avg + es.avg) : both.n ? r3(2 * both.avg) : null;
  const closeRun = dip.filter((x) => x.run === 'close'), last = [...new Set(closeRun.map((x) => x.date))].sort().slice(-10);
  const exec = { buys: eb, sells: es, round_trip_pct: rt, verdict: rt == null ? null : (COLUMNS.find(([c]) => rt <= c) || [0, 'worse than the 2x-costs column'])[1],
    trades_done: dip.filter((x) => x.side === 'sell').length, of: VERDICT_TRADES,
    spread: avg(dip.map((x) => x.spread_pct)), vs_mid: avg(dip.map((x) => x.vs_mid_pct)),
    move_347_close: { buys: avg(closeRun.filter((x) => x.side === 'buy').map((x) => x.move_to_close_pct)), sells: avg(closeRun.filter((x) => x.side === 'sell').map((x) => x.move_to_close_pct)),
      all: avg(closeRun.map((x) => x.move_to_close_pct)), last_10_days: avg(closeRun.filter((x) => last.includes(x.date)).map((x) => x.move_to_close_pct)) } };
  return { rows, dip_buys: g((x) => !x.parking && x.side === 'buy'), dip_sells: g((x) => !x.parking && x.side === 'sell'), parking: g((x) => x.parking),
    checks: { vs_seen: avg(rows.filter((x) => x.run === 'check').map((x) => x.cost_vs_seen_pct)) }, exec };
}
export function fillsText(S) {
  const f = (o) => (o.avg == null ? 'no data yet' : `${o.avg >= 0 ? '+' : ''}${o.avg.toFixed(2)}% (${o.n} fills)`);
  return [
    'Real fills vs backtest (cost, + = worse)',
    `Dip buys vs close: ${f(S.dip_buys.vs_close)}`,
    `Dip buys vs next open: ${f(S.dip_buys.vs_next_open)}`,
    `Dip sells vs close: ${f(S.dip_sells.vs_close)}`,
    `Parking vs close: ${f(S.parking.vs_close)}`,
    `15-min orders vs price at the check: ${f(S.checks?.vs_seen ?? { avg: null })}`,
    ...execText(S.exec),
    '',
    'Backtest assumes: 3:47 orders at the close + 0.08% (worst case: next open + 0.15%); 15-min orders at the price the check saw.',
    'Near +0.08% or below = the expected column is realistic.',
  ].join('\n');
}

// Dec 3: the execution-cost block (fill vs the price the bot decided on) + the 3:47 -> close move + progress to the 100-trade verdict
export function execText(E) {
  if (!E) return [];
  const f = (o) => (o?.avg == null ? 'no data yet' : `${o.avg >= 0 ? '+' : ''}${o.avg.toFixed(2)}% (${o.n})`);
  const out = ['', 'Execution cost (fill vs the price the bot decided on, + = worse)', `Dip buys: ${f(E.buys)} · dip sells: ${f(E.sells)}`];
  if (E.round_trip_pct != null) out.push(`Round trip: ${E.round_trip_pct >= 0 ? '+' : ''}${E.round_trip_pct.toFixed(2)}% -> ${E.verdict} (live-like 0.16 · realistic 0.30 · 2x 0.60)`);
  if (E.spread?.n) out.push(`Spread at decision: ${E.spread.avg.toFixed(2)}% · paid vs mid: ${f(E.vs_mid)}`);
  const m = E.move_347_close;
  if (m?.all?.n) out.push(`3:47 -> close move (not a cost): buys ${f(m.buys)} · sells ${f(m.sells)} · last 10 days ${f(m.last_10_days)}`);
  out.push(`Progress: ${E.trades_done} of ${E.of} completed dip trades${E.trades_done >= E.of ? ' - enough for a verdict' : ''}`);
  return out;
}
