// Live audit (Dec 5 2026): does the live bot do what the backtest assumes? READ-ONLY. Never talks to Robinhood, never changes state.
// Reads ~/.sentinel-live/dip-state.json (every live run: time, orders, earnings skips, holdings) and the fills ledger, then rebuilds each
// live decision from Alpaca SIP data (5-minute bars + daily closes, the same data family the bot already uses) and checks:
//   1. buys:   was every dip it bought a real dip by the rules at the moment it decided (10%+ below SPY over 5 days, above the 200-day avg)?
//   2. missed: at each run, did a qualifying dip go unbought while a slot was free (after held names, earnings skips, the volume filter)?
//   3. sells:  did each sale happen when the v3.2 rules say (+5% target at a 15-min check, else 3:47 bounce above the 5-day avg, else day 5)?
//   4. results: do the live round trips look like the 5-minute replay's (avg trade +0.76%, 66% winners, 18.6 round trips a month)?
// Prices differ slightly from the bot's (it decides on IEX last trades; this uses SIP 5-minute bars), so near-misses within 0.5 pt are
// labelled 'borderline', not errors. Output: a summary on screen (percentages only) and ~/.sentinel-live/audit.json (stays on the VM).
// Run: node live-dip.mjs audit   (any time outside 3:30-4:00 pm ET; weekends are best). Research tool, not financial advice.
import { readFileSync, writeFileSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import { homedir } from 'node:os';
import { pathToFileURL } from 'node:url';
import { loadLedger } from './ledger.mjs';
import { dipScore, etfDipScore, volumeRatio, volFraction, sessionMinute, ETF_DIP_LIST, DIP, MAX_HOLD, ETF_MAX_HOLD, EXIT_MA, SLOTS, VOL_MAX, PAPER, DATA } from '../scripts/paper-dip.mjs';
import { V32 } from '../scripts/paper-v32.mjs';
import { POOL } from '../scripts/clear-leader.mjs';
import { parseSp500Html } from '../scripts/build-quality-dips.mjs';

export const REPLAY = { avg_trade_pct: 0.76, win_pct: 66, round_trips_per_month: 18.6, per_year_pct: 30.3 };   // v3.2 5-minute replay 2016-2026
const avg = (a) => a.reduce((x, y) => x + y, 0) / a.length;
const hm = (m) => `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(Math.round(m % 60)).padStart(2, '0')}`;
const toMin = (s) => { const m = String(s || '').match(/^(\d{1,2}):(\d{2})/); return m ? +m[1] * 60 + +m[2] : null; };
const etOf = (iso) => {
  const p = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
    .formatToParts(new Date(iso)).map((x) => [x.type, x.value]));
  return { day: `${p.year}-${p.month}-${p.day}`, min: +p.hour * 60 + +p.minute };
};
const PARK_SYMS = new Set([...POOL, 'IEF', 'BIL']);
const isPark = (r) => /parking|switch park|resize park/i.test(r.reason || '') || (PARK_SYMS.has(r.symbol) && !/dip/i.test(r.reason || ''));

/** round trips (FIFO per symbol) from the dip bot's ledger rows; parking trades are left out */
export function roundTrips(rows) {
  const lots = {}, trips = [];
  for (const r of rows.filter((x) => x.bot === 'dip' && !isPark(x)).sort((a, b) => (a.date_et + a.time_et).localeCompare(b.date_et + b.time_et))) {
    const qty = +r.quantity, px = +r.avg_price, min = toMin(r.time_et);
    if (!(qty > 0 && px > 0)) continue;
    if (r.side === 'buy') { (lots[r.symbol] ||= []).push({ qty, px, day: r.date_et, min, why: r.reason || '', run: r.run || '' }); continue; }
    let left = qty; const L = lots[r.symbol] || [];
    while (left > 1e-9 && L.length) {
      const take = Math.min(left, L[0].qty), b = L[0];
      let t = trips.find((x) => x.symbol === r.symbol && x.entry_day === b.day && x.entry_min === b.min && x.exit_day === r.date_et && x.exit_min === min);
      if (!t) { t = { symbol: r.symbol, kind: /etf/i.test(b.why) || ETF_DIP_LIST.includes(r.symbol) ? 'etf' : 'stock', entry_day: b.day, entry_min: b.min, entry_run: b.run, entry_px: b.px, exit_day: r.date_et, exit_min: min, exit_px: px, exit_why: r.reason || '', exit_run: r.run || '', qty: 0 }; trips.push(t); }
      t.qty += take; b.qty -= take; left -= take; if (b.qty <= 1e-9) L.shift();
    }
    lots[r.symbol] = L;
  }
  for (const t of trips) t.ret = t.exit_px / t.entry_px - 1;
  const open = Object.entries(lots).flatMap(([s, L]) => L.filter((b) => b.qty > 1e-9).map((b) => ({ symbol: s, kind: /etf/i.test(b.why) || ETF_DIP_LIST.includes(s) ? 'etf' : 'stock', entry_day: b.day, entry_min: b.min, entry_px: b.px, entry_run: b.run })));
  return { trips, open };
}

