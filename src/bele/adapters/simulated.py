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
from datetime import date

from bele import constants as C
from bele.geo import MANDIS, road_km


@dataclass
class FailurePlan:
    """Probability of each failure, or forced failures by call key for scripted demos."""

    buyer_backout: float = 0.0
    truck_cancel: float = 0.0
    loan_reject: float = 0.0
    payment_late: float = 0.0
    # the lender's book shows more than the farmer said; the weighbridge reads a little short; the crop reads
    # wet at pickup; the buyer claims a bigger cut at his own gate; the lender does not acknowledge payment
    dues_dispute: float = 0.0
    short_weight: float = 0.0
    wet_crop: float = 0.0
    quality_claim: float = 0.0
    receipt_refused: float = 0.0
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
    kind: str  # trader | fpo | processor | bulk | retailer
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
    # stores (invented names): vegetables for their shelves, never grain, so the maize market is unchanged. Each
    # buyer's bid is drawn from its own seeded stream (case, round, buyer id), so adding a buyer moves no other draw
    Buyer("B14", "Hasiru Mart (Davangere store)", "retailer", "Davangere", 3, True, 60, 0.05, C.RETAILER_CROPS),
    Buyer("B15", "Tunga Fresh Store (Shivamogga)", "retailer", "Shimoga", 2, True, 40, 0.05, C.RETAILER_CROPS),
]

TRADERS = {
    # the one simulated lender: the man who advanced seed and fertiliser and takes the crop. In a regulated yard
    # he is the commission agent at whose shop the lot would be tendered; at the farm gate he is the village
    # trader who buys it himself. Bele treats him the same way in both: a lender to be confirmed, paid and receipted.
    "T01": {"name": "Manjunath (lender: commission agent / village trader)", "mandi": "Davangere", "match_tendency": 0.5},
}


class BuyerNetwork:
    """Invites nearby buyers and collects sealed bids. Buyers see crop, quantity, grade and area only."""

    def __init__(self, seed: int, failures: FailurePlan, price_book) -> None:
        self.seed, self.failures, self.prices = seed, failures, price_book

    def invite(self, case_id: str, round_no: int, crop: str, qty: float, home_mandi: str, radius_km: float,
               terms: dict | None = None) -> dict:
        """`terms` is what a buyer is told before bidding (pay before pickup, farm-gate weighing, the moisture
        table, whether the lender has a last look). The simulated buyers do not change their bids on it: we have
        no data on how a last look shades real bids, so we do not invent an effect."""
        reach = [b for b in BUYERS if crop in b.crops and road_km(home_mandi, b.mandi) <= radius_km]
        near = [b for b in reach if b.appetite_qtl >= qty * 0.5]
        if not near:
            # a lot bigger than twice any buyer's appetite (a farmers' company's pooled lot): nobody passed the half
            # rule and the lot went to "0 buyers". Every buyer in reach is asked instead; each bids for the part he
            # can take (quantity_qtl below), and the farmer is told the quantity with the price.
            near = reach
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

    def standing_needs(self, week_start: date) -> list[dict]:
        """What the simulated buyers say they need in the week starting `week_start` (a Monday): crop and quintals,
        NEVER a price. Deterministic for (seed, buyer, crop, week), from its own stream: it draws nothing from the bid
        streams, so the bids are the same with or without it. Labelled simulated."""
        wk = week_start.isoformat()
        out = []
        for b in BUYERS:
            for crop in b.crops:
                r = _rng(self.seed, "need", b.buyer_id, crop, wk)
                if r.random() < 0.4:  # not every buyer needs every crop he buys every week
                    continue
                out.append({"buyer_id": b.buyer_id, "kind": b.kind, "mandi": b.mandi, "crop": crop,
                            "quantity_qtl": float(max(5, round(b.appetite_qtl * r.uniform(0.2, 0.6) / 5) * 5)),
                            "week_start": wk, "simulated": True})
        return out

    def confirm(self, case_id: str, bid_id: str, attempt: int) -> dict:
        """The winning buyer confirms the purchase, or backs out (an injected failure)."""
        r = _rng(self.seed, case_id, "confirm", bid_id, attempt)
        if self.failures.hit("buyer_backout", r, case_id):
            return {"simulated": True, "confirmed": False, "reason": "buyer backed out after winning"}
        return {"simulated": True, "confirmed": True}

    def counter(self, case_id: str, bid_id: str, price: float, ask: float) -> dict:
        """One counter-ask (final spec F2): the farmer's agent asks this bidder to come up to `ask`. He accepts it,
        meets it half way (to the nearest Rs 5), or holds his bid. Drawn from its own stream (case, "counter", bid),
        so no bid, confirm or payment draw moves. The split (35% accept, 30% half way, 35% hold) is assumed: there is
        no data on how traders answer a counter-ask."""
        r = _rng(self.seed, case_id, "counter", bid_id)
        x = r.random()
        if x < 0.35:
            new, answer = float(ask), "accept"
        elif x < 0.65:
            new, answer = float(max(price + 5, round((price + (ask - price) / 2) / 5) * 5)), "part"
            new = min(new, float(ask))
        else:
            new, answer = float(price), "hold"
        return {"simulated": True, "answer": answer, "raised": new > price, "price_per_qtl": new}

    def delivery_claim(self, case_id: str, bid_id: str) -> dict:
        """At his own gate the buyer may claim the lot is wetter or lighter than the farm-gate reading."""
        r = _rng(self.seed, case_id, "claim", bid_id)
        if self.failures.hit("quality_claim", r, case_id):
            return {"simulated": True, "claim": True, "claimed_cut_pct": 0.075,
                    "reason": "buyer says moisture is higher at his gate"}
        return {"simulated": True, "claim": False}

    def pay(self, case_id: str, bid_id: str, amount_paise: int, attempt: int) -> dict:
        r = _rng(self.seed, case_id, "pay", bid_id, attempt)
        if self.failures.hit("payment_late", r, case_id):
            return {"simulated": True, "paid": False, "reason": "payment not received yet"}
        return {"simulated": True, "paid": True, "amount_paise": amount_paise, "utr": f"SIMUTR{r.randrange(10**9):09d}"}


