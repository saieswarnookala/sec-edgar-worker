// Earnings filter for the live dip bot (added Dec 3, 2026, after HRL fell 14% on results while held).
// Skip buying a stock's dip when its earnings "reaction day" is within the last 5 trading days (the drop IS the news)
// or the next 5 trading days (results land during the hold). Same windows as the backtest (scripts/intraday_exits.py
// V33=E2, data/intraday_earncombo.json): v3.2 30.5%/yr, worst drop -16.8% -> 31.8%, -15.3%; beat 6 random placebos.
// Reaction day = the release day, or the next trading day for a release after 3:45 pm ET / after the close.
// Sources (both used, any hit counts):
//   1. Nasdaq's public earnings calendar (no key): past and upcoming report dates with pre-market / after-hours time
//   2. SEC EDGAR 8-K item 2.02 filings (the backtest's source) for the candidates; needs SEC_USER_AGENT in config.env
// If no source answers, nothing is skipped (the bot trades as plain v3.2) and the caller sends one alert that day.
import { readFileSync, writeFileSync, existsSync } from 'node:fs';

export const PAST = 5, AHEAD = 5, AFTER_CLOSE_MIN = 15 * 60 + 45;
const DAY = 86400e3;
const addDays = (d, n) => new Date(Date.parse(d + 'T12:00:00Z') + n * DAY).toISOString().slice(0, 10);
const norm = (s) => String(s || '').trim().toUpperCase().replace(/[.\-/]/g, '.');

/** index of the reaction day in `allDays` (sorted trading days, past and future) for a release on date d.
 *  when: 'pre' | 'post' | 'unknown' (calendar) or a minute of day ET (SEC acceptance time) */
export function reactionIndex(allDays, d, when) {
  let i = allDays.findIndex((x) => x >= d);
  if (i < 0) return null;
  const after = typeof when === 'number' ? when > AFTER_CLOSE_MIN : when === 'post';
  if (allDays[i] === d && after) i++;
  return i < allDays.length ? i : null;
}
/** reason text if a reaction day falls in [today-4, today+5] trading days, else null */
export function windowReason(allDays, today, events) {
  const ti = allDays.indexOf(today); if (ti < 0) return null;
  let best = null;
  for (const e of events) {
    const whens = e.when === 'unknown' ? ['pre', 'post'] : [e.when];
    for (const w of whens) {
      const i = reactionIndex(allDays, e.date, w); if (i == null) continue;
      const k = i - ti;
      if (k >= -(PAST - 1) && k <= AHEAD && (best == null || Math.abs(k) < Math.abs(best.k))) best = { k, e };
    }
  }
  if (!best) return null;
  const md = best.e.date.slice(5).replace('-', '/');
  return best.k <= 0 ? `earnings just out (${md}${best.e.src === 'sec' ? ', SEC 8-K' : ''})` : `earnings due ${md}${best.e.when === 'post' ? ' after the close' : best.e.when === 'pre' ? ' before the open' : ''}`;
}

// ---- Nasdaq calendar: one request per calendar date, cached ----
export function parseNasdaq(json) {
  const rows = json?.data?.rows || json?.data?.earnings?.rows || [];
  return rows.filter((r) => r?.symbol).map((r) => [norm(r.symbol), /pre/i.test(r.time || '') ? 'pre' : /after|post/i.test(r.time || '') ? 'post' : 'unknown']);
}
async function nasdaqDay(date, f) {
  const r = await f(`https://api.nasdaq.com/api/calendar/earnings?date=${date}`, { headers: { 'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36', Accept: 'application/json, text/plain, */*', Origin: 'https://www.nasdaq.com', Referer: 'https://www.nasdaq.com/' }, signal: AbortSignal.timeout(10000) });
  if (!r.ok) throw new Error(`nasdaq ${date}: HTTP ${r.status}`);
  return parseNasdaq(await r.json());
}

