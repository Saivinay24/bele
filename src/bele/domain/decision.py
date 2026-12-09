"""Sell now, store and borrow, or split: decided on the low end of a calibrated range, never a point guess.

The brief's boundary: "The farmer makes the call on when and where to sell, and every forecast states its
uncertainty." So this returns a recommendation with the numbers behind it; the farmer decides.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from bele import constants as C


class Action(StrEnum):
    SELL_NOW = "sell_now"
    STORE = "store"
    SPLIT = "split"


@dataclass(frozen=True)
class PriceRange:
    """A forecast for one market at one horizon: the 80% range and its middle, Rs per quintal."""

    horizon_days: int
    low: float  # q10 after conformal calibration
    mid: float  # q50
    high: float  # q90 after conformal calibration
    measured_coverage: float | None = None  # empirical coverage of this range on held-out seasons

    def __post_init__(self) -> None:
        if not (self.low <= self.mid <= self.high):
            raise ValueError("range must satisfy low <= mid <= high")


@dataclass(frozen=True)
class StoreValue:
    horizon_days: int
    low: float
    mid: float
    high: float
    storage_cost: float
    shrink_cost_mid: float
    loan_interest: float


@dataclass(frozen=True)
class Recommendation:
    action: Action
    store_fraction: float
    best_now_per_qtl: float
    horizon_days: int | None
    store_value: StoreValue | None
    reason: str


def store_value(crop: str, rng: PriceRange, best_now_per_qtl: float, sale_cost_per_qtl: float = 0.0) -> StoreValue:
    """Net Rs per quintal from storing until the horizon and selling then, at low/mid/high of the range.

    Costs: warehouse rent, weight shrink, interest on the pledge loan (LTV of today's value), and the same
    per-quintal sale costs that today's best offer carries (truck, weighment, waiting for payment). The range is
    a market price; today's best is a take-home. Comparing one to the other without `sale_cost_per_qtl` would
    flatter waiting by the whole cost of selling.
    """
    p = C.CROPS[crop]
    months = rng.horizon_days / 30.0
    shrink = min(1.0, p.shrink_per_month_stored * months)
    storage = p.storage_cost_per_qtl_month * months
    loan = C.WAREHOUSE_LOAN_TO_VALUE * best_now_per_qtl * C.WAREHOUSE_LOAN_RATE_PA * rng.horizon_days / 365.0

    def net(price: float) -> float:
        return price * (1 - shrink) - sale_cost_per_qtl - storage - loan

    return StoreValue(rng.horizon_days, net(rng.low), net(rng.mid), net(rng.high), storage, rng.mid * shrink, loan)


def recommend(
    crop: str,
    best_now_per_qtl: float,
    ranges: list[PriceRange],
    *,
    min_gain: float | None = None,
    allow_split: bool | None = None,
    sale_cost_per_qtl: float = 0.0,
) -> Recommendation:
    """Pick the action. STORE only if even the low end beats selling now by a margin; SELL_NOW if the
    middle does not beat it; SPLIT when the range straddles today's best.

    `sale_cost_per_qtl`: what selling costs per quintal today (headline price minus take-home of today's best
    offer). It is taken off the future range too, so both sides of the comparison are take-home."""
    p = C.CROPS[crop]
    if not p.storable or not ranges:
        why = "not storable without cold chain, sell fast" if not p.storable else "no forecast available"
        return Recommendation(Action.SELL_NOW, 0.0, best_now_per_qtl, None, None, why)

    gain = C.MIN_STORE_GAIN_PER_QTL if min_gain is None else min_gain
    split_ok = C.ALLOW_SPLIT if allow_split is None else allow_split
    values = [store_value(crop, r, best_now_per_qtl, sale_cost_per_qtl) for r in ranges]
    safe = [v for v in values if v.low - best_now_per_qtl >= gain]
    if safe:
        v = max(safe, key=lambda v: v.low)
        return Recommendation(
            Action.STORE, 1.0, best_now_per_qtl, v.horizon_days, v,
            f"even the low end after {v.horizon_days} days, after storage, loan interest and the same selling costs, "
            f"beats today's best take-home by Rs {v.low - best_now_per_qtl:.0f}/qtl",
        )
    hopeful = [v for v in values if split_ok and v.mid - best_now_per_qtl >= gain]
    if hopeful:
        v = max(hopeful, key=lambda v: v.mid)
        width = max(v.high - v.low, 1e-9)
        above = max(0.0, min(1.0, (v.high - best_now_per_qtl) / width))
        frac = min(1.0 - C.SPLIT_MIN_FRACTION, max(C.SPLIT_MIN_FRACTION, round(above * 0.5 * 4) / 4))
        return Recommendation(
            Action.SPLIT, frac, best_now_per_qtl, v.horizon_days, v,
            f"waiting {v.horizon_days} days likely pays but the low end does not; store {frac:.0%}, sell the rest now",
        )
    v = max(values, key=lambda v: v.mid)
    if v.mid - best_now_per_qtl >= gain:
        why = (f"waiting {v.horizon_days} days might pay (likely +Rs {v.mid - best_now_per_qtl:.0f}/qtl after costs) "
               + (f"but the low end is Rs {best_now_per_qtl - v.low:.0f}/qtl below today's best"
                  if v.low < best_now_per_qtl else f"and even the low end is Rs {v.low - best_now_per_qtl:.0f}/qtl above today's best, but that is under "
                       f"the Rs {gain:.0f}/qtl margin Bele needs before advising a wait")
               + "; sell now")
    else:
        why = "after storage rent, shrinkage and loan interest, waiting does not beat today's best"
    return Recommendation(Action.SELL_NOW, 0.0, best_now_per_qtl, v.horizon_days, v, why)
