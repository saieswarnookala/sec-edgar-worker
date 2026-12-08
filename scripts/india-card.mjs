// India momentum paper bots -> phone, as image cards (same look as the live dip bot's cards). Dec 8: alerts start with the strategy name; bot 20 joins.
//  1) queued alerts (reshuffles, crash filter) from ALERT_FILE, each as an alert card
//  2) the daily card: 20 stocks (bot 13), Top 5 (bot 20), the 200-day twin, Alpha 50 (bot 14), Alpha + filter vs the Nifty 50
// Sends to NTFY_TOPIC_INDIA only (never the US topic). DRY=1 writes india-card.png and sends nothing.
// Run after scripts/paper_india_mom.py / paper_india_alpha.py:  node scripts/india-card.mjs
import { readFileSync, existsSync, writeFileSync } from 'node:fs';
import { indiaSvg, alertSvg, reportPng } from '../live/report.mjs';

const E = process.env, TOPIC = E.NTFY_TOPIC_INDIA, DRY = E.DRY === '1';
const load = (f) => (existsSync(f) ? JSON.parse(readFileSync(f, 'utf8')) : null);
const istDate = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' }).format(new Date());
// Dec 8 2026: one color per strategy, so a card (and its phone notification dot) shows at a glance which bot it is.
//  green = India 20 stocks (bot 13), purple = India top 5 (bot 20), orange = India Alpha 50 (bot 14). Other alerts keep the usual look.
export const THEMES = {
  'India 20 stocks (bot 13)': { bg: '#06170f', card: '#0b2418', card2: '#091f14', line: '#17402c', brand: '#34d399', sub: '#34d399', band: '#34d399', tag: 'green_circle' },
  'India top 5 (bot 20)': { bg: '#120d22', card: '#1c1535', card2: '#17112c', line: '#30265a', brand: '#a78bfa', sub: '#a78bfa', band: '#a78bfa', tag: 'purple_circle' },
  'India Alpha 50 (bot 14)': { bg: '#1a0f07', card: '#28180b', card2: '#22140a', line: '#47290f', brand: '#fb923c', sub: '#fb923c', band: '#fb923c', tag: 'orange_circle' },
};
export const themeFor = (bot) => THEMES[bot] || null;
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

async function send(title, png, line, fallback, priority = 3, tag = '') {
  if (DRY || !TOPIC) { console.log(`[${DRY ? 'dry' : 'no NTFY_TOPIC_INDIA'}] ${title}\n${fallback}`); return; }
  const ascii = (s) => String(s).replace(/[^\x20-\x7E]/g, '-');
  for (let i = 1; i <= 3; i++) {
    try {
      const r = png ? await fetch(`https://ntfy.sh/${TOPIC}`, { method: 'PUT', body: png, headers: { Title: ascii(title), Message: ascii(line).slice(0, 900), Filename: 'india.png', Priority: String(priority), Tags: tag ? `${tag},flag-in` : 'flag-in' }, signal: AbortSignal.timeout(20000) })
        : await fetch(`https://ntfy.sh/${TOPIC}`, { method: 'POST', body: fallback, headers: { Title: ascii(title), Priority: String(priority), Tags: tag ? `${tag},flag-in` : 'flag-in' }, signal: AbortSignal.timeout(20000) });
      if (r.ok) { console.log('sent:', title); return; }
      console.error(`ntfy HTTP ${r.status} (try ${i})`);
    } catch (e) { console.error(`ntfy failed (try ${i}):`, e.message); }
    await new Promise((res) => setTimeout(res, 4000 * i));
  }
}

