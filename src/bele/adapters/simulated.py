"""Simulated external systems, as the brief allows ("sandboxed or simulated integrations are allowed as long
as they are disclosed"). Every response carries `simulated: True` and the UI shows a "Simulated" badge.

Each adapter is deterministic for a given (seed, case, call), and can be told to fail through a FailurePlan,
which is how the harness proves the agent recovers (L4). Swapping one for a real integration (e-NAM, a
transporter app, an eNWR repository, a bank API) means implementing the same methods in a new file.
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass, field

from bele import constants as C
from bele.geo import MANDIS, road_km


@dataclass
class FailurePlan:
    """Probability of each failure, or forced failures by call key for scripted demos."""

    buyer_backout: float = 0.0
    truck_cancel: float = 0.0
    loan_reject: float = 0.0
    payment_late: float = 0.0
    # one-shot forced failures: "truck_cancel" fires on the next case that reaches that step,
    # "truck_cancel@L1234ABCD" only on that case (so a demo operator hits the lot he meant)
    forced: set[str] = field(default_factory=set)

    def hit(self, kind: str, rng: random.Random, case_id: str | None = None) -> bool:
        for key in (f"{kind}@{case_id}", kind):
            if key in self.forced:
                self.forced.discard(key)
                return True
        return rng.random() < getattr(self, kind)


def _rng(*parts: object) -> random.Random:
    h = hashlib.sha256("|".join(map(str, parts)).encode()).digest()
    return random.Random(int.from_bytes(h[:8], "big"))


@dataclass(frozen=True)
class Buyer:
    buyer_id: str
    name: str
    kind: str  # trader | fpo | processor | bulk
    mandi: str  # where the buyer takes delivery
    payment_delay_days: int
    pickup: bool  # sends own truck
    appetite_qtl: float
    premium_sd: float  # how much this buyer's bids vary around the market
    crops: tuple[str, ...] = ("maize",)  # what this buyer actually buys


BUYERS: list[Buyer] = [
    Buyer("B01", "Sri Basaveshwara Traders", "trader", "Davangere", 2, False, 300, 0.03, ("maize", "onion", "potato", "ragi", "tur", "tomato")),
    Buyer("B02", "Harihara Feed Mills", "processor", "Harihara", 7, True, 500, 0.02),
    Buyer("B03", "Tungabhadra Raitha FPO", "fpo", "Honnali", 3, False, 200, 0.025, ("maize", "onion", "potato", "ragi", "tur", "tomato")),
    Buyer("B04", "Shivamogga Poultry Feeds", "processor", "Shimoga", 10, True, 400, 0.03),
    Buyer("B05", "Malnad Agro Bulk", "bulk", "Shikaripura", 5, False, 800, 0.035, ("maize", "ragi", "tur", "onion", "potato")),
    Buyer("B06", "Vijayanagara Grains", "trader", "H.B. Halli", 1, False, 150, 0.04, ("maize", "ragi", "tur")),
    Buyer("B07", "Harappanahalli Starch Works", "processor", "Harappana Halli", 6, True, 600, 0.025),
    Buyer("B08", "Davangere Maize Merchants", "trader", "Davangere", 0, False, 250, 0.03),
    Buyer("B09", "KMF Cattle Feed Plant (Shikaripura)", "processor", "Shikaripura", 14, True, 1000, 0.02),
    Buyer("B10", "Honnali Commission Mandi", "trader", "Honnali", 1, False, 200, 0.04, ("maize", "onion", "potato", "ragi", "tur", "tomato")),
    # vegetable buyers: they never bid on grain, so the maize market (and its evidence) is unchanged
    Buyer("B11", "Davangere Vegetable Commission Mandi", "trader", "Davangere", 1, False, 300, 0.05, ("onion", "tomato", "potato")),
    Buyer("B12", "Harihara Onion and Potato Traders", "trader", "Harihara", 2, False, 250, 0.04, ("onion", "potato")),
    Buyer("B13", "Shivamogga Fresh Tomato Aggregators", "fpo", "Shimoga", 0, True, 150, 0.06, ("tomato",)),
]

TRADERS = {
    "T01": {"name": "Manjunath (commission agent)", "mandi": "Davangere", "match_tendency": 0.5},
}


class BuyerNetwork:
    """Invites nearby buyers and collects sealed bids. Buyers see crop, quantity, grade and area only."""

    def __init__(self, seed: int, failures: FailurePlan, price_book) -> None:
        self.seed, self.failures, self.prices = seed, failures, price_book

    def invite(self, case_id: str, round_no: int, crop: str, qty: float, home_mandi: str, radius_km: float) -> dict:
        near = [b for b in BUYERS if crop in b.crops and road_km(home_mandi, b.mandi) <= radius_km
                and b.appetite_qtl >= qty * 0.5]
        bids = []
        for b in near:
            r = _rng(self.seed, case_id, round_no, b.buyer_id)
            if r.random() < 0.25:  # some buyers do not bid this round
                continue
            ref = self.prices.reference(crop, b.mandi)
            if ref is None:
                continue
            # pickup buyers price their truck in; slow payers pay a little more to win
            adj = (-0.02 if b.pickup else 0.0) + 0.002 * b.payment_delay_days
            price = round(ref * (1 + adj + r.gauss(0, b.premium_sd)) / 5) * 5
            bids.append({
                "bid_id": f"{case_id}-r{round_no}-{b.buyer_id}", "buyer_id": b.buyer_id, "buyer_name": b.name,
                "buyer_kind": b.kind, "mandi": b.mandi, "price_per_qtl": float(price),
                "quantity_qtl": float(min(qty, b.appetite_qtl)),
                "distance_km": None,  # filled by the agent from the farmer's location, never sent to buyers
                "payment_delay_days": b.payment_delay_days, "pickup_by_buyer": b.pickup, "firm": True,
            })
        return {"simulated": True, "invited": [b.buyer_id for b in near], "bids": bids,
                "reference_source": self.prices.source(crop)}

    def confirm(self, case_id: str, bid_id: str, attempt: int) -> dict:
        """The winning buyer confirms the purchase, or backs out (an injected failure)."""
        r = _rng(self.seed, case_id, "confirm", bid_id, attempt)
        if self.failures.hit("buyer_backout", r, case_id):
            return {"simulated": True, "confirmed": False, "reason": "buyer backed out after winning"}
        return {"simulated": True, "confirmed": True}

    def pay(self, case_id: str, bid_id: str, amount_paise: int, attempt: int) -> dict:
        r = _rng(self.seed, case_id, "pay", bid_id, attempt)
        if self.failures.hit("payment_late", r, case_id):
            return {"simulated": True, "paid": False, "reason": "payment not received yet"}
        return {"simulated": True, "paid": True, "amount_paise": amount_paise, "utr": f"SIMUTR{r.randrange(10**9):09d}"}


class TraderDesk:
    """The commission agent who advanced inputs. Gets a last look at the best bid."""

    def __init__(self, seed: int) -> None:
        self.seed = seed

    def last_look(self, case_id: str, trader_id: str, best_price: float, his_quote: float) -> dict:
        t = TRADERS.get(trader_id, {"match_tendency": 0.5})
        r = _rng(self.seed, case_id, "match", trader_id)
        gap = (best_price - his_quote) / max(his_quote, 1)
        p = t["match_tendency"] * (1.0 if gap < 0.05 else 0.6)  # a big gap makes him less willing to match
        matched = r.random() < p
        return {"simulated": True, "matched": matched, "price_per_qtl": best_price if matched else None}


class Transport:
    def __init__(self, seed: int, failures: FailurePlan) -> None:
        self.seed, self.failures = seed, failures

    def book(self, case_id: str, destination: str, load_qtl: float, attempt: int) -> dict:
        r = _rng(self.seed, case_id, "truck", attempt)
        return {"simulated": True, "booking_id": f"TRK{r.randrange(10**6):06d}", "destination": destination,
                "load_qtl": load_qtl, "vehicle": "7 t LCV", "driver": "Ramesh", "attempt": attempt}

    def status(self, case_id: str, booking_id: str) -> dict:
        r = _rng(self.seed, case_id, "truck-status", booking_id)
        if self.failures.hit("truck_cancel", r, case_id):
            return {"simulated": True, "ok": False, "reason": "truck cancelled by transporter"}
        return {"simulated": True, "ok": True, "picked_up": True}


class Warehouse:
    def __init__(self, seed: int) -> None:
        self.seed = seed

    def book(self, case_id: str, crop: str, qty: float, mandi: str) -> dict:
        r = _rng(self.seed, case_id, "wh")
        return {"simulated": True, "warehouse": f"KSWC {mandi} (WDRA registered)", "slot": f"G{r.randrange(1, 40)}",
                "ewr_no": f"EWR-KA-{r.randrange(10**8):08d}", "repository": "simulated eNWR repository"}


class Lender:
    def __init__(self, seed: int, failures: FailurePlan) -> None:
        self.seed, self.failures = seed, failures

    def pledge_loan(self, case_id: str, ewr_no: str, amount_paise: int) -> dict:
        r = _rng(self.seed, case_id, "loan")
        if self.failures.hit("loan_reject", r, case_id):
            return {"simulated": True, "approved": False, "reason": "lender declined the pledge"}
        return {"simulated": True, "approved": True, "amount_paise": amount_paise, "rate_pa": C.WAREHOUSE_LOAN_RATE_PA,
                "lender": "Vasavi Co-op Bank (simulated)", "loan_no": f"PLG{r.randrange(10**7):07d}"}


class PriceBook:
    """Reference prices the simulated buyers anchor on. Real Agmarknet modal prices where we have data,
    otherwise clearly labelled illustrative values."""

    def __init__(self, table: dict[str, dict[str, float]], sources: dict[str, str]) -> None:
        self.table, self.sources = table, sources

    def reference(self, crop: str, mandi: str) -> float | None:
        return self.table.get(crop, {}).get(mandi)

    def source(self, crop: str) -> str:
        return self.sources.get(crop, "none")

    def merged(self, other: "PriceBook") -> "PriceBook":
        """Fill crops this book has no data for from another (labelled) book; real data always wins."""
        table = {**other.table, **self.table}
        sources = {**other.sources, **self.sources}
        return PriceBook(table, sources)

    @classmethod
    def from_agmarknet(cls, df, crop: str, state: str = "Karnataka") -> "PriceBook":
        from bele.forecast.data import market_series

        table, last = {}, None
        for m in MANDIS:
            try:
                s = market_series(df, state, m).dropna()
            except KeyError:
                continue
            table[m] = float(s.iloc[-1])
            last = max(last, s.index[-1]) if last is not None else s.index[-1]
        return cls({crop: table}, {crop: f"Agmarknet modal price, week of {last.date()} (real, public mirror)"})
