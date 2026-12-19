"""Phase 2 of docs/FORECAST_PLAN_2026-12-19.md: does a model that sees the drivers beat "price stays as last week"?

Rules (pre-registered in the plan before this script first ran):
- Scored rows: exactly phase 1's (7 cluster yards, app-eligible origins on the 2W grid; validation 2019-2022, test
  2023 on), joined on (market, origin, h), so Chronos, persistence and this model are judged on the same rows.
- Every feature at an origin uses only data dated on or before that origin. Targets: log(price at last+h / price now).
- Model: LightGBM quantile regression (10/50/90), one per horizon. Hyper-parameters fixed below before any run, never
  tuned. Two feature sets: "price_only" and "drivers" (price_only + Karnataka-wide price, other states, arrivals, rain,
  MSP). Validation picks the set (lower 4-week MAPE). For validation the model trains on targets up to 2018-12-31;
  for test it is retrained on targets up to 2022-12-31. The test window is never used to fit or choose.
- Ranges: the raw 10-90 band, and the band widened by phase 1's chosen method (rolling 52-week split conformal).
- Pass bar on test: 4-week MAPE at least 10% below persistence, and range coverage 78% to 82% at both horizons.
Writes evidence/R-forecast-drivers_maize_<time>.json.
Usage: PYTHONPATH=src .venv/bin/python eval/forecast_drivers.py
"""

from __future__ import annotations

import json
import os
import pickle
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
NAT = ROOT / "data" / "national" / "maize"
CEDA = ROOT / "data" / "national" / "ceda_pages"
HORIZONS = (4, 8)
TRAIN_START = pd.Timestamp("2009-06-01")
VAL_START, TEST_START = pd.Timestamp("2019-01-01"), pd.Timestamp("2023-01-01")
GRID = pd.date_range("2019-01-06", "2030-01-01", freq="2W")
ALPHA = 0.20
PARAMS = dict(n_estimators=400, learning_rate=0.03, num_leaves=15, min_child_samples=40, subsample=0.8,
              subsample_freq=1, colsample_bytree=0.8, reg_lambda=1.0, verbose=-1)  # fixed before the first run
YARD_DISTRICT = {"Davangere": 567, "Harihara": 567, "Honnali": 567, "Harappana Halli": 567,
                 "Shimoga": 568, "Shikaripura": 568, "H.B. Halli": 565}  # Census 2011 districts
DISTRICT_RAIN = {567: "Davanagere", 568: "Shimoga", 565: "Bellary"}
OTHER_STATES = {36: "telangana", 27: "maharashtra", 23: "mp", 10: "bihar", 28: "ap"}
ALL_STATES = (29, 36, 28, 27, 23, 10, 8, 33, 24, 9)


def ceda(kind: str, state: int, district: int | None) -> pd.Series:
    """Daily CEDA series from the cached pages (whatever has been fetched): arrivals tonnes or modal price."""
    rows = []
    for f in sorted(CEDA.glob(f"{kind}_{state}_{district or 0}_*.json")):
        rows += json.loads(f.read_text())
    if not rows:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    d = pd.DataFrame(rows)
    col = "qty" if kind == "quantities" else "p_modal"
    s = pd.Series(pd.to_numeric(d[col], errors="coerce").to_numpy(), index=pd.to_datetime(d["t"])).sort_index()
    return s[~s.index.duplicated()].dropna()


def weekly_sum(s: pd.Series) -> pd.Series:
    return s.resample("W").sum(min_count=1)


def weekly_mean(s: pd.Series) -> pd.Series:
    return s.resample("W").mean()

DATA = os.environ.get("FORECAST_DATA", "2")  # "2": phase 2 data (CEDA only); "2c": phase 2c (plan, Phase 2c rules)
DGI_STATE = {27: "Maharashtra", 23: "Madhya Pradesh", 28: "Andhra Pradesh"}


def arrivals(kind: str, ident: int) -> pd.Series:
    """Weekly arrivals: kind "state" or "district" (Census 2011 id), or "national"."""
    if DATA == "2c":
        a = pd.read_csv(NAT / "arrivals_weekly.csv", parse_dates=["week"])
        key = "national5" if kind == "national" else f"{kind}_{ident}"
        s = a[a.series == key].set_index("week").tonnes
        return s.sort_index()
    if kind == "district":
        return weekly_sum(ceda("quantities", 29, ident))
    if kind == "state":
        return weekly_sum(ceda("quantities", ident, None))
    parts = [weekly_sum(ceda("quantities", s, None)) for s in ALL_STATES]
    return pd.concat([v for v in parts if not v.empty], axis=1, sort=True).sum(axis=1, min_count=1)


