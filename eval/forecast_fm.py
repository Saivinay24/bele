"""Phase 2b of docs/FORECAST_PLAN_2026-12-19.md: off-the-shelf forecasting models on phase 2's scored rows.

Rules are in the plan (written before any of these models ran). Four steps, because TiRex-2 and Toto 2.0 need a newer
torch than the app, so they run in a separate eval-only environment (.venv-fm, gitignored):

  PYTHONPATH=src .venv/bin/python eval/forecast_fm.py prep      # contexts + covariates -> evidence/cache/fm_inputs.pkl
  .venv-fm/bin/python eval/forecast_fm.py gen                   # TiRex-2, TiRex-2 + covariates, Toto 2.0 -> fm_raw_*.pkl
  PYTHONPATH=src .venv/bin/python eval/forecast_fm.py chronos   # Chronos-2 + covariates -> fm_raw_chronos2_cov.pkl
  PYTHONPATH=src .venv/bin/python eval/forecast_fm.py score     # choose on validation, score test once, phase 3 rupees

Only scored origins are forecast (2W grid from 2019), the same (market, origin) jobs phase 2 scored.
Writes evidence/R-forecast-fm_maize_<time>.json.
"""

from __future__ import annotations

import json
import os
import pickle
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "evidence" / "cache"
SUFFIX = "" if os.environ.get("FORECAST_DATA", "2") == "2" else "_" + os.environ["FORECAST_DATA"]
INPUTS = CACHE / f"fm_inputs{SUFFIX}.pkl"
H, HORIZONS = 8, (4, 8)
CTX = 156
COVS = ("ka_median", "district_arrivals_log", "maharashtra", "mp", "ap", "rain_4w")


def raw_path(name: str) -> Path:
    return CACHE / f"fm_raw_{name}{SUFFIX}.pkl"


# ------------------------------------------------------------------ prep (app env)
def prep() -> None:
    import pandas as pd

    sys.path.insert(0, str(ROOT / "eval"))
    import forecast_drivers as D
    from forecast_recal import build_jobs

    _df, jobs, contexts, weekly_by = build_jobs()
    cache = pickle.loads((CACHE / "recal_raw.pkl").read_bytes())
    assert len(cache["jobs"]) == len(jobs) and all(np.array_equal(a, b) for a, b in zip(cache["contexts"], contexts)), \
        "jobs differ from phase 1's cache"
    os.environ["BELE_LIVE_PRICES"] = "1"
    from bele.forecast import live
    from bele.forecast.data import load, market_series
    from bele.geo import MANDIS

    df = load(ROOT / "data" / "raw" / "maize", "maize")
    wk = {}
    for y in sorted(set(live.YARDS) | set(MANDIS)):
        try:
            wk[y] = market_series(df, "Karnataka", y)
        except KeyError:
            pass
    ka_med = pd.concat(wk.values(), axis=1, sort=True).median(axis=1, skipna=True)
    state = {n: D.state_price_series(s) for s, n in ((27, "maharashtra"), (23, "mp"), (28, "ap"))}
    dist = {d: D.arrivals("district", d) for d in set(D.YARD_DISTRICT.values())}
    rain = pd.read_csv(D.NAT / "rain_daily.csv", parse_dates=["date"])
    rain_w = {d: rain[rain.district == n].set_index("date").rain_mm.resample("W").sum().rolling(4).sum()
              for d, n in D.DISTRICT_RAIN.items()}

    def series_on(s: pd.Series, dates: pd.DatetimeIndex) -> np.ndarray:
        if s.empty:
            return np.full(len(dates), np.nan)
        s = s.dropna().sort_index()
        idx = s.index.searchsorted(dates, side="right") - 1  # value on or before each date
        out = np.where(idx >= 0, s.to_numpy()[np.clip(idx, 0, None)], np.nan)
        stale = (idx >= 0) & (dates - s.index[np.clip(idx, 0, None)] > pd.Timedelta(weeks=3))
        out[stale | (idx < 0)] = np.nan
        return out

    def fill(a: np.ndarray) -> np.ndarray:
        a = pd.Series(a).ffill().to_numpy()
        m = np.nanmean(a) if np.isfinite(a).any() else 0.0
        return np.where(np.isfinite(a), a, m).astype(np.float32)

    grid = set(D.GRID)
    rows = []
    for (m, o, last), ctx in zip(jobs, contexts):
        if o not in grid or o < D.VAL_START:
            continue
        dates = weekly_by[m].dropna()
        dates = dates[dates.index <= o].index[-CTX:]
        assert len(dates) == len(ctx)
        d = D.YARD_DISTRICT[m]
        cov = {"ka_median": series_on(ka_med, dates), "district_arrivals_log": np.log1p(series_on(dist[d], dates)),
               "maharashtra": series_on(state["maharashtra"], dates), "mp": series_on(state["mp"], dates),
               "ap": series_on(state["ap"], dates), "rain_4w": series_on(rain_w[d], dates)}
        rows.append({"key": (m, o, last), "ctx": np.asarray(ctx, dtype=np.float32), "cov": {k: fill(v) for k, v in cov.items()},
                     "cov_present": {k: float(np.isfinite(v).mean()) for k, v in cov.items()}})
    INPUTS.write_bytes(pickle.dumps(rows))
    pres = {k: round(float(np.mean([r["cov_present"][k] for r in rows])), 3) for k in COVS}
    print(f"prep: {len(rows)} jobs; covariate share present before filling: {pres}")


