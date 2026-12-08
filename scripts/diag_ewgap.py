"""Read-only (Dec 7 2026): how far the strict crash filter's two parts are from their 100-day averages, using paper bot 20's own code."""
import os, sys
os.environ.setdefault("CRASH_FILTER", "strict"); sys.argv = [sys.argv[0]]; sys.path.insert(0, "scripts")
import paper_india_mom as B
C, PC, O, V = B.load_recent(); M = B.market(C, PC, O, V); dates = M["C"].index
n, g = B.ext(dates); ewi, ew_from = B.ew_index(M)
me, mn = ewi.rolling(100).mean(), n.rolling(100).mean()
print("date        EW-500 level  its 100-day avg   gap    | Nifty      100-day avg   gap")
for d in dates[-15:]:
    print(f"{d.date()}  {ewi[d]:12.2f}  {me[d]:14.2f}  {(ewi[d] / me[d] - 1) * 100:+6.2f}%  | {n[d]:9.1f}  {mn[d]:11.1f}  {(n[d] / mn[d] - 1) * 100:+6.2f}%")
d = dates[-1]
print(f"EW-500 change: 5 days {(ewi[d] / ewi[dates[-6]] - 1) * 100:+.2f}%, 20 days {(ewi[d] / ewi[dates[-21]] - 1) * 100:+.2f}%, 60 days {(ewi[d] / ewi[dates[-61]] - 1) * 100:+.2f}%; peak of last 100 days {ewi[dates[-100:]].max():.2f}")
