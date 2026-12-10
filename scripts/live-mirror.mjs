#!/usr/bin/env node
// Bot 22 "Live mirror": runs the LIVE dip bot's own program (live/live-dip.mjs, LIVE_STRATEGY=v32) on a paper account,
// so its rules are identical to the live bot all the time: any change to the live code is picked up automatically.
// Only the broker is pretend (scripts/paper-rh.mjs). Research only, not financial advice.
//
// What stays different from the real account (by design, and small):
//   * fills: the paper account fills at Alpaca's latest IEX trade, which is the price the live bot decides on; real Robinhood
//     fills have been about 0.05% worse than the close. The mirror-vs-live gap therefore measures real execution cost.
//   * timing: GitHub starts each run up to a minute or two after the VM's timer (same 15-minute checks, 3:50 pm trade step).
//   * things done by hand on the real account (`exit SYM`, deposits) are not copied.
//   * every stock counts as fractional-tradable; cash earns 4% a year (Robinhood Gold); dividends are credited on ex-date.
//
// Commands:
//   auto                 what the VM's timers would do now: the 15-minute check, the 3:47 pm trade step, the after-close verify
//                        (each one checks the clock and Alpaca's calendar itself and does nothing outside its window)
//   intraday | trade | verify | status | preview | preview-intraday    run that live command on the paper account
//   seed <status.json> [KEY=VALUE ...]   start the paper account from `node live-dip.mjs status` on the VM (same holdings,
//                        same positions, same peak) plus the VM's decision settings (EQUITY_CAP, MAX_ORDER_USD, ...)
import { spawnSync } from 'node:child_process';
import { readFileSync, writeFileSync, existsSync, mkdirSync } from 'node:fs';
import { join, dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
export const HOME = process.env.MIRROR_HOME ? resolve(process.env.MIRROR_HOME) : join(ROOT, 'data', 'live_mirror');
export const ACCOUNT = 'PAPER22MIRROR';
const PAPER_RH = join(ROOT, 'scripts', 'paper-rh.mjs');
// settings the mirror must always have (the file wins over the environment inside live-dip.mjs, so they can't be overridden)
const FIXED = { LIVE_MODE: 'live', LIVE_STRATEGY: 'v32', EXECUTOR: 'claude', CLAUDE_MCP_SERVER: 'robinhood', RH_ACCOUNT: ACCOUNT, RH_SHADOW: '0', NTFY_IMAGES: '0', ACCOUNT_TYPE: 'regular' };
// VM settings that change decisions; anything else (alerts, tokens, health pings) is never copied
export const DECISION_KEYS = ['EQUITY_CAP', 'MAX_ORDER_USD', 'MAX_DRAWDOWN', 'EARNINGS_FILTER', 'INTRADAY_MODE', 'TAX_RATE'];

// Robinhood tool schemas the live bot reads from tools.json (same field names as Robinhood's agentic MCP)
export const TOOLS = [
  { name: 'get_accounts', description: 'List accounts', inputSchema: { type: 'object', properties: {} } },
  { name: 'get_portfolio', description: 'Portfolio value and buying power', inputSchema: { type: 'object', properties: { account_number: { type: 'string' } } } },
  { name: 'get_equity_positions', description: 'Stock positions', inputSchema: { type: 'object', properties: { account_number: { type: 'string' } } } },
  { name: 'get_equity_orders', description: 'Recent stock orders', inputSchema: { type: 'object', properties: { account_number: { type: 'string' } } } },
  { name: 'get_equity_tradability', description: 'Fractional tradability', inputSchema: { type: 'object', properties: { account_number: { type: 'string' }, symbol: { type: 'string' } } } },
  { name: 'review_equity_order', description: 'Review an order', inputSchema: { type: 'object', properties: { account_number: { type: 'string' }, symbol: { type: 'string' }, side: { type: 'string' }, type: { type: 'string' }, quantity: { type: 'string' }, dollar_amount: { type: 'string' }, time_in_force: { type: 'string' }, market_hours: { type: 'string' }, ref_id: { type: 'string' } }, required: ['account_number', 'symbol', 'side', 'type'] } },
  { name: 'place_equity_order', description: 'Place a stock order', inputSchema: { type: 'object', properties: { account_number: { type: 'string' }, symbol: { type: 'string' }, side: { type: 'string' }, type: { type: 'string' }, quantity: { type: 'string' }, dollar_amount: { type: 'string' }, time_in_force: { type: 'string' }, market_hours: { type: 'string' }, ref_id: { type: 'string' } }, required: ['account_number', 'symbol', 'side', 'type'] } },
];

export function configText(extra = {}) {
  const lines = ['# Bot 22 live mirror: paper account. Written by scripts/live-mirror.mjs; no secrets here.', '# Fixed (never change):'];
  for (const [k, v] of Object.entries(FIXED)) lines.push(`${k}=${v}`);
  lines.push('# Copied from the VM config (decision settings only):');
  for (const k of DECISION_KEYS) if (extra[k] != null && extra[k] !== '') lines.push(`${k}=${extra[k]}`);
  return lines.join('\n') + '\n';
}
const parseKV = (args) => Object.fromEntries(args.map((a) => a.match(/^([A-Z_][A-Z0-9_]*)=(.*)$/)).filter(Boolean).map((m) => [m[1], m[2]]));

// Build the paper account + bot state from the VM's `status` output (its last_verify has every holding's shares and close).
export function seedFrom(status, { today = new Date().toISOString().slice(0, 10) } = {}) {
  const lv = status?.last_verify;
  if (!lv?.snap || !(lv.equity > 0)) throw new Error('status has no last_verify with holdings (run it after the 4:35 pm ET report)');
  const positions = {}; let held = 0;
  for (const [s, [q, c]] of Object.entries(lv.snap)) {
    if (!(q > 0) || !(c > 0)) throw new Error(`no close for ${s}`);
    const dip = (status.positions || []).find((p) => p.symbol === s);
    positions[s] = { qty: q, avg: dip?.entry_px > 0 ? dip.entry_px : c, last_px: c }; held += q * c;
  }
  const cash = +(lv.equity - held).toFixed(6);
  if (cash < -1) throw new Error(`holdings ($${held.toFixed(2)}) are worth more than the account ($${lv.equity})`);
  const account = { account: ACCOUNT, cash: Math.max(0, cash), positions, orders: [], accrued_through: lv.today, seeded: { from: 'VM status', live_day: lv.today, live_equity: lv.equity, at: today } };
  const state = { positions: (status.positions || []).map((p) => ({ ...p })), history: [], intraday: [], verify: [lv], peak_equity: status.peak_equity ?? lv.equity, start_equity: lv.equity, seeded: account.seeded };
  return { account, state };
}

function codeVersion() {
  const r = spawnSync('git', ['log', '-1', '--format=%h %cs', '--', 'live', 'scripts/paper-dip.mjs', 'scripts/paper-v32.mjs', 'scripts/clear-leader.mjs', 'scripts/dip-watch.mjs'], { cwd: ROOT, encoding: 'utf8' });
  return (r.stdout || '').trim() || 'unknown';
}
export function runEnv() {
  const env = { ...process.env, SENTINEL_HOME: HOME, CLAUDE_BIN: PAPER_RH, PAPER_RH_STATE: join(HOME, 'rh.json'), LOSS_SALES_FILE: join(HOME, 'loss-sales.json'), ...FIXED };
  for (const k of ['NTFY_TOPIC', 'NTFY_URL', 'HC_PING_URL', 'HC_TRADE_URL', 'RH_TOKEN', 'RH_REFRESH_TOKEN', 'EQUITY_CAP', 'MAX_ORDER_USD', 'INTRADAY_MODE', 'EARNINGS_FILTER']) delete env[k];   // decision keys come only from config.env
  return env;
}
// refuse anything that could reach a real broker
export function safetyCheck(home = HOME) {
  const cfg = existsSync(join(home, 'config.env')) ? readFileSync(join(home, 'config.env'), 'utf8') : '';
  const problems = [];
  if (!existsSync(join(home, 'rh.json'))) problems.push('paper account not seeded (data/live_mirror/rh.json missing)');
  if (!/^EXECUTOR=claude$/m.test(cfg)) problems.push('config.env must say EXECUTOR=claude');
  if (!new RegExp(`^RH_ACCOUNT=${ACCOUNT}$`, 'm').test(cfg)) problems.push(`config.env must say RH_ACCOUNT=${ACCOUNT}`);
  if (/^(NTFY_TOPIC|CLAUDE_BIN|SENTINEL_HOME)=/m.test(cfg)) problems.push('config.env must not set NTFY_TOPIC, CLAUDE_BIN or SENTINEL_HOME');
  if (existsSync(join(home, 'rh.json')) && JSON.parse(readFileSync(join(home, 'rh.json'), 'utf8')).account !== ACCOUNT) problems.push('rh.json is not the paper account');
  return problems;
}

function runLive(cmd) {
  const r = spawnSync(process.execPath, [join(ROOT, 'live', 'live-dip.mjs'), ...cmd.split(' ')], { cwd: join(ROOT, 'live'), env: runEnv(), encoding: 'utf8', timeout: 12 * 60e3, maxBuffer: 64 * 1024 * 1024 });
  const outText = (r.stdout || '') + (r.stderr ? '\n[stderr]\n' + r.stderr : '');
  console.log(`===== live-dip.mjs ${cmd} (exit ${r.status}) =====\n` + outText.slice(-8000));
  return { cmd, exit: r.status, acted: !/^(outside |market closed|verify skip|intraday checks run only|already traded|another run)/m.test(r.stdout || '') };
}

function main() {
  const cmd = process.argv[2] || 'auto';
  mkdirSync(HOME, { recursive: true });
  if (cmd === 'seed') {
    const file = process.argv[3]; if (!file) throw new Error('usage: node scripts/live-mirror.mjs seed status.json [EQUITY_CAP=.. MAX_ORDER_USD=..]');
    if (existsSync(join(HOME, 'rh.json')) && process.env.RESEED !== '1') throw new Error('already seeded (set RESEED=1 to start again from a new VM status)');
    const { account, state } = seedFrom(JSON.parse(readFileSync(file, 'utf8')));
    writeFileSync(join(HOME, 'rh.json'), JSON.stringify(account, null, 1));
    writeFileSync(join(HOME, 'dip-state.json'), JSON.stringify(state, null, 1));
    writeFileSync(join(HOME, 'config.env'), configText(parseKV(process.argv.slice(4))));
    writeFileSync(join(HOME, 'tools.json'), JSON.stringify(TOOLS, null, 1));
    writeFileSync(join(HOME, '.gitignore'), 'run.lock\n*.tmp\n');
    console.log('seeded', JSON.stringify({ cash: account.cash, positions: Object.keys(account.positions), dip_positions: state.positions.map((p) => p.symbol), peak: state.peak_equity }));
    return;
  }
  const problems = safetyCheck(); if (problems.length) { console.log('live mirror not run:', problems.join('; ')); process.exitCode = problems.some((p) => /not seeded/.test(p)) ? 0 : 1; return; }
  if (!existsSync(join(HOME, 'tools.json'))) writeFileSync(join(HOME, 'tools.json'), JSON.stringify(TOOLS, null, 1));
  const cmds = cmd === 'auto' ? ['intraday', 'trade', 'verify'] : [cmd];
  const ran = cmds.map(runLive);
  const metaF = join(HOME, 'mirror.json'), meta = existsSync(metaF) ? JSON.parse(readFileSync(metaF, 'utf8')) : { runs: [] };
  meta.code_version = codeVersion(); meta.note = 'Bot 22 live mirror: live/live-dip.mjs on a paper account. Research only, not financial advice.';
  if (ran.some((x) => x.acted) || cmd !== 'auto') meta.runs = [...meta.runs, { at: new Date().toISOString(), code: meta.code_version, ran: ran.filter((x) => x.acted || cmd !== 'auto') }].slice(-300);
  writeFileSync(metaF, JSON.stringify(meta, null, 1));
  if (ran.some((x) => x.exit)) process.exitCode = 1;
}
if (process.argv[1] && import.meta.url === `file://${process.argv[1]}`) { try { main(); } catch (e) { console.error(String(e.message || e)); process.exit(1); } }