STATE_PRICE_SCALE: dict = {}


def state_price_series(sid: int) -> pd.Series:
    """Weekly state maize price: CEDA, and under 2c continued after 2025-10-30 by data.gov.in (level-checked)."""
    c = weekly_mean(ceda("prices", sid, None))
    if DATA != "2c" or sid not in DGI_STATE:
        return c
    g = pd.read_csv(NAT / "state_prices_datagovin.csv", parse_dates=["date"])
    g = g[g.state == DGI_STATE[sid]].set_index("date").modal_median.resample("W").mean()
    both = pd.concat([c, g], axis=1, keys=["c", "g"]).loc["2025-08-01":"2025-10-26"].dropna()
    r = float((both.c / both.g).median()) if len(both) >= 4 else 1.0
    scale = r if abs(r - 1) > 0.02 else 1.0
    STATE_PRICE_SCALE[DGI_STATE[sid]] = {"overlap_weeks": int(len(both)), "median_ratio_ceda_over_dgi": round(r, 4), "scale_applied": round(scale, 4)}
    tail = g[g.index > c.dropna().index.max()] * scale
    return pd.concat([c.dropna(), tail]).sort_index()



def lr(a, b):
    return np.log(a / b) if a and b and a > 0 and b > 0 and np.isfinite(a) and np.isfinite(b) else np.nan


def at(s: pd.Series, t: pd.Timestamp):
    """Latest value on or before t (no look-ahead), within 3 weeks."""
    if s is None or s.empty:
        return np.nan
    p = s[s.index <= t].dropna()
    if p.empty or p.index[-1] < t - pd.Timedelta(weeks=3):
        return np.nan
    return float(p.iloc[-1])


def ratio_vs_last_year(s: pd.Series, t: pd.Timestamp, weeks: int = 4):
    """Sum of the last `weeks` weeks vs the same weeks a year before (log ratio). Needs both."""
    if s is None or s.empty:
        return np.nan
    now = s[(s.index > t - pd.Timedelta(weeks=weeks)) & (s.index <= t)].sum(min_count=1)
    ly = s[(s.index > t - pd.Timedelta(weeks=52 + weeks)) & (s.index <= t - pd.Timedelta(weeks=52))].sum(min_count=1)
    return lr(now, ly)