/** every live run the bot logged: 15-min checks ('check') and the 3:47 step ('close') */
export function liveRuns(state) {
  const runs = [];
  for (const x of state.intraday || []) if (x.mode === 'live' && !x.error && x.today) runs.push({ kind: 'check', day: x.today, min: toMin(x.ny_time) ?? etOf(x.run).min, earn: x.earnings_skip || [], placed: x.placed || [], holding: (x.holding || []).map((h) => h.symbol) });
  for (const h of state.history || []) if (h.mode === 'live' && !h.error && h.today && (h.placed || h.strategy)) runs.push({ kind: 'close', day: h.today, min: toMin(h.ny_time) ?? etOf(h.run).min, earn: h.earnings_skip || [], placed: h.placed || [], prices_at_order: h.prices_at_order || {} });
  return runs.sort((a, b) => (a.day + hm(a.min)).localeCompare(b.day + hm(b.min)));
}

export async function audit({ home, api, members = null, wikiHtml = null, today = etOf(new Date().toISOString()).day, log = console.log }) {
  const state = JSON.parse(readFileSync(join(home, 'dip-state.json'), 'utf8'));
  const L = loadLedger(home), { trips, open } = roundTrips(L.rows), runs = liveRuns(state);
  if (!runs.length) throw new Error('no live runs in dip-state.json');
  const first = runs[0].day, v32from = runs.find((r) => r.kind === 'check')?.day || null;
  // trading days + closing minutes (half days)
  const cal = await api(PAPER, `/v2/calendar?start=${new Date(new Date(first).getTime() - 460 * 86400e3).toISOString().slice(0, 10)}&end=${today}`);
  const safeEnd = (iso) => new Date(Math.min(new Date(iso).getTime(), Date.now() - 16 * 60e3)).toISOString();   // free data plan: no SIP data from the last 15 minutes
  const days = cal.map((c) => c.date), closeMin = Object.fromEntries(cal.map((c) => [c.date, toMin(c.close) ?? 960]));
  const liveDays = days.filter((d) => d >= first && d <= today && runs.some((r) => r.day === d));
  const fi = days.indexOf(liveDays[0]);
  members ||= [...new Set(parseSp500Html(wikiHtml ?? await (await fetch('https://en.wikipedia.org/wiki/List_of_S%26P_500_companies', { headers: { 'User-Agent': 'sec-edgar-worker live-audit/1.0' } })).text()).map((m) => m.symbol))];
  const traded = [...new Set([...trips.map((t) => t.symbol), ...open.map((t) => t.symbol)])];
  const syms = [...new Set([...members, ...ETF_DIP_LIST, 'SPY', ...traded])];
  // daily bars (split + dividend adjusted), 300 trading days back
  const daily = Object.fromEntries(syms.map((s) => [s, []]));
  for (let i = 0; i < syms.length; i += 100) {
    const p = new URLSearchParams({ symbols: syms.slice(i, i + 100).join(','), timeframe: '1Day', start: days[Math.max(0, fi - 300)], end: safeEnd(today + 'T23:59:00Z'), adjustment: 'all', feed: 'sip', limit: '10000' });
    for (;;) { const js = await api(DATA, '/v2/stocks/bars?' + p); for (const [s, bl] of Object.entries(js?.bars || {})) for (const b of bl) daily[s]?.push({ d: etOf(b.t).day, c: b.c, v: b.v }); if (!js?.next_page_token) break; p.set('page_token', js.next_page_token); }
  }
  // 5-minute bars for every live day (same adjustment, so they line up with the daily closes)
  const bars = {};
  for (const d of liveDays) {
    bars[d] = {};
    for (let i = 0; i < syms.length; i += 100) {
      const p = new URLSearchParams({ symbols: syms.slice(i, i + 100).join(','), timeframe: '5Min', start: d + 'T13:00:00Z', end: safeEnd(d + 'T21:30:00Z'), adjustment: 'all', feed: 'sip', limit: '10000' });
      for (;;) { const js = await api(DATA, '/v2/stocks/bars?' + p); for (const [s, bl] of Object.entries(js?.bars || {})) for (const b of bl) { const e = etOf(b.t); if (e.day === d) (bars[d][s] ||= []).push({ m: e.min, c: b.c, v: b.v }); } if (!js?.next_page_token) break; p.set('page_token', js.next_page_token); }
    }
  }
  const PRI = new Map(), prior = (s, d) => { const k = s + '|' + d; if (!PRI.has(k)) PRI.set(k, (daily[s] || []).filter((b) => b.d < d)); return PRI.get(k); };
  const closeOn = (s, d) => (daily[s] || []).find((b) => b.d === d)?.c ?? null;
  const pxAt = (s, d, min) => { const B = bars[d]?.[s]; if (!B) return null; let px = null; for (const b of B) if (b.m + 5 <= min) px = b.c; return px; };   // last finished 5-min bar
  const volEst = (s, d, min) => {   // the bot's volume filter: today's volume up to 16 minutes ago, scaled to a full day
    const cut = min - 16, B = bars[d]?.[s]; if (!B || cut <= 600) return null;
    const part = B.filter((b) => b.m + 5 <= cut).reduce((a, b) => a + (b.v || 0), 0), f = volFraction(sessionMinute(cut, closeMin[d] ?? 960));
    return part > 0 && f > 0.2 ? part / f : null;
  };
  const score = (s, d, min, kind) => {
    const pc = prior(s, d).map((b) => b.c), px = pxAt(s, d, min);
    if (!(px > 0) || pc.length < 200) return { px, ex: null, ok: false, why: 'no data' };
    if (kind === 'etf') { const r = px / pc.at(-5) - 1, ma = avg([...pc.slice(-199), px]); return { px, ex: r, above: px > ma, ok: etfDipScore(pc, px) != null }; }
    const sp = prior('SPY', d).map((b) => b.c), spx = pxAt('SPY', d, min);
    const ex = px / pc.at(-5) - 1 - (spx / sp.at(-5) - 1), ma = avg([...pc.slice(-199), px]);
    return { px, ex, above: px > ma, ma, ok: dipScore(pc, px, sp, spx) != null };
  };
  const tradeAt = (t, d, min) => { const di = days.indexOf(d), ei = days.indexOf(t.entry_day); return di - ei; };
  const openAt = (d, min) => [...trips, ...open].filter((t) => (t.entry_day < d || (t.entry_day === d && t.entry_min <= min)) && (!t.exit_day || t.exit_day > d || (t.exit_day === d && t.exit_min > min)));

  // ---- 1. buys
  const runOf = (t) => runs.filter((r) => r.day === t.entry_day && r.min <= (t.entry_min ?? 9e9) + 1).at(-1) || null;
  const buys = [...trips, ...open].filter((t) => t.entry_day >= first).map((t) => {
    const r = runOf(t), min = r?.min ?? t.entry_min, sc = score(t.symbol, t.entry_day, min, t.kind);
    const need = t.kind === 'etf' ? -0.05 : -DIP, miss = sc.ex == null ? null : sc.ex - need;
    const verdict = sc.ok ? 'ok' : sc.ex == null ? 'no data' : (miss <= 0.005 && (sc.above || (sc.ma && sc.px > sc.ma * 0.995))) ? 'borderline (price feed)' : 'NOT a dip by the rules';
    return { symbol: t.symbol, kind: t.kind, day: t.entry_day, decided: hm(min), run: r?.kind || '?', dip_vs_spy_pct: sc.ex == null ? null : +(sc.ex * 100).toFixed(1), above_200d: sc.above ?? null, verdict };
  });
  // ---- 2. missed dips (a qualifying dip unbought while a slot was free)
  const missed = [], extra = [];
  for (const r of runs) {
    const bought = new Set([...trips, ...open].filter((t) => t.entry_day === r.day && runOf(t) === r).map((t) => t.symbol));
    const before = openAt(r.day, r.min - 0.5).filter((t) => !(t.exit_day === r.day && Math.abs(t.exit_min - r.min) <= 3));   // its own sells happen first
    const held = new Set([...before.map((t) => t.symbol), ...(r.holding || [])]), boughtToday = new Set([...trips, ...open].filter((t) => t.entry_day === r.day && t.entry_min < r.min - 1).map((t) => t.symbol));
    const free = SLOTS - before.length;
    const cand = [];
    for (const s of members) {
      if (POOL.includes(s) || held.has(s) || boughtToday.has(s)) continue;
      const sc = score(s, r.day, r.min, 'stock'); if (!sc.ok) continue;
      const vr = volumeRatio(prior(s, r.day).map((b) => b.v), volEst(s, r.day, r.min));
      cand.push({ s, ex: sc.ex, earn: r.earn.includes(s), heavy: vr != null && vr > VOL_MAX, kind: 'stock' });
    }
    // ETF dips: the bot skips today's parking ETF; that pick isn't known here, so every parking ETF is left out
    for (const s of ETF_DIP_LIST) { if (held.has(s) || boughtToday.has(s) || PARK_SYMS.has(s)) continue; const sc = score(s, r.day, r.min, 'etf'); if (sc.ok) cand.push({ s, ex: sc.ex, kind: 'etf' }); }
    const stocks = cand.filter((c) => c.kind === 'stock' && !c.earn && !c.heavy).sort((a, b) => a.ex - b.ex), etfs = cand.filter((c) => c.kind === 'etf').sort((a, b) => a.ex - b.ex);
    const expect = [...stocks, ...etfs].slice(0, Math.max(0, free));
    for (const c of expect) if (!bought.has(c.s)) missed.push({ day: r.day, time: hm(r.min), run: r.kind, symbol: c.s, kind: c.kind, dip_vs_spy_pct: +(c.ex * 100).toFixed(1), free_slots: free });
    for (const s of bought) if (!expect.some((c) => c.s === s)) extra.push({ day: r.day, time: hm(r.min), run: r.kind, symbol: s, in_rules_list: cand.some((c) => c.s === s), skipped_by: cand.find((c) => c.s === s)?.earn ? 'earnings' : cand.find((c) => c.s === s)?.heavy ? 'volume' : null });
  }
  // one line per day + stock: first check it qualified with a free slot, how many checks, and whether the bot bought it later that day
  const missAgg = {};
  for (const m of missed) {
    const k = m.day + '|' + m.symbol, later = [...trips, ...open].find((t) => t.symbol === m.symbol && t.entry_day === m.day);
    (missAgg[k] ||= { day: m.day, symbol: m.symbol, kind: m.kind, first: m.time, first_run: m.run, checks: 0, deepest_pct: m.dip_vs_spy_pct, bought_later: later ? hm(later.entry_min) : null }).checks++;
    missAgg[k].deepest_pct = Math.min(missAgg[k].deepest_pct, m.dip_vs_spy_pct);
  }
  const missList = Object.values(missAgg), neverBought = missList.filter((m) => !m.bought_later), late = missList.filter((m) => m.bought_later);
  // ---- 3. sells: when do the v3.2 rules say each trip should end?
  const buyPx = {};
  for (const r of runs) for (const p of r.placed) if (p.side === 'buy') buyPx[`${r.day}:${p.symbol}`] ??= p.seen_px ?? r.prices_at_order?.[p.symbol] ?? null;
  const sells = trips.filter((t) => t.entry_day >= first).map((t) => {
    const ref = buyPx[`${t.entry_day}:${t.symbol}`] || t.entry_px, maxHold = t.kind === 'etf' ? ETF_MAX_HOLD : MAX_HOLD;
    let implied = null;
    for (const d of days.filter((x) => x >= t.entry_day && x <= today)) {
      const age = tradeAt(t, d); if (age < 0) continue;
      for (const r of runs.filter((x) => x.day === d)) {
        const px = pxAt(t.symbol, d, r.min); if (!(px > 0)) continue;
        if (r.kind === 'check' && age >= 1 && px >= ref * (1 + V32.target)) { implied = { day: d, time: hm(r.min), why: 'target +5%', px }; break; }
        if (r.kind === 'close') {
          const pc = prior(t.symbol, d).map((b) => b.c);
          if (age >= maxHold) { implied = { day: d, time: hm(r.min), why: `held ${age} days`, px }; break; }
          if (age >= 1 && pc.length >= EXIT_MA - 1 && px > avg([...pc.slice(-(EXIT_MA - 1)), px])) { implied = { day: d, time: hm(r.min), why: 'bounce above 5-day avg', px }; break; }
        }
      }
      if (implied) break;
    }
    const same = implied && implied.day === t.exit_day && Math.abs(toMin(implied.time) - t.exit_min) <= 20;
    return { symbol: t.symbol, entry: t.entry_day, actual: `${t.exit_day} ${hm(t.exit_min)} ${t.exit_why}`.trim(), rules: implied ? `${implied.day} ${implied.time} ${implied.why}` : 'still open by the rules',
      match: !!same, actual_ret_pct: +(t.ret * 100).toFixed(2), rules_ret_pct: implied ? +((implied.px / t.entry_px - 1) * 100).toFixed(2) : null };
  });
  // ---- 4. results vs the replay
  const R = trips.filter((t) => t.entry_day >= first).map((t) => t.ret), n = R.length;
  const months = Math.max(0.25, (new Date(today) - new Date(first)) / (30.44 * 86400e3));
  let lo = null, hi = null;
  if (n >= 3) { const bs = []; for (let k = 0; k < 2000; k++) { let s = 0; for (let i = 0; i < n; i++) s += R[Math.floor(Math.random() * n)]; bs.push(s / n); } bs.sort((a, b) => a - b); lo = bs[100]; hi = bs[1899]; }
  const results = { round_trips: n, avg_trade_pct: n ? +(avg(R) * 100).toFixed(2) : null, median_trade_pct: n ? +([...R].sort((a, b) => a - b)[Math.floor(n / 2)] * 100).toFixed(2) : null,
    win_pct: n ? Math.round(100 * R.filter((x) => x > 0).length / n) : null, round_trips_per_month: +(n / months).toFixed(1), avg_trade_90pct_range: lo == null ? null : [+(lo * 100).toFixed(2), +(hi * 100).toFixed(2)],
    replay: REPLAY, replay_inside_range: lo == null ? null : REPLAY.avg_trade_pct / 100 >= lo && REPLAY.avg_trade_pct / 100 <= hi };
  const out = { built: new Date().toISOString(), window: `${first} to ${today}`, v32_live_from: v32from, live_days: liveDays.length, runs: { checks: runs.filter((r) => r.kind === 'check').length, closes: runs.filter((r) => r.kind === 'close').length },
    buys: { checked: buys.length, ok: buys.filter((b) => b.verdict === 'ok').length, borderline: buys.filter((b) => b.verdict.startsWith('borderline')).length, not_a_dip: buys.filter((b) => b.verdict.startsWith('NOT')), no_data: buys.filter((b) => b.verdict === 'no data').length, rows: buys },
    missed: { never_bought: neverBought, bought_later_same_day: late, per_check: missed.length }, extra, sells: { checked: sells.length, match: sells.filter((s) => s.match).length, mismatches: sells.filter((s) => !s.match), rows: sells }, results };
  writeFileSync(join(home, 'audit.json'), JSON.stringify(out, null, 1));
  // ---- summary (percentages only)
  log(`LIVE AUDIT ${out.window} | v3.2 live from ${v32from || '-'} | ${out.live_days} days | ${out.runs.checks} 15-min checks + ${out.runs.closes} 3:47 runs`);
  log(`1. Buys: ${out.buys.checked} checked -> ${out.buys.ok} real dips, ${out.buys.borderline} borderline (price feed), ${out.buys.not_a_dip.length} NOT dips, ${out.buys.no_data} no data`);
  for (const b of out.buys.not_a_dip) log(`   NOT A DIP: ${b.day} ${b.decided} ${b.symbol} dip vs SPY ${b.dip_vs_spy_pct}% above 200d ${b.above_200d}`);
  log(`2. Dips the rules would have bought (slot free, not held, not earnings/volume-skipped): ${neverBought.length} never bought that day, ${late.length} bought later the same day`);
  for (const m of neverBought.slice(0, 15)) log(`   NEVER BOUGHT: ${m.day} from ${m.first} (${m.first_run}) ${m.symbol} down to ${m.deepest_pct}% ${m.kind === 'etf' ? 'over 5 days' : 'vs SPY'}, ${m.checks} check(s)`);
  for (const m of late.slice(0, 10)) log(`   LATE: ${m.day} ${m.symbol} qualified from ${m.first}, bought ${m.bought_later} (${m.checks} check(s) later)`);
  log(`   Bought but not in the rules' top picks: ${extra.length}` + (extra.length ? ' -> ' + extra.slice(0, 10).map((e) => `${e.day} ${e.time} ${e.symbol}${e.in_rules_list ? ' (lower rank)' : ' (not a dip here)'}${e.skipped_by ? ' [' + e.skipped_by + ']' : ''}`).join('; ') : ''));
  log(`3. Sells: ${out.sells.match}/${out.sells.checked} happened when the v3.2 rules say`);
  for (const s of out.sells.mismatches.slice(0, 15)) log(`   ${s.symbol} (in ${s.entry}): actual ${s.actual} ${s.actual_ret_pct}% | rules ${s.rules} ${s.rules_ret_pct ?? ''}%`);
  log(`4. Results: ${n} round trips, avg ${results.avg_trade_pct}% (median ${results.median_trade_pct}%), ${results.win_pct}% winners, ${results.round_trips_per_month}/month` +
    (lo != null ? ` | 90% range of the live average ${results.avg_trade_90pct_range[0]}% to ${results.avg_trade_90pct_range[1]}%` : '') + ` | replay: avg +${REPLAY.avg_trade_pct}%, ${REPLAY.win_pct}% winners, ${REPLAY.round_trips_per_month}/month`);
  log(`Saved details: ${join(home, 'audit.json')} (stays on this machine)`);
  return out;
}

