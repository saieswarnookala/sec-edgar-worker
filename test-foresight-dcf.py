# Offline tests for scripts/foresight_dcf.py (no network). Run: python3 test-foresight-dcf.py
import json, os, sys, math, tempfile, importlib.util
spec = importlib.util.spec_from_file_location("fd", "scripts/foresight_dcf.py"); fd = importlib.util.module_from_spec(spec); spec.loader.exec_module(fd)
ok = 0
def check(name, cond):
    global ok
    if not cond: print("FAIL", name); sys.exit(1)
    ok += 1

def fact(start, end, val, form="10-K", filed=None):
    x = {"end": end, "val": val, "form": form, "filed": filed or end}
    if start: x["start"] = start
    return x

def company(rev0=100e9, growth=0.10, margin=0.20, years=6, fy_end="12-31", q_ytd=True):
    """Fake companyfacts: annual revenue/OCF/capex for `years` fiscal years plus a 9-month YTD in the latest year."""
    rev, ocf, capex = [], [], []
    y0 = 2026 - years
    for i in range(years):
        y = y0 + i; r = rev0 * (1 + growth) ** i
        s, e = f"{y}-01-01", f"{y}-12-31"
        rev.append(fact(s, e, r)); ocf.append(fact(s, e, r * (margin + 0.05))); capex.append(fact(s, e, r * 0.05))
    if q_ytd:   # 9 months of 2026 and 2025 (2025 = 75% of the 2025 year, 2026 grows 10%)
        r25 = rev0 * (1 + growth) ** (years - 1)
        for tag, k in ((rev, 1.0), (ocf, margin + 0.05), (capex, 0.05)):
            tag.append(fact("2025-01-01", "2025-09-30", 0.75 * r25 * k / (1 + growth) , "10-Q"))
            tag.append(fact("2026-01-01", "2026-09-30", 0.75 * r25 * k, "10-Q"))
    U = lambda xs: {"units": {"USD": xs}}
    return {"facts": {"us-gaap": {"Revenues": U(rev), "NetCashProvidedByUsedInOperatingActivities": U(ocf),
                                  "PaymentsToAcquirePropertyPlantAndEquipment": U(capex),
                                  "CashAndCashEquivalentsAtCarryingValue": U([fact(None, "2026-09-30", 20e9, "10-Q")]),
                                  "LongTermDebt": U([fact(None, "2026-09-30", 10e9, "10-Q")]),
                                  "WeightedAverageNumberOfDilutedSharesOutstanding": {"units": {"shares": [fact("2026-07-01", "2026-09-30", 1.05e9, "10-Q")]}}},
                      "dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [fact(None, "2026-10-20", 1.0e9, "10-Q")]}}}}}

# 1) TTM = last FY + YTD - prior YTD
f = company()
rev, end = fd.ttm(f, fd.T["rev"])
r25 = 100e9 * 1.1 ** 5
check("ttm revenue", abs(rev - (r25 + 0.75 * r25 - 0.75 * r25 / 1.1)) < 1)
check("ttm end", end == "2026-09-30")
fu = fd.fundamentals(f)
check("shares = max(dei, diluted)", fu["shares"] == 1.05e9)
check("cash/debt", fu["cash"] == 20e9 and fu["debt"] == 10e9)
check("fcf = ocf - capex", abs(fu["fcf"] - 0.20 * fu["revenue"]) < 1e3)
check("5y revenue cagr", abs(fu["rev_cagr5"] - 0.10) < 1e-9)

# 2) DCF with zero growth equals the hand formula
ev, flows = fd.dcf(100.0, 0.2, [0.0] * 10, 0.10, tg=0.0)
check("zero-growth DCF = perpetuity", abs(ev - 20 / 0.10) < 1e-6)

# 3) reverse DCF reproduces the price it was solved from
fu2 = {"fcf": 10e9, "shares": 1e9, "cash": 5e9, "debt": 2e9}
g = 0.12; v, cf = 0.0, 10e9
for t in range(1, 11): cf *= 1 + g; v += cf / 1.1 ** t
ev = v + cf * 1.03 / (0.10 - 0.03) / 1.1 ** 10
price = (ev + 5e9 - 2e9) / 1e9
check("reverse DCF round trip", abs(fd.reverse_growth(fu2, price, 0.10) - g) < 1e-6)
check("reverse DCF none for negative FCF", fd.reverse_growth({**fu2, "fcf": -1}, price, 0.10) is None)

# 4) growth path fades to terminal
p = fd.path(0.30)
check("path starts at g0 and ends at 3%", abs(p[0] - 0.30) < 1e-12 and abs(p[-1] - 0.03) < 1e-12 and len(p) == 10)

# 5) full dry run on a fixture: all five companies, scenario chances sum to 1, sensible ordering
closes = {}
for s in list(fd.CO) + ["SPY"]:
    px, rows = 100.0, []
    for m in range(62):
        px *= 1.01 + (0.012 if s != "SPY" else 0.008) * math.sin(m + len(s)); rows.append([f"{2021 + m // 12}-{m % 12 + 1:02d}-15", px])
    closes[s] = rows
fx = {"facts": {s: company(growth=0.08 + 0.02 * i) for i, s in enumerate(fd.CO)}, "closes": closes, "rf": 0.043}
with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as t: json.dump(fx, t)
os.environ["FIXTURE"] = t.name; os.environ["NO_WRITE"] = "1"
doc = fd.main()
for s, v in doc["companies"].items():
    sc = v["scenarios"]
    check(f"{s} probs sum to 1", abs(sum(x["prob"] for x in sc.values()) - 1) < 1e-9)
    check(f"{s} bear <= base", sc["bear"]["value"] <= sc["base"]["value"] or s == "TSLA")
    check(f"{s} rate clamped", fd.R_MIN <= v["discount_rate"] <= fd.R_MAX)
    check(f"{s} sensitivity: higher rate -> lower value", v["sensitivity"]["values"][0][1] > v["sensitivity"]["values"][-1][1])
    check(f"{s} reading text", isinstance(v["reading"], str) and len(v["reading"]) > 10)
print(f"ok: {ok} checks passed")
