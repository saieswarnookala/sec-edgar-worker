import assert from 'node:assert/strict';
import { volumeRatio, volFraction, sessionMinute, inWindow, volScale, virtualStep, dipScore, shouldExit, parkSymbol, decide, etfDipScore, ETF_MAX_HOLD, TUNED, mixStep, MIX, siCandidates, parseSI, shortFilter, fetchShortInterest, bondParkSymbol, BOND, v31Step, V31 } from './scripts/paper-dip.mjs';
let n = 0; const ok = (name, f) => { f(); n++; console.log('ok  ', name); };
const flat = (v, k = 210) => Array(k).fill(v);
ok('dip: uptrend stock down 12% vs flat SPY qualifies', () => {
  const c = [...Array(200).fill(80), ...Array(10).fill(100)]; const sc = dipScore(c, 88, flat(400), 400);
  assert.ok(sc <= -0.10 && sc > -0.13);
});
ok('dip: stock below its 200-day average is skipped', () => { assert.equal(dipScore([...Array(200).fill(150), ...Array(10).fill(100)], 88, flat(400), 400), null); });
ok('dip: 8% drop is not enough', () => { assert.equal(dipScore([...Array(200).fill(80), ...Array(10).fill(100)], 92, flat(400), 400), null); });
ok('dip: market fell too -> relative drop counts', () => { assert.equal(dipScore([...Array(200).fill(80), ...Array(10).fill(100)], 88, flat(400), 380), null); });
ok('exit: not on entry day', () => { assert.equal(shouldExit({ age: 0, closes: [90, 90, 90, 90], px: 120 }), null); });
ok('exit: bounce above 5-day avg', () => { assert.match(shouldExit({ age: 2, closes: [100, 95, 90, 88], px: 96 }), /bounced/); });
ok('exit: max hold', () => { assert.match(shouldExit({ age: 5, closes: [100, 95, 90, 88], px: 80 }), /max/); });
ok('park: cash when SPY below 100-day avg', () => { assert.equal(parkSymbol({ clPos: 'QQQ', spyCloses: flat(500, 120), spyPx: 480 }), null); assert.equal(parkSymbol({ clPos: 'QQQ', spyCloses: flat(500, 120), spyPx: 520 }), 'QQQ'); });
ok('decide: exits, entries, parking resize', () => {
  const days = ['2026-11-02', '2026-11-03', '2026-11-04', '2026-11-05', '2026-11-06', '2026-11-09'];
  const d = decide({ today: '2026-11-09', days, equity: 10000, state: { positions: [{ symbol: 'AAA', entry_date: '2026-11-03', qty: 10 }, { symbol: 'BBB', entry_date: '2026-11-06', qty: 10 }] },
    held: { AAA: 10, BBB: 10, SPY: 15 }, prices: { AAA: 101, BBB: 50, CCC: 40, DDD: 20, QQQ: 500, SPY: 600 },
    closes: { AAA: [100, 100, 100, 100], BBB: [60, 58, 56, 55] }, scores: { CCC: -0.15, DDD: -0.11 }, park: 'QQQ', parkHeld: { SPY: 15 } });
  assert.deepEqual(d.sells.map((s) => s.symbol), ['AAA']);         // AAA closed above its 5-day average -> sell; BBB still below -> keep
  assert.deepEqual(d.buys.map((b) => b.symbol), ['CCC', 'DDD']);
  assert.equal(d.buys[0].qty, 25);                                  // 10% of $10k / $40
  assert.ok(d.parkTrades.some((t) => t.symbol === 'SPY' && t.side === 'sell'));
  assert.ok(d.parkTrades.some((t) => t.symbol === 'QQQ' && t.side === 'buy'));
});
ok('half day: trade window is 12:00-12:57 pm, normal day 3:00-3:57 pm', () => {
  assert.ok(inWindow(15 * 60 + 25) && !inWindow(12 * 60 + 25) && !inWindow(15 * 60 + 58));
  assert.ok(inWindow(12 * 60 + 25, 780) && !inWindow(15 * 60 + 25, 780) && !inWindow(12 * 60 + 58, 780));
});
ok('half day: volume curve squeezed into the 9:30-1:00 session', () => {
  assert.equal(sessionMinute(900), 900);
  assert.equal(sessionMinute(780, 780), 960);                        // 1:00 pm close = end of curve; 12:28 on a half day ~ 3:00 on a normal day
  assert.ok(Math.abs(volFraction(sessionMinute(12 * 60 + 28, 780)) - volFraction(15 * 60)) < 0.02);
});
ok('vol sizing: calm market -> half size, jumpy -> 1.5x', () => {
  const calm = [], jumpy = []; let a = 400, b = 400;
  for (let i = 0; i < 300; i++) { a *= 1 + (i < 250 ? 0.015 : 0.002) * (i % 2 ? 1 : -1); calm.push(a); b *= 1 + (i < 250 ? 0.003 : 0.03) * (i % 2 ? 1 : -1); jumpy.push(b); }
  const c = volScale(calm), j = volScale(jumpy);
  assert.ok(c.scale < 0.6 && c.scale >= 0.5, 'calm ' + JSON.stringify(c)); assert.ok(j.scale > 1.4 && j.scale <= 1.5, 'jumpy ' + JSON.stringify(j));
  assert.equal(volScale([400, 401, 402]).scale, 1);                      // not enough history -> normal size
});
ok('vol bot: virtual buy sized by scale, then sells on bounce', () => {
  const days = ['2026-11-09', '2026-11-10', '2026-11-11'];
  let r = virtualStep({ vs: undefined, today: '2026-11-10', days, prices: { CCC: 50, QQQ: 500 }, closes: {}, scores: { CCC: -0.15 }, park: 'QQQ', scale: 0.5 });
  assert.equal(r.vs.positions.length, 1); assert.ok(Math.abs(r.vs.positions[0].qty * 50 - 500) < 1);   // 5% of $10k
  assert.ok(Object.keys(r.vs.park).includes('QQQ'));
  const r2 = virtualStep({ vs: r.vs, today: '2026-11-11', days, prices: { CCC: 60, QQQ: 500 }, closes: { CCC: [50, 50, 50, 50] }, scores: {}, park: 'QQQ', scale: 1 });
  assert.equal(r2.vs.positions.length, 0); assert.equal(r2.vs.trades[0].ret_pct, 20);
  assert.ok(Math.abs(r2.equity - 10100) < 1, 'equity ' + r2.equity);  // +$100 on the $500 position
});
ok('etf dip: uptrend ETF down 6% over 5 days qualifies; 4% does not; downtrend skipped', () => {
  const c = [...Array(200).fill(80), ...Array(10).fill(100)];
  assert.ok(etfDipScore(c, 94) <= -0.05); assert.equal(etfDipScore(c, 96), null);
  assert.equal(etfDipScore([...Array(200).fill(150), ...Array(10).fill(100)], 94), null);
});
ok('etf sleeve: stocks get slots first, ETFs fill the rest; none without etfScores (live bot unchanged)', () => {
  const days = ['2026-11-09', '2026-11-10'], prices = { S1: 50, E1: 100, E2: 200, QQQ: 500 };
  const st = { positions: Array.from({ length: 8 }, (_, i) => ({ symbol: 'K' + i, entry_date: '2026-11-10', qty: 1 })) };
  const held = Object.fromEntries(st.positions.map((p) => [p.symbol, 1])); for (let i = 0; i < 8; i++) prices['K' + i] = 1000;
  const d = decide({ today: '2026-11-10', days, state: st, held, equity: 10000, prices, closes: {}, scores: { S1: -0.12 }, park: 'QQQ', parkHeld: {}, etfScores: { E1: -0.06, E2: -0.09 } });
  assert.deepEqual(d.buys.map((b) => b.symbol + ':' + (b.kind || 'stock')), ['S1:stock', 'E2:etf']);   // 2 free slots: stock first, then the bigger ETF dip
  const d0 = decide({ today: '2026-11-10', days, state: st, held, equity: 10000, prices, closes: {}, scores: { S1: -0.12 }, park: 'QQQ', parkHeld: {} });
  assert.deepEqual(d0.buys.map((b) => b.symbol), ['S1']);
});
ok('etf sleeve: ETF held up to 10 days, stock only 5', () => {
  const days = Array.from({ length: 12 }, (_, i) => `2026-11-${String(i + 1).padStart(2, '0')}`);
  const st = { positions: [{ symbol: 'E1', kind: 'etf', entry_date: days[0], qty: 1 }, { symbol: 'S1', entry_date: days[0], qty: 1 }] };
  const d = decide({ today: days[6], days, state: st, held: { E1: 1, S1: 1 }, equity: 10000, prices: { E1: 90, S1: 90, QQQ: 500 }, closes: { E1: [100, 100, 100, 100], S1: [100, 100, 100, 100] }, scores: {}, park: 'QQQ', parkHeld: {} });
  assert.deepEqual(d.sells.map((x) => x.symbol), ['S1']); assert.equal(ETF_MAX_HOLD, 10);
  const d2 = decide({ today: days[10], days, state: st, held: { E1: 1 }, equity: 10000, prices: { E1: 90, QQQ: 500 }, closes: { E1: [100, 100, 100, 100] }, scores: {}, park: 'QQQ', parkHeld: {} });
  assert.match(d2.sells[0].reason, /max 10/);
});
ok('etf virtual bot keeps the ETF tag across days', () => {
  const days = ['2026-11-09', '2026-11-10', '2026-11-11'];
  const r = virtualStep({ vs: undefined, today: '2026-11-10', days, prices: { E1: 100, QQQ: 500 }, closes: {}, scores: {}, park: 'QQQ', scale: 1, etfScores: { E1: -0.07 } });
  assert.equal(r.vs.positions[0].kind, 'etf');
  const r2 = virtualStep({ vs: r.vs, today: '2026-11-11', days, prices: { E1: 99, QQQ: 500 }, closes: { E1: [100, 100, 100, 100] }, scores: {}, park: 'QQQ', scale: 1 });
  assert.equal(r2.vs.positions.length, 1, 'ETF still held (below its 5-day avg, day 1 of 10)');
});
ok('tuned dip: 8% drop with 150-day trend qualifies where the 10%/200-day rule does not', () => {
  const closes = [...Array(60).fill(60), ...Array(145).fill(70), ...Array(5).fill(100)], spy = Array(210).fill(500);
  assert.equal(dipScore(closes, 91, spy, 500), null);                       // 9% dip: too small for the live rule
  assert.ok(dipScore(closes, 91, spy, 500, TUNED) <= -0.08);                 // but fine for the tuned rule
  assert.equal(dipScore([...Array(100).fill(200), ...Array(110).fill(100)], 91, spy, 500, TUNED), null);   // below its 150-day avg
});
ok('tuned dip: stocks held up to 7 days', () => {
  const days = Array.from({ length: 12 }, (_, i) => `2026-11-${String(i + 1).padStart(2, '0')}`);
  const st = { positions: [{ symbol: 'S1', entry_date: days[0], qty: 1 }] }, args = { days, state: st, held: { S1: 1 }, equity: 10000, prices: { S1: 90, QQQ: 500 }, closes: { S1: [100, 100, 100, 100] }, scores: {}, park: 'QQQ', parkHeld: {} };
  assert.equal(decide({ ...args, today: days[6], stockMaxHold: TUNED.maxHold }).sells.length, 0);
  assert.match(decide({ ...args, today: days[7], stockMaxHold: TUNED.maxHold }).sells[0].reason, /max 7/);
  assert.match(decide({ ...args, today: days[6] }).sells[0].reason, /max 5/);   // live bot unchanged
});
console.log(`\n${n} passed`);

