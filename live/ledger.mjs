// Transactions ledger: every filled order in the Robinhood MCP account, written to CSV files that open in Excel.
//   ~/.sentinel-live/ledger/transactions.csv   one row per filled order (dip bot, Frontrunner slice, or anything else)
//   ~/.sentinel-live/ledger/daily.csv          one row per trading day: account value, cash, Frontrunner slice, money added
//   ~/.sentinel-live/ledger/lots.json          open buy lots per bot+symbol (first in, first out) for the realized P/L column
// Append-only, one row per Robinhood order id (never written twice). Written by 'verify' after the close; 'ledger-backfill'
// adds older fills Robinhood still lists. Realized P/L here is per bot (FIFO); for taxes, Robinhood's 1099 is the record.
import { existsSync, mkdirSync, readFileSync, appendFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

export const TX_COLS = ['date_et', 'time_et', 'bot', 'symbol', 'side', 'quantity', 'avg_price', 'amount_usd', 'realized_pl_usd', 'cost_basis_usd', 'reason', 'run', 'order_id'];
export const DAY_COLS = ['date_et', 'account_total_usd', 'dip_bot_usd', 'dip_cash_usd', 'frontrunner_usd', 'money_added_usd', 'dip_positions', 'realized_today_usd'];

const q = (v) => { if (v == null) return ''; const s = String(v); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
export const csvLine = (cols, row) => cols.map((c) => q(row[c])).join(',');
export function parseCsv(text) {
  const rows = []; let row = [], cur = '', inq = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (inq) { if (ch === '"') { if (text[i + 1] === '"') { cur += '"'; i++; } else inq = false; } else cur += ch; }
    else if (ch === '"') inq = true;
    else if (ch === ',') { row.push(cur); cur = ''; }
    else if (ch === '\n') { row.push(cur); rows.push(row); row = []; cur = ''; }
    else if (ch !== '\r') cur += ch;
  }
  if (cur || row.length) { row.push(cur); rows.push(row); }
  const [h, ...body] = rows; return h ? body.filter((r) => r.length > 1).map((r) => Object.fromEntries(h.map((k, i) => [k, r[i] ?? '']))) : [];
}

const etParts = (iso) => {
  const p = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' })
    .formatToParts(new Date(iso)).map((x) => [x.type, x.value]));
  return { date: `${p.year}-${p.month}-${p.day}`, time: `${p.hour}:${p.minute}:${p.second}` };
};
const r6 = (x) => +(+x).toFixed(6), r2 = (x) => +(+x).toFixed(2);

/** filled orders -> ledger rows, oldest first, with FIFO realized P/L per bot+symbol. Mutates `lots`. Skips ids in `seen`.
 *  botOf(order) -> 'dip' | 'frontrunner' | 'other';  whyOf(order) -> reason text;  runOf(order) -> 'check' | 'close' | '' */
export function ledgerRows(orders, { lots = {}, seen = new Set(), botOf = () => 'other', whyOf = () => '', runOf = () => '' } = {}) {
  const fills = orders.filter((o) => o.id && !seen.has(String(o.id)) && /fill/.test(o.state || '') && +o.avg_price > 0 && +(o.filled_qty ?? o.quantity) > 0)
    .sort((a, b) => new Date(a.created_at) - new Date(b.created_at));
  const out = [];
  for (const o of fills) {
    const qty = +(o.filled_qty ?? o.quantity), px = +o.avg_price, bot = botOf(o), key = `${bot}:${o.symbol}`, { date, time } = etParts(o.created_at);
    const row = { date_et: date, time_et: time, bot, symbol: o.symbol, side: o.side, quantity: r6(qty), avg_price: +px.toFixed(4), amount_usd: r2(qty * px), reason: whyOf(o) || '', run: runOf(o) || '', order_id: String(o.id) };
    if (o.side === 'buy') (lots[key] ||= []).push({ qty, px, date });
    else {
      let left = qty, cost = 0; const L = lots[key] || [];
      while (left > 1e-9 && L.length) { const take = Math.min(left, L[0].qty); cost += take * L[0].px; L[0].qty -= take; left -= take; if (L[0].qty <= 1e-9) L.shift(); }
      if (left <= 1e-6) { row.cost_basis_usd = r2(cost); row.realized_pl_usd = r2(qty * px - cost); }   // unknown buy (before the ledger began) -> left blank
      lots[key] = L;
    }
    seen.add(String(o.id)); out.push(row);
  }
  return out;
}

export function ledgerPaths(home) { const dir = join(home, 'ledger'); return { dir, tx: join(dir, 'transactions.csv'), day: join(dir, 'daily.csv'), lots: join(dir, 'lots.json') }; }
export function loadLedger(home) {
  const P = ledgerPaths(home);
  const rows = existsSync(P.tx) ? parseCsv(readFileSync(P.tx, 'utf8')) : [];
  const lots = existsSync(P.lots) ? JSON.parse(readFileSync(P.lots, 'utf8')) : {};
  return { P, rows, lots, seen: new Set(rows.map((r) => r.order_id).filter(Boolean)) };
}
/** append new fills (and optionally a daily row) to the CSV files; returns the rows written */
export function writeLedger(home, orders, opts = {}, day = null) {
  const L = loadLedger(home); mkdirSync(L.P.dir, { recursive: true });
  const rows = ledgerRows(orders, { ...opts, lots: L.lots, seen: L.seen });
  if (!existsSync(L.P.tx)) writeFileSync(L.P.tx, TX_COLS.join(',') + '\n');
  if (rows.length) appendFileSync(L.P.tx, rows.map((r) => csvLine(TX_COLS, r)).join('\n') + '\n');
  writeFileSync(L.P.lots, JSON.stringify(L.lots));
  if (day) {
    const have = existsSync(L.P.day) ? parseCsv(readFileSync(L.P.day, 'utf8')) : [];
    if (!existsSync(L.P.day)) writeFileSync(L.P.day, DAY_COLS.join(',') + '\n');
    if (!have.some((r) => r.date_et === day.date_et)) appendFileSync(L.P.day, csvLine(DAY_COLS, day) + '\n');
  }
  return rows;
}
