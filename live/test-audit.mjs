// Offline test for audit.mjs: fake state, ledger and market data (no network). Run: node live/test-audit.mjs
import { mkdtempSync, writeFileSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { audit } from './audit.mjs';
import { TX_COLS, csvLine } from './ledger.mjs';
const home = mkdtempSync(join(tmpdir(), 'audit-')); mkdirSync(join(home, 'ledger'));
const days = []; for (let t = new Date('2025-09-01T12:00:00Z'); t <= new Date('2026-12-04T12:00:00Z'); t = new Date(t.getTime() + 86400e3)) if (![0, 6].includes(t.getUTCDay())) days.push(t.toISOString().slice(0, 10));
const di = (d) => days.indexOf(d);
// daily closes: everything drifts up 0.2%/day; AAA falls 13% vs SPY into Dec 1; BBB falls 12% into Dec 2 (never bought = missed); CCC is not a dip but gets bought on Dec 2
const close = (s, d) => { const i = di(d), base = 100 * Math.exp(0.002 * i);
  if (s === 'AAA') { const k = di('2026-11-24'); return i <= k ? base : i <= di('2026-12-01') ? base * (1 - 0.027 * (i - k)) : base * (1 - 0.027 * (di('2026-12-01') - k)) * (i >= di('2026-12-03') ? 1.06 : 1.0); }
  if (s === 'BBB') { const k = di('2026-11-25'); return i <= k ? base : base * (1 - 0.026 * Math.min(5, i - k)); }
  return base; };
const ET = (d, m) => new Date(`${d}T${String(Math.floor(m / 60) + 5).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}:00Z`).toISOString();   // EST = UTC-5
const api = async (base, path) => {
  const u = new URL(base + path);
  if (u.pathname.endsWith('/calendar')) return days.filter((d) => d >= u.searchParams.get('start') && d <= u.searchParams.get('end')).map((d) => ({ date: d, close: '16:00' }));
  const syms = u.searchParams.get('symbols').split(','), tf = u.searchParams.get('timeframe'), out = {};
  if (tf === '1Day') { for (const s of syms) out[s] = days.filter((d) => d >= u.searchParams.get('start') && d <= u.searchParams.get('end').slice(0, 10)).map((d) => ({ t: ET(d, 0), c: close(s, d), v: 1e6 })); return { bars: out }; }
  const d = u.searchParams.get('start').slice(0, 10), pc = close(syms[0] === 'x' ? 'x' : 'SPY', days[di(d) - 1]);
  for (const s of syms) { const a = close(s, days[di(d) - 1]), b = close(s, d); out[s] = Array.from({ length: 78 }, (_, k) => ({ t: ET(d, 570 + 5 * k), c: a + (b - a) * (k + 1) / 78, v: 1e6 / 78 })); }
  return { bars: out };
};
const checks = (d) => Array.from({ length: 23 }, (_, k) => ({ today: d, ny_time: `${String(Math.floor((600 + 15 * k) / 60)).padStart(2, '0')}:${String((600 + 15 * k) % 60).padStart(2, '0')}`, mode: 'live', kind: 'intraday', placed: [], holding: [] }));
const state = { positions: [], history: [], intraday: [] };
for (const d of ['2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04']) { state.intraday.push(...checks(d)); state.history.push({ today: d, ny_time: '15:47', mode: 'live', strategy: 'v32', placed: [], earnings_skip: [] }); }
state.history.find((h) => h.today === '2026-12-01').placed.push({ symbol: 'AAA', side: 'buy', seen_px: close('AAA', '2026-12-01') });
state.history.find((h) => h.today === '2026-12-02').placed.push({ symbol: 'CCC', side: 'buy', seen_px: close('CCC', '2026-12-02') });
writeFileSync(join(home, 'dip-state.json'), JSON.stringify(state));
const rows = [
  { date_et: '2026-12-01', time_et: '15:47:30', bot: 'dip', symbol: 'AAA', side: 'buy', quantity: 1, avg_price: close('AAA', '2026-12-01'), reason: 'dip -13%', run: 'close' },
  { date_et: '2026-12-02', time_et: '15:47:20', bot: 'dip', symbol: 'CCC', side: 'buy', quantity: 1, avg_price: close('CCC', '2026-12-02'), reason: 'dip -11%', run: 'close' },
  { date_et: '2026-12-03', time_et: '15:47:40', bot: 'dip', symbol: 'AAA', side: 'sell', quantity: 1, avg_price: close('AAA', '2026-12-03'), reason: 'bounced above 5-day average', run: 'close' },
  { date_et: '2026-12-04', time_et: '15:47:10', bot: 'dip', symbol: 'CCC', side: 'sell', quantity: 1, avg_price: close('CCC', '2026-12-04'), reason: 'bounced above 5-day average', run: 'close' }];
writeFileSync(join(home, 'ledger', 'transactions.csv'), TX_COLS.join(',') + '\n' + rows.map((r) => csvLine(TX_COLS, r)).join('\n') + '\n');
const lines = [];
const out = await audit({ home, api, members: ['AAA', 'BBB', 'CCC', 'DDD'], today: '2026-12-04', log: (x) => lines.push(x) });
console.log(lines.join('\n'));
const ok = (c, m) => { if (!c) { console.error('FAIL', m); process.exitCode = 1; } else console.log('ok', m); };
ok(out.buys.rows.find((b) => b.symbol === 'AAA').verdict === 'ok', 'AAA buy is a real dip');
ok(out.buys.rows.find((b) => b.symbol === 'CCC').verdict.startsWith('NOT'), 'CCC buy flagged as not a dip');
ok(out.missed.never_bought.some((m) => m.symbol === 'BBB'), 'BBB flagged as a missed dip');
ok(out.missed.bought_later_same_day.some((m) => m.symbol === 'AAA' && m.first === '10:00'), 'AAA: qualified at 10:00 but bought at 3:47 (late)');
ok(out.sells.rows.find((s) => s.symbol === 'AAA').rules.includes('target'), 'AAA: rules say +5% target during the day (bot sold at 3:47 instead)');
ok(out.results.round_trips === 2, 'two round trips');