# ------------------------------------------------------------------ gen (fm env)
def gen() -> None:
    import torch

    rows = pickle.loads(INPUTS.read_bytes())
    torch.manual_seed(7)
    from tirex2 import TimeseriesType, load_model

    tx = load_model("NX-AI/TiRex-2", device="cpu")
    for name, with_cov in (("tirex2", False), ("tirex2_cov", True)):
        if raw_path(name).is_file():
            continue
        out = {}
        for b in range(0, len(rows), 64):
            chunk = rows[b:b + 64]
            ts = [TimeseriesType(target=torch.tensor(r["ctx"])[None, :],
                                 past_covariates=torch.tensor(np.stack([r["cov"][k] for k in COVS])) if with_cov else None,
                                 future_covariates=None) for r in chunk]
            fc = tx.forecast(ts, prediction_length=H, output_type="numpy")
            for r, f in zip(chunk, fc):
                f = np.asarray(f)[0]  # (9 quantiles, H)
                out[r["key"]] = (f[0], f[4], f[8])
        raw_path(name).write_bytes(pickle.dumps(out))
        print(name, len(out))

    if not raw_path("toto2").is_file():
        from toto2 import Toto2Model

        model = Toto2Model.from_pretrained("Datadog/Toto-2.0-313m").to("cpu").eval()
        out = {}
        with torch.no_grad():
            for b in range(0, len(rows), 32):
                chunk = rows[b:b + 32]
                tgt = torch.tensor(np.stack([r["ctx"] for r in chunk]))[:, None, :]
                pad = (-tgt.shape[-1]) % 32  # Toto patches are 32 long: left-pad, padded weeks masked as missing
                mask = torch.ones_like(tgt, dtype=torch.bool)
                if pad:
                    tgt = torch.cat([tgt[..., :1].repeat(1, 1, pad), tgt], dim=-1)
                    mask = torch.cat([torch.zeros(tgt.shape[0], 1, pad, dtype=torch.bool), mask], dim=-1)
                q = model.forecast({"target": tgt, "target_mask": mask,
                                    "series_ids": torch.zeros(len(chunk), 1, dtype=torch.long)},
                                   horizon=H, decode_block_size=768, has_missing_values=bool(pad))
                q = q.float().cpu().numpy()  # (9, batch, 1, H)
                for i, r in enumerate(chunk):
                    out[r["key"]] = (q[0, i, 0], q[4, i, 0], q[8, i, 0])
        raw_path("toto2").write_bytes(pickle.dumps(out))
        print("toto2", len(out))


# ------------------------------------------------------------------ chronos with covariates (app env)
def chronos() -> None:
    from bele.forecast.model import QUANTILES, _pipeline

    rows = pickle.loads(INPUTS.read_bytes())
    pipe = _pipeline()
    out = {}
    for b in range(0, len(rows), 64):
        chunk = rows[b:b + 64]
        inputs = [{"target": r["ctx"], "past_covariates": {k: r["cov"][k] for k in COVS}} for r in chunk]
        qs, _ = pipe.predict_quantiles(inputs, prediction_length=H, quantile_levels=QUANTILES)
        for r, q in zip(chunk, qs):
            a = q[0].float().cpu().numpy()  # (H, 3)
            out[r["key"]] = (a[:, 0], a[:, 1], a[:, 2])
    raw_path("chronos2_cov").write_bytes(pickle.dumps(out))
    print("chronos2_cov", len(out))