/** one bot's numbers from its state file */
export function botRow(name, st, base) {
  const h = st?.history || []; if (!h.length) return null;
  const last = h.at(-1), prev = h.at(-2), start = base ?? 1e6;
  const sincePct = (last.equity / start - 1) * 100, niftySince = (last.nifty / h[0].nifty - 1) * 100;
  return { name, value: last.equity, todayPct: prev ? (last.equity / prev.equity - 1) * 100 : null, sincePct, vsNiftyPct: sincePct - niftySince, n: Object.keys(st.holdings || {}).length,
    day: last.day, niftySincePct: niftySince, niftyTodayPct: prev ? (last.nifty / prev.nifty - 1) * 100 : null, start: st.start || h[0].day };
}
/** biggest moves in the momentum basket since its last reshuffle (holding value vs the amount put in) */
export function movers(st, k = 3) {
  const rec = (st?.rebalances || []).at(-1); if (!rec || !rec.hold?.length) return null;
  const put = rec.equity / rec.hold.length, rows = Object.entries(st.holdings || {}).map(([s, v]) => ({ s, pct: (v / put - 1) * 100 })).sort((a, b) => b.pct - a.pct);
  if (rows.length <= 2 * k) return { title: `20 stocks (bot 13): stocks since the ${rec.day} reshuffle`, rows };
  return { title: `20 stocks (bot 13): best and worst ${k} since the ${rec.day} reshuffle`, rows: [...rows.slice(0, k), ...rows.slice(-k)] };
}
export function cardData(states, today) {
  // Dec 8: every row named by strategy and bot number (they share one India channel); bot 20 added (Rs 2 lakh start)
  const G = THEMES['India 20 stocks (bot 13)'].brand, V = THEMES['India top 5 (bot 20)'].brand, O = THEMES['India Alpha 50 (bot 14)'].brand;
  const bots = [['20 stocks (bot 13)', states.mom, 1e6, G], ['Top 5 (bot 20)', states.top5, 200000, V], ['13 twin: 200-day filter', states.mom200, 1e6, G], ['Alpha 50 (bot 14)', states.alpha, 1e6, O], ['Alpha 50 + filter', states.alphaF, 1e6, O]]
    .map(([n, s, base, color]) => { const r = botRow(n, s, base); return r && { ...r, color }; }).filter(Boolean);
  if (!bots.length) return null;
  const d = new Date(today + 'T12:00:00Z'), nm = MONTHS[(d.getUTCMonth() + 1) % 12], q = [1, 4, 7, 10].find((m) => m > d.getUTCMonth() + 1) ?? 1;
  return { leadLabel: '20 stocks (bot 13)', leadStart: 'Rs 10 lakh', botsNote: 'virtual money: Rs 10 lakh each, Top 5 Rs 2 lakh',
    date: bots[0].day, start: bots[0].start, niftySincePct: bots[0].niftySincePct, niftyTodayPct: bots[0].niftyTodayPct, bots, movers: movers(states.mom),
    next: [`Next reshuffle: 20 stocks and Top 5 on the first trading day of ${nm}; Alpha 50 in ${MONTHS[q - 1]}.`, 'Colors: green = 20 stocks (bot 13), purple = Top 5 (bot 20), orange = Alpha 50 (bot 14).', 'From January, 20 stocks and Top 5 also sell all on a Monday when the crash filter is off.', 'Paper money only: no orders are placed.'] };
}

async function main() {
  const queued = load(E.ALERT_FILE || '/tmp/india_alerts.json') || [];
  for (const a of queued) await send(a.title, await reportPng(alertSvg({ title: a.title, body: a.body, priority: 4, brand: `${a.bot || 'India momentum'} · Alert`, theme: themeFor(a.bot), when: istDate(), footer: 'Sentinel · India paper bots · virtual money' })), a.body.split('\n')[0], a.body, 4, themeFor(a.bot)?.tag || '');
  const states = { mom: load('data/paper_india_mom_state.json'), top5: load('data/paper_india_top5_state.json'), mom200: load('data/paper_india_mom200_state.json'), alpha: load('data/paper_india_alpha_state.json'), alphaF: load('data/paper_india_alpha_filter_state.json') };
  const D = cardData(states, istDate());
  if (!D) return console.log('no India momentum state yet');
  if (D.date !== istDate() && E.FORCE !== '1') return console.log(`no new NSE day (last ${D.date}); daily card skipped`);
  const png = await reportPng(indiaSvg(D)), b = D.bots[0];
  if (DRY && png) writeFileSync('india-card.png', png);
  const line = `${b.name}: Rs ${Math.round(b.value).toLocaleString('en-IN')} (${b.todayPct >= 0 ? '+' : ''}${b.todayPct?.toFixed(2)}% today, ${b.sincePct >= 0 ? '+' : ''}${b.sincePct.toFixed(2)}% since start) vs Nifty ${D.niftySincePct >= 0 ? '+' : ''}${D.niftySincePct.toFixed(2)}%`;
  await send(`India bots ${D.date}: 20 stocks, Top 5, Alpha 50`, png, line, [line, ...D.bots.slice(1).map((x) => `${x.name}: Rs ${Math.round(x.value).toLocaleString('en-IN')} (${x.sincePct.toFixed(2)}%)`)].join('\n'), 2);
}
if (import.meta.url === `file://${process.argv[1]}`) main().catch((e) => { console.error(e); process.exit(1); });
