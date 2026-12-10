#!/usr/bin/env node
// Paper Robinhood for bot 22 "Live mirror". Research only, not financial advice.
//
// The live dip bot (live/live-dip.mjs) can send every Robinhood call through `claude -p` (EXECUTOR=claude, CLAUDE_BIN=...).
// This file stands in for that program: it answers the same Robinhood tools from a VIRTUAL account kept in a JSON file,
// using the same protocol as live/test-fixtures/fake-claude.mjs. So the mirror runs the live bot's own code, unchanged,
// and only the broker is pretend. It never talks to Robinhood.
//
// Fills: market orders fill at once at Alpaca's latest IEX trade, the same price the live bot decides on
// (gatherSignals: latestTrade.p, then minuteBar.c, then dailyBar.c). After 4 pm ET, holdings are valued at the daily close.
// Cash earns PAPER_RH_CASH_APY a year (default 4%, like Robinhood Gold), credited once a day. Cash dividends are credited
// on their ex-date from Alpaca's corporate-actions data (best effort). Every symbol is treated as fractional-tradable.
//
// Env: PAPER_RH_STATE = the account file (required; created by scripts/live-mirror.mjs seed).
//      APCA_API_KEY_ID / APCA_API_SECRET_KEY = Alpaca market data.
//      PAPER_RH_PRICES = JSON {"SYM": price} for offline tests (then nothing is fetched).
import { readFileSync, writeFileSync, renameSync, existsSync } from 'node:fs';
import { randomUUID } from 'node:crypto';

const DATA = 'https://data.alpaca.markets';
const r6 = (x) => Math.floor(x * 1e6 + 1e-9) / 1e6;
const nyParts = (d = new Date()) => Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }).formatToParts(d).map((x) => [x.type, x.value]));
export const nyDate = (d = new Date()) => { const p = nyParts(d); return `${p.year}-${p.month}-${p.day}`; };
const nyMin = (d = new Date()) => { const p = nyParts(d); return +p.hour * 60 + +p.minute; };

export function loadAccount(file) {
  if (!file || !existsSync(file)) throw new Error(`paper account not found (${file || 'PAPER_RH_STATE not set'}): run scripts/live-mirror.mjs seed first`);
  return JSON.parse(readFileSync(file, 'utf8'));
}
export function saveAccount(file, st) { const tmp = file + '.tmp'; writeFileSync(tmp, JSON.stringify(st, null, 1)); renameSync(tmp, file); }

