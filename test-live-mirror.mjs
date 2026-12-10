// Tests for bot 22 "Live mirror" (scripts/live-mirror.mjs + scripts/paper-rh.mjs). Offline: fixed prices, no broker, no network.
// The end-to-end part runs the LIVE bot's own code (live/live-dip.mjs cmdIntraday / cmdTrade) against the paper account.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, writeFileSync, readFileSync, existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const mode = process.argv[2];
const PX = { IEF: 91.26, TSCO: 35.09, FISV: 51.58, OKTA: 199.16, AAA: 50, SPY: 600 };
// `node live-dip.mjs status` from the VM on Dec 9 2026 (holdings, positions, peak)
const STATUS = { mode: 'live', positions: [{ symbol: 'TSCO', entry_date: '2026-12-03', qty: 10.635438, dollars: 397.34, why: 'dip -10.1% (intraday)', entry_px: 37.38, bought_intraday: true }, { symbol: 'FISV', entry_date: '2026-12-03', qty: 7.284808, dollars: 396.33, why: 'dip -11.5% (intraday)', entry_px: 54.435, bought_intraday: true }],
  peak_equity: 4100.8488380710005, last_verify: { today: '2026-12-09', filled: 1, equity: 4080.0351783180004, snap: { IEF: [35.639433, 91.26], TSCO: [10.635438, 35.09], FISV: [7.284808, 51.58] }, traded: { buy: 20.6199697949, sell: 0 } } };

