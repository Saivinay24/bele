"""Take-home ranking: what the farmer actually keeps per quintal from each bid.

Pure functions, no I/O. A bid's headline price is not what the farmer gets: transport, commission,
weighment, the cost of waiting for payment and spoilage (on the road, and on the farm while the
buyer's money is awaited) all come out of it. Ranking by
headline price is how farmers get fooled by a far-away "better" rate.
"""

from __future__ import annotations

from dataclasses import dataclass

from bele import constants as C


@dataclass(frozen=True)
class Bid:
    bid_id: str
    buyer_id: str
    buyer_kind: str  # "trader" | "fpo" | "processor" | "bulk" | "mandi"
    price_per_qtl: float  # Rs per quintal quoted by the buyer
    quantity_qtl: float  # how much of the lot the bid covers
    distance_km: float  # farm to buyer's delivery point
    payment_delay_days: float  # days until the buyer's money is in settlement; the truck waits for it
    pickup_by_buyer: bool = False  # buyer sends own truck: no transport cost to farmer
    commission_pct: float = C.COMMISSION_PCT_FARMER


@dataclass(frozen=True)
class TakeHome:
    bid: Bid
    transport_per_qtl: float
    commission_per_qtl: float
    weighment_per_qtl: float
    waiting_cost_per_qtl: float
    spoilage_per_qtl: float
    net_per_qtl: float
    spoilage_waiting_per_qtl: float = 0.0

    @property
    def deductions(self) -> dict[str, float]:
        return {
            "transport": round(self.transport_per_qtl, 2),
            "commission": round(self.commission_per_qtl, 2),
            "weighment": round(self.weighment_per_qtl, 2),
            "waiting_for_payment": round(self.waiting_cost_per_qtl, 2),
            "spoilage_on_road": round(self.spoilage_per_qtl, 2),
            "spoilage_while_waiting": round(self.spoilage_waiting_per_qtl, 2),
        }


def trip_cost(distance_km: float) -> float:
    """Cost of one truck trip, farm to delivery point, loaded one way."""
    return max(C.TRUCK_MIN_FARE, distance_km * C.TRUCK_COST_PER_KM)


def transport_per_qtl(distance_km: float, quantity_qtl: float, shared_load_qtl: float | None = None) -> float:
    """Transport per quintal. If neighbours share the truck, the trip is split by weight."""
    if quantity_qtl <= 0:
        raise ValueError("quantity must be positive")
    load = shared_load_qtl if shared_load_qtl is not None else quantity_qtl
    load = max(load, quantity_qtl)
    trips = max(1, -(-load // C.TRUCK_CAPACITY_QTL))  # ceil
    return trips * trip_cost(distance_km) / load


def take_home(bid: Bid, crop: str, quantity_qtl: float, shared_load_qtl: float | None = None) -> TakeHome:
    """Net Rs per quintal the farmer keeps if he accepts this bid."""
    profile = C.CROPS[crop]
    qty = min(quantity_qtl, bid.quantity_qtl)
    price = bid.price_per_qtl
    transport = 0.0 if bid.pickup_by_buyer else transport_per_qtl(bid.distance_km, qty, shared_load_qtl)
    commission = bid.commission_pct * price
    weighment = C.WEIGHMENT_LOSS_PCT * price
    waiting = price * C.INFORMAL_RATE_PA * bid.payment_delay_days / 365.0
    transit_days = bid.distance_km / C.KM_PER_TRANSIT_DAY
    spoilage = profile.spoilage_per_day_ambient * transit_days * price
    # the crop stays on the farm until the buyer's money is in, so a slow payer also costs spoilage at home
    spoil_wait = profile.spoilage_per_day_ambient * bid.payment_delay_days * price
    net = price - transport - commission - weighment - waiting - spoilage - spoil_wait
    return TakeHome(bid, transport, commission, weighment, waiting, spoilage, net, spoil_wait)


def rank_bids(bids: list[Bid], crop: str, quantity_qtl: float) -> list[TakeHome]:
    """Bids ordered by take-home, best first. Ties broken by faster payment, then bid id (stable)."""
    rows = [take_home(b, crop, quantity_qtl) for b in bids if b.quantity_qtl > 0 and b.price_per_qtl > 0]
    return sorted(rows, key=lambda r: (-round(r.net_per_qtl, 6), r.bid.payment_delay_days, r.bid.bid_id))
