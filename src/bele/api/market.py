"""The buyer's market screens: lots near him, and where he could sell a lot. Read-only: nothing here writes anything.

Who: a buyer the Cafe registered (any other key, or a buyer key for someone not registered, is refused).

Shared and unsold, precisely (the only lots either screen shows):
  shared   the case file holds `approval_used` for gate `share_lot` (the farmer's yes to showing his lot to buyers was
           taken) AND at least one `bids_invited` (the lot actually went out to buyers). A lot in draft, waiting on
           the lender question or a dues dispute has not gone out and never shows.
  unsold   the state is one of records.OPEN_FOR_SUPPLY (bidding, match window, awaiting the farmer, stored) and there
           is no sale he has confirmed (`chosen` is empty, or the lot is in storage). From his confirm onward the lot
           leaves both screens; if the sale is cancelled and he is back at the offers, it shows again.
  state    `open_for_bids` while the sealed round is open (he can bid); `coming_up` otherwise (the round closed and
           the farmer is deciding, or the crop is in storage).

What a buyer sees of a lot: the public lot id, crop, quintals, acres, harvest date, "near <mandi>", the distance and
an estimated freight to him, whether he buys that crop, and whether he has a live bid on it. Never the village, the
farmer's name or phone, dues, the lender, the trader's quote, anyone else's bid, or the case id (D1). The village is
told only to the buyer the farmer chose, on his won lots, from the confirm onward (api/transport.py).

Where to sell: real Agmarknet modal prices from the committed snapshot (bele/market.py), a distance to each yard and
the freight from the same truck cost model. Every row is an estimate and says so. A crop with no snapshot gets no
markets and a note: an illustrative price is never shown as a market price.

Which truck leg is his depends on the kind of bid (place_bid's `pickup_by_buyer`), so the estimate has two bases:
  farm_gate_own_vehicle   "I send my own vehicle": his price is at the farm gate and he hauls from the farm, so the
                          freight to each yard is the truck model for farm -> yard (the flat farm leg + road km).
                          Also the basis when neither truck parameter is sent (the response as it was).
  delivered_at_<mandi>    "Bele arranges the truck": his price is for the crop delivered at his delivery mandi and the
                          hire from the farm is paid out of the sale, not by him. Freight is 0 at that mandi and, for
                          any other yard, the truck model for the road distance from that mandi to the yard (no farm
                          leg); `distance_km` is that distance.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request

from bele.agent.case import CaseView, State
from bele.domain.records import OPEN_FOR_SUPPLY
from bele.domain.ranking import transport_per_qtl
from bele.geo import MANDIS, farm_to_mandi_km
from bele.market import FREIGHT_NOTE, farm_to_market_km, load_snapshot, mandi_to_market_km


def is_shared(v: CaseView) -> bool:
    took_yes = any(e.type == "approval_used" and e.data.get("gate") == "share_lot" for e in v.events)
    return took_yes and any(e.type == "bids_invited" for e in v.events)


def is_unsold(v: CaseView) -> bool:
    return v.state in OPEN_FOR_SUPPLY and (v.state is State.STORED or not v.chosen)


def harvest_date(v: CaseView) -> str | None:
    """The lot's ready date when it is an ISO date; free words ("after Ugadi") are not a date and give null."""
    try:
        return date.fromisoformat(v.lot.ready_date).isoformat() if v.lot.ready_date else None
    except ValueError:
        return None


def freight(distance_km: float, quantity_qtl: float) -> float:
    """Rupees per quintal from the ranking's truck model, for the distance as shown (rounded to 0.1 km)."""
    return round(transport_per_qtl(distance_km, quantity_qtl), 2)


