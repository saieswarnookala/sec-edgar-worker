"""Tests for scripts/paper_india_alpha.py on fake data (DRY=1)."""
import os, json, subprocess, sys
env = dict(os.environ, DRY="1", NO_NOTIFY="1", STATE="/tmp/claude-0/ialpha_state.json")
os.makedirs("/tmp/claude-0", exist_ok=True)
if os.path.exists(env["STATE"]): os.remove(env["STATE"])
def run(**kw):
    e = dict(env, **kw); r = subprocess.run([sys.executable, "scripts/paper_india_alpha.py"], env=e, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]; return json.load(open(e["STATE"])), r.stdout
st, out = run(FAKE_END="2026-08-14")
assert len(st["holdings"]) == 50, len(st["holdings"]); assert abs(sum(st["holdings"].values()) + st["cash"] - 1e6) < 1e6 * 0.007, "money adds up"
assert all(abs(v - list(st["holdings"].values())[0]) < 1 for v in st["holdings"].values()), "equal weight"
assert all(x in st["universe"] for x in st["holdings"]) and len(st["universe"]) == 300, "top 300 universe"
a = st["rebalances"][0]["alpha_pct"]; assert list(a.values()) == sorted(a.values(), reverse=True), "picked by highest alpha"
st, out = run(FAKE_END="2026-11-20")
reb = st["rebalances"]; assert [r["day"][:7] for r in reb] == ["2026-08", "2026-10"], [r["day"] for r in reb]   # start + October only (quarterly)
assert reb[1]["day"] == "2026-10-01", reb[1]["day"]
h = st["history"]; assert h[-1]["day"] == "2026-11-20" and len({x["day"] for x in h}) == len(h), "one history row per day"
st2, _ = run(FAKE_END="2026-11-20"); assert len(st2["rebalances"]) == 2 and st2["history"][-1] == h[-1], "re-run changes nothing"
tw = dict(STATE="/tmp/claude-0/ialpha_twin.json")
if os.path.exists(tw["STATE"]): os.remove(tw["STATE"])
st3, _ = run(FAKE_END="2026-11-20", FAKE_CRASH="1", FILTER="1", **tw)
assert st3["holdings"] == {} and not st3["rebalances"][-1]["inside"], "twin with crash filter: out when Nifty is below its 100-day average"
os.remove(env["STATE"]); os.remove(tw["STATE"])
# Dec 8 2026: bot 14 moves to the strict filter (Nifty AND equal-weight top 500) + Monday exit from EXIT_FROM; twins: old rule, monthly re-pick
import pandas as pd
S8 = dict(FILTER="strict", WEEKLY_EXIT="1")
run(FAKE_END="2026-08-14"); st, out = run(FAKE_END="2026-11-20", FAKE_CRASH="1", EXIT_FROM="2026-08-15", **S8)
dx = [r for r in st["rebalances"] if r.get("daily_exit")]
assert dx and all(r["exit_kind"] == "monday" and pd.Timestamp(r["day"]).weekday() == 0 and r["day"] >= "2026-08-15" for r in dx), [r["day"] for r in st["rebalances"]]
assert all(r["nifty_ok"] is False or r["ew_ok"] is False for r in dx), "exits only when the strict filter is off"
after = [r for r in st["rebalances"] if r["day"] > dx[0]["day"]]
assert all(r["day"][5:7] in ("01", "04", "07", "10") and r["day"][8:] <= "03" for r in after if not r.get("daily_exit")), "after a Monday exit, back only at a quarterly reshuffle"
assert st["crash_filter"] == "strict" and st["exit_rule"].startswith("Mondays only") and st["holdings"] == {}, (st["crash_filter"], st["exit_rule"])
os.remove(env["STATE"]); run(FAKE_END="2026-08-14"); st, _ = run(FAKE_END="2026-11-20", FAKE_CRASH="1", EXIT_FROM="2027-01-01", **S8)
assert not any(r.get("daily_exit") for r in st["rebalances"]), "before EXIT_FROM: no Monday exit"
os.remove(env["STATE"]); run(FAKE_END="2026-08-14"); st, _ = run(FAKE_END="2026-11-20", EVERY="monthly", TWIN="1")
assert [r["day"][:7] for r in st["rebalances"]] == ["2026-08", "2026-09", "2026-10", "2026-11"], [r["day"] for r in st["rebalances"]]
assert st["reshuffle_every"] == "month", "monthly twin re-picks every month"
AF = "/tmp/claude-0/ialpha_alerts.json"
for twin in ("", "1"):
    if os.path.exists(AF): os.remove(AF)
    os.remove(env["STATE"]); run(FAKE_END="2026-08-14", TWIN=twin); run(FAKE_END="2026-11-20", FAKE_CRASH="1", EXIT_FROM="2026-08-15", NO_NOTIFY="", ALERT_FILE=AF, TWIN=twin, **S8)
    q = json.load(open(AF)) if os.path.exists(AF) else []
    if twin: assert q == [], "twins never alert"
    else:
        ex = [a for a in q if "MONDAY EXIT" in a["title"]]
        assert ex and all(a["title"].startswith("India Alpha 50 (bot 14): MONDAY EXIT - sell all, go to ") and a["body"].startswith("India Alpha 50 (bot 14) · MONDAY EXIT.") and a["bot"] == "India Alpha 50 (bot 14)" for a in ex), [a["title"] for a in q]
        assert "stay out until the next quarterly reshuffle" in ex[0]["body"], ex[0]["body"]
os.remove(env["STATE"])
print("ok   Alpha 50 (bot 14): strict filter + Monday exit only from EXIT_FROM, back only at a quarterly reshuffle; monthly twin; twins never alert")
print("ok   India Alpha 50 paper bot: top-300 universe, 50 equal-weight by 1-year alpha, quarterly (Jan/Apr/Jul/Oct) reshuffle, catch-up, no double runs, filter twin")
