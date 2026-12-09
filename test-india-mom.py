"""Tests for scripts/paper_india_mom.py on fake data (DRY=1)."""
import os, json, subprocess, sys
import pandas as pd
env = dict(os.environ, DRY="1", NO_NOTIFY="1", STATE="/tmp/claude-0/imom_state.json")
if os.path.exists(env["STATE"]): os.remove(env["STATE"])
def run(**kw):
    e = dict(env, **kw); r = subprocess.run([sys.executable, "scripts/paper_india_mom.py"], env=e, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]; return json.load(open(env["STATE"])), r.stdout
st, out = run(FAKE_END="2026-08-14")
assert len(st["holdings"]) == 20, len(st["holdings"]); assert abs(sum(st["holdings"].values()) + st["cash"] - 1e6) < 1e6 * 0.007, "start money adds up (minus 0.3% cost)"
assert all(abs(v - list(st["holdings"].values())[0]) < 1 for v in st["holdings"].values()), "equal weight"
first = set(st["holdings"])
st, out = run(FAKE_END="2026-11-20")
reb = [r for r in st["rebalances"]]; assert len(reb) == 4, [r["day"] for r in reb]           # start + Sep, Oct, Nov first days
assert [r["day"][:7] for r in reb[1:]] == ["2026-09", "2026-10", "2026-11"], [r["day"] for r in reb]
assert all(len(r["hold"]) == 20 for r in reb if r["inside"]), "20 stocks when inside"
assert all(r["turnover_pct"] < 210 for r in reb), "turnover sane"
h = st["history"]; assert h[-1]["day"] == "2026-11-20" and len({x["day"] for x in h}) == len(h), "one history row per day, no repeats"
st2, out2 = run(FAKE_END="2026-11-20"); assert len(st2["rebalances"]) == 4 and st2["history"][-1] == h[-1], "re-run on the same day changes nothing"
os.remove(env["STATE"]); st3, out3 = run(FAKE_END="2026-11-20", FAKE_CRASH="1")
assert not st3["rebalances"][-1]["inside"] and st3["holdings"] == {}, "crash filter: everything sold"
# Dec 5: strict crash filter - a broad sell-off that leaves the Nifty alone takes the strict bot out, the old Nifty-only rule stays in
os.remove(env["STATE"]); st4, out4 = run(FAKE_END="2026-11-20", FAKE_EW_CRASH="1", CRASH_FILTER="nifty")
os.remove(env["STATE"]); st5, out5 = run(FAKE_END="2026-11-20", FAKE_EW_CRASH="1")
r4, r5 = st4["rebalances"][-1], st5["rebalances"][-1]
assert r5["ew_ok"] is False and not r5["inside"] and st5["holdings"] == {}, ("strict: equal-weight below its average -> out", r5)
assert r4["inside"] == r4["nifty_ok"] and r4["crash_filter"] == "nifty", ("nifty-only rule ignores the equal-weight index", r4)
assert st5["crash_filter"] == "strict" and r5["crash_filter"] == "strict", "default is the strict filter"
print("ok   India momentum paper bot: 20 equal-weight stocks, monthly reshuffle on the first trading day, catch-up of missed days, no double runs, crash filter sells all, strict filter (Nifty AND equal-weight) vs Nifty-only")

# paper bot 20: top 5 of 200, whole shares from Rs 2 lakh, daily exit between reshuffles
B20 = dict(TOP_N="5", KEEP_RANK="7.5", UNIVERSE="200", DAILY_EXIT="1", START_EQ="200000", WHOLE_SHARES="1")
os.remove(env["STATE"]); st, out = run(FAKE_END="2026-08-14", **B20); r0 = st["rebalances"][0]
assert len(st["holdings"]) == 5 and st["cash"] >= 0, (len(st["holdings"]), st["cash"])
assert all(abs(st["holdings"][x] - r0["shares_bought"][x] * r0["price"][x]) < 0.02 * r0["price"][x] for x in st["holdings"]), "whole shares at the close"
assert abs(sum(st["holdings"].values()) + st["cash"] - 2e5) < 2e5 * 0.004, "Rs 2 lakh adds up (minus 0.3% cost)"
st, out = run(FAKE_END="2026-11-20", FAKE_CRASH="1", **B20)
dx = [r for r in st["rebalances"] if r.get("daily_exit")]
assert len(dx) == 1 and pd.Timestamp(dx[0]["day"]).day > 3 and dx[0]["sells"], [(r["day"], r.get("daily_exit")) for r in st["rebalances"]]
assert st["holdings"] == {} and not st["inside"], "out after the daily exit, stays out while the filter is off"
os.remove(env["STATE"]); run(FAKE_END="2026-08-14", **{**B20, "DAILY_EXIT": ""}); st, out = run(FAKE_END="2026-11-20", FAKE_CRASH="1", **{**B20, "DAILY_EXIT": ""})
assert not any(r.get("daily_exit") for r in st["rebalances"]), "no daily exits when DAILY_EXIT is off"
os.remove(env["STATE"])
print("ok   paper bot 20: top 5 of 200, whole shares from Rs 2 lakh, daily exit mid-month only when on")

