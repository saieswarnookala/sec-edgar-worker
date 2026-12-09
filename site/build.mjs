// Assembles site/public: the dashboard page wrapped with the website runtime, plus the data files.
// Run from the repo root: node site/build.mjs
import { readFileSync, writeFileSync, mkdirSync, copyFileSync, existsSync } from 'node:fs';
const page = readFileSync('site/dashboard/page.html', 'utf8');
const runtime = readFileSync('site/dashboard/runtime.js', 'utf8');
writeFileSync('site/public/runtime.js', runtime);
const html = `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Sentinel</title><link rel="icon" href="/favicon.svg"><link rel="stylesheet" href="/theme.css">
<script src="/vendor/d3.min.js"></script><script src="/runtime.js"></script></head>
<body><div id="sw-bar"></div><main class="sw-main">
${page}
</main><script>dash.__start();</script></body></html>
`;
writeFileSync('site/public/index.html', html);
mkdirSync('site/public/data', { recursive: true });
const files = [
  ['site/static-data/industry_benchmarks_jan2026.csv', 'industry_benchmarks_jan2026.csv'],
  ['site/static-data/strategies_oct10.json', 'strategies_oct10.json'],
  ['data/screen.json', 'screen.json'], ['site/static-data/screener_rules_report.pdf', 'screener_rules_report.pdf'], ['data/universe.json', 'universe.json'],
  ['data/etf_monthly.csv', 'etf_monthly.csv'], ['data/etf_monthly_long.csv', 'etf_monthly_long.csv'], ['data/dip_daily.csv', 'dip_daily.csv'], ['data/india_monthly.csv', 'india_monthly.csv'], ['data/foresight_dcf.json', 'foresight_dcf.json'],
];
for (const [from, to] of files) {
  if (!existsSync(from)) { console.warn('missing', from); continue; }
  copyFileSync(from, 'site/public/data/' + to);
}
// Paper bots summary for the "Paper bots" tab (small: no per-run signal lists)
const readJ = (f) => { try { return JSON.parse(readFileSync(f, 'utf8')); } catch { return null; } };
const byDay = (hist, eq, spy) => { const m = new Map(); for (const h of hist || []) { const e = eq(h), s = spy(h); if (h.today && e > 0) m.set(h.today, { d: h.today, eq: +(+e).toFixed(2), spy: s > 0 ? +(+s).toFixed(2) : null }); } return [...m.values()].sort((a, b) => (a.d < b.d ? -1 : 1)); };
const lastRun = (hist) => { const h = (hist || []).at(-1); if (!h) return null; return { day: h.today, sells: (h.sells || []).map((x) => x.symbol + (x.reason ? ' (' + x.reason + ')' : '')), buys: (h.buys || []).map((x) => x.symbol + (x.dip_pct != null ? ' (dip ' + x.dip_pct + '%)' : x.reaction_pct != null ? ' (+' + x.reaction_pct + '%)' : '')), orders: h.orders || [], dry: !!h.dry, park: typeof h.park === 'string' ? h.park : null }; };
const dipS = readJ('data/paper_dip_state.json'), volS = readJ('data/paper_dip_vol_state.json'), drS = readJ('data/paper_drift_state.json');
const etfS = readJ('data/paper_dip_etf_state.json');
const tunS = readJ('data/paper_dip_tuned_state.json');
const mixS = readJ('data/paper_mix_state.json');
const shS = readJ('data/paper_short_state.json');
const bdS = readJ('data/paper_bond_state.json');
const v3S = readJ('data/paper_v3_state.json');
const v31S = readJ('data/paper_v31_state.json');
const v32S = readJ('data/paper_v32_state.json');
const v33S = readJ('data/paper_v33_state.json');
const imS = readJ('data/paper_india_mom_state.json');
const im2S = readJ('data/paper_india_mom200_state.json');
const iaS = readJ('data/paper_india_alpha_state.json');
const cryS = readJ('data/paper_crypto_state.json');
const frS = readJ('data/paper_fr_public.json');   // private paper bots: names and numbers only
const frCurve = (i) => ((frS && frS.hist) || []).map((h) => ({ d: h[0], eq: h[i], spy: h[3] }));
const ia2S = readJ('data/paper_india_alpha_filter_state.json');
const t5S = readJ('data/paper_india_top5_state.json');
const f21S = readJ('data/paper_india_momfund_state.json');
const f21OldS = readJ('data/paper_india_momfund_monthly_state.json');   // bot 21 twin: old rule (monthly check only)
const iaOldS = readJ('data/paper_india_alpha_old_state.json');   // bot 14 twin: old rule (no crash filter)
const iaMS = readJ('data/paper_india_alpha_monthly_state.json');   // bot 14 twin: re-picked monthly + strict filter + Monday exit
const imOldS = readJ('data/paper_india_mom_oldexit_state.json');   // bot 13 twin: old exit rule (no mid-month exit)
const t5OldS = readJ('data/paper_india_top5_daily_state.json');   // bot 20 twin: old daily exit   // paper bot 21: momentum index fund + strict filter (Dec 2026)   // paper bot 20: top 5 of 200 + daily exit (Dec 2026)
const amfi = readJ('data/amfi_caps.json');
const status = { built: new Date().toISOString(), bots: {
  dip: dipS && { start: 10000, curve: byDay(dipS.history, (h) => h.equity, (h) => h.spy), positions: dipS.positions || [], last: lastRun(dipS.history), updated: dipS.updated },
  vol: volS && { start: 10000, curve: byDay(volS.history, (h) => h.equity, (h) => h.spy), positions: (volS.vs || {}).positions || [], cash: (volS.vs || {}).cash, park: (volS.vs || {}).park || {}, trades: ((volS.vs || {}).trades || []).slice(-15), last: (() => { const h = (volS.history || []).at(-1); return h && { day: h.today, orders: h.orders || [], scale: h.scale, vol_rank: h.vol_rank, spy_vol_pct: h.spy_vol_pct, park: h.park }; })(), updated: volS.updated },
  etf: etfS && { start: 10000, curve: byDay(etfS.history, (h) => h.equity, (h) => h.spy), twin: byDay(etfS.history, (h) => h.twin_equity, (h) => h.spy), positions: (etfS.vs || {}).positions || [], trades: ((etfS.vs || {}).trades || []).slice(-15), twin_trades: ((etfS.twin || {}).trades || []).length, last: (() => { const h = (etfS.history || []).at(-1); return h && { day: h.today, orders: h.orders || [], park: h.park, etf_signals: Object.keys(h.etf_signals || {}) }; })(), updated: etfS.updated },
  tuned: tunS && { start: 10000, curve: byDay(tunS.history, (h) => h.equity, (h) => h.spy), positions: (tunS.vs || {}).positions || [], trades: ((tunS.vs || {}).trades || []).slice(-15), last: (() => { const h = (tunS.history || []).at(-1); return h && { day: h.today, orders: h.orders || [], park: h.park, etf_signals: h.etf_signals || [], stock_signals: h.stock_signals }; })(), updated: tunS.updated },
  mix: mixS && { start: 10000, curve: byDay(mixS.history, (h) => h.equity, (h) => h.spy), positions: (mixS.vs || {}).positions || [], trades: ((mixS.vs || {}).trades || []).slice(-15), last: (() => { const h = (mixS.history || []).at(-1); return h && { day: h.today, orders: h.orders || [], park: h.park, dip_signals: h.dip_signals, drift_signals: h.drift_signals || [], drift_found: h.drift_signals_found }; })(), updated: mixS.updated },
  short: shS && { start: 10000, curve: byDay(shS.history, (h) => h.equity, (h) => h.spy), twin: byDay(shS.history, (h) => h.twin_equity, (h) => h.spy), positions: (shS.vs || {}).positions || [], trades: ((shS.vs || {}).trades || []).slice(-15), last: (() => { const h = (shS.history || []).at(-1); return h && { day: h.today, orders: h.orders || [], park: h.park, si_date: h.si_date, si_error: h.si_error, skipped: h.skipped || {}, dip_signals: h.dip_signals }; })(), updated: shS.updated },
  bond: bdS && { start: 10000, curve: byDay(bdS.history, (h) => h.equity, (h) => h.spy), twin: byDay(bdS.history, (h) => h.twin_equity, (h) => h.spy), positions: (bdS.vs || {}).positions || [], trades: ((bdS.vs || {}).trades || []).slice(-15), last: (() => { const h = (bdS.history || []).at(-1); return h && { day: h.today, orders: h.orders || [], park: h.park, twin_park: h.twin_park, ief: h.ief, ief_ma100: h.ief_ma100, dip_signals: h.dip_signals }; })(), updated: bdS.updated },
  v3: v3S && { start: 10000, curve: byDay(v3S.history, (h) => h.equity, (h) => h.spy), positions: (v3S.vs || {}).positions || [], trades: ((v3S.vs || {}).trades || []).slice(-15), last: (() => { const h = (v3S.history || []).at(-1); return h && { day: h.today, orders: h.orders || [], park: h.park, etf_signals: h.etf_signals || [], stock_signals: h.stock_signals }; })(), updated: v3S.updated },
  v31: v31S && { start: 10000, curve: byDay(v31S.history, (h) => h.equity, (h) => h.spy), positions: [...((v31S.vs || {}).positions || []), ...((v31S.vs || {}).drift || [])], trades: ((v31S.vs || {}).trades || []).slice(-15), last: (() => { const h = (v31S.history || []).at(-1); return h && { day: h.today, orders: h.orders || [], park: h.park, etf_signals: h.etf_signals || [], stock_signals: h.stock_signals, drift_signals: h.drift_signals || [], drift_signals_found: h.drift_signals_found }; })(), updated: v31S.updated },
  v32: v32S && { start: 10000, curve: byDay(v32S.history, (h) => h.equity, (h) => h.spy), twin: byDay(v32S.history, (h) => h.twin_equity, (h) => h.spy), positions: (v32S.vs || {}).positions || [], trades: ((v32S.vs || {}).trades || []).slice(-15), last: (() => { const h = (v32S.history || []).at(-1); return h && { day: h.today, orders: h.orders || [], park: h.park, intraday_checks: h.intraday_checks, intraday_orders: (h.intraday_orders || []).slice(-10), twin_equity: h.twin_equity }; })(), updated: v32S.updated },
  v33: v33S && { start: 10000, curve: byDay(v33S.history, (h) => h.equity, (h) => h.spy), twin: byDay(v33S.history, (h) => h.twin_equity, (h) => h.spy), lite: byDay(v33S.history, (h) => h.lite_equity, (h) => h.spy), cool: byDay((v33S.history || []).filter((h) => h.cool_equity != null), (h) => h.cool_equity, (h) => h.spy), positions: (v33S.vs || {}).positions || [], trades: ((v33S.vs || {}).trades || []).slice(-15), last: (() => { const h = (v33S.history || []).at(-1); return h && { day: h.today, orders: h.orders || [], park: h.park, intraday_checks: h.intraday_checks, intraday_orders: (h.intraday_orders || []).slice(-10), twin_equity: h.twin_equity, lite_equity: h.lite_equity, skipped_earnings: h.skipped_earnings || [] }; })(), updated: v33S.updated },
  inmom: imS && { start: 1000000, curve: (imS.history || []).map((h) => ({ d: h.day, eq: +(+h.equity).toFixed(0), spy: h.nifty })), holdings: Object.entries(imS.holdings || {}).map(([s, v]) => ({ s, v: Math.round(v) })).sort((a, b) => b.v - a.v), cash: Math.round(imS.cash || 0), inside: imS.inside, hide: imS.hide, universe_asof: imS.universe_asof, twin: im2S ? (im2S.history || []).map((h) => ({ d: h.day, eq: +(+h.equity).toFixed(0) })) : [], twin_inside: im2S ? im2S.inside : null, old: imOldS ? (imOldS.history || []).map((h) => ({ d: h.day, eq: +(+h.equity).toFixed(0) })) : [], old_label: 'Old rule: no mid-month exit', exit_rule: imS.exit_rule || null, rebalances: (imS.rebalances || []).slice(-6).map((r) => ({ day: r.day, inside: r.inside, hide: r.hide, daily_exit: !!r.daily_exit, exit_kind: r.exit_kind || null, sells: r.sells, buys: r.buys, turnover_pct: r.turnover_pct })), latest: (imS.rebalances || []).at(-1) || null, caps: amfi ? Object.fromEntries([...new Set([...(((imS.rebalances || []).at(-1) || {}).hold || []), ...Object.keys(imS.holdings || {})])].map((s) => [s, (amfi.caps || {})[s] || null])) : null, caps_asof: amfi ? amfi.asof : null, updated: imS.updated },
  intop5: t5S && { start: t5S.start_eq || 200000, start_day: t5S.start, curve: (t5S.history || []).map((h) => ({ d: h.day, eq: +(+h.equity).toFixed(0), spy: h.nifty })), holdings: Object.entries(t5S.holdings || {}).map(([s, v]) => ({ s, v: Math.round(v) })).sort((a, b) => b.v - a.v), cash: Math.round(t5S.cash || 0), inside: t5S.inside, hide: t5S.hide, universe_asof: t5S.universe_asof, old: t5OldS ? (t5OldS.history || []).map((h) => ({ d: h.day, eq: +(+h.equity).toFixed(0) })) : [], old_label: 'Old rule: daily exit', exit_rule: t5S.exit_rule || null, rebalances: (t5S.rebalances || []).slice(-8).map((r) => ({ day: r.day, inside: r.inside, hide: r.hide, daily_exit: !!r.daily_exit, exit_kind: r.exit_kind || null, sells: r.sells, buys: r.buys, turnover_pct: r.turnover_pct })), latest: (t5S.rebalances || []).at(-1) || null, caps: amfi ? Object.fromEntries([...new Set([...(((t5S.rebalances || []).at(-1) || {}).hold || []), ...Object.keys(t5S.holdings || {})])].map((s) => [s, (amfi.caps || {})[s] || null])) : null, caps_asof: amfi ? amfi.asof : null, updated: t5S.updated },
  infund: f21S && { start: f21S.start_eq || 100000, start_day: f21S.start, curve: (f21S.history || []).map((h) => ({ d: h.day, eq: +(+h.equity).toFixed(0), spy: h.nifty })), twin: (() => { const h = f21S.history || [], n0 = h.find((x) => x.fund_nav > 0); return n0 ? h.map((x) => ({ d: x.day, eq: Math.round(((f21S.start_eq || 100000) * x.fund_nav) / n0.fund_nav), spy: x.nifty })) : []; })(), holdings: Object.entries(f21S.holdings || {}).map(([s, v]) => ({ s, v: Math.round(v) })), cash: 0, inside: f21S.inside, hide: f21S.hide, filter_now: f21S.filter_now || null, old: f21OldS ? (f21OldS.history || []).map((h) => ({ d: h.day, eq: +(+h.equity).toFixed(0) })) : [], old_label: 'Old rule: monthly check only', exit_rule: f21S.exit_rule || null, rebalances: (f21S.checks || []).slice(-8).map((r) => ({ day: r.day, inside: r.inside, hide: r.hide, daily_exit: !!r.daily_exit, exit_kind: r.exit_kind || null, sells: r.sells, buys: r.buys, switched: r.switched, turnover_pct: r.turnover_pct })), updated: f21S.updated },
  fr_all: frS && { bots: frS.bots || {}, status: frS.status, updated: frS.updated, data_through: frS.data_through },
  frontrunner: frS && { start: 10000, start_day: frS.start, curve: frCurve(1), status: frS.status, updated: frS.updated, data_through: frS.data_through },
  frontrunner_r: frS && { start: 10000, start_day: frS.start, curve: frCurve(2), status: frS.status, updated: frS.updated, data_through: frS.data_through },
  crypto: cryS && { start: cryS.start_cash || 10000, start_day: cryS.start, curve: (cryS.history || []).map((h) => ({ d: h.day, eq: +(+h.equity).toFixed(2), spy: h.hold_both })), sleeves: Object.entries(cryS.sleeves || {}).map(([coin, v]) => ({ coin, etf: v.etf, signal: v.signal, coin_px: v.coin_px, ma50: v.ma50, pct_vs_ma: v.pct_vs_ma, held: v.units > 0, units: v.units, cash: v.cash, pending: v.pending })), trades: (cryS.trades || []).slice(-12), last_day: cryS.last_day, updated: cryS.updated },
  inalpha: iaS && { start: 1000000, curve: (iaS.history || []).map((h) => ({ d: h.day, eq: +(+h.equity).toFixed(0), spy: h.nifty })), holdings: Object.entries(iaS.holdings || {}).map(([s, v]) => ({ s, v: Math.round(v) })).sort((a, b) => b.v - a.v), cash: Math.round(iaS.cash || 0), inside: iaS.inside, hide: iaS.hide, universe_asof: iaS.universe_asof, twin: iaMS ? (iaMS.history || []).map((h) => ({ d: h.day, eq: +(+h.equity).toFixed(0) })) : [], twin_inside: iaMS ? iaMS.inside : null, old: iaOldS ? (iaOldS.history || []).map((h) => ({ d: h.day, eq: +(+h.equity).toFixed(0) })) : [], old_label: 'Old rule: no crash filter', exit_rule: iaS.exit_rule || null, crash_filter: iaS.crash_filter || null, rebalances: (iaS.rebalances || []).slice(-6).map((r) => ({ day: r.day, inside: r.inside, hide: r.hide, daily_exit: !!r.daily_exit, exit_kind: r.exit_kind || null, sells: r.sells, buys: r.buys, turnover_pct: r.turnover_pct })), latest: (iaS.rebalances || []).at(-1) || null, caps: amfi ? Object.fromEntries([...new Set([...(((iaS.rebalances || []).at(-1) || {}).hold || []), ...Object.keys(iaS.holdings || {})])].map((s) => [s, (amfi.caps || {})[s] || null])) : null, caps_asof: amfi ? amfi.asof : null, updated: iaS.updated },
  drift: drS && { start: 100000, curve: byDay(drS.history, (h) => h.equity, (h) => h.park && h.park.spy_price), positions: drS.positions || [], last: lastRun(drS.history), updated: drS.updated },
} };
writeFileSync('site/public/data/paper_status.json', JSON.stringify(status));
console.log('built site/public (' + html.length + ' bytes index.html)');
