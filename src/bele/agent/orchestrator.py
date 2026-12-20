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
from datetime import date, datetime, timedelta
from typing import Callable

from bele import constants as C
from bele.adapters.simulated import TRADERS, BuyerNetwork, Lender, TraderDesk, Transport, Warehouse
from bele.agent import messages as MSG
from bele.agent.demand_line import demand_line
from bele.agent.case import TERMINAL, CaseView, DuesIn, Event, Lot, State, fold, line_payload
from bele.lang import get as get_lang
from bele.domain.approvals import Approval, Gate, check
from bele.domain.decision import recommend
from bele.domain import records
from bele.domain.demand import summarize, week_start
from bele.domain.pooling import LotLeg, pool, shared_truck_saving_per_qtl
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
        # needs buyers posted through the portal, for one week (the API wires its database here); the simulated
        # buyers' standing needs come from the buyer network
        self.posted_needs: Callable[[date], list[dict]] | None = None
        # hooks the seller level (bele/levels/seller) installs on the app's agent: the outreach log and the one
        # counter-ask at round close (F2), and the named standby at buyer recovery (F3). None here, so an agent built
        # by build_agent (the harness, the scenarios, the tests) runs byte for byte as before
        self.on_round_close: Callable[["Agent", CaseView], CaseView] | None = None
        self.on_buyer_recovery: Callable[["Agent", CaseView, dict], CaseView] | None = None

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
    def farmer_said(v: CaseView, words: str | None, en: str, channel: str, tap: str) -> tuple[str, str, dict]:
        """What the farmer said (voice) or the words of the button he tapped, in the case's language."""
        text = words if words is not None else get_lang(v.lang).tap_words.get(tap, tap)
        return ("said", "farmer", line_payload(v.lang, text, en, channel=channel))

    @staticmethod
    def _say(v: CaseView, pair: tuple[str, str]) -> tuple[str, str, dict]:
        return ("said", "agent", line_payload(v.lang, MSG.names(pair[0], v.lang), pair[1]))

    def _plan(self, v: CaseView) -> tuple[str, str, dict]:
        steps = {
            State.DRAFT: ["read the lot and the debt back, get the farmer's yes", "ask before telling the lender",
                          "invite nearby buyers", "rank sealed bids by what reaches his hand", "farmer chooses, then confirms",
                          "buyer's money in before any truck", "weigh, slip, pay"],
            State.ASK_TRADER: ["farmer says whether the lender may be told", "lender confirms the figure",
                               "invite nearby buyers"],
            State.DUES_DISPUTE: ["farmer decides which figure is paid", "invite nearby buyers"],
            State.BIDDING: ["close the sealed bid round", "rank by what reaches his hand", "lender's last look if allowed",
                            "farmer chooses"],
            State.MATCH_WINDOW: ["wait for the lender's answer", "read the best offer to the farmer"],
            State.AWAITING_FARMER: ["farmer names an offer or storage", "farmer confirms it", "buyer pays in, then truck"],
            State.WEIGHING: ["buyer or his man at the field, both tap here", "cut, load, weighbridge together",
                             "both type the net weight from the slip", "the total is fixed on that weight"],
            State.AWAITING_FUNDS: ["wait for the buyer's money in settlement", "remind him if late, drop him if he does not pay",
                                   "book the truck only after the money is in"],
            State.SELL_ARRANGING: ["weigh and read moisture at the farm gate", "load", "read the slip", "pay out"],
            State.SETTLING: ["draw up the slip on the weighed quantity", "read the slip", "pay out"],
            State.AWAITING_PAYOUT_OK: ["farmer approves the slip", "lender first, then farmer", "lender's receipt"],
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

    def new_case(self, farmer_id: str, lot: Lot, dues: DuesIn | None, utterance: str = "",
                 assisted_by: str | None = None, payee_name: str | None = None, lang: str = "kn") -> str:
        """`lang` is the farmer's language: every line of this case is read, written and heard in it."""
        get_lang(lang)  # an unknown code is refused before anything is written
        case_id = "L" + self._new_id()
        if self._ids:  # repeatable ids (tests, the stage demo): after a restart on the same database, skip ids already used
            taken = {c[0] for c in self.store.list_cases()}
            while case_id in taken:
                case_id = "L" + self._new_id()
        self.store.create(case_id, farmer_id, self.clock.now())
        v = fold(case_id, farmer_id, [])
        v = self._emit(v, ("lot_drafted", "farmer", {"lot": lot.model_dump(), "dues": dues.model_dump() if dues else None,
                                                     "utterance": utterance, "assisted_by": assisted_by,
                                                     "payee_name": payee_name, "lang": lang}))
        # before the consent question, one line on who needs this crop this week: a count by kind, no names, no price
        need = self.demand(lot.crop, lot.home_mandi)
        self._emit(v, self._plan(v), ("demand_seen", "agent", need, need["includes_simulated"]),
                   self._say(v, demand_line(need, v.lang)),
                   self._say(v, MSG.at(v.lang).ask_consent(lot, dues, self._trader_dues(dues) if dues else None)))
        return case_id

    def demand(self, crop: str, home_mandi: str) -> dict:
        """Who needs `crop` this week within the invite radius of `home_mandi`: how many buyers, by kind, and the
        quintals they want in all (bele.domain.demand). Never names, never a price, never one buyer's quantity."""
        wk = week_start(self.clock.now().date())
        sim = getattr(self.sys.network, "standing_needs", None)
        needs = (sim(wk) if sim else []) + (self.posted_needs(wk) if self.posted_needs else [])
        return summarize(needs, crop, home_mandi, wk)

    @staticmethod
    def _trader_dues(d: DuesIn) -> Dues:
        """The lender's dues as they will be settled. Either the figure the farmer stated (principal, rate and
        days; the rate defaults to the lower usual one and is read back to him), or a total he accepted after
        the lender disputed it, on which Bele computes nothing further."""
        if d.agreed_total_rupees is not None:
            return Dues(d.trader_id, int(round(d.agreed_total_rupees)) * 100, 0.0, 0)
        rate = d.rate_pa if d.rate_pa is not None else C.DEFAULT_TRADER_RATE_PA
        return Dues(d.trader_id, _paise(d.principal_rupees), rate, d.days_outstanding)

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

    def pick(self, case_id: str, action: str, bid_id: str | None = None) -> CaseView:
        """Step one of two. The farmer names an offer (or storage); nothing is committed. The agent reads back
        the buyer, what reaches his hand and when, and asks for a yes to exactly that."""
        v = self.view(case_id)
        if v.state != State.AWAITING_FARMER or v.chosen:
            raise ValueError(f"not waiting for a choice (state {v.state})")
        if action == "sell":
            row = next((r for r in v.ranking if r["bid_id"] == bid_id), None)
            if row is None:
                raise ValueError("unknown option")
            if self._offers_expired(v):
                raise ValueError("these offers are more than 2 days old; Bele is asking buyers again")
            trader = v.dues.trader_name if v.dues else None
            return self._emit(v, ("farmer_picked", "farmer", {"action": "sell", "bid_id": bid_id}),
                              self._say(v, MSG.at(v.lang).confirm_sale(row, trader, v.lot.quantity_qtl)))
        if action == "store":
            if not (v.recommendation and v.recommendation.get("store_available")):
                raise ValueError("storage is not available for this lot")
            loan = self._loan_paise(v)
            d = self._dues_for_settlement(v)
            owed = d.total_paise if d else 0
            return self._emit(v, ("farmer_picked", "farmer", {"action": "store"}),
                              self._say(v, MSG.at(v.lang).confirm_store(loan / 100, v.dues.trader_name if v.dues else None,
                                                          min(owed, loan) / 100, max(0, loan - owed) / 100,
                                                          C.WAREHOUSE_LOAN_RATE_PA)))
        raise ValueError(action)

    def clear_pick(self, case_id: str) -> CaseView:
        v = self.view(case_id)
        if not v.picked:
            return v
        return self._emit(v, ("pick_cleared", "farmer", {}))

    def correct_draft(self, case_id: str, lot: Lot, dues: DuesIn | None) -> CaseView:
        """He said no at the read-back and put the lot right. Only while nothing has gone to any buyer (DRAFT): the
        lot (and his own debt figure) is replaced and read back again for a fresh yes. A lender's lodged claim or an
        advance written down on Bele stays on the lot; he cannot correct it away (see list_lot)."""
        v = self.view(case_id)
        if v.state != State.DRAFT:
            raise ValueError("this lot has already gone to buyers; it can no longer be changed")
        if v.dues is not None and v.dues.source in ("trader_claim", "bele_advance"):
            dues = v.dues
        v = self._emit(v, ("lot_corrected", "farmer", {"lot": lot.model_dump(), "dues": dues.model_dump() if dues else None}))
        return self._emit(v, self._say(v, MSG.at(v.lang).ask_consent(lot, dues, self._trader_dues(dues) if dues else None)))

    def decline_last_look(self, case_id: str, words: str | None = None, channel: str = "tap") -> CaseView:
        """The farmer's no to telling his lender. A valid answer: nobody contacts the lender, there is no last
        look, and he is still paid first from the sale."""
        v = self.view(case_id)
        if v.state != State.ASK_TRADER or v.last_look is not None:
            raise ValueError("not waiting for that answer")
        return self._emit(v, self.farmer_said(v, words, "farmer said no", channel, "no"),
                          ("last_look_answer", "farmer", {"allowed": False}),
                          self._say(v, MSG.at(v.lang).last_look_skipped(v.dues.trader_name)))

    def settle_dues_dispute(self, case_id: str, choice: str) -> CaseView:
        """The lender's book shows more than the farmer said. Only the farmer decides which figure the sale
        pays: "mine" keeps his figure and writes the difference on the slip as disputed, not paid; "his" pays
        the lender's total and computes nothing more. Needs a fresh RECORD_DUES yes."""
        v = self.view(case_id)
        if v.state != State.DUES_DISPUTE or (v.trader_dues or {}).get("settled"):
            raise ValueError("no dues dispute is waiting")
        if choice not in ("mine", "his"):
            raise ValueError("choose 'mine' or 'his'")
        v, used = self._use_approval(v, Gate.RECORD_DUES, None)
        his = int(v.trader_dues["total_paise"])
        mine = self._trader_dues(v.dues).total_paise
        if choice == "his":
            dues = v.dues.model_copy(update={"agreed_total_rupees": his / 100, "disputed_rupees": 0.0})
        else:
            dues = v.dues.model_copy(update={"disputed_rupees": max(0, his - mine) / 100})
        return self._emit(v, *used, ("dues_dispute_settled", "farmer", {"choice": choice, "dues": dues.model_dump()}),
                          self._say(v, MSG.at(v.lang).dues_dispute_settled(dues.trader_name, choice, (his if choice == "his" else mine) / 100,
                                                             dues.disputed_rupees)))

    def hold_payout(self, case_id: str, words: str | None = None, channel: str = "tap") -> CaseView:
        """A no at the slip. The money stays in settlement, nobody is paid, the Cafe is told, and the farmer can
        still say yes later. It is never released without him."""
        v = self.view(case_id)
        if v.state not in (State.AWAITING_PAYOUT_OK, State.AWAITING_LOAN_PAYOUT_OK):
            raise ValueError("no payout is waiting")
        return self._emit(v, self.farmer_said(v, words, "farmer said no", channel, "no"),
                          ("payout_held", "agent", {"why": "farmer said no at the slip", "cafe_told": True}),
                          self._say(v, MSG.at(v.lang).payout_held()))

    def cancel_sale(self, case_id: str) -> CaseView:
        """Undo, until the truck is loaded. The buyer is refunded if he had paid in, the truck is released, and
        the farmer is back at his offers. A truck already shared with a neighbour is not unpicked by code: the
        Cafe handles that one by phone."""
        v = self.view(case_id)
        if v.state not in (State.WEIGHING, State.AWAITING_FUNDS, State.SELL_ARRANGING) or not v.chosen:
            raise ValueError("nothing to cancel: the crop is either not sold yet or already loaded")
        if v.state is State.WEIGHING and v.weighing and v.weighing.get("slip"):
            raise ValueError("the crop is cut and weighed; call the JanAI Cafe to stop this sale")
        if v.truck and v.truck.get("shared_with"):
            raise ValueError("this truck is shared with a neighbour; call the JanAI Cafe to cancel")
        bid = next(r for r in v.ranking if r["bid_id"] == v.chosen["bid_id"])
        items: list = []
        if v.funds and v.funds.get("received"):
            items.append(("funds_refunded", "system:settlement", {"amount_paise": v.funds["amount_paise"],
                                                                 "to": f"buyer:{bid['buyer_id']}"}, True))
        if v.truck:
            items.append(("truck_released", "agent", {"booking_id": v.truck.get("booking_id")}, True))
        items += [("sale_cancelled", "farmer", {"bid_id": bid["bid_id"]}), self._say(v, MSG.at(v.lang).sale_cancelled(bid["buyer_name"]))]
        v = self._emit(v, *items)
        if self._offers_expired(v):
            return v  # the other offers are more than two days old: the next step asks buyers again
        who = None if self._from_storage(v) else (v.dues.trader_name if v.dues else None)
        return self._emit(v, self._say(v, MSG.at(v.lang).options(v.ranking, None, None, v.lot.reserve_price_per_qtl, who)),
                          self._plan(v))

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
            State.DRAFT: self._on_draft, State.ASK_TRADER: self._on_ask_trader,
            State.DUES_DISPUTE: self._on_dues_dispute, State.BIDDING: self._on_bidding, State.MATCH_WINDOW: self._on_match,
            State.AWAITING_FARMER: self._on_awaiting_farmer, State.WEIGHING: self._on_weighing,
            State.AWAITING_FUNDS: self._on_awaiting_funds,
            State.SELL_ARRANGING: self._on_sell_arranging,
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
        if v.dues:
            # telling the lender is its own question: he learns the farmer is taking bids, and later the best
            # price. Nobody contacts him before the farmer answers.
            return self._emit(v, ("trader_asked", "agent", {"trader_id": v.dues.trader_id}),
                              self._say(v, MSG.at(v.lang).ask_tell_trader(v.dues.trader_name)),
                              self._plan(v.model_copy(update={"state": State.ASK_TRADER})))
        return self._invite(v, 1)

    def _on_ask_trader(self, v: CaseView) -> CaseView:
        if v.last_look is None:
            v, used = self._use_approval(v, Gate.TELL_TRADER, None)
            v = self._emit(v, *used, ("last_look_answer", "farmer", {"allowed": True}))
        if v.last_look == "allowed" and v.trader_dues is None:
            d = self._trader_dues(v.dues)
            ans = self.sys.trader.confirm_dues(v.case_id, v.dues.trader_id, d.total_paise)
            v = self._emit(v, ("trader_dues_asked", "agent", {"trader_id": v.dues.trader_id, "total_paise": d.total_paise}, True),
                           ("trader_dues_answer", f"trader:{v.dues.trader_id}", ans, True))
            if not ans["agrees"]:
                return self._emit(v, self._say(v, MSG.at(v.lang).dues_dispute(v.dues.trader_name, d.total_paise / 100,
                                                                ans["total_paise"] / 100)), self._plan(v))
            v = self._emit(v, self._say(v, MSG.at(v.lang).trader_agreed(v.dues.trader_name, d.total_paise / 100)))
        return self._invite(v, 1)

    def _on_dues_dispute(self, v: CaseView) -> CaseView:
        if not (v.trader_dues or {}).get("settled"):
            return v  # waiting for the farmer to decide which figure is paid
        return self._invite(v, 1)

    def _terms(self, v: CaseView) -> dict:
        """What every invited buyer is told before he bids. Fixed terms, so nothing is invented at the gate."""
        base = C.MOISTURE_BASE_PCT.get(v.lot.crop)
        return {"pay_before_pickup": True, "weighed_at_farm_gate": True,
                "moisture_base_pct": base, "moisture_cut_per_point": C.MOISTURE_CUT_PER_POINT if base else None,
                "moisture_reject_pct": C.MOISTURE_REJECT_PCT.get(v.lot.crop),
                "moisture_at_listing_pct": v.lot.moisture_pct, "grade": v.lot.grade,
                # the same on every lot. Saying "a last look applies to THIS lot" would tell every buyer that this
                # farmer owes a lender, which is the one thing they are never told. The rule is public; who it
                # applies to is not
                "last_look": {"possible_on_any_lot": True, "beat_by_per_qtl": C.LAST_LOOK_BEAT_PER_QTL},
                "buyer_fee_per_qtl": C.BUYER_FEE_PER_QTL,
                "gate_tolerance": {"weight_pct": C.GATE_TOLERANCE_WEIGHT_PCT * 100,
                                   "moisture_points": C.GATE_TOLERANCE_MOISTURE_POINTS},
                "no_payin_cooldown_days": C.NO_PAYIN_COOLDOWN_DAYS}

    def all_views(self) -> list[CaseView]:
        return [self.view(cid) for cid, _f, _at in self.store.list_cases()]

    def views_of(self, farmer_id: str) -> list[CaseView]:
        return [self.view(cid) for cid, f, _at in self.store.list_cases() if f == farmer_id]

    def standing(self) -> dict[str, dict]:
        """How every buyer has paid so far, read off the case files (domain/records.py)."""
        return records.buyer_standing(self.all_views())

    def _village_load(self, v: CaseView) -> dict | None:
        """Neighbours' lots of the same crop from the same village cluster that are on offer at the same time.
        Buyers are told the size of the load (never who is in it), because a full truck is worth coming for; the
        farmer is told what the truck would cost him if the lots ride together. Each farmer still chooses alone."""
        if not v.lot or self._from_storage(v):
            return None
        lots, qtl = 1, v.lot.quantity_qtl
        for cid, _f, _at in self.store.list_cases():
            if cid == v.case_id:
                continue
            o = self.view(cid)
            if o.lot and o.lot.crop == v.lot.crop and o.lot.village_cluster == v.lot.village_cluster \
                    and not self._from_storage(o) and (
                        o.state in (State.BIDDING, State.MATCH_WINDOW, State.AWAITING_FARMER, State.AWAITING_FUNDS)
                        # a neighbour who has already sold still counts until his truck is loaded
                        or (o.state is State.SELL_ARRANGING and not (o.truck or {}).get("picked_up"))):
                lots, qtl = lots + 1, qtl + o.lot.quantity_qtl
        return {"lots": lots, "quantity_qtl": qtl} if lots > 1 else None

    def _invite(self, v: CaseView, round_no: int, from_storage: bool = False, reauction: bool = False,
                widen: bool = False) -> CaseView:
        # every auction starts at the first ring and may widen once
        radius = C.INVITE_RADIUS_KM * (2 if widen else 1)
        terms = self._terms(v)
        load = None if from_storage else self._village_load(v)
        if load:
            terms["village_load"] = load
        res = self.sys.network.invite(v.case_id, round_no, v.lot.crop, v.lot.quantity_qtl, v.lot.home_mandi, radius,
                                      terms)
        closes = self.clock.now() + timedelta(minutes=getattr(self, "bid_round_minutes", None) or C.BID_ROUND_MINUTES)
        items: list = [("bids_invited", "agent", {"round": round_no, "radius_km": radius, "invited": res["invited"],
                                                  "closes_at": closes.isoformat(), "from_storage": from_storage,
                                                  "reauction": reauction, "terms": terms,
                                                  "reference_source": res["reference_source"]}, True)]
        # a buyer who won a lot and never paid in is not invited for a while: his bid is not put to the farmer
        cooling = records.cooling_off(self.standing(), self.clock.now(), C.NO_PAYIN_COOLDOWN_DAYS)
        for b in res["bids"]:
            if b["buyer_id"] in cooling:
                items.append(("bid_not_invited", "agent", {"buyer_id": b["buyer_id"], "why": "won a lot and did not pay in",
                                                           "cooldown_days": C.NO_PAYIN_COOLDOWN_DAYS}))
                continue
            b = {**b, "distance_km": round(farm_to_mandi_km(v.lot.home_mandi, b["mandi"]), 1)}
            items.append(("bid_received", f"buyer:{b['buyer_id']}", b, True))
        items.append(self._say(v, MSG.at(v.lang).bids_open(len(res["invited"]))))
        v = self._emit(v, *items)
        return self._emit(v, self._plan(v))

    def _rank(self, v: CaseView) -> list[dict]:
        bids = [Bid(b["bid_id"], b["buyer_id"], b["buyer_kind"], b["price_per_qtl"], b["quantity_qtl"],
                    b["distance_km"], b["payment_delay_days"], b["pickup_by_buyer"]) for b in v.bids]
        meta = {b["bid_id"]: b for b in v.bids}
        load, standing = self._village_load(v), self.standing()
        rows = [self._row(v, th, meta[th.bid.bid_id], load) for th in rank_bids(bids, v.lot.crop, v.lot.quantity_qtl)]
        for r in rows:  # how this buyer has paid before, for the farmer's screen. It does not change the order
            st = standing.get(r["buyer_id"])
            r["buyer_standing"] = ({k: st[k] for k in ("won", "paid_on_time", "paid_late", "never_paid")} if st else None)
        return rows

    def _row(self, v: CaseView, th, m: dict, load: dict | None = None) -> dict:
        """One option as the farmer hears it. Ranked by `net_per_qtl` (take-home, which also prices the wait for
        payment and the weighing loss). `cash_paise` is the sale after the truck; `in_hand_paise` is what reaches
        HIM after the lender (or the bank, for a stored crop) is paid first. Both are computed the way settlement
        computes them for the declared quantity, so what he is told at the moment he chooses is what he is paid,
        unless the weighed quantity or the moisture read at pickup differ, and then the slip says by how much."""
        qty = min(th.bid.quantity_qtl, v.lot.quantity_qtl)
        gross = _paise(th.bid.price_per_qtl * qty)
        truck = 0 if th.bid.pickup_by_buyer else _whole_rupees_paise(th.transport_per_qtl * qty)
        cash = gross - truck - _paise(th.commission_per_qtl * qty)
        reserve = v.lot.reserve_price_per_qtl
        d = self._dues_for_settlement(v)
        owed = d.total_paise if d else 0
        first = min(owed, cash)  # the lender, or the bank for a stored crop
        left = cash - first
        after_loan_owed = int((v.loan or {}).get("trader_still_owed_paise") or 0) if self._from_storage(v) else 0
        after_loan = min(after_loan_owed, left)
        to_bank = first if d and d.trader_id == "lender" else 0
        return {"bid_id": th.bid.bid_id, "buyer_id": th.bid.buyer_id, "buyer_name": m["buyer_name"],
                "buyer_kind": m["buyer_kind"], "mandi": m["mandi"], "price_per_qtl": th.bid.price_per_qtl,
                "quantity_qtl": qty, "net_per_qtl": round(th.net_per_qtl, 2), "cash_paise": cash,
                "truck_paise": truck, "to_bank_paise": to_bank, "to_trader_paise": first - to_bank + after_loan,
                "in_hand_paise": left - after_loan, "dues_left_paise": (owed - first) + (after_loan_owed - after_loan),
                "cash_per_qtl": round(cash / 100 / qty, 2), "below_reserve": bool(reserve and th.bid.price_per_qtl < reserve),
                "deductions": th.deductions, "payment_delay_days": th.bid.payment_delay_days,
                "pickup_by_buyer": th.bid.pickup_by_buyer, "distance_km": th.bid.distance_km,
                # what the truck costs him less if the village load rides together to this buyer. Not in the figure
                # he is told: that stays the solo truck, so a shared truck can only ever pay him more than he heard
                "shared_truck_gain_paise": (0 if th.bid.pickup_by_buyer or not load else _whole_rupees_paise(
                    shared_truck_saving_per_qtl(th.bid.distance_km, qty, load["quantity_qtl"]) * qty)),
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
            if th.net_per_qtl >= best["net_per_qtl"] + C.LAST_LOOK_BEAT_PER_QTL:
                return price
            price += 5
        return price

    def _on_bidding(self, v: CaseView) -> CaseView:
        if self.clock.now() < v.bid_round_closes_at:
            return v
        if len(v.bids) < C.MIN_BIDS_TO_RANK:
            last = [e for e in v.events if e.type == "bids_invited"][-1].data
            if last["radius_km"] <= C.INVITE_RADIUS_KM:  # widen once per auction
                v = self._emit(v, self._say(v, MSG.at(v.lang).widened()))
                return self._invite(v, v.invite_round + 1, from_storage=last.get("from_storage", False), widen=True)
            return self._stop(v, "not enough buyers bid, even after widening the radius")
        ranking = self._rank(v)
        # an offer that is less than the truck to carry the lot leaves him nothing: settlement refuses such a sale
        # (domain/settlement.py), and before this check he was offered "Rs 0 in your hand", said yes, the buyer paid,
        # the crop was loaded, and only then did the case stop. Such offers are never put to him; when every offer is
        # one, he is told so while the crop is still with him
        payable = [r for r in ranking if r["cash_paise"] > 0]
        if not payable:
            v = self._emit(v, ("ranked", "agent", {"ranking": ranking}))
            q = MSG.qtl(v.lot.quantity_qtl)
            v = self._emit(v, self._say(v, MSG._pair(v.lang, "seller_truck_over_sale", qty=q)))
            return self._stop(v, "every offer is less than the truck costs to carry this lot")
        ranking = payable
        v = self._emit(v, ("ranked", "agent", {"ranking": ranking}))
        v = self._log_quote_gap(v, ranking)
        if self.on_round_close is not None:
            v = self.on_round_close(self, v)  # may add a revised bid and a new ranking (F2); v.ranking is the latest
        if v.dues and v.last_look == "allowed" and v.match is None and not self._from_storage(v):
            best = v.ranking[0]
            match_price = self._match_price(v, best)
            closes = self.clock.now() + timedelta(minutes=C.MATCH_WINDOW_MINUTES)
            v = self._emit(v, ("match_offered", "agent", {"trader_id": v.dues.trader_id, "best_price": match_price,
                                                          "best_bid_price": best["price_per_qtl"],
                                                          "closes_at": closes.isoformat()}, True))
            # the simulated trader's own opening quote: the farmer's stated minimum if he gave one, else the
            # usual tied-sale discount (C.TIED_SALE_DISCOUNT)
            ans = self.sys.trader.last_look(v.case_id, v.dues.trader_id, match_price,
                                            v.lot.trader_quote_per_qtl or v.lot.reserve_price_per_qtl
                                            or best["price_per_qtl"] * (1 - C.TIED_SALE_DISCOUNT))
            return self._emit(v, ("match_answer", f"trader:{v.dues.trader_id}", ans, True))
        return self._present(v)

    def _log_quote_gap(self, v: CaseView, ranking: list[dict]) -> CaseView:
        """If the farmer said what his lender quoted, log it beside the best bid, both as take-home at the home
        mandi. A real quote against real bids is the measurement of the tied-sale gap that no public dataset
        has; in this prototype the bids are simulated, and the event says so."""
        q = v.lot.trader_quote_per_qtl
        if not q or not ranking or self._from_storage(v):
            return v
        km = farm_to_mandi_km(v.lot.home_mandi, v.lot.home_mandi)
        quote_net = take_home(Bid("q", "t", "trader", q, v.lot.quantity_qtl, km, 0), v.lot.crop, v.lot.quantity_qtl).net_per_qtl
        best = ranking[0]
        return self._emit(v, ("quote_gap_logged", "agent", {
            "trader_quote_per_qtl": q, "trader_quote_take_home_per_qtl": round(quote_net, 2),
            "best_bid_per_qtl": best["price_per_qtl"], "best_take_home_per_qtl": best["net_per_qtl"],
            "gap_per_qtl": round(best["net_per_qtl"] - quote_net, 2), "bids_simulated": True}))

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
                                   {"buyer_name": f"{t.trader_name} (raised his price)", "buyer_kind": "trader",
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
        who = None if self._from_storage(v) else (v.dues.trader_name if v.dues else None)
        said = MSG.at(v.lang).options(ranking, rec_d if fr else None, matched_by, reserve, who)
        load = self._village_load(v)
        with_truck = max(ranking[:3], key=lambda r: r.get("shared_truck_gain_paise", 0), default=None)
        if load and with_truck and with_truck.get("shared_truck_gain_paise"):
            rec_d["village_load"] = {**load, "shared_truck_gain_paise": with_truck["shared_truck_gain_paise"],
                                     "truck_paise": with_truck["truck_paise"], "buyer_name": with_truck["buyer_name"]}
            extra = MSG.at(v.lang).village_load(load["lots"] - 1, with_truck["shared_truck_gain_paise"] / 100, with_truck["buyer_name"])
            said = (said[0] + " " + extra[0], said[1] + " " + extra[1])
        gap = next((e.data for e in reversed(v.events) if e.type == "quote_gap_logged"), None)
        if gap and not self._from_storage(v):
            rec_d["trader_quote"] = gap
            if gap["gap_per_qtl"] <= 0 and not matched_by:
                # the floor against a thin or rigged round: if no offer beats what his own trader quoted, say so
                w = MSG.at(v.lang).quote_is_better(gap["trader_quote_per_qtl"])
                said = (said[0] + " " + w[0], said[1] + " " + w[1])
        if dues_check and not dues_check["covers"]:
            w = MSG.at(v.lang).dues_not_covered(v.dues.trader_name if v.dues and not self._from_storage(v) else "the bank",
                                     dues_check["dues_paise"] / 100, dues_check["carried_forward_paise"] / 100)
            said = (w[0] + " " + said[0], w[1] + " " + said[1])
        return self._emit(v, ("options_presented", "agent", {"recommendation": rec_d}),
                          self._say(v, said), self._plan(
                              v.model_copy(update={"state": State.AWAITING_FARMER})))

    def _on_awaiting_farmer(self, v: CaseView) -> CaseView:
        if not v.chosen:
            if self._offers_expired(v):
                v = self._emit(v, ("offers_expired", "agent", {"closed_at": v.bid_round_closes_at.isoformat(),
                                                               "valid_hours": C.BID_VALID_HOURS}),
                               self._say(v, MSG.at(v.lang).offers_expired()))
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
        if getattr(self, "weigh_first", False):
            # weigh first: no money is asked on the farmer's estimate. The buyer, or a man he sends, comes to the field
            # on harvest day; the crop is cut only once he is there, weighed at the weighbridge with both present, and
            # the total is fixed on the net weight both of them type from the slip (_on_weighing)
            est = float(bid["quantity_qtl"])
            arrive_by = self.clock.now() + self._arrive_lead()
            said = MSG.at(v.lang).harvest_scheduled(bid["buyer_name"], bid["price_per_qtl"],
                                                    _paise(bid["price_per_qtl"] * est) / 100,
                                                    self._arrive_lead().total_seconds() / 60)
            return self._emit(v, ("harvest_scheduled", "agent", {
                "bid_id": bid["bid_id"], "buyer_id": bid["buyer_id"], "buyer_name": bid["buyer_name"],
                "price_per_qtl": bid["price_per_qtl"], "estimated_qtl": est,
                "estimated_gross_paise": _paise(bid["price_per_qtl"] * est), "arrive_by": arrive_by.isoformat()}),
                self._say(v, said), self._sms(v, said), self._plan(v.model_copy(update={"state": State.WEIGHING})))
        return self._request_funds(v, bid, float(bid["quantity_qtl"]))

    def _request_funds(self, v: CaseView, bid: dict, qty: float, first: tuple = ()) -> CaseView:
        """Ask the buyer for the sale money: on the bid quantity, or (weigh first) on the net weight both agreed. No
        truck yet: the money has to be in settlement first. A lender who matched pays in the sale less the dues he is
        netting off."""
        gross = _paise(bid["price_per_qtl"] * qty)
        netted = bid["to_trader_paise"] if bid.get("is_match") else 0
        due = self.clock.now() + timedelta(days=float(bid["payment_delay_days"]))
        # prototype only (BELE_SIM_PAYIN_SECONDS): a SIMULATED buyer's money arrives after that many seconds instead of
        # on his promised day, so a person trying the app alone sees the pay-in and the truck. A registered buyer's
        # day is never touched: his money is what he pays in himself.
        quick = getattr(self, "sim_payin_seconds", None)
        simulated = any(e.type == "bid_received" and e.simulated and e.data.get("bid_id") == bid["bid_id"] for e in v.events)
        if quick and simulated:
            due = self.clock.now() + timedelta(seconds=float(quick))
        elif not simulated and not bid.get("is_match") and float(bid["payment_delay_days"]) == 0 \
                and getattr(self, "funds_gate", None) is not None:  # deal lock: his pay-in is his own to make
            # a person who pays "the same day" gets time to do it (prototype: BELE_PAYIN_GRACE_MINUTES)
            grace = getattr(self, "payin_grace_minutes", None)
            due = self.clock.now() + (timedelta(minutes=float(grace)) if grace else timedelta(hours=C.SAME_DAY_PAYIN_HOURS))
        weighed = v.weighing is not None and v.weighing.get("agreed_qtl") is not None
        said = (MSG.at(v.lang).weight_agreed(qty, (gross - netted) / 100, bid["buyer_name"]) if weighed
                else MSG.at(v.lang).sale_agreed(bid["buyer_name"], bid["payment_delay_days"]))
        return self._emit(v, *first, ("funds_requested", "agent", {"bid_id": bid["bid_id"], "buyer_id": bid["buyer_id"],
                                                           "amount_paise": gross - netted, "netted_dues_paise": netted,
                                                           "gross_paise": gross, "due_at": due.isoformat(),
                                                           # weigh first only, so a sale without it is unchanged byte for byte
                                                           **({"quantity_qtl": qty, "on_weight": True} if weighed else {})},
                           True),
                          self._say(v, said), self._sms(v, said),
                          self._plan(v.model_copy(update={"state": State.AWAITING_FUNDS})))

    def _arrive_lead(self) -> timedelta:
        """How long the buyer has to be at the field after the farmer's yes. Prototype only
        (BELE_HARVEST_ARRIVE_MINUTES): a short window, so a person trying the app alone sees the no-show path."""
        quick = getattr(self, "harvest_arrive_minutes", None)
        return timedelta(minutes=float(quick)) if quick else timedelta(hours=C.HARVEST_ARRIVE_HOURS)

    def _simulated_bid(self, v: CaseView, bid: dict) -> bool:
        return any(e.type == "bid_received" and e.simulated and e.data.get("bid_id") == bid["bid_id"] for e in v.events)

    def _on_weighing(self, v: CaseView) -> CaseView:
        """Weigh first. Nothing is cut until the buyer (or his man) is at the field and both have tapped "here". They
        load together and go to the weighbridge together; each types the net weight from the slip into his own phone.
        Only when the two agree is the total fixed (rate x net weight) and the money asked. A buyer who does not come
        by `arrive_by` loses his deposit to the farmer (deal lock) and the farmer hears the next offers; his crop is
        still standing. A simulated buyer comes when the farmer says he is at the field, and types the slip's weight."""
        w = v.weighing
        bid = next(r for r in v.ranking if r["bid_id"] == v.chosen["bid_id"])
        sim = self._simulated_bid(v, bid) or bool(bid.get("is_match"))
        here = w["here"]
        if "buyer" not in here:
            if sim and "farmer" in here:
                v = self._emit(v, ("arrived", f"buyer:{bid['buyer_id']}", {"who": "buyer", "rep_name": None,
                                                                          "rep_phone": None}, True),
                               self._say(v, MSG.at(v.lang).buyer_here(bid["buyer_name"])))
                return v
            if self.clock.now() >= datetime.fromisoformat(w["arrive_by"]):
                return self._recover_buyer(v, bid, "the buyer did not come for the harvest", what="buyer_no_show",
                                           said=MSG.at(v.lang).buyer_no_show(bid["buyer_name"]))
            return v
        if "farmer" not in here:
            return v
        if w["slip"] is None:
            slip = self.sys.transport.weighbridge(v.case_id, float(w["estimated_qtl"]))
            return self._emit(v, ("weighbridge_slip", "system:weighbridge", slip, True),
                              self._say(v, MSG.at(v.lang).slip_ready()))
        entries = w["entries"]
        if sim and "buyer" not in entries:
            return self._emit(v, ("weight_entered", f"buyer:{bid['buyer_id']}",
                                  {"who": "buyer", "net_qtl": float(w["slip"]["net_qtl"])}, True))
        if "buyer" not in entries or "farmer" not in entries:
            return v
        a, b = entries["farmer"], entries["buyer"]
        if abs(a - b) > C.WEIGHT_MATCH_QTL + 1e-9:
            return self._emit(v, ("weight_mismatch", "agent", {"farmer_qtl": a, "buyer_qtl": b}),
                              self._say(v, MSG.at(v.lang).weight_mismatch(a, b)))
        net = round(min(a, b), 2)
        v = self._emit(v, ("weight_agreed", "agent", {"net_qtl": net, "slip_no": (w["slip"] or {}).get("slip_no"),
                                                     "estimated_qtl": w["estimated_qtl"]}))
        return self._request_funds(v, bid, net)

    def weigh_here(self, case_id: str, who: str, rep_name: str | None = None, rep_phone: str | None = None) -> CaseView:
        """Weigh first: the farmer, or the buyer (or the man he sent), says he is at the field."""
        v = self.view(case_id)
        if v.state is not State.WEIGHING or v.weighing is None:
            raise ValueError("there is no harvest waiting on this lot")
        if who not in ("farmer", "buyer"):
            raise ValueError("who: farmer or buyer")
        if who in v.weighing["here"]:
            return v
        bid = next(r for r in v.ranking if r["bid_id"] == v.chosen["bid_id"])
        actor = "farmer" if who == "farmer" else f"buyer:{bid['buyer_id']}"
        items: list = [("arrived", actor, {"who": who, "rep_name": rep_name, "rep_phone": rep_phone})]
        if who == "buyer":
            items.append(self._say(v, MSG.at(v.lang).buyer_here(rep_name or bid["buyer_name"])))
        return self._emit(v, *items)

    def weigh_enter(self, case_id: str, who: str, net_qtl: float) -> CaseView:
        """Weigh first: one side types the net weight printed on the weighbridge slip."""
        v = self.view(case_id)
        if v.state is not State.WEIGHING or v.weighing is None:
            raise ValueError("there is no weighing waiting on this lot")
        w = v.weighing
        if "farmer" not in w["here"] or "buyer" not in w["here"]:
            raise ValueError("both of you have to be at the field first: nothing is cut or weighed before that")
        if w["slip"] is None:
            raise ValueError("the lorry has not been weighed yet")
        if who in w["entries"]:
            raise ValueError("your weight is already in; waiting for the other side")
        if not (0 < float(net_qtl) <= float(w["estimated_qtl"]) * 3):
            raise ValueError("type the net weight from the slip, in quintals")
        bid = next(r for r in v.ranking if r["bid_id"] == v.chosen["bid_id"])
        actor = "farmer" if who == "farmer" else f"buyer:{bid['buyer_id']}"
        return self._emit(v, ("weight_entered", actor, {"who": who, "net_qtl": round(float(net_qtl), 2)}))

    @staticmethod
    def _sms(v: CaseView, pair: tuple[str, str]) -> tuple[str, str, dict, bool]:
        """A written copy of every commitment, to the farmer's registered number. Voice is for understanding,
        the written slip is what he can show someone. The SMS gateway is simulated."""
        return ("receipt_sent", "system:sms", {"to": "farmer", **line_payload(v.lang, MSG.names(pair[0], v.lang), pair[1])},
                True)

    def _on_awaiting_funds(self, v: CaseView) -> CaseView:
        """Money before the truck. The crop stays on the farm until the buyer's payment is in settlement. If it
        is not there on the day he promised: one reminder at each PAYMENT_CHASE_HOURS mark, then his bid is
        dropped and the farmer hears the remaining offers."""
        bid = next(r for r in v.ranking if r["bid_id"] == v.chosen["bid_id"])
        due = datetime.fromisoformat(v.funds["due_at"])
        k = v.payment_chases  # check k: on the due day (k=0), then at each reminder hour
        # set only by the deal level (levels/deal, BELE_DEAL_LOCK=1): a registered buyer's pay-in is what he paid into
        # the sale's account, never the simulator's; once it is in, the case moves at once. None: as before
        gate = getattr(self, "funds_gate", None)
        res = gate(v, bid, k) if gate is not None else None
        if res is not None and res.get("view") is not None:
            return res["view"]  # deal level, a lot of more than one truck: it moved a load (truck, pickup, delivery)
        if res is not None and res.get("due_at"):
            due, k = datetime.fromisoformat(res["due_at"]), int(res["chases"])  # deal level: the load due now
        if not (res and res["paid"]) and self.clock.now() < due + timedelta(hours=C.PAYMENT_CHASE_HOURS[k - 1] if k else 0):
            return v
        if res is None:
            res = self.sys.network.pay(v.case_id, bid["bid_id"], int(v.funds["amount_paise"]), k)
        if not res["paid"]:
            if k >= len(C.PAYMENT_CHASE_HOURS):
                return self._recover_buyer(v, bid, "the buyer did not pay in", what="buyer_no_funds",
                                           said=MSG.at(v.lang).buyer_did_not_pay(bid["buyer_name"]))
            n = k + 1
            nxt = due + timedelta(hours=C.PAYMENT_CHASE_HOURS[n - 1])
            items: list = [("payment_chased", "agent", {"n": n, "after_hours": C.PAYMENT_CHASE_HOURS[n - 1],
                                                        "next_check_at": nxt.isoformat()}, True),
                           self._say(v, MSG.at(v.lang).payment_chased(n, C.PAYMENT_CHASE_HOURS[n - 1]))]
            if k == 0:
                items.insert(0, ("recovery", "agent", {"what": "payment_late"}))
            return self._emit(v, *items)
        attempt = sum(1 for e in v.events if e.type == "recovery")
        v = self._emit(v, ("funds_received", f"buyer:{bid['buyer_id']}", {"utr": res["utr"],
                                                                         "amount_paise": int(v.funds["amount_paise"])}, True),
                       *(() if self._agreed_qtl(v) is not None else (self._say(v, MSG.at(v.lang).funds_in(bid["buyer_name"])),)))
        if bid["pickup_by_buyer"]:
            wf = self._agreed_qtl(v) is not None  # weigh first: his lorry is loaded and weighed already; it leaves now
            pickup_at = self.clock.now() + (timedelta(0) if wf else self._pickup_lead())
            return self._emit(v, ("truck_booked", "system:buyer", {"booking_id": "BUYER-PICKUP", "vehicle": "buyer's own truck",
                                                                   "transport_paise": 0, "shared_with": [],
                                                                   "pickup_at": pickup_at.isoformat()}, True),
                              self._say(v, MSG.at(v.lang).truck_leaves() if wf
                                        else MSG.at(v.lang).truck_booked("buyer's own truck", 0, pickup_at)))
        return self._book_truck(v, bid, attempt)

    def _book_truck(self, v: CaseView, bid: dict, attempt: int) -> CaseView:
        """Book a truck for the next loading slot. Neighbours' lots from the same village cluster going to the
        same mandi and still waiting for that slot share it; the trip cost is split again by weight for every
        lot on the truck, so the lot that booked first is not left paying for the whole trip."""
        agreed = self._agreed_qtl(v)
        qty = agreed if agreed is not None else bid["quantity_qtl"]
        legs = [LotLeg(v.case_id, v.lot.village_cluster, bid["mandi"], qty, bid["distance_km"])]
        others: list[CaseView] = []
        # weigh first: the lorry was loaded at the field and weighed already; no neighbour can join it now
        for cid, _f, _at in ([] if agreed is not None else self.store.list_cases()):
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
        pickup_at = self.clock.now() + (timedelta(0) if agreed is not None else self._pickup_lead())
        joined = next((o for o in others if o.case_id in shared), None)
        if joined is not None:  # ride the neighbour's truck at its slot
            tb = {**tb, "booking_id": joined.truck["booking_id"]}
            pickup_at = datetime.fromisoformat(joined.truck["pickup_at"])
            if joined.truck.get("transporter_id"):
                # a registered transporter already accepted that booking: the lot that joins rides with him
                tb.update({k: joined.truck[k] for k in ("transporter_id", "transporter_name", "vehicle")})
        for o in others:
            if o.case_id in shared:
                self._emit(o, ("truck_shared", "agent", {"transport_paise": cost(o.case_id), "shared_with": mates(o.case_id),
                                                         "joined_by": v.case_id}))
        data = {**tb, "transport_paise": cost(v.case_id), "shared_with": shared, "distance_km": bid["distance_km"],
                "pickup_at": pickup_at.isoformat()}
        return self._emit(v, ("truck_booked", "system:transport", data, True),
                          self._say(v, MSG.at(v.lang).truck_leaves() if agreed is not None
                                    else MSG.at(v.lang).truck_booked(tb["vehicle"], len(shared), pickup_at)))

    @staticmethod
    def _agreed_qtl(v: CaseView) -> float | None:
        """Weigh first: the net weight both sides typed from the weighbridge slip, once they agreed. None otherwise."""
        return None if v.weighing is None else v.weighing.get("agreed_qtl")

    def _recover_buyer(self, v: CaseView, bid: dict, reason: str, what: str = "buyer_backout",
                       said: tuple[str, str] | None = None) -> CaseView:
        gone = getattr(self, "on_buyer_gone", None)  # set only by the deal level: his earnest deposit goes to the farmer
        if gone is not None:
            v = gone(self, v, bid, what)
        v = self._emit(v, ("recovery", "agent", {"what": what, "bid_id": bid["bid_id"], "reason": reason}),
                       ("bid_withdrawn", f"buyer:{bid['buyer_id']}", {"bid_id": bid["bid_id"]}, True))
        if v.recovery_attempts >= C.MAX_RECOVERY_ATTEMPTS:
            return self._stop(v, f"{v.recovery_attempts} recoveries failed")
        remaining = [r for r in v.ranking if r["bid_id"] != bid["bid_id"]]
        if not remaining:
            return self._stop(v, "every bidder backed out")
        v = self._emit(v, ("ranked", "agent", {"ranking": remaining}),
                       ("back_to_farmer", "agent", {"why": reason}),
                       self._say(v, said or MSG.at(v.lang).buyer_backed_out(bid["buyer_name"])))
        if self._offers_expired(v):
            return v  # the remaining offers are stale: the next step asks buyers again and says so
        if self.on_buyer_recovery is not None:
            v = self.on_buyer_recovery(self, v, bid)  # the standby is put to the farmer (F3); his yes is still needed
        who = None if self._from_storage(v) else (v.dues.trader_name if v.dues else None)
        return self._emit(v, self._say(v, MSG.at(v.lang).options(remaining, None, None, v.lot.reserve_price_per_qtl, who)))

    def _on_sell_arranging(self, v: CaseView) -> CaseView:
        gate = getattr(self, "truck_gate", None)  # set only by the held-payments level (levels/escrow); None elsewhere
        if gate is not None and v.truck.get("transporter_id"):
            g = gate(v)  # None: carry on as before; "wait": his pickup proof is not in yet; a view: the no-show path ran
            if g is not None:
                return v if g == "wait" else g
        early = getattr(self, "loads_on_proof", None)  # prototype: a registered transporter's pickup proof loads it now
        if v.truck.get("pickup_at") and self.clock.now() < datetime.fromisoformat(v.truck["pickup_at"]) \
                and not (early is not None and early(v)):
            return v  # waiting for the loading slot; neighbours may still join the truck
        if v.truck["booking_id"] != "BUYER-PICKUP":
            st = self.sys.transport.status(v.case_id, v.truck["booking_id"])
            if not st["ok"]:
                if v.truck.get("transporter_id"):
                    # the truck a registered transporter holds is cancelled: every lot on that booking loses it
                    return self._cancel_booking(v.truck["booking_id"], st, "system:transport", True, first=v.case_id)
                v = self._truck_cancelled(v, st, "system:transport", True)
                return self._rebook(v)
        bid = next(r for r in v.ranking if r["bid_id"] == v.chosen["bid_id"])
        agreed = self._agreed_qtl(v)
        if agreed is not None:
            # weigh first: the weight is the one both typed from the weighbridge slip and the buyer paid on; quality and
            # cuts were agreed at the field visit. Nothing is weighed again and nothing is cut at a gate later
            return self._emit(v, ("picked_up", "system:transport", {
                "weighment_qtl": agreed, "declared_qtl": v.weighing["estimated_qtl"], "moisture_pct": None,
                "moisture_base_pct": None, "moisture_cut_pct": 0.0,
                "where": "weighbridge, net weight typed by both farmer and buyer",
                "slip_no": (v.weighing.get("slip") or {}).get("slip_no"), "sample_id": f"S-{v.case_id}"}, True))
        # weighed and metered at the farm gate, before loading, in front of the farmer: this reading, not a
        # claim made later at the buyer's gate, decides the slip
        declared = bid["quantity_qtl"]
        w = self.sys.transport.weigh(v.case_id, v.lot.crop, declared, v.lot.moisture_pct)
        base, reject = C.MOISTURE_BASE_PCT.get(v.lot.crop), C.MOISTURE_REJECT_PCT.get(v.lot.crop)
        m = w.get("moisture_pct")
        if m is not None and reject is not None and m > reject:
            return self._not_loaded(v, bid, w, f"moisture read {m:g}% at pickup, above the {reject:g}% limit; "
                                               f"dry the crop and list it again")
        if w["weighed_qtl"] < declared * (1 - C.WEIGH_TOLERANCE_PCT):
            return self._not_loaded(v, bid, w, f"weighed {w['weighed_qtl']:g} quintal against {declared:g} said; "
                                               f"the lot has to be listed again with the weighed quantity")
        cut = round(max(0.0, m - base) * C.MOISTURE_CUT_PER_POINT, 4) if (m is not None and base is not None) else 0.0
        return self._emit(v, ("picked_up", "system:transport", {
            "weighment_qtl": min(w["weighed_qtl"], declared), "declared_qtl": declared, "moisture_pct": m,
            "moisture_base_pct": base, "moisture_cut_pct": cut, "where": w["where"],
            # a sample drawn and sealed at loading, in front of the farmer: the referee if the buyer's gate disagrees
            "sample_id": f"S-{v.case_id}"}, True))

    def _pickup_lead(self) -> timedelta:
        """How long after booking the truck loads. Prototype only (BELE_PICKUP_LEAD_MINUTES): a short lead, so a
        person trying the app alone sees the weighing and the slip in a minute or two. Unset: PICKUP_LEAD_HOURS."""
        quick = getattr(self, "pickup_lead_minutes", None)
        return timedelta(minutes=float(quick)) if quick else timedelta(hours=C.PICKUP_LEAD_HOURS)

    def _truck_cancelled(self, v: CaseView, st: dict, actor: str, simulated: bool) -> CaseView:
        """One recovery path for a cancelled truck, whoever cancelled it (the simulated transporter, an injected
        failure, or a registered transporter): the recovery and the cancellation go on the case file."""
        return self._emit(v, ("recovery", "agent", {"what": "truck_cancel", "reason": st["reason"]}),
                          ("truck_cancelled", actor, st, simulated))

    def _rebook(self, v: CaseView) -> CaseView:
        """After a cancelled truck: stop if recoveries ran out, else book the next truck (the standby simulated
        transporter) and tell the farmer with the existing truck_rebooked line."""
        if v.recovery_attempts >= C.MAX_RECOVERY_ATTEMPTS:
            return self._stop(v, "trucks kept cancelling")
        bid = next(r for r in v.ranking if r["bid_id"] == v.chosen["bid_id"])
        v = self._book_truck(v, bid, v.recovery_attempts)
        return self._emit(v, self._say(v, MSG.at(v.lang).truck_rebooked()))

    def on_booking(self, booking_id: str) -> list[CaseView]:
        """Every lot whose live truck is this booking: money in, not yet loaded."""
        out = []
        for cid, _f, _at in self.store.list_cases():
            o = self.view(cid)
            if o.state is State.SELL_ARRANGING and o.truck and o.truck.get("booking_id") == booking_id \
                    and not o.truck.get("picked_up"):
                out.append(o)
        return out

    def accept_truck(self, booking_id: str, transporter: dict) -> list[CaseView]:
        """A registered transporter takes a booking the standby simulated transporter held. Recorded on every lot
        that shares the booking (a village load is one truck)."""
        data = {"booking_id": booking_id, "transporter_id": transporter["transporter_id"],
                "transporter_name": transporter["name"], "vehicle": transporter["vehicle"]}
        return [self._emit(o, ("truck_accepted", f"transporter:{transporter['transporter_id']}", data, False))
                for o in self.on_booking(booking_id)]

    def transporter_cancel(self, booking_id: str, transporter_id: str) -> list[CaseView]:
        """The registered transporter who holds this booking cancels it before loading: the same recovery and rebook
        path as a cancelled simulated truck, for every lot on it."""
        st = {"ok": False, "reason": "truck cancelled by the registered transporter", "booking_id": booking_id}
        return self._cancel_booking(booking_id, st, f"transporter:{transporter_id}", False)

    def buyer_cancel(self, case_id: str, charge_paise: int, said: tuple[str, str]) -> CaseView:
        """The chosen buyer backs out after paying in, before loading (levels/escrow). `charge_paise` is computed by
        that level's rule (zero unless a registered transporter had accepted the truck): the transporter keeps it
        from the freight advance and the buyer is refunded his pay-in less it. Then the ordinary buyer recovery puts
        the remaining offers to the farmer. A truck shared with a neighbour is not unpicked by code."""
        v = self.view(case_id)
        if v.state is not State.SELL_ARRANGING or not v.chosen or not v.truck or v.truck.get("picked_up") \
                or not (v.funds and v.funds.get("received")):
            raise ValueError("nothing to cancel: the money is not in, or the crop is already loaded")
        if v.truck.get("shared_with"):
            raise ValueError("this truck is shared with a neighbour; call the JanAI Cafe to cancel")
        bid = next(r for r in v.ranking if r["bid_id"] == v.chosen["bid_id"])
        paid = int(v.funds["amount_paise"])
        charge = max(0, min(int(charge_paise), int(v.truck.get("transport_paise", 0)), paid))
        v = self._emit(v, ("buyer_cancelled", f"buyer:{bid['buyer_id']}", {"bid_id": bid["bid_id"],
                                                                          "booking_id": v.truck.get("booking_id"),
                                                                          "charge_paise": charge}),
                       ("truck_released", "agent", {"booking_id": v.truck.get("booking_id")}, True),
                       ("funds_refunded", "system:settlement", {"amount_paise": paid - charge, "charge_paise": charge,
                                                                "to": f"buyer:{bid['buyer_id']}"}, True))
        return self._recover_buyer(v, bid, "the buyer cancelled after paying in", what="buyer_cancel", said=said)

    def _cancel_booking(self, booking_id: str, st: dict, actor: str, simulated: bool,
                        first: str | None = None) -> CaseView | list[CaseView]:
        """Cancel one booking on every lot that shares it, then rebook each. All are cancelled before any is
        rebooked, so a rebooked lot cannot join the truck that was just cancelled. `first` (the lot whose step found
        the cancellation) is returned on its own, as a step returns its case."""
        lots = self.on_booking(booking_id)
        lots.sort(key=lambda o: o.case_id != first)
        cancelled = [self._truck_cancelled(o, st, actor, simulated) for o in lots]
        out = [self._rebook(self.view(o.case_id)) for o in cancelled]
        if first is not None:
            return next(o for o in out if o.case_id == first)
        return out

    def _not_loaded(self, v: CaseView, bid: dict, w: dict, reason: str) -> CaseView:
        """The reading at the farm gate is outside what was sold. Nothing is loaded, the buyer gets his money
        back, and the farmer keeps his crop. Stops and hands to the Cafe: the lot must be listed again."""
        v = self._emit(v, ("pickup_refused", "system:transport", {**w, "reason": reason}, True),
                       ("funds_refunded", "system:settlement", {"amount_paise": v.funds["amount_paise"],
                                                               "to": f"buyer:{bid['buyer_id']}"}, True))
        return self._stop(v, reason)

    def _on_settling(self, v: CaseView) -> CaseView:
        bid = next(r for r in v.ranking if r["bid_id"] == v.chosen["bid_id"])
        pk = v.pickup or {"weighment_qtl": bid["quantity_qtl"], "moisture_cut_pct": 0.0}
        qty, cut = pk["weighment_qtl"], pk.get("moisture_cut_pct") or 0.0
        claim_items: list = []
        if not bid.get("is_match"):
            # the buyer may claim a bigger cut at his own gate. It is recorded and goes to the Cafe as a dispute;
            # it does not change the slip, which rests on the farm-gate reading and the table he bid under
            c = self.sys.network.delivery_claim(v.case_id, bid["bid_id"])
            if c.get("claim"):
                # inside the tolerance buyers agreed to before bidding, the farm-gate reading simply stands. Outside
                # it, the sealed sample goes to the yard laboratory through the Cafe. Either way the slip pays on the
                # farm-gate reading: a claim made after the truck has left cannot hold the farmer's money
                tol = C.GATE_TOLERANCE_WEIGHT_PCT + C.GATE_TOLERANCE_MOISTURE_POINTS * C.MOISTURE_CUT_PER_POINT
                beyond = (c.get("claimed_cut_pct") or 0.0) - cut > tol
                claim_items = [("recovery", "agent", {"what": "quality_claim"}),
                               ("quality_claim", f"buyer:{bid['buyer_id']}", {
                                   **c, "allowed_cut_pct": cut, "applied": False, "sent_to_cafe": True,
                                   "tolerance_cut_pct": round(tol, 4), "within_tolerance": not beyond,
                                   "referred_to_lab": beyond, "sample_id": (v.pickup or {}).get("sample_id")}, True)]
        dues = self._dues_for_settlement(v)
        path = Path.MATCH if bid.get("is_match") else Path.RELEASE
        declared_gross = _paise(bid["price_per_qtl"] * bid["quantity_qtl"])
        try:
            # partial clearance is allowed because the farmer heard the shortfall before choosing (options step)
            s = settle(path=path, buyer_id=bid["buyer_id"], price_per_qtl_paise=_paise(bid["price_per_qtl"] * (1 - cut)),
                       quantity_qtl=qty, transport_paise=v.truck.get("transport_paise", 0), dues=dues,
                       allow_partial_dues=True, whole_rupees=True)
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
        disputed = (v.dues.disputed_rupees if v.dues and not from_storage else 0.0)
        slip = MSG.at(v.lang).settlement_slip(s.gross_paise / 100, who, tr / 100,
                                   v.truck.get("transport_paise", 0) / 100, farmer / 100,
                                   loan=from_storage and tr > 0,
                                   dues_total=(dues.total_paise / 100) if dues else 0.0,
                                   still_owed=carried / 100,
                                   trader_after_loan=(v.dues.trader_name if leftover_paid or leftover_owed else None),
                                   trader_after_loan_paid=leftover_paid / 100,
                                   trader_after_loan_owed=leftover_owed / 100,
                                   weighed_qtl=qty, declared_qtl=bid["quantity_qtl"], moisture_pct=pk.get("moisture_pct"),
                                   moisture_cut_pct=cut, told_in_hand=bid.get("in_hand_paise", farmer) / 100,
                                   disputed=disputed, claim=bool(claim_items), payee=v.payee_name)
        return self._emit(v, *claim_items,
                          ("settlement_drafted", "agent", {"path": path.value, "gross_paise": s.gross_paise,
                                                           "payouts": payouts, "farmer_paise": farmer,
                                                           "balanced": sum(p["paise"] for p in payouts) == s.gross_paise,
                                                           "dues_total_paise": dues.total_paise if dues else 0,
                                                           "dues_carried_forward_paise": carried + leftover_owed,
                                                           "declared_gross_paise": declared_gross,
                                                           "buyer_refund_paise": declared_gross - s.gross_paise,
                                                           "weighed_qtl": qty, "declared_qtl": bid["quantity_qtl"],
                                                           "moisture_cut_pct": cut,
                                                           "told_in_hand_paise": bid.get("in_hand_paise"),
                                                           "disputed_by_lender_paise": _paise(disputed)}),
                          self._say(v, slip),
                          self._plan(v.model_copy(update={"state": State.AWAITING_PAYOUT_OK})))

    def _dues_for_settlement(self, v: CaseView) -> Dues | None:
        if self._from_storage(v) and v.loan and v.loan.get("paid_out"):
            days = max(0, (self.clock.now() - datetime.fromisoformat(v.loan["disbursed_at"])).days)
            return Dues("lender", int(v.loan["amount_paise"]), v.loan["rate_pa"], days)
        if v.dues and not self._from_storage(v):
            return self._trader_dues(v.dues)
        return None

    def _on_payout_ok(self, v: CaseView) -> CaseView:
        v, used = self._use_approval(v, Gate.RELEASE_PAYOUT, int(v.settlement["farmer_paise"]))
        items: list = [*used, ("paid_out", "system:settlement", {"payouts": v.settlement["payouts"]}, True)]
        receipt = None
        to_trader = sum(p["paise"] for p in v.settlement["payouts"] if p["to"].startswith("trader:"))
        if to_trader and v.dues:
            # the lender is a party: he is asked to acknowledge what he received, in full or in part. If he does
            # not, the bank reference of the transfer is the farmer's proof
            full = not v.settlement.get("dues_carried_forward_paise") and not v.settlement.get("disputed_by_lender_paise")
            receipt = self.sys.trader.receipt(v.case_id, v.dues.trader_id, to_trader, full)
            items.append(("trader_receipt", f"trader:{v.dues.trader_id}", receipt, True))
        said = MSG.at(v.lang).paid(v.settlement["farmer_paise"] / 100, v.dues.trader_name if receipt else None, to_trader / 100, receipt)
        return self._emit(v, *items, self._say(v, said), self._sms(v, said))

    def _on_store_arranging(self, v: CaseView) -> CaseView:
        amount = self._loan_paise(v)
        res = self.sys.lender.pledge_loan(v.case_id, v.warehouse["ewr_no"], amount)
        if not res["approved"]:
            rec = {**(v.recommendation or {}), "action": "sell_now", "store_available": False}
            return self._emit(v, ("recovery", "agent", {"what": "loan_reject", "reason": res["reason"]}),
                              ("loan_decided", "system:lender", res, True),
                              ("back_to_farmer", "agent", {"why": res["reason"], "recommendation": rec}),
                              self._say(v, MSG.at(v.lang).loan_rejected()))
        dues = self._dues_for_settlement(v.model_copy(update={"loan": None}))
        owed = dues.total_paise if dues else 0
        trader_amt = min(owed, amount)  # partial clearance if the loan is smaller than the dues
        still_owed = owed - trader_amt  # carried, told to the farmer now, paid from the sale of the stored crop
        res = {**res, "trader_paise": trader_amt, "farmer_paise": amount - trader_amt,
               "trader_dues_total_paise": owed, "trader_still_owed_paise": still_owed}
        return self._emit(v, ("loan_decided", "system:lender", res, True),
                          self._say(v, MSG.at(v.lang).loan_slip(amount / 100, v.dues.trader_name if v.dues else None,
                                                  trader_amt / 100, (amount - trader_amt) / 100, v.warehouse["ewr_no"],
                                                  still_owed=still_owed / 100)))

    def _on_loan_payout_ok(self, v: CaseView) -> CaseView:
        v, used = self._use_approval(v, Gate.RELEASE_PAYOUT, int(v.loan["amount_paise"]))
        payouts = []
        if v.loan["trader_paise"]:
            payouts.append({"to": f"trader:{v.dues.trader_id}", "paise": v.loan["trader_paise"],
                            "reason": "first loan payout clears the trader"})
        payouts.append({"to": "farmer", "paise": v.loan["farmer_paise"], "reason": "balance of the loan"})
        items: list = [*used, ("loan_paid_out", "system:lender", {"payouts": payouts,
                                                                 "disbursed_at": self.clock.now().isoformat()}, True)]
        if v.loan["trader_paise"]:
            rc = self.sys.trader.receipt(v.case_id, v.dues.trader_id, int(v.loan["trader_paise"]),
                                         not v.loan.get("trader_still_owed_paise") and not v.dues.disputed_rupees)
            items.append(("trader_receipt", f"trader:{v.dues.trader_id}", rc, True))
        said = MSG.at(v.lang).stored(v.loan.get("trader_still_owed_paise", 0) / 100)
        return self._emit(v, *items, self._say(v, said), self._sms(v, said),
                          self._plan(v.model_copy(update={"state": State.STORED})))

    def _stop(self, v: CaseView, reason: str) -> CaseView:
        items: list = []
        if v.funds and v.funds.get("received") and not (v.truck or {}).get("picked_up") and v.chosen:
            # stopping with the buyer's money in settlement and nothing loaded: it goes back to him, so a stopped
            # case never leaves money parked with nobody entitled to it
            items.append(("funds_refunded", "system:settlement", {"amount_paise": v.funds["amount_paise"],
                                                                 "to": f"buyer:{v.funds.get('buyer_id')}"}, True))
        return self._emit(v, *items, ("stopped", "agent", {"reason": reason}), self._say(v, MSG.at(v.lang).stopped(reason)))


def trader_name(trader_id: str) -> str:
    return TRADERS.get(trader_id, {}).get("name", trader_id)
