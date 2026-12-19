"""Range provider for the agent: calibrated Chronos-2 ranges for a crop at a mandi, from the latest data.

The calibration (per-horizon widening) is read from the backtest evidence file of record, so the live
ranges carry the same measured coverage the deck reports. Results are cached per (crop, mandi).
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Protocol

import numpy as np
import pandas as pd

from bele.domain.decision import PriceRange
from bele.forecast import model as M

HORIZON_WEEKS = (4, 8)
MIN_WEEKS_LAST_YEAR = 20
"""[ours] Live prices only: a forecast needs the yard to have reported in at least 20 of the last 52 weeks."""


class RangeProvider(Protocol):
    def ranges(self, crop: str, mandi: str) -> tuple[list[PriceRange], dict] | None: ...


def latest_backtest(evidence_dir: Path, crop: str) -> dict | None:
    files = sorted(evidence_dir.glob(f"R-forecast_{crop}_*.json"))
    return json.loads(files[-1].read_text()) if files else None


def recent_coverage(evidence_dir: Path, crop: str) -> dict | None:
    """The same ranges measured on recent prices (eval/forecast_recent.py: origins from 2023, calibration of record,
    nothing refitted), or None when it has not been run. With live prices on, this is the coverage the screens show:
    it is the honest figure for prices that reach this week (77% at 4 weeks and 72% at 8 on 2023 to 2026, against
    81% and 83% on 2015 to 2017)."""
    files = sorted(evidence_dir.glob(f"R-forecast-recent_{crop}_*.json"))
    return json.loads(files[-1].read_text()) if files else None


DRIVERS_MAX_AGE_DAYS = 14
"""[ours] The driver model's ranges are built by a script (scripts/forecast_live_drivers.py); older than two weeks they
are stale and the Chronos-2 ranges are used instead."""


def driver_ranges(path: Path | None, crop: str, mandi: str) -> dict | None:
    """This yard's ranges from the driver model's file, or None (no file, other crop, yard not in it, or stale)."""
    from datetime import datetime, timezone

    if path is None or crop != "maize" or not path.is_file():
        return None
    d = json.loads(path.read_text())
    built = datetime.fromisoformat(d["built_at_utc"])
    if (datetime.now(timezone.utc) - built).days > DRIVERS_MAX_AGE_DAYS or mandi not in d["yards"]:
        return None
    return {**d["yards"][mandi], "model": d["model"], "coverage_measured_on": d["coverage_measured_on"],
            "tested_on": d["tested_on"], "built_at_utc": d["built_at_utc"]}


class ChronosRanges:
    def __init__(self, df_by_crop: dict, evidence_dir: Path, state: str = "Karnataka", drivers_file: Path | None = None) -> None:
        self.df_by_crop, self.evidence_dir, self.state, self.drivers_file = df_by_crop, evidence_dir, state, drivers_file

    @lru_cache(maxsize=64)
    def ranges(self, crop: str, mandi: str):
        from bele.forecast import live
        from bele.forecast.data import market_series

        dr = driver_ranges(self.drivers_file, crop, mandi)
        if dr is not None:
            df = self.df_by_crop.get(crop)
            k = df[(df["state"] == self.state) & (df["market"] == mandi)] if df is not None else None
            as_of = min(dr["as_of"], str(k["date"].max().date())) if k is not None and len(k) else dr["as_of"]
            try:
                series = market_series(df, self.state, mandi).dropna().iloc[-52:]
            except (KeyError, AttributeError, TypeError):
                series = pd.Series(dtype=float)
            out = [PriceRange(h * 7, r["low"], r["mid"], r["high"], measured_coverage=r["coverage_measured"])
                   for h in HORIZON_WEEKS for r in [dr["ranges"][str(h)]]]
            meta = {"model": dr["model"], "as_of": as_of, "last_price": dr["last_price"], "history_weeks": len(series),
                    "series": [float(x) for x in np.round(series.to_numpy(), 1)],
                    "calibrated_on": "misses of the last 52 weeks", "coverage_measured_on": dr["coverage_measured_on"],
                    "coverage_held_out": {h: dr["ranges"][str(h)]["coverage_measured"] for h in HORIZON_WEEKS},
                    "coverage_n": {h: dr["ranges"][str(h)]["coverage_n"] for h in HORIZON_WEEKS},
                    "tested_on": dr["tested_on"]}
            return out, meta
        df = self.df_by_crop.get(crop)
        bt = latest_backtest(self.evidence_dir, crop)
        if df is None or bt is None:
            return None
        try:
            s = market_series(df, self.state, mandi).dropna()
        except KeyError:
            return None
        ctx = s.iloc[-156:].to_numpy()
        raw = M.chronos_batch([ctx], max(HORIZON_WEEKS))[0]
        cal = M.Calibration(bt["alpha"], {int(k): v for k, v in bt["calibration"]["q_hat_rel"].items()},
                            bt["calibration"]["n_origins"])
        adj = M.apply_calibration(raw, cal)
        cov, measured_on = bt["by_horizon_weeks"], "2015 to mid 2017 (held out)"
        recent = recent_coverage(self.evidence_dir, crop) if live.enabled() else None
        if recent and all(str(h) in recent["by_horizon_weeks"] for h in HORIZON_WEEKS):
            cov, measured_on = recent["by_horizon_weeks"], " to ".join(x[:4] for x in recent["data"]["origins"]) + " (recent prices)"
        out = [PriceRange(h * 7, float(adj.q10[h - 1]), float(adj.q50[h - 1]), float(adj.q90[h - 1]),
                          measured_coverage=cov[str(h)]["coverage_calibrated"]) for h in HORIZON_WEEKS]
        as_of = s.index[-1].date()  # the Sunday that labels the last week
        if live.enabled():  # with prices up to this week that Sunday can lie ahead: say the last day with a price
            k = df[(df["state"] == self.state) & (df["market"] == mandi)]
            as_of = min(as_of, k["date"].max().date())
            # the model reads the last 156 reporting weeks as one unbroken run. If the yard reported in fewer than
            # MIN_WEEKS_LAST_YEAR of the 52 weeks before its last one (the recent history is missing, or the yard went
            # quiet), old weeks would be glued to this week and the range would mean nothing: give no forecast
            year = s[s.index > s.index[-1] - pd.Timedelta(weeks=52)]
            if len(year) < MIN_WEEKS_LAST_YEAR:
                return None
        meta = {"model": M.MODEL_ID, "as_of": str(as_of), "last_price": float(ctx[-1]),
                "history_weeks": len(ctx), "series": [float(x) for x in np.round(ctx[-52:], 1)],
                "calibrated_on": "2012-2014 origins", "coverage_held_out": {h: cov[str(h)]["coverage_calibrated"]
                                                                            for h in HORIZON_WEEKS},
                "coverage_n": {h: cov[str(h)]["n"] for h in HORIZON_WEEKS}, "coverage_measured_on": measured_on,
                "coverage_of_record_2015_2017": {h: bt["by_horizon_weeks"][str(h)]["coverage_calibrated"] for h in HORIZON_WEEKS}}
        return out, meta


class FixedRanges:
    """Deterministic ranges for tests and the harness (no model load)."""

    def __init__(self, table: dict[tuple[str, str], list[PriceRange]]) -> None:
        self.table = table

    def ranges(self, crop: str, mandi: str):
        r = self.table.get((crop, mandi))
        return (r, {"model": "fixed (test)", "as_of": None}) if r else None
