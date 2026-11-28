"""Dip quality score (Nov 28, job 6 -> v3.4 test). Ridge model on 14 facts per dip, trained walk-forward: each year is scored by a model
fit only on earlier years (training stops 8 trading days before the year starts, so no trade label overlaps the test year).
Label = live-style trade return from the signal day's close (sell at the first close above the 5-day average, or after 5 days).
lag=1 builds the same facts from the previous day (for buys during the day: no look-ahead)."""
import numpy as np, pandas as pd
from sklearn.linear_model import Ridge
FEATS = ["r1", "r5x", "r20", "r60", "mom_rank", "above200", "vol20", "spy5", "spy200", "spyvol", "earn", "badnews", "sectorwide", "n_dips"]

def base_arrays(S):
    C = S.S_C; SPx = np.asarray(S.SP, float)
    def ret(a, k): o = np.full_like(a, np.nan, dtype=float); o[k:] = a[k:] / a[:-k] - 1; return o
    A = {"r1": ret(C, 1), "r5": ret(C, 5), "r20": ret(C, 20), "r60": ret(C, 60)}
    A["ab200"] = C / pd.DataFrame(C).rolling(200, min_periods=150).mean().values - 1
    A["v20"] = pd.DataFrame(A["r1"]).rolling(20, min_periods=15).std().values
    A["s5"] = np.r_[np.full(5, np.nan), SPx[5:] / SPx[:-5] - 1]; A["s200"] = SPx / pd.Series(SPx).rolling(200).mean().values - 1
    A["sv20"] = pd.Series(SPx).pct_change().rolling(20).std().values; A["ncand"] = S.SIG.sum(axis=1).astype(float)
    return A

def feat_rows(A, mr, earn, bad, sect, T, Jx, lag=0):
    T = np.asarray(T); Jx = np.asarray(Jx); tt = np.maximum(T - lag, 0)
    X = np.column_stack([A["r1"][tt, Jx], A["r5"][tt, Jx] - A["s5"][tt], A["r20"][tt, Jx], A["r60"][tt, Jx], mr[tt, Jx], A["ab200"][tt, Jx], A["v20"][tt, Jx],
                         A["s5"][tt], A["s200"][tt], A["sv20"][tt], earn[T, Jx].astype(float), bad[T, Jx].astype(float), sect[T, Jx].astype(float), A["ncand"][tt]])
    return np.nan_to_num(X)

def labels(S, T, Jx):
    C, M5, D = S.S_C, S.S_M5, S.S_C.shape[0]; y = np.full(len(T), np.nan)
    for i, (t, j) in enumerate(zip(T, Jx)):
        e = None
        for k in range(1, 6):
            if t + k >= D or not np.isfinite(C[t + k, j]): break
            e = t + k
            if C[t + k, j] > M5[t + k, j]: break
        if e is not None and C[t, j] > 0: y[i] = C[e, j] / C[t, j] - 1
    return y

def walk_forward(S, A, mr, earn, bad, sect, first_year=2004, qs=(0.2, 0.25, 0.35, 0.5)):
    D = S.S_C.shape[0]; T, Jx = np.nonzero(S.SIG); k = (T >= S.t0) & (T < D - 7); T, Jx = T[k], Jx[k]
    X = feat_rows(A, mr, earn, bad, sect, T, Jx); y = labels(S, T, Jx); ok = np.isfinite(y); T, Jx, X, y = T[ok], Jx[ok], X[ok], y[ok]
    yrs = pd.DatetimeIndex(S.dates[T]).year.values; models = {}
    for Y in range(first_year, int(pd.DatetimeIndex(S.dates).year.max()) + 1):
        cut = int(S.dates.searchsorted(pd.Timestamp(f"{Y}-01-01"))) - 8; tr = T < cut
        if tr.sum() < 500: continue
        mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-9; m = Ridge(alpha=10.0).fit((X[tr] - mu) / sd, np.clip(y[tr], -0.3, 0.3))
        p = m.predict((X[tr] - mu) / sd); models[Y] = (mu, sd, m, {q: float(np.quantile(p, q)) for q in qs})
    return models, (T, Jx, X, y, yrs)

def predict(models, S, X, T):
    yrs = pd.DatetimeIndex(S.dates[np.asarray(T)]).year.values; out = np.full(len(T), np.nan)
    for Y, (mu, sd, m, _) in models.items():
        k = yrs == Y
        if k.any(): out[k] = m.predict((X[k] - mu) / sd)
    return out, yrs

def skip_mask(models, S, X, T, Jx, q, shape):
    p, yrs = predict(models, S, X, T); mk = np.zeros(shape, bool)
    for Y, (_, _, _, th) in models.items():
        k = (yrs == Y) & np.isfinite(p) & (p < th[q]); mk[np.asarray(T)[k], np.asarray(Jx)[k]] = True
    return mk