def mount_market(app: FastAPI, ns: Any) -> None:
    agent, keys = ns.agent, ns.keys

    def visible() -> dict[str, CaseView]:
        """Public lot id -> case, for every shared and unsold lot."""
        out = {}
        for cid, _f, _at in agent.store.list_cases():
            v = agent.view(cid)
            if v.lot and is_shared(v) and is_unsold(v):
                out[keys.public_lot_id(cid)] = v
        return out

    def snapshot_line(crop: str = "maize") -> str:
        snap = load_snapshot(crop)
        where = (f"where-to-sell prices: {snap['source']}, week of {snap['week_of']}" if snap
                 else "no market price data")
        return ("distance is the farm leg plus an estimated road distance from your mandi; freight is an estimate "
                f"from Bele's truck cost model (truck hire only); {where}")

    @app.get("/api/buyer/nearby")
    def nearby(request: Request):
        bid_owner, b = ns.registered_buyer(request)
        crops = ns.buyer_crops(b["kind"], b["crops"])
        lots = []
        for pid, v in visible().items():
            km = round(farm_to_mandi_km(v.lot.home_mandi, b["mandi"]), 1)
            open_now = v.state is State.BIDDING
            lots.append({"lot_id": pid, "crop": v.lot.crop, "quantity_qtl": v.lot.quantity_qtl, "acres": v.lot.acres,
                         "harvest_date": harvest_date(v), "area": f"near {v.lot.home_mandi}", "distance_km": km,
                         "state": "open_for_bids" if open_now else "coming_up",
                         "bids_close_at": v.bid_round_closes_at.isoformat() if open_now and v.bid_round_closes_at else None,
                         "you_buy_this_crop": v.lot.crop in crops,
                         "your_bid": any(x.get("buyer_id") == bid_owner for x in v.bids),
                         "freight_per_qtl_to_you": freight(km, v.lot.quantity_qtl)})
        lots.sort(key=lambda r: (r["distance_km"], r["harvest_date"] is None, r["harvest_date"] or "", r["lot_id"]))
        # today by the server's clock (the stage demo advances it): the screen counts "in N days" from this, never
        # from the browser's own clock
        return {"of": b["mandi"], "today": ns.clock.now().date().isoformat(), "snapshot_note": snapshot_line(),
                "lots": lots}

    @app.get("/api/buyer/where-to-sell")
    def where_to_sell(request: Request, lot_id: str = Query(min_length=1, max_length=20),
                      price_per_qtl: float | None = Query(default=None, gt=0, lt=100000),
                      pickup_by_buyer: bool | None = Query(default=None),
                      delivery_mandi: str | None = Query(default=None, max_length=40)):
        _bid_owner, b = ns.registered_buyer(request)
        if delivery_mandi is not None and delivery_mandi not in MANDIS:
            raise HTTPException(422, {"code": "INVALID_INPUT",
                                      "message": f"delivery_mandi: one of {', '.join(MANDIS)}"})
        v = visible().get(lot_id)
        if v is None:
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "no lot near you with this id"})
        lot = v.lot
        # which leg of the truck is his: see the module docstring. No truck parameter: the farm-gate basis, as before
        delivered = pickup_by_buyer is False
        at = (delivery_mandi or (b["mandi"] if b["mandi"] in MANDIS else lot.home_mandi)) if delivered else None
        if delivered:
            basis = f"delivered_at_{at}"
            basis_note = (f"Bele arranges the truck: your price is for the crop delivered at {at}, and the truck from "
                          f"the farm to {at} is paid out of the sale, not by you. Freight is nothing at {at}; for "
                          f"another market it is a truck from {at} onward.")
        else:
            basis = "farm_gate_own_vehicle"
            basis_note = ("Your own vehicle: you collect at the farm, so freight to each market is a truck from the "
                          "farm to that market.")
        snap = load_snapshot(lot.crop)
        rows = []
        if snap:
            for m in snap["markets"]:
                if delivered:
                    km = round(mandi_to_market_km(at, m["market"]), 1)
                    fr = 0.0 if m["market"] == at else freight(km, lot.quantity_qtl)
                else:
                    km = round(farm_to_market_km(lot.home_mandi, m["market"]), 1)
                    fr = freight(km, lot.quantity_qtl)
                net = round(m["modal_price_per_qtl"] - fr, 2)
                margin = round(net - price_per_qtl, 2) if price_per_qtl is not None else None
                rows.append({"market": m["market"], "big": m["big"], "distance_km": km,
                             "modal_price_per_qtl": m["modal_price_per_qtl"], "price_week_of": m["price_week_of"],
                             "freight_per_qtl": fr, "net_at_market_per_qtl": net, "est_margin_per_qtl": margin,
                             "est_margin_lot": round(margin * lot.quantity_qtl) if margin is not None else None,
                             "estimate": True})
            rows.sort(key=lambda r: (-r["net_at_market_per_qtl"], r["distance_km"], r["market"]))
            snapshot = {"week_of": snap["week_of"], "source": snap["source"], "real": True,
                        "note": (f"Real {snap['source']} for {lot.crop}, the latest week in the data (week of "
                                 f"{snap['week_of']}); each market's own week is on its row. Not today's price. Net "
                                 "and margin are estimates: before Bele's buyer fee, loading and any yard charges; "
                                 "a yard's commission is paid by the yard's buyer, not by the seller. Bele suggests; "
                                 "you decide.")}
        else:
            snapshot = {"week_of": None, "source": None, "real": False,
                        "note": f"No market price data for {lot.crop} in Bele yet, so no markets are shown."}
        return {"lot": {"crop": lot.crop, "quantity_qtl": lot.quantity_qtl, "area": f"near {lot.home_mandi}"},
                "your_price_per_qtl": price_per_qtl, "basis": basis, "basis_note": basis_note,
                "delivery_mandi": at, "snapshot": snapshot, "freight_note": FREIGHT_NOTE, "markets": rows}
