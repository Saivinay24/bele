"""The Bele agent: pursues the best take-home for one lot over many steps, acts in (simulated) external
systems, keeps the case file, recovers from failures, and stops for the farmer's yes before money moves.

Design: an explicit state machine over an event-sourced case. `step()` makes at most one move and records
it; `run()` steps until the case needs a human or is finished. The LLM never decides money: it only turns
speech into a draft lot and a yes/no; this module and the pure domain decide everything else.
"""

from __future__ import annotations

import random
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable

from bele import constants as C
from bele.adapters.simulated import TRADERS, BuyerNetwork, Lender, TraderDesk, Transport, Warehouse
from bele.agent import messages as MSG
from bele.agent.case import TERMINAL, CaseView, DuesIn, Event, Lot, State, fold
from bele.domain.approvals import Approval, Gate, check
from bele.domain.decision import recommend
from bele.domain.pooling import LotLeg, pool
from bele.domain.ranking import Bid, rank_bids, take_home
from bele.domain.settlement import Dues, Path, SettlementRefused, settle
from bele.forecast.service import RangeProvider
from bele.geo import farm_to_mandi_km
from bele.repos.store import CaseStore


class Clock:
    """Injected time, so the harness can fast-forward bid rounds and match windows."""

    def __init__(self, start: datetime | None = None) -> None:
        self._now = start or datetime(2026, 12, 8, 9, 0)

    def now(self) -> datetime:
        return self._now

    def advance(self, minutes: float) -> None:
        self._now += timedelta(minutes=minutes)


