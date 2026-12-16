"""The buyer agent's arithmetic: which lots match a need, in what order, and the bid it proposes. Pure functions.

Code decides every figure here. The language model, when there is one, only words the sentence that explains a
proposal, and that sentence is checked: a figure in it that code did not compute throws it away (levels/buyers/
__init__.py word_proposal).

The agent never bids. A proposal is a suggestion with the exact body the ordinary bid route takes; he places it with
one tap (POST /api/buyer/agent/place recomputes it by code at that moment and calls the ordinary bid route).
"""

from __future__ import annotations

import math
from datetime import date, timedelta

from bele import constants as C
from bele.agent.case import CaseView, State
from bele.api.market import harvest_date
from bele.domain.ranking import transport_per_qtl
from bele.geo import MANDIS, farm_to_mandi_km, road_km
from bele.levels.buyers import params as P


def matches(need: dict, v: CaseView, buyer_mandi: str) -> bool:
    if v.lot.crop != need["crop"]:
        return False
    if v.lot.home_mandi in MANDIS and buyer_mandi in MANDIS and road_km(buyer_mandi, v.lot.home_mandi) > C.INVITE_RADIUS_KM:
        return False
    hd = harvest_date(v)
    if hd is None:
        return True
    wk = date.fromisoformat(need["week_start"])
    d = date.fromisoformat(hd)
    return wk - timedelta(days=P.NEED_HARVEST_WINDOW_DAYS) <= d <= wk + timedelta(days=6 + P.NEED_HARVEST_WINDOW_DAYS)


def rank_key(need: dict, row: dict) -> tuple:
    """params.RANK_RULE, in code."""
    wk = date.fromisoformat(need["week_start"])
    hd = row["harvest_date"]
    days = abs((date.fromisoformat(hd) - wk).days) if hd else math.inf
    return (row["state"] != "open_for_bids", days, row["distance_km"], -row["quantity_qtl"], row["lot_id"])


def propose(*, crop_ref: float | None, lot: CaseView, buyer_mandi: str, need_qty: float,
            max_landed_paise: int | None) -> dict:
    """The bid the agent would put to him, or {"none": reason}. Own vehicle basis (params.PROPOSAL_RULE)."""
    if max_landed_paise is None:
        return {"none": "no_ceiling_set"}
    if lot.state is not State.BIDDING:
        return {"none": "round_not_open"}
    if crop_ref is None:
        return {"none": "no_market_price_at_your_mandi"}
    qty = float(min(lot.lot.quantity_qtl, need_qty))
    km = round(farm_to_mandi_km(lot.lot.home_mandi, buyer_mandi), 1)
    freight = round(transport_per_qtl(km, qty), 2)
    ceiling = max_landed_paise / 100 - freight
    market_net = crop_ref - freight
    step = P.PROPOSAL_STEP_RUPEES
    price = math.floor(min(ceiling, market_net) / step) * step
    lo, hi = C.BID_PRICE_BAND
    if price < lo * crop_ref:
        return {"none": "ceiling_below_the_price_band"}
    price = min(price, math.floor(hi * crop_ref / step) * step)
    return {"price_per_qtl": float(price), "quantity_qtl": qty, "mandi": buyer_mandi, "pickup_by_buyer": True,
            "payment_delay_days": 0, "distance_km": km, "freight_per_qtl": freight,
            "landed_per_qtl": round(price + freight, 2), "capped_by": "your_ceiling" if ceiling < market_net else "market",
            "computed_by": "code", "rule": P.PROPOSAL_RULE}


def bid_body(p: dict) -> dict:
    """Exactly what POST /api/buyer/lots/{lot_id}/bids takes."""
    return {"mandi": p["mandi"], "price_per_qtl": p["price_per_qtl"], "quantity_qtl": p["quantity_qtl"],
            "payment_delay_days": p["payment_delay_days"], "pickup_by_buyer": p["pickup_by_buyer"]}