// volume filter
{
  const base = Array(54).fill(1000);
  const quiet = volumeRatio(base, 1500), heavy = volumeRatio([...Array(50).fill(1000), 3000, 3000, 3000, 3000], 4000);
  if (!(Math.abs(quiet - 1.1) < 1e-9)) throw new Error('quiet ratio ' + quiet);
  if (!(Math.abs(heavy - 3.2) < 1e-9)) throw new Error('heavy ratio ' + heavy);
  if (volumeRatio(Array(20).fill(1), 1) !== null) throw new Error('short history should be null');
  if (!(volFraction(930) === 0.74 && volFraction(960) === 1 && volFraction(500) === 0)) throw new Error('vol curve');
  console.log('ok   volume filter ratio and curve');
}
{
  // fractional sizing for a small live account: $1,000 with a $600 stock still gets a ~$100 slot
  const days = ['2026-11-06', '2026-11-09'];
  const d = decide({ today: '2026-11-09', days, equity: 1000, state: { positions: [] }, held: {}, prices: { BIG: 600, SMALL: 20, QQQ: 500 },
    closes: {}, scores: { BIG: -0.15, SMALL: -0.11 }, park: 'QQQ', parkHeld: {}, fractional: true });
  const big = d.buys.find((b) => b.symbol === 'BIG');
  if (!big || Math.abs(big.qty * 600 - 100) > 0.01 || big.qty >= 1) throw new Error('fractional buy ' + JSON.stringify(d.buys));
  const pk = d.parkTrades.find((t) => t.symbol === 'QQQ');
  if (!pk || pk.side !== 'buy' || Math.abs(pk.qty * 500 - 780) > 0.01) throw new Error('fractional parking ' + JSON.stringify(d.parkTrades));
  const whole = decide({ today: '2026-11-09', days, equity: 1000, state: { positions: [] }, held: {}, prices: { BIG: 600, QQQ: 500 }, closes: {}, scores: { BIG: -0.15 }, park: 'QQQ', parkHeld: {} });
  if (whole.buys.length) throw new Error('whole shares should skip a $600 stock in a $100 slot');
  ok('mix bot 7: 4 drift + 6 dip slots, drift held 60 days, dip smart exit, parking', () => {
  const days = Array.from({ length: 70 }, (_, i) => `d${String(i).padStart(2, '0')}`);
  const prices = { SPY: 500, QQQ: 400 }, scores = {}, drift = [];
  for (let i = 0; i < 8; i++) { prices['D' + i] = 50; scores['D' + i] = -0.10 - i / 100; prices['E' + i] = 20; drift.push({ symbol: 'E' + i, r: 0.05 + i / 100 }); }
  let r = mixStep({ vs: undefined, today: days[0], days, prices, closes: {}, scores, park: 'QQQ', driftSignals: drift });
  const k = (kind) => r.vs.positions.filter((p) => p.kind === kind);
  assert.equal(k('drift').length, MIX.driftSlots); assert.equal(k('dip').length, MIX.dipSlots);
  assert.deepEqual(k('drift').map((p) => p.symbol), ['E7', 'E6', 'E5', 'E4']);          // biggest reactions first
  assert.deepEqual(k('dip').map((p) => p.symbol), ['D7', 'D6', 'D5', 'D4', 'D3', 'D2']); // biggest dips first
  assert.equal(r.equity, 10000); assert.equal(r.vs.park.QQQ, undefined);                  // 100% invested -> nothing parked
  // day 1: dips bounce above their 5-day average -> sold; drift kept; freed money parked
  const p1 = { ...prices }; for (let i = 0; i < 8; i++) p1['D' + i] = 60;
  const closes = Object.fromEntries(Object.keys(p1).map((s) => [s, [50, 50, 50, 50]]));
  r = mixStep({ vs: r.vs, today: days[1], days, prices: p1, closes, scores: {}, park: 'QQQ', driftSignals: [] });
  assert.equal(r.vs.positions.length, 4); assert.ok(r.vs.park.QQQ > 0); assert.ok(r.equity > 10000);
  assert.equal(r.vs.trades.filter((t) => t.kind === 'dip' && t.ret_pct === 20).length, 6);
  // day 60: drift positions sold after 60 trading days
  r = mixStep({ vs: r.vs, today: days[59], days, prices: p1, closes, scores: {}, park: null, driftSignals: [] });
  assert.equal(r.vs.positions.length, 4);
  r = mixStep({ vs: r.vs, today: days[60], days, prices: p1, closes, scores: {}, park: null, driftSignals: [] });
  assert.equal(r.vs.positions.length, 0); assert.ok(/drift max 60/.test(r.done.join(' ')));
  assert.equal(Object.keys(r.vs.park).length, 0);                                           // park null = cash
  assert.ok(Math.abs(r.vs.cash - r.equity) < 0.01);
});
{
  const q = '"accountingYearMonthNumber"|"symbolCode"|"issueName"|"currentShortPositionQuantity"|"averageDailyVolumeQuantity"|"daysToCoverQuantity"\n"20261015"|"AAPL"|"Apple Inc."|"100"|"50"|"2.00"\n"20261015"|"BRK.B"|"Berkshire"|"900"|"100"|"9.00"\n';
  const u = 'accountingYearMonthNumber|symbolCode|issueName|currentShortPositionQuantity|averageDailyVolumeQuantity|daysToCoverQuantity\n20190614|XYZ|Foo "Bar Inc|10|5|\n20190614|AAPL|Apple Inc.|47003511|26629536|1.77\n';
  assert.deepEqual(parseSI(q), { AAPL: 2, 'BRK.B': 9 }); assert.deepEqual(parseSI(u), { XYZ: 2, AAPL: 1.77 });
  const c = siCandidates('2026-11-16'); assert.ok(c.includes('20261030') && c.includes('20261015')); assert.ok(!c.some((d) => d > '20261104'));   // >= 12 days old
  assert.equal(c[0], '20261030');
  const r = shortFilter({ AAPL: -0.12, 'BRK-B': -0.15, NEW: -0.11 }, { AAPL: 2, 'BRK.B': 9 });
  assert.deepEqual(Object.keys(r.kept).sort(), ['AAPL', 'NEW']); assert.deepEqual(r.skipped, { 'BRK-B': 9 });
  const big = q + Array(400).fill('"20261030"|"ZZZ"|"Z"|"1"|"1"|"1.00"').join('\n');
  const fake = async (url) => ({ ok: url.endsWith('shrt20261030.csv'), text: async () => big });
  const got = await fetchShortInterest('2026-11-16', fake); assert.equal(got.date, '20261030'); assert.equal(got.dtc['BRK.B'], 9);
  console.log('ok   bot 8 FINRA parse/candidates/filter/fetch');
}
console.log('ok   fractional sizing for small live account');
}