// ---- SEC 8-K item 2.02 (the backtest's source) ----
/** recent 8-K releases with item 2.02 from a data.sec.gov submissions JSON -> [{ date, when: minuteET }] */
export function parseSec(sub, sinceDate) {
  const r = sub?.filings?.recent || {}, out = [];
  (r.form || []).forEach((form, i) => {
    if (!/^8-K/.test(form) || !String(r.items?.[i] || '').split(',').map((s) => s.trim()).includes('2.02')) return;
    const a = String(r.acceptanceDateTime?.[i] || ''), m = a.match(/T(\d\d):(\d\d)/), d = m ? a.slice(0, 10) : r.filingDate?.[i];
    if (d && d >= sinceDate) out.push({ date: d, when: m ? +m[1] * 60 + +m[2] : 999, src: 'sec' });   // same reading of acceptanceDateTime as scripts/sec_8k_items.py
  });
  return out;
}

/** symbols -> { skip: { SYM: reason }, status: { calendar, sec } }.  allDays: trading days up to today plus the next ones. */
export async function earningsSkips({ symbols, today, allDays, home, ua, f = fetch, now = Date.now() }) {
  const cacheFile = home ? `${home}/earnings-cache.json` : null;
  let cache = {}; try { if (cacheFile && existsSync(cacheFile)) cache = JSON.parse(readFileSync(cacheFile, 'utf8')); } catch {}
  cache.nasdaq ||= {}; cache.sec ||= {}; cache.cik ||= null;
  const status = { calendar: 'ok', sec: ua ? 'ok' : 'off (no SEC_USER_AGENT)' }, events = {};
  const want = new Set(symbols.map(norm));
  // calendar: 9 calendar days back (covers 5 trading days + weekends/holidays) and 9 ahead
  const dates = []; for (let k = -9; k <= 9; k++) dates.push(addDays(today, k));
  let calErr = 0;
  for (const d of dates) {
    const c = cache.nasdaq[d], fresh = c && (d < today ? c.at >= Date.parse(addDays(d, 1) + 'T05:00:00Z') : now - c.at < 6 * 3600e3);
    if (!fresh) { try { cache.nasdaq[d] = { at: now, rows: await nasdaqDay(d, f) }; } catch (e) { calErr++; status.calendar = e.message; } }
    for (const [s, w] of cache.nasdaq[d]?.rows || []) if (want.has(s)) (events[s] ||= []).push({ date: d, when: w, src: 'calendar' });
  }
  if (calErr && calErr < dates.length && status.calendar !== 'ok') status.calendar = `partial (${calErr}/${dates.length} days failed: ${status.calendar})`;
  if (calErr === dates.length) status.calendar = 'down: ' + status.calendar;
  // SEC: candidates only, cached 3 hours
  if (ua && symbols.length) {
    try {
      if (!cache.cik || now - cache.cik.at > 7 * DAY) {
        const r = await f('https://www.sec.gov/files/company_tickers.json', { headers: { 'User-Agent': ua }, signal: AbortSignal.timeout(15000) });
        if (!r.ok) throw new Error(`SEC tickers HTTP ${r.status}`);
        cache.cik = { at: now, map: Object.fromEntries(Object.values(await r.json()).map((x) => [norm(x.ticker), x.cik_str])) };
      }
      for (const s of want) {
        const c = cache.sec[s];
        if (!c || now - c.at > 3 * 3600e3) {
          const cik = cache.cik.map[s]; if (!cik) { cache.sec[s] = { at: now, ev: [] }; continue; }
          const r = await f(`https://data.sec.gov/submissions/CIK${String(cik).padStart(10, '0')}.json`, { headers: { 'User-Agent': ua }, signal: AbortSignal.timeout(15000) });
          if (!r.ok) throw new Error(`SEC ${s} HTTP ${r.status}`);
          cache.sec[s] = { at: now, ev: parseSec(await r.json(), addDays(today, -20)) };
          await new Promise((res) => setTimeout(res, 120));   // SEC: max 10 requests a second
        }
        for (const e of cache.sec[s].ev) (events[s] ||= []).push(e);
      }
    } catch (e) { status.sec = 'error: ' + e.message; }
  }
  // keep the cache small: calendar dates within 30 days
  for (const d of Object.keys(cache.nasdaq)) if (d < addDays(today, -30)) delete cache.nasdaq[d];
  try { if (cacheFile) writeFileSync(cacheFile, JSON.stringify(cache)); } catch {}
  const skip = {};
  for (const s of symbols) { const why = windowReason(allDays, today, events[norm(s)] || []); if (why) skip[s] = why; }
  return { skip, status, ok: status.calendar.startsWith('ok') || status.calendar.startsWith('partial') || status.sec === 'ok' };
}
