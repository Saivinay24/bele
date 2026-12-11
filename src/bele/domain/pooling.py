"""Shared trucks: neighbours' lots going to the same buyer point ride together, cost split by weight."""

from __future__ import annotations

from dataclasses import dataclass

from bele import constants as C
from bele.domain.ranking import transport_per_qtl, trip_cost


@dataclass(frozen=True)
class LotLeg:
    case_id: str
    village_cluster: str  # pickup cluster (villages within a few km)
    destination_id: str
    quantity_qtl: float
    distance_km: float


@dataclass(frozen=True)
class Truck:
    truck_no: int
    destination_id: str
    legs: tuple[LotLeg, ...]
    cost: float

    @property
    def load_qtl(self) -> float:
        return sum(leg.quantity_qtl for leg in self.legs)

    def share(self, case_id: str) -> float:
        """This case's share of the trip cost, by weight."""
        q = sum(leg.quantity_qtl for leg in self.legs if leg.case_id == case_id)
        return self.cost * q / self.load_qtl


def pool(legs: list[LotLeg]) -> list[Truck]:
    """First-fit-decreasing bin packing per (cluster, destination). A lot larger than a truck is split
    across trucks. Deterministic for the same input."""
    groups: dict[tuple[str, str], list[LotLeg]] = {}
    for leg in legs:
        if leg.quantity_qtl <= 0:
            raise ValueError("quantity must be positive")
        groups.setdefault((leg.village_cluster, leg.destination_id), []).append(leg)
    trucks: list[Truck] = []
    n = 0
    for (_cluster, dest), group in sorted(groups.items()):
        bins: list[list[LotLeg]] = []
        loads: list[float] = []
        for leg in sorted(group, key=lambda g: (-g.quantity_qtl, g.case_id)):
            remaining = leg.quantity_qtl
            while remaining > 1e-9:
                idx = next((i for i, l in enumerate(loads) if l + 1e-9 < C.TRUCK_CAPACITY_QTL), None)
                if idx is None:
                    bins.append([])
                    loads.append(0.0)
                    idx = len(bins) - 1
                take = min(remaining, C.TRUCK_CAPACITY_QTL - loads[idx])
                bins[idx].append(LotLeg(leg.case_id, leg.village_cluster, dest, take, leg.distance_km))
                loads[idx] += take
                remaining -= take
        for b in bins:
            n += 1
            dist = max(leg.distance_km for leg in b)
            trucks.append(Truck(n, dest, tuple(b), trip_cost(dist)))
    return trucks


def solo_cost(leg: LotLeg) -> float:
    trips = max(1, -(-leg.quantity_qtl // C.TRUCK_CAPACITY_QTL))
    return trips * trip_cost(leg.distance_km)


def shared_truck_saving_per_qtl(distance_km: float, quantity_qtl: float, load_qtl: float) -> float:
    """Rs per quintal a lot saves on the truck when it rides with a village load of `load_qtl` to the same buyer,
    against hiring the truck alone. Never negative: a load no bigger than the lot saves nothing."""
    if load_qtl <= quantity_qtl:
        return 0.0
    return max(0.0, transport_per_qtl(distance_km, quantity_qtl) - transport_per_qtl(distance_km, quantity_qtl, load_qtl))
