// Read-only check (Dec 7 2026) of the price-data guard on branch feature/dip-data-guard against today's real Alpaca data, next to the
// unguarded main version. Never places orders, never prints keys. The workflow copies the two versions in before running this.
import * as NEW from './paper-dip.mjs';
import * as OLD from './paper-dip-old.mjs';
const H = { 'APCA-API-KEY-ID': process.env.APCA_API_KEY_ID, 'APCA-API-SECRET-KEY': process.env.APCA_API_SECRET_KEY };
const api = async (base, path) => { const r = await fetch(base + path, { headers: H }); const t = await r.text(); if (!r.ok) throw new Error(`${r.status} ${path.split('?')[0]}: ${t.slice(0, 200)}`); return t ? JSON.parse(t) : null; };
const ny = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(new Date()).map((x) => [x.type, x.value]));
const today = `${ny.year}-${ny.month}-${ny.day}`;
const cal = await api(NEW.PAPER, `/v2/calendar?start=${new Date(Date.now() - 470 * 864e5).toISOString().slice(0, 10)}&end=${today}`); const days = cal.map((c) => c.date);
const pct = (o) => JSON.stringify(Object.fromEntries(Object.entries(o || {}).map(([k, v]) => [k, +(v * 100).toFixed(1)])));
let t0 = Date.now(); const a = await OLD.gatherSignals({ api, today, days }); const ta = (Date.now() - t0) / 1000;
t0 = Date.now(); const g = await NEW.gatherSignals({ api, today, days }); const tg = (Date.now() - t0) / 1000;
console.log(`== ${today}: old ${ta.toFixed(1)}s, guarded ${tg.toFixed(1)}s`);
console.log('== data_guard', JSON.stringify(g.data_guard));
const ip = g.closes.IP || [];
console.log('== IP old: negative closes', (a.closes.IP || []).filter((c) => !(c > 0)).length, 'last', JSON.stringify((a.closes.IP || []).slice(-3)), '| guarded: negative', ip.filter((c) => !(c > 0)).length, 'last', JSON.stringify(ip.slice(-6)), 'px', g.prices.IP);
console.log('== IP in buy lists, old:', 'IP' in a.scores, 'IP' in a.scoresTuned, '| guarded:', 'IP' in g.scores, 'IP' in g.scoresTuned);
for (const k of ['scores', 'scoresTuned', 'etfScores']) console.log(`== ${k} old ${pct(a[k])}\n   ${k} new ${pct(g[k])}`);
console.log('== park old/new', a.park, g.park, '| clPos', a.clPos, g.clPos);
const HELD = { WST: '2026-11-30', HRL: '2026-11-30', EBAY: '2026-11-30', UHS: '2026-12-03', TSCO: '2026-12-03', FISV: '2026-12-03', IP: '2026-12-07' };
for (const [s, d] of Object.entries(HELD)) {
  const age = days.indexOf(today) - days.indexOf(d), px = g.prices[s];
  console.log(`  HELD ${s} age ${age} px ${px} | sell rule old: ${NEW.shouldExit({ age, closes: a.closes[s] || [], px }) || 'hold'} | guarded: ${NEW.shouldExit({ age, closes: g.closes[s] || [], px }) || 'hold'} | at age 1 old: ${NEW.shouldExit({ age: 1, closes: a.closes[s] || [], px }) || 'hold'} guarded: ${NEW.shouldExit({ age: 1, closes: g.closes[s] || [], px }) || 'hold'}`);
}
