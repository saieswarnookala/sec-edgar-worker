// Phone commands for the dip bot over a private ntfy topic (read-only + one brake).
//
// Send "<CMD_CODE> <command>" to NTFY_CMD_TOPIC (ntfy web app, or an iPhone Shortcut). Replies arrive on the normal
// alerts topic as image cards. Messages without the right code are ignored silently.
//
//   status   holdings, halted?, login hours left, last runs        preview  what the 3:47 run would do now (no orders)
//   health   account value, cash, Robinhood login                   targets  sell targets per holding (+5%, 5-day average)
//   halt     stop the bot (resume needs the terminal)                help     this list
//
// Safety: no buy/sell/resume/deposit commands; nothing runs 3:30-4:05 pm ET (the trade runs); 1 command a minute;
// only messages from the last 2 minutes count (no replays after a restart). Outbound connections only.
// config.env: NTFY_CMD_TOPIC=<long random name, not NTFY_TOPIC>   CMD_CODE=<6+ characters>
// Run: node cmd-listen.mjs          (systemd: bash setup-cmd.sh)        Test: node test-live.mjs
import { spawn } from 'node:child_process';
import { readFileSync, writeFileSync, existsSync, appendFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { timingSafeEqual, createHash } from 'node:crypto';
import { HOME } from './rh-client.mjs';
import { notify } from './live-dip.mjs';

const E = process.env, HERE = dirname(fileURLToPath(import.meta.url));
const SINCE = join(HOME, 'cmd-since'), LOG = join(HOME, 'cmd.log');
export const COMMANDS = ['status', 'preview', 'health', 'targets', 'halt', 'help'];
export const QUIET = { from: 15 * 60 + 30, to: 16 * 60 + 5 };          // 3:30-4:05 pm ET: the 3:38 and 3:47 runs
export const MAX_AGE_S = 120, GAP_S = 60;

const same = (a, b) => { const h = (x) => createHash('sha256').update(String(x)).digest(); return timingSafeEqual(h(a), h(b)); };
/** "<code> <command>" -> { cmd } | { ignore: reason }. Wrong or missing code -> ignore (never answered). */
export function parseCommand(text, code) {
  const parts = String(text ?? '').trim().split(/\s+/);
  if (!code || String(code).length < 6) return { ignore: 'CMD_CODE missing or shorter than 6 characters' };
  if (parts.length < 2 || !same(parts[0], code)) return { ignore: 'bad code' };
  const cmd = parts[1].toLowerCase();
  return COMMANDS.includes(cmd) ? { cmd } : { cmd: 'help', unknown: cmd };
}
export const nyMinute = (d = new Date()) => { const p = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', hourCycle: 'h23', hour: '2-digit', minute: '2-digit' }).formatToParts(d).map((x) => [x.type, x.value])); return +p.hour * 60 + +p.minute; };
export const quietNow = (min) => min >= QUIET.from && min < QUIET.to;
/** decide what to do with one ntfy message. state = { lastRun } (unix seconds). */
export function gate(msg, { code, nowS, nyMin, state }) {
  if (msg?.event !== 'message') return { skip: 'not a message' };
  if (nowS - (msg.time || 0) > MAX_AGE_S) return { skip: 'older than 2 minutes' };
  const p = parseCommand(msg.message, code);
  if (p.ignore) return { skip: p.ignore };
  if (quietNow(nyMin)) return { reply: 'Not now: the bot trades between 3:30 and 4:05 pm ET. Try again after 4:05.', cmd: p.cmd };
  if (state.lastRun && nowS - state.lastRun < GAP_S) return { reply: 'One command a minute, please. Try again shortly.', cmd: p.cmd };
  return { run: p.cmd, unknown: p.unknown };
}
const HELP = 'Commands (send "<code> <command>"):\nstatus: holdings, halted?, login hours left\npreview: what the 3:47 run would do now (no orders)\nhealth: account value, cash, login\ntargets: sell targets per holding\nhalt: stop the bot (resume needs the terminal)\nNothing runs 3:30-4:05 pm ET.';

/** turn the JSON a live-dip command prints into a short reply */
export function summarize(cmd, out) {
  let j = null; try { j = JSON.parse(out.slice(out.indexOf('{'), out.lastIndexOf('}') + 1)); } catch {}
  if (!j) return out.trim().split('\n').slice(-12).join('\n') || 'no output';
  if (cmd === 'health') return [`Status: ${j.ok ? 'OK' : 'PROBLEM'} · mode ${j.mode}`, j.equity != null ? `Account: $${(+j.equity).toFixed(2)}` : null,
    j.buying_power != null ? `Cash: $${(+j.buying_power).toFixed(2)}` : null, j.reserved_for ? `Reserved for ${j.reserved_for}: $${(+j.reserved_value).toFixed(2)}` : null,
    j.token_hours_left != null ? `Robinhood login: ${j.token_hours_left} h left` : null, j.error ? `Error: ${j.error}` : null].filter(Boolean).join('\n');
  if (cmd === 'status') return [`Mode: ${j.mode}${j.halted ? ' · HALTED: ' + j.halted : ' · running'}`, `Robinhood login: ${j.token_hours_left} h left`,
    `Holdings (${(j.positions || []).length}): ${(j.positions || []).map((p) => `${p.symbol} (since ${p.entry_date})`).join(', ') || 'none'}`,
    ...(j.last_runs || []).map((r) => `Run ${r.today}: ${r.placed ?? 0} placed, ${r.failed ?? 0} failed${r.error ? ', error ' + String(r.error).slice(0, 80) : ''}`)].join('\n');
  return JSON.stringify(j).slice(0, 600);
}

function runLive(args, timeoutMs = 5 * 60e3) {
  return new Promise((res) => {
    const c = spawn(process.execPath, [join(HERE, 'live-dip.mjs'), ...args], { cwd: HERE, env: process.env });
    let out = ''; c.stdout.on('data', (d) => { out += d; }); c.stderr.on('data', (d) => { out += d; });
    const t = setTimeout(() => c.kill('SIGTERM'), timeoutMs);
    c.on('close', (code) => { clearTimeout(t); res({ code, out }); });
  });
}
const log = (s) => { try { appendFileSync(LOG, `${new Date().toISOString()} ${s}\n`); } catch {} console.log(s); };

async function handle(cmd, unknown) {
  if (cmd === 'help') return notify(unknown ? `Phone: unknown command "${unknown.slice(0, 20)}"` : 'Phone: commands', HELP, { priority: 2, tags: 'iphone' });
  if (cmd === 'halt') {
    const r = await runLive(['halt']);
    return notify('Phone: bot HALTED', r.code === 0 ? 'The dip bot will not trade until you run "node live-dip.mjs resume" in the terminal.' : 'Halt failed: ' + r.out.slice(-300), { priority: 4, tags: 'octagonal_sign' });
  }
  if (cmd === 'preview' || cmd === 'targets') {                       // these send their own image card
    const r = await runLive([cmd]);
    if (r.code !== 0) await notify(`Phone: ${cmd} failed`, r.out.slice(-500), { priority: 3 });
    return;
  }
  const r = await runLive([cmd]);
  return notify(`Phone: ${cmd}`, r.code === 0 ? summarize(cmd, r.out) : `${cmd} failed:\n${r.out.slice(-500)}`, { priority: 2, tags: 'iphone' });
}

async function listen() {
  if (!E.NTFY_CMD_TOPIC || E.NTFY_CMD_TOPIC === E.NTFY_TOPIC) throw new Error('set NTFY_CMD_TOPIC in config.env (a new random name, not NTFY_TOPIC)');
  if (!E.CMD_CODE || E.CMD_CODE.length < 6) throw new Error('set CMD_CODE in config.env (6+ characters)');
  const base = `${E.NTFY_URL || 'https://ntfy.sh'}/${E.NTFY_CMD_TOPIC}/json`, state = { lastRun: 0 };
  let backoff = 5;
  for (;;) {
    const since = existsSync(SINCE) ? readFileSync(SINCE, 'utf8').trim() : String(Math.floor(Date.now() / 1000));
    try {
      const r = await fetch(`${base}?since=${encodeURIComponent(since)}`, { signal: AbortSignal.timeout(6 * 3600e3) });
      if (!r.ok) throw new Error('HTTP ' + r.status);
      log('listening'); backoff = 5;
      const dec = new TextDecoder(); let buf = '';
      for await (const chunk of r.body) {
        buf += dec.decode(chunk, { stream: true }); let i;
        while ((i = buf.indexOf('\n')) >= 0) {
          const line = buf.slice(0, i); buf = buf.slice(i + 1); if (!line.trim()) continue;
          let msg; try { msg = JSON.parse(line); } catch { continue; }
          if (msg.event === 'message' && msg.id) writeFileSync(SINCE, msg.id);
          const nowS = Math.floor(Date.now() / 1000), g = gate(msg, { code: E.CMD_CODE, nowS, nyMin: nyMinute(), state });
          if (g.skip) { if (msg.event === 'message') log('ignored: ' + g.skip); continue; }
          if (g.reply) { log(`refused ${g.cmd}: ${g.reply}`); await notify('Phone: ' + g.cmd + ' refused', g.reply, { priority: 2 }); continue; }
          state.lastRun = nowS; log('run ' + g.run);
          try { await handle(g.run, g.unknown); } catch (e) { log('error ' + (e?.message || e)); }
        }
      }
    } catch (e) { log(`connection: ${String(e?.message || e).slice(0, 120)} (retry in ${backoff}s)`); }
    await new Promise((res) => setTimeout(res, backoff * 1000)); backoff = Math.min(backoff * 2, 300);
  }
}

if (import.meta.url === `file://${process.argv[1]}`) listen().catch(async (e) => { console.error(e); process.exit(1); });