// Bot 9: bonds instead of cash
{
  const up = Array.from({ length: 120 }, (_, i) => 90 + i * 0.1), down = Array.from({ length: 120 }, (_, i) => 110 - i * 0.1);
  const eq = (a, b, m) => { if (a !== b) throw new Error(m + ': ' + a + ' vs ' + b); };
  eq(bondParkSymbol({ park: 'QQQ', bondCloses: down, bondPx: 90 }), 'QQQ', 'market OK keeps Clear Leader');
  eq(bondParkSymbol({ park: null, bondCloses: up, bondPx: 102 }), BOND, 'weak market + IEF trending up -> IEF');
  eq(bondParkSymbol({ park: null, bondCloses: down, bondPx: 98 }), null, 'weak market + IEF trending down -> cash');
  eq(bondParkSymbol({ park: null, bondCloses: up.slice(0, 50), bondPx: 102 }), null, 'too little IEF history -> cash');
  eq(bondParkSymbol({ park: null, bondCloses: up, bondPx: undefined }), null, 'no IEF price -> cash');
  const prices = { SPY: 100, IEF: 102, AAA: 50 }, closes = { SPY: Array(200).fill(100), IEF: up, AAA: Array(200).fill(50) };
  const a = virtualStep({ vs: undefined, today: '2026-11-19', days: ['2026-11-18', '2026-11-19'], prices, closes, scores: {}, park: 'IEF', scale: 1 });
  const b = virtualStep({ vs: undefined, today: '2026-11-19', days: ['2026-11-18', '2026-11-19'], prices, closes, scores: {}, park: null, scale: 1 });
  if (!(a.vs.park.IEF > 0) || Object.keys(b.vs.park).length) throw new Error('bond bot should park in IEF, twin in cash');
  console.log('ok   bot 9 bond parking: Clear Leader when market OK, IEF only when trending up, else cash; twin stays in cash');
}

