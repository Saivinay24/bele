"""Phase 1 of docs/FORECAST_PLAN_2026-12-19.md: recalibrate the ranges on a rolling recent window.

Rules (pre-registered in the plan, 19 Dec 2026, before this script first ran):
- Origins: every week from 2018-01 for the calibration pool; SCORED origins every 2 weeks (2W grid from 2019-01-06).
  Validation 2019-01-01 to 2022-12-31 chooses the scheme; test 2023-01-01 to 8 weeks before the last price is scored
  once with that choice. Every candidate's test score is printed too, but the choice is fixed by validation alone.
- Markets: the 7 cluster yards; an origin counts only where the app itself would forecast (>= 60 past weeks, >= 20
  reporting weeks in the 52 before, last report within 3 weeks). Context: the last 156 reporting weeks, as the app.
- Model: Chronos-2 zero-shot 10/50/90 (unchanged). Only the widening changes.
- Schemes: "record" (the 2012-2014 calibration the app uses now) and rolling split-conformal with a window of the last
  W weeks of known misses (W = 52, 104, 156, all). A miss is "known" at an origin only if its target week is on or
  before that origin: no look-ahead. Target coverage 80%.
- Choice on validation: mean |coverage - 0.80| over h = 4 and 8, smallest; a tie (within 0.5 point) goes to the
  narrower band. Pass bar on test: 78 to 82% at both horizons, no year below 70%.
Writes evidence/R-forecast-recal_maize_<time>.json and caches the raw forecasts for phase 2 (evidence/cache/).
Usage: PYTHONPATH=src .venv/bin/python eval/forecast_recal.py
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
HORIZONS, H = (4, 8), 8
POOL_START, VAL_START, TEST_START = pd.Timestamp("2018-01-01"), pd.Timestamp("2019-01-01"), pd.Timestamp("2023-01-01")
GRID = pd.date_range("2019-01-06", "2030-01-01", freq="2W")
ALPHA = 0.20
WINDOWS = (52, 104, 156, None)
CACHE = ROOT / "evidence" / "cache" / "recal_raw.pkl"


def build_jobs():
    os.environ["BELE_LIVE_PRICES"] = "1"
    from bele.forecast.data import load, market_series
    from bele.forecast.service import MIN_WEEKS_LAST_YEAR
    from bele.geo import MANDIS

    df = load(ROOT / "data" / "raw" / "maize", "maize")
    jobs, contexts, weekly_by = [], [], {}
    for m in MANDIS:
        try:
            weekly = market_series(df, "Karnataka", m)
        except KeyError:
            continue
        weekly_by[m] = weekly
        s = weekly.dropna()
        for o in pd.date_range(POOL_START, s.index[-1] - pd.Timedelta(weeks=H), freq="W"):
            past = s[s.index <= o]
            if len(past) < 60 or len(past[past.index > past.index[-1] - pd.Timedelta(weeks=52)]) < MIN_WEEKS_LAST_YEAR:
                continue
            if past.index[-1] < o - pd.Timedelta(weeks=3):
                continue
            jobs.append((m, o, past.index[-1]))
            contexts.append(past.iloc[-156:].to_numpy())
    return df, jobs, contexts, weekly_by


def main() -> None:
    from bele.forecast import model as M
    from bele.forecast.service import latest_backtest

    df, jobs, contexts, weekly_by = build_jobs()
    key = (len(jobs), str(jobs[0]), str(jobs[-1]))
    if CACHE.is_file() and pickle.loads(CACHE.read_bytes())["key"] == key:
        raws = pickle.loads(CACHE.read_bytes())["raws"]
    else:
        raws = []
        for b in range(0, len(contexts), 64):
            raws += M.chronos_batch(contexts[b:b + 64], H)
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_bytes(pickle.dumps({"key": key, "raws": raws, "jobs": jobs, "contexts": contexts}))
    # one row per (origin, h) with a real target price
    rows = []
    for (m, o, last), raw, ctx in zip(jobs, raws, contexts):
        for h in HORIZONS:
            target = last + pd.Timedelta(weeks=h)
            y = weekly_by[m].get(target)
            if y is None or pd.isna(y):
                continue
            q10, q50, q90 = float(raw.q10[h - 1]), float(raw.q50[h - 1]), float(raw.q90[h - 1])
            rows.append({"market": m, "origin": o, "target": target, "h": h, "y": float(y), "now": float(ctx[-1]),
                         "q10": q10, "q50": q50, "q90": q90, "score": M.cqr_scores(float(y), q10, q90, q50)})
    t = pd.DataFrame(rows).sort_values("origin").reset_index(drop=True)
    bt = latest_backtest(ROOT / "evidence", "maize")
    record = {int(k): v for k, v in bt["calibration"]["q_hat_rel"].items()}

    def widening(row, W):
        if W == "record":
            return record[row.h]
        known = t[(t.h == row.h) & (t.target <= row.origin)]
        if W is not None:
            known = known[known.target > row.origin - pd.Timedelta(weeks=W)]
        n = len(known)
        if n < 20:
            return np.nan
        level = min(1.0, np.ceil((n + 1) * (1 - ALPHA)) / n)
        return float(np.quantile(known.score.to_numpy(), level, method="higher"))

    scored = t[t.origin.isin(GRID) & (t.origin >= VAL_START)].copy()
    schemes = ["record"] + [W for W in WINDOWS]
    names = {"record": "record_2012_2014", 52: "rolling_52w", 104: "rolling_104w", 156: "rolling_156w", None: "expanding"}
    res: dict = {}
    for W in schemes:
        w = scored.apply(lambda r: widening(r, W), axis=1)
        lo, hi = scored.q10 - w * scored.q50, scored.q90 + w * scored.q50
        ok = w.notna()
        d = scored[ok].assign(inside=((lo <= scored.y) & (scored.y <= hi))[ok], width=((hi - lo) / scored.q50)[ok])
        out = {}
        for split, part in (("validation", d[d.origin < TEST_START]), ("test", d[d.origin >= TEST_START])):
            out[split] = {str(h): {"n": int(len(g)), "coverage": round(float(g.inside.mean()), 4), "width": round(float(g.width.mean()), 4)}
                          for h, g in part.groupby("h")}
            out[split + "_by_year_h4"] = {str(y): {"n": int(len(g)), "coverage": round(float(g.inside.mean()), 4)}
                                          for y, g in part[part.h == 4].groupby(part[part.h == 4].origin.dt.year)}
        res[names[W]] = out

    def val_key(name):
        v = res[name]["validation"]
        err = np.mean([abs(v[str(h)]["coverage"] - 0.80) for h in HORIZONS])
        wid = np.mean([v[str(h)]["width"] for h in HORIZONS])
        return (round(err / 0.005), wid)

    chosen = min((n for n in res if n != "record_2012_2014"), key=val_key)
    test = res[chosen]["test"]
    passed = all(0.78 <= test[str(h)]["coverage"] <= 0.82 for h in HORIZONS) and \
        all(v["coverage"] >= 0.70 for v in res[chosen]["test_by_year_h4"].values())
    point = {split: {str(h): {"mape_chronos": round(float((abs(g.q50 - g.y) / g.y).mean()), 4),
                              "mape_persistence": round(float((abs(g.now - g.y) / g.y).mean()), 4), "n": int(len(g))}
                     for h, g in part.groupby("h")}
             for split, part in (("validation", scored[scored.origin < TEST_START]), ("test", scored[scored.origin >= TEST_START]))}
    out = {"protocol": __doc__.split("Usage")[0].strip(), "model": M.MODEL_ID, "alpha": ALPHA,
           "markets": sorted(t.market.unique()), "origins_pool": [str(t.origin.min().date()), str(t.origin.max().date())],
           "chosen_on_validation": chosen, "test_of_chosen": test, "test_by_year_h4_of_chosen": res[chosen]["test_by_year_h4"],
           "pass": passed, "all_schemes": res, "point_forecast": point}
    path = ROOT / "evidence" / f"R-forecast-recal_maize_{datetime.now().strftime('%Y%m%d-%H%M')}.json"
    path.write_text(json.dumps(out, indent=1))
    print(json.dumps({k: out[k] for k in ("chosen_on_validation", "test_of_chosen", "test_by_year_h4_of_chosen", "pass", "point_forecast")}, indent=1))
    for n, r in res.items():
        print(f"{n:18} val h4 {r['validation']['4']['coverage']:.3f} h8 {r['validation']['8']['coverage']:.3f} | "
              f"test h4 {r['test']['4']['coverage']:.3f} h8 {r['test']['8']['coverage']:.3f} width h4 {r['test']['4']['width']:.3f}")
    print("saved", path)


if __name__ == "__main__":
    main()