# paper bot 21 (Dec 7 2026): momentum index fund + strict filter, checked monthly; fund held in units at its NAV
F21 = dict(env, STATE="/tmp/claude-0/imomfund_state.json")
def run21(**kw):
    e = dict(F21, **kw); r = subprocess.run([sys.executable, "scripts/paper_india_momfund.py"], env=e, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]; return json.load(open(F21["STATE"])), r.stdout
if os.path.exists(F21["STATE"]): os.remove(F21["STATE"])
st, out = run21(FAKE_END="2026-08-14"); c0 = st["checks"][0]
assert st["start_eq"] == 100000 and abs(st["history"][0]["equity"] - 1e5 * (1 - 0.0025)) < 1, ("Rs 1 lakh minus 0.25% for the first buy", st["history"][0])
assert c0["asset"] == ("UTI Nifty200 Momentum 30 Index Fund" if c0["nifty_ok"] and c0["ew_ok"] else ("GOLDBEES" if c0["gold_ok"] else "Liquid fund")), c0
st, out = run21(FAKE_END="2026-11-20"); ch = st["checks"]
assert [c["day"][:7] for c in ch[1:]] == ["2026-09", "2026-10", "2026-11"] and all(pd.Timestamp(c["day"]).day <= 3 for c in ch[1:]), [c["day"] for c in ch]
assert all(c["inside"] == (c["nifty_ok"] and c["ew_ok"]) for c in ch), "fund only while BOTH the Nifty and the equal-weight average are above their averages"
for a, b in zip(ch, ch[1:]):   # while in the fund, equity moves exactly with the NAV (units fixed between checks)
    if a["asset"].startswith("UTI"):
        seg = [h for h in st["history"] if a["day"] <= h["day"] < b["day"]]; k = [h["equity"] / h["fund_nav"] for h in seg]
        assert max(k) - min(k) < 0.01, ("units fixed while in the fund", a["day"])
h = st["history"]; assert h[-1]["day"] == "2026-11-20" and len({x["day"] for x in h}) == len(h), "one row per day"
st2, _ = run21(FAKE_END="2026-11-20"); assert st2["history"][-1] == h[-1] and len(st2["checks"]) == len(ch), "re-run on the same day changes nothing"
os.remove(F21["STATE"]); st3, _ = run21(FAKE_END="2026-11-20", FAKE_EW_CRASH="1"); c3 = st3["checks"][-1]
assert c3["ew_ok"] is False and not c3["inside"] and c3["asset"] in ("GOLDBEES", "Liquid fund"), ("broad sell-off -> out of the fund", c3)
os.remove(F21["STATE"]); run21(FAKE_END="2026-08-14"); st4, _ = run21(FAKE_END="2026-11-20", FAKE_NAV_LATE="1")
assert st4["last_day"] < "2026-11-20", "a day without the fund's NAV is not processed yet"
st4, _ = run21(FAKE_END="2026-11-20"); assert st4["history"][-1] == h[-1], ("next run catches up to the same numbers", st4["history"][-1], h[-1])
os.remove(F21["STATE"])
# Dec 8 2026: bot 21 Monday exit (WEEKLY_EXIT=1 from EXIT_FROM): out of the fund on a Monday when the strict filter is off; back only at a monthly check
run21(FAKE_END="2026-08-14"); st, _ = run21(FAKE_END="2026-11-20", FAKE_CRASH="1", WEEKLY_EXIT="1", EXIT_FROM="2026-08-15"); ch = st["checks"]
mx = [c for c in ch if c.get("exit_kind") == "monday"]
assert mx and all(pd.Timestamp(c["day"]).weekday() == 0 and c["day"] >= "2026-08-15" and not c["inside"] and c["asset"] in ("GOLDBEES", "Liquid fund") for c in mx), [(c["day"], c.get("exit_kind")) for c in ch]
for a, b in zip(ch, ch[1:]):
    if b.get("exit_kind") == "monday": assert a["asset"].startswith("UTI"), "a Monday exit only leaves the fund"
    if b["asset"].startswith("UTI") and not a["asset"].startswith("UTI"): assert not b.get("exit_kind") and pd.Timestamp(b["day"]).day <= 3, "back in only at a monthly check"
assert st["exit_rule"].startswith("Mondays only"), st["exit_rule"]
os.remove(F21["STATE"]); run21(FAKE_END="2026-08-14"); st, _ = run21(FAKE_END="2026-11-20", FAKE_CRASH="1", WEEKLY_EXIT="1", EXIT_FROM="2027-01-01")
assert not any(c.get("exit_kind") for c in st["checks"]) and st["checks"][1]["day"][:7] == "2026-09", "before EXIT_FROM: monthly checks only"
os.remove(F21["STATE"])
print("ok   paper bot 21: Monday exit only from EXIT_FROM, only out of the fund, back in only at a monthly check")
print("ok   paper bot 21: momentum index fund + strict filter, Rs 1 lakh, monthly check on the first trading day, fund in units at NAV, waits for a late NAV, catch-up matches")