function config(home) {
  const f = join(home, 'config.env'), out = {};
  if (!existsSync(f)) return out;
  for (const raw of readFileSync(f, 'utf8').split('\n')) {
    const line = raw.trim(); if (!line || line.startsWith('#')) continue;
    const m = line.match(/^([A-Z_][A-Z0-9_]*)=(.*)$/); if (!m) continue;
    let v = m[2].trim(); if (/^["']/.test(v)) { const q = v[0], e = v.indexOf(q, 1); v = e > 0 ? v.slice(1, e) : v.slice(1); } else v = v.replace(/(^|\s+)#.*$/, '').trim();
    out[m[1]] = v;
  }
  return out;
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const home = process.env.SENTINEL_HOME || join(homedir(), '.sentinel-live'), C = { ...config(home), ...process.env };
  const H = { 'APCA-API-KEY-ID': C.APCA_API_KEY_ID, 'APCA-API-SECRET-KEY': C.APCA_API_SECRET_KEY };
  let calls = 0;
  const api = async (base, path) => { calls++; if (calls % 150 === 0) await new Promise((r) => setTimeout(r, 30e3)); const r = await fetch(base + path, { headers: H }); const t = await r.text(); if (!r.ok) throw new Error(`${r.status} ${path.split('?')[0]}: ${t.slice(0, 150)}`); return t ? JSON.parse(t) : null; };
  audit({ home, api }).catch((e) => { console.error('audit failed:', e.message); process.exit(1); });
}
