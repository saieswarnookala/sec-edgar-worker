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
