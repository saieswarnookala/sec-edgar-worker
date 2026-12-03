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

// ---- taxes ----
/** Frontrunner rows of the transactions ledger, in the shape taxYTD() reads ({ date, side, symbol, pl }) */
export const frTaxRows = (rows) => rows.filter((r) => r.bot === 'frontrunner').map((r) => ({ date: r.date_et, side: r.side, symbol: r.symbol, pl: r.realized_pl_usd === '' || r.realized_pl_usd == null ? null : +r.realized_pl_usd }));

export const TAX_COLS = ['description', 'date_acquired', 'date_sold', 'proceeds_usd', 'cost_basis_usd', 'gain_loss_usd', 'term', 'possible_wash_sale', 'bots', 'order_id'];
const dnum = (d) => Date.parse(d + 'T12:00:00Z') / 86400e3;
/** Form 8949-style rows for `year` from the transactions ledger. Lots are matched first in, first out across the whole
 *  account (how the IRS and Robinhood see it), not per bot. A loss sale with another buy of the same stock within 30 days
 *  (before or after, other than the shares it closed) is flagged as a possible wash sale; nothing is adjusted. */
export function taxExport(rows, year) {
  const tx = [...rows].sort((a, b) => (a.date_et + a.time_et < b.date_et + b.time_et ? -1 : 1)), lots = {}, out = [];
  const buys = tx.filter((r) => r.side === 'buy');
  for (const r of tx) {
    const qty = +r.quantity, px = +r.avg_price;
    if (!(qty > 0) || !(px > 0)) continue;
    if (r.side === 'buy') { (lots[r.symbol] ||= []).push({ qty, px, date: r.date_et, id: r.order_id, bot: r.bot }); continue; }
    let left = qty, cost = 0; const used = [], L = lots[r.symbol] || [];
    while (left > 1e-9 && L.length) { const take = Math.min(left, L[0].qty); cost += take * L[0].px; used.push(L[0]); L[0].qty -= take; left -= take; if (L[0].qty <= 1e-9) L.shift(); }
    if (r.date_et.slice(0, 4) !== String(year)) continue;
    const known = left <= 1e-6, proceeds = qty * px, gain = known ? proceeds - cost : null;
    const acq = [...new Set(used.map((u) => u.date))], held = known && acq.length ? Math.max(...used.map((u) => dnum(r.date_et) - dnum(u.date))) : null;
    const ids = new Set(used.map((u) => u.id)), t = dnum(r.date_et);
    const wash = gain != null && gain < 0 && buys.some((b) => b.symbol === r.symbol && !ids.has(b.order_id) && Math.abs(dnum(b.date_et) - t) <= 30);
    out.push({ description: `${+qty.toFixed(6)} sh ${r.symbol}`, date_acquired: !known ? '' : acq.length === 1 ? acq[0] : 'VARIOUS', date_sold: r.date_et,
      proceeds_usd: +proceeds.toFixed(2), cost_basis_usd: known ? +cost.toFixed(2) : '', gain_loss_usd: gain == null ? '' : +gain.toFixed(2),
      term: held == null ? '' : held > 365 ? 'long' : 'short', possible_wash_sale: wash ? 'yes' : '', bots: [...new Set([r.bot, ...used.map((u) => u.bot)])].join('+'), order_id: r.order_id });
  }
  const st = out.filter((x) => x.term === 'short' && x.gain_loss_usd !== ''), sum = {
    gains: st.filter((x) => x.gain_loss_usd > 0).reduce((a, x) => a + x.gain_loss_usd, 0), losses: -st.filter((x) => x.gain_loss_usd < 0).reduce((a, x) => a + x.gain_loss_usd, 0),
    long: out.filter((x) => x.term === 'long').reduce((a, x) => a + x.gain_loss_usd, 0), wash: -out.filter((x) => x.possible_wash_sale).reduce((a, x) => a + x.gain_loss_usd, 0),
    unknown: out.filter((x) => x.cost_basis_usd === '').length };
  sum.net = sum.gains - sum.losses;
  return { rows: out, sum, csv: [TAX_COLS.join(','), ...out.map((x) => csvLine(TAX_COLS, x))].join('\n') + '\n' };
}
