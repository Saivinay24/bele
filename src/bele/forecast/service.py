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

from bele.domain.decision import PriceRange
from bele.forecast import model as M

HORIZON_WEEKS = (4, 8)


class RangeProvider(Protocol):
    def ranges(self, crop: str, mandi: str) -> tuple[list[PriceRange], dict] | None: ...


def latest_backtest(evidence_dir: Path, crop: str) -> dict | None:
    files = sorted(evidence_dir.glob(f"R-forecast_{crop}_*.json"))
    return json.loads(files[-1].read_text()) if files else None


class ChronosRanges:
    def __init__(self, df_by_crop: dict, evidence_dir: Path, state: str = "Karnataka") -> None:
        self.df_by_crop, self.evidence_dir, self.state = df_by_crop, evidence_dir, state

    @lru_cache(maxsize=64)
    def ranges(self, crop: str, mandi: str):
        from bele.forecast.data import market_series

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
        cov = bt["by_horizon_weeks"]
        out = [PriceRange(h * 7, float(adj.q10[h - 1]), float(adj.q50[h - 1]), float(adj.q90[h - 1]),
                          measured_coverage=cov[str(h)]["coverage_calibrated"]) for h in HORIZON_WEEKS]
        meta = {"model": M.MODEL_ID, "as_of": str(s.index[-1].date()), "last_price": float(ctx[-1]),
                "history_weeks": len(ctx), "series": [float(x) for x in np.round(ctx[-52:], 1)],
                "calibrated_on": "2012-2014 origins", "coverage_held_out": {h: cov[str(h)]["coverage_calibrated"]
                                                                            for h in HORIZON_WEEKS}}
        return out, meta


class FixedRanges:
    """Deterministic ranges for tests and the harness (no model load)."""

    def __init__(self, table: dict[tuple[str, str], list[PriceRange]]) -> None:
        self.table = table

    def ranges(self, crop: str, mandi: str):
        r = self.table.get((crop, mandi))
        return (r, {"model": "fixed (test)", "as_of": None}) if r else None
