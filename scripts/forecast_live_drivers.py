"""This week's maize ranges from the driver model (LightGBM quantiles on prices, arrivals, neighbour states, rain, MSP).

    FORECAST_DATA=2c PYTHONPATH=src .venv/bin/python scripts/forecast_live_drivers.py

The model and features are exactly phase 2c's (eval/forecast_drivers.py, docs/FORECAST_PLAN_2026-12-19.md), now
trained on every target known today. Each yard's latest eligible origin gets a 10/50/90 range at 4 and 8 weeks,
widened by phase 1's method: the split-conformal quantile of the out-of-sample misses (phase 2c's validation and test
forecasts) whose target week fell in the 52 weeks before today. The coverage shown beside each range is the one
measured on the 2023 to 2026 test, not a promise.
Writes data/live/forecast_drivers_maize.json, read by bele.forecast.service when the app passes it.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "live" / "forecast_drivers_maize.json"
HORIZONS = (4, 8)
ALPHA = 0.20


def main() -> None:
    import lightgbm as lgb

    if os.environ.get("FORECAST_DATA") != "2c":
        raise SystemExit("run with FORECAST_DATA=2c (the full data this model was tested on)")
    sys.path.insert(0, str(ROOT / "eval"))
    os.environ["DRIVERS_RETURN_ALL"] = "1"
    import forecast_drivers as D

    got = D.main()
    X, feats, preds = got["X"], got["features"], got["preds"]
    test_files = sorted((ROOT / "evidence").glob("R-forecast-drivers2c_maize_*.json"))
    test = json.loads(test_files[-1].read_text())
    today = pd.Timestamp(datetime.now().date())
    latest = X.sort_values("origin").groupby("market").tail(1)
    latest = latest[latest["last"] >= today - pd.Timedelta(weeks=3)]
    yards: dict = {}
    widen: dict = {}
    for h in HORIZONS:
        tr = X.dropna(subset=[f"y{h}"])
        y = np.log(tr[f"y{h}"] / tr.now)
        q = {}
        for a in (0.1, 0.5, 0.9):
            p = {k: v for k, v in got["params"].items() if k != "n_estimators"}
            p.update(objective="quantile", alpha=a, seed=7, bagging_seed=7, feature_fraction_seed=7)
            m = lgb.train(p, lgb.Dataset(tr[feats], y), num_boost_round=got["params"]["n_estimators"])
            q[a] = latest.now.to_numpy() * np.exp(m.predict(latest[feats]))
        lo, mid, hi = np.minimum(q[0.1], q[0.5]), q[0.5], np.maximum(q[0.9], q[0.5])
        pool = pd.concat([preds[("drivers", "validation", h)], preds[("drivers", "test", h)]])
        pool = pool.assign(target=pool["last"] + pd.Timedelta(weeks=h))
        known = pool[(pool.target <= today) & (pool.target > today - pd.Timedelta(weeks=52))]
        score = np.maximum(known.lo - known.y, known.y - known.hi) / known.mid
        n = len(score)
        qh = float(np.quantile(score, min(1.0, np.ceil((n + 1) * (1 - ALPHA)) / n), method="higher")) if n >= 20 else 0.0
        widen[h] = {"q_hat_rel": round(qh, 4), "n_known_misses": n}
        cov = test["results"]["drivers"]["test_rolling_cqr"][str(h)]
        for i, r in enumerate(latest.itertuples()):
            yards.setdefault(r.market, {"as_of": str(r.last.date()), "origin": str(r.origin.date()), "last_price": round(float(r.now), 1),
                                        "ranges": {}})["ranges"][str(h)] = {
                "low": round(float(max(lo[i] - qh * mid[i], 0)), 1), "mid": round(float(mid[i]), 1),
                "high": round(float(hi[i] + qh * mid[i]), 1), "coverage_measured": cov["coverage"], "coverage_n": cov["n"]}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "model": "Bele driver model (LightGBM quantiles: prices, arrivals in 5 states, neighbour-state prices, rain, MSP)",
        "built_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "trained_rows": int(X.dropna(subset=["y4"]).shape[0]),
        "tested_on": test_files[-1].name, "coverage_measured_on": "2023 to 2026 (held out)", "widening": widen,
        "yards": yards}, indent=1))
    for k, v in yards.items():
        print(k, v["as_of"], v["last_price"], {h: (r["low"], r["mid"], r["high"]) for h, r in v["ranges"].items()})
    print("wrote", OUT, "| widening", widen)


if __name__ == "__main__":
    main()