async function alpaca(path) {
  const r = await fetch(DATA + path, { headers: { 'APCA-API-KEY-ID': process.env.APCA_API_KEY_ID || '', 'APCA-API-SECRET-KEY': process.env.APCA_API_SECRET_KEY || '' }, signal: AbortSignal.timeout(20000) });
  const t = await r.text(); if (!r.ok) throw new Error(`${r.status} ${path.split('?')[0]}: ${t.slice(0, 200)}`);
  return t ? JSON.parse(t) : null;
}
// latest prices, same order of preference as gatherSignals; after the close, the day's official bar close
export async function prices(symbols, { now = new Date() } = {}) {
  const syms = [...new Set(symbols)].filter(Boolean);
  if (process.env.PAPER_RH_PRICES) { const p = JSON.parse(process.env.PAPER_RH_PRICES); return Object.fromEntries(syms.filter((s) => p[s] > 0).map((s) => [s, +p[s]])); }
  const out = {}, afterClose = nyMin(now) >= 16 * 60;
  for (let i = 0; i < syms.length; i += 200) {
    const js = await alpaca('/v2/stocks/snapshots?' + new URLSearchParams({ symbols: syms.slice(i, i + 200).join(','), feed: 'iex' }));
    for (const [s, v] of Object.entries(js || {})) {
      const px = afterClose && v?.dailyBar?.c > 0 && String(v.dailyBar.t || '').slice(0, 10) === nyDate(now) ? v.dailyBar.c : v?.latestTrade?.p || v?.minuteBar?.c || v?.dailyBar?.c;
      if (px > 0) out[s] = px;
    }
  }
  return out;
}
// once per New York day: cash interest for the days since the last credit, and cash dividends whose ex-date has passed
export async function accrue(st, { today = nyDate(), apy = +(process.env.PAPER_RH_CASH_APY ?? 0.04), fetchDivs = null } = {}) {
  const last = st.accrued_through || today;
  if (last >= today) { st.accrued_through = today; return []; }
  const days = Math.round((Date.parse(today + 'T12:00:00Z') - Date.parse(last + 'T12:00:00Z')) / 864e5), notes = [];
  if (st.cash > 0 && days > 0 && apy > 0) { const i = st.cash * ((1 + apy) ** (days / 365) - 1); st.cash += i; st.interest = (st.interest || 0) + i; notes.push(`interest $${i.toFixed(4)} (${days} day(s))`); }
  const held = Object.entries(st.positions || {}).filter(([, p]) => p.qty > 0).map(([s]) => s);
  if (held.length && !process.env.PAPER_RH_PRICES) {
    try {
      const divs = fetchDivs ? await fetchDivs(held, last, today) : await alpacaDividends(held, last, today);
      for (const d of divs) {
        const p = st.positions[d.symbol]; if (!(p?.qty > 0) || !(d.rate > 0)) continue;
        const key = `${d.symbol}|${d.ex_date}`; st.dividends = st.dividends || [];
        if (st.dividends.some((x) => x.key === key)) continue;
        const amt = p.qty * d.rate; st.cash += amt; st.dividends.push({ key, symbol: d.symbol, ex_date: d.ex_date, rate: d.rate, qty: p.qty, amount: +amt.toFixed(4) });
        notes.push(`dividend ${d.symbol} $${amt.toFixed(4)}`);
      }
    } catch (e) { st.errors = [...(st.errors || []), { at: new Date().toISOString(), what: 'dividends', error: String(e.message || e).slice(0, 200) }].slice(-20); }
  }
  st.accrued_through = today;
  return notes;
}
// Alpaca corporate actions: cash dividends with an ex-date after `from` and up to `to`
async function alpacaDividends(symbols, from, to) {
  const start = new Date(Date.parse(from + 'T12:00:00Z') + 864e5).toISOString().slice(0, 10);
  const js = await alpaca('/v1/corporate-actions?' + new URLSearchParams({ symbols: symbols.join(','), types: 'cash_dividend', start, end: to, limit: '1000' }));
  return (js?.corporate_actions?.cash_dividends || []).map((d) => ({ symbol: d.symbol, ex_date: d.ex_date, rate: +d.rate })).filter((d) => d.ex_date > from && d.ex_date <= to);
}
const equityOf = (st, px) => st.cash + Object.entries(st.positions || {}).reduce((a, [s, p]) => a + p.qty * (px[s] ?? p.last_px ?? p.avg), 0);

