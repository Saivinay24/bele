"""The split plan: sell part now, store the rest, as figures from the existing sell-or-store rule (domain/decision.py,
not edited). A plan: nothing is listed, stored or sold from here.

Two readings of the same rule are returned side by side, so nothing is hidden:
  as_run      recommend() exactly as the sale runs it (constants.ALLOW_SPLIT, today False: on the 2012-2014 calibration
              period every split policy lost money against selling now)
  with_split  recommend(..., allow_split=True): the store fraction the rule gives when a split is allowed. Its store
              fraction is the only input to the quintal figures below; every rupee is store_value() of that rule.

Best price today: the best take-home offer on his own lot when a lot id with a closed round is given (the same
`net_per_qtl` and selling cost the sale ranks on), else today's market price near him from prices.price_today, with
no selling cost on either side (both are market prices).
"""

from __future__ import annotations

from typing import Any

from bele import constants as C
from bele.domain.decision import Action, recommend, store_value

from .prices import price_today

NOT_BUILT = ("One tap split is not built. To act on this plan, list the part to sell now as its own lot and the part "
             "to store as another, and choose to store at that lot's offers (the warehouse and loan step needs his yes "
             "and the Cafe's witness, as for any stored lot).")


def split_plan(ctx, crop: str, quantity_qtl: float, mandi: str, case=None) -> dict[str, Any]:
    out: dict[str, Any] = {"plan": True, "acts": False, "crop": crop, "quantity_qtl": quantity_qtl, "mandi": mandi,
                           "one_tap_split": "not built", "how_to_act": NOT_BUILT}
    p = C.CROPS[crop]
    if case is not None and case.ranking:
        top = case.ranking[0]
        best, sale_cost = float(top["net_per_qtl"]), float(top["price_per_qtl"] - top["net_per_qtl"])
        out["best_now"] = {"per_qtl": round(best, 2), "basis": "the best take-home offer on your lot", "case_id": case.case_id}
    else:
        pr = price_today(ctx.agent.store.engine, ctx.price_book, crop, mandi)
        if pr is None:
            return {**out, "available": False, "why": f"no price for {crop} at {mandi}"}
        best, sale_cost = float(pr["per_qtl"]), 0.0
        out["best_now"] = {"per_qtl": round(best, 2), "basis": "market price near you", "price": pr}
    if not p.storable:
        return {**out, "available": False, "why": "not storable without cold chain: the rule says sell now"}
    fr = ctx.ranges.ranges(crop, mandi) if ctx.ranges is not None else None
    if not fr:
        return {**out, "available": False, "why": f"no forecast for {crop} at {mandi}, so the rule makes no call"}
    rngs, meta = fr
    as_run = recommend(crop, best, rngs, sale_cost_per_qtl=sale_cost)
    with_split = recommend(crop, best, rngs, sale_cost_per_qtl=sale_cost, allow_split=True)
    frac = with_split.store_fraction if with_split.action in (Action.SPLIT, Action.STORE) else 0.0
    store_q = round(quantity_qtl * frac, 1)
    sell_q = round(quantity_qtl - store_q, 1)
    horizon = with_split.horizon_days
    rng = next((r for r in rngs if r.horizon_days == horizon), None)
    sv = store_value(crop, rng, best, sale_cost) if rng is not None else None
    figures: dict[str, Any] = {"sell_now_qtl": sell_q, "store_qtl": store_q, "store_fraction": frac,
                               "sell_now_rupees": round(sell_q * best)}
    if sv is not None and store_q > 0:
        figures.update({
            "store_horizon_days": horizon,
            "store_net_per_qtl": {"low": round(sv.low, 1), "mid": round(sv.mid, 1), "high": round(sv.high, 1)},
            "store_part_rupees_after_costs": {"low": round(sv.low * store_q), "mid": round(sv.mid * store_q),
                                              "high": round(sv.high * store_q)},
            "warehouse_rent_rupees": round(sv.storage_cost * store_q),
            "loan_now_rupees": round(C.WAREHOUSE_LOAN_TO_VALUE * best * store_q),
            "loan_interest_rupees": round(sv.loan_interest * store_q),
            "estimate": True})
    return {**out, "available": True,
            "as_run": {"action": as_run.action.value, "store_fraction": as_run.store_fraction, "reason": as_run.reason,
                       "allow_split": C.ALLOW_SPLIT},
            "with_split": {"action": with_split.action.value, "store_fraction": with_split.store_fraction,
                           "reason": with_split.reason},
            "figures": figures,
            "ranges": [{"horizon_days": r.horizon_days, "low": round(r.low, 1), "mid": round(r.mid, 1),
                        "high": round(r.high, 1), "measured_coverage": r.measured_coverage} for r in rngs],
            "forecast": {"model": meta.get("model"), "as_of": meta.get("as_of")},
            "rule_numbers": {"min_store_gain_per_qtl": C.MIN_STORE_GAIN_PER_QTL, "split_min_fraction": C.SPLIT_MIN_FRACTION,
                             "loan_to_value": C.WAREHOUSE_LOAN_TO_VALUE, "loan_rate_pa": C.WAREHOUSE_LOAN_RATE_PA,
                             "rent_per_qtl_month": p.storage_cost_per_qtl_month, "shrink_per_month": p.shrink_per_month_stored},
            "note": ("A plan from the rule Bele already uses, not a promise. The split reading is shown even though the "
                     "sale does not offer a split today (ALLOW_SPLIT is off), so the farmer sees both.")}