class TraderDesk:
    """The commission agent who advanced inputs. Gets a last look at the best bid."""

    def __init__(self, seed: int, failures: FailurePlan | None = None) -> None:
        self.seed, self.failures = seed, failures or FailurePlan()

    def confirm_dues(self, case_id: str, trader_id: str, total_paise: int) -> dict:
        """The lender is shown the figure the farmer stated and agrees, or answers with his own book total
        (an older advance, a hand loan). Simulated: a dispute adds 15 to 40% to the farmer's figure."""
        r = _rng(self.seed, case_id, "dues", trader_id)
        if self.failures.hit("dues_dispute", r, case_id):
            his = int(total_paise * (1 + r.uniform(0.15, 0.40)) // 10000) * 10000
            return {"simulated": True, "agrees": False, "total_paise": max(his, total_paise + 10000),
                    "note": "lender's book shows an older advance"}
        return {"simulated": True, "agrees": True, "total_paise": total_paise}

    def receipt(self, case_id: str, trader_id: str, paid_paise: int, full: bool) -> dict:
        """After he is paid the lender acknowledges it: account closed, or part payment. He may also not answer."""
        r = _rng(self.seed, case_id, "receipt", trader_id)
        utr = f"SIMUTR{r.randrange(10**9):09d}"
        if self.failures.hit("receipt_refused", r, case_id):
            return {"simulated": True, "acknowledged": False, "kind": None, "paid_paise": paid_paise, "utr": utr}
        return {"simulated": True, "acknowledged": True, "kind": "full" if full else "part", "paid_paise": paid_paise,
                "utr": utr}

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

    def weigh(self, case_id: str, crop: str, declared_qtl: float, moisture_at_listing: float | None) -> dict:
        """Weighing and a moisture reading at the farm gate, before loading, with the farmer present. Simulated:
        by default the declared weight and a reading at the base; an injected failure reads 0.5 to 1.5% short,
        or 1 to 3 points wet."""
        r = _rng(self.seed, case_id, "weigh")
        base = C.MOISTURE_BASE_PCT.get(crop)
        weighed = declared_qtl
        if self.failures.hit("short_weight", r, case_id):
            weighed = round(declared_qtl * (1 - r.uniform(0.005, 0.015)), 2)
        moisture = None
        if base is not None:
            moisture = min(moisture_at_listing, base) if moisture_at_listing is not None else base
            if self.failures.hit("wet_crop", r, case_id):
                moisture = round(base + r.uniform(1.0, 3.0), 1)
        return {"simulated": True, "weighed_qtl": weighed, "moisture_pct": moisture,
                "where": "farm gate, before loading (simulated weighbridge and moisture meter)"}

    def weighbridge(self, case_id: str, estimated_qtl: float) -> dict:
        """Weigh first: the slip from the nearest public weighbridge, the loaded lorry weighed with the farmer and the
        buyer (or his man) both standing there. Simulated: the net comes in 0 to 4% under the farmer's estimate (an
        estimate from the field, never exact), rounded to the kilogram, the same every time for the same lot. In real
        use nobody reads this: both people type the net from the paper slip into their own phones."""
        r = _rng(self.seed, case_id, "weighbridge")
        net = round(estimated_qtl * (1 - r.uniform(0.0, 0.04)), 2)
        tare = round(r.uniform(52.0, 68.0), 2)  # an empty 7 t lorry, in quintals
        return {"simulated": True, "slip_no": f"WB{r.randrange(10**6):06d}", "gross_qtl": round(tare + net, 2),
                "tare_qtl": tare, "net_qtl": net, "where": "nearest public weighbridge (simulated slip)"}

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

        table, last, weeks = {}, None, {}
        for m in MANDIS:
            try:
                s = market_series(df, state, m).dropna()
            except KeyError:
                continue
            table[m], weeks[m] = float(s.iloc[-1]), s.index[-1]
            last = max(last, s.index[-1]) if last is not None else s.index[-1]
        from bele.forecast import live

        if live.enabled() and last.date() > live.MIRROR_LAST_DAY:
            # live prices: a cluster yard that has not reported in the last weeks would anchor its simulated buyers on
            # a price months (or, before the history is fetched, years) old. Such a yard takes the mean of the yards
            # that did report, and the source line says how many.
            import pandas as pd

            fresh = {m: p for m, p in table.items() if weeks[m] >= last - pd.Timedelta(days=live.WINDOW_DAYS)}
            stale = sorted(m for m in MANDIS if m not in fresh)
            for m in stale:
                table[m] = round(sum(fresh.values()) / len(fresh), 2)
            day = min(last.date(), df[df["state"] == state]["date"].max().date())
            note = f"; {len(stale)} of {len(MANDIS)} yards had no report in {live.WINDOW_DAYS} days and take the mean of the rest" if stale else ""
            return cls({crop: table}, {crop: f"Agmarknet modal price, week to {day} (real, data.gov.in{note})"})
        return cls({crop: table}, {crop: f"Agmarknet modal price, week of {last.date()} (real, public mirror)"})

    @classmethod
    def from_snapshot(cls, snap: dict) -> "PriceBook | None":
        """The cluster yards' prices from the committed where-to-sell snapshot (data/market_snapshot_<crop>.json):
        the same real Agmarknet week `from_agmarknet` reads, to two decimals. Used when the raw price files were
        never downloaded, so a fresh clone anchors its simulated bids on the same real prices as a full install.
        None when the snapshot does not cover every cluster yard."""
        table = {m["market"]: float(m["modal_price_per_qtl"]) for m in snap.get("markets", []) if m["market"] in MANDIS}
        if set(table) != set(MANDIS):
            return None
        crop = snap["crop"]
        if snap.get("live"):
            return cls({crop: table}, {crop: f"Agmarknet modal price, week to {snap['week_of']} (real, data.gov.in)"})
        return cls({crop: table}, {crop: f"Agmarknet modal price, week of {snap['week_of']} (real, public mirror, "
                                         "committed snapshot)"})
