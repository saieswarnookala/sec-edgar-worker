// Read-only diagnosis (Dec 7 2026, after the IP spin-off bug): for every stock the dip bot scans, compare Alpaca's fully adjusted closes
// (what the bot uses) with split-only closes, flag broken histories (non-positive closes or a >20% gap between the two), and show which
// buy/sell decisions would differ right now. Never places orders, never prints keys. Run: node scripts/diag_alpaca_all.mjs
import { gatherSignals, dipScore, etfDipScore, shouldExit, PAPER, DATA, TUNED } from './paper-dip.mjs';
const H = { 'APCA-API-KEY-ID': process.env.APCA_API_KEY_ID, 'APCA-API-SECRET-KEY': process.env.APCA_API_SECRET_KEY };
const api = async (base, path) => { const r = await fetch(base + path, { headers: H }); const t = await r.text(); if (!r.ok) throw new Error(`${r.status} ${path.split('?')[0]}: ${t.slice(0, 200)}`); return t ? JSON.parse(t) : null; };
const ny = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(new Date()).map((x) => [x.type, x.value]));
const today = `${ny.year}-${ny.month}-${ny.day}`;
const cal = await api(PAPER, `/v2/calendar?start=${new Date(Date.now() - 470 * 864e5).toISOString().slice(0, 10)}&end=${today}`); const days = cal.map((c) => c.date);
const g = await gatherSignals({ api, today, days });
const syms = Object.keys(g.closes), prevDay = days.at(-1) === today ? days.at(-2) : days.at(-1), split = Object.fromEntries(syms.map((s) => [s, []]));
for (let i = 0; i < syms.length; i += 100) {
  const p = new URLSearchParams({ symbols: syms.slice(i, i + 100).join(','), timeframe: '1Day', start: days.at(-300), end: prevDay + 'T23:59:00Z', adjustment: 'split', feed: 'sip', limit: '10000' });
  for (;;) { const js = await api(DATA, '/v2/stocks/bars?' + p); for (const [s, bl] of Object.entries(js.bars || {})) for (const b of bl) split[s].push(b.c); if (!js.next_page_token) break; p.set('page_token', js.next_page_token); }
}
const broken = [];
for (const s of syms) {
  const a = g.closes[s] || [], b = split[s] || []; if (!a.length || !b.length) continue;
  const nonpos = a.filter((x) => !(x > 0)).length, gap = a.at(-1) / b.at(-1) - 1;
  if (nonpos || Math.abs(gap) > 0.2) broken.push({ s, nonpos, last_all: a.at(-1), last_split: b.at(-1), gap_pct: +(gap * 100).toFixed(1) });
}
console.log(`== ${today}: ${syms.length} symbols checked, broken adjusted histories: ${broken.length}`); for (const x of broken) console.log('  BROKEN', JSON.stringify(x));
const spyA = g.closes.SPY, spyS = split.SPY, diff = [];
for (const s of syms) {
  const px = g.prices[s]; if (!(px > 0)) continue;
  const etf = !!g.etfScores && s in (g.etfScores || {});
  const a = dipScore(g.closes[s] || [], px, spyA, g.prices.SPY), b = dipScore(split[s] || [], px, spyS, g.prices.SPY);
  if ((a == null) !== (b == null)) diff.push({ s, adjusted_all: a == null ? null : +(a * 100).toFixed(1), split_only: b == null ? null : +(b * 100).toFixed(1) });
}
console.log('== dip signals right now that differ between adjusted and split-only data:', diff.length); for (const x of diff) console.log('  DIFF', JSON.stringify(x));
console.log('== dip signals the bot sees right now (adjusted):', JSON.stringify(Object.fromEntries(Object.entries(g.scores || {}).map(([k, v]) => [k, +(v * 100).toFixed(1)]))));
const HELD = { WST: '2026-11-30', HRL: '2026-11-30', EBAY: '2026-11-30', UHS: '2026-12-03', TSCO: '2026-12-03', FISV: '2026-12-03', IP: '2026-12-07' };
for (const [s, d] of Object.entries(HELD)) {
  const age = days.indexOf(today) - days.indexOf(d), px = g.prices[s];
  console.log(`  HELD ${s} age ${age} px ${px} | sell rule on adjusted: ${shouldExit({ age, closes: g.closes[s] || [], px }) || 'hold'} | on split-only: ${shouldExit({ age, closes: split[s] || [], px }) || 'hold'}`);
}
