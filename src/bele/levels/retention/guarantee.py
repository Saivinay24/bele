"""The floor guarantee (final spec F7): a calculator and a plan. No money moves, nothing is promised beyond "plan",
and Bele never buys the crop: it would be carried out as a warehouse receipt plus a loan against it.

Rules, all in code, each refusal with its own code (tests/test_retention.py has one test per refusal):
  NOT_STORABLE           the crop is not storable (constants.CROPS[crop].storable)
  NO_SALE_ON_APP         he has never closed a sale on Bele
  LAST_SALE_NOT_CLOSED   his most recent finished lot on Bele did not end in a paid-out sale (it was stopped)
  NO_PRICE_HISTORY       no 30-day average modal price for the crop at his mandi (fewer than
                         GUARANTEE_MIN_DAYS_WITH_PRICE market days with a price in the window, or no data)
"Last sale": among his lots that are finished (paid or stopped; a lot in storage is not finished), the newest by its
last event. His mandi is that lot's home mandi.

Figures: floor = GUARANTEE_FLOOR_SHARE x the 30-day average modal price (prices.thirty_day_average); covered quintals
= min(asked, GUARANTEE_CAP_QTL) (the cap is assumed); loan = constants.WAREHOUSE_LOAN_TO_VALUE x covered x floor.
"""

from __future__ import annotations

from typing import Any

from bele import constants as C
from bele.agent.case import CaseView, State

from . import params as P
from .prices import thirty_day_average

LABEL = ("plan: a calculator, not a promise. No money moves, nothing is booked, and Bele never buys the crop. It would "
         "be carried out as a warehouse receipt plus a loan against it.")


def last_finished(views: list[CaseView]) -> CaseView | None:
    done = [v for v in views if v.lot and v.state in (State.PAID, State.STOPPED)]
    return max(done, key=lambda v: (v.events[-1].at, v.case_id)) if done else None


def closed_sale(v: CaseView) -> bool:
    return v.state is State.PAID and bool((v.settlement or {}).get("paid_out"))


def quote(ctx, views: list[CaseView], crop: str, quantity_qtl: float) -> dict[str, Any]:
    p = C.CROPS[crop]
    refusals: list[dict[str, str]] = []
    if not p.storable:
        refusals.append({"code": "NOT_STORABLE", "message": f"{crop} is not storable without cold chain; the floor "
                                                            "guarantee is for storable crops only"})
    last = last_finished(views)
    if last is None:
        refusals.append({"code": "NO_SALE_ON_APP", "message": "the floor guarantee is for farmers who have closed a "
                                                              "sale on Bele; none is on record"})
    elif not closed_sale(last):
        refusals.append({"code": "LAST_SALE_NOT_CLOSED", "message": "your last lot on Bele did not end in a paid-out "
                                                                    "sale, so the floor guarantee is not open"})
    mandi = last.lot.home_mandi if last is not None else None
    avg = None
    if mandi is not None and p.storable:
        avg = thirty_day_average(ctx.agent.store.engine, ctx.data, crop, mandi, P.GUARANTEE_WINDOW_DAYS,
                                 P.GUARANTEE_MIN_DAYS_WITH_PRICE)
        if avg is None:
            refusals.append({"code": "NO_PRICE_HISTORY", "message": f"no 30-day average modal price for {crop} at "
                                                                    f"{mandi}, so no floor can be computed"})
    rule = {"floor_share": P.GUARANTEE_FLOOR_SHARE, "window_days": P.GUARANTEE_WINDOW_DAYS,
            "cap_qtl": P.GUARANTEE_CAP_QTL, "cap_assumed": True,
            "loan_to_value": C.WAREHOUSE_LOAN_TO_VALUE, "loan_rate_pa": C.WAREHOUSE_LOAN_RATE_PA,
            "storable_only": True, "needs_last_sale_closed_on_bele": True, "bele_buys": False}
    out: dict[str, Any] = {"plan": True, "no_money_moves": True, "label": LABEL, "crop": crop,
                           "quantity_qtl": quantity_qtl, "mandi": mandi, "eligible": not refusals,
                           "refusals": refusals, "rule": rule, "price": avg, "quote": None}
    if refusals:
        return out
    floor = round(P.GUARANTEE_FLOOR_SHARE * avg["average_per_qtl"], 2)
    covered = round(min(quantity_qtl, P.GUARANTEE_CAP_QTL), 2)
    value = round(floor * covered)
    loan = round(C.WAREHOUSE_LOAN_TO_VALUE * value)
    out["quote"] = {
        "floor_per_qtl": floor, "covered_qtl": covered, "capped": covered < quantity_qtl,
        "floor_value_rupees": value,
        "carried_out_as": {
            "warehouse_receipt": f"{covered} qtl of {crop} stored in a registered warehouse against an electronic "
                                 "warehouse receipt (the warehouse and the bank are simulated in this prototype)",
            "loan_rupees": loan, "loan_to_value": C.WAREHOUSE_LOAN_TO_VALUE,
            "loan_interest_per_month_rupees": round(loan * C.WAREHOUSE_LOAN_RATE_PA / 12),
            "warehouse_rent_per_month_rupees": round(p.storage_cost_per_qtl_month * covered)},
        "gap_rule": ("if the crop is later sold below the floor, the gap (floor minus the sale price) times the covered "
                     "quintals is what the guarantee would make up"),
        "who_funds_the_gap": "not decided: a plan for a pilot with a funder; Bele does not hold or pay it",
        "estimate": True}
    return out
