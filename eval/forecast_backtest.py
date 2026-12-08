"""R-forecast: rolling-origin backtest of Chronos-2 + conformal ranges on real Agmarknet history.

Protocol (pre-registered before the first run, 2026-12-08):
- Weekly modal price per market. Context = up to 156 weeks before the origin. Horizons 1, 2, 4, 8 weeks.
- Calibration origins: every 2 weeks from 2012-01 to 2014-12. Held-out test origins: every 2 weeks from
  2015-01 to the end of data minus 8 weeks. Test origins are never used to set anything.
- Metrics on test: MAPE of q50 vs persistence and seasonal-naive; coverage and mean width of the raw
  Chronos 10-90 band and of the calibrated band. Target coverage 80%.
Usage: uv run python eval/forecast_backtest.py --data data/raw/maize --commodity maize --state Karnataka \
         --markets Davangere Harihara Honnali Shimoga Shikaripura "H.B. Halli" Bangalore Hassan
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from bele.forecast import model as M
from bele.forecast.data import load, market_series

HORIZONS = [1, 2, 4, 8]
CONTEXT_WEEKS = 156
ALPHA = 0.20


def origins(s: pd.Series, start: str, end: str, step: int = 2) -> list[int]:
    idx = s.index
    pos = [i for i, d in enumerate(idx) if pd.Timestamp(start) <= d <= pd.Timestamp(end)]
    pos = pos[::step]
    ok = []
    for i in pos:
        ctx = s.iloc[max(0, i - CONTEXT_WEEKS) : i + 1]
        fut = s.iloc[i + 1 : i + 1 + max(HORIZONS)]
        if ctx.notna().sum() >= 52 and len(fut) == max(HORIZONS) and fut.notna().all() and not np.isnan(ctx.iloc[-1]):
            ok.append(i)
    return ok


def run(args) -> dict:
    df = load(args.data, args.commodity)
    jobs = []  # (market, split, origin index)
    series = {}
    for m in args.markets:
        s = market_series(df, args.state, m)
        series[m] = s
        for i in origins(s, "2012-01-01", "2014-12-31"):
            jobs.append((m, "cal", i))
        for i in origins(s, "2015-01-01", str(s.index[-1 - max(HORIZONS)].date())):
            jobs.append((m, "test", i))
    H = max(HORIZONS)
    contexts = []
    for m, _split, i in jobs:
        ctx = series[m].iloc[max(0, i - CONTEXT_WEEKS) : i + 1].interpolate(limit_direction="both").to_numpy()
        contexts.append(ctx)
    raws: list[M.RawForecast] = []
    for b in range(0, len(contexts), 64):
        raws += M.chronos_batch(contexts[b : b + 64], H)

    cal_scores: dict[int, list[float]] = {h: [] for h in HORIZONS}
    for (m, split, i), raw in zip(jobs, raws):
        if split != "cal":
            continue
        fut = series[m].iloc[i + 1 : i + 1 + H].to_numpy()
        for h in HORIZONS:
            cal_scores[h].append(M.cqr_scores(fut[h - 1], raw.q10[h - 1], raw.q90[h - 1], raw.q50[h - 1]))
    cal = M.fit_calibration(cal_scores, ALPHA)

    rows = []
    for (m, split, i), raw, ctx in zip(jobs, raws, contexts):
        fut = series[m].iloc[i + 1 : i + 1 + H].to_numpy()
        adj = M.apply_calibration(raw, cal)
        pers = M.persistence(ctx, H)
        snaive = M.seasonal_naive(ctx, H)
        for h in HORIZONS:
            y = fut[h - 1]
            rows.append({
                "market": m, "split": split, "origin": str(series[m].index[i].date()), "h": h, "y": y, "now": float(ctx[-1]),
                "q10": float(adj.q10[h - 1]), "q50": float(adj.q50[h - 1]), "q90": float(adj.q90[h - 1]),
                "ape_chronos": abs(raw.q50[h - 1] - y) / y,
                "ape_persistence": abs(pers[h - 1] - y) / y,
                "ape_seasonal_naive": abs(snaive[h - 1] - y) / y,
                "in_raw": raw.q10[h - 1] <= y <= raw.q90[h - 1],
                "in_cal": adj.q10[h - 1] <= y <= adj.q90[h - 1],
                "width_raw_rel": (raw.q90[h - 1] - raw.q10[h - 1]) / raw.q50[h - 1],
                "width_cal_rel": (adj.q90[h - 1] - adj.q10[h - 1]) / adj.q50[h - 1],
            })
    allrows = pd.DataFrame(rows)
    Path(args.out).mkdir(exist_ok=True)
    allrows.to_csv(Path(args.out) / f"forecasts_{args.commodity}.csv", index=False)
    # calibration-period rows use the calibration they were fitted on (in-sample for coverage), so every
    # metric below is computed on the held-out test split only
    t = allrows[allrows.split == "test"]
    by_h = t.groupby("h").agg(
        n=("y", "size"),
        mape_chronos=("ape_chronos", "mean"),
        mape_persistence=("ape_persistence", "mean"),
        mape_seasonal_naive=("ape_seasonal_naive", "mean"),
        coverage_raw=("in_raw", "mean"),
        coverage_calibrated=("in_cal", "mean"),
        width_raw=("width_raw_rel", "mean"),
        width_calibrated=("width_cal_rel", "mean"),
    ).round(4)
    by_market = t[t.h == 4].groupby("market").agg(
        coverage_calibrated=("in_cal", "mean"), mape_chronos=("ape_chronos", "mean"),
        mape_persistence=("ape_persistence", "mean")).round(4)
    return {
        "protocol": __doc__.split("Usage")[0].strip(),
        "data": {"source": "Agmarknet via public mirror github.com/iancovert/Agmarknet", "commodity": args.commodity,
                 "state": args.state, "markets": args.markets,
                 "date_range": [str(min(s.index[0] for s in series.values()).date()),
                                str(max(s.index[-1] for s in series.values()).date())]},
        "model": M.MODEL_ID, "alpha": ALPHA, "calibration": {"n_origins": cal.n_cal, "q_hat_rel": cal.q_hat_rel},
        "test_points": int(len(t)), "test_origins": int(t[t.h == 1].shape[0]),
        "by_horizon_weeks": json.loads(by_h.to_json(orient="index")),
        "by_market_h4": json.loads(by_market.to_json(orient="index")),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--commodity", required=True)
    ap.add_argument("--state", default="Karnataka")
    ap.add_argument("--markets", nargs="+", required=True)
    ap.add_argument("--out", default="evidence")
    args = ap.parse_args()
    res = run(args)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    out = Path(args.out) / f"R-forecast_{args.commodity}_{stamp}.json"
    out.write_text(json.dumps(res, indent=2, default=float))
    print(json.dumps(res["by_horizon_weeks"], indent=2))
    print("calibration:", res["calibration"])
    print("saved", out)


if __name__ == "__main__":
    main()
