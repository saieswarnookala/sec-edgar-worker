// Tests for the live Robinhood runner. Uses a local fake Robinhood MCP server; never touches a real account.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, writeFileSync, readFileSync, existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createServer } from 'node:http';
import { buildOrderArgs, planToOrders, checkLimits, fitBuys, readPositions, readOrders, readMoney, formatTradeAlert } from './orders.mjs';

const mode = process.argv[2];
if (!mode) {
  let n = 0; const ok = (name, f) => { f(); n++; console.log('ok  ', name); };
  const schema = { inputSchema: { type: 'object', properties: { account_number: { type: 'string' }, symbol: { type: 'string' }, side: { enum: ['BUY', 'SELL'] }, type: { enum: ['MARKET', 'LIMIT'] }, quantity: { type: 'number' }, dollar_amount: { type: 'number' } }, required: ['account_number', 'symbol', 'side', 'type'] } };
  ok('maps a dollar order onto the schema (enum case respected)', () => assert.deepEqual(buildOrderArgs(schema, { symbol: 'AAPL', side: 'buy', dollars: 99.999 }, 'A1').args, { account_number: 'A1', symbol: 'AAPL', side: 'BUY', type: 'MARKET', dollar_amount: 99.99 }));
  ok('maps a share sell', () => assert.equal(buildOrderArgs(schema, { symbol: 'AAPL', side: 'sell', shares: 0.1234567 }, 'A1').args.quantity, 0.123456));
  ok('fails closed when the schema has no dollar field', () => { const s2 = JSON.parse(JSON.stringify(schema)); delete s2.inputSchema.properties.dollar_amount; assert.equal(buildOrderArgs(s2, { symbol: 'X', side: 'buy', dollars: 5 }, 'A1').ok, false); });
  ok('fails closed on an unknown required field', () => { const s2 = JSON.parse(JSON.stringify(schema)); s2.inputSchema.properties.ref = { type: 'string' }; s2.inputSchema.required.push('ref'); assert.match(buildOrderArgs(s2, { symbol: 'X', side: 'buy', dollars: 5 }, 'A1').error, /ref/); });
  ok('sells come before buys', () => {
    const o = planToOrders({ sells: [{ symbol: 'A', qty: 1, reason: 'x' }], buys: [{ symbol: 'B', qty: 0.5, dip_pct: -12 }], parkTrades: [{ symbol: 'SPY', qty: 0.1, side: 'sell', reason: 'r' }, { symbol: 'QQQ', qty: 0.2, side: 'buy', reason: 'p' }] }, { B: 200, QQQ: 500 });
    assert.deepEqual(o.map((x) => x.side + x.symbol), ['sellSPY', 'sellA', 'buyB', 'buyQQQ']); assert.equal(o[2].dollars, 100);
  });
  ok('non-fractional stock falls back to whole shares', () => { const o = planToOrders({ sells: [], buys: [{ symbol: 'B', qty: 2.5, dip_pct: -12 }], parkTrades: [] }, { B: 40 }, () => false); assert.equal(o[0].shares, 2); });
  ok('limits: blocks oversized, unknown symbol, over-selling, duplicates', () => {
    const p = checkLimits([{ symbol: 'AAA', side: 'buy', dollars: 500 }, { symbol: 'ZZZ', side: 'buy', dollars: 10 }, { symbol: 'BBB', side: 'sell', shares: 2 }, { symbol: 'ZZZ', side: 'buy', dollars: 10 }], { equity: 1000, held: { BBB: 1 }, prices: { AAA: 10, BBB: 10, ZZZ: 1 }, allowed: new Set(['AAA', 'BBB']), maxOrderUsd: 200 });
    assert.ok(p.some((x) => /too big/.test(x)) && p.some((x) => /universe/.test(x)) && p.some((x) => /more BBB/.test(x)) && p.some((x) => /duplicate/.test(x)));
  });
  ok('limits: a parking buy may be most of the account, a dip buy may not', () => {
    const base = { equity: 1000, held: {}, prices: { IEF: 100, AAA: 10 }, allowed: new Set(['IEF', 'AAA']), maxOrderUsd: 200 };
    assert.deepEqual(checkLimits([{ symbol: 'IEF', side: 'buy', dollars: 700, why: 'parking' }], base), []);
    assert.ok(checkLimits([{ symbol: 'AAA', side: 'buy', dollars: 300, why: 'dip -12%' }], base).some((x) => /too big/.test(x)));
    assert.ok(checkLimits([{ symbol: 'IEF', side: 'buy', dollars: 1200, why: 'parking' }], base).some((x) => /too big|exceed/.test(x)));
  });
  ok('limits: clean plan passes', () => assert.deepEqual(checkLimits([{ symbol: 'AAA', side: 'buy', dollars: 100 }], { equity: 1000, held: {}, prices: { AAA: 10 }, allowed: new Set(['AAA']), maxOrderUsd: 200 }), []));
  ok('Robinhood format: string amounts, gfd, regular hours, stable ref_id', () => {
    const rs = { inputSchema: { type: 'object', properties: { account_number: { type: 'string' }, symbol: { type: 'string' }, side: { type: 'string' }, type: { type: 'string' }, quantity: { type: 'string' }, dollar_amount: { type: 'string' }, time_in_force: { type: 'string' }, market_hours: { type: 'string' }, ref_id: { type: 'string' } }, required: ['account_number', 'symbol', 'side', 'type'] } };
    const a = buildOrderArgs(rs, { symbol: 'SPY', side: 'buy', dollars: 99.996, refKey: 'k1' }, 'A1').args, b = buildOrderArgs(rs, { symbol: 'SPY', side: 'buy', dollars: 50, refKey: 'k1' }, 'A1').args;
    assert.equal(a.dollar_amount, '99.99'); assert.equal(a.time_in_force, 'gfd'); assert.equal(a.market_hours, 'regular_hours'); assert.equal(a.type, 'market');
    assert.match(a.ref_id, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/); assert.equal(a.ref_id, b.ref_id);
    assert.equal(buildOrderArgs(rs, { symbol: 'SPY', side: 'sell', shares: 0.1234567 }, 'A1').args.quantity, '0.123456');
  });
  ok('buys shrink to buying power', () => { const o = fitBuys([{ symbol: 'A', side: 'buy', dollars: 100 }, { symbol: 'B', side: 'buy', dollars: 100 }], 100, {}); assert.ok(o.every((x) => x.dollars <= 50)); });
  ok('reads positions/orders/money from nested replies', () => {
    assert.deepEqual(readPositions({ results: [{ symbol: 'aapl', quantity: '0.5' }, { instrument: { symbol: 'SPY' }, quantity: 2 }] }), { AAPL: 0.5, SPY: 2 });
    assert.equal(readOrders({ orders: [{ id: 'o1', symbol: 'A', side: 'BUY', state: 'filled', average_price: '10.5' }] })[0].avg_price, 10.5);
    assert.deepEqual(readMoney({ portfolio: { total_value: '1000.5', buying_power: { amount: '200' } } }), { equity: 1000.5, buying_power: 200 });
  });
  ok('alert: quiet day and a failed order read clearly', () => {
    const q = formatTradeAlert({ mode: 'live', today: 'D', time: '15:48', signals: [], keep: [{ symbol: 'K' }], orders: [], placed: [], failed: [], skipped: [], park: 'SPY', account: 1000, buyingPower: 5, slots: 10 });
    assert.match(q.title, /no trades today/); assert.match(q.body, /none today, so no new buys/); assert.match(q.body, /Dip stocks (held now|it would hold): 1 of/);
    const f = formatTradeAlert({ mode: 'live', today: 'D', time: '15:48', signals: [['X', -0.12], ['Y', -0.11]], keep: [], orders: [{ symbol: 'X', side: 'buy', dollars: 100, why: 'dip -12%' }], placed: [], failed: [{ symbol: 'X', side: 'buy', dollars: 100, error: 'too close to the close, skipped' }], skipped: [], park: null, account: 1000, buyingPower: 900, slots: 1 });
    assert.match(f.title, /1 order NOT placed/); assert.match(f.body, /NOT PLACED: too close/); assert.match(f.body, /Y -11.0% -> skip: all 1 slots used/);
    const z = formatTradeAlert({ mode: 'dry', today: '2026-11-17', time: '15:52', signals: [['MRNA', -0.15], ['GPN', -0.13]], spy5: -0.012, moves: { MRNA: -0.162, GPN: -0.142 }, keep: [], orders: [], placed: [], failed: [], skipped: [], park: null, account: 10, buyingPower: 10, slots: 10 });
    assert.match(z.body, /1\) STOCKS PICKED \(S&P 500, down 10%\+ in 5 days, still above 200-day trend\)/); assert.match(z.body, /MRNA -16.2% \(SPY -1.2%\) -> BUY|MRNA -16.2% \(SPY -1.2%\) -> skip/); assert.match(z.body, /Dip stocks it would hold: 0 of 10 slots/); assert.match(z.body, /none: nothing to sell, no dip could be bought \(see 1\), idle money already in cash/); assert.match(z.body, /Idle money: kept in cash \(SPY is below its 100-day average/); assert.match(z.body, /Account: \$10.00 total, \$10.00 free to buy with/);
    const z2 = formatTradeAlert({ mode: 'dry', today: '2026-11-17', time: '16:26', signals: [['MRNA', -0.15]], spy5: -0.022, moves: { MRNA: -0.175 }, planBuys: ['MRNA'], frac: { MRNA: false }, prices: { MRNA: 23.1 }, keep: [], orders: [], placed: [], failed: [], skipped: [], park: null, account: 10, buyingPower: 10, slots: 10 });
    assert.match(z2.body, /MRNA -17.5% \(SPY -2.2%\) -> skip: Robinhood says no fractional shares for MRNA, and the \$1.00 slot can't buy 1 whole share \(\$23.10\)/);
    assert.equal(f.priority, 4);
  });
  process.env.SENTINEL_HOME = mkdtempSync(join(tmpdir(), 'live-'));
  const { readFractional } = await import('./live-dip.mjs');
  ok('Robinhood fractional answer: yes / no / unclear', () => {
    assert.equal(readFractional({ fractional_tradability: 'tradable' }), true); assert.equal(readFractional({ is_fractional_tradable: false }), false);
    assert.equal(readFractional({ symbol: 'MRNA', tradable: true }), undefined); assert.equal(readFractional([{ fractional_tradability: 'untradable' }]), false);
    // Robinhood's real reply for MRNA on Nov 17 2026: regular-hours fractional OK, extended-hours not -> fractional
    const real = { data: { results: [{ symbol: 'MRNA', tradeable: true, fractional_tradability: 'tradable', extended_hours_fractional_tradability: false, all_day_tradability: 'tradable' }] }, guide: 'Fractional and dollar-based orders place only in regular_hours' };
    assert.equal(readFractional(real), true); assert.equal(readFractional(JSON.stringify(real)), true);
  });
  const { tradeWindow } = await import('./live-dip.mjs');
  const { parseConfig } = await import('./live-dip.mjs');
  ok('config: inline comments stripped, quotes kept, blanks empty', () => {
    const c = parseConfig('LIVE_MODE=live                 # dry = plan\nMAX_DRAWDOWN=0.35   # stop\nRH_ACCOUNT=   # number\nNTFY_TOPIC="a#b"\n# X=1\nBAD line');
    assert.deepEqual(c, { LIVE_MODE: 'live', MAX_DRAWDOWN: '0.35', RH_ACCOUNT: '', NTFY_TOPIC: 'a#b' });
  });
  const { exitOrders } = await import('./live-dip.mjs');
  ok('exit SYM: sells an older position once, never one bought today, never twice', () => {
    const st = { exit_now: ['IP', 'NEW', 'GONE'], positions: [{ symbol: 'IP', entry_date: '2026-12-07' }, { symbol: 'NEW', entry_date: '2026-12-08' }, { symbol: 'KEEP', entry_date: '2026-12-01' }] };
    assert.deepEqual(exitOrders(st, '2026-12-07', { IP: 0.3, NEW: 1, KEEP: 1 }), [], 'day of purchase: nothing (no same-day round trip)');
    assert.deepEqual(exitOrders(st, '2026-12-08', { IP: 0.3, NEW: 1, KEEP: 1 }), [{ symbol: 'IP', side: 'sell', shares: 0.3, why: 'exit by hand' }]);
    assert.deepEqual(exitOrders(st, '2026-12-08', { IP: 0.3 }, [{ symbol: 'IP', side: 'sell' }]), [], 'already being sold by the rules: no second order');
    assert.deepEqual(exitOrders(st, '2026-12-08', { NEW: 1 }), [], 'not held at Robinhood: nothing');
    const st2 = { ...st, exit_same_day: { IP: '2026-12-07' } };
    assert.deepEqual(exitOrders(st2, '2026-12-07', { IP: 0.3, NEW: 1 }).map((o) => o.symbol), ['IP'], '`exit IP now`: same-day sale allowed that day');
    assert.deepEqual(exitOrders({ ...st, exit_same_day: { IP: '2026-12-04' } }, '2026-12-07', { IP: 0.3 }), [], 'an old same-day permission does not carry over');
  });
  {
    const home = mkdtempSync(join(tmpdir(), 'live-')), env = { ...process.env, SENTINEL_HOME: home, LIVE_MODE: 'live', NTFY_TOPIC: '' };
    writeFileSync(join(home, 'dip-state.json'), JSON.stringify({ positions: [{ symbol: 'IP', entry_date: '2026-12-07' }], history: [] }));
    const cli = (...a) => spawnSync(process.execPath, [new URL('./live-dip.mjs', import.meta.url).pathname, 'exit', ...a], { encoding: 'utf8', env });
    const st = () => JSON.parse(readFileSync(join(home, 'dip-state.json'), 'utf8'));
    ok('exit command: marks, refuses unknown symbols, cancels; places nothing itself', () => {
      let r = cli('ip'); assert.equal(r.status, 0, r.stderr); assert.match(r.stdout, /IP: will be sold/); assert.deepEqual(st().exit_now, ['IP']);
      r = cli('ZZZ'); assert.equal(r.status, 1); assert.match(r.stdout, /not one of the bot's dip positions/); assert.deepEqual(st().exit_now, ['IP']);
      r = cli('IP', 'cancel'); assert.equal(r.status, 0); assert.deepEqual(st().exit_now, []);
      const tday = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York' }).format(new Date());
      writeFileSync(join(home, 'dip-state.json'), JSON.stringify({ positions: [{ symbol: 'IP', entry_date: tday }], history: [] }));
      r = cli('IP', 'now'); assert.equal(r.status, 0); assert.match(r.stdout, /TODAY/); assert.deepEqual(st().exit_now, ['IP']); assert.equal(st().exit_same_day.IP, tday);
      r = cli('IP', 'cancel'); assert.deepEqual(st().exit_now, []); assert.equal(st().exit_same_day.IP, undefined);
      assert.ok(!existsSync(join(home, 'HALT')));
    });
  }
  ok('trade window follows the real close (normal and half days)', () => {
    assert.deepEqual(tradeWindow(960), { start: 947, end: 958, cutoff: 958.75 });   // 3:47-3:58, last order 3:58:45
    assert.deepEqual(tradeWindow(780), { start: 767, end: 778, cutoff: 778.75 });   // half day: 12:47-12:58
  });
  for (const m of ['dry', 'live', 'livev3', 'preview', 'v32intra', 'v32preview', 'auth', 'claude', 'claudebad']) { const r = spawnSync(process.execPath, [new URL(import.meta.url).pathname, m], { encoding: 'utf8' }); process.stdout.write(r.stdout); if (r.status !== 0) { console.error(r.stderr); process.exit(1); } }
  console.log(`${n} unit tests passed + dry and live runs against a fake Robinhood`);
} else if (mode === 'claude' || mode === 'claudebad') {
  // Claude Code fallback: every call goes through (fake) `claude -p`; we check each call it makes.
  const home = mkdtempSync(join(tmpdir(), 'live-'));
  const tools = JSON.parse(JSON.stringify([{ name: 'get_portfolio', inputSchema: { type: 'object', properties: { account_number: { type: 'string' } } } }, { name: 'get_equity_positions', inputSchema: { type: 'object', properties: { account_number: { type: 'string' } } } }, { name: 'get_equity_orders', inputSchema: { type: 'object', properties: { account_number: { type: 'string' } } } }, { name: 'get_equity_tradability', inputSchema: { type: 'object', properties: { symbol: { type: 'string' } } } }, { name: 'place_equity_order', inputSchema: { type: 'object', properties: { account_number: { type: 'string' }, symbol: { type: 'string' }, side: { enum: ['buy', 'sell'] }, type: { enum: ['market', 'limit'] }, quantity: { type: 'string' }, dollar_amount: { type: 'string' }, time_in_force: { type: 'string' }, market_hours: { type: 'string' }, ref_id: { type: 'string' } }, required: ['account_number', 'symbol', 'side', 'type'] } }]));
  writeFileSync(join(home, 'tools.json'), JSON.stringify(tools));
  writeFileSync(join(home, 'dip-state.json'), JSON.stringify({ positions: [{ symbol: 'AAA', entry_date: '2026-10-01', qty: 0.25 }], history: [] }));
  const fake = join(home, 'fake.json');
  Object.assign(process.env, { SENTINEL_HOME: home, EXECUTOR: 'claude', CLAUDE_BIN: new URL('./test-fixtures/fake-claude.mjs', import.meta.url).pathname, FAKE_CLAUDE_STATE: fake, FAKE_CLAUDE_MISBEHAVE: mode === 'claudebad' ? '1' : '0', LIVE_MODE: 'live', RH_ACCOUNT: '5RH000111', NTFY_TOPIC: '' });
  const { cmdTrade } = await import('./live-dip.mjs');
  const today = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York' }).format(new Date());
  const days = ['2026-10-01', '2026-10-02', '2026-10-05', '2026-10-06', '2026-10-07', '2026-10-08', today];
  const gather = async () => ({ members: ['AAA', 'CCC', 'NOFR'], etfs: ['SPY', 'QQQ', 'BIL'], prices: { AAA: 40, CCC: 250, NOFR: 20, SPY: 600, QQQ: 500 }, closes: { AAA: [40, 40, 40, 40, 40] }, scores: { CCC: -0.15, NOFR: -0.12 }, park: 'SPY', volInfo: {} });
  await cmdTrade({ force: true, gather, getDays: async () => days });
  const h = JSON.parse(readFileSync(join(home, 'dip-state.json'), 'utf8')).history.at(-1), placed = JSON.parse(readFileSync(fake, 'utf8')).placed;
  if (mode === 'claude') {
    assert.ok(!h.error, 'run error: ' + h.error); assert.equal(placed.length, 4); assert.equal(h.placed.length, 4);
    console.log('ok   Claude Code mode placed', placed.map((a) => `${a.side} ${a.symbol}`).join(', '), '(each call checked)');
  } else {
    assert.ok(existsSync(join(home, 'HALT')), 'changed order amount must halt the bot'); assert.match(h.error, /changed the arguments/);
    assert.ok(!placed.some((p, i) => i > 0 && p.side === 'buy' && placed.indexOf(p) > placed.findIndex((x) => +x.dollar_amount > 500)), 'no further orders after the bad one');
    console.log('ok   Claude Code changing an order amount is caught: bot halted, no more orders');
  }
  process.exit(0);
} else if (mode === 'auth') {
  // expired / missing login: fail closed, place nothing, never open a browser
  const home = mkdtempSync(join(tmpdir(), 'live-'));
  writeFileSync(join(home, 'dip-state.json'), JSON.stringify({ positions: [], history: [] }));
  Object.assign(process.env, { SENTINEL_HOME: home, RH_MCP_URL: 'http://localhost:9/mcp', LIVE_MODE: 'live', RH_ACCOUNT: '5RH000111', NTFY_TOPIC: '' });
  const { cmdTrade } = await import('./live-dip.mjs');
  const today = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York' }).format(new Date());
  await cmdTrade({ force: true, gather: async () => { throw new Error('should not get here'); }, getDays: async () => [today] });
  const h = JSON.parse(readFileSync(join(home, 'dip-state.json'), 'utf8')).history.at(-1);
  assert.match(h.error, /Not signed in/); assert.ok(!h.placed);
  console.log('ok   missing/expired login: no trades, alert sent');
  process.exit(0);
} else {
  // ---- fake Robinhood MCP server ----
  const { McpServer } = await import('@modelcontextprotocol/sdk/server/mcp.js');
  const { StreamableHTTPServerTransport } = await import('@modelcontextprotocol/sdk/server/streamableHttp.js');
  const { z } = await import('zod');
  const placed = [], V32 = mode.startsWith('v32');
  // v3.2 fake account: holdings follow the orders placed (market orders fill at the test prices)
  const PX = { AAA: 40, BBB: 11, CCC: 250, NOFR: 20, SPY: 600, EWZ: 30 };
  const v32Held = () => {
    const q = { AAA: 0.25, SPY: 1.4, BBB: 5 }, avg = { AAA: 30, SPY: 550, BBB: 10 };
    for (const a of placed) q[a.symbol] = (q[a.symbol] || 0) + (a.side === 'buy' ? 1 : -1) * (a.quantity ? +a.quantity : +a.dollar_amount / PX[a.symbol]);
    return Object.entries(q).filter(([, v]) => v > 1e-9).map(([symbol, v]) => ({ symbol, quantity: String(+v.toFixed(6)), average_buy_price: String(avg[symbol] ?? PX[symbol]) }));
  };
  const today = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York' }).format(new Date());
  const mk = () => {
    const s = new McpServer({ name: 'fake-rh', version: '1' });
    const j = (o) => ({ content: [{ type: 'text', text: JSON.stringify(o) }] });
    s.tool('get_accounts', {}, async () => j({ accounts: [{ account_number: '5RH000111', agentic_allowed: true }] }));
    s.tool('get_portfolio', { account_number: z.string() }, async () => j({ total_value: '1000.00', buying_power: placed.some((p) => p.side === 'sell') ? '230.00' : '20.00' }));
    s.tool('get_equity_positions', { account_number: z.string() }, async () => j({ positions: V32 ? v32Held() : [{ symbol: 'AAA', quantity: '0.25' }, { symbol: 'SPY', quantity: '1.4' }] }));
    s.tool('get_equity_orders', { account_number: z.string() }, async () => j({ orders: V32 ? placed.map((a, i) => ({ id: 'ord' + (i + 1), symbol: a.symbol, side: a.side, state: 'filled', created_at: new Date().toISOString() })) : [] }));
    s.tool('get_equity_tradability', { symbol: z.string() }, async ({ symbol }) => j({ symbol, tradable: true, fractional_tradability: symbol === 'NOFR' ? 'untradable' : 'tradable' }));
    const sch = { account_number: z.string(), symbol: z.string(), side: z.enum(['buy', 'sell']), type: z.enum(['market', 'limit']), quantity: z.string().optional(), dollar_amount: z.string().optional(), time_in_force: z.string().optional(), market_hours: z.string().optional(), ref_id: z.string().optional() };
    s.tool('review_equity_order', sch, async (a) => j({ ok: true, warnings: [] }));
    s.tool('place_equity_order', sch, async (a) => { placed.push(a); return j({ id: 'ord' + placed.length, state: 'queued' }); });
    return s;
  };
  const srv = createServer(async (req, res) => {
    let body = ''; for await (const c of req) body += c;
    const t = new StreamableHTTPServerTransport({ sessionIdGenerator: undefined }); const s = mk(); await s.connect(t);
    await t.handleRequest(req, res, body ? JSON.parse(body) : undefined);
  }).listen(0);
  await new Promise((r) => srv.on('listening', r));
  const home = mkdtempSync(join(tmpdir(), 'live-'));
  writeFileSync(join(home, 'rh-auth.json'), JSON.stringify({ tokens: { access_token: 'x', token_type: 'Bearer', expires_in: 86400 }, saved_at: Date.now() }));
  writeFileSync(join(home, 'dip-state.json'), JSON.stringify({ positions: [{ symbol: 'AAA', entry_date: '2026-10-01', qty: 0.25 }, ...(V32 ? [{ symbol: 'BBB', entry_date: today, qty: 5, dollars: 50, entry_px: 10, bought_intraday: true }] : [])], history: [], ...(V32 ? { exit_now: ['AAA', 'BBB'] } : {}) }));
  Object.assign(process.env, { SENTINEL_HOME: home, RH_MCP_URL: `http://localhost:${srv.address().port}/mcp`, LIVE_MODE: ['livev3', 'preview'].includes(mode) || V32 ? 'live' : mode, LIVE_STRATEGY: V32 ? 'v32' : ['livev3', 'preview'].includes(mode) ? 'v3' : '', RH_ACCOUNT: '5RH000111', NTFY_TOPIC: '' });
  const { cmdTrade, cmdIntraday, intradayPlan } = await import('./live-dip.mjs');
  const days = ['2026-10-01', '2026-10-02', '2026-10-05', '2026-10-06', '2026-10-07', '2026-10-08', today];
  const gather = ['livev3', 'preview'].includes(mode)
    // v3: SPY below its 100-day -> no Clear Leader target (park null); IEF above its 100-day -> park in IEF. SPY and EWZ have ETF dips, but SPY is held as parking.
    ? async () => ({ members: ['AAA', 'CCC', 'NOFR'], etfs: ['SPY', 'QQQ', 'BIL'], prices: { AAA: 40, CCC: 250, NOFR: 20, SPY: 600, QQQ: 500, EWZ: 30, IEF: 100 }, closes: { AAA: [40, 40, 40, 40, 40], IEF: Array(120).fill(90) }, scores: { CCC: -0.15, NOFR: -0.12 }, etfScores: { SPY: -0.06, EWZ: -0.07 }, park: null, volInfo: {} })
    : async () => ({ members: ['AAA', 'CCC', 'NOFR'], etfs: ['SPY', 'QQQ', 'BIL'], prices: { AAA: 40, CCC: 250, NOFR: 20, SPY: 600, QQQ: 500 }, closes: { AAA: [40, 40, 40, 40, 40] }, scores: { CCC: -0.15, NOFR: -0.12 }, park: 'SPY', volInfo: {} });
  if (V32) {
    // AAA: bought by v3.0 weeks ago (no entry_px; Robinhood avg $30, now $40 = +33%) -> target sell. BBB: bought today at $10, now $11 (+10%) -> must NOT sell (no same-day round trips).
    const g32 = async () => ({ data_guard: { checked: 4, broken: [{ symbol: 'IPX', why: 'zero or negative adjusted prices' }] }, members: ['AAA', 'BBB', 'CCC', 'NOFR'], etfs: ['SPY', 'QQQ', 'BIL'], prices: { ...PX }, closes: { AAA: [40, 40, 40, 40, 40], BBB: [10, 10, 10, 10, 10] }, scores: { CCC: -0.15, NOFR: -0.12 }, etfScores: { SPY: -0.06, EWZ: -0.07 }, park: 'SPY', volInfo: {} });
    const getDays = async () => days, path = join(home, 'dip-state.json');
    const pp = { today, days, equity: 1000, cash: 0, prices: { X: 105, Y: 106 }, park: 'SPY', parkHeld: {} };
    assert.equal(intradayPlan({ ...pp, positions: [{ symbol: 'X', entry_date: today, entry_px: 100 }], held: { X: 1 } }).sells.length, 0, 'never sells a same-day buy, even at +5%');
    assert.equal(intradayPlan({ ...pp, positions: [{ symbol: 'Y', entry_date: days.at(-2), entry_px: 100 }], held: { Y: 1 } }).sells.length, 1, 'sells at +5% from day 2');
    assert.equal(intradayPlan({ ...pp, positions: [{ symbol: 'X', entry_date: days.at(-2), entry_px: 101 }], held: { X: 1 } }).sells.length, 0, 'no sell below +5%');
    const full = intradayPlan({ ...pp, positions: Array.from({ length: 10 }, (_, i) => ({ symbol: 'S' + i, entry_date: today, entry_px: 1 })), held: Object.fromEntries(Array.from({ length: 10 }, (_, i) => ['S' + i, 1])), scores: { Z: -0.2 }, prices: { ...pp.prices, Z: 10 }, cash: 500 });
    assert.equal(full.buys.length, 0, 'no buys when all 10 slots are full');
    console.log('ok   v3.2 rules: no same-day sell, +5% sell from day 2, slots respected');
    if (mode === 'v32preview') {
      const before = readFileSync(path, 'utf8');
      await cmdIntraday({ gather: g32, getDays, preview: true }); srv.close();
      assert.equal(placed.length, 0, 'preview-intraday must not place orders'); assert.equal(readFileSync(path, 'utf8'), before, 'preview-intraday must not change the saved state');
      assert.ok(!existsSync(join(home, 'HALT'))); console.log('ok   preview-intraday (config LIVE_MODE=live): 0 orders placed, state unchanged'); process.exit(0);
    }
    await cmdIntraday({ gather: g32, getDays, nowMin: 700 });
    let st = JSON.parse(readFileSync(path, 'utf8')), r1 = st.intraday.at(-1);
    assert.ok(!r1.error, 'intraday error: ' + r1.error); assert.equal(st.guard_alerted, today + ':IPX', 'bad-price-data alert sent once a day'); assert.equal(r1.data_guard?.broken?.[0]?.symbol, 'IPX', 'guard result saved in the run log');
    assert.equal(r1.placed.filter((p) => p.side === 'sell' && p.symbol === 'AAA').length, 1, 'exit request + +5% target = one AAA sell, not two'); assert.deepEqual(st.exit_now, ['BBB'], 'sold AAA leaves the exit list; BBB (bought today) stays for tomorrow'); assert.ok(!existsSync(join(home, 'HALT')), 'intraday must not halt');
    const sd = r1.placed.map((p) => p.side + ' ' + p.symbol);
    assert.ok(sd.includes('sell AAA'), 'inherited v3.0 position sold at +5% using Robinhood avg price: ' + sd);
    assert.ok(!sd.includes('sell BBB'), 'same-day buy BBB not sold: ' + sd);
    assert.ok(sd.includes('buy CCC') && sd.includes('buy NOFR') && sd.includes('buy EWZ'), 'stock + ETF dips bought: ' + sd);
    assert.ok(sd.includes('sell SPY') && !sd.includes('buy SPY'), 'buys funded by selling part of parked SPY: ' + sd);
    assert.ok(sd.lastIndexOf('sell SPY') < sd.findIndex((x) => x.startsWith('buy')), 'sells before buys');
    const spySold = +placed.find((a) => a.symbol === 'SPY').quantity; assert.ok(spySold > 0.3 && spySold < 0.6, 'sells only what the buys need (~0.45 SPY): ' + spySold);
    for (const s of ['CCC', 'NOFR', 'EWZ']) { const p = st.positions.find((x) => x.symbol === s); assert.ok(p && p.entry_date === today && p.entry_px === PX[s], s + ' recorded with entry price'); }
    assert.equal(st.positions.find((x) => x.symbol === 'EWZ').kind, 'etf'); assert.ok(!st.positions.some((x) => x.symbol === 'AAA'), 'AAA removed after its sell');
    const n1 = placed.length;
    await cmdIntraday({ gather: g32, getDays, nowMin: 715 });
    st = JSON.parse(readFileSync(path, 'utf8')); assert.ok(!st.intraday.at(-1).error, 'check 2 error: ' + st.intraday.at(-1).error);
    assert.equal(placed.length, n1, 'second check places nothing: ' + JSON.stringify(placed.slice(n1)));
    await cmdIntraday({ gather: g32, getDays, nowMin: 585 }); await cmdIntraday({ gather: g32, getDays, nowMin: 945 }); assert.equal(placed.length, n1, 'nothing outside 10:00 to close-20');
    await cmdTrade({ force: true, gather: g32, getDays });
    srv.close();
    st = JSON.parse(readFileSync(path, 'utf8')); const h = st.history.at(-1);
    assert.ok(!h.error, 'final run error: ' + h.error); assert.ok(!existsSync(join(home, 'HALT')), 'final run must not halt');
    const fs = (h.placed || []).map((p) => p.side + ' ' + p.symbol);
    assert.ok(!fs.some((x) => /^sell (BBB|CCC|NOFR|EWZ)$/.test(x)), 'final run sells nothing bought today: ' + fs);
    assert.ok(!fs.some((x) => /^buy (CCC|NOFR|EWZ|BBB)$/.test(x)), 'final run does not re-buy held dips: ' + fs);
    assert.equal(h.strategy, 'v32');
    console.log('ok   v3.2 intraday live run:', sd.join(', '), '| 2nd check: 0 orders | final run:', fs.join(', ') || 'no orders');
    process.exit(0);
  }
  if (mode === 'preview') {   // config says LIVE_MODE=live, but preview must place nothing and save nothing
    const before = readFileSync(join(home, 'dip-state.json'), 'utf8');
    await cmdTrade({ gather, getDays: async () => days, preview: true }); srv.close();
    assert.equal(placed.length, 0, 'preview must not place orders'); assert.equal(readFileSync(join(home, 'dip-state.json'), 'utf8'), before, 'preview must not change the saved state');
    assert.ok(!existsSync(join(home, 'HALT'))); console.log('ok   preview (config LIVE_MODE=live): full v3 plan computed, 0 orders placed, state unchanged'); process.exit(0);
  }
  await cmdTrade({ force: true, gather, getDays: async () => days });
  srv.close();
  const st = JSON.parse(readFileSync(join(home, 'dip-state.json'), 'utf8')), h = st.history.at(-1);
  if (mode === 'livev3') {
    assert.ok(!h.error, 'run error: ' + h.error); assert.ok(!existsSync(join(home, 'HALT')), 'v3 must not halt (ETF dips and IEF are allowed symbols)');
    const sd = h.placed.map((p) => p.side + ' ' + p.symbol);
    assert.equal(h.strategy, 'v3'); assert.equal(h.park, 'IEF', 'bonds instead of cash when SPY is weak');
    assert.ok(sd.includes('sell SPY') && sd.includes('buy IEF'), 'parking switches SPY -> IEF: ' + sd);
    assert.ok(sd.includes('buy EWZ') && !sd.includes('buy SPY'), 'ETF dip EWZ bought; SPY (held as parking) is not an ETF dip: ' + sd);
    assert.ok(sd.includes('buy CCC'), 'stock dips still come first: ' + sd);
    const ewz = st.positions.find((p) => p.symbol === 'EWZ');
    assert.ok(ewz && ewz.kind === 'etf' && ewz.entry_date === today, 'ETF dip recorded as a position with kind etf (10-day max hold)');
    assert.ok(!st.positions.some((p) => p.symbol === 'IEF'), 'IEF parking is not a dip position');
    console.log('ok   v3 live run:', sd.join(', '), '| park IEF, EWZ tracked as an ETF dip');
    process.exit(0);
  }
  assert.ok(!h.error, 'run error: ' + h.error);
  assert.ok(!existsSync(join(home, 'HALT')), 'should not halt');
  const sides = h.placed.map((p) => p.side + ' ' + p.symbol);
  assert.ok(sides.includes('sell AAA') && sides.findIndex((x) => x.startsWith('buy')) > sides.lastIndexOf('sell AAA'), 'max-hold exit, sells before buys: ' + sides);
  assert.ok(sides.includes('buy CCC') && sides.includes('buy NOFR'), 'buys the dips: ' + sides);
  const ccc = h.placed.find((p) => p.symbol === 'CCC'), nofr = h.placed.find((p) => p.symbol === 'NOFR');
  assert.ok(ccc.dollars > 0 && ccc.dollars <= 100.01, 'CCC is a ~$100 fractional dollar order');
  assert.ok(nofr.shares >= 1 && Number.isInteger(nofr.shares), 'non-fractional stock uses whole shares');
  if (mode === 'dry') { assert.equal(placed.length, 0, 'dry run must not place orders'); console.log('ok   dry run plans', sides.join(', '), 'and places nothing'); }
  else { assert.equal(placed.length, h.placed.length); assert.equal(placed[0].side, 'sell'); assert.ok(st.positions.some((p) => p.symbol === 'CCC' && p.entry_date === today) && !st.positions.some((p) => p.symbol === 'AAA')); console.log('ok   live run placed', placed.length, 'orders on the fake broker:', placed.map((a) => `${a.side} ${a.symbol} ${a.dollar_amount ?? a.quantity}`).join(', ')); }
  process.exit(0);
}

// verify must not call the bot's own order a stranger when Robinhood's order id differs from the reply id (Nov 19 AMD halt)
{
  const { matchOurOrders, uuidsIn } = await import('./live-dip.mjs');
  const placed = [{ side: 'buy', symbol: 'AMD', id: 'aaaaaaaa-0000-0000-0000-000000000001', ids: ['aaaaaaaa-0000-0000-0000-000000000001'] }];
  const todays = [{ side: 'buy', symbol: 'AMD', id: '6aff604b-664a-46bc-9eb1-e239a3961011', state: 'filled' }, { side: 'buy', symbol: 'AMD', id: 'bbbbbbbb-0000-0000-0000-000000000002', state: 'filled' }, { side: 'sell', symbol: 'TSLA', id: 'cccccccc-0000-0000-0000-000000000003', state: 'filled' }];
  const mine = matchOurOrders(placed, todays);
  if (!mine.has(todays[0]) || mine.has(todays[1]) || mine.has(todays[2])) throw new Error('matchOurOrders wrong');
  const byId = matchOurOrders([{ side: 'buy', symbol: 'AMD', ids: ['bbbbbbbb-0000-0000-0000-000000000002'] }], todays);
  if (!byId.has(todays[1]) || byId.has(todays[0])) throw new Error('id match should win');
  if (uuidsIn({ a: { approval_id: 'X 6AFF604B-664A-46BC-9EB1-E239A3961011' } }).size !== 1) throw new Error('uuidsIn');
  console.log('ok   verify: own order matched even when Robinhood order id differs; extra same-stock order still a stranger');
}

{
  const { verifyGate } = await import('./live-dip.mjs');
  assert.equal(verifyGate({ nowMin: 13 * 60 + 35, closeMin: 780, doneToday: false }), 'run');                 // half day 13:35
  assert.match(verifyGate({ nowMin: 16 * 60 + 35, closeMin: 780, doneToday: true }), /already/);             // half day 16:35: no second message
  assert.match(verifyGate({ nowMin: 13 * 60 + 35, closeMin: 960, doneToday: false }), /too early/);          // normal day 13:35
  assert.equal(verifyGate({ nowMin: 16 * 60 + 35, closeMin: 960, doneToday: false }), 'run');                 // normal day 16:35
  assert.match(verifyGate({ nowMin: 16 * 60 + 35, closeMin: null, doneToday: false }), /closed/);            // holiday
  assert.equal(verifyGate({ nowMin: 9 * 60, closeMin: 960, doneToday: true, force: true }), 'run');
  console.log('ok   verify gate: 13:35 only on half days, once a day, skips holidays');
}

{
  const { sampleReport } = await import('./live-dip.mjs');
  const { reportText, reportSvg, reportPng } = await import('./report.mjs');
  const R = sampleReport();
  assert.deepEqual(R.sells.map((x) => [x.symbol, x.buy, x.sell]), [['CRWD', 204.39, 214.6], ['AMD', 398.2, 415.7]]);   // sell matched to the buy BEFORE it, not the same-day rebuy
  assert.equal(+R.sells[0].pl.toFixed(2), 0.51); assert.equal(+R.realized.toFixed(2), 0.94);
  assert.deepEqual(R.buys.map((x) => x.symbol), ['ANET', 'CRWD']); assert.equal(+R.buys[1].target.toFixed(2), 226.05);
  assert.ok(R.park.IEF && !R.sells.some((x) => x.symbol === 'IEF'));                                                    // parking kept out of the tables
  assert.match(reportText(R), /CRWD: \$204\.39 -> \$214\.60  \+\$0\.51/);
  assert.match(reportSvg(R), /^<svg[\s\S]*SOLD[\s\S]*Total \+\$0\.94[\s\S]*HOLDING NOW[\s\S]*<\/svg>$/);
  const png = await reportPng(reportSvg(R));
  assert.ok(png === null || (png.length > 10000 && png.slice(1, 4).toString() === 'PNG'));
  console.log('ok   end-of-day report: sells with buy price + profit, buys with +5% target, parking separate' + (png ? ', table image renders' : ' (image renderer not installed: text only)'));
}

{
  const { category, ordersSvg } = await import('./report.mjs');
  const { sampleOrders } = await import('./live-dip.mjs');
  assert.equal(category('target +5% (now +5.1%)', 'sell'), 'Profit target +5%');
  assert.equal(category('bounced above 5-day average', 'sell'), 'Bounced above 5-day avg');
  assert.equal(category('held 5 days (max 5)', 'sell'), 'Time limit (5 days)');
  assert.equal(category('dip -13.57% (intraday)', 'buy', 'CRWD'), 'Intraday dip -13.6%');
  assert.equal(category('dip -10.5%', 'buy', 'WST'), 'Dip at close -10.5%');
  assert.equal(category('dip -5.2%', 'buy', 'XLE', ['XLE']), 'ETF dip -5.2%');
  assert.equal(category('parking: fund intraday dip buys', 'sell', 'IEF'), 'Parking: cash for dips');
  const a = sampleOrders();
  assert.deepEqual(a.data.orders.map((o) => [o.side, o.symbol, o.reason, o.status]), [['sell', 'AMD', 'Bounced above 5-day avg', 'Placed'], ['sell', 'IEF', 'Parking: cash for dips', 'Placed'], ['buy', 'WST', 'Dip at close -10.5%', 'Placed']]);
  assert.deepEqual(a.data.picked.map((p) => [p.symbol, p.decision]), [['WST', 'BUY'], ['CRWD', 'skip: already own it']]);
  assert.match(ordersSvg(a.data), /3 \/ 10[\s\S]*STOCKS PICKED[\s\S]*ORDERS/);
  console.log('ok   alert images: reason labels for every sell/buy, order table (picked / orders / result)');
}

{
  const P = await import('./periodic.mjs');
  const { weeklySvg, monthlySvg } = await import('./report.mjs');
  assert.equal(P.mondayOf('2026-11-27'), '2026-11-23'); assert.equal(P.mondayOf('2026-11-23'), '2026-11-23'); assert.equal(P.mondayOf('2026-11-29'), '2026-11-23');
  const R = { sells: [{ symbol: 'AMD', reason: 'Profit target +5%', buy: 100, sell: 105, qty: 1, pl: 5, plPct: 5 }], buys: [{ symbol: 'WST', reason: 'Dip at close -10.5%', price: 360, amount: 10 }] };
  const L = P.addToLedger([], '2026-11-27', R); P.addToLedger(L, '2026-11-27', R);
  assert.equal(L.length, 2);                                                                                   // same day twice = no duplicates
  P.addToLedger(L, '2026-11-20', { sells: [{ symbol: 'XLE', reason: 'Time limit (5 days)', buy: 90, sell: 88, qty: 1, pl: -2, plPct: -2.2 }], buys: [] });
  const verify = [{ today: '2026-11-20', equity: 100 }, { today: '2026-11-25', equity: 101 }, { today: '2026-11-27', equity: 103 }];
  const spy = { '2026-11-20': 600, '2026-11-25': 603, '2026-11-27': 606 };
  const W = P.weeklyData({ ledger: L, verify, today: '2026-11-27', spy });
  assert.deepEqual([W.from, W.startEq, W.endEq, W.sells.map((x) => x.symbol), W.buys, +W.spyPct.toFixed(2)], ['2026-11-23', 100, 103, ['AMD'], 1, 1]);   // last week's XLE sale not counted
  const M = P.monthlyData({ ledger: L, verify, today: '2026-11-27', spy });
  assert.deepEqual(M.rows.map((m) => [m.month, m.startEq, m.endEq, m.trades, m.wins, +m.realized.toFixed(2)]), [['2026-11', 100, 103, 2, 1, 3]]);
  assert.match(weeklySvg(W), /Weekly summary[\s\S]*AMD/); assert.match(monthlySvg(M), /Monthly report card[\s\S]*Nov 2026/);
  const orders = [{ symbol: 'AMD', side: 'buy', state: 'filled', avg_price: 100, filled_qty: 1, created_at: '2026-11-20T20:50:00Z' }, { symbol: 'AMD', side: 'sell', state: 'filled', avg_price: 104, filled_qty: 1, created_at: '2026-11-24T20:50:00Z' }];
  const B = P.backfillLedger({ orders, before: '2026-11-27', dateOf: (o) => o.created_at.slice(0, 10), whysFor: () => ({ 'AMD:sell': ['bounced above 5-day average'] }), isParkingFor: () => () => false });
  assert.deepEqual(B.filter((x) => x.side === 'sell').map((x) => [x.date, x.symbol, x.reason, x.pl]), [['2026-11-24', 'AMD', 'Bounced above 5-day avg', 4]]);
  const L2 = P.mergeLedger([...B], P.backfillLedger({ orders: [...orders, { symbol: 'CRWD', side: 'sell', state: 'filled', avg_price: 214.6, filled_qty: 0.05, created_at: '2026-11-27T16:00:00Z' }], before: '2026-11-28', dateOf: (o) => o.created_at.slice(0, 10), whysFor: () => ({}), isParkingFor: () => () => false }));
  assert.deepEqual(L2.filter((x) => x.side === 'sell').map((x) => x.symbol), ['AMD', 'CRWD']);                 // today's sale added, AMD not doubled
  console.log('ok   weekly / monthly: ledger without duplicates, week and month math, backfill from past orders');
}

{
  const W = await import('./wash.mjs'); const { dropWashBuys } = await import('./live-dip.mjs');
  const { mkdtempSync } = await import('node:fs'); const { tmpdir } = await import('node:os'); const { join } = await import('node:path');
  const f = join(mkdtempSync(join(tmpdir(), 'wash-')), 'loss-sales.json');
  W.recordLosses([{ symbol: 'XLE', date: '2026-11-20', est: true }, { symbol: 'AMD', date: '2026-11-20', est: true }], '2026-11-20', f);
  W.recordLosses([{ symbol: 'AMD', date: '2026-11-20', pl: 0.44 }, { symbol: 'XLE', date: '2026-11-20', pl: -0.17 }], '2026-11-20', f);   // verify: AMD was a gain -> estimate removed
  assert.deepEqual([...W.washBlocked('2026-12-15', f).keys()], ['XLE']);                    // 25 days later: still blocked
  assert.deepEqual([...W.washBlocked('2026-12-22', f).keys()], []);                         // 32 days later: free again
  const orders = [{ symbol: 'XLE', side: 'buy', dollars: 10 }, { symbol: 'XLE', side: 'sell', shares: 1 }, { symbol: 'WST', side: 'buy', dollars: 10 }], log = {};
  assert.deepEqual(dropWashBuys(orders, W.washBlocked('2026-12-01', f), log).map((o) => o.side + ' ' + o.symbol), ['sell XLE', 'buy WST']);
  assert.match(log.skipped_wash_sale[0], /XLE/);
  assert.equal(dropWashBuys(orders, new Map(), {}).length, 3);                                  // regular account / no losses: nothing changes
  console.log('ok   wash-sale guard: Roth skips stocks the regular account sold at a loss in the last 31 days; off otherwise');
}

{
  const { rhCloseOn } = await import('./live-dip.mjs');
  const a = { results: [{ symbol: 'AMD', historicals: [{ begins_at: '2026-11-18T05:00:00Z', close_price: '500.10' }, { begins_at: '2026-11-19T05:00:00Z', close_price: '479.30' }] }] };
  const b = { data: { bars: { AMD: [{ t: '2026-11-19T00:00:00Z', c: 479.3 }] } } };
  if (rhCloseOn(a, '2026-11-19') !== 479.3 || rhCloseOn(b, '2026-11-19') !== 479.3 || rhCloseOn(a, '2026-11-20') !== null) throw new Error('rhCloseOn');
  console.log('ok   Robinhood daily close read from historicals in any nesting');
}

{
  const { rhTodayClose } = await import('./live-dip.mjs');
  const r = { data: { results: [{ quote: { symbol: 'AMD', last_trade_price: '489.165000', venue_last_trade_time: '2026-11-19T20:59:59.94Z' }, close: { symbol: 'AMD', date: '2026-11-18', price: '530.14' } },
                                 { quote: { symbol: 'XYZ', last_trade_price: '10.5', venue_last_trade_time: '2026-11-19T20:59:00Z' }, close: { symbol: 'XYZ', date: '2026-11-19', price: '10.6' } }] } };
  const c = rhTodayClose(r, '2026-11-19');
  if (c.AMD !== 489.165 || c.XYZ !== 10.6) throw new Error('rhTodayClose ' + JSON.stringify(c));
  console.log('ok   Robinhood quote backup: official close when dated today, else last regular trade (never yesterday\'s close)');
}

{
  const { parseBars, parseQuotes, compareSignals, gatherSignalsRH } = await import('./rh-data.mjs');
  const bars = parseBars({ data: { results: [{ symbol: 'AMD', bars: [{ begins_at: '2026-11-18T00:00:00Z', close_price: '530.14', volume: 34028588 }, { begins_at: '2026-11-17T00:00:00Z', close_price: '503.41', volume: 36294745 }, { begins_at: '2026-11-16T00:00:00Z', close_price: '1', interpolated: true }] }] } });
  if (bars.AMD.length !== 2 || bars.AMD[0].d !== '2026-11-17' || bars.AMD[1].v !== 34028588) throw new Error('parseBars');
  const q = parseQuotes({ data: { results: [{ quote: { symbol: 'AMD', last_trade_price: '489.165', venue_last_trade_time: '2026-11-19T20:59:59Z', last_non_reg_trade_price: '479.1999', venue_last_non_reg_trade_time: '2026-11-19T21:51:16Z' } }] } });
  if (q.AMD !== 479.1999) throw new Error('parseQuotes should take the newer trade');
  // fake Robinhood: 300 flat days, AMD falls 15% vs SPY -> one dip in both sources -> same picks
  const days = Array.from({ length: 320 }, (_, i) => new Date(Date.UTC(2025, 8, 1) + i * 864e5).toISOString().slice(0, 10)).filter((d) => ![0, 6].includes(new Date(d).getUTCDay()));
  const today = '2026-11-19';
  const fake = { callTool: null };
  const call = async (_c, name, args) => {
    if (name === 'get_equity_quotes') return { data: { results: args.symbols.map((s) => ({ quote: { symbol: s, last_trade_price: s === 'AMD' ? '85' : '100', venue_last_trade_time: today + 'T20:46:00Z' } })) } };
    if (args.interval === 'month') return { data: { results: args.symbols.map((s) => ({ symbol: s, bars: Array.from({ length: 24 }, (_, i) => ({ begins_at: new Date(Date.UTC(2024, 10 + i, 1)).toISOString(), close_price: String(100 + i), volume: 1 })) })) } };
    if (args.interval === '30minute') return { data: { results: args.symbols.map((s) => ({ symbol: s, bars: [{ begins_at: today + 'T15:00:00Z', close_price: '85', volume: 1000 }] })) } };
    return { data: { results: args.symbols.map((s) => ({ symbol: s, bars: days.filter((d) => d < today).map((d, i, all) => ({ begins_at: d + 'T00:00:00Z', close_price: String(50 + 50 * i / (all.length - 1)), volume: 1000000 })) })) } };
  };
  const rg = await gatherSignalsRH({ client: fake, call, today, members: ['AMD', 'MSFT'], now: new Date(today + 'T20:46:00Z') });
  if (Object.keys(rg.scores).join() !== 'AMD' || rg.errors.length) throw new Error('gatherSignalsRH ' + JSON.stringify({ s: rg.scores, e: rg.errors }));
  const c = compareSignals({ ...rg, source: 'alpaca' }, rg);
  if (!c.same_picks || c.price_gap_pct.max !== 0) throw new Error('compareSignals same');
  const c2 = compareSignals({ ...rg, scores: { MSFT: -0.2 } }, rg);
  if (c2.same_picks || c2.stock_dips.only_alpaca[0] !== 'MSFT' || c2.stock_dips.only_robinhood[0] !== 'AMD') throw new Error('compareSignals diff');
  console.log('ok   Robinhood data path: bars/quotes parsed, same dips as the Alpaca path on the same data, differences reported');
}

{ // fills: real fills vs backtest assumptions
  const { fillStats, fillsText } = await import('./fills.mjs');
  const verify = [{ today: '2026-11-20', fills: [{ symbol: 'AMD', side: 'buy', price: 100.2, close: 100, vs_close_pct: 0.2 }, { symbol: 'IEF', side: 'buy', price: 91.7, close: 91.7, vs_close_pct: 0 }] },
                  { today: '2026-11-23', fills: [{ symbol: 'AMD', side: 'sell', price: 104.9, close: 105, vs_close_pct: 0.095 }] }];
  const S = fillStats(verify, { 'AMD:2026-11-20': 101 }, (s) => s === 'IEF');
  if (S.dip_buys.vs_close.avg !== 0.2 || S.dip_buys.vs_next_open.avg !== -0.792 || S.dip_sells.vs_close.avg !== 0.095 || S.parking.vs_close.n !== 1) throw new Error('fills stats ' + JSON.stringify(S));
  if (!/Dip buys vs close: \+0.20% \(1 fills\)/.test(fillsText(S))) throw new Error('fills text');
  console.log('ok   fills: real fill cost vs close / next open, parking split');
}

{ // every alert is an image card (like the reports); NTFY_IMAGES=0 keeps plain text
  const { notify, alertLine } = await import('./live-dip.mjs');
  const { alertSvg } = await import('./report.mjs');
  const svg = alertSvg({ title: 'Dip bot: Robinhood login expired', body: 'Run login.\nAccount  $102.40   Cash  $0.80', priority: 5, when: 'Mon' });
  if (!/ACTION NEEDED/.test(svg) || !/Robinhood login expired/.test(svg) || /Dip bot: Robinhood/.test(svg) || !/xml:space="preserve"/.test(svg)) throw new Error('alert card');
  if (alertLine('\n  first line\nsecond') !== 'first line' || alertLine('') !== 'see image') throw new Error('alertLine');
  const saved = { fetch: globalThis.fetch, topic: process.env.NTFY_TOPIC, url: process.env.NTFY_URL, img: process.env.NTFY_IMAGES }, calls = [];
  globalThis.fetch = async (u, o) => { calls.push({ u, method: o.method, h: o.headers, png: Buffer.isBuffer(o.body) }); return { ok: true, status: 200, text: async () => '' }; };
  process.env.NTFY_TOPIC = 'test-topic'; process.env.NTFY_URL = 'http://ntfy.invalid'; delete process.env.NTFY_IMAGES;
  try {
    await notify('Dip bot: test alert', 'If you see this, alerts work.', { priority: 2 });
    const c = calls.at(-1);
    if (c.method !== 'PUT' || !c.png || c.h.Filename !== 'trades.png' || c.h.Message !== 'If you see this, alerts work.') throw new Error('notify should send an image: ' + JSON.stringify(c));
    process.env.NTFY_IMAGES = '0';
    await notify('Dip bot: test alert', 'plain please', { priority: 2 });
    if (calls.at(-1).method !== 'POST' || calls.at(-1).png) throw new Error('NTFY_IMAGES=0 should send text');
    await notify('x', 'y', { plain: true }); if (calls.at(-1).method !== 'POST') throw new Error('plain flag');
  } finally {
    globalThis.fetch = saved.fetch;
    for (const [k, v] of [['NTFY_TOPIC', saved.topic], ['NTFY_URL', saved.url], ['NTFY_IMAGES', saved.img]]) if (v == null) delete process.env[k]; else process.env[k] = v;
  }
  console.log('ok   alerts: every alert is an image card; NTFY_IMAGES=0 or image failure falls back to text');
}

{ // reports: deposits are not profit (Sai's Nov 2026 case: $10 -> $102 -> ~$4,000 by deposits)
  const P = await import('./periodic.mjs');
  const verify = [['2026-11-16', 10], ['2026-11-17', 102], ['2026-11-18', 103], ['2026-11-24', 104], ['2026-11-25', 3990], ['2026-11-27', 3996], ['2026-11-30', 4003.12]].map(([today, equity]) => ({ today, equity }));
  const M = P.monthlyData({ ledger: [], verify, today: '2026-11-30' }), r = M.rows.at(-1);
  if (!(Math.abs(r.retPct) < 3) || Math.round(r.flows) !== 3978) throw new Error('monthly return should exclude deposits: ' + JSON.stringify(r));
  // expected: 103/102 * 104/103 * 3996/3990 * 4003.12/3996 - 1 = (104/102)*(4003.12/3990) - 1
  if (Math.abs(r.retPct - ((104 / 102) * (4003.12 / 3990) - 1) * 100) > 1e-9) throw new Error('twr math');
  const M2 = P.monthlyData({ ledger: [], verify, today: '2026-11-30', manualFlows: [{ date: '2026-11-25', amount: 3880 }] });
  if (Math.round(M2.rows.at(-1).flows) !== 3880 + 92) throw new Error('manual flow should replace the inferred one that day');
  const v3 = [['2026-11-17', 102], ['2026-11-24', 104], ['2026-11-27', 102.5], ['2026-11-30', 4003.12]].map(([today, equity]) => ({ today, equity }));
  const M3 = P.monthlyData({ ledger: [], verify: v3, today: '2026-11-30', manualFlows: [{ date: '2026-11-30', amount: 3893.33 }] });
  if (Math.abs(M3.rows.at(-1).retPct - ((104 / 102) * (102.5 / 104) * (4003.12 / (102.5 + 3893.33)) - 1) * 100) > 1e-9) throw new Error('same-day deposit should earn that day\'s return');
  const W = P.weeklyData({ ledger: [], verify, today: '2026-11-30' });
  if (!(Math.abs(W.retPct - (4003.12 / 3996 - 1) * 100) < 1e-9) || W.flows) throw new Error('weekly: ' + JSON.stringify(W));
  const { monthlySvg } = await import('./report.mjs'); const svg = monthlySvg(M);
  if (/39931/.test(svg) || !/not counted as profit/.test(svg)) throw new Error('monthly card');
  console.log('ok   reports: deposits/withdrawals are not counted as returns (time-weighted)');
}

{ // deposits found automatically from Robinhood data (holdings x closes, fills, account value)
  const P = await import('./periodic.mjs');
  const a = { today: '2026-12-01', equity: 4003.12, snap: { WST: [1.09, 366], IEF: [17, 95] }, traded: { buy: 0, sell: 0 } };
  // next day: WST up $5.45, sold all IEF for $1,620 (cash), bought $400 of J at $400, and $500 deposited
  const h0 = 1.09 * 366 + 17 * 95, b = { today: '2026-12-02', equity: 0, snap: { WST: [1.09, 371], J: [1, 401] }, traded: { buy: 400, sell: 1620 } };
  const cash0 = 4003.12 - h0, cash1 = cash0 + 1620 - 400 + 500; b.equity = cash1 + 1.09 * 371 + 401;
  if (Math.abs(P.snapFlow(a, b) - 500) > 0.01) throw new Error('snapFlow should find the $500 deposit: ' + P.snapFlow(a, b));
  const c = { ...b, equity: b.equity - 500 };
  if (P.snapFlow(a, c) !== 0) throw new Error('no deposit -> 0');
  if (P.snapFlow(a, { ...b, snap: { WST: [1.09, null] } }) !== null) throw new Error('missing close -> null');
  const F = P.dayFlows([a, b]); if (Math.abs(F['2026-12-02'] - 500) > 0.01) throw new Error('dayFlows uses snapFlow');
  const F2 = P.dayFlows([a, b], [{ date: '2026-12-02', amount: 499 }]); if (F2['2026-12-02'] !== 499) throw new Error('recorded amount wins');
  console.log('ok   deposits: worked out from Robinhood holdings, fills and account value (no typing needed)');
}

{ // monthly card: year-to-date tax estimate (24% default; wash-sale losses not counted; none for a Roth)
  const P = await import('./periodic.mjs');
  const L = [
    { date: '2026-11-20', side: 'buy', symbol: 'AAA', price: 10 }, { date: '2026-11-25', side: 'sell', symbol: 'AAA', pl: 100 },
    { date: '2026-11-21', side: 'buy', symbol: 'BBB', price: 10 }, { date: '2026-11-27', side: 'sell', symbol: 'BBB', pl: -30 },
    { date: '2026-11-22', side: 'buy', symbol: 'CCC', price: 10 }, { date: '2026-11-26', side: 'sell', symbol: 'CCC', pl: -20 }, { date: '2026-12-10', side: 'buy', symbol: 'CCC', price: 9 },
    { date: '2025-06-01', side: 'sell', symbol: 'OLD', pl: 500 }];
  const T = P.taxYTD({ ledger: L, today: '2026-12-15', rate: 0.24 });
  if (T.gains !== 100 || T.losses !== 30 || T.washed !== 20 || T.net !== 70 || T.set_aside !== 16.8 || T.wash_symbols.join() !== 'CCC') throw new Error('taxYTD ' + JSON.stringify(T));
  if (P.taxYTD({ ledger: [{ date: '2026-03-01', side: 'sell', symbol: 'X', pl: -50 }], today: '2026-12-01' }).set_aside !== 0) throw new Error('net loss -> nothing to set aside');
  const M = P.monthlyData({ ledger: L, verify: [{ today: '2026-11-30', equity: 4000 }, { today: '2026-12-15', equity: 4070 }], today: '2026-12-15' });
  if (!M.tax || M.tax.set_aside !== 16.8 || P.monthlyData({ ledger: L, verify: [], today: '2026-12-15', roth: true }).tax !== null) throw new Error('monthly tax');
  const { monthlySvg } = await import('./report.mjs'); if (!/taxes 2026 so far/i.test(monthlySvg(M)) || !/Set aside \$16\.80/.test(monthlySvg(M))) throw new Error('card');
  console.log('ok   taxes: monthly card shows year-to-date short-term gains and how much to set aside (24%)');
}

{ // reserved sleeve (another strategy's slice of the account) is invisible to the dip bot
  const { applySleeve } = await import('./orders.mjs');
  const r = { money: { equity: 4250, buying_power: 300 }, held: { WST: 1.09, NVDA: 0.6, IEF: 17 }, orders: [{ id: 'a', symbol: 'WST' }, { id: 'fr1', symbol: 'NVDA' }] };
  const sl = { name: 'frontrunner', holdings: { NVDA: { qty: 0.6, px: 150 }, IEF: { qty: 2, px: 95 } }, cash: 70, value: 350, order_ids: ['fr1'] };
  const o = applySleeve(r, sl);
  if (o.money.equity !== 3900 || o.money.buying_power !== 230) throw new Error('sleeve money ' + JSON.stringify(o.money));
  if (o.held.NVDA != null || o.held.IEF !== 15 || o.held.WST !== 1.09) throw new Error('sleeve holdings ' + JSON.stringify(o.held));
  if (o.orders.length !== 1 || o.orders[0].id !== 'a') throw new Error('sleeve orders');
  if (applySleeve(r, null) !== r || applySleeve(r, { holdings: {}, value: 0, order_ids: [] }) !== r) throw new Error('no sleeve -> unchanged');
  if (r.held.NVDA !== 0.6) throw new Error('must not mutate the input');
  console.log('ok   sleeve: another strategy\'s shares, cash, value and orders are hidden from the dip bot');
}

// order card: a Cash tile (money in the account now) next to Free to buy (after this check's sells), one tile when they match
{
  const { ordersSvg } = await import('./report.mjs');
  const base = { title: 't', when: '2026-12-02', account: 4013.13, picked: [], orders: [], slotsUsed: 4, slots: 10, result: [] };
  const two = ordersSvg({ ...base, cash: 1598.93, free: 2429.67 }), one = ordersSvg({ ...base, cash: 2000, free: 2000 }), old = ordersSvg({ ...base, free: 50 });
  if (!(two.includes('CASH') && two.includes('$1,598.93') && two.includes('after sells') && two.includes('$2,429.67'))) throw new Error('cash + free tiles');
  if (!(one.includes('CASH') && !one.includes('FREE TO BUY'))) throw new Error('same amount -> only the Cash tile');
  if (!(old.includes('FREE TO BUY') && !old.includes('>CASH<'))) throw new Error('no cash given -> old card');
  console.log('ok   order card: Cash tile (account now) + Free to buy after sells');
}

// sell targets card rows
{
  const { targetsRows } = await import('./live-dip.mjs');
  const days = ['2026-11-25', '2026-11-26', '2026-11-27', '2026-11-30', '2026-12-01', '2026-12-02'];
  const rows = targetsRows({ today: '2026-12-02', days, positions: [
    { symbol: 'AAA', entry_date: '2026-12-01', entry_px: 100 },              // day 1, +6% -> target
    { symbol: 'BBB', entry_date: '2026-12-01', entry_px: 100 },              // above 5-day avg
    { symbol: 'CCC', entry_date: '2026-12-01', entry_px: 100 },              // below avg
    { symbol: 'DDD', entry_date: '2026-12-02', entry_px: 100 },              // bought today
    { symbol: 'EEE', entry_date: '2026-11-25', entry_px: 100 }],             // day 5 -> time limit
    prices: { AAA: 106, BBB: 101, CCC: 95, DDD: 110, EEE: 90 },
    closes: { AAA: [100, 100, 100, 100], BBB: [100, 100, 100, 100], CCC: [100, 100, 100, 100], DDD: [100, 100, 100, 100], EEE: [100, 100, 100, 100] } });
  const by = Object.fromEntries(rows.map((r) => [r.s, r]));
  if (!(by.AAA.hot && /\+5% hit/.test(by.AAA.status) && Math.abs(by.AAA.target - 105) < 1e-9)) throw new Error('AAA ' + by.AAA.status);
  if (!(by.BBB.hot && /above avg/.test(by.BBB.status) && Math.abs(by.BBB.avg5 - 100.2) < 1e-9)) throw new Error('BBB ' + by.BBB.status);
  if (!(!by.CCC.hot && /needs \+4\.2% to avg/.test(by.CCC.status))) throw new Error('CCC ' + by.CCC.status);
  if (!(!by.DDD.hot && /bought today/.test(by.DDD.status))) throw new Error('DDD ' + by.DDD.status);
  if (!(by.EEE.hot && /time limit/.test(by.EEE.status) && by.EEE.age === 5)) throw new Error('EEE ' + by.EEE.status);
  console.log('ok   sell targets: +5%, 5-day average, bought today, time limit');
}

// end-of-day report: "Account change today", 5-day-average sell price per holding, fill quality split by run
{
  const { avgSellAbove } = await import('./live-dip.mjs');
  const { fillReport, reportSvg, reportText } = await import('./report.mjs');
  const { fillStats } = await import('./fills.mjs');
  const bars = [['2026-11-25', 90], ['2026-11-26', 100], ['2026-11-27', 102], ['2026-11-30', 104], ['2026-12-01', 106], ['2026-12-02', 108]];
  if (Math.abs(avgSellAbove(bars, '2026-12-02', 999) - 105) > 1e-9) throw new Error('avg of last 4 closes incl today');
  if (Math.abs(avgSellAbove(bars.slice(0, 5), '2026-12-02', 110) - 105.5) > 1e-9) throw new Error('today missing from bars -> use now');
  if (avgSellAbove([['2026-12-01', 1]], '2026-12-02', 2) !== null) throw new Error('too little history -> null');
  // tomorrow at price p the check sells when p > (4 closes + p)/5  <=>  p > mean(4 closes)
  const m4 = 105, p = 105.01; if (!(p > ([102, 104, 106, 108].reduce((a, b) => a + b, 0) + p) / 5 && p > m4)) throw new Error('identity');
  const R = fillReport({ today: '2026-12-02', orders: [], todayFills: [], isParking: () => false, equity: 4032.01, prevEquity: 3993.5, vsClosePct: 0.031, vsSeenPct: -0.02,
    holding: [{ symbol: 'WST', buy: 366.88, now: 364.53, pct: -0.6, day: 2, avgSell: 362.1 }, { symbol: 'DLTR', buy: 143.24, now: 147.69, pct: 3.1, day: 0, avgSell: null }] });
  const svg = reportSvg(R), txt = reportText(R);
  if (!(svg.includes('CHANGE TODAY') && !svg.includes('SINCE LAST REPORT'))) throw new Error('label');
  if (!(svg.includes('AVG SELL &gt;') || svg.includes('AVG SELL >'))) throw new Error('avg column');
  if (!(svg.includes('$362.10') && svg.includes('3:47 orders +0.03% vs the close') && svg.includes('15-min orders -0.02% vs the price at the check'))) throw new Error('avg value / fill quality');
  if (!txt.includes('avg sell > $362.10')) throw new Error('text');
  const S = fillStats([{ today: '2026-12-02', fills: [{ symbol: 'A', side: 'buy', price: 10, run: 'close', vs_close_pct: 0.1 }, { symbol: 'B', side: 'buy', price: 10, run: 'check', vs_close_pct: -3, vs_seen_pct: 0.05 }] }]);
  if (!(S.dip_buys.vs_close.avg === 0.1 && S.dip_buys.vs_close.n === 1 && S.checks.vs_seen.avg === 0.05)) throw new Error('fillStats split ' + JSON.stringify(S.dip_buys));
  console.log('ok   end-of-day report: change today, avg-sell price, fill quality by run');
}

// transactions ledger: FIFO realized P/L per bot, no duplicates, CSV round trip; position-read guard
{
  const { ledgerRows, writeLedger, loadLedger, parseCsv, csvLine, TX_COLS } = await import('./ledger.mjs');
  const { guardHeld, ledgerContext } = await import('./live-dip.mjs');
  const { mkdtempSync, readFileSync, rmSync } = await import('node:fs'); const { tmpdir } = await import('node:os'); const { join: pj } = await import('node:path');
  const O = (id, side, sym, qty, px, t) => ({ id, side, symbol: sym, state: 'filled', filled_qty: qty, avg_price: px, created_at: t });
  const orders = [O('b1', 'buy', 'AAA', 2, 10, '2026-12-01T15:00:00Z'), O('b2', 'buy', 'AAA', 2, 12, '2026-12-01T16:00:00Z'), O('s1', 'sell', 'AAA', 3, 15, '2026-12-02T20:47:00Z'),
    O('f1', 'buy', 'AAA', 1, 11, '2026-12-01T20:38:00Z'), O('x1', 'sell', 'ZZZ', 1, 5, '2026-12-02T15:00:00Z'), { ...O('c1', 'buy', 'AAA', 1, 9, '2026-12-02T15:00:00Z'), state: 'cancelled' }];
  const botOf = (o) => (o.id === 'f1' ? 'frontrunner' : o.id === 'x1' ? 'other' : 'dip');
  const lots = {}, seen = new Set(), rows = ledgerRows(orders, { lots, seen, botOf });
  const s1 = rows.find((r) => r.order_id === 's1');
  if (rows.length !== 5) throw new Error('5 filled rows expected, got ' + rows.length);
  if (!(s1.cost_basis_usd === 32 && s1.realized_pl_usd === 13)) throw new Error('FIFO dip: 2x10 + 1x12 = 32 cost, 45 - 32 = 13, got ' + JSON.stringify(s1));   // Frontrunner's AAA lot is separate
  if (rows.find((r) => r.order_id === 'x1').realized_pl_usd !== undefined) throw new Error('unknown buy -> blank P/L');
  if (!(lots['dip:AAA'].length === 1 && Math.abs(lots['dip:AAA'][0].qty - 1) < 1e-9 && lots['frontrunner:AAA'][0].qty === 1)) throw new Error('lots left');
  if (rows[0].date_et !== '2026-12-01' || rows.find((r) => r.order_id === 's1').time_et !== '15:47:00') throw new Error('ET time ' + rows.find((r) => r.order_id === 's1').time_et);
  if (ledgerRows(orders, { lots: {}, seen, botOf }).length !== 0) throw new Error('seen ids are skipped');
  const back = parseCsv(TX_COLS.join(',') + '\n' + csvLine(TX_COLS, { ...s1, reason: 'bounced, "above" avg' }) + '\n');
  if (back[0].reason !== 'bounced, "above" avg' || back[0].realized_pl_usd !== '13') throw new Error('csv round trip');
  const home = mkdtempSync(pj(tmpdir(), 'ledger-'));
  const w1 = writeLedger(home, orders, { botOf }, { date_et: '2026-12-02', account_total_usd: 100 }), w2 = writeLedger(home, orders, { botOf }, { date_et: '2026-12-02', account_total_usd: 100 });
  const L = loadLedger(home), daily = readFileSync(pj(home, 'ledger', 'daily.csv'), 'utf8').trim().split('\n');
  if (!(w1.length === 5 && w2.length === 0 && L.rows.length === 5 && daily.length === 2)) throw new Error(`append-only, no duplicates (${w1.length}/${w2.length}/${L.rows.length}/${daily.length})`);
  rmSync(home, { recursive: true });
  const ctx = ledgerContext({ history: [{ placed: [{ id: 'd1', why: 'bounced above 5-day average' }] }], intraday: [{ placed: [{ id: 'd2', ids: ['d3'], why: 'dip -10% (intraday)' }] }] }, { order_ids: ['fr1'] });
  if (!(ctx.botOf({ id: 'd1' }) === 'dip' && ctx.runOf({ id: 'd3' }) === 'check' && ctx.botOf({ id: 'fr1' }) === 'frontrunner' && ctx.botOf({ id: 'zz' }) === 'other' && ctx.whyOf({ id: 'd2' }) === 'dip -10% (intraday)')) throw new Error('ledger context');
  let threw = false; try { guardHeld({ positions: [{ symbol: 'A' }, { symbol: 'B' }] }, { held: {}, money: { equity: 4000, buying_power: 500 } }); } catch { threw = true; }
  if (!threw) throw new Error('empty positions read while invested must stop');
  guardHeld({ positions: [{ symbol: 'A' }, { symbol: 'B' }] }, { held: {}, money: { equity: 4000, buying_power: 3990 } });   // all cash: really sold
  guardHeld({ positions: [{ symbol: 'A' }, { symbol: 'B' }] }, { held: { A: 1 }, money: { equity: 4000, buying_power: 500 } });
  console.log('ok   ledger: FIFO P/L per bot, append-only, CSV round trip; empty-positions read guard');
}

// taxes: Frontrunner sales in the set-aside; Form 8949-style export (account-level FIFO, wash flags, unknown basis)
{
  const { taxExport, frTaxRows } = await import('./ledger.mjs');
  const P = await import('./periodic.mjs');
  const R = (date, bot, side, sym, qty, px, id, pl = '') => ({ date_et: date, time_et: '15:47:00', bot, side, symbol: sym, quantity: String(qty), avg_price: String(px), order_id: id, realized_pl_usd: String(pl) });
  const rows = [R('2026-12-01', 'dip', 'buy', 'AAA', 2, 10, 'a1'), R('2026-12-01', 'frontrunner', 'buy', 'AAA', 1, 20, 'a2'), R('2026-12-02', 'dip', 'sell', 'AAA', 3, 15, 'a3'),
    R('2026-12-03', 'dip', 'buy', 'BBB', 1, 50, 'b1'), R('2026-12-04', 'dip', 'sell', 'BBB', 1, 40, 'b2'), R('2026-12-10', 'dip', 'buy', 'BBB', 1, 41, 'b3'),
    R('2026-12-05', 'dip', 'sell', 'ZZZ', 1, 9, 'z1'), R('2025-06-01', 'frontrunner', 'buy', 'CCC', 1, 100, 'c1'), R('2026-12-07', 'frontrunner', 'sell', 'CCC', 1, 130, 'c2', 30)];
  const T = taxExport(rows, 2026), by = Object.fromEntries(T.rows.map((r) => [r.order_id, r]));
  if (!(by.a3.cost_basis_usd === 40 && by.a3.gain_loss_usd === 5 && by.a3.date_acquired === '2026-12-01' && by.a3.bots === 'dip+frontrunner')) throw new Error('account FIFO across bots ' + JSON.stringify(by.a3));
  if (!(by.b2.gain_loss_usd === -10 && by.b2.possible_wash_sale === 'yes')) throw new Error('wash flag ' + JSON.stringify(by.b2));
  if (!(by.z1.cost_basis_usd === '' && by.z1.gain_loss_usd === '')) throw new Error('unknown basis blank');
  if (!(by.c2.term === 'long' && by.c2.gain_loss_usd === 30)) throw new Error('long term ' + JSON.stringify(by.c2));
  if (!(T.sum.gains === 5 && T.sum.losses === 10 && T.sum.wash === 10 && T.sum.unknown === 1 && T.sum.long === 30)) throw new Error('sums ' + JSON.stringify(T.sum));
  if (!T.csv.startsWith('description,date_acquired,date_sold,') || T.csv.trim().split('\n').length !== 5) throw new Error('csv');
  if (taxExport(rows, 2025).rows.length !== 0) throw new Error('year filter');
  const fr = frTaxRows(rows);
  if (!(fr.length === 3 && fr.find((x) => x.side === 'sell').pl === 30 && fr.find((x) => x.side === 'buy').pl === null)) throw new Error('fr tax rows');
  const tax = P.taxYTD({ ledger: [{ date: '2026-11-20', side: 'sell', symbol: 'X', pl: 100 }, ...fr], today: '2026-12-15', rate: 0.24 });
  if (!(tax.gains === 130 && tax.set_aside === 31.2)) throw new Error('set-aside includes Frontrunner ' + JSON.stringify(tax));
  console.log('ok   taxes: Frontrunner in the set-aside; 8949-style export (account FIFO, wash flags, long/short, unknown basis)');
}

// India momentum daily card numbers
{
  const { botRow, movers, cardData } = await import('../scripts/india-card.mjs');
  const st = { start: '2026-11-20', holdings: { A: 55000, B: 45000 }, history: [{ day: '2026-11-20', equity: 997000, nifty: 100 }, { day: '2026-12-01', equity: 1030000, nifty: 101 }, { day: '2026-12-02', equity: 1040300, nifty: 99 }],
    rebalances: [{ day: '2026-12-01', equity: 100000, hold: ['A', 'B'] }] };
  const r = botRow('Momentum', st);
  if (!(Math.abs(r.sincePct - 4.03) < 1e-9 && Math.abs(r.todayPct - 1) < 1e-9 && Math.abs(r.vsNiftyPct - 5.03) < 1e-9 && r.n === 2 && Math.abs(r.niftyTodayPct + 1.980198) < 1e-5)) throw new Error('botRow ' + JSON.stringify(r));
  const m = movers(st); if (!(m.rows[0].s === 'A' && Math.abs(m.rows[0].pct - 10) < 1e-9 && Math.abs(m.rows[1].pct + 10) < 1e-9)) throw new Error('movers');
  const D = cardData({ mom: st, mom200: st, alpha: null, alphaF: null }, '2026-12-02'); if (!(D.bots.length === 2 && D.date === '2026-12-02' && /January/.test(D.next[0]))) throw new Error('cardData');
  console.log('ok   India momentum daily card numbers');
}

// earnings filter: same windows as the backtest (reaction day in the last 5 / next 5 trading days), sources, fail-safe
{
  const { reactionIndex, windowReason, parseNasdaq, parseSec, earningsSkips } = await import('./earnings.mjs');
  const { dropEarnings } = await import('./live-dip.mjs');
  const { formatTradeAlert } = await import('./orders.mjs');
  const days = ['2026-11-20', '2026-11-23', '2026-11-24', '2026-11-25', '2026-11-27', '2026-11-30', '2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04', '2026-12-07', '2026-12-08', '2026-12-09'];
  if (reactionIndex(days, '2026-11-25', 'post') !== 4 || reactionIndex(days, '2026-11-26', 'pre') !== 4 || reactionIndex(days, '2026-11-25', 16 * 60) !== 4 || reactionIndex(days, '2026-11-25', 15 * 60) !== 3) throw new Error('reaction day');
  const W = (date, when) => windowReason(days, '2026-11-30', [{ date, when }]);
  if (!/^earnings due 12\/03 before the open/.test(W('2026-12-03', 'pre'))) throw new Error('HRL case: report 3 days after the buy must skip');   // Nov 30 buy, Dec 3 report
  if (W('2026-12-07', 'pre') === null) throw new Error('k=5 ahead must skip');
  if (W('2026-12-07', 'post') !== null || W('2026-12-08', 'pre') !== null) throw new Error('k=6 ahead must not skip');
  if (!/just out/.test(W('2026-11-23', 'pre') || '') || !/just out/.test(W('2026-11-20', 'post') || '')) throw new Error('k=-4 past must skip');   // Nov 20 after the close reacts Nov 23
  if (W('2026-11-20', 'pre') !== null) throw new Error('k=-5 past must not skip');
  if (!/just out/.test(W('2026-11-30', 'pre') || '')) throw new Error('reported this morning = the dip is the news');
  if (!/due 11\/30 after/.test(W('2026-11-30', 'post') || '')) throw new Error('reports tonight -> ahead');
  if (W('2026-12-08', 'unknown') !== null || W('2026-12-07', 'unknown') === null) throw new Error('unknown time: earliest of pre/post');
  const nq = parseNasdaq({ data: { rows: [{ symbol: 'HRL', time: 'time-pre-market' }, { symbol: 'BF.B', time: 'time-after-hours' }, { symbol: 'X', time: 'time-not-supplied' }] } });
  if (JSON.stringify(nq) !== JSON.stringify([['HRL', 'pre'], ['BF.B', 'post'], ['X', 'unknown']])) throw new Error('nasdaq parse ' + JSON.stringify(nq));
  if (parseNasdaq({ data: { rows: null } }).length !== 0) throw new Error('empty day');
  const sec = parseSec({ filings: { recent: { form: ['8-K', '8-K', '10-Q', '8-K/A'], items: ['2.02,9.01', '5.07', '', '2.02'], acceptanceDateTime: ['2026-12-03T06:31:00.000Z', '2026-12-02T16:00:00.000Z', '2026-12-01T08:00:00.000Z', '2026-11-01T17:00:00.000Z'], filingDate: ['2026-12-03', '2026-12-02', '2026-12-01', '2026-11-01'] } } }, '2026-11-10');
  if (!(sec.length === 1 && sec[0].date === '2026-12-03' && sec[0].when === 391)) throw new Error('sec parse ' + JSON.stringify(sec));
  // end to end with fake sources
  const resp = (ok, body) => ({ ok, status: ok ? 200 : 403, json: async () => body });
  const fNasdaq = async (url) => resp(true, { data: { rows: /date=2026-12-03/.test(url) ? [{ symbol: 'HRL', time: 'time-pre-market' }] : [] } });
  const R = await earningsSkips({ symbols: ['HRL', 'GDDY'], today: '2026-11-30', allDays: days, f: fNasdaq, now: Date.parse('2026-11-30T20:00:00Z') });
  if (!(R.ok && /due 12\/03/.test(R.skip.HRL) && !R.skip.GDDY && R.status.sec.startsWith('off'))) throw new Error('end to end ' + JSON.stringify(R));
  const down = await earningsSkips({ symbols: ['HRL'], today: '2026-11-30', allDays: days, f: async () => resp(false, {}), now: Date.parse('2026-11-30T20:00:00Z') });
  if (!(down.ok === false && Object.keys(down.skip).length === 0 && /^down/.test(down.status.calendar))) throw new Error('no data -> skip nothing, not ok ' + JSON.stringify(down));
  const fSec = async (url) => /company_tickers/.test(url) ? resp(true, { 0: { ticker: 'HRL', cik_str: 48465 } }) : /submissions/.test(url)
    ? resp(true, { filings: { recent: { form: ['8-K'], items: ['2.02'], acceptanceDateTime: ['2026-11-26T07:00:00.000Z'], filingDate: ['2026-11-26'] } } }) : resp(false, {});
  const S2 = await earningsSkips({ symbols: ['HRL'], today: '2026-11-30', allDays: days, f: fSec, ua: 'test x@y.z', now: Date.parse('2026-11-30T20:00:00Z') });
  if (!(S2.ok && /just out \(11\/26, SEC 8-K\)/.test(S2.skip.HRL || '') && /^down/.test(S2.status.calendar))) throw new Error('SEC alone works ' + JSON.stringify(S2));
  const sc = dropEarnings({ HRL: -0.12, GDDY: -0.1 }, { HRL: 'x' }); if (Object.keys(sc).join() !== 'GDDY') throw new Error('drop');
  const A = formatTradeAlert({ mode: 'live', today: '2026-11-30', time: '15:47', planBuys: ['GDDY'], frac: {}, prices: {}, signals: [['HRL', -0.12], ['GDDY', -0.1]], earnSkip: { HRL: 'earnings due 12/03 before the open' },
    keep: [], orders: [{ side: 'buy', symbol: 'GDDY', dollars: 400, why: 'dip' }], placed: [{ side: 'buy', symbol: 'GDDY', dollars: 400, why: 'dip' }], failed: [], skipped: [], account: 4000, slots: 10 });
  const hr = A.data.picked.find((p) => p.symbol === 'HRL');
  if (!(hr && hr.decision === 'skip: earnings due 12/03 before the open' && A.body.includes('HRL') && A.body.includes('earnings due 12/03'))) throw new Error('card shows the earnings skip ' + JSON.stringify(hr));
  console.log('ok   earnings filter: backtest windows (-4..+5 trading days), HRL case, Nasdaq/SEC parsing, no data -> no skip');
}
// Dec 3: execution cost (fill vs the price the bot decided on), the 3:47 -> close move, bid/ask, 100-trade progress
{
  const { fillStats, execText, fillsText } = await import('./fills.mjs');
  const { parseBidAsk } = await import('./rh-data.mjs');
  const { decidedPrices } = await import('./live-dip.mjs');
  const { fillReport, reportSvg } = await import('./report.mjs');
  const ba = parseBidAsk({ results: [{ symbol: 'AMD', bid_price: '99.98', ask_price: '100.02', last_trade_price: '100' }, { symbol: 'X', bid_price: '5', ask_price: '4' }, { quote: { symbol: 'Q', bid_price: '0', ask_price: '1' } }] });
  if (JSON.stringify(ba) !== JSON.stringify({ AMD: { bid: 99.98, ask: 100.02 } })) throw new Error('bid/ask parse ' + JSON.stringify(ba));
  const state = { history: [{ today: '2026-11-20', prices_at_order: { AMD: 100 }, placed: [{ symbol: 'AMD', side: 'buy' }] }],
    intraday: [{ today: '2026-11-24', placed: [{ symbol: 'AMD', side: 'sell', seen_px: 110, bid: 109.9, ask: 110.1 }] }] };
  const dp = decidedPrices(state);
  if (!(dp['2026-11-20:AMD:buy:close'].px === 100 && dp['2026-11-24:AMD:sell:check'].px === 110)) throw new Error('decided prices ' + JSON.stringify(dp));
  const verify = [{ today: '2026-11-20', fills: [{ symbol: 'AMD', side: 'buy', price: 100.2, run: 'close', close: 101, vs_close_pct: -0.792 }, { symbol: 'IEF', side: 'buy', price: 95, run: 'close', close: 95 }] },
    { today: '2026-11-24', fills: [{ symbol: 'AMD', side: 'sell', price: 109.89, run: 'check', seen: 110, vs_seen_pct: 0.1 }] }];
  const S = fillStats(verify, {}, (s) => s === 'IEF', dp), E = S.exec;
  if (!(E.buys.avg === 0.2 && E.sells.avg === 0.1 && E.round_trip_pct === 0.3 && E.verdict === 'between live-like and realistic' && E.trades_done === 1)) throw new Error('exec ' + JSON.stringify(E));
  if (!(E.move_347_close.buys.avg === 1 && E.move_347_close.all.n === 1)) throw new Error('3:47 -> close move ' + JSON.stringify(E.move_347_close));
  if (!(E.spread.n === 1 && Math.abs(E.spread.avg - 0.182) < 0.001 && E.vs_mid.avg === 0.1)) throw new Error('spread / vs mid ' + JSON.stringify([E.spread, E.vs_mid]));
  const T = fillsText(S);
  if (!(/Round trip: \+0\.30% -> between live-like and realistic/.test(T) && /Progress: 1 of 100 completed dip trades/.test(T) && /3:47 -> close move \(not a cost\): buys \+1\.00% \(1\)/.test(T))) throw new Error('text\n' + T);
  const cheap = fillStats([{ today: 'd', fills: [{ symbol: 'A', side: 'buy', price: 99.99, run: 'close', decided: 100 }, { symbol: 'A', side: 'sell', price: 105, run: 'close', decided: 105 }] }]).exec;
  if (cheap.verdict !== 'live-like (expected) column') throw new Error('better than the backtest -> live-like ' + JSON.stringify(cheap));
  if (execText(null).length !== 0 || fillStats([]).exec.round_trip_pct !== null) throw new Error('no data');
  const R = fillReport({ today: '2026-12-03', orders: [], todayFills: [], isParking: () => false, equity: 4000, prevEquity: 3990, vsClosePct: -0.7, vsSeenPct: 0, execPct: 0.031, moveToClosePct: 0.45, etfs: [], holding: [] });
  const svg = reportSvg(R);
  if (!(svg.includes('Fill cost vs decision price: +0.03%') && svg.includes('3:47 to close move: +0.45%'))) throw new Error('report line');
  const R0 = fillReport({ today: '2026-12-03', orders: [], todayFills: [], isParking: () => false, equity: 4000, prevEquity: 3990, vsClosePct: -0.7, etfs: [], holding: [] });
  if (!reportSvg(R0).includes('Fill quality: 3:47 orders -0.70% vs the close')) throw new Error('old line kept when no decision price');
  console.log('ok   fill cost: execution vs decision price, 3:47 -> close move, bid/ask spread, verdict column, 100-trade progress');
}