def main():
    import lightgbm as lgb

    os.environ["BELE_LIVE_PRICES"] = "1"
    from bele.forecast import live
    from bele.forecast.data import load, market_series
    from bele.forecast.service import MIN_WEEKS_LAST_YEAR
    from bele.geo import MANDIS

    df = load(ROOT / "data" / "raw" / "maize", "maize")
    weekly = {}
    for y in sorted(set(live.YARDS) | set(MANDIS)):
        try:
            weekly[y] = market_series(df, "Karnataka", y)
        except KeyError:
            pass
    ka_med = pd.concat(weekly.values(), axis=1, sort=True).median(axis=1, skipna=True)
    state_price = {s: state_price_series(s) for s in OTHER_STATES}
    state_arr = {29: arrivals("state", 29)}
    nat_arr = arrivals("national", 0)
    dist_arr = {d: arrivals("district", d) for d in set(YARD_DISTRICT.values())}
    rain = pd.read_csv(NAT / "rain_daily.csv", parse_dates=["date"])
    rain_by = {d: rain[rain.district == n].set_index("date").rain_mm for d, n in DISTRICT_RAIN.items()}
    msp = pd.read_csv(NAT / "msp.csv", parse_dates=["effective_from"]).sort_values("effective_from")

    def rain_feats(d: int, t: pd.Timestamp):
        r = rain_by[d]
        season_start = pd.Timestamp(year=t.year if t.month >= 6 else t.year - 1, month=6, day=1)
        cum = r[(r.index >= season_start) & (r.index <= t)].sum()
        normals = []
        for k in range(1, 11):  # the same span in each of the 10 years before
            s0, t0 = season_start - pd.DateOffset(years=k), t - pd.DateOffset(years=k)
            normals.append(r[(r.index >= s0) & (r.index <= t0)].sum())
        last4 = r[(r.index > t - pd.Timedelta(weeks=4)) & (r.index <= t)].sum()
        return lr(cum + 1, np.mean(normals) + 1), last4

    def msp_at(t):
        m = msp[msp.effective_from <= t]
        return float(m.msp_rs_qtl.iloc[-1]) if len(m) and (t - m.effective_from.iloc[-1]).days < 400 else np.nan

    rows = []
    for m in MANDIS:
        if m not in weekly:
            continue
        w = weekly[m]
        s = w.dropna()
        for o in pd.date_range(TRAIN_START, s.index[-1], freq="W"):
            past = s[s.index <= o]
            if len(past) < 60 or len(past[past.index > past.index[-1] - pd.Timedelta(weeks=52)]) < MIN_WEEKS_LAST_YEAR:
                continue
            last = past.index[-1]
            if last < o - pd.Timedelta(weeks=3):
                continue
            p0 = float(past.iloc[-1])
            f = {"market": m, "origin": o, "last": last, "now": p0,
                 "woy_sin": np.sin(2 * np.pi * o.isocalendar().week / 52), "woy_cos": np.cos(2 * np.pi * o.isocalendar().week / 52)}
            for k in (1, 4, 8, 13, 26):
                f[f"r{k}"] = lr(p0, at(w, last - pd.Timedelta(weeks=k)))
            for h in HORIZONS:  # what the season did last year over the same h weeks (known at the origin)
                f[f"ly{h}"] = lr(at(w, last - pd.Timedelta(weeks=52 - h)), at(w, last - pd.Timedelta(weeks=52)))
            f["vol13"] = float(np.nanstd(np.diff(np.log(past.iloc[-14:].to_numpy())))) if len(past) >= 14 else np.nan
            # drivers
            f["ka_gap"] = lr(p0, at(ka_med, o))
            f["ka_r4"] = lr(at(ka_med, o), at(ka_med, o - pd.Timedelta(weeks=4)))
            for sid, name in OTHER_STATES.items():
                sp = state_price[sid]
                f[f"{name}_gap"] = lr(at(sp, o), p0)
                f[f"{name}_r4"] = lr(at(sp, o), at(sp, o - pd.Timedelta(weeks=4)))
            d = YARD_DISTRICT[m]
            f["arr_dist_ly"] = ratio_vs_last_year(dist_arr[d], o)
            f["arr_ka_ly"] = ratio_vs_last_year(state_arr[29], o)
            f["arr_nat_ly"] = ratio_vs_last_year(nat_arr, o)
            f["arr_dist_r4"] = lr(dist_arr[d][(dist_arr[d].index > o - pd.Timedelta(weeks=4)) & (dist_arr[d].index <= o)].sum(min_count=1),
                                  dist_arr[d][(dist_arr[d].index > o - pd.Timedelta(weeks=8)) & (dist_arr[d].index <= o - pd.Timedelta(weeks=4))].sum(min_count=1))
            f["rain_season"], f["rain_4w"] = rain_feats(d, o)
            f["msp_gap"] = lr(p0, msp_at(o))
            for h in HORIZONS:
                y = w.get(last + pd.Timedelta(weeks=h))
                f[f"y{h}"] = float(y) if y is not None and not pd.isna(y) else np.nan
            rows.append(f)
    X = pd.DataFrame(rows)
    price_only = ["woy_sin", "woy_cos", "r1", "r4", "r8", "r13", "r26", "ly4", "ly8", "vol13"]
    drivers = price_only + ["ka_gap", "ka_r4"] + [c for c in X.columns if c.endswith("_gap") and c not in ("ka_gap",)] + \
        [c for c in X.columns if c.endswith("_r4") and c not in ("r4", "ka_r4")] + \
        ["arr_dist_ly", "arr_ka_ly", "arr_nat_ly", "arr_dist_r4", "rain_season", "rain_4w"]
    drivers = list(dict.fromkeys(drivers))
    coverage_of = {c: round(float(X[c].notna().mean()), 3) for c in drivers}

    # the scored rows: phase 1's grid, joined with Chronos from phase 1's cache
    cache = pickle.loads((ROOT / "evidence" / "cache" / "recal_raw.pkl").read_bytes())
    chron = {}
    for (m, o, last), raw in zip(cache["jobs"], cache["raws"]):
        for h in HORIZONS:
            chron[(m, o, h)] = float(raw.q50[h - 1])

    def fit_predict(train, test, feats, h):
        tr = train.dropna(subset=[f"y{h}"])
        ytr = np.log(tr[f"y{h}"] / tr.now)
        out = {}
        for q in (0.1, 0.5, 0.9):
            p = {k: v for k, v in PARAMS.items() if k != "n_estimators"}
            p.update(objective="quantile", alpha=q, seed=7, bagging_seed=7, feature_fraction_seed=7)
            mdl = lgb.train(p, lgb.Dataset(tr[feats], ytr), num_boost_round=PARAMS["n_estimators"])
            out[q] = test.now.to_numpy() * np.exp(mdl.predict(test[feats]))
        lo, mid, hi = np.minimum(out[0.1], out[0.5]), out[0.5], np.maximum(out[0.9], out[0.5])
        return lo, mid, hi

    smoke = os.environ.get("SMOKE") == "1"  # validation only, nothing saved: for catching bugs before the real run
    splits = {"validation": (VAL_START, VAL_START, TEST_START), "test": (TEST_START, TEST_START, pd.Timestamp("2100-01-01"))}
    if smoke:
        splits.pop("test")
    results, preds = {}, {}
    for name, feats in (("price_only", price_only), ("drivers", drivers)):
        for split, (train_end, a, b) in splits.items():
            for h in HORIZONS:
                train = X[X["last"] + pd.Timedelta(weeks=h) < train_end]  # target known before the window opens
                sc = X[X.origin.isin(GRID) & (X.origin >= a) & (X.origin < b)].dropna(subset=[f"y{h}"]).copy()
                sc = sc[[(r.market, r.origin, h) in chron for r in sc.itertuples()]]
                lo, mid, hi = fit_predict(train, sc, feats, h)
                sc = sc.assign(lo=lo, mid=mid, hi=hi, y=sc[f"y{h}"], h=h, chronos=[chron[(r.market, r.origin, h)] for r in sc.itertuples()])
                preds[(name, split, h)] = sc
                results.setdefault(name, {}).setdefault(split, {})[str(h)] = {
                    "n": int(len(sc)), "train_rows": int(train[f"y{h}"].notna().sum()),
                    "mape_model": round(float((abs(sc.mid - sc.y) / sc.y).mean()), 4),
                    "mape_persistence": round(float((abs(sc.now - sc.y) / sc.y).mean()), 4),
                    "mape_chronos": round(float((abs(sc.chronos - sc.y) / sc.y).mean()), 4),
                    "direction_hit": round(float((np.sign(sc.mid - sc.now) == np.sign(sc.y - sc.now))[sc.y != sc.now].mean()), 4),
                    "coverage_raw": round(float(((sc.lo <= sc.y) & (sc.y <= sc.hi)).mean()), 4),
                    "width_raw": round(float(((sc.hi - sc.lo) / sc.mid).mean()), 4)}

    # phase 1's chosen widening (rolling 52 weeks of known misses), applied to each set's own test band
    def rolling_cqr(name, h):
        val, te = preds[(name, "validation", h)], preds[(name, "test", h)]
        pool = pd.concat([val, te]).sort_values("origin")
        pool["target"] = pool["last"] + pd.Timedelta(weeks=h)
        pool["score"] = np.maximum(pool.lo - pool.y, pool.y - pool.hi) / pool.mid
        ins, wid = [], []
        for r in te.itertuples():
            known = pool[(pool.target <= r.origin) & (pool.target > r.origin - pd.Timedelta(weeks=52))]
            if len(known) < 20:
                continue
            n = len(known)
            qh = float(np.quantile(known.score, min(1.0, np.ceil((n + 1) * (1 - ALPHA)) / n), method="higher"))
            lo, hi = r.lo - qh * r.mid, r.hi + qh * r.mid
            ins.append(lo <= r.y <= hi)
            wid.append((hi - lo) / r.mid)
        return {"n": len(ins), "coverage": round(float(np.mean(ins)), 4), "width": round(float(np.mean(wid)), 4)}

    if os.environ.get("DRIVERS_RETURN_PREDS") == "1":  # phase 2b reuses these rows; nothing printed or saved
        return preds
    if os.environ.get("DRIVERS_RETURN_ALL") == "1":  # scripts/forecast_live_drivers.py: the live forecast
        return {"preds": preds, "X": X, "features": drivers, "params": PARAMS}
    if smoke:
        for n, r in results.items():
            for h in HORIZONS:
                v = r["validation"][str(h)]
                print(f"SMOKE {n:10} val h{h} model {v['mape_model']:.4f} persist {v['mape_persistence']:.4f} chronos {v['mape_chronos']:.4f} cov_raw {v['coverage_raw']:.3f} n {v['n']} train {v['train_rows']}")
        print("feature coverage:", coverage_of)
        return
    for name in results:  # per year: CEDA arrivals and state prices end 2025-10-30, so 2026 rows run without them
        results[name]["test_by_year"] = {str(h): {str(y): {"n": int(len(g)), "mape_model": round(float((abs(g.mid - g.y) / g.y).mean()), 4),
                                                         "mape_persistence": round(float((abs(g.now - g.y) / g.y).mean()), 4)}
                                                  for y, g in preds[(name, "test", h)].groupby(preds[(name, "test", h)].origin.dt.year)}
                                         for h in HORIZONS}
        results[name]["test_rolling_cqr"] = {str(h): rolling_cqr(name, h) for h in HORIZONS}
    chosen = min(results, key=lambda n: results[n]["validation"]["4"]["mape_model"])
    t4 = results[chosen]["test"]["4"]
    passed = t4["mape_model"] <= 0.9 * t4["mape_persistence"] and \
        all(0.78 <= results[chosen]["test_rolling_cqr"][str(h)]["coverage"] <= 0.82 for h in HORIZONS)
    # phase 3 (rules in the plan): rupees per quintal of each sell-or-hold policy against selling today
    from bele.constants import CROPS, WAREHOUSE_LOAN_RATE_PA
    mz = CROPS["maize"]
    rupees = {}
    for h in HORIZONS:
        d = preds[(chosen, "test", h)]
        m = h * 7 / 30.4

        def net(price):
            return price * (1 - mz.shrink_per_month_stored * m) - mz.storage_cost_per_qtl_month * m - d.now * WAREHOUSE_LOAN_RATE_PA * m / 12 - d.now
        gain = net(d.y)
        rules = {"always_hold": pd.Series(True, index=d.index), "model_mid": net(d.mid) > 0, "model_low": net(d.lo) > 0,
                 "chronos_mid": net(d.chronos) > 0, "perfect_foresight": gain > 0}
        rupees[str(h)] = {k: {"mean_rs_qtl": round(float(gain.where(r, 0).mean()), 1), "hold_share": round(float(r.mean()), 3),
                              "holds_losing_over_50": round(float((gain[r] < -50).mean()), 3) if r.any() else None,
                              "worst_hold_rs_qtl": round(float(gain[r].min()), 1) if r.any() else None}
                          for k, r in rules.items()}
        rupees[str(h)]["n"] = int(len(d))
    out = {"data": DATA, "state_price_join": STATE_PRICE_SCALE, "phase3_rupees_vs_sell_today": rupees, "protocol": __doc__.split("Usage")[0].strip(), "params": PARAMS, "features": {"price_only": price_only, "drivers": drivers},
           "feature_coverage": coverage_of, "chosen_on_validation": chosen, "pass": bool(passed), "results": results}
    path = ROOT / "evidence" / f"R-forecast-drivers{'' if DATA == '2' else DATA}_maize_{datetime.now().strftime('%Y%m%d-%H%M')}.json"
    path.write_text(json.dumps(out, indent=1, default=str))
    for n, r in results.items():
        for split in ("validation", "test"):
            for h in HORIZONS:
                v = r[split][str(h)]
                print(f"{n:10} {split:10} h{h}  model {v['mape_model']:.4f}  persist {v['mape_persistence']:.4f}  chronos {v['mape_chronos']:.4f}"
                      f"  dir {v['direction_hit']:.3f}  cov_raw {v['coverage_raw']:.3f}  n {v['n']}")
        print(f"{n:10} test rolling-CQR: {r['test_rolling_cqr']}")
        print(f"{n:10} test by year h4: {r['test_by_year']['4']}")
    print("chosen:", chosen, "| pass:", passed)
    for h, r in rupees.items():
        print(f"rupees h{h} (n {r['n']}):", {k: v for k, v in r.items() if k != "n"})
    print("feature coverage:", coverage_of)
    print("saved", path)


if __name__ == "__main__":
    main()
