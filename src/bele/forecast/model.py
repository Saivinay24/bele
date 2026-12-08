"""Price ranges that state their uncertainty: Chronos-2 zero-shot quantiles + split conformal calibration.

Chronos-2 (amazon/chronos-2) is a pretrained time-series foundation model; we do not train it on our data.
Its raw 10-90% band is then corrected with conformalised quantile regression (CQR, Romano et al. 2019):
on past forecast origins we measure how far reality fell outside the band, and widen (or shrink) the band
by the (1 - alpha) quantile of those misses, per horizon. The headline number is the empirical coverage
on later, held-out origins.

Two statistical baselines are kept next to the model, always reported: persistence (next = last) and
seasonal naive (next = same week last year, rescaled to the current level).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

QUANTILES = [0.1, 0.5, 0.9]
MODEL_ID = "amazon/chronos-2"


@dataclass(frozen=True)
class RawForecast:
    q10: np.ndarray  # shape (horizon,)
    q50: np.ndarray
    q90: np.ndarray


@lru_cache(maxsize=1)
def _pipeline():
    import torch
    from chronos import Chronos2Pipeline

    device = "mps" if torch.backends.mps.is_available() else "cpu"
    return Chronos2Pipeline.from_pretrained(MODEL_ID, device_map=device)


def chronos_batch(contexts: list[np.ndarray], horizon: int) -> list[RawForecast]:
    """Zero-shot quantile forecasts for many contexts in one batch."""
    pipe = _pipeline()
    inputs = [np.asarray(c, dtype=np.float32)[None, :] for c in contexts]
    quantiles, _mean = pipe.predict_quantiles(inputs, prediction_length=horizon, quantile_levels=QUANTILES)
    out = []
    for q in quantiles:
        a = q[0].float().cpu().numpy()  # (horizon, 3)
        out.append(RawForecast(a[:, 0], a[:, 1], a[:, 2]))
    return out


def persistence(context: np.ndarray, horizon: int) -> np.ndarray:
    return np.repeat(context[-1], horizon)


def seasonal_naive(context: np.ndarray, horizon: int, season: int = 52) -> np.ndarray:
    """Same weeks last year, scaled so last year's level matches this year's latest 4 weeks."""
    if len(context) < season + 4:
        return persistence(context, horizon)
    ref_now = np.nanmean(context[-4:])
    ref_then = np.nanmean(context[-season - 4 : -season])
    scale = ref_now / ref_then if ref_then > 0 else 1.0
    start = len(context) - season
    seg = context[start : start + horizon]
    if len(seg) < horizon:
        seg = np.concatenate([seg, np.repeat(seg[-1], horizon - len(seg))])
    return seg * scale


@dataclass(frozen=True)
class Calibration:
    """Per-horizon additive widening (Rs/qtl, relative to the forecast level) learned by CQR."""

    alpha: float
    q_hat_rel: dict[int, float]  # horizon step -> widening as a fraction of q50
    n_cal: int


def cqr_scores(y: float, q10: float, q90: float, q50: float) -> float:
    """Conformity score relative to the level, so one calibration serves cheap and dear markets alike."""
    return max(q10 - y, y - q90) / max(q50, 1e-9)


def fit_calibration(scores_by_h: dict[int, list[float]], alpha: float) -> Calibration:
    q = {}
    n = 0
    for h, s in scores_by_h.items():
        arr = np.asarray(s)
        n = max(n, len(arr))
        level = min(1.0, np.ceil((len(arr) + 1) * (1 - alpha)) / len(arr))
        q[h] = float(np.quantile(arr, level, method="higher"))
    return Calibration(alpha, q, n)


def apply_calibration(raw: RawForecast, cal: Calibration) -> RawForecast:
    q10, q50, q90 = raw.q10.copy(), raw.q50.copy(), raw.q90.copy()
    for i in range(len(q50)):
        w = cal.q_hat_rel.get(i + 1, max(cal.q_hat_rel.values())) * q50[i]
        q10[i] -= w
        q90[i] += w
    q10 = np.minimum(q10, q50)
    q90 = np.maximum(q90, q50)
    return RawForecast(np.maximum(q10, 0), q50, q90)
