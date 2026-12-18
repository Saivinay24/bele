"""R-forecast-recent: does the range the app shows still hold on recent prices?

The app's ranges are Chronos-2 10-90 bands widened by the calibration of record (fitted on 2012 to 2014 origins,
evidence/R-forecast_maize_*.json). Their coverage was measured on 2015 to mid 2017. Since 17 Dec 2026 the app reads
prices up to this week, so this script measures the SAME ranges (same model, same calibration, nothing refitted) on
origins every 2 weeks from 2023-01 to the end of the data minus 8 weeks.

Rules, fixed before the first run (17 Dec 2026):
- Markets: the cluster mandis that have recent history (bele.forecast.live recent file); a market is used only at
  origins where the app itself would give a forecast (at least service.MIN_WEEKS_LAST_YEAR reporting weeks in the 52
  before the origin), and only for horizons whose target week has a reported price.
- Context: the last 156 reporting weeks before the origin, as the app builds it. Target coverage 80%.
- The result is written beside the file of record under a different name, so the app's calibration is not replaced.
Usage: BELE_LIVE_PRICES=1 PYTHONPATH=src uv run --extra forecast python eval/forecast_recent.py
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

import pandas as pd

from bele.forecast import model as M
from bele.forecast.data import load, market_series
from bele.forecast.service import MIN_WEEKS_LAST_YEAR, latest_backtest
from bele.geo import MANDIS

ROOT = Path(__file__).resolve().parents[1]
HORIZONS, H = (4, 8), 8
START = pd.Timestamp("2023-01-01")


def main() -> None:
    os.environ["BELE_LIVE_PRICES"] = "1"
    df = load(ROOT / "data" / "raw" / "maize", "maize")
    bt = latest_backtest(ROOT / "evidence", "maize")
    cal = M.Calibration(bt["alpha"], {int(k): v for k, v in bt["calibration"]["q_hat_rel"].items()}, bt["calibration"]["n_origins"])
    jobs, contexts = [], []
    for m in MANDIS:
        try:
            weekly = market_series(df, "Karnataka", m)  # weekly, gaps of up to 3 weeks filled, longer gaps missing
        except KeyError:
            continue
        s = weekly.dropna()
        if s.index[-1] < START:
            continue
        for o in pd.date_range(START, s.index[-1] - pd.Timedelta(weeks=H), freq="2W"):
            past = s[s.index <= o]
            if len(past) < 60 or len(past[past.index > past.index[-1] - pd.Timedelta(weeks=52)]) < MIN_WEEKS_LAST_YEAR:
                continue
            if past.index[-1] < o - pd.Timedelta(weeks=3):
                continue  # the yard was silent at this origin: the app would be showing an older "as of"
            jobs.append((m, past.index[-1]))
            contexts.append(past.iloc[-156:].to_numpy())
    raws = []
    for b in range(0, len(contexts), 64):
        raws += M.chronos_batch(contexts[b:b + 64], H)
    rows = []
    for (m, last), raw, ctx in zip(jobs, raws, contexts):
        weekly = market_series(df, "Karnataka", m)
        adj = M.apply_calibration(raw, cal)
        for h in HORIZONS:
            target = last + pd.Timedelta(weeks=h)
            y = weekly.get(target)
            if y is None or pd.isna(y):
                continue
            rows.append({"market": m, "origin": str(last.date()), "h": h, "y": float(y), "now": float(ctx[-1]),
                         "in_raw": bool(raw.q10[h - 1] <= y <= raw.q90[h - 1]), "in_cal": bool(adj.q10[h - 1] <= y <= adj.q90[h - 1]),
                         "ape_chronos": abs(raw.q50[h - 1] - y) / y, "ape_persistence": abs(ctx[-1] - y) / y,
                         "width_cal_rel": float((adj.q90[h - 1] - adj.q10[h - 1]) / adj.q50[h - 1])})
    t = pd.DataFrame(rows)
    by_h = {str(h): {"n": int(len(g)), "coverage_calibrated": round(float(g.in_cal.mean()), 4),
                     "coverage_raw": round(float(g.in_raw.mean()), 4), "mape_chronos": round(float(g.ape_chronos.mean()), 4),
                     "mape_persistence": round(float(g.ape_persistence.mean()), 4),
                     "width_calibrated": round(float(g.width_cal_rel.mean()), 4)} for h, g in t.groupby("h")}
    by_year = {str(y): {"n": int(len(g)), "coverage_calibrated": round(float(g.in_cal.mean()), 4)}
               for y, g in t[t.h == 4].groupby(t[t.h == 4].origin.str[:4])}
    by_market = {m: {"n": int(len(g)), "coverage_calibrated": round(float(g.in_cal.mean()), 4)} for m, g in t[t.h == 4].groupby("market")}
    res = {"protocol": __doc__.split("Usage")[0].strip(), "model": M.MODEL_ID, "alpha": bt["alpha"],
           "calibration_of_record": {"file": sorted((ROOT / "evidence").glob("R-forecast_maize_*.json"))[-1].name,
                                     "n_origins": cal.n_cal, "refitted": False},
           "data": {"source": "Agmarknet: public mirror to June 2017, data.gov.in after it (data/recent/maize)",
                    "markets": sorted(t.market.unique()), "origins": [t.origin.min(), t.origin.max()]},
           "of_record_2015_2017": {h: {"n": bt["by_horizon_weeks"][h]["n"], "coverage_calibrated": bt["by_horizon_weeks"][h]["coverage_calibrated"]}
                                   for h in ("4", "8")},
           "by_horizon_weeks": by_h, "h4_by_year": by_year, "h4_by_market": by_market}
    out = ROOT / "evidence" / f"R-forecast-recent_maize_{datetime.now().strftime('%Y%m%d-%H%M')}.json"
    out.write_text(json.dumps(res, indent=2))
    print(json.dumps({k: res[k] for k in ("of_record_2015_2017", "by_horizon_weeks", "h4_by_year", "h4_by_market")}, indent=1))
    print("saved", out)


if __name__ == "__main__":
    main()