# Dec 7 2026: Monday-only exit (WEEKLY_EXIT=1 from EXIT_FROM): exits only on Mondays and only from that date; before it, the old rule
os.remove(env["STATE"]) if os.path.exists(env["STATE"]) else None
run(FAKE_END="2026-08-14"); st, out = run(FAKE_END="2026-11-20", FAKE_CRASH="1", WEEKLY_EXIT="1", EXIT_FROM="2026-08-15")
mx = [r for r in st["rebalances"] if r.get("daily_exit")]
assert mx and all(pd.Timestamp(r["day"]).weekday() == 0 and r["exit_kind"] == "monday" and r["weekly_exit"] for r in mx), [(r["day"], r.get("exit_kind")) for r in mx]
assert st["holdings"] == {} and not st["inside"] and st["exit_rule"].startswith("Mondays only from 2026-08-15"), st.get("exit_rule")
os.remove(env["STATE"]); run(FAKE_END="2026-08-14"); st, out = run(FAKE_END="2026-11-20", FAKE_CRASH="1", WEEKLY_EXIT="1", EXIT_FROM="2027-01-01")
assert not any(r.get("daily_exit") for r in st["rebalances"]), "bot 13 before EXIT_FROM: no mid-month exit (old rule)"
os.remove(env["STATE"]); run(FAKE_END="2026-08-14", **B20); st, out = run(FAKE_END="2026-11-20", FAKE_CRASH="1", WEEKLY_EXIT="1", EXIT_FROM="2027-01-01", **B20)
dx = [r for r in st["rebalances"] if r.get("daily_exit")]
assert dx and all(r["exit_kind"] == "daily" for r in dx), "bot 20 before EXIT_FROM keeps the daily exit"
os.remove(env["STATE"]); run(FAKE_END="2026-08-14", **B20); st, out = run(FAKE_END="2026-11-20", FAKE_CRASH="1", WEEKLY_EXIT="1", EXIT_FROM="2026-08-15", **B20)
dx = [r for r in st["rebalances"] if r.get("daily_exit")]
assert dx and all(pd.Timestamp(r["day"]).weekday() == 0 and r["exit_kind"] == "monday" for r in dx), [(r["day"], r.get("exit_kind")) for r in dx]
os.remove(env["STATE"])
print("ok   Monday-only exit: only on Mondays, only from EXIT_FROM; before that bot 13 has none and bot 20 keeps the daily exit")

# Dec 8: every alert starts with the strategy name (bots 13, 20 and 14 share the India channel); bot 20's buys list exact whole shares
AF = "/tmp/claude-0/india_alerts_test.json"
for f in (AF, env["STATE"]):
    if os.path.exists(f): os.remove(f)
run(FAKE_END="2026-08-14", NO_NOTIFY="", ALERT_FILE=AF, BOT_NAME="India top 5 (bot 20)", **B20)
q = json.load(open(AF)); assert q, "bot 20 queues an alert when it starts"
for a in q: assert a["title"].startswith("India top 5 (bot 20): ") and a["body"].startswith("India top 5 (bot 20) · ") and a["bot"] == "India top 5 (bot 20)", a
re_ = [a for a in q if "monthly reshuffle" in a["title"]]
assert all(" shares at about Rs " in a["body"] and "no top-up or trim" in a["body"] for a in re_), [a["body"] for a in re_]
run(FAKE_END="2026-11-20", FAKE_CRASH="1", WEEKLY_EXIT="1", EXIT_FROM="2026-08-15", NO_NOTIFY="", ALERT_FILE=AF, BOT_NAME="India top 5 (bot 20)", **B20)
q = json.load(open(AF)); ex = [a for a in q if "MONDAY EXIT" in a["title"]]
assert ex and all(a["title"].startswith("India top 5 (bot 20): MONDAY EXIT - sell all, go to ") and a["body"].startswith("India top 5 (bot 20) · MONDAY EXIT.") for a in ex), [a["title"] for a in q]
for f in (AF, env["STATE"]): os.remove(f)
run(FAKE_END="2026-08-14", NO_NOTIFY="", ALERT_FILE=AF)
q = json.load(open(AF)); assert q and all(a["title"].startswith("India 20 stocks (bot 13): ") and a["body"].startswith("India 20 stocks (bot 13) · ") for a in q), q
assert all("top up / trim" in a["body"] for a in q if "monthly reshuffle" in a["title"])
for f in (AF, env["STATE"]): os.remove(f)
print("ok   alerts start with the strategy name (bot 13 / bot 20); bot 20 lists exact whole shares and no top-ups; Monday exit title")