// Bot 11: v3.0 + 2 drift slots
{
  const days = Array.from({ length: 70 }, (_, i) => `2026-${String(9 + Math.floor(i / 28)).padStart(2, '0')}-${String(1 + (i % 28)).padStart(2, '0')}`);
  const closes = { SPY: Array(250).fill(100), AAA: Array(250).fill(50), BBB: Array(250).fill(20), CCC: Array(250).fill(10), QQQ: Array(250).fill(400) };
  const prices = { SPY: 100, AAA: 50, BBB: 20, CCC: 10, QQQ: 400 };
  let r = v31Step({ vs: undefined, today: days[0], days, prices, closes, scores: {}, park: 'QQQ', driftSignals: [{ symbol: 'AAA', r: 0.08 }, { symbol: 'BBB', r: 0.06 }, { symbol: 'CCC', r: 0.07 }] });
  if (r.vs.drift.length !== V31.driftSlots) throw new Error('should fill exactly 2 drift slots, got ' + r.vs.drift.length);
  if (r.vs.drift.map((p) => p.symbol).join() !== 'AAA,CCC') throw new Error('should take the 2 biggest reactions');
  if (Math.abs(r.vs.drift[0].qty * 50 - 1000) > 2) throw new Error('drift size should be 10% of $10k');
  const total = r.vs.cash + r.vs.drift.reduce((a, p) => a + p.qty * prices[p.symbol], 0) + Object.entries(r.vs.park).reduce((a, [s, q]) => a + q * prices[s], 0);
  if (Math.abs(total - 10000) > 1) throw new Error('money must add up: ' + total);
  r = v31Step({ vs: r.vs, today: days[59], days, prices, closes, scores: {}, park: 'QQQ', driftSignals: [] });
  if (r.vs.drift.length !== 2) throw new Error('drift held until 60 days');
  r = v31Step({ vs: r.vs, today: days[60], days, prices, closes, scores: {}, park: 'QQQ', driftSignals: [] });
  if (r.vs.drift.length !== 0 || r.vs.trades.filter((t) => t.kind === 'drift').length !== 2) throw new Error('drift sold after 60 days');
  console.log('ok   bot 11 v3.1: 2 biggest drift signals bought at 10%, money adds up, sold after 60 trading days');
}

