#!/usr/bin/env node
// LIVE dip strategy on Robinhood's official agentic-trading MCP. Runs on the Oracle VM from systemd timers.
// The strategy code (scripts/paper-dip.mjs: gatherSignals + decide) picks every order, exactly like the backtest and the
// Alpaca paper bot. This file only checks limits, places that exact list through Robinhood's MCP tools, and verifies it.
// No AI picks stocks or sizes orders. Not financial advice.
//
// Commands:  login | doctor | health | deposit <amount> [date] | trade | preview (today's plan, nothing placed or saved) | intraday | preview-intraday | verify | status | halt | resume
// Config (env, from ~/.sentinel-live/config.env):
//   LIVE_MODE=dry|live (default dry)   RH_ACCOUNT=<agentic account number>   APCA_API_KEY_ID / APCA_API_SECRET_KEY (market data)
//   NTFY_TOPIC=<topic> [NTFY_URL=https://ntfy.sh]   HC_PING_URL=<healthchecks.io ping url, optional>
//   MAX_ORDER_USD (default 20% of account)   MAX_DRAWDOWN=0.35   EQUITY_CAP=<only trade this much of the account, optional>
//   LIVE_STRATEGY=v1|v3|v32 (default v1). v3 = paper bot 10 rules: + ETF dips in free slots + IEF bonds instead of cash when SPY is weak.
//     v32 = v3 at 3:47 pm + the 'intraday' command every 15 min (10:00 ET to 20 min before the close): sell at +5% if held >= 1 day, buy new dips.
//   EXECUTOR=direct|claude (default direct). claude = every Robinhood call goes through official Claude Code + Robinhood MCP
//     (CLAUDE_BIN, CLAUDE_MCP_SERVER=robinhood); our code still decides the orders and checks each call Claude makes.
import { fillStats, fillsText } from './fills.mjs';
import { readFileSync, writeFileSync, existsSync, mkdirSync, openSync, closeSync, unlinkSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { gatherSignals, decide, PAPER, DATA, SLOTS, BOND, bondParkSymbol, ETF_DIP_LIST, WEIGHT, BUFFER, EXIT_MA, MAX_HOLD, ETF_MAX_HOLD } from '../scripts/paper-dip.mjs';
import { V32 } from '../scripts/paper-v32.mjs';
import { POOL } from '../scripts/clear-leader.mjs';
import { HOME, connect, call, login, ensureFresh, tokenSecondsLeft, AuthRequired } from './rh-client.mjs';
import { readPositions, readOrders, readMoney, readAvgPrices, buildOrderArgs, planToOrders, checkLimits, fitBuys, formatTradeAlert, applySleeve } from './orders.mjs';
import { claudeClient, UnexpectedAction } from './claude-exec.mjs';
import { fillReport, reportText, reportTitle, reportSvg, reportPng, ordersSvg, category, weeklySvg, monthlySvg, watchSvg, alertSvg, targetsSvg } from './report.mjs';
import { addToLedger, backfillLedger, mergeLedger, weeklyData, monthlyData, weekKey, monthKey, snapFlow, taxYTD } from './periodic.mjs';
import { watchRows, etfRows } from '../scripts/dip-watch.mjs';
import { recordLosses, washBlocked } from './wash.mjs';
import { writeLedger, ledgerPaths, loadLedger, frTaxRows, taxExport } from './ledger.mjs';
import { earningsSkips } from './earnings.mjs';
import { gatherSignalsRH, compareSignals, shadowAlert, parseBidAsk } from './rh-data.mjs';

// Read ~/.sentinel-live/config.env ourselves. systemd's EnvironmentFile keeps inline "# comments" as part of the value
// (e.g. MAX_DRAWDOWN="0.35   # ..." would silently disable the breaker), so the file always wins, comments stripped.
export function parseConfig(text) {
  const out = {};
  for (const raw of String(text).split('\n')) {
    const line = raw.trim(); if (!line || line.startsWith('#')) continue;
    const m = line.match(/^([A-Z_][A-Z0-9_]*)=(.*)$/); if (!m) continue;
    let v = m[2].trim();
    if (/^["']/.test(v)) { const q = v[0], end = v.indexOf(q, 1); v = end > 0 ? v.slice(1, end) : v.slice(1); } else v = v.replace(/(^|\s+)#.*$/, '').trim();
    out[m[1]] = v;
  }
  return out;
}
const CFG = join(HOME, 'config.env');
if (existsSync(CFG)) Object.assign(process.env, parseConfig(readFileSync(CFG, 'utf8')));
const E = process.env; const ROTH = E.ACCOUNT_TYPE === 'roth'; let MODE = E.LIVE_MODE === 'live' ? 'live' : 'dry'; const STRAT = ['v3', 'v32'].includes(E.LIVE_STRATEGY) ? E.LIVE_STRATEGY : 'v1';
const STATE = join(HOME, 'dip-state.json'), HALT = join(HOME, 'HALT'), TOOLS = join(HOME, 'tools.json'), LOCK = join(HOME, 'run.lock');
mkdirSync(HOME, { recursive: true, mode: 0o700 });
const loadState = () => (existsSync(STATE) ? JSON.parse(readFileSync(STATE, 'utf8')) : { positions: [], history: [] });
const saveState = (s) => writeFileSync(STATE, JSON.stringify(s, null, 1));
const ny = (d = new Date()) => { const p = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' }).formatToParts(d).map((x) => [x.type, x.value])); return { date: `${p.year}-${p.month}-${p.day}`, min: +p.hour * 60 + +p.minute + +p.second / 60, hm: `${p.hour}:${p.minute}` }; };

// ---- alerts ----
// Every alert goes out as a Sentinel image card (like the weekly/daily reports) with a one-line text; plain text only if the image
// can't be made or sent (plain: true), or when NTFY_IMAGES=0 in config.env.
export async function notify(title, body, { priority = 3, tags = '', plain = false } = {}) {
  if (!plain && E.NTFY_TOPIC && E.NTFY_IMAGES !== '0') {
    const n = ny(), png = await reportPng(alertSvg({ title, body, priority, when: `${dateLabel(n.date)} · ${n.hm} ET` })).catch(() => null);
    if (png) return notifyImage(title, png, alertLine(body), body, { priority, tags });
  }
  console.log(`[alert p${priority}] ${title}\n${body}`);
  if (!E.NTFY_TOPIC) { console.error('ntfy skipped: NTFY_TOPIC is empty in config.env'); return; }
  // headers must be plain ASCII (a stray symbol in the title makes fetch throw); a non-200 reply used to be ignored silently
  const headers = { Title: String(title).replace(/[^\x20-\x7E]/g, '-'), Priority: String(priority), Tags: tags };
  for (let i = 1; i <= 3; i++) {
    try {
      const r = await fetch(`${E.NTFY_URL || 'https://ntfy.sh'}/${E.NTFY_TOPIC}`, { method: 'POST', body: String(body).slice(0, 3800), headers, signal: AbortSignal.timeout(15000) });
      if (r.ok) return;
      console.error(`ntfy failed (try ${i}): HTTP ${r.status} ${(await r.text()).slice(0, 200)}`);
    } catch (e) { console.error(`ntfy failed (try ${i}):`, e.message); }
    if (i < 3) await new Promise((res) => setTimeout(res, 5000 * i));
  }
}
// Image attachment (PUT + Filename); the one-line message goes in a header, so ASCII only. Falls back to a text alert.
export const sampleReport = () => fillReport({ today: '2026-11-27', isParking: (sym) => sym === 'IEF', equity: 102.65, prevEquity: 101.69, vsClosePct: -0.027, etfs: ['XLE'],
  whyOf: (sym, side) => ({ 'CRWD:sell': 'target +5% (now +5.1%)', 'AMD:sell': 'bounced above 5-day average', 'CRWD:buy': 'dip -13.57% (intraday)', 'ANET:buy': 'dip -11.33% (intraday)' })[sym + ':' + side] || '',
  holding: [{ symbol: 'CRWD', buy: 215.29, now: 217.2, pct: (217.2 / 215.29 - 1) * 100, day: 0 }, { symbol: 'ANET', buy: 170.4, now: 174.73, pct: (174.73 / 170.4 - 1) * 100, day: 0 }],
  orders: [{ symbol: 'AMD', side: 'buy', state: 'filled', avg_price: 398.2, filled_qty: 0.025, created_at: '2026-11-20T20:47:00Z' }, { symbol: 'CRWD', side: 'buy', state: 'filled', avg_price: 204.39, filled_qty: 0.049562, created_at: '2026-11-25T15:00:00Z' }],
  todayFills: [{ symbol: 'CRWD', side: 'sell', state: 'filled', avg_price: 214.6, filled_qty: 0.049562, created_at: '2026-11-27T16:00:00Z' }, { symbol: 'CRWD', side: 'buy', state: 'filled', avg_price: 215.29, filled_qty: 0.047611, created_at: '2026-11-27T16:15:00Z' },
    { symbol: 'ANET', side: 'buy', state: 'filled', avg_price: 170.4, filled_qty: 0.0598, created_at: '2026-11-27T15:30:00Z' }, { symbol: 'AMD', side: 'sell', state: 'filled', avg_price: 415.7, filled_qty: 0.025, created_at: '2026-11-27T17:47:00Z' },
    { symbol: 'IEF', side: 'buy', state: 'filled', avg_price: 91.71, filled_qty: 0.0937, created_at: '2026-11-27T16:01:00Z' }, { symbol: 'IEF', side: 'sell', state: 'filled', avg_price: 91.69, filled_qty: 0.08956, created_at: '2026-11-27T16:14:00Z' }] });
export const sampleOrders = () => formatTradeAlert({ mode: 'live', today: '2026-11-27', time: '12:47', planBuys: ['WST'], frac: {}, prices: { WST: 361 }, spy5: 0.013, moves: { WST: -0.092, CRWD: -0.122 }, signals: [['WST', -0.105], ['CRWD', -0.135]],
  keep: [{ symbol: 'CRWD' }, { symbol: 'ANET' }], orders: [{ symbol: 'AMD', side: 'sell', shares: 0.025, why: 'bounced above 5-day average' }, { symbol: 'IEF', side: 'sell', shares: 0.11, why: 'parking: fund dip buys' }, { symbol: 'WST', side: 'buy', dollars: 10.2, why: 'dip -10.5%' }],
  placed: [{ symbol: 'AMD', side: 'sell', shares: 0.025, state: 'queued' }, { symbol: 'IEF', side: 'sell', shares: 0.11, state: 'queued' }, { symbol: 'WST', side: 'buy', dollars: 10.2, state: 'queued' }], failed: [], skipped: [], park: 'IEF', account: 102.4, buyingPower: 0.8, slots: 10, heavyVolume: [], etfs: ['XLE'] });
export async function notifyImage(title, png, line, fallbackBody, { priority = 3, tags = '' } = {}) {
  if (!png || !E.NTFY_TOPIC) return notify(title, fallbackBody, { priority, tags, plain: true });
  const headers = { Title: String(title).replace(/[^\x20-\x7E]/g, '-'), Message: String(line).replace(/[^\x20-\x7E]/g, '-').slice(0, 900), Filename: 'trades.png', Priority: String(priority), Tags: tags };
  for (let i = 1; i <= 3; i++) {
    try {
      const r = await fetch(`${E.NTFY_URL || 'https://ntfy.sh'}/${E.NTFY_TOPIC}`, { method: 'PUT', body: png, headers, signal: AbortSignal.timeout(20000) });
      if (r.ok) { console.log(`[alert p${priority}] ${title} (table image)\n${fallbackBody}`); return; }
      console.error(`ntfy image failed (try ${i}): HTTP ${r.status} ${(await r.text()).slice(0, 200)}`);
    } catch (e) { console.error(`ntfy image failed (try ${i}):`, e.message); }
    if (i < 3) await new Promise((res) => setTimeout(res, 5000 * i));
  }
  return notify(title, fallbackBody, { priority, tags, plain: true });
}
/** first meaningful line of an alert body, for the phone's text preview */
export const alertLine = (body) => (String(body ?? '').split('\n').map((l) => l.trim()).find(Boolean) || 'see image').slice(0, 300);
const dateLabel = (d) => new Date(d + 'T12:00:00Z').toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' });
// wash-sale guard (see wash.mjs): Roth bot drops buys of stocks the regular account sold at a loss in the last 31 days
export function dropWashBuys(orders, blocked, log) {
  if (!blocked?.size) return orders;
  const skip = orders.filter((o) => o.side === 'buy' && blocked.has(o.symbol));
  if (skip.length && log) log.skipped_wash_sale = skip.map((o) => `${o.symbol} (loss sale ${blocked.get(o.symbol)} in the regular account)`);
  return orders.filter((o) => !skip.includes(o));
}
// regular account: write down sells placed below the average cost (estimate; 'verify' replaces it with the real result)
const noteLossSells = (placed, prices, avg, today) => { if (ROTH || MODE !== 'live') return; try { recordLosses(placed.filter((o) => o.side === 'sell' && !o.dry && avg[o.symbol] > 0 && prices[o.symbol] > 0 && prices[o.symbol] < avg[o.symbol]).map((o) => ({ symbol: o.symbol, date: today, est: true })), today); } catch (e) { console.error('loss note:', e.message); } };
const ping = async (suffix = '', url = E.HC_PING_URL) => { if (url) try { await fetch(url + suffix, { method: 'POST', signal: AbortSignal.timeout(10000) }); } catch {} };

// ---- one run at a time (a slow run must never overlap the backup run and double-trade) ----
function lock() {
  try { if (existsSync(LOCK) && Date.now() - statSync(LOCK).mtimeMs > 30 * 60e3) unlinkSync(LOCK); } catch {}
  try { closeSync(openSync(LOCK, 'wx')); return true; } catch { return false; }
}
const unlock = () => { try { unlinkSync(LOCK); } catch {} };

// ---- Alpaca (market data + market calendar only; no Alpaca orders here) ----
const H = { 'APCA-API-KEY-ID': E.APCA_API_KEY_ID, 'APCA-API-SECRET-KEY': E.APCA_API_SECRET_KEY };
const api = async (base, path) => { const r = await fetch(base + path, { headers: H }); const t = await r.text(); if (!r.ok) throw new Error(`${r.status} ${path.split('?')[0]}: ${t.slice(0, 200)}`); return t ? JSON.parse(t) : null; };
// Market calendar; also remembers each day's real closing time (half days close at 13:00 ET).
const closeMins = {};
const tradingDays = async (today) => (await api(PAPER, `/v2/calendar?start=${new Date(Date.now() - 400 * 86400e3).toISOString().slice(0, 10)}&end=${today}`)).map((c) => { const [hh, mm] = String(c.close || '16:00').split(':'); closeMins[c.date] = +hh * 60 + +mm; return c.date; });
const tradingDaysAhead = async (today) => (await api(PAPER, `/v2/calendar?start=${new Date(Date.parse(today + 'T12:00:00Z') + 86400e3).toISOString().slice(0, 10)}&end=${new Date(Date.parse(today + 'T12:00:00Z') + 21 * 86400e3).toISOString().slice(0, 10)}`)).map((c) => c.date);
// Earnings filter (Dec 3): drop dips whose earnings reaction day is within the last 5 / next 5 trading days (live/earnings.mjs).
// EARNINGS_FILTER=0 in config.env turns it off. If no data source answers, nothing is skipped and one alert goes out that day.
export function dropEarnings(scores, skip) { return Object.fromEntries(Object.entries(scores || {}).filter(([s]) => !skip[s])); }
async function earnFilter(state, today, days, symbols) {
  if (E.EARNINGS_FILTER === '0' || !symbols.length) return { skip: {}, status: { off: E.EARNINGS_FILTER === '0' } };
  try {
    const allDays = [...days, ...(await tradingDaysAhead(today))];
    const r = await earningsSkips({ symbols, today, allDays, home: HOME, ua: E.SEC_USER_AGENT || '' });
    if (!r.ok && state.earn_alert_day !== today) { state.earn_alert_day = today; await notify('Dip bot: earnings filter has no data today', `Neither the earnings calendar nor SEC answered (${r.status.calendar}; SEC ${r.status.sec}). Dips are bought without the earnings check until it works again.`, { priority: 3 }); }
    return r;
  } catch (e) {
    if (state.earn_alert_day !== today) { state.earn_alert_day = today; await notify('Dip bot: earnings filter error', `${e.message}. Dips are bought without the earnings check today.`, { priority: 3 }); }
    return { skip: {}, status: { error: e.message } };
  }
}

// Trade window relative to the day's close: start 13 min before, last order 1.25 min before (3:47-3:58:45 on a normal day).
export const tradeWindow = (closeMin = 960) => ({ start: closeMin - 13, end: closeMin - 2, cutoff: closeMin - 1.25 });
const fmtMin = (m) => `${Math.floor(m / 60)}:${String(Math.floor(m % 60)).padStart(2, '0')}`;

// ---- Robinhood helpers (argument names come from the tools' own schemas) ----
let toolMap = {};
// Dec 3: bid/ask at decision time (read-only quote, capped at 6 s; any problem -> {} and trading goes on unchanged)
async function quotesFor(client, syms) {
  if (!syms.length || !toolMap.get_equity_quotes) return {};
  try { return parseBidAsk(await Promise.race([call(client, 'get_equity_quotes', { symbols: [...new Set(syms)] }), new Promise((_, rej) => setTimeout(() => rej(new Error('quote timeout')), 6000))])); }
  catch { return {}; }
}
const EXECUTOR = E.EXECUTOR === 'claude' ? 'claude' : 'direct';
const reloginHint = () => (EXECUTOR === 'claude' ? 'On the VM run: claude, then /mcp, select robinhood, re-authenticate' : 'On the VM run: node live-dip.mjs login');
async function rh() {
  if (!/^\w{5,20}$/.test(E.RH_ACCOUNT || '')) throw new Error('RH_ACCOUNT is missing or invalid in ~/.sentinel-live/config.env (the MCP account number)');
  let client, fresh;
  if (EXECUTOR === 'claude') { client = claudeClient({ toolsFile: TOOLS }); fresh = { executor: 'claude' }; }
  else { fresh = await ensureFresh(); ({ client } = await connect()); }
  const { tools } = await client.listTools();
  toolMap = Object.fromEntries(tools.map((t) => [t.name, t]));
  for (const need of ['get_portfolio', 'get_equity_positions', 'get_equity_orders', 'place_equity_order']) if (!toolMap[need]) throw new Error(`Robinhood tool ${need} not available (tools changed?)`);
  return { client, fresh };
}
const acctArgs = (name, extra = {}) => { const p = toolMap[name]?.inputSchema?.properties || {}; const k = Object.keys(p).find((x) => /account/i.test(x)); return { ...(k && E.RH_ACCOUNT ? { [k]: E.RH_ACCOUNT } : {}), ...extra }; };
const SLEEVE = join(HOME, 'sleeve.json');   // part of the account owned by another strategy (see applySleeve)
export const loadSleeve = () => { try { return existsSync(SLEEVE) ? JSON.parse(readFileSync(SLEEVE, 'utf8')) : null; } catch (e) { throw new Error('sleeve.json is unreadable: ' + e.message); } };
// a Robinhood reply with no positions at all while the account is mostly invested is a read glitch, not a sale:
// stop instead of forgetting the bot's positions (they would never be sold by the rules again)
export function guardHeld(state, r) {
  const eq = r.money?.equity, cash = r.money?.buying_power;
  if ((state.positions || []).length >= 2 && !Object.keys(r.held || {}).length && eq > 0 && cash != null && eq - cash > 0.25 * eq)
    throw new Error(`Robinhood listed no positions, but $${(eq - cash).toFixed(0)} of the account is invested: read glitch, nothing changed. Try again later.`);
}
// who placed each order (for the ledger): the dip bot's own records, the Frontrunner slice's order ids, else 'other'
export function ledgerContext(state, sleeve) {
  const by = new Map();
  for (const h of state.history || []) for (const p of h.placed || []) for (const id of [p.id, ...(p.ids || [])].filter(Boolean)) by.set(String(id), { bot: 'dip', why: p.why || '', run: 'close' });
  for (const x of state.intraday || []) for (const p of x.placed || []) for (const id of [p.id, ...(p.ids || [])].filter(Boolean)) by.set(String(id), { bot: 'dip', why: p.why || '', run: 'check' });
  for (const id of sleeve?.order_ids || []) by.set(String(id), { bot: 'frontrunner', why: 'Frontrunner rebalance', run: 'frontrunner' });
  const g = (o) => by.get(String(o.id));
  return { botOf: (o) => g(o)?.bot || 'other', whyOf: (o) => g(o)?.why || '', runOf: (o) => g(o)?.run || '' };
}
const rhRead = async (client) => {
  const [pf, pos, ord] = await Promise.all([call(client, 'get_portfolio', acctArgs('get_portfolio')), call(client, 'get_equity_positions', acctArgs('get_equity_positions')), call(client, 'get_equity_orders', acctArgs('get_equity_orders'))]);
  return applySleeve({ money: readMoney(pf), held: readPositions(pos), orders: readOrders(ord), raw: { pf, pos, ord } }, loadSleeve());
};
// Robinhood's own answer on fractional shares: true / false when it says so, undefined when unclear or the check failed
// (an order Robinhood can't take is simply rejected, so "unknown" is tried as fractional rather than silently dropped).
export function readFractional(reply) {
  // Only the regular-hours field counts: "extended_hours_fractional_tradability" is about after-hours orders, and the bot
  // trades at ~3:47 pm (Robinhood: fractional / dollar orders place only in regular hours anyway).
  let ans;
  const walk = (x) => {
    if (ans !== undefined || x == null || typeof x !== 'object') return;
    if (Array.isArray(x)) return x.forEach(walk);
    for (const [k, v] of Object.entries(x)) {
      const key = k.toLowerCase();
      if (key === 'fractional_tradability' && typeof v === 'string') { ans = v.toLowerCase() === 'tradable'; return; }
      if (/^(is_)?fractional(ly)?_(tradable|tradability|enabled)$/.test(key) && typeof v === 'boolean') { ans = v; return; }
    }
    for (const v of Object.values(x)) walk(v);
  };
  walk(typeof reply === 'string' ? (() => { try { return JSON.parse(reply); } catch { return null; } })() : reply);
  return ans;
}
async function tradabilityRaw(client, s) {
  const p = toolMap.get_equity_tradability.inputSchema?.properties || {}, k = Object.keys(p).find((x) => /symbol/i.test(x)) || 'symbols';
  return call(client, 'get_equity_tradability', acctArgs('get_equity_tradability', { [k]: p[k]?.type === 'array' ? [s] : s }));
}
const FRAC_RAW = {};
async function fractionalMap(client, syms) {
  const out = {};
  if (!toolMap.get_equity_tradability) return out;
  for (const s of syms) {
    try { const r = await tradabilityRaw(client, s); FRAC_RAW[s] = JSON.stringify(r).slice(0, 600); out[s] = readFractional(r); }
    catch (e) { FRAC_RAW[s] = 'check failed: ' + String(e?.message || e).slice(0, 200); out[s] = undefined; }
  }
  return out;
}
async function cmdTradable() {
  const syms = process.argv.slice(3).map((x) => x.toUpperCase());
  if (!syms.length) return console.log('usage: node live-dip.mjs tradable MRNA GPN');
  const { client } = await rh();
  for (const s of syms) {
    try { const r = await tradabilityRaw(client, s); console.log(s, '-> fractional:', readFractional(r), '\n', JSON.stringify(r, null, 1).slice(0, 1500)); }
    catch (e) { console.log(s, '-> check failed:', e?.message || e); }
  }
}

// ---- commands ----
async function cmdDoctor() {
  if (EXECUTOR === 'claude' && existsSync(TOOLS)) unlinkSync(TOOLS);
  const { client, fresh } = await rh();
  const tools = Object.values(toolMap).map((t) => ({ name: t.name, description: t.description?.slice(0, 200), inputSchema: t.inputSchema }));
  writeFileSync(TOOLS, JSON.stringify(tools, null, 1));
  const accts = await call(client, 'get_accounts', {});
  const r = await rhRead(client);
  const test = buildOrderArgs(toolMap.place_equity_order, { symbol: 'SPY', side: 'buy', dollars: 5 }, E.RH_ACCOUNT);
  const test2 = buildOrderArgs(toolMap.place_equity_order, { symbol: 'SPY', side: 'sell', shares: 0.01 }, E.RH_ACCOUNT);
  const mask = (o) => JSON.parse(JSON.stringify(o).replace(/\d{6,}/g, (m) => '…' + m.slice(-4)));
  console.log(JSON.stringify({ mode: MODE, executor: EXECUTOR, token: fresh, tools: tools.length, saved_schemas: TOOLS, place_equity_order_schema: toolMap.place_equity_order.inputSchema, dollar_order_mapping: mask(test), share_order_mapping: mask(test2),
    accounts: JSON.stringify(accts).replace(/\d{6,}/g, (m) => '…' + m.slice(-4)).slice(0, 1500), money: r.money, positions: r.held, open_or_recent_orders: r.orders.slice(0, 5) }, null, 1));
  console.log('\nSend Claude the "place_equity_order_schema" and both "mapping" lines above (no balances needed).');
}

async function cmdHealth() {
  const problems = [];
  try {
    const { client, fresh } = await rh(); const r = await rhRead(client);
    if (!(r.money.equity > 0)) problems.push('could not read account value');
    const hrs = Math.round((tokenSecondsLeft() || 0) / 3600);
    if (existsSync(HALT)) problems.push('bot is HALTED: ' + readFileSync(HALT, 'utf8').slice(0, 200));
    if (problems.length) { await notify('Dip bot: needs attention', problems.join('\n'), { priority: 4, tags: 'warning' }); await ping('/fail'); }
    else { await ping(); console.log(JSON.stringify({ ok: true, mode: MODE, equity: r.money.equity, buying_power: r.money.buying_power, token_hours_left: hrs, refreshed: fresh.refreshed, ...(r.sleeve ? { reserved_for: r.sleeve.name, reserved_value: r.sleeve.value, reserved_cash: r.sleeve.cash } : {}) })); }
  } catch (e) {
    const auth = e instanceof AuthRequired || /401|unauthor|authenticat|sign.?in again|re-?auth|expired token/i.test(String(e.message));
    await notify(auth ? 'Dip bot: Robinhood login expired' : 'Dip bot: health check failed', auth ? reloginHint() + ' (takes 1 minute). No trades until then.' : String(e.message).slice(0, 500), { priority: 5, tags: 'rotating_light' });
    await ping('/fail'); process.exitCode = 1;
  }
}

// Dec 7 2026: `node live-dip.mjs exit SYM` sells one dip position at the bot's next run (15-minute check or 3:47 run) through the bot's
// own order path, so the after-close check knows the order (a sale in the Robinhood app would halt the bot as an unknown order).
// A position bought today waits for the next trading day, unless Sai asks for a same-day sale with `exit SYM now` (valid that day only).
// `exit SYM cancel` undoes it.
export function exitOrders(state, today, held, already = []) {
  const want = new Set(state.exit_now || []), sameDay = state.exit_same_day || {};
  return (state.positions || []).filter((p) => want.has(p.symbol) && held[p.symbol] > 0 && p.entry_date && (p.entry_date < today || sameDay[p.symbol] === today) && !already.some((o) => o.side === 'sell' && o.symbol === p.symbol))
    .map((p) => ({ symbol: p.symbol, side: 'sell', shares: held[p.symbol], why: 'exit by hand' }));
}
const keepExits = (state) => {
  const has = (s) => (state.positions || []).some((p) => p.symbol === s);
  if (state.exit_now) state.exit_now = state.exit_now.filter(has);
  if (state.exit_same_day) state.exit_same_day = Object.fromEntries(Object.entries(state.exit_same_day).filter(([s]) => has(s)));
};
function cmdExit() {
  const sym = String(process.argv[3] || '').toUpperCase(), cancel = process.argv[4] === 'cancel', now = process.argv[4] === 'now';
  if (!/^[A-Z.]{1,6}$/.test(sym)) return console.log('usage: node live-dip.mjs exit SYMBOL [now]   (now = allow a same-day sale; undo: node live-dip.mjs exit SYMBOL cancel)');
  if (!lock()) { process.exitCode = 1; return console.log('a bot run is in progress right now: try again in a minute'); }
  try {
    const state = loadState(), p = state.positions.find((x) => x.symbol === sym), list = new Set(state.exit_now || []);
    if (cancel) { list.delete(sym); state.exit_now = [...list]; if (state.exit_same_day) delete state.exit_same_day[sym]; saveState(state); return console.log(`${sym}: exit cancelled, the normal rules apply again`); }
    if (!p) { process.exitCode = 1; return console.log(`${sym} is not one of the bot's dip positions (${state.positions.map((x) => x.symbol).join(', ') || 'none'}). Nothing changed.`); }
    const today = ny().date;
    list.add(sym); state.exit_now = [...list];
    if (now && p.entry_date >= today) {
      state.exit_same_day = { ...(state.exit_same_day || {}), [sym]: today }; saveState(state);
      return console.log(`${sym}: will be sold TODAY at the bot's next 15-minute check (10:00 ET to 20 min before the close; same-day sale as you asked, counts as a day trade). Undo: node live-dip.mjs exit ${sym} cancel`);
    }
    saveState(state);
    console.log(`${sym}: will be sold by the bot ${p.entry_date >= today ? 'at the first check of the next trading day (10:00 ET), because it was bought today (no same-day round trips)' : 'at its next run (15-minute checks 10:00 ET to 20 min before the close, or the 3:47 run)'}. Undo: node live-dip.mjs exit ${sym} cancel`);
  } finally { unlock(); }
}
// Dec 7 2026: one alert per day when the price-data guard (scripts/paper-dip.mjs brokenHistory) skips a stock, e.g. IP's broken spin-off prices
async function guardAlert(state, today, g, log, preview) {
  try {   // never lets an alert problem touch the run
    const b = g?.data_guard?.broken || []; if (g?.data_guard) log.data_guard = g.data_guard;
    if (!b.length) return;
    const key = today + ':' + b.map((x) => x.symbol).sort().join(',');
    if (preview) { console.log('data guard skipped: ' + b.map((x) => `${x.symbol} (${x.why})`).join('; ')); return; }   // preview: print, no alert
    if (state.guard_alerted === key) return;
    state.guard_alerted = key;
    await notify('Dip bot: bad price data, stock(s) skipped', b.map((x) => `${x.symbol}: ${x.why}`).join('\n') + '\nNot bought today; sells use clean prices where available.', { priority: 3, tags: 'warning' });
  } catch (e) { console.error('data guard alert:', e.message); }
}
export async function cmdTrade({ force = E.FORCE === '1', gather = gatherSignals, getDays = tradingDays, preview = false } = {}) {
  if (preview) { MODE = 'dry'; force = true; }   // preview: today's plan on real data, nothing placed, nothing saved, never halts
  const now = ny(), today = now.date, state = loadState();
  const log = { run: new Date().toISOString(), today, ny_time: now.hm, mode: MODE };
  if (existsSync(HALT)) { await notify('Dip bot halted: no trades today', readFileSync(HALT, 'utf8'), { priority: 4, tags: 'stop_sign' }); return; }
  const days = await getDays(today);
  if (days.at(-1) !== today && !force) return console.log('market closed today', today);
  const win = tradeWindow(closeMins[today] ?? 960); log.close_et = fmtMin(win.start + 13);
  if (!force && (now.min < win.start - 0.5 || now.min >= win.end)) return console.log(`outside ${fmtMin(win.start)}-${fmtMin(win.end)} ET window (close ${log.close_et})`, now.hm);
  if (!force && state.history.some((h) => h.today === today && h.mode === 'live' && h.placed?.length)) return console.log('already traded today', today);
  if (!lock()) return console.log('another run is in progress');
  try {
    const { client } = await rh();
    const before = await rhRead(client); guardHeld(state, before);
    const accountValue = before.money.equity; if (!(accountValue > 0)) throw new Error('could not read Robinhood account value');
    const equity = E.EQUITY_CAP ? Math.min(accountValue, +E.EQUITY_CAP) : accountValue;
    // drawdown breaker: well beyond the backtest's worst drop (-28%) means something is broken
    state.peak_equity = Math.max(state.peak_equity || 0, accountValue); state.start_equity ??= accountValue;
    const maxDd = +(E.MAX_DRAWDOWN || 0.35);
    if (accountValue < state.peak_equity * (1 - maxDd)) { if (preview) throw new Error('drawdown breaker would trip'); writeFileSync(HALT, `Account fell ${((1 - accountValue / state.peak_equity) * 100).toFixed(0)}% from its peak on ${today}. Check it, then run: node live-dip.mjs resume`); throw new Error('drawdown breaker tripped'); }
    // sync with what Robinhood really holds
    const held = before.held, etfs = [...POOL, 'BIL'];
    state.positions = state.positions.filter((p) => held[p.symbol] > 0).map((p) => ({ ...p, qty: held[p.symbol] }));
    const g = await gather({ api, today, days });
    await guardAlert(state, today, g, log, preview);
    const parkHeld = Object.fromEntries(Object.entries(held).filter(([s]) => etfs.includes(s) && !state.positions.some((p) => p.symbol === s)));
    // v3 (LIVE_STRATEGY=v3): bonds instead of cash when SPY is weak + ETF dips in free slots, exactly like paper bot 10.
    // One holding can't be both parking and an ETF-dip position, so ETF dips skip today's parking ETF and any ETF held as parking.
    const V3 = STRAT === 'v3' || STRAT === 'v32';
    const park = V3 ? bondParkSymbol({ park: g.park, bondCloses: g.closes?.[BOND], bondPx: g.prices?.[BOND] }) : g.park;
    const etfScores = V3 ? Object.fromEntries(Object.entries(g.etfScores || {}).filter(([s]) => s !== park && !(parkHeld[s] > 0))) : {};
    const ef = await earnFilter(state, today, days, Object.keys(g.scores || {}).filter((s) => !(held[s] > 0)));
    const plan = decide({ today, days, state, held, equity, prices: g.prices, closes: g.closes, scores: dropEarnings(g.scores, ef.skip), park, parkHeld, fractional: true, etfScores });
    const frac = await fractionalMap(client, [...new Set([...plan.buys.map((b) => b.symbol), ...plan.parkTrades.map((t) => t.symbol)])]);
    let orders = planToOrders(plan, g.prices, (s) => frac[s] !== false);
    orders = [...exitOrders(state, today, held, orders), ...orders];   // `exit SYM` requests
    log.fractional = { answer: frac, raw: FRAC_RAW };
    // idempotency: never re-place an order Robinhood already has for today
    const dayIds = new Set((state.intraday || []).filter((x) => x.today === today).flatMap((x) => (x.placed || []).flatMap((p) => [p.id, ...(p.ids || [])])).filter(Boolean).map(String));
    const todays = before.orders.filter((o) => o.created_at && ny(new Date(o.created_at)).date === today && !/cancel|reject|fail/.test(o.state) && !dayIds.has(String(o.id)) && !(STRAT === 'v32' && ny(new Date(o.created_at)).min < win.start - 1));   // v32: today's intraday orders are not duplicates
    const dupes = orders.filter((o) => todays.some((t) => t.symbol === o.symbol && t.side === o.side));
    if (dupes.length) { log.skipped_already_placed = dupes.map((o) => o.symbol + ' ' + o.side); orders = orders.filter((o) => !dupes.includes(o)); }
    if (ROTH) orders = dropWashBuys(orders, washBlocked(today), log);
    const allowed = new Set([...g.members, ...etfs, ...(V3 ? ETF_DIP_LIST : []), ...Object.keys(held)]);
    const maxOrderUsd = +(E.MAX_ORDER_USD || Math.max(5, equity * 0.2));
    const problems = checkLimits(orders, { equity, held, prices: g.prices, allowed, maxOrderUsd });
    Object.assign(log, { account_value: accountValue, equity_used: equity, buying_power: before.money.buying_power, park: park || 'CASH', strategy: STRAT, etf_signals: Object.keys(etfScores), earnings_skip: ef.skip, earnings_status: ef.status, signals: Object.keys(g.scores).length, signal_list: Object.entries(g.scores).sort((a, b) => a[1] - b[1]).map(([k, v]) => `${k} ${(v * 100).toFixed(1)}%`), skipped_heavy_volume: g.skipped_heavy_volume, plan: orders });
    if (problems.length) { if (preview) throw new Error('safety check would fail: ' + problems.join('; ')); writeFileSync(HALT, `Safety check failed on ${today}: ${problems.join('; ')}`); throw new Error('safety check failed: ' + problems.join('; ')); }
    const placed = [], failed = [];
    const qs = await quotesFor(client, orders.map((o) => o.symbol));
    const place = async (o) => {
      if (!force && ny().min >= win.cutoff) { failed.push({ ...o, error: 'too close to the close, skipped' }); return; }
      o.refKey = `${E.RH_ACCOUNT}|${today}|${o.symbol}|${o.side}`;
      o.seen_px = g.prices[o.symbol] ?? null; if (qs[o.symbol]) Object.assign(o, qs[o.symbol]);   // decision price + bid/ask: execution cost in verify
      const b = buildOrderArgs(toolMap.place_equity_order, o, E.RH_ACCOUNT);
      if (!b.ok) { failed.push({ ...o, error: b.error }); return; }
      if (toolMap.review_equity_order) { try { o.review = await call(client, 'review_equity_order', buildOrderArgs(toolMap.review_equity_order, o, E.RH_ACCOUNT).args || b.args); } catch (e) { failed.push({ ...o, error: 'review: ' + e.message }); return; } }
      if (MODE !== 'live') { placed.push({ ...o, dry: true, args: b.args }); return; }
      try { const r = await call(client, 'place_equity_order', b.args); const id = r?.id ?? r?.order_id ?? r?.order?.id; placed.push({ ...o, id, ids: [...uuidsIn(r)], state: r?.state ?? r?.status ?? r?.order?.state }); }
      catch (e) {
        failed.push({ ...o, error: e.message });
        if (e instanceof UnexpectedAction) { writeFileSync(HALT, `Claude Code did something other than the exact order on ${today}: ${e.message}. Check Robinhood, then: node live-dip.mjs resume`); throw e; }
      }
    };
    for (const o of orders.filter((x) => x.side === 'sell')) await place(o);
    // sells fill instantly during market hours; with a limited-margin account the proceeds are spendable right away
    let bp = before.money.buying_power;
    if (MODE === 'live' && placed.some((p) => p.side === 'sell')) { await new Promise((r) => setTimeout(r, 4000)); bp = applySleeve({ money: readMoney(await call(client, 'get_portfolio', acctArgs('get_portfolio'))), held: {}, orders: [] }, loadSleeve()).money.buying_power ?? bp; }
    else bp = (bp ?? 0) + orders.filter((o) => o.side === 'sell').reduce((a, o) => a + o.shares * (g.prices[o.symbol] || 0), 0);
    for (const o of fitBuys(orders.filter((x) => x.side === 'buy'), bp ?? equity, g.prices)) await place(o);
    if (!preview) noteLossSells(placed, g.prices, readAvgPrices(before.raw.pos), today);
    // record entries: share counts get corrected from real holdings on the next run / verify
    // record strategy entries (stock dips and, in v3, ETF dips); parking buys are not positions
    for (const p of placed.filter((x) => x.side === 'buy' && plan.buys.some((b) => b.symbol === x.symbol))) {
      const b = plan.buys.find((x) => x.symbol === p.symbol);
      state.positions.push({ symbol: p.symbol, entry_date: today, qty: p.shares ?? +(p.dollars / g.prices[p.symbol]).toFixed(6), dollars: p.dollars, why: p.why, entry_px: g.prices[p.symbol], ...(b.kind ? { kind: b.kind } : {}) });
    }
    if (MODE === 'live') { state.positions = state.positions.filter((p) => !placed.some((x) => x.side === 'sell' && x.symbol === p.symbol)); keepExits(state); }
    Object.assign(log, { placed, failed, prices_at_order: Object.fromEntries(placed.map((p) => [p.symbol, g.prices[p.symbol]])) });
    const r5 = (s) => { const c = g.closes?.[s] || [], p = g.prices?.[s]; return c.length >= 5 && p > 0 ? p / c.at(-5) - 1 : null; };   // same 5-day window as dipScore
    const a = formatTradeAlert({ mode: MODE, today, time: now.hm, planBuys: plan.buys.map((b) => b.symbol), frac, prices: g.prices, spy5: r5('SPY'), moves: Object.fromEntries(Object.keys(g.scores).map((s) => [s, r5(s)])), signals: Object.entries(g.scores).sort((x, y) => x[1] - y[1]), earnSkip: ef.skip, keep: plan.keep, orders, placed, failed, skipped: log.skipped_already_placed || [], park, account: accountValue, cash: before.money.buying_power, buyingPower: bp, slots: SLOTS, heavyVolume: (g.skipped_heavy_volume || []).map((x) => x.symbol ?? x), etfs: ETF_DIP_LIST });
    const aLine = [a.data.picked.length ? 'Picked ' + a.data.picked.map((x) => x.symbol).join(', ') : 'No new dips', a.data.orders.length ? 'Orders ' + a.data.orders.map((x) => x.side.toUpperCase() + ' ' + x.symbol).join(', ') : 'no orders'].join(' | ');
    await notifyImage((preview ? 'PREVIEW (nothing placed) ' : '') + a.title, await reportPng(ordersSvg({ ...a.data, title: (preview ? 'PREVIEW · ' : '') + a.data.title })), aLine, a.body, { priority: a.priority, tags: a.tags });
    // SHADOW: the same picks from Robinhood data only (after the orders, so it can never delay or change them). RH_SHADOW=0 turns it off.
    if (!preview && E.RH_SHADOW !== '0' && EXECUTOR !== 'claude') {
      try { const rg = await gatherSignalsRH({ client, call, today, members: g.members, closeMin: closeMins[today] ?? 960 }); log.shadow = compareSignals(g, rg); const sa = shadowAlert(log.shadow); await notify(sa.title, sa.body, { priority: 2, tags: 'mag' }); }
      catch (e) { log.shadow = { error: String(e.message || e).slice(0, 300) }; }
    }
  } catch (e) {
    log.error = String(e.message || e);
    const auth = e instanceof AuthRequired || /401|unauthor|authenticat|sign.?in again|re-?auth|expired token/i.test(log.error);
    await notify(auth ? 'Dip bot: Robinhood login expired, NO trades placed' : 'Dip bot: run failed', auth ? reloginHint() : log.error.slice(0, 600), { priority: 5, tags: 'rotating_light' });
    process.exitCode = 1;
  } finally {
    unlock();
    if (!preview) { state.history = [...state.history, log].slice(-500); state.updated = log.run; saveState(state); }
    console.log(JSON.stringify(log, null, 1).slice(0, 6000));
  }
}

// ---- v3.2 during the day (LIVE_STRATEGY=v32), same rules as paper bot 12 (scripts/paper-v32.mjs v32Intraday) ----
// 1) sell a dip position at +5% over its buy price, only if held >= 1 trading day (never a same-day round trip)
// 2) buy new stock dips (then ETF dips) into free slots, 10% each, biggest dips first; never a symbol already held (incl. the parking ETF)
// 3) fund buys from cash first, then by selling part of the parked ETF; target-sell money with nothing to buy goes back to parking (2% buffer)
export function intradayPlan({ today, days, positions, held, equity, cash, prices, scores = {}, etfScores = {}, park, parkHeld = {} }) {
  const ti = days.indexOf(today), sells = [], keep = [], buys = [], parkSells = [];
  for (const p of positions) {
    if (!(held[p.symbol] > 0)) continue;
    const ei = days.indexOf(p.entry_date), age = ei >= 0 ? ti - ei : 99, px = prices[p.symbol];
    if (age >= 1 && p.entry_px > 0 && px >= p.entry_px * (1 + V32.target)) sells.push({ symbol: p.symbol, qty: held[p.symbol], reason: `target +${V32.target * 100}% (now +${((px / p.entry_px - 1) * 100).toFixed(1)}%)` });
    else keep.push(p);
  }
  const sellUsd = sells.reduce((a, x) => a + x.qty * (prices[x.symbol] || 0), 0);
  const parkVal = Object.entries(parkHeld).reduce((a, [s, q]) => a + q * (prices[s] || 0), 0);
  let avail = Math.max(0, cash) + sellUsd + parkVal, slots = SLOTS - keep.length;
  const taken = new Set([...keep.map((p) => p.symbol), ...Object.keys(held).filter((s) => held[s] > 0)]);
  const cands = [...Object.entries(scores).filter(([s]) => !POOL.includes(s)).sort((a, b) => a[1] - b[1]).map(([s, r]) => [s, r, null]),
    ...Object.entries(etfScores).filter(([s]) => s !== park).sort((a, b) => a[1] - b[1]).map(([s, r]) => [s, r, 'etf'])];
  for (const [s, r, kind] of cands) {
    if (slots <= 0) break;
    if (taken.has(s) || !(prices[s] > 0)) continue;
    const usd = Math.min(WEIGHT * equity, avail);
    if (usd < V32.minSlot * equity) break;
    buys.push({ symbol: s, qty: usd / prices[s], usd, dip_pct: +(r * 100).toFixed(1), ...(kind ? { kind } : {}) }); avail -= usd; taken.add(s); slots--;
  }
  let need = buys.reduce((a, b) => a + b.usd, 0) - Math.max(0, cash) - sellUsd;
  for (const [ps, q] of Object.entries(parkHeld)) {
    if (need <= 0.5) break; const px = prices[ps]; if (!(px > 0) || !(q > 0)) continue;
    const qty = Math.min(q, need / px); parkSells.push({ symbol: ps, qty, reason: 'parking: fund intraday dip buys' }); need -= qty * px;
  }
  const leftover = Math.max(0, cash) + sellUsd - buys.reduce((a, b) => a + b.usd, 0) - BUFFER * equity;
  const parkBuy = !parkSells.length && sells.length && park && prices[park] > 0 && leftover >= 1 ? { symbol: park, qty: leftover / prices[park], reason: 'parking: target-sell money' } : null;
  return { sells, keep, buys, parkSells, parkBuy };
}
export async function cmdIntraday({ gather = gatherSignals, getDays = tradingDays, preview = false, nowMin = null } = {}) {
  if (STRAT !== 'v32') return console.log('intraday checks run only with LIVE_STRATEGY=v32 (now ' + STRAT + ')');
  const now = ny(), today = now.date, state = loadState(), mode = preview || E.INTRADAY_MODE === 'dry' ? 'dry' : MODE;   // INTRADAY_MODE=dry: 3:47 run stays live (v3.0 rules), daytime checks only plan
  const log = { run: new Date().toISOString(), today, ny_time: now.hm, mode, kind: 'intraday' };
  if (existsSync(HALT)) return console.log('halted: no intraday check');
  const days = await getDays(today);
  if (days.at(-1) !== today && !preview) return console.log('market closed today', today);
  const closeMin = closeMins[today] ?? 960, m = nowMin ?? now.min;
  if (!preview && (m < V32.firstCheck || m >= closeMin - 20)) return console.log(`outside the intraday window (10:00 ET to ${fmtMin(closeMin - 20)})`, now.hm);
  if (!lock()) return console.log('another run is in progress');
  const slot = `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(Math.floor((m % 60) / 15) * 15).padStart(2, '0')}`;
  try {
    const { client } = await rh();
    const before = await rhRead(client); guardHeld(state, before);
    const accountValue = before.money.equity; if (!(accountValue > 0)) throw new Error('could not read Robinhood account value');
    const equity = E.EQUITY_CAP ? Math.min(accountValue, +E.EQUITY_CAP) : accountValue;
    state.peak_equity = Math.max(state.peak_equity || 0, accountValue);
    if (accountValue < state.peak_equity * (1 - +(E.MAX_DRAWDOWN || 0.35))) { if (!preview) writeFileSync(HALT, `Account fell ${((1 - accountValue / state.peak_equity) * 100).toFixed(0)}% from its peak on ${today} (intraday). Check it, then: node live-dip.mjs resume`); throw new Error('drawdown breaker tripped'); }
    const held = before.held, etfs = [...POOL, 'BIL'];
    const avgPx = readAvgPrices(before.raw.pos);   // positions from before v3.2 have no entry_px: use Robinhood's average buy price
    const positions = state.positions.filter((p) => held[p.symbol] > 0).map((p) => ({ ...p, qty: held[p.symbol], entry_px: p.entry_px ?? avgPx[p.symbol] ?? (p.dollars && p.qty ? p.dollars / p.qty : undefined) }));
    const g = await gather({ api, today, days, closeMin });
    await guardAlert(state, today, g, log, preview);
    const park = bondParkSymbol({ park: g.park, bondCloses: g.closes?.[BOND], bondPx: g.prices?.[BOND] });
    const parkHeld = Object.fromEntries(Object.entries(held).filter(([s]) => etfs.includes(s) && !positions.some((p) => p.symbol === s)));
    const heldVal = Object.entries(held).reduce((a, [s, q]) => a + q * (g.prices[s] || 0), 0);
    const cash = Math.min(before.money.buying_power ?? accountValue - heldVal, accountValue - heldVal);   // never margin
    const ef = await earnFilter(state, today, days, Object.keys(g.scores || {}).filter((s) => !(held[s] > 0)));
    const plan = intradayPlan({ today, days, positions, held, equity, cash, prices: g.prices, scores: dropEarnings(g.scores, ef.skip), etfScores: g.etfScores || {}, park, parkHeld });
    const frac = await fractionalMap(client, plan.buys.map((b) => b.symbol));
    const fr = (s) => frac[s] !== false;
    const r2 = (x) => Math.floor(x * 100) / 100;
    let orders = [...plan.sells.map((x) => ({ symbol: x.symbol, side: 'sell', shares: x.qty, why: x.reason })),
      ...plan.parkSells.map((x) => ({ symbol: x.symbol, side: 'sell', shares: +x.qty.toFixed(6), why: x.reason })),
      ...plan.buys.map((b) => (fr(b.symbol) ? { symbol: b.symbol, side: 'buy', dollars: r2(b.usd), why: `dip ${b.dip_pct}% (intraday)` } : { symbol: b.symbol, side: 'buy', shares: Math.floor(b.qty), why: `dip ${b.dip_pct}% (intraday)` })),
      ...(plan.parkBuy ? [{ symbol: plan.parkBuy.symbol, side: 'buy', dollars: r2(plan.parkBuy.qty * g.prices[plan.parkBuy.symbol]), why: 'parking' }] : [])].filter((o) => (o.dollars ?? o.shares) > 0);
    orders = [...exitOrders(state, today, held, orders), ...orders];   // `exit SYM` requests
    // never buy a dip symbol twice in a day, never sell a dip position twice (parking orders may repeat across checks)
    const todays = before.orders.filter((o) => o.created_at && ny(new Date(o.created_at)).date === today && !/cancel|reject|fail/.test(o.state));
    orders = orders.filter((o) => /^parking/.test(o.why) || !todays.some((t) => t.symbol === o.symbol && t.side === o.side));
    if (ROTH) orders = dropWashBuys(orders, washBlocked(today), log);
    const allowed = new Set([...g.members, ...etfs, ...ETF_DIP_LIST, ...Object.keys(held)]);
    const problems = checkLimits(orders, { equity, held, prices: g.prices, allowed, maxOrderUsd: +(E.MAX_ORDER_USD || Math.max(5, equity * 0.2)) });
    log.holding = positions.map((p) => ({ symbol: p.symbol, entry_date: p.entry_date, entry_px: p.entry_px ?? null, now: g.prices[p.symbol] ?? null, pct: p.entry_px && g.prices[p.symbol] ? +((g.prices[p.symbol] / p.entry_px - 1) * 100).toFixed(1) : null }));   // dry day: check every position has an entry price
    Object.assign(log, { slot, account_value: accountValue, park: park || 'CASH', cash, earnings_skip: ef.skip, signals: Object.keys(g.scores).length, etf_signals: Object.keys(g.etfScores || {}), orders });
    if (problems.length) { if (!preview) writeFileSync(HALT, `Intraday safety check failed on ${today} ${now.hm}: ${problems.join('; ')}`); throw new Error('safety check failed: ' + problems.join('; ')); }
    const placed = [], failed = [];
    const qs = await quotesFor(client, orders.map((o) => o.symbol));
    for (const o of [...orders.filter((x) => x.side === 'sell'), ...orders.filter((x) => x.side === 'buy')]) {
      if (qs[o.symbol]) Object.assign(o, qs[o.symbol]);
      o.refKey = `${E.RH_ACCOUNT}|${today}|${slot}|${o.symbol}|${o.side}`;   // one key per 15-min check: a retry can't double, the next check can
      o.seen_px = g.prices[o.symbol] ?? null;   // the price this check decided on: fill quality for 15-min orders is measured against it (the backtest's price)
      const b = buildOrderArgs(toolMap.place_equity_order, o, E.RH_ACCOUNT);
      if (!b.ok) { failed.push({ ...o, error: b.error }); continue; }
      if (mode !== 'live') { placed.push({ ...o, dry: true }); continue; }
      try { const r = await call(client, 'place_equity_order', b.args); placed.push({ ...o, id: r?.id ?? r?.order_id ?? r?.order?.id, ids: [...uuidsIn(r)], state: r?.state ?? r?.status ?? r?.order?.state }); }
      catch (e) { failed.push({ ...o, error: e.message }); if (e instanceof UnexpectedAction) { writeFileSync(HALT, `Claude Code did something other than the exact order (intraday ${today}): ${e.message}`); throw e; } }
      if (o.side === 'sell' && mode === 'live') await new Promise((r) => setTimeout(r, 2000));
    }
    Object.assign(log, { placed, failed });
    if (!preview && mode === 'live') noteLossSells(placed, g.prices, readAvgPrices(before.raw.pos), today);
    if (!preview && mode === 'live') {   // dry runs record nothing (holdings don't change), so a dry day shows the same plan each check
      for (const p of placed.filter((x) => x.side === 'buy' && !/^parking/.test(x.why))) {
        const b = plan.buys.find((x) => x.symbol === p.symbol);
        state.positions.push({ symbol: p.symbol, entry_date: today, qty: p.shares ?? +(p.dollars / g.prices[p.symbol]).toFixed(6), dollars: p.dollars, why: p.why, entry_px: g.prices[p.symbol], bought_intraday: true, ...(b?.kind ? { kind: b.kind } : {}) });
      }
      state.positions = state.positions.filter((p) => !placed.some((x) => x.side === 'sell' && x.symbol === p.symbol && !/^parking/.test(x.why)));
      keepExits(state);
    }
    const sig = placed.map((o) => o.side + o.symbol).sort().join(',');   // dry mode: alert only when the plan changes, not every 15 minutes
    const quiet = mode !== 'live' && !preview && (state.intraday || []).some((x) => x.today === today && (x.placed || []).map((o) => o.side + o.symbol).sort().join(',') === sig);
    const parkingOnly = placed.length > 0 && !failed.length && placed.every((o) => /^parking/i.test(String(o.why || '')));   // IEF in/out only: shown in the evening report instead
    if (parkingOnly && !preview) console.log('parking-only orders, no alert:', placed.map((o) => `${o.side} ${o.symbol}`).join(', '));
    if ((placed.length || failed.length || preview) && !quiet && (!parkingOnly || preview)) {
      const iTitle = `${preview ? 'PREVIEW (nothing placed) ' : ''}${mode === 'live' ? 'LIVE' : 'DRY'} dip bot v3.2 ${today} ${now.hm} ET: ${placed.length} order(s)${failed.length ? `, ${failed.length} failed` : ''}`;
      const iBody = [...placed.map((o) => `${o.side.toUpperCase()} ${o.symbol} ${o.dollars != null ? '$' + o.dollars : o.shares + ' sh'} - ${o.why}`), ...failed.map((o) => `FAILED ${o.side} ${o.symbol}: ${o.error}`), `park: ${park || 'CASH'} | dips seen: ${Object.keys(g.scores).length} stocks, ${Object.keys(g.etfScores || {}).length} ETFs`].join('\n') || 'no orders';
      const amt = (o) => (o.dollars != null ? '$' + (+o.dollars).toFixed(2) : `${+(+o.shares).toFixed(4)} sh`);
      const isDip = (o) => !/^parking/.test(String(o.why || ''));   // dip slots after this check: held dip positions - dip sells + dip buys
      const slotsUsed = positions.length - placed.filter((o) => o.side === 'sell' && isDip(o) && positions.some((p) => p.symbol === o.symbol)).length + placed.filter((o) => o.side === 'buy' && isDip(o)).length;
      const D = { title: `${preview ? 'PREVIEW · ' : mode === 'live' ? '' : 'DRY · '}Dip bot · ${now.hm} ET check`, when: today, account: accountValue, cash, free: cash + placed.filter((o) => o.side === 'sell').reduce((a, o) => a + (o.shares ?? 0) * (g.prices[o.symbol] || 0), 0), slotsUsed, slots: SLOTS,
        orders: [...placed.map((o) => ({ side: o.side, symbol: o.symbol, amount: amt(o), reason: category(o.why, o.side, o.symbol, ETF_DIP_LIST), status: o.dry ? 'Dry run' : 'Placed', ok: o.dry ? null : true })),
          ...failed.map((o) => ({ side: o.side, symbol: o.symbol, amount: amt(o), reason: category(o.why, o.side, o.symbol, ETF_DIP_LIST), status: 'FAILED', ok: false }))],
        result: [`Dips seen now: ${Object.keys(g.scores).length} stocks, ${Object.keys(g.etfScores || {}).length} ETFs · spare cash in ${park || 'cash'}`, ...Object.entries(ef.skip).map(([s, w]) => `Skipped ${s}: ${w}`), ...failed.map((o) => `FAILED ${o.symbol}: ${String(o.error).slice(0, 80)}`)] };
      const iLine = D.orders.map((o) => `${o.side.toUpperCase()} ${o.symbol} (${o.reason})`).join(', ');
      await notifyImage(iTitle, await reportPng(ordersSvg(D)), iLine || 'no orders', iBody, { priority: failed.length ? 4 : 3, tags: 'chart_with_upwards_trend' });
    }
  } catch (e) {
    log.error = String(e?.message || e).slice(0, 1000);
    const auth = e instanceof AuthRequired || /sign in|login|unauthorized|401/i.test(log.error);
    const errKey = `${today}|${auth ? 'auth' : log.error.slice(0, 60)}`;   // one alert per problem per day, not one every 15 minutes
    if (preview || state.intraday_alerted !== errKey) await notify(auth ? 'Dip bot v3.2: Robinhood login expired, intraday checks skipped' : 'Dip bot v3.2: intraday check failed', (auth ? reloginHint() : log.error.slice(0, 600)) + '\n(further identical errors today stay quiet)', { priority: 4, tags: 'warning' });
    state.intraday_alerted = errKey;
    process.exitCode = 1;
  } finally {
    unlock();
    if (!preview) { state.intraday = [...(state.intraday || []), log].slice(-400); state.updated = log.run; saveState(state); }
    console.log(JSON.stringify(log, null, 1).slice(0, 4000));
  }
}

// Robinhood daily bar close for one symbol on `day` (YYYY-MM-DD) from a get_equity_historicals reply, whatever its nesting.
export function rhCloseOn(reply, day) {
  let best = null;
  const walk = (x) => {
    if (Array.isArray(x)) return x.forEach(walk);
    if (!x || typeof x !== 'object') return;
    const t = x.begins_at ?? x.timestamp ?? x.time ?? x.date ?? x.t, c = x.close_price ?? x.close ?? x.c;
    if (t != null && c != null && String(t).slice(0, 10) === day && Number(c) > 0) best = Number(c);
    Object.values(x).forEach(walk);
  };
  walk(reply); return best;
}
// Today's close per symbol from a get_equity_quotes reply: results[].close when dated today, else the last regular-hours trade
export function rhTodayClose(reply, today) {
  const out = {};
  for (const r of reply?.data?.results || reply?.results || []) {
    const q = r.quote || {}, c = r.close || {}, sym = q.symbol || c.symbol;
    if (!sym) continue;
    if (c.date === today && +c.price > 0) out[sym] = +c.price;
    else if (+q.last_trade_price > 0 && String(q.venue_last_trade_time || '').slice(0, 10) === today) out[sym] = +q.last_trade_price;
  }
  return out;
}
// Every UUID anywhere in a reply (Robinhood places the order under an approval id, so the order id can differ from the first id seen)
export function uuidsIn(x, out = new Set()) {
  if (typeof x === 'string') { for (const m of x.matchAll(/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/gi)) out.add(m[0].toLowerCase()); }
  else if (x && typeof x === 'object') for (const v of Object.values(x)) uuidsIn(v, out);
  return out;
}
// Which of today's account orders are the bot's: by id first; then, for the bot's orders whose id we couldn't see, the same
// side + symbol, at most as many as the bot placed (so an extra order in the same stock still counts as a stranger).
export function matchOurOrders(placed, todays) {
  const ids = new Set(placed.flatMap((p) => [p.id, ...(p.ids || [])]).filter(Boolean).map((x) => String(x).toLowerCase()));
  const left = {}; for (const p of placed) { const k = `${p.side}|${p.symbol}`; left[k] = (left[k] || 0) + 1; }
  const mine = new Set();
  for (const o of todays) if (o.id && ids.has(String(o.id).toLowerCase())) { mine.add(o); left[`${o.side}|${o.symbol}`]--; }
  for (const o of todays) { const k = `${o.side}|${o.symbol}`; if (!mine.has(o) && left[k] > 0) { mine.add(o); left[k]--; } }
  return mine;
}
// After the close: confirm fills from Robinhood's own order history, measure fill vs closing price, catch strangers.
// Runs at 13:35 and 16:35 ET: acts once per day, at least 30 min after that day's real close (13:35 only on 1 pm half days). 'verify force' = run now.
export const verifyGate = ({ nowMin, closeMin, doneToday, force = false }) => force ? 'run' : closeMin == null ? 'skip: market closed today' : nowMin < closeMin + 30 ? 'skip: too early (close ' + fmtMin(closeMin) + ')' : doneToday ? 'skip: already verified today' : 'run';
// preview = rebuild today's end-of-day report from Robinhood and send it, but save nothing (no state, no halt, no loss notes, no weekly/monthly)
async function cmdVerify({ preview = false } = {}) {
  const now = ny(), today = now.date, state = loadState(), h = [...state.history].reverse().find((x) => x.today === today && x.placed);
  const force = process.argv.includes('force') || preview;
  if (preview) state.verify = (state.verify || []).filter((x) => x.today !== today);   // compare with the last day before today, like the real report
  if (!force) {
    let cm = 960;
    try { const days = await tradingDays(today); cm = days.includes(today) ? closeMins[today] ?? 960 : null; } catch (e) { cm = 960; }
    const gate = verifyGate({ nowMin: now.min, closeMin: cm, doneToday: (state.verify || []).some((x) => x.today === today) });
    if (gate !== 'run') return console.log('verify', gate, now.hm);
  }
  try {
    const { client } = await rh(); const r = await rhRead(client); guardHeld(state, r);
    state.positions = state.positions.filter((p) => r.held[p.symbol] > 0).map((p) => ({ ...p, qty: r.held[p.symbol] }));
    const todays = r.orders.filter((o) => o.created_at && ny(new Date(o.created_at)).date === today);
    const mine = matchOurOrders([...(h?.placed || []), ...(state.intraday || []).filter((x) => x.today === today).flatMap((x) => x.placed || [])], todays);
    const strangers = MODE === 'live' ? todays.filter((o) => o.id && !mine.has(o) && !/cancel|reject|fail/.test(o.state)) : [];
    const unfilled = todays.filter((o) => mine.has(o) && !/fill/.test(o.state));
    // fill quality vs the official close (the backtest's "ideal" price)
    let closes = {}, log_close_err = null;
    const syms = [...new Set([...todays.map((o) => o.symbol), ...state.positions.map((p) => p.symbol), ...Object.keys(r.held)])];   // every holding (parking too): needed for the deposit check
    // 1) Alpaca's official SIP close. Free data: SIP only for data older than 15 minutes (an end time in the future is refused) -> end = now - 16 min, IEX as a fallback
    for (const feed of ['sip', 'iex']) {
      if (!syms.length || syms.every((s) => closes[s])) break;
      try { const js = await api(DATA, '/v2/stocks/bars?' + new URLSearchParams({ symbols: syms.join(','), timeframe: '1Day', start: today, end: new Date(Date.now() - 16 * 60e3).toISOString(), feed })); for (const [s, b] of Object.entries(js.bars || {})) if (!closes[s] && b.at(-1)?.c) closes[s] = b.at(-1).c; }
      catch (e) { log_close_err = String(e.message || e).slice(0, 200); }
    }
    // 2) backup: Robinhood quotes. Its daily bars leave out today until it settles, so: the official close if it is already
    //    today's, else the last regular-session trade (within ~0.01% of the official close in the Nov 19 check)
    const miss = syms.filter((x) => !closes[x]);
    if (miss.length && toolMap.get_equity_quotes) {
      try { closes = { ...closes, ...rhTodayClose(await call(client, 'get_equity_quotes', { symbols: miss }), today) }; }
      catch (e) { log_close_err = (log_close_err ? log_close_err + ' | ' : '') + 'robinhood: ' + String(e.message || e).slice(0, 160); }
    }
    // fill quality like the backtest: 3:47 orders vs the close; 15-minute orders vs the price the check decided on (not the close: the stock moves after)
    const chk = new Map(), dec = new Map();   // dec: order id -> { px (the price the run decided on), bid, ask } for 3:47 and 15-min orders
    for (const x of (state.intraday || []).filter((x) => x.today === today)) for (const p of x.placed || []) for (const id of [p.id, ...(p.ids || [])].filter(Boolean)) {
      chk.set(String(id), p.seen_px ?? (p.side === 'buy' ? state.positions.find((q) => q.symbol === p.symbol && q.entry_date === today)?.entry_px : null) ?? null);
      dec.set(String(id), { px: chk.get(String(id)), bid: p.bid ?? null, ask: p.ask ?? null });
    }
    for (const x of (state.history || []).filter((x) => x.today === today)) for (const p of x.placed || []) for (const id of [p.id, ...(p.ids || [])].filter(Boolean))
      if (!dec.has(String(id))) dec.set(String(id), { px: p.seen_px ?? x.prices_at_order?.[p.symbol] ?? null, bid: p.bid ?? null, ask: p.ask ?? null });
    const sgn = (side) => (side === 'buy' ? 100 : -100);
    const fills = todays.filter((o) => o.avg_price).map((o) => { const isChk = chk.has(String(o.id)), seen = isChk ? chk.get(String(o.id)) : null;
      return { symbol: o.symbol, side: o.side, price: o.avg_price, run: isChk ? 'check' : 'close', close: closes[o.symbol] ?? null,
        vs_close_pct: closes[o.symbol] ? +(((o.avg_price / closes[o.symbol]) - 1) * sgn(o.side)).toFixed(3) : null,
        ...(isChk ? { seen, vs_seen_pct: seen > 0 ? +(((o.avg_price / seen) - 1) * sgn(o.side)).toFixed(3) : null } : {}),
        ...(() => { const d = dec.get(String(o.id)) || {}; return d.px > 0 ? { decided: d.px, exec_pct: +(((o.avg_price / d.px) - 1) * sgn(o.side)).toFixed(3), ...(d.bid ? { bid: d.bid, ask: d.ask } : {}) } : {}; })() }; });
    const avgOf = (xs) => (xs.length ? +(xs.reduce((a, b) => a + b, 0) / xs.length).toFixed(3) : null);
    const v = { today, filled: fills.length, unfilled: unfilled.map((o) => `${o.side} ${o.symbol} (${o.state})`), strangers: strangers.map((o) => `${o.side} ${o.symbol} ${o.id}`), fills, avg_cost_vs_close_pct: avgOf(fills.filter((f) => f.run === 'close' && f.vs_close_pct != null).map((f) => f.vs_close_pct)), avg_check_vs_seen_pct: avgOf(fills.filter((f) => f.run === 'check' && f.vs_seen_pct != null).map((f) => f.vs_seen_pct)), equity: r.money.equity, close_lookup_error: log_close_err,
      // for automatic deposit/withdrawal detection (periodic.mjs dayFlows): every holding's shares and close, and today's filled $ by side
      snap: Object.fromEntries(Object.entries(r.held).map(([s_, q]) => [s_, [q, closes[s_] ?? null]])),
      traded: todays.filter((o) => /fill/.test(o.state) && o.avg_price > 0 && o.filled_qty > 0).reduce((a, o) => { a[o.side === 'sell' ? 'sell' : 'buy'] += o.avg_price * o.filled_qty; return a; }, { buy: 0, sell: 0 }) };
    { const pk = (sym) => [BOND, 'BIL', ...POOL].includes(sym), dipF = fills.filter((f) => !pk(f.symbol));   // Dec 3: execution cost vs the 3:47 -> close move (dip fills)
      v.avg_exec_pct = avgOf(dipF.filter((f) => f.exec_pct != null).map((f) => f.exec_pct));
      v.avg_move_to_close_pct = avgOf(dipF.filter((f) => f.run === 'close' && f.decided > 0 && f.close > 0).map((f) => +(((f.close / f.decided) - 1) * 100).toFixed(3))); }
    const prevV = (state.verify || []).at(-1), dep = snapFlow(prevV, v) || 0;   // money added/withdrawn today (worked out from Robinhood data)
    const prevEq = prevV?.equity != null ? prevV.equity + dep : null;   // so today's change shows profit only, not the deposit
    if (!preview && dep < 0 && state.peak_equity > 0) state.peak_equity = Math.max(0, state.peak_equity + dep);   // a withdrawal is not a loss for the drawdown breaker
    if (!preview) { state.verify = [...(state.verify || []), v].slice(-500); saveState(state); }
    const whys = {};
    for (const p of [...(h?.placed || []), ...(state.intraday || []).filter((x) => x.today === today).flatMap((x) => x.placed || [])]) (whys[p.symbol + ':' + p.side] ||= []).push(String(p.why || ''));
    const isParking = (sym, side) => { const w = whys[sym + ':' + side]; return w?.length ? w.every((x) => /parking/i.test(x)) : [BOND, 'BIL', ...POOL].includes(sym); };
    const whyOf = (sym, side) => { const w = whys[sym + ':' + side] || []; return w.find((x) => !/parking/i.test(x)) ?? w[0] ?? ''; };
    let tdays = []; try { tdays = await tradingDays(today); } catch {}
    const lastBuy = (sym) => r.orders.filter((o) => o.symbol === sym && o.side === 'buy' && /fill/.test(o.state) && +o.avg_price > 0).sort((a, b) => new Date(b.created_at) - new Date(a.created_at))[0];
    // tomorrow's 3:47 check sells when price > (last 4 closes + price) / 5, i.e. when price > the mean of the last 4 closes (today's included)
    const hist = {}, hsyms = state.positions.map((p) => p.symbol), t0 = tdays[Math.max(0, tdays.indexOf(today) - 6)];
    for (const feed of ['sip', 'iex']) {
      if (!hsyms.length || !t0 || hsyms.every((s) => hist[s])) break;
      try { const js = await api(DATA, '/v2/stocks/bars?' + new URLSearchParams({ symbols: hsyms.join(','), timeframe: '1Day', start: t0, end: new Date(Date.now() - 16 * 60e3).toISOString(), feed })); for (const [s, b] of Object.entries(js.bars || {})) if (!hist[s] && b.length) hist[s] = b.map((x) => [String(x.t).slice(0, 10), x.c]); }
      catch {}
    }
    const holding = state.positions.map((p) => {
      const buy = +(lastBuy(p.symbol)?.avg_price || p.entry_px || 0) || null, now = closes[p.symbol] ?? null, ti = tdays.indexOf(today), ei = tdays.indexOf(p.entry_date);
      return { symbol: p.symbol, buy, now, pct: buy && now ? (now / buy - 1) * 100 : null, day: ti >= 0 && ei >= 0 ? ti - ei : null, avgSell: avgSellAbove(hist[p.symbol], today, now) };
    });
    const R = fillReport({ today, orders: r.orders, todayFills: todays.filter((o) => mine.has(o) && /fill/.test(o.state)), isParking, equity: r.money.equity, prevEquity: prevEq, vsClosePct: v.avg_cost_vs_close_pct, vsSeenPct: v.avg_check_vs_seen_pct, execPct: v.avg_exec_pct, moveToClosePct: v.avg_move_to_close_pct, whyOf, etfs: ETF_DIP_LIST, holding });
    const line = [R.sells.length ? 'Sold ' + R.sells.map((x) => `${x.symbol} ${x.pl == null ? '' : (x.pl >= 0 ? '+$' : '-$') + Math.abs(x.pl).toFixed(2)}`).join(', ') : '', R.buys.length ? 'Bought ' + R.buys.map((x) => x.symbol).join(', ') : '', `Account $${(R.equity || 0).toFixed(2)}`, dep ? `${dep > 0 ? 'deposit +' : 'withdrawal -'}$${Math.abs(dep).toFixed(2)} (not profit)` : ''].filter(Boolean).join(' | ');
    if (!preview && MODE === 'live') {
      try {
        const sl = loadSleeve(), all = readOrders(r.raw.ord);   // every fill Robinhood lists; ids already in the ledger are skipped, so a missed day fills itself in
        const w = writeLedger(HOME, all, ledgerContext(state, sl), { date_et: today, account_total_usd: readMoney(r.raw.pf).equity ?? '', dip_bot_usd: r.money.equity ?? '', dip_cash_usd: r.money.buying_power ?? '',
          frontrunner_usd: sl?.value ?? 0, money_added_usd: +(dep || 0).toFixed(2), dip_positions: state.positions.length, realized_today_usd: R.realized != null ? +R.realized.toFixed(2) : 0 });
        console.log(`ledger: ${w.length} new fill(s) -> ${ledgerPaths(HOME).tx}`);
      } catch (e) { console.error('ledger write failed (report not affected):', e.message); }
    }
    if (preview) { await notifyImage('PREVIEW ' + reportTitle(R), await reportPng(reportSvg(R)), 'Preview (nothing saved): ' + line, reportText(R), { priority: 2, tags: 'eyes' }); console.log(JSON.stringify(v, null, 1)); return; }
    if (strangers.length) { writeFileSync(HALT, `Orders today that the bot did not place: ${v.strangers.join(', ')}. Check Robinhood, then: node live-dip.mjs resume`); await notify('Dip bot HALTED: unknown orders in the account', v.strangers.join('\n'), { priority: 5, tags: 'rotating_light' }); }
    else if (unfilled.length) await notify(`LIVE dip bot ${today}: ${unfilled.length} order(s) NOT filled`, ['Not filled (check Robinhood):', ...v.unfilled, '', reportText(R)].join('\n'), { priority: 4, tags: 'warning' });
    else if ((h?.placed?.length || fills.length) && MODE === 'live') await notifyImage(reportTitle(R), await reportPng(reportSvg(R)), line, reportText(R), { priority: 3, tags: 'white_check_mark' });
    console.log(JSON.stringify(v, null, 1));
    if (MODE === 'live' && !ROTH) { try { recordLosses(R.sells.filter((x) => x.pl != null).map((x) => ({ symbol: x.symbol, date: today, pl: +x.pl.toFixed(2) })), today); } catch (e) { console.error('loss note:', e.message); } }
    if (MODE === 'live' && !strangers.length) { try { await periodicReports({ state, r, today, R, holding }); } catch (e) { console.error('weekly/monthly report failed:', e.message); } }
  } catch (e) { await notify('Dip bot: verify failed', String(e.message).slice(0, 500), { priority: 4, tags: 'warning' }); process.exitCode = 1; }
}

// ---- weekly / monthly summaries (sent by 'verify' on the last trading day of the week / month; 'weekly' / 'monthly' send them now)
const nextTradingDay = async (today) => { const end = new Date(Date.parse(today + 'T12:00:00Z') + 14 * 86400e3).toISOString().slice(0, 10), start = new Date(Date.parse(today + 'T12:00:00Z') + 86400e3).toISOString().slice(0, 10); return (await api(PAPER, `/v2/calendar?start=${start}&end=${end}`))[0]?.date ?? null; };
async function spyCloses(from) {
  const out = {};
  for (const feed of ['sip', 'iex']) {
    try { const js = await api(DATA, '/v2/stocks/bars?' + new URLSearchParams({ symbols: 'SPY', timeframe: '1Day', start: from, end: new Date(Date.now() - 16 * 60e3).toISOString(), feed, limit: '10000' })); for (const b of js.bars?.SPY || []) out[b.t.slice(0, 10)] = b.c; if (Object.keys(out).length) break; } catch {}
  }
  return out;
}
const whysFor = (state) => (d) => { const w = {}; for (const p of [...state.history.filter((x) => x.today === d).flatMap((x) => x.placed || []), ...(state.intraday || []).filter((x) => x.today === d).flatMap((x) => x.placed || [])]) (w[p.symbol + ':' + p.side] ||= []).push(String(p.why || '')); return w; };
const isParkingFor = (w) => (sym, side) => { const x = w[sym + ':' + side]; return x?.length ? x.every((y) => /parking/i.test(y)) : [BOND, 'BIL', ...POOL].includes(sym); };
// sync the ledger with Robinhood's filled orders up to and including today (no duplicates), so on-demand reports include today's trades
function ensureLedger(state, r, today) {
  const tomorrow = new Date(Date.parse(today + 'T12:00:00Z') + 86400e3).toISOString().slice(0, 10);
  const rows = backfillLedger({ orders: r.orders, before: tomorrow, dateOf: (o) => (o.created_at ? ny(new Date(o.created_at)).date : null), whysFor: whysFor(state), isParkingFor, etfs: ETF_DIP_LIST });
  state.ledger = mergeLedger(state.ledger || [], rows);
  return state.ledger;
}
async function sendWeekly(state, today, holding = []) {
  const W = weeklyData({ ledger: state.ledger || [], verify: state.verify || [], manualFlows: state.flows || [], today, holding, spy: await spyCloses(new Date(Date.parse(today + 'T12:00:00Z') - 20 * 86400e3).toISOString().slice(0, 10)) });
  const wk = W.retPct ?? (W.startEq && W.endEq ? (W.endEq / W.startEq - 1) * 100 : null), realized = W.sells.reduce((a, x) => a + (x.pl || 0), 0);
  const line = `Week ${wk == null ? 'n/a' : (wk >= 0 ? '+' : '') + wk.toFixed(1) + '%'} | realized ${realized >= 0 ? '+' : '-'}$${Math.abs(realized).toFixed(2)} | ${W.sells.length} closed, ${W.buys} bought${W.spyPct != null ? ` | SPY ${(W.spyPct >= 0 ? '+' : '') + W.spyPct.toFixed(1)}%` : ''}`;
  await notifyImage(`Dip bot weekly summary (${W.from} to ${W.to})`, await reportPng(weeklySvg(W)), line, line + '\n' + W.sells.map((x) => `${x.date} ${x.symbol} ${x.reason}: $${x.buy?.toFixed(2)} -> $${x.sell?.toFixed(2)} ${(x.pl >= 0 ? '+' : '-')}$${Math.abs(x.pl || 0).toFixed(2)}`).join('\n'), { priority: 3, tags: 'calendar' });
}
async function sendMonthly(state, today) {
  const first = (state.verify || []).find((v) => v.equity > 0)?.today || today;
  const M = monthlyData({ ledger: state.ledger || [], verify: state.verify || [], manualFlows: state.flows || [], taxRate: E.TAX_RATE ? +E.TAX_RATE : 0.24, roth: ROTH, today, spy: await spyCloses(new Date(Date.parse(first + 'T12:00:00Z') - 20 * 86400e3).toISOString().slice(0, 10)) });
  // taxes are owed on the whole account: add the Frontrunner slice's sales (from the transactions ledger) to the set-aside; the report rows stay dip-bot only
  if (M.tax) { try { const fr = frTaxRows(loadLedger(HOME).rows); if (fr.some((x) => x.side === 'sell')) M.tax = { ...taxYTD({ ledger: [...(state.ledger || []), ...fr], today, rate: M.tax.rate }), fr_trades: fr.filter((x) => x.side === 'sell' && x.date.slice(0, 4) === today.slice(0, 4)).length }; } catch (e) { console.error('Frontrunner tax rows skipped:', e.message); } }
  const cur = M.rows.at(-1) || {}, mc = cur.retPct ?? (cur.startEq && cur.endEq ? (cur.endEq / cur.startEq - 1) * 100 : null);
  const line = `${M.month}: ${mc == null ? 'n/a' : (mc >= 0 ? '+' : '') + mc.toFixed(1) + '%'} | realized ${(cur.realized || 0) >= 0 ? '+' : '-'}$${Math.abs(cur.realized || 0).toFixed(2)} | ${cur.trades || 0} trades, ${cur.wins || 0} wins${M.tax && M.tax.set_aside > 0 ? ` | set aside ~$${M.tax.set_aside.toFixed(0)} for tax` : ''}`;
  await notifyImage(`Dip bot monthly report card (${M.month})`, await reportPng(monthlySvg(M)), line, M.rows.map((m) => `${m.month}: $${(m.startEq || 0).toFixed(2)} -> $${(m.endEq || 0).toFixed(2)}, realized ${(m.realized || 0).toFixed(2)}, ${m.trades} trades`).join('\n'), { priority: 3, tags: 'bar_chart' });
}
export async function periodicReports({ state, r, today, R, holding }) {
  ensureLedger(state, r, today); addToLedger(state.ledger, today, R); saveState(state);
  let next = null; try { next = await nextTradingDay(today); } catch (e) { console.error('calendar:', e.message); return; }
  if (next && weekKey(next) !== weekKey(today) && state.sent_week !== weekKey(today)) { await sendWeekly(state, today, holding); state.sent_week = weekKey(today); saveState(state); }
  if (next && monthKey(next) !== monthKey(today) && state.sent_month !== monthKey(today)) { await sendMonthly(state, today); state.sent_month = monthKey(today); saveState(state); }
}
// 'deposit <amount> [YYYY-MM-DD]': record money added (negative = withdrawn) so reports don't count it as profit.
// Big one-day jumps (>25%) are detected on their own; use this for exact amounts or small deposits.
function cmdDeposit() {
  const amount = +process.argv[3], date = process.argv[4] || ny().date;
  if (!isFinite(amount) || !amount || !/^\d{4}-\d\d-\d\d$/.test(date)) { console.log('usage: node live-dip.mjs deposit <amount> [YYYY-MM-DD]   (negative = withdrawal)'); process.exitCode = 1; return; }
  const state = loadState(); state.flows = [...(state.flows || []).filter((f) => !(f.date === date && f.amount === amount)), { date, amount }]; saveState(state);
  console.log('recorded', JSON.stringify(state.flows));
}
async function cmdPeriodic(kind) {
  const today = ny().date, state = loadState(), { client } = await rh(), r = await rhRead(client);
  ensureLedger(state, r, today); saveState(state);
  if (kind === 'weekly') await sendWeekly(state, today); else await sendMonthly(state, today);
}

// ---- morning watch list (10:15 ET): stocks closest to a dip buy. Read-only.
async function cmdWatch({ force = process.argv.includes('force') } = {}) {
  const now = ny(), today = now.date, days = await tradingDays(today);
  if (!force && !days.includes(today)) return console.log('watch: market closed today');
  const g = await gatherSignals({ api, today, days }), state = loadState(), own = new Set(state.positions.map((p) => p.symbol));
  const rows = watchRows({ ...g, n: 10 }).map((x) => ({ ...x, own: own.has(x.s) })), etfs = etfRows({ ...g, n: 3 });
  const spy5 = g.prices.SPY / g.closes.SPY.at(-5) - 1, signals = Object.keys(g.scores);
  const D = { today, time: now.hm, spy5, signals, rows, etfs, slotsUsed: state.positions.length };
  const closest = rows.filter((x) => !x.own && x.ex > -0.10)[0];
  const line = `${signals.length ? 'Buy signals: ' + signals.join(', ') + ' | ' : ''}Closest: ${closest ? `${closest.s} needs ${((closest.buyAt / closest.px - 1) * 100).toFixed(1)}%` : 'none'} | SPY 5d ${(spy5 * 100).toFixed(1)}%`;
  await notifyImage(`Dip bot watch list ${now.hm} ET`, await reportPng(watchSvg(D)), line, rows.map((x) => `${x.s} $${x.px.toFixed(2)} vs SPY ${(x.ex * 100).toFixed(1)}% buys below $${x.buyAt.toFixed(2)}${x.own ? ' (own it)' : ''}`).join('\n'), { priority: 2, tags: 'eyes' });
}

// Read-only peek at any Robinhood tool: node live-dip.mjs rhcall get_equity_quotes '{"symbols":["AMD"]}'
async function cmdRhCall() {
  const name = process.argv[3] || '', args = JSON.parse(process.argv[4] || '{}');
  if (!/^get_/.test(name)) throw new Error('rhcall only runs read-only get_* tools');
  const { client } = await rh();
  if (!toolMap[name]) { console.log('no such tool: ' + name + '\nread-only tools you can call:\n  ' + Object.keys(toolMap).filter((t) => /^get_/.test(t)).sort().join('\n  ')); return; }
  console.log(JSON.stringify(await call(client, name, { ...acctArgs(name), ...args }), null, 1).slice(0, 4000));   // your account number is filled in automatically
}

// Compare Alpaca and Robinhood data right now, no orders: node live-dip.mjs shadow
async function cmdShadow() {
  const today = ny().date, days = await tradingDays(today);
  const { client } = await rh();
  const a = await gatherSignals({ api, today, days });
  const b = await gatherSignalsRH({ client, call, today, members: a.members, closeMin: closeMins[today] ?? 960 });
  const c = compareSignals(a, b), sa = shadowAlert(c);
  console.log(sa.title + '\n' + sa.body + '\n' + JSON.stringify({ ...c, watch: c.watch.slice(0, 15) }, null, 1));
}

// 'fills': real fills vs the backtest's close / next-open assumptions (reads state.verify; next-day opens from Alpaca daily bars)
// Dec 3: the price each run decided on, for fills saved before verify recorded it: 3:47 run logs (prices_at_order, since Nov 14) and 15-min checks (seen_px / entry price)
export function decidedPrices(state) {
  const out = {};
  for (const h of state.history || []) for (const p of h.placed || []) { const px = p.seen_px ?? h.prices_at_order?.[p.symbol]; if (px > 0) out[`${h.today}:${p.symbol}:${p.side}:close`] ||= { px, bid: p.bid, ask: p.ask }; }
  for (const x of state.intraday || []) for (const p of x.placed || []) { const px = p.seen_px; if (px > 0) out[`${x.today}:${p.symbol}:${p.side}:check`] ||= { px, bid: p.bid, ask: p.ask }; }
  return out;
}
async function cmdFills() {
  const state = loadState(), verify = state.verify || [];
  const syms = [...new Set(verify.flatMap((v) => (v.fills || []).map((f) => f.symbol)))], first = verify.find((v) => (v.fills || []).length)?.today;
  const opens = {};
  if (syms.length && first) {
    for (const feed of ['sip', 'iex']) {
      try {
        const js = await api(DATA, '/v2/stocks/bars?' + new URLSearchParams({ symbols: syms.join(','), timeframe: '1Day', start: first, end: new Date(Date.now() - 16 * 60e3).toISOString(), feed, limit: '10000' }));
        for (const [s, bars] of Object.entries(js.bars || {})) for (let i = 0; i + 1 < bars.length; i++) opens[`${s}:${bars[i].t.slice(0, 10)}`] = bars[i + 1].o;
        if (Object.keys(opens).length) break;
      } catch (e) { console.error('next-open lookup', feed, String(e.message || e).slice(0, 160)); }
    }
  }
  const S = fillStats(verify, opens, (sym) => [BOND, 'BIL', ...POOL].includes(sym), decidedPrices(state));
  console.log(JSON.stringify({ dip_buys: S.dip_buys, dip_sells: S.dip_sells, parking: S.parking, execution: S.exec, fills: S.rows.length }, null, 1));
  console.log(fillsText(S));
  if (!process.argv.includes('quiet')) await notify('Dip bot: real fills vs backtest', fillsText(S), { priority: 2, tags: 'mag' });
}

// ---- sell targets per holding (read-only): +5% price, 5-day average (4 prior closes + price now, like the 3:47 run), days held ----
/** price above which tomorrow's 3:47 check sees the stock above its 5-day average: mean of the last 4 closes (today's close = `now` if the bars don't have today yet) */
export function avgSellAbove(bars, today, now) {
  if (!bars?.length) return null;
  const cl = bars.filter(([d]) => d < today).map(([, c]) => c), todayC = bars.find(([d]) => d === today)?.[1] ?? now;
  if (!(todayC > 0) || cl.length < 3) return null;
  const last4 = [...cl.slice(-3), todayC];
  return last4.reduce((a, b) => a + b, 0) / 4;
}
export function targetsRows({ positions, days, today, prices, closes }) {
  const ti = days.indexOf(today);
  return positions.map((p) => {
    const px = prices[p.symbol], cl = closes[p.symbol] || [], ei = days.indexOf(p.entry_date), age = ei >= 0 && ti >= 0 ? ti - ei : 0;
    const maxHold = p.kind === 'etf' ? ETF_MAX_HOLD : MAX_HOLD, target = p.entry_px * (1 + V32.target);
    const avg5 = px > 0 && cl.length >= EXIT_MA - 1 ? [...cl.slice(-(EXIT_MA - 1)), px].reduce((a, b) => a + b, 0) / EXIT_MA : null;
    let status, hot = false;
    if (!(px > 0)) status = 'no price right now';
    else if (age < 1) status = 'bought today: holds';
    else if (px >= target) { status = '+5% hit: sells next check'; hot = true; }
    else if (age >= maxHold) { status = `time limit: sells 3:47`; hot = true; }
    else if (avg5 != null && px > avg5) { status = 'above avg: may sell 3:47'; hot = true; }
    else status = avg5 != null ? `needs +${((avg5 / px - 1) * 100).toFixed(1)}% to avg` : 'not enough history';
    return { s: p.symbol, entry_px: p.entry_px, px: px ?? null, pl: px > 0 && p.entry_px > 0 ? (px / p.entry_px - 1) * 100 : 0, target, avg5, age, maxHold, status, hot };
  });
}
// ---- transactions ledger (CSV, opens in Excel): backfill older fills Robinhood still lists, or show where it is ----
async function cmdLedgerBackfill() {
  const state = loadState(), { client } = await rh(); const r = await rhRead(client);
  const rows = writeLedger(HOME, readOrders(r.raw.ord), ledgerContext(state, loadSleeve()));
  console.log(`added ${rows.length} fill(s) to ${ledgerPaths(HOME).tx}` + (rows.length ? ` (${rows[0].date_et} .. ${rows.at(-1).date_et})` : ''));
  console.log('Note: sells whose buy happened before the oldest order Robinhood lists have a blank realized P/L.');
}
// year-end check against Robinhood's 1099: every sale with date bought, date sold, proceeds, cost, gain, possible wash sale
function cmdTaxExport() {
  const year = /^\d{4}$/.test(process.argv[3] || '') ? process.argv[3] : ny().date.slice(0, 4);
  const L = loadLedger(HOME), T = taxExport(L.rows, year), out = join(L.P.dir, `tax-${year}.csv`);
  writeFileSync(out, T.csv);
  console.log(`${out}: ${T.rows.length} sale(s) in ${year}`);
  console.log(`short-term: gains $${T.sum.gains.toFixed(2)}, losses $${T.sum.losses.toFixed(2)}, net $${T.sum.net.toFixed(2)}${T.sum.long ? ` | long-term net $${T.sum.long.toFixed(2)}` : ''}`);
  if (T.sum.wash) console.log(`possible wash sales: $${T.sum.wash.toFixed(2)} of losses (bought the same stock again within 30 days)`);
  if (T.sum.unknown) console.log(`${T.sum.unknown} sale(s) without a matching buy in the ledger (bought before it began): cost basis blank, see Robinhood's 1099`);
  console.log("This is a cross-check. Robinhood's 1099-B is the official record for taxes.");
}
// read-only check of the earnings filter: node live-dip.mjs earnings [SYMBOL ...]  (default: what the bot holds)
async function cmdEarnings() {
  const today = ny().date, days = await tradingDays(today), syms = process.argv.slice(3).map((x) => x.toUpperCase());
  const symbols = syms.length ? syms : loadState().positions.map((p) => p.symbol);
  const allDays = [...days, ...(await tradingDaysAhead(today))];
  const r = await earningsSkips({ symbols, today, allDays, home: HOME, ua: E.SEC_USER_AGENT || '' });
  console.log(JSON.stringify({ today, filter: E.EARNINGS_FILTER === '0' ? 'OFF' : 'on', sources: r.status, would_skip: r.skip, checked: symbols }, null, 1));
}
function cmdLedger() {
  const L = loadLedger(HOME);
  console.log(`transactions: ${L.P.tx} (${L.rows.length} rows)\ndaily:        ${L.P.day}\nlast 10:`);
  for (const x of L.rows.slice(-10)) console.log(`  ${x.date_et} ${x.time_et} ${x.bot.padEnd(11)} ${x.side.padEnd(4)} ${x.symbol.padEnd(6)} ${String(x.quantity).padStart(10)} @ ${x.avg_price}  $${x.amount_usd}${x.realized_pl_usd !== '' ? '  P/L $' + x.realized_pl_usd : ''}`);
}

async function cmdTargets() {
  const now = ny(), today = now.date, days = await tradingDays(today), state = loadState();
  const g = state.positions.length ? await gatherSignals({ api, today, days }) : { prices: {}, closes: {} };
  const rows = targetsRows({ positions: state.positions, days, today, prices: g.prices, closes: g.closes });
  const line = rows.length ? rows.map((r) => `${r.s} ${r.pl >= 0 ? '+' : ''}${r.pl.toFixed(1)}%${r.hot ? ' (sell)' : ''}`).join(' | ') : 'No dip holdings';
  console.log(JSON.stringify(rows, null, 1));
  await notifyImage(`Dip bot sell targets ${now.hm} ET`, await reportPng(targetsSvg({ today, time: now.hm, rows })), line,
    rows.map((r) => `${r.s} now $${r.px?.toFixed(2)} (${r.pl.toFixed(1)}%), +5% at $${r.target.toFixed(2)}, 5-day avg $${r.avg5?.toFixed(2)}, day ${r.age}/${r.maxHold}: ${r.status}`).join('\n') || line, { priority: 2, tags: 'dart' });
}

function cmdStatus() {
  const s = loadState();
  console.log(JSON.stringify({ mode: MODE, halted: existsSync(HALT) ? readFileSync(HALT, 'utf8') : false, token_hours_left: Math.round((tokenSecondsLeft() || 0) / 3600), positions: s.positions, peak_equity: s.peak_equity, last_runs: s.history.slice(-3).map((h) => ({ today: h.today, mode: h.mode, placed: h.placed?.length, failed: h.failed?.length, error: h.error })), last_verify: s.verify?.at(-1) }, null, 1));
}

const cmd = process.argv[2];
if (import.meta.url === `file://${process.argv[1]}`) {
  const run = { login: async () => { await login(); console.log('Next: node live-dip.mjs doctor'); }, doctor: cmdDoctor, health: cmdHealth, targets: cmdTargets, trade: () => cmdTrade(), 'report-preview': () => cmdVerify({ preview: true }), 'ledger-backfill': cmdLedgerBackfill, ledger: cmdLedger, 'tax-export': cmdTaxExport, earnings: cmdEarnings, preview: () => cmdTrade({ preview: true }), intraday: () => cmdIntraday(), 'preview-intraday': () => cmdIntraday({ preview: true }), rhcall: cmdRhCall, shadow: cmdShadow, tradable: cmdTradable, verify: cmdVerify, status: cmdStatus, weekly: () => cmdPeriodic('weekly'), fills: cmdFills, deposit: cmdDeposit, monthly: () => cmdPeriodic('monthly'), watch: () => cmdWatch(),
    'ntfy-test': () => notify('Dip bot: test alert', 'If you see this on your phone, alerts from the VM work. ' + new Date().toISOString()),
    'report-test': async () => {
      const a = sampleOrders(); await notifyImage('SAMPLE ' + a.title, await reportPng(ordersSvg(a.data)), 'Sample of the new order alert', a.body, { priority: 2, tags: 'chart_with_upwards_trend' });
      const R = sampleReport(); await notifyImage('SAMPLE ' + reportTitle(R), await reportPng(reportSvg(R)), 'Sample of the new end-of-day table (made-up AMD buy price)', reportText(R), { priority: 2, tags: 'white_check_mark' });
    },
    // read-only check of every live decision vs the rules and the replay (audit.mjs); errors are printed, never sent as a crash alert
    audit: async () => { try { const { audit } = await import('./audit.mjs'); await audit({ home: HOME, api }); } catch (e) { console.error('audit failed:', String(e?.message || e)); process.exitCode = 2; } },
    exit: cmdExit, halt: () => { writeFileSync(HALT, 'Stopped by hand ' + new Date().toISOString()); console.log('halted'); }, resume: () => { try { unlinkSync(HALT); } catch {} console.log('resumed'); } }[cmd];
  if (!run) { console.log('usage: node live-dip.mjs login|doctor|health|trade|preview|intraday|preview-intraday|tradable SYM..|verify|shadow|rhcall get_tool {json}|status|exit SYM [now|cancel]|targets|report-preview|ledger|audit|ledger-backfill|tax-export [year]|earnings [SYM..]|weekly|monthly|watch|fills|ntfy-test|report-test|halt|resume'); process.exit(2); }
  // dead-man pings (healthchecks.io): HC_PING_URL = morning health check, HC_TRADE_URL = every trade-step run (also on holidays, so no false alarms)
  Promise.resolve(run()).then(async () => { if (cmd === 'trade') await ping(process.exitCode ? '/fail' : '', E.HC_TRADE_URL); })
    .catch(async (e) => { console.error(e); await notify('Dip bot: ' + cmd + ' crashed', String(e?.message || e).slice(0, 500), { priority: 4 }); await ping('/fail', cmd === 'trade' ? E.HC_TRADE_URL : E.HC_PING_URL); process.exit(1); });
}