# ------------------------------------------------------------------ score (app env)
def score() -> None:
    import pandas as pd

    sys.path.insert(0, str(ROOT / "eval"))
    import forecast_drivers as D

    # phase 2's LightGBM drivers predictions, rebuilt by its own code path (deterministic, seed fixed)
    os.environ["DRIVERS_RETURN_PREDS"] = "1"
    p2 = D.main()
    fms = {n: pickle.loads(raw_path(n).read_bytes()) for n in ("tirex2", "toto2", "tirex2_cov", "chronos2_cov")}
    frames = {}
    for split in ("validation", "test"):
        for h in HORIZONS:
            base = p2[("drivers", split, h)].copy()
            frames[("lgbm_drivers", split, h)] = base
            for n, raw in fms.items():
                d = base.copy()
                q = [raw.get((r.market, r.origin, r["last"])) for _, r in d.iterrows()]
                keep = [x is not None for x in q]
                d, q = d[keep], [x for x in q if x is not None]
                d["lo"] = [min(x[0][h - 1], x[1][h - 1]) for x in q]
                d["mid"] = [x[1][h - 1] for x in q]
                d["hi"] = [max(x[2][h - 1], x[1][h - 1]) for x in q]
                frames[(n, split, h)] = d

    def mape(d, col):
        return float((abs(d[col] - d.y) / d.y).mean())

    val4 = {n: mape(frames[(n, "validation", 4)], "mid") for n in ["lgbm_drivers", *fms]}
    best_fm = min(fms, key=lambda n: val4[n])
    for split in ("validation", "test"):
        for h in HORIZONS:
            a, b = frames[("lgbm_drivers", split, h)], frames[(best_fm, split, h)]
            j = a.merge(b[["market", "origin", "lo", "mid", "hi"]], on=["market", "origin"], suffixes=("", "_fm"))
            for c in ("lo", "mid", "hi"):
                j[c] = (j[c] + j[c + "_fm"]) / 2
            frames[("ens", split, h)] = j.drop(columns=["lo_fm", "mid_fm", "hi_fm"])
    val4["ens"] = mape(frames[("ens", "validation", 4)], "mid")
    names = ["lgbm_drivers", *fms, "ens"]

    def rolling_cqr(n, h):
        val, te = frames[(n, "validation", h)], frames[(n, "test", h)]
        pool = pd.concat([val, te]).sort_values("origin")
        pool["target"] = pool["last"] + pd.Timedelta(weeks=h)
        pool["score"] = np.maximum(pool.lo - pool.y, pool.y - pool.hi) / pool.mid
        ins = []
        for r in te.itertuples():
            known = pool[(pool.target <= r.origin) & (pool.target > r.origin - pd.Timedelta(weeks=52))]
            if len(known) < 20:
                continue
            k = len(known)
            qh = float(np.quantile(known.score, min(1.0, np.ceil((k + 1) * (1 - D.ALPHA)) / k), method="higher"))
            ins.append(r.lo - qh * r.mid <= r.y <= r.hi + qh * r.mid)
        return round(float(np.mean(ins)), 4)

    res = {}
    for n in names:
        res[n] = {}
        for split in ("validation", "test"):
            for h in HORIZONS:
                d = frames[(n, split, h)]
                res[n][f"{split}_h{h}"] = {"n": int(len(d)), "mape_model": round(mape(d, "mid"), 4),
                                           "mape_persistence": round(mape(d, "now"), 4)}
        res[n]["test_rolling_cqr"] = {str(h): rolling_cqr(n, h) for h in HORIZONS}
        res[n]["test_by_year_h4"] = {str(y): {"model": round(mape(g, "mid"), 4), "persistence": round(mape(g, "now"), 4)}
                                     for y, g in frames[(n, "test", 4)].groupby(frames[(n, "test", 4)].origin.dt.year)}
    chosen = min(names, key=lambda n: val4[n])
    t4 = res[chosen]["test_h4"]
    passed = t4["mape_model"] <= 0.9 * t4["mape_persistence"] and all(0.78 <= res[chosen]["test_rolling_cqr"][str(h)] <= 0.82 for h in HORIZONS)
    out = {"protocol": "docs/FORECAST_PLAN_2026-12-19.md, phase 2b", "best_fm_on_validation": best_fm,
           "chosen_on_validation": chosen, "validation_h4_mape": {k: round(v, 4) for k, v in val4.items()}, "pass": bool(passed),
           "results": res}
    path = ROOT / "evidence" / f"R-forecast-fm{SUFFIX.strip('_')}_maize_{datetime.now().strftime('%Y%m%d-%H%M')}.json"
    path.write_text(json.dumps(out, indent=1, default=str))
    for n in names:
        r = res[n]
        print(f"{n:13} val h4 {r['validation_h4']['mape_model']:.4f} h8 {r['validation_h8']['mape_model']:.4f} | test h4 "
              f"{r['test_h4']['mape_model']:.4f} (persist {r['test_h4']['mape_persistence']:.4f}) h8 {r['test_h8']['mape_model']:.4f} "
              f"(persist {r['test_h8']['mape_persistence']:.4f}) | cov {r['test_rolling_cqr']} | n {r['test_h4']['n']}")
    print("best fm:", best_fm, "| chosen:", chosen, "| pass:", passed)
    print("by year h4 (chosen):", res[chosen]["test_by_year_h4"])
    print("saved", path)


if __name__ == "__main__":
    {"prep": prep, "gen": gen, "chronos": chronos, "score": score}[sys.argv[1]]()