// Bot 12: v3.2 intraday checks
{
  const { v32Intraday, phase, V32 } = await import('./scripts/paper-v32.mjs');
  const days = ['2026-11-17', '2026-11-18', '2026-11-19'];
  let prices = { SPY: 100, QQQ: 400, AAA: 50, BBB: 20, XLE: 80 };
  let r = v32Intraday({ vs: undefined, today: days[0], days, prices, scores: {}, park: 'QQQ' });
  const tot = (vs, p) => vs.cash + vs.positions.reduce((a, x) => a + x.qty * p[x.symbol], 0) + Object.entries(vs.park).reduce((a, [s, q]) => a + q * p[s], 0);
  if (!(r.vs.park.QQQ > 0) || Math.abs(tot(r.vs, prices) - 10000) > 1) throw new Error('start: money parked in QQQ, total $10k');
  r = v32Intraday({ vs: r.vs, today: days[1], days, prices, scores: { AAA: -0.12, BBB: -0.15 }, etfScores: { XLE: -0.06 }, park: 'QQQ' });
  if (r.vs.positions.map((p) => p.symbol).join() !== 'BBB,AAA,XLE') throw new Error('buy order: biggest stock dip first, then ETF: ' + r.vs.positions.map((p) => p.symbol));
  if (Math.abs(r.vs.positions[0].qty * 20 - 1000) > 2) throw new Error('10% slot');
  if (Math.abs(tot(r.vs, prices) - 10000) > 1) throw new Error('money adds up after buys (funded from parking)');
  const again = v32Intraday({ vs: JSON.parse(JSON.stringify(r.vs)), today: days[1], days, prices: { ...prices, AAA: 60 }, scores: { AAA: -0.12 }, park: 'QQQ' });
  if (again.vs.positions.length !== 3) throw new Error('no same-day target sell and no double buy');
  prices = { ...prices, AAA: 52.6, BBB: 20.9 };
  r = v32Intraday({ vs: r.vs, today: days[2], days, prices, scores: {}, park: 'QQQ' });
  if (r.vs.positions.map((p) => p.symbol).join() !== 'BBB,XLE') throw new Error('AAA +5.2% sold, BBB +4.5% kept: ' + r.vs.positions.map((p) => p.symbol));
  if (Math.abs(tot(r.vs, prices) - (10000 + 20 * 2.6 + 50 * 0.9)) > 2) throw new Error('total after target sell: ' + tot(r.vs, prices));
  if (r.vs.cash > 0.021 * tot(r.vs, prices)) throw new Error('target-sell money goes back to parking');
  const eqp = (a, b) => { if (a !== b) throw new Error(`phase ${a} vs ${b}`); };
  eqp(phase(590, 960), 'closed'); eqp(phase(600, 960), 'intraday'); eqp(phase(935, 960), 'intraday'); eqp(phase(940, 960), 'final'); eqp(phase(957, 960), 'final'); eqp(phase(958, 960), 'closed');
  eqp(phase(760, 780), 'final'); eqp(phase(755, 780), 'intraday'); eqp(phase(778, 780), 'closed');
  console.log(`ok   bot 12 v3.2: dip buys funded from parking (stocks then ETFs), +${V32.target * 100}% target only after 1 day, proceeds re-parked, half-day timing`);
}