// One Robinhood tool call against the paper account. Returns { data } or { error }.
export async function handle(st, name, input, { now = new Date() } = {}) {
  if (name === 'get_accounts') return { data: { accounts: [{ account_number: st.account, agentic_allowed: true, type: 'paper (bot 22 live mirror)' }] } };
  if (input?.account_number != null && input.account_number !== st.account) return { error: `unknown account ${input.account_number}` };
  if (name === 'get_portfolio') {
    await accrue(st, { today: nyDate(now) });
    const px = await prices(Object.keys(st.positions || {}), { now });
    for (const [s, p] of Object.entries(st.positions || {})) if (px[s]) p.last_px = px[s];
    return { data: { total_value: equityOf(st, px).toFixed(2), buying_power: Math.max(0, st.cash).toFixed(2) } };
  }
  if (name === 'get_equity_positions') return { data: { positions: Object.entries(st.positions || {}).filter(([, p]) => p.qty > 0).map(([symbol, p]) => ({ symbol, quantity: String(p.qty), average_buy_price: p.avg.toFixed(4) })) } };
  if (name === 'get_equity_orders') return { data: { orders: [...(st.orders || [])].reverse().slice(0, 200) } };
  if (name === 'get_equity_tradability') return { data: { symbol: input?.symbol ?? input?.symbols, fractional_tradability: 'tradable' } };
  if (name === 'review_equity_order') return { data: { ok: true, note: 'paper account' } };
  if (name === 'place_equity_order') {
    const sym = String(input.symbol || '').toUpperCase(), side = String(input.side || '').toLowerCase();
    if (!/^[A-Z.]{1,8}$/.test(sym) || !['buy', 'sell'].includes(side)) return { error: `bad order ${JSON.stringify(input)}` };
    if (String(input.type || 'market').toLowerCase() !== 'market') return { error: 'paper account takes market orders only' };
    st.orders = st.orders || [];
    const dup = input.ref_id && st.orders.find((o) => o.ref_id === input.ref_id);
    if (dup) return { data: { id: dup.id, state: dup.state, note: 'same ref_id: order already placed' } };
    const px = (await prices([sym], { now }))[sym];
    if (!(px > 0)) return { error: `no price for ${sym}` };
    const p = st.positions[sym] || { qty: 0, avg: 0 };
    let qty;
    if (side === 'buy') {
      qty = input.dollar_amount != null ? r6(+input.dollar_amount / px) : r6(+input.quantity);
      if (!(qty > 0)) return { error: 'zero quantity' };
      const cost = qty * px;
      if (cost > st.cash + 0.01) return { error: `insufficient buying power: need $${cost.toFixed(2)}, have $${st.cash.toFixed(2)}` };
      st.cash -= cost; p.avg = (p.qty * p.avg + cost) / (p.qty + qty); p.qty = r6(p.qty + qty);
    } else {
      qty = r6(+input.quantity);
      if (!(qty > 0)) return { error: 'zero quantity' };
      if (qty > p.qty + 1e-6) return { error: `cannot sell ${qty} ${sym}: holding ${p.qty}` };
      qty = Math.min(qty, p.qty); st.cash += qty * px; p.qty = r6(p.qty - qty);
    }
    p.last_px = px;
    if (p.qty > 1e-6) st.positions[sym] = p; else delete st.positions[sym];
    const o = { id: randomUUID(), ref_id: input.ref_id ?? null, symbol: sym, side, type: 'market', state: 'filled', created_at: now.toISOString(), quantity: String(qty), cumulative_quantity: String(qty), average_price: px.toFixed(4), ...(input.dollar_amount != null ? { dollar_amount: String(input.dollar_amount) } : {}) };
    st.orders.push(o); st.orders = st.orders.slice(-1500);
    return { data: { id: o.id, state: 'filled', average_price: o.average_price, cumulative_quantity: o.cumulative_quantity } };
  }
  return { error: `tool ${name} is not available on the paper account` };
}

// `claude -p` stand-in: one tool call per process, answered as Claude Code stream-json events
async function main() {
  const argv = process.argv, prompt = argv[argv.indexOf('-p') + 1] || '';
  const allowed = argv.includes('--allowedTools') ? argv[argv.indexOf('--allowedTools') + 1] : '';
  const out = (o) => process.stdout.write(JSON.stringify(o) + '\n');
  out({ type: 'system', subtype: 'init', tools: [allowed] });
  const m = prompt.match(/Call the tool (mcp__robinhood__(\w+)) exactly once with exactly these arguments, unchanged:\n(.*)\n/);
  if (!m) { out({ type: 'result', result: '[]' }); return; }
  const [, full, name, json] = m, input = JSON.parse(json), file = process.env.PAPER_RH_STATE;
  let res;
  try {
    const st = loadAccount(file);
    res = await handle(st, name, input);
    if (name === 'place_equity_order' || name === 'get_portfolio') saveAccount(file, st);
  } catch (e) { res = { error: String(e.message || e).slice(0, 300) }; }
  out({ type: 'assistant', message: { content: [{ type: 'tool_use', id: 'tu1', name: full, input }] } });
  out({ type: 'user', message: { content: [{ type: 'tool_result', tool_use_id: 'tu1', is_error: !!res.error, content: [{ type: 'text', text: res.error ? res.error : JSON.stringify(res.data) }] }] } });
  out({ type: 'assistant', message: { content: [{ type: 'text', text: 'DONE' }] } });
  out({ type: 'result', subtype: 'success', result: 'DONE', is_error: false });
}
if (process.argv[1] && import.meta.url === `file://${process.argv[1]}`) main();