class ApprovalNeeded(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass
class Systems:
    network: BuyerNetwork
    trader: TraderDesk
    transport: Transport
    warehouse: Warehouse
    lender: Lender
    ranges: RangeProvider


def _paise(rupees: float) -> int:
    return int(round(rupees * 100))


def _whole_rupees_paise(rupees: float) -> int:
    """Amounts the farmer hears as separate slip lines are kept in whole rupees, so they add up exactly."""
    return int(round(rupees)) * 100


class Agent:
    def __init__(self, store: CaseStore, clock: Clock, systems: Systems,
                 on_event: Callable[[str, Event], None] | None = None, id_seed: int | None = None) -> None:
        self.store, self.clock, self.sys, self.on_event = store, clock, systems, on_event
        # ids feed the simulated market's per-case randomness, so tests and the harness need them seeded to be
        # reproducible; the live API keeps uuids (a seeded counter would collide with cases already in its db)
        self._ids = random.Random(id_seed) if id_seed is not None else None

    def _new_id(self) -> str:
        return f"{self._ids.getrandbits(32):08X}" if self._ids else uuid.uuid4().hex[:8].upper()

    # ------------------------------------------------------------------ plumbing

    def view(self, case_id: str) -> CaseView:
        return fold(case_id, self.store.farmer_of(case_id), self.store.load(case_id))

    def _emit(self, v: CaseView, *items: tuple[str, str, dict] | tuple[str, str, dict, bool]) -> CaseView:
        seq0 = v.events[-1].seq if v.events else -1
        new = []
        for i, it in enumerate(items):
            typ, actor, data = it[0], it[1], it[2]
            sim = it[3] if len(it) > 3 else False
            new.append(Event(seq=seq0 + 1 + i, case_id=v.case_id, type=typ, at=self.clock.now(), actor=actor,
                             data=data, simulated=sim))
        self.store.append(v.case_id, seq0, new)
        if self.on_event:
            for e in new:
                self.on_event(v.case_id, e)
        return fold(v.case_id, v.farmer_id, v.events + new)

    @staticmethod
    def _say(pair: tuple[str, str]) -> tuple[str, str, dict]:
        return ("said", "agent", {"kn": pair[0], "en": pair[1]})

    def _plan(self, v: CaseView) -> tuple[str, str, dict]:
        steps = {
            State.DRAFT: ["get the farmer's consent", "invite nearby buyers", "rank sealed bids by take-home",
                          "offer the trader a last look", "farmer chooses", "truck and settlement", "pay the farmer"],
            State.BIDDING: ["close the sealed bid round", "rank by take-home", "trader's last look", "farmer chooses"],
            State.MATCH_WINDOW: ["wait for the trader's answer", "read options to the farmer"],
            State.AWAITING_FARMER: ["farmer chooses sell or store", "confirm buyer", "book truck or warehouse"],
            State.SELL_ARRANGING: ["pickup and weighment", "buyer pays into settlement", "read the slip", "pay out"],
            State.SETTLING: ["collect buyer payment (chase if late)", "read the slip", "pay out"],
            State.AWAITING_PAYOUT_OK: ["farmer approves the slip", "trader first, then farmer"],
            State.STORE_ARRANGING: ["warehouse receipt", "pledge loan", "clear the trader from the loan"],
            State.AWAITING_LOAN_PAYOUT_OK: ["farmer approves the loan payout", "trader cleared first"],
            State.STORED: ["watch the price range", "re-auction when the price is right", "repay the loan from the sale"],
        }.get(v.state, [])
        return ("plan", "agent", {"steps": steps})

    def _use_approval(self, v: CaseView, gate: Gate, amount_paise: int | None) -> tuple[CaseView, list]:
        approvals = [Approval(a["approval_id"], v.case_id, Gate(a["gate"]), a.get("amount_paise"), a["by"],
                              a["channel"], datetime.fromisoformat(a["at"]), a.get("utterance", ""))
                     for a in v.approvals]
        d = check(approvals, case_id=v.case_id, gate=gate, amount_paise=amount_paise, now=self.clock.now(),
                  used_ids=set(v.used_approval_ids))
        if not d.ok:
            raise ApprovalNeeded(d.reason)
        used = [a for a in approvals if a.gate == gate and a.approval_id not in v.used_approval_ids
                and (amount_paise is None or a.amount_paise == amount_paise)]
        return v, [("approval_used", "agent", {"approval_id": a.approval_id, "gate": gate.value}) for a in used]

    # ------------------------------------------------------------------ inputs from people

    def new_case(self, farmer_id: str, lot: Lot, dues: DuesIn | None, utterance: str = "") -> str:
        case_id = "L" + self._new_id()
        self.store.create(case_id, farmer_id, self.clock.now())
        v = fold(case_id, farmer_id, [])
        trader = dues.trader_name if dues else None
        v = self._emit(v, ("lot_drafted", "farmer", {"lot": lot.model_dump(), "dues": dues.model_dump() if dues else None,
                                                     "utterance": utterance}))
        self._emit(v, self._plan(v), self._say(MSG.ask_consent(lot.crop, lot.quantity_qtl, dues is not None, trader)))
        return case_id

    def approve(self, case_id: str, gate: Gate, amount_paise: int | None, by: str, channel: str,
                utterance: str = "") -> str:
        v = self.view(case_id)
        if v.state in TERMINAL:
            raise ValueError("case is closed")
        # the case's next sequence number is part of the id, so a restarted seeded generator cannot reissue one
        aid = f"A{(v.events[-1].seq + 1) if v.events else 0:04d}{self._new_id().lower()}"
        self._emit(v, ("approval", by, {"approval_id": aid, "gate": gate.value, "amount_paise": amount_paise,
                                        "by": by, "channel": channel, "at": self.clock.now().isoformat(),
                                        "utterance": utterance}))
        return aid

    def amount_for(self, case_id: str, action: str, bid_id: str | None = None) -> int:
        """The exact amount the farmer is asked to say yes to, so the UI and the voice prompt match."""
        v = self.view(case_id)
        if action == "sell":
            r = next(r for r in v.ranking if r["bid_id"] == bid_id)
            return _paise(r["price_per_qtl"] * r["quantity_qtl"])
        if action == "store":
            return self._loan_paise(v)
        if action == "payout":
            return int(v.settlement["farmer_paise"])
        if action == "loan_payout":
            return int(v.loan["amount_paise"])
        raise ValueError(action)

    def _loan_paise(self, v: CaseView) -> int:
        best = v.ranking[0]["price_per_qtl"] if v.ranking else 0
        return int(C.WAREHOUSE_LOAN_TO_VALUE * best * v.lot.quantity_qtl) * 100  # whole rupees, rounded down

    def choose(self, case_id: str, action: str, bid_id: str | None = None) -> CaseView:
        """Farmer's choice. Requires the matching approval already recorded (voice yes / tap / cafe)."""
        v = self.view(case_id)
        if v.state != State.AWAITING_FARMER:
            raise ValueError(f"not waiting for a choice (state {v.state})")
        if action == "sell":
            if bid_id not in {r["bid_id"] for r in v.ranking}:
                raise ValueError("unknown option")
            if self._offers_expired(v):
                raise ValueError("these offers are more than 2 days old; Bele is asking buyers again")
            v, used = self._use_approval(v, Gate.ACCEPT_SALE, self.amount_for(case_id, "sell", bid_id))
            return self._emit(v, *used, ("farmer_chose", "farmer", {"action": "sell", "bid_id": bid_id, "attempt": 0}))
        if action == "store":
            if not (v.recommendation and v.recommendation.get("store_available")):
                raise ValueError("storage is not available for this lot")
            v, used = self._use_approval(v, Gate.STORE_AND_PLEDGE, self._loan_paise(v))
            return self._emit(v, *used, ("farmer_chose", "farmer", {"action": "store"}))
        raise ValueError(action)

    def relist_from_storage(self, case_id: str) -> CaseView:
        v = self.view(case_id)
        if v.state != State.STORED:
            raise ValueError("lot is not in storage")
        return self._invite(v, v.invite_round + 1, from_storage=True)

    # ------------------------------------------------------------------ the loop

    def run(self, case_id: str, max_steps: int = 50) -> CaseView:
        v = self.view(case_id)
        for _ in range(max_steps):
            nv = self.step(case_id)
            if nv.events[-1].seq == v.events[-1].seq:
                return nv
            v = nv
        return v

    def step(self, case_id: str) -> CaseView:
        v = self.view(case_id)
        handler = {
            State.DRAFT: self._on_draft, State.BIDDING: self._on_bidding, State.MATCH_WINDOW: self._on_match,
            State.AWAITING_FARMER: self._on_awaiting_farmer, State.SELL_ARRANGING: self._on_sell_arranging,
            State.SETTLING: self._on_settling, State.AWAITING_PAYOUT_OK: self._on_payout_ok,
            State.STORE_ARRANGING: self._on_store_arranging, State.AWAITING_LOAN_PAYOUT_OK: self._on_loan_payout_ok,
        }.get(v.state)
        if handler is None:
            return v
        try:
            return handler(v)
        except ApprovalNeeded:
            return v  # waiting on a human; nothing to do

    # ------------------------------------------------------------------ state handlers

    def _on_draft(self, v: CaseView) -> CaseView:
        v, used = self._use_approval(v, Gate.SHARE_LOT, None)
        items = list(used)
        if v.dues:
            _, used2 = self._use_approval(v, Gate.RECORD_DUES, None)
            items += used2 + [("dues_recorded", "agent", {"dues": v.dues.model_dump()})]
        v = self._emit(v, *items)
        return self._invite(v, 1)

    def _invite(self, v: CaseView, round_no: int, from_storage: bool = False, reauction: bool = False,
                widen: bool = False) -> CaseView:
        # every auction starts at the first ring and may widen once
        radius = C.INVITE_RADIUS_KM * (2 if widen else 1)
        res = self.sys.network.invite(v.case_id, round_no, v.lot.crop, v.lot.quantity_qtl, v.lot.home_mandi, radius)
        closes = self.clock.now() + timedelta(minutes=C.BID_ROUND_MINUTES)
        items: list = [("bids_invited", "agent", {"round": round_no, "radius_km": radius, "invited": res["invited"],
                                                  "closes_at": closes.isoformat(), "from_storage": from_storage,
                                                  "reauction": reauction,
                                                  "reference_source": res["reference_source"]}, True)]
        for b in res["bids"]:
            b = {**b, "distance_km": round(farm_to_mandi_km(v.lot.home_mandi, b["mandi"]), 1)}
            items.append(("bid_received", f"buyer:{b['buyer_id']}", b, True))
        items.append(self._say(MSG.bids_open(len(res["invited"]))))
        v = self._emit(v, *items)
        return self._emit(v, self._plan(v))

    def _rank(self, v: CaseView) -> list[dict]:
        bids = [Bid(b["bid_id"], b["buyer_id"], b["buyer_kind"], b["price_per_qtl"], b["quantity_qtl"],
                    b["distance_km"], b["payment_delay_days"], b["pickup_by_buyer"]) for b in v.bids]
        meta = {b["bid_id"]: b for b in v.bids}
        return [self._row(v, th, meta[th.bid.bid_id]) for th in rank_bids(bids, v.lot.crop, v.lot.quantity_qtl)]

    @staticmethod
    def _row(v: CaseView, th, m: dict) -> dict:
        """One option as the farmer hears it. Ranked by `net_per_qtl` (take-home, which also prices the wait for
        payment and the weighing loss); `cash_paise` is the exact money settlement will pay out for the lot before
        any dues, computed the same way settlement computes it, so what he is told is what he is paid."""
        qty = min(th.bid.quantity_qtl, v.lot.quantity_qtl)
        gross = _paise(th.bid.price_per_qtl * qty)
        truck = 0 if th.bid.pickup_by_buyer else _whole_rupees_paise(th.transport_per_qtl * qty)
        cash = gross - truck - _paise(th.commission_per_qtl * qty)
        reserve = v.lot.reserve_price_per_qtl
        return {"bid_id": th.bid.bid_id, "buyer_id": th.bid.buyer_id, "buyer_name": m["buyer_name"],
                "buyer_kind": m["buyer_kind"], "mandi": m["mandi"], "price_per_qtl": th.bid.price_per_qtl,
                "quantity_qtl": qty, "net_per_qtl": round(th.net_per_qtl, 2), "cash_paise": cash,
                "cash_per_qtl": round(cash / 100 / qty, 2), "below_reserve": bool(reserve and th.bid.price_per_qtl < reserve),
                "deductions": th.deductions, "payment_delay_days": th.bid.payment_delay_days,
                "pickup_by_buyer": th.bid.pickup_by_buyer, "distance_km": th.bid.distance_km,
                **({"is_match": True} if m.get("is_match") else {})}

    def _offers_expired(self, v: CaseView) -> bool:
        return bool(v.bid_round_closes_at and v.ranking
                    and self.clock.now() > v.bid_round_closes_at + timedelta(hours=C.BID_VALID_HOURS))

    def _match_price(self, v: CaseView, best: dict) -> float:
        """The price the trader must pay, delivered at the home mandi, for the farmer to keep at least what the
        best bid leaves him. The last look is on take-home, not on the headline price: a trader 'matching'
        a pickup bid's price while the farmer pays the truck to the mandi would be a worse deal."""
        km = farm_to_mandi_km(v.lot.home_mandi, v.lot.home_mandi)
        price = best["price_per_qtl"]
        for _ in range(200):
            th = take_home(Bid("m", "t", "trader", price, v.lot.quantity_qtl, km, 0), v.lot.crop, v.lot.quantity_qtl)
            if th.net_per_qtl >= best["net_per_qtl"]:
                return price
            price += 5
        return price

    def _on_bidding(self, v: CaseView) -> CaseView:
        if self.clock.now() < v.bid_round_closes_at:
            return v
        if len(v.bids) < C.MIN_BIDS_TO_RANK:
            last = [e for e in v.events if e.type == "bids_invited"][-1].data
            if last["radius_km"] <= C.INVITE_RADIUS_KM:  # widen once per auction
                v = self._emit(v, self._say(MSG.widened()))
                return self._invite(v, v.invite_round + 1, from_storage=last.get("from_storage", False), widen=True)
            return self._stop(v, "not enough buyers bid, even after widening the radius")
        ranking = self._rank(v)
        v = self._emit(v, ("ranked", "agent", {"ranking": ranking}))
        if v.dues and v.match is None and not self._from_storage(v):
            best = ranking[0]
            match_price = self._match_price(v, best)
            closes = self.clock.now() + timedelta(minutes=C.MATCH_WINDOW_MINUTES)
            v = self._emit(v, ("match_offered", "agent", {"trader_id": v.dues.trader_id, "best_price": match_price,
                                                          "best_bid_price": best["price_per_qtl"],
                                                          "closes_at": closes.isoformat()}, True))
            # the simulated trader's own opening quote: the farmer's stated minimum if he gave one, else the
            # usual tied-sale discount (C.TIED_SALE_DISCOUNT)
            ans = self.sys.trader.last_look(v.case_id, v.dues.trader_id, match_price,
                                            v.lot.reserve_price_per_qtl or best["price_per_qtl"] * (1 - C.TIED_SALE_DISCOUNT))
            return self._emit(v, ("match_answer", f"trader:{v.dues.trader_id}", ans, True))
        return self._present(v)

    def _on_match(self, v: CaseView) -> CaseView:
        if v.match and v.match.get("status") in {"matched", "declined"}:
            return self._present(v)
        if self.clock.now() >= v.match_window_closes_at:
            v = self._emit(v, ("match_answer", "agent", {"matched": False, "reason": "window closed"}))
            return self._present(v)
        return v

    def _from_storage(self, v: CaseView) -> bool:
        inv = [e for e in v.events if e.type == "bids_invited"]
        return bool(inv and inv[-1].data.get("from_storage"))

    def _present(self, v: CaseView) -> CaseView:
        ranking = list(v.ranking)
        matched_by = None
        if v.match and v.match.get("status") == "matched":
            t = v.dues
            price = v.match.get("price_per_qtl") or v.match["offered_price"]
            km = round(farm_to_mandi_km(v.lot.home_mandi, v.lot.home_mandi), 1)
            b = Bid(f"{v.case_id}-match-{t.trader_id}", t.trader_id, "trader", price, v.lot.quantity_qtl, km, 0)
            trader_bid = self._row(v, take_home(b, v.lot.crop, v.lot.quantity_qtl),
                                   {"buyer_name": f"{t.trader_name} (matched)", "buyer_kind": "trader",
                                    "mandi": v.lot.home_mandi, "is_match": True})
            ranking = [trader_bid] + ranking
            matched_by = t.trader_name
            v = self._emit(v, ("ranked", "agent", {"ranking": ranking}))
        best_net = ranking[0]["net_per_qtl"]
        rec_d: dict = {"action": "sell_now", "store_available": False}
        dues_check = None
        d = self._dues_for_settlement(v)
        if d is not None:
            top = ranking[0]
            cover = top["cash_paise"]
            dues_check = {"dues_paise": d.total_paise, "best_sale_net_paise": cover,
                          "covers": cover >= d.total_paise,
                          "carried_forward_paise": max(0, d.total_paise - cover)}
        fr = None if self._from_storage(v) else self.sys.ranges.ranges(v.lot.crop, v.lot.home_mandi)
        if fr:
            rngs, meta = fr
            top = ranking[0]
            rec = recommend(v.lot.crop, best_net, rngs, sale_cost_per_qtl=top["price_per_qtl"] - top["net_per_qtl"])
            rec_d = {"action": rec.action.value, "reason": rec.reason, "horizon_days": rec.horizon_days,
                     "best_now_per_qtl": round(best_net, 2), "store_available": C.CROPS[v.lot.crop].storable,
                     "ranges": [{"horizon_days": r.horizon_days, "low": round(r.low, 1), "mid": round(r.mid, 1),
                                 "high": round(r.high, 1), "measured_coverage": r.measured_coverage} for r in rngs],
                     "forecast": meta, "min_gain_per_qtl": C.MIN_STORE_GAIN_PER_QTL}
            if rec.store_value:
                sv = rec.store_value
                rec_d.update({"low": round(sv.low, 1), "mid": round(sv.mid, 1), "high": round(sv.high, 1),
                              "storage_cost": round(sv.storage_cost, 1), "loan_interest": round(sv.loan_interest, 1),
                              "shrink_cost": round(sv.shrink_cost_mid, 1),
                              "sale_cost": round(top["price_per_qtl"] - top["net_per_qtl"], 1)})
        rec_d["dues_check"] = dues_check
        reserve = v.lot.reserve_price_per_qtl
        rec_d["reserve_price_per_qtl"] = reserve
        rec_d["options_meeting_reserve"] = sum(1 for r in ranking[:3] if not r["below_reserve"]) if reserve else None
        said = MSG.options(ranking, rec_d if fr else None, matched_by, reserve)
        if dues_check and not dues_check["covers"]:
            w = MSG.dues_not_covered(v.dues.trader_name, dues_check["dues_paise"] / 100,
                                     dues_check["carried_forward_paise"] / 100)
            said = (w[0] + " " + said[0], w[1] + " " + said[1])
        return self._emit(v, ("options_presented", "agent", {"recommendation": rec_d}),
                          self._say(said), self._plan(
                              v.model_copy(update={"state": State.AWAITING_FARMER})))

    def _on_awaiting_farmer(self, v: CaseView) -> CaseView:
        if not v.chosen:
            if self._offers_expired(v):
                v = self._emit(v, ("offers_expired", "agent", {"closed_at": v.bid_round_closes_at.isoformat(),
                                                               "valid_hours": C.BID_VALID_HOURS}),
                               self._say(MSG.offers_expired()))
                return self._invite(v, v.invite_round + 1, reauction=True)
            return v
        if v.chosen["action"] == "store":
            wh = self.sys.warehouse.book(v.case_id, v.lot.crop, v.lot.quantity_qtl, v.lot.home_mandi)
            return self._emit(v, ("warehouse_booked", "system:warehouse", wh, True))
        bid = next(r for r in v.ranking if r["bid_id"] == v.chosen["bid_id"])
        attempt = sum(1 for e in v.events if e.type == "recovery")
        if not bid.get("is_match"):
            conf = self.sys.network.confirm(v.case_id, bid["bid_id"], attempt)
            if not conf["confirmed"]:
                return self._recover_buyer(v, bid, conf["reason"])
        if bid["pickup_by_buyer"]:
            pickup_at = self.clock.now() + timedelta(hours=C.PICKUP_LEAD_HOURS)
            return self._emit(v, ("truck_booked", "system:buyer", {"booking_id": "BUYER-PICKUP", "vehicle": "buyer's own truck",
                                                                   "transport_paise": 0, "shared_with": [],
                                                                   "pickup_at": pickup_at.isoformat()}, True),
                              self._say(MSG.truck_booked("buyer's own truck", 0, pickup_at)))
        return self._book_truck(v, bid, attempt)

    def _book_truck(self, v: CaseView, bid: dict, attempt: int) -> CaseView:
        """Book a truck for the next loading slot. Neighbours' lots from the same village cluster going to the
        same mandi and still waiting for that slot share it; the trip cost is split again by weight for every
        lot on the truck, so the lot that booked first is not left paying for the whole trip."""
        qty = bid["quantity_qtl"]
        legs = [LotLeg(v.case_id, v.lot.village_cluster, bid["mandi"], qty, bid["distance_km"])]
        others: list[CaseView] = []
        for cid, _f, _at in self.store.list_cases():
            if cid == v.case_id:
                continue
            o = self.view(cid)
            if o.state == State.SELL_ARRANGING and o.truck and not o.truck.get("picked_up") and o.lot \
                    and o.truck.get("booking_id") != "BUYER-PICKUP" \
                    and o.lot.village_cluster == v.lot.village_cluster and o.truck.get("destination") == bid["mandi"]:
                legs.append(LotLeg(cid, o.lot.village_cluster, bid["mandi"], o.truck.get("load_qtl", o.lot.quantity_qtl),
                                   o.truck.get("distance_km", bid["distance_km"])))
                others.append(o)
        trucks = pool(legs)

        def cost(cid: str) -> int:
            return _whole_rupees_paise(sum(t.share(cid) for t in trucks if any(l.case_id == cid for l in t.legs)))

        def mates(cid: str) -> list[str]:
            mine = [t for t in trucks if any(l.case_id == cid for l in t.legs)]
            return sorted({l.case_id for t in mine for l in t.legs} - {cid})

        tb = self.sys.transport.book(v.case_id, bid["mandi"], qty, attempt)
        shared = mates(v.case_id)
        pickup_at = self.clock.now() + timedelta(hours=C.PICKUP_LEAD_HOURS)
        joined = next((o for o in others if o.case_id in shared), None)
        if joined is not None:  # ride the neighbour's truck at its slot
            tb = {**tb, "booking_id": joined.truck["booking_id"]}
            pickup_at = datetime.fromisoformat(joined.truck["pickup_at"])
        for o in others:
            if o.case_id in shared:
                self._emit(o, ("truck_shared", "agent", {"transport_paise": cost(o.case_id), "shared_with": mates(o.case_id),
                                                         "joined_by": v.case_id}))
        data = {**tb, "transport_paise": cost(v.case_id), "shared_with": shared, "distance_km": bid["distance_km"],
                "pickup_at": pickup_at.isoformat()}
        return self._emit(v, ("truck_booked", "system:transport", data, True),
                          self._say(MSG.truck_booked(tb["vehicle"], len(shared), pickup_at)))

    def _recover_buyer(self, v: CaseView, bid: dict, reason: str) -> CaseView:
        v = self._emit(v, ("recovery", "agent", {"what": "buyer_backout", "bid_id": bid["bid_id"], "reason": reason}),
                       ("bid_withdrawn", f"buyer:{bid['buyer_id']}", {"bid_id": bid["bid_id"]}, True))
        if v.recovery_attempts >= C.MAX_RECOVERY_ATTEMPTS:
            return self._stop(v, f"{v.recovery_attempts} recoveries failed")
        remaining = [r for r in v.ranking if r["bid_id"] != bid["bid_id"]]
        if not remaining:
            return self._stop(v, "every bidder backed out")
        v = self._emit(v, ("ranked", "agent", {"ranking": remaining}),
                       ("back_to_farmer", "agent", {"why": reason}), self._say(MSG.buyer_backed_out(bid["buyer_name"])))
        return self._emit(v, self._say(MSG.options(remaining, None, None)))

    def _on_sell_arranging(self, v: CaseView) -> CaseView:
        if v.truck.get("pickup_at") and self.clock.now() < datetime.fromisoformat(v.truck["pickup_at"]):
            return v  # waiting for the loading slot; neighbours may still join the truck
        if v.truck["booking_id"] != "BUYER-PICKUP":
            st = self.sys.transport.status(v.case_id, v.truck["booking_id"])
            if not st["ok"]:
                v = self._emit(v, ("recovery", "agent", {"what": "truck_cancel", "reason": st["reason"]}),
                               ("truck_cancelled", "system:transport", st, True))
                if v.recovery_attempts >= C.MAX_RECOVERY_ATTEMPTS:
                    return self._stop(v, "trucks kept cancelling")
                bid = next(r for r in v.ranking if r["bid_id"] == v.chosen["bid_id"])
                v = self._book_truck(v, bid, v.recovery_attempts)
                return self._emit(v, self._say(MSG.truck_rebooked()))
        return self._emit(v, ("picked_up", "system:transport", {"weighment_qtl": v.lot.quantity_qtl}, True))

    def _on_settling(self, v: CaseView) -> CaseView:
        bid = next(r for r in v.ranking if r["bid_id"] == v.chosen["bid_id"])
        gross = _paise(bid["price_per_qtl"] * bid["quantity_qtl"])
        k = v.payment_chases  # payment check k happens at pickup (k=0), then at each reminder hour
        if k and self.clock.now() < (v.picked_up_at or self.clock.now()) + timedelta(hours=C.PAYMENT_CHASE_HOURS[k - 1]):
            return v
        res = self.sys.network.pay(v.case_id, bid["bid_id"], gross, k)
        if not res["paid"]:
            if k >= len(C.PAYMENT_CHASE_HOURS):
                return self._stop(v, f"buyer payment overdue {C.PAYMENT_CHASE_HOURS[-1]} hours after pickup, after "
                                     f"{k} reminders; Cafe operator escalates")
            n = k + 1
            due = (v.picked_up_at or self.clock.now()) + timedelta(hours=C.PAYMENT_CHASE_HOURS[n - 1])
            items: list = [("payment_chased", "agent", {"n": n, "after_hours": C.PAYMENT_CHASE_HOURS[n - 1],
                                                        "next_check_at": due.isoformat()}, True),
                           self._say(MSG.payment_chased(n, C.PAYMENT_CHASE_HOURS[n - 1]))]
            if k == 0:
                items.insert(0, ("recovery", "agent", {"what": "payment_late"}))
            return self._emit(v, *items)
        dues = self._dues_for_settlement(v)
        path = Path.MATCH if bid.get("is_match") else Path.RELEASE
        try:
            # partial clearance is allowed because the farmer heard the shortfall before choosing (options step)
            s = settle(path=path, buyer_id=bid["buyer_id"], price_per_qtl_paise=_paise(bid["price_per_qtl"]),
                       quantity_qtl=bid["quantity_qtl"], transport_paise=v.truck.get("transport_paise", 0), dues=dues,
                       allow_partial_dues=True)
        except SettlementRefused as e:
            return self._stop(v, f"sale does not cover dues and transport ({e})")
        payouts = [{"to": p.to, "paise": p.paise, "reason": p.reason} for p in s.payouts]
        tr = next((p.paise for p in s.payouts if p.to.startswith("trader:") or p.to.startswith("lender")), 0)
        from_storage = self._from_storage(v)
        who = v.dues.trader_name if v.dues and not from_storage else None
        farmer = s.farmer_paise
        carried = s.dues_carried_forward_paise
        leftover_paid = leftover_owed = 0
        if from_storage and v.loan and v.loan.get("trader_still_owed_paise") and v.dues:
            # the loan's first payout could not clear the trader in full; what is left comes off the sale next,
            # after the bank, before the farmer
            leftover_owed = int(v.loan["trader_still_owed_paise"])
            leftover_paid = min(leftover_owed, farmer)
            if leftover_paid:
                payouts[-1] = {**payouts[-1], "paise": farmer - leftover_paid}
                payouts.insert(len(payouts) - 1, {"to": f"trader:{v.dues.trader_id}", "paise": leftover_paid,
                                                  "reason": "rest of the trader's dues left after the loan"})
                farmer -= leftover_paid
            leftover_owed -= leftover_paid
        return self._emit(v, ("payment_received", f"buyer:{bid['buyer_id']}", {"utr": res["utr"], "gross_paise": s.gross_paise}, True),
                          ("settlement_drafted", "agent", {"path": path.value, "gross_paise": s.gross_paise,
                                                           "payouts": payouts, "farmer_paise": farmer,
                                                           "balanced": sum(p["paise"] for p in payouts) == s.gross_paise,
                                                           "dues_total_paise": dues.total_paise if dues else 0,
                                                           "dues_carried_forward_paise": carried + leftover_owed}),
                          self._say(MSG.settlement_slip(s.gross_paise / 100, who, tr / 100,
                                                        v.truck.get("transport_paise", 0) / 100, farmer / 100,
                                                        loan=from_storage and tr > 0,
                                                        dues_total=(dues.total_paise / 100) if dues else 0.0,
                                                        still_owed=carried / 100,
                                                        trader_after_loan=(v.dues.trader_name if leftover_paid or leftover_owed else None),
                                                        trader_after_loan_paid=leftover_paid / 100,
                                                        trader_after_loan_owed=leftover_owed / 100)),
                          self._plan(v.model_copy(update={"state": State.AWAITING_PAYOUT_OK})))

    def _dues_for_settlement(self, v: CaseView) -> Dues | None:
        if self._from_storage(v) and v.loan and v.loan.get("paid_out"):
            days = max(0, (self.clock.now() - datetime.fromisoformat(v.loan["disbursed_at"])).days)
            return Dues("lender", int(v.loan["amount_paise"]), v.loan["rate_pa"], days)
        if v.dues and not self._from_storage(v):
            rate = v.dues.rate_pa if v.dues.rate_pa is not None else C.DEFAULT_TRADER_RATE_PA
            return Dues(v.dues.trader_id, _paise(v.dues.principal_rupees), rate, v.dues.days_outstanding)
        return None

    def _on_payout_ok(self, v: CaseView) -> CaseView:
        v, used = self._use_approval(v, Gate.RELEASE_PAYOUT, int(v.settlement["farmer_paise"]))
        return self._emit(v, *used, ("paid_out", "system:settlement", {"payouts": v.settlement["payouts"]}, True),
                          self._say(MSG.paid(v.settlement["farmer_paise"] / 100)))

    def _on_store_arranging(self, v: CaseView) -> CaseView:
        amount = self._loan_paise(v)
        res = self.sys.lender.pledge_loan(v.case_id, v.warehouse["ewr_no"], amount)
        if not res["approved"]:
            rec = {**(v.recommendation or {}), "action": "sell_now", "store_available": False}
            return self._emit(v, ("recovery", "agent", {"what": "loan_reject", "reason": res["reason"]}),
                              ("loan_decided", "system:lender", res, True),
                              ("back_to_farmer", "agent", {"why": res["reason"], "recommendation": rec}),
                              self._say(MSG.loan_rejected()))
        dues = self._dues_for_settlement(v.model_copy(update={"loan": None}))
        owed = dues.total_paise if dues else 0
        trader_amt = min(owed, amount)  # partial clearance if the loan is smaller than the dues
        still_owed = owed - trader_amt  # carried, told to the farmer now, paid from the sale of the stored crop
        res = {**res, "trader_paise": trader_amt, "farmer_paise": amount - trader_amt,
               "trader_dues_total_paise": owed, "trader_still_owed_paise": still_owed}
        return self._emit(v, ("loan_decided", "system:lender", res, True),
                          self._say(MSG.loan_slip(amount / 100, v.dues.trader_name if v.dues else None,
                                                  trader_amt / 100, (amount - trader_amt) / 100, v.warehouse["ewr_no"],
                                                  still_owed=still_owed / 100)))

    def _on_loan_payout_ok(self, v: CaseView) -> CaseView:
        v, used = self._use_approval(v, Gate.RELEASE_PAYOUT, int(v.loan["amount_paise"]))
        payouts = []
        if v.loan["trader_paise"]:
            payouts.append({"to": f"trader:{v.dues.trader_id}", "paise": v.loan["trader_paise"],
                            "reason": "first loan payout clears the trader"})
        payouts.append({"to": "farmer", "paise": v.loan["farmer_paise"], "reason": "balance of the loan"})
        return self._emit(v, *used, ("loan_paid_out", "system:lender", {"payouts": payouts,
                                                                       "disbursed_at": self.clock.now().isoformat()}, True),
                          self._say(MSG.stored(v.loan.get("trader_still_owed_paise", 0) / 100)),
                          self._plan(v.model_copy(update={"state": State.STORED})))

    def _stop(self, v: CaseView, reason: str) -> CaseView:
        return self._emit(v, ("stopped", "agent", {"reason": reason}), self._say(MSG.stopped(reason)))


def trader_name(trader_id: str) -> str:
    return TRADERS.get(trader_id, {}).get("name", trader_id)