// Bot 19: v3.3 = v3.2 + strength sizing, skip earnings dips, sector-wide 1.5x
{
  const { momRanks, earningsInWindow, peerMedian, comboB, decideSized, v33Step, runV33, parse8k, V33 } = await import('./scripts/paper-v33.mjs');
  const { v32Intraday } = await import('./scripts/paper-v32.mjs');
  const ok = (c, m) => { if (!c) throw new Error('bot 19: ' + m); };
  // momentum rank: close 5 days ago vs 257 days ago, average ties, short history -> no rank
  const ser = (a, b) => [...Array(300)].map((_, i) => (i === 300 - 257 ? a : i === 300 - 5 ? b : 100));
  const mr = momRanks({ A: ser(100, 150), B: ser(100, 120), C: ser(100, 120), D: ser(100, 80), E: [1, 2, 3] }, ['A', 'B', 'C', 'D', 'E']);
  ok(mr.A === 1 && mr.D === 0.25 && mr.B === 0.625 && mr.C === 0.625 && !('E' in mr), 'momentum ranks ' + JSON.stringify(mr));
  // earnings window: filing day + next 4 trading days; after 15:45 (SEC time) starts the next day; only items 2.02 / 12
  const days = ['2026-11-02', '2026-11-03', '2026-11-04', '2026-11-05', '2026-11-06', '2026-11-09', '2026-11-10'];
  ok(earningsInWindow([['2026-11-02', 600, '2.02,9.01']], '2026-11-06', days), 'day 5 of window');
  ok(!earningsInWindow([['2026-11-02', 600, '2.02,9.01']], '2026-11-09', days), 'day 6 is outside');
  ok(earningsInWindow([['2026-11-02', 1290, '2.02']], '2026-11-09', days), 'after-15:45 filing shifts the window a day');
  ok(!earningsInWindow([['2026-11-02', 1290, '2.02']], '2026-11-02', days), 'after-15:45 filing does not block its own day');
  ok(!earningsInWindow([['2026-11-03', 600, '5.02,9.01']], '2026-11-04', days), 'non-earnings 8-K ignored');
  ok(earningsInWindow([['2026-11-07', 600, '2.02']], '2026-11-09', days), 'weekend filing counts from Monday');
  ok(!earningsInWindow(null, '2026-11-04', days), 'no data = not skipped');
  const sub = { filings: { recent: { form: ['8-K', '10-Q', '8-K'], items: ['2.02,9.01', '', '8.01'], acceptanceDateTime: ['2026-11-02T21:30:05.000Z', '2026-11-02T21:31:00.000Z', '2026-11-05T13:00:00.000Z'], filingDate: ['2026-11-02', '2026-11-02', '2026-11-05'] } } };
  ok(JSON.stringify(parse8k(sub)) === JSON.stringify([['2026-11-02', 1290, '2.02,9.01'], ['2026-11-05', 780, '8.01']]), 'parse SEC submissions ' + JSON.stringify(parse8k(sub)));
  // sector-wide: median 5-day move of 3+ peers (excluding itself) <= -5%
  const c5 = { A: [100, 100, 100, 100, 100], P1: [100, 100, 100, 100, 100], P2: [100, 100, 100, 100, 100], P3: [100, 100, 100, 100, 100], Q: [100, 100, 100, 100, 100] };
  const sic2 = { A: '36', P1: '36', P2: '36', P3: '36', Q: '28' };
  ok(Math.abs(peerMedian('A', sic2, Object.keys(c5), c5, { A: 80, P1: 90, P2: 94, P3: 99, Q: 50 }) + 0.06) < 1e-9, 'peer median -6%');
  ok(peerMedian('A', { A: '36', P1: '36', P2: '36' }, Object.keys(c5), c5, { A: 80, P1: 90, P2: 90 }) === null, 'needs 3 peers');
  // combo: strong 1.5x, weak 0.5x, sector-wide x1.5, earnings skipped
  const mem = ['S', 'M', 'W', 'X', 'E', 'P1', 'P2', 'P3'];
  const cl = { S: ser(100, 200), M: ser(100, 110), W: ser(100, 50), X: ser(100, 40), E: ser(100, 120), P1: ser(100, 100), P2: ser(100, 130), P3: ser(100, 90) };
  const px = Object.fromEntries(mem.map((s) => [s, 100])); px.P1 = px.P2 = px.P3 = 90;
  const cb = comboB({ scores: { S: -0.12, M: -0.11, W: -0.13, X: -0.15, E: -0.2 }, members: mem, closes: cl, prices: px, sic2: { X: '36', P1: '36', P2: '36', P3: '36' }, filings: { E: [['2026-11-04', 600, '2.02']] }, today: '2026-11-05', days });
  ok(cb.multLite.S === 1 && cb.multLite.W === 1 && cb.multLite.X === 1.5 && cb.multLite.M === 1 && !('E' in cb.multLite), 'lite sizes ' + JSON.stringify(cb.multLite));
  ok(cb.mult.S === 1.5 && cb.mult.W === 0.5 && cb.mult.X === 0.75 && cb.mult.M === 1 && cb.skipped.join() === 'E' && !('E' in cb.scores), 'combo sizes ' + JSON.stringify(cb.mult) + ' ' + JSON.stringify(cb.why));
  // 3:45 step: sizes 15% / 10% / 5%, ETF 1x, room cap fills one by one, money adds up
  const tot = (vs, p) => vs.cash + vs.positions.reduce((a, x) => a + x.qty * p[x.symbol], 0) + Object.entries(vs.park).reduce((a, [s, q]) => a + q * p[s], 0);
  const P = { SPY: 100, QQQ: 400, AAA: 50, BBB: 20, CCC: 10, XLE: 80 };
  let r = v33Step({ vs: undefined, today: days[0], days, prices: P, closes: {}, scores: { AAA: -0.12, BBB: -0.15, CCC: -0.11 }, etfScores: { XLE: -0.06 }, park: 'QQQ', mult: { AAA: 1.5, BBB: 0.5 } });
  const sz = Object.fromEntries(r.vs.positions.map((p) => [p.symbol, Math.round(p.qty * P[p.symbol])]));
  ok(sz.BBB === 500 && sz.AAA === 1500 && sz.CCC === 1000 && sz.XLE === 1000, 'sizes ' + JSON.stringify(sz));
  ok(r.vs.positions.map((p) => p.symbol).join() === 'BBB,AAA,CCC,XLE', 'order: biggest dip first, ETF last');
  ok(Math.abs(tot(r.vs, P) - 10000) < 1 && r.vs.park.QQQ > 0, 'rest parked, total $10k');
  const many = Object.fromEntries([...Array(9)].map((_, i) => ['S' + i, -0.1 - i / 100])), P2 = { ...P, ...Object.fromEntries(Object.keys(many).map((s) => [s, 10])) };
  r = v33Step({ vs: undefined, today: days[0], days, prices: P2, closes: {}, scores: many, park: 'QQQ', mult: Object.fromEntries(Object.keys(many).map((s) => [s, 1.5])) });
  const used = r.vs.positions.reduce((a, p) => a + p.qty * P2[p.symbol], 0);
  ok(r.vs.positions.length === 7 && used <= 10000.01 && Math.round(r.vs.positions.at(-1).qty * 10) === 1000, 'room cap: 6 x 15% + last gets the 10% left, then stop: ' + r.vs.positions.length + ' ' + used);
  // all 1x = same as v3.2 virtualStep when there is room
  const a = v33Step({ vs: undefined, today: days[0], days, prices: P, closes: {}, scores: { AAA: -0.12, BBB: -0.15 }, etfScores: { XLE: -0.06 }, park: 'QQQ' });
  const b = virtualStep({ vs: undefined, today: days[0], days, prices: P, closes: {}, scores: { AAA: -0.12, BBB: -0.15 }, etfScores: { XLE: -0.06 }, park: 'QQQ', scale: 1 });
  ok(JSON.stringify(a.vs.positions.map((p) => [p.symbol, p.qty])) === JSON.stringify(b.vs.positions.map((p) => [p.symbol, p.qty])) && Math.abs(a.vs.park.QQQ - b.vs.park.QQQ) < 1e-3, 'all 1x matches v3.2');
  // intraday with multipliers; no multipliers = unchanged v3.2
  let iv = v32Intraday({ vs: undefined, today: days[0], days, prices: P, scores: {}, park: 'QQQ' });
  iv = v32Intraday({ vs: iv.vs, today: days[1], days, prices: P, scores: { AAA: -0.12, BBB: -0.15 }, etfScores: { XLE: -0.06 }, park: 'QQQ', mult: { AAA: 1.5, BBB: 0.5 } });
  const iz = Object.fromEntries(iv.vs.positions.map((p) => [p.symbol, Math.round(p.qty * P[p.symbol])]));
  ok(iz.BBB === 500 && iz.AAA === 1500 && iz.XLE === 1000 && Math.abs(tot(iv.vs, P) - 10000) < 1, 'intraday sizes ' + JSON.stringify(iz));
  // full run with fake SEC + fake market data: earnings dip skipped, twin buys it, SEC failure = no skip (never crash)
  const D = ['2026-11-25', '2026-11-27', '2026-11-30'];
  const g = { members: ['AAA', 'BBB'], prices: P, closes: { AAA: ser(100, 120), BBB: ser(100, 90) }, scores: { AAA: -0.12, BBB: -0.15 }, etfScores: {} };
  const fakeFetch = async (url) => ({ ok: true, status: 200, json: async () => url.includes('company_tickers') ? {} : { sic: '3600', filings: { recent: { form: ['8-K'], items: [url.includes('0000000001') ? '2.02,9.01' : '8.01'], acceptanceDateTime: ['2026-11-27T12:00:00.000Z'], filingDate: ['2026-11-27'] } } } });
  const st = { history: [], checks: [] }, mod = await import('./scripts/paper-v33.mjs');
  const orig = mod.loadSecMeta;
  const out = await runV33({ st, g, today: D[2], days: D, ph: 'final', park: 'QQQ', ny: { hour: '15', minute: '45' }, dry: true, v32Intraday, virtualStep, ua: 'test test@example.com', fetchFn: fakeFetch });
  ok(out.phase === 'final' && st.history.length === 1 && st.twin.positions.length === 2, 'run: twin holds both dips');
  ok(st.lite.positions.length === 2 && st.history[0].lite_equity > 0 && Math.round(st.lite.positions.reduce((x, p) => x + p.qty * P[p.symbol], 0)) === 2000, 'run: lite twin buys both at 1x (no sector-wide dip here)');
  const st2 = { history: [], checks: [] };
  const out2 = await runV33({ st: st2, g, today: D[2], days: D, ph: 'intraday', park: 'QQQ', ny: { hour: '11', minute: '00' }, dry: true, v32Intraday, virtualStep, ua: '', fetchFn: async () => { throw new Error('offline'); } });
  ok(out2.skipped_earnings.length === 0 && st2.vs.positions.length === 2 && out2.sec.ua === false, 'no SEC access: nothing skipped, still trades');
  ok(st.cool.positions.length === st.vs.positions.length && st.history[0].cool_equity > 0, 'run: no-rebuy twin matches v3.3 when nothing is blocked');
  const { coolBlocked } = mod;
  const tv = { trades: [{ symbol: 'L1', exit_date: '2026-11-02', ret_pct: -6.1 }, { symbol: 'L2', exit_date: '2026-10-29', ret_pct: -7 }, { symbol: 'W1', exit_date: '2026-11-20', ret_pct: -4.9 }, { symbol: 'G1', exit_date: '2026-11-25', ret_pct: 5.0 }] };
  const blk = coolBlocked(tv, '2026-12-03');
  ok(blk.has('L1') && !blk.has('L2') && !blk.has('W1') && !blk.has('G1') && coolBlocked(undefined, '2026-12-03').size === 0, 'no-rebuy: -5% loss blocks 31 days; small losses and wins never block ' + [...blk]);
  const st3 = { history: [], checks: [], cool: { cash: 10000, positions: [], park: {}, trades: [{ symbol: 'AAA', kind: 'stock', exit_date: '2026-11-25', ret_pct: -8 }] } };
  await runV33({ st: st3, g, today: D[2], days: D, ph: 'final', park: 'QQQ', ny: { hour: '15', minute: '45' }, dry: true, v32Intraday, virtualStep, ua: '', fetchFn: async () => { throw new Error('offline'); } });
  ok(!st3.cool.positions.some((p) => p.symbol === 'AAA') && st3.vs.positions.some((p) => p.symbol === 'AAA') && st3.history[0].cool_blocked.includes('AAA'), 'run: no-rebuy twin skips AAA (lost 8% 5 days ago), v3.3 still buys it');
  console.log(`ok   bot 19 v3.3: momentum ranks, 8-K earnings window (after-${V33.earnCutMin / 60 | 0}:45 shift), sector-wide peers, 15/10/5% sizes, room cap, all-1x = v3.2, SEC outage safe`);
}
// ---- Dec 7 2026 data guard: Alpaca's adjusted IP history went negative on its spin-off day and the bot bought a "-167.6%" dip
{
  const { brokenHistory, gatherSignals } = await import('./scripts/paper-dip.mjs');
  const up = (n, a, b) => Array.from({ length: n }, (_, i) => a + (b - a) * i / (n - 1));
  // pure rules
  assert.equal(brokenHistory([...up(205, 30, 40)], [...up(205, 30, 40)], 36), null);
  assert.match(brokenHistory(up(205, 30, 40).map((c) => -1.31 * c), up(205, 30, 40), 31), /negative/);
  const split = up(205, 30, 40), adj = split.map((c, i) => (i >= 200 ? c * 0.8 : c));   // last 5 closes scaled: 5-day move disagrees by 20+ pts
  assert.match(brokenHistory(adj, split, 36), /5-day move/);
  assert.equal(brokenHistory(split.map((c) => c * 0.97), split, 36), null);                // a dividend-sized gap (3%) is fine
  // end to end through gatherSignals with a fake Alpaca: GOOD = real 12% dip, BADIP = IP-like negative history, SPLITOFF = adjusted
  // history disagreeing with split-only (skip), plus SPY and the ETFs. members passed in, so no Wikipedia fetch.
  const days = []; for (let d = new Date('2025-06-02T12:00:00Z'); days.length < 320; d = new Date(d.getTime() + 864e5)) if (d.getUTCDay() % 6) days.push(d.toISOString().slice(0, 10));
  const today = days.at(-1), hist = days.slice(-301, -1);
  const series = (sym, adj) => {
    if (sym === 'GOOD') return hist.map((_, i) => (i < 290 ? 60 + i * 0.1 : 100));
    if (sym === 'BADIP') return hist.map((_, i) => (adj === 'all' ? -1.31 : 1) * (40 - i * 0.03));
    if (sym === 'SPLITOFF') return hist.map((_, i) => (i < 290 ? 60 + i * 0.1 : 100) * (adj === 'all' && i >= 295 ? 1.25 : 1));
    return hist.map((_, i) => 100 + i * 0.1);
  };
  const price = { GOOD: 88, BADIP: 30, SPLITOFF: 88 };
  const reqs = [];
  const api = async (base, path) => {
    const u = new URL(base + path), q = u.searchParams, syms = (q.get('symbols') || '').split(',').filter(Boolean); reqs.push(q.get('adjustment') || u.pathname);
    if (u.pathname.endsWith('/snapshots')) return Object.fromEntries(syms.map((s) => [s, { latestTrade: { p: price[s] ?? 130 } }]));
    if (q.get('timeframe') === '30Min') return { bars: {} };
    const monthly = q.get('start') === '2016-01-01';
    return { bars: Object.fromEntries(syms.map((s) => [s, monthly ? Array.from({ length: 120 }, (_, i) => ({ t: new Date(Date.UTC(2016, i, 28)).toISOString(), c: 100 + i, v: 1e6 })) : series(s, q.get('adjustment')).map((c, i) => ({ t: hist[i] + 'T05:00:00Z', c, v: 1e6 }))])) };
  };
  const g = await gatherSignals({ api, today, days, members: ['GOOD', 'BADIP', 'SPLITOFF'] });
  assert.ok('GOOD' in g.scores, 'a real dip with matching adjusted and split-only prices is still bought: ' + JSON.stringify(g.scores));
  assert.ok(!('BADIP' in g.scores) && !('SPLITOFF' in g.scores), 'broken histories are never bought: ' + JSON.stringify(g.scores));
  assert.ok(g.closes.BADIP.every((c) => c > 0), 'a held stock with negative adjusted prices gets the clean split-only history for its sell rules');
  assert.deepEqual(g.data_guard.broken.map((b) => b.symbol).sort(), ['BADIP', 'SPLITOFF'], JSON.stringify(g.data_guard));
  const g2 = await gatherSignals({ api: async (b, p) => { if (p.includes('adjustment=split')) throw new Error('down'); return api(b, p); }, today, days, members: ['GOOD', 'BADIP'] });
  assert.ok(!('BADIP' in g2.scores) && 'GOOD' in g2.scores && g2.data_guard.error, 'split-only feed down: negative histories still skipped, normal dips unchanged');
  console.log('ok   data guard: negative or mismatched adjusted prices are never bought, sells get clean prices, feed outage keeps normal dips (Dec 7 IP bug)');
}