if (!mode) {
  const { handle, accrue } = await import('./scripts/paper-rh.mjs');
  const { seedFrom, configText, safetyCheck, ACCOUNT, TOOLS } = await import('./scripts/live-mirror.mjs');
  process.env.PAPER_RH_PRICES = JSON.stringify(PX);
  let n = 0; const ok = async (name, f) => { await f(); n++; console.log('ok  ', name); };
  const acct = () => ({ account: ACCOUNT, cash: 1000, positions: { IEF: { qty: 10, avg: 90 } }, orders: [], accrued_through: '2026-12-09' });
  const now = new Date('2026-12-10T17:00:00Z');   // 12:00 pm ET
  await ok('dollar buy fills at the latest price; cash and average cost update', async () => {
    const st = acct(), r = await handle(st, 'place_equity_order', { account_number: ACCOUNT, symbol: 'AAA', side: 'buy', type: 'market', dollar_amount: '100.00', ref_id: 'r1' }, { now });
    assert.ok(!r.error, r.error); assert.equal(st.positions.AAA.qty, 2); assert.equal(st.cash, 900); assert.equal(st.orders[0].state, 'filled'); assert.equal(st.orders[0].average_price, '50.0000');
  });
  await ok('same ref_id twice = one order (like Robinhood)', async () => {
    const st = acct(), o = { account_number: ACCOUNT, symbol: 'AAA', side: 'buy', type: 'market', dollar_amount: '100.00', ref_id: 'r1' };
    await handle(st, 'place_equity_order', o, { now }); await handle(st, 'place_equity_order', o, { now }); assert.equal(st.orders.length, 1); assert.equal(st.cash, 900);
  });
  await ok('share sell; selling more than held, buying past the cash, other accounts and limit orders are refused', async () => {
    const st = acct();
    assert.ok(!(await handle(st, 'place_equity_order', { account_number: ACCOUNT, symbol: 'IEF', side: 'sell', type: 'market', quantity: '4' }, { now })).error);
    assert.ok(Math.abs(st.positions.IEF.qty - 6) < 1e-9 && Math.abs(st.cash - (1000 + 4 * 91.26)) < 1e-9);
    assert.match((await handle(st, 'place_equity_order', { account_number: ACCOUNT, symbol: 'IEF', side: 'sell', type: 'market', quantity: '7' }, { now })).error, /cannot sell/);
    assert.match((await handle(st, 'place_equity_order', { account_number: ACCOUNT, symbol: 'SPY', side: 'buy', type: 'market', quantity: '3' }, { now })).error, /insufficient/);
    assert.match((await handle(st, 'place_equity_order', { account_number: '5RH000111', symbol: 'AAA', side: 'buy', type: 'market', quantity: '1' }, { now })).error, /unknown account/);
    assert.match((await handle(st, 'place_equity_order', { account_number: ACCOUNT, symbol: 'AAA', side: 'buy', type: 'limit', quantity: '1' }, { now })).error, /market orders only/);
  });
  await ok('portfolio = cash + holdings at the latest prices; positions and orders read back in the live bot\'s format', async () => {
    const { readMoney, readPositions, readOrders, readAvgPrices } = await import('./live/orders.mjs');
    const st = { ...acct(), accrued_through: '2026-12-10' }; await handle(st, 'place_equity_order', { account_number: ACCOUNT, symbol: 'AAA', side: 'buy', type: 'market', dollar_amount: '100.00' }, { now });
    const m = readMoney((await handle(st, 'get_portfolio', { account_number: ACCOUNT }, { now })).data);
    assert.equal(m.equity, +(900 + 10 * 91.26 + 100).toFixed(2)); assert.equal(m.buying_power, 900);
    assert.deepEqual(readPositions((await handle(st, 'get_equity_positions', {}, { now })).data), { IEF: 10, AAA: 2 });
    assert.equal(readAvgPrices((await handle(st, 'get_equity_positions', {}, { now })).data).AAA, 50);
    const o = readOrders((await handle(st, 'get_equity_orders', {}, { now })).data); assert.equal(o[0].symbol, 'AAA'); assert.equal(o[0].side, 'buy'); assert.equal(o[0].avg_price, 50); assert.equal(o[0].filled_qty, 2);
  });
  await ok('cash interest (4%/yr) and dividends are credited once per day, never twice', async () => {
    const st = acct(), divs = async () => [{ symbol: 'IEF', ex_date: '2026-12-10', rate: 0.25 }];
    delete process.env.PAPER_RH_PRICES;
    await accrue(st, { today: '2026-12-10', fetchDivs: divs }); const c1 = st.cash;
    assert.ok(Math.abs(c1 - (1000 * (1.04 ** (1 / 365)) + 2.5)) < 1e-6, String(c1));
    await accrue(st, { today: '2026-12-10', fetchDivs: divs }); assert.equal(st.cash, c1);
    process.env.PAPER_RH_PRICES = JSON.stringify(PX);
  });
  await ok('seed from the VM status: same holdings, same positions, same peak; cash = account - holdings', async () => {
    const { account, state } = seedFrom(STATUS);
    assert.deepEqual(Object.keys(account.positions).sort(), ['FISV', 'IEF', 'TSCO']);
    assert.ok(Math.abs(account.cash - (4080.0351783180004 - (35.639433 * 91.26 + 10.635438 * 35.09 + 7.284808 * 51.58))) < 1e-5, String(account.cash));
    assert.ok(account.cash > 70 && account.cash < 90); assert.equal(account.positions.TSCO.avg, 37.38);
    assert.deepEqual(state.positions.map((p) => p.symbol), ['TSCO', 'FISV']); assert.equal(state.peak_equity, 4100.8488380710005); assert.equal(state.verify[0].equity, 4080.0351783180004);
    assert.throws(() => seedFrom({ positions: [] }), /last_verify/);
  });
  await ok('config: fixed safety settings always written, only decision settings copied from the VM', async () => {
    const t = configText({ EQUITY_CAP: '5000', NTFY_TOPIC: 'secret', MAX_ORDER_USD: '900' });
    assert.match(t, /^EXECUTOR=claude$/m); assert.match(t, new RegExp(`^RH_ACCOUNT=${ACCOUNT}$`, 'm')); assert.match(t, /^LIVE_STRATEGY=v32$/m); assert.match(t, /^EQUITY_CAP=5000$/m); assert.match(t, /^MAX_ORDER_USD=900$/m);
    assert.ok(!/NTFY_TOPIC/.test(t), 'alert topic never copied');
    const h = mkdtempSync(join(tmpdir(), 'mirror-')); assert.ok(safetyCheck(h).some((x) => /not seeded/.test(x)));
    writeFileSync(join(h, 'rh.json'), JSON.stringify({ account: ACCOUNT })); writeFileSync(join(h, 'config.env'), t); assert.deepEqual(safetyCheck(h), []);
    writeFileSync(join(h, 'config.env'), t.replace('EXECUTOR=claude', 'EXECUTOR=direct')); assert.ok(safetyCheck(h).some((x) => /EXECUTOR/.test(x)), 'refuses the real broker');
    writeFileSync(join(h, 'config.env'), t + 'NTFY_TOPIC=x\n'); assert.ok(safetyCheck(h).some((x) => /NTFY_TOPIC/.test(x)));
    assert.ok(TOOLS.some((x) => x.name === 'place_equity_order'));
  });
  await ok('the wrapper does nothing until the account is seeded', async () => {
    const h = mkdtempSync(join(tmpdir(), 'mirror-'));
    const r = spawnSync(process.execPath, ['scripts/live-mirror.mjs', 'auto'], { env: { ...process.env, MIRROR_HOME: h }, encoding: 'utf8' });
    assert.equal(r.status, 0, r.stderr); assert.match(r.stdout, /not seeded/);
  });
  const r = spawnSync(process.execPath, [new URL(import.meta.url).pathname, 'e2e'], { encoding: 'utf8' });
  process.stdout.write(r.stdout); if (r.status !== 0) { console.error(r.stderr.slice(-4000)); process.exit(1); }
  console.log(`${n} unit tests passed + the live bot's own code run end to end on the paper account`);
} else if (mode === 'realdata') {
  // network check on GitHub (real Alpaca prices, dividends, earnings data): preview runs place nothing and save nothing
  const { prices, accrue } = await import('./scripts/paper-rh.mjs');
  const px = await prices(['SPY', 'IEF', 'TSCO']); assert.ok(px.SPY > 100 && px.IEF > 50, 'real prices: ' + JSON.stringify(px)); console.log('ok   real prices', JSON.stringify(px));
  const st = { cash: 0, positions: { IEF: { qty: 10, avg: 90 } }, accrued_through: new Date(Date.now() - 45 * 864e5).toISOString().slice(0, 10) };
  await accrue(st, { today: new Date().toISOString().slice(0, 10) });
  console.log('ok   IEF dividends in the last 45 days:', JSON.stringify(st.dividends || []), 'errors:', JSON.stringify(st.errors || []));
  const home = mkdtempSync(join(tmpdir(), 'mirror-')), f = join(home, 'status.json'); writeFileSync(f, JSON.stringify(STATUS));
  const env = { ...process.env, MIRROR_HOME: join(home, 'm') };
  for (const c of [['seed', f], ['preview-intraday'], ['preview'], ['status']]) {
    const r = spawnSync(process.execPath, ['scripts/live-mirror.mjs', ...c], { env, encoding: 'utf8', timeout: 10 * 60e3 });
    console.log(`----- ${c[0]} (exit ${r.status})\n` + (r.stdout + r.stderr).slice(-3500));
    assert.equal(r.status, 0, c[0] + ' failed');
  }
  assert.ok(!existsSync(join(home, 'm', 'HALT')), 'no halt'); console.log('ok   real-data preview runs of the live code on the paper account');
  process.exit(0);
} else if (mode === 'e2e') {
  // the live bot's program, unchanged, against the paper account seeded from the real VM status
  const { seedFrom, configText, TOOLS } = await import('./scripts/live-mirror.mjs');
  const home = mkdtempSync(join(tmpdir(), 'mirror-'));
  const { account, state } = seedFrom(STATUS);
  writeFileSync(join(home, 'rh.json'), JSON.stringify(account)); writeFileSync(join(home, 'dip-state.json'), JSON.stringify(state));
  writeFileSync(join(home, 'config.env'), configText({ EARNINGS_FILTER: '0' })); writeFileSync(join(home, 'tools.json'), JSON.stringify(TOOLS));
  Object.assign(process.env, { SENTINEL_HOME: home, CLAUDE_BIN: new URL('./scripts/paper-rh.mjs', import.meta.url).pathname, PAPER_RH_STATE: join(home, 'rh.json'), PAPER_RH_PRICES: JSON.stringify(PX), LOSS_SALES_FILE: join(home, 'loss.json'), NTFY_TOPIC: '' });
  const { cmdIntraday, cmdTrade } = await import('./live/live-dip.mjs');
  const today = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York' }).format(new Date());
  const days = ['2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04', '2026-12-07', '2026-12-08', '2026-12-09', today].filter((d, i, a) => a.indexOf(d) === i);
  const ief = Array(120).fill(90);
  // OKTA is a -10.02% dip; SPY under its 100-day average (park null) and IEF above its own -> parking stays in IEF
  const gather = async () => ({ members: ['TSCO', 'FISV', 'OKTA', 'AAA'], etfs: ['SPY', 'QQQ', 'BIL'], prices: { ...PX }, closes: { TSCO: [36, 36, 36, 36, 36], FISV: [53, 53, 53, 53, 53], IEF: ief }, scores: { OKTA: -0.1002 }, etfScores: {}, park: null, volInfo: {} });
  await cmdIntraday({ gather, getDays: async () => days, nowMin: 12 * 60 + 55 });
  let st = JSON.parse(readFileSync(join(home, 'dip-state.json'), 'utf8')), acc = JSON.parse(readFileSync(join(home, 'rh.json'), 'utf8')), r1 = st.intraday.at(-1);
  assert.ok(!r1.error, 'intraday error: ' + r1.error); assert.ok(!existsSync(join(home, 'HALT')), 'must not halt');
  const sd = r1.placed.map((p) => p.side + ' ' + p.symbol);
  assert.ok(sd.includes('buy OKTA'), 'OKTA dip bought by the live code: ' + sd); assert.ok(sd.includes('sell IEF'), 'funded by selling parked IEF: ' + sd);
  const okta = acc.positions.OKTA; assert.ok(okta && Math.abs(okta.qty * PX.OKTA - 0.10 * 4080.04) < 1.5, 'OKTA = 10% of the account: $' + (okta?.qty * PX.OKTA).toFixed(2));
  assert.ok(st.positions.some((p) => p.symbol === 'OKTA' && p.entry_date === today && p.entry_px === PX.OKTA), 'position recorded by the live code');
  const n1 = acc.orders.length;
  await cmdIntraday({ gather, getDays: async () => days, nowMin: 13 * 60 + 10 });
  acc = JSON.parse(readFileSync(join(home, 'rh.json'), 'utf8')); assert.equal(acc.orders.length, n1, 'next check places nothing new');
  await cmdTrade({ force: true, gather, getDays: async () => days });
  st = JSON.parse(readFileSync(join(home, 'dip-state.json'), 'utf8')); acc = JSON.parse(readFileSync(join(home, 'rh.json'), 'utf8'));
  const h = st.history.at(-1); assert.ok(!h.error, 'trade step error: ' + h.error); assert.ok(!existsSync(join(home, 'HALT')));
  const fs = (h.placed || []).map((p) => p.side + ' ' + p.symbol);
  if (days.indexOf(today) - days.indexOf('2026-12-03') >= 5) assert.ok(fs.includes('sell TSCO') && fs.includes('sell FISV'), 'day-5 positions sold by the 3:47 step: ' + fs);
  assert.ok(!fs.includes('sell OKTA'), 'same-day buy kept: ' + fs);
  const eq = acc.cash + Object.entries(acc.positions).reduce((a, [s, p]) => a + p.qty * PX[s], 0);
  assert.ok(Math.abs(eq - 4080.04) < 0.5, 'no money created or lost at fixed prices: ' + eq.toFixed(2));
  console.log('ok   live code on the paper account:', sd.join(', '), '| 2nd check: nothing | 3:47 step:', fs.join(', ') || 'no orders', `| account $${eq.toFixed(2)}`);
  process.exit(0);
}
