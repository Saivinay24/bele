"""The case file: one per lot. Event-sourced, so the state is always the fold of what happened, the
audit trail is free, and a restart resumes exactly where the agent was (L3).
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from bele.constants import LOT_ACRES_MAX


class State(StrEnum):
    DRAFT = "draft"  # lot heard, waiting for the farmer to confirm and consent
    ASK_TRADER = "ask_trader"  # may the lender be told? the farmer's own yes or no, before anyone contacts him
    DUES_DISPUTE = "dues_dispute"  # the lender's book shows a different figure; the farmer decides which is paid
    BIDDING = "bidding"  # sealed bid round open
    MATCH_WINDOW = "match_window"  # trader who advanced inputs has a last look
    AWAITING_FARMER = "awaiting_farmer"  # options read out, waiting for his choice
    WEIGHING = "weighing"  # weigh first: harvest day, both at the field, weighbridge, both enter the net weight
    AWAITING_FUNDS = "awaiting_funds"  # sale agreed; no truck until the buyer's money is in settlement
    SELL_ARRANGING = "sell_arranging"  # money is in; truck booked, waiting for pickup
    SETTLING = "settling"  # weighed and loaded; the slip is being drawn up
    AWAITING_PAYOUT_OK = "awaiting_payout_ok"  # settlement slip read out, waiting for yes
    STORE_ARRANGING = "store_arranging"  # warehouse + receipt + loan in progress
    AWAITING_LOAN_PAYOUT_OK = "awaiting_loan_payout_ok"
    STORED = "stored"  # crop in warehouse, trader cleared, waiting for a better price
    PAID = "paid"
    STOPPED = "stopped"  # agent stopped and handed the decision back to the farmer / operator


TERMINAL = {State.PAID, State.STOPPED}

# harvest machine bookings on the case file: folded into `harvest` and nothing else
HARVEST_FIELDS = ("booking_id", "date", "starts_at", "ends_at", "machine", "acres", "rate_rupees_per_acre",
                  "est_hire_rupees", "booked_by", "paid_by")
HARVEST_STATUS = {"harvest_accepted": "accepted", "harvest_declined": "declined", "harvest_cancelled": "cancelled",
                  "harvest_done": "done"}


class Lot(BaseModel):
    crop: str
    quantity_qtl: float = Field(gt=0, le=10000)
    ready_date: str | None = None  # ISO date, as the farmer said it
    grade: str | None = None
    home_mandi: str
    village_cluster: str
    reserve_price_per_qtl: float | None = None  # farmer's stated minimum, if any
    moisture_pct: float | None = Field(default=None, ge=5, le=40)  # meter reading at listing, if one was taken
    trader_quote_per_qtl: float | None = Field(default=None, gt=0, le=100000)
    """What his lender quoted him for this crop, if he said. Never shown to buyers. Logged beside the best bid:
    this is the only place the size of the tied-sale gap gets measured, one lot at a time."""
    acres: float | None = Field(default=None, gt=0, le=LOT_ACRES_MAX, exclude_if=lambda x: x is None)
    """Acres the crop stands on, typed on the listing form or at the Cafe. Never heard from the voice note. Left out
    of the dump when not given, so a lot listed without acres writes the same case file it did before acres existed."""


class DuesIn(BaseModel):
    trader_id: str
    trader_name: str
    principal_rupees: float = Field(ge=0)
    rate_pa: float | None = Field(default=None, ge=0, le=1.2)
    days_outstanding: int = Field(ge=0, le=3650)
    agreed_total_rupees: float | None = Field(default=None, ge=0)
    """Set when the farmer accepts the lender's own figure after a dispute: this total is paid, no further
    interest is computed by Bele."""
    disputed_rupees: float = 0.0  # what the lender says is owed beyond the figure being paid; told, never paid
    source: str = "farmer"  # "farmer" said it, or "trader_claim" lodged at the Cafe and put to the farmer


def line_payload(lang: str, text: str, en: str, **extra: Any) -> dict[str, Any]:
    """A spoken or written line on the case file. `text` is in the farmer's language and `lang` names it. The
    Kannada line is also kept under "kn", the key case files used before other languages existed; no other
    language is ever written under "kn"."""
    head = {"kn": text} if lang == "kn" else {}
    return {**head, "en": en, "text": text, "lang": lang, **extra}


class Event(BaseModel):
    seq: int
    case_id: str
    type: str
    at: datetime
    actor: str  # "agent" | "farmer" | "operator" | "buyer:<id>" | "system:<adapter>"
    data: dict[str, Any] = Field(default_factory=dict)
    simulated: bool = False  # true when the event came from a simulated external system


class CaseView(BaseModel):
    """Everything the agent knows about one lot, rebuilt from events."""

    case_id: str
    farmer_id: str
    state: State = State.DRAFT
    lot: Lot | None = None
    dues: DuesIn | None = None
    bids: list[dict[str, Any]] = Field(default_factory=list)  # live bids (withdrawn ones removed)
    withdrawn_bid_ids: list[str] = Field(default_factory=list)
    ranking: list[dict[str, Any]] = Field(default_factory=list)
    match: dict[str, Any] | None = None
    recommendation: dict[str, Any] | None = None
    chosen: dict[str, Any] | None = None  # {"action": "sell", "bid_id":...} or {"action": "store", ...}
    picked: dict[str, Any] | None = None  # named but not yet confirmed: the confirm question is waiting
    last_look: str | None = None  # None = not asked yet | "allowed" | "declined" (the farmer's answer)
    trader_dues: dict[str, Any] | None = None  # the lender's answer on the figure: agreed / his own total
    funds: dict[str, Any] | None = None  # the buyer's money in settlement for the chosen bid
    pickup: dict[str, Any] | None = None  # weighed quantity and moisture read when the truck was loaded
    payout_held: bool = False  # the farmer said no at the slip: money stays in settlement, the Cafe is told
    trader_receipt: dict[str, Any] | None = None
    assisted_by: str | None = None  # Cafe operator id when the lot was listed on the Cafe's device
    payee_name: str | None = None  # the name on the account the farmer's money goes to; read back on the slip
    truck: dict[str, Any] | None = None
    warehouse: dict[str, Any] | None = None
    loan: dict[str, Any] | None = None
    settlement: dict[str, Any] | None = None
    approvals: list[dict[str, Any]] = Field(default_factory=list)
    used_approval_ids: list[str] = Field(default_factory=list)
    invite_round: int = 0
    bid_round_closes_at: datetime | None = None
    match_window_closes_at: datetime | None = None
    recovery_attempts: int = 0
    payment_chases: int = 0
    picked_up_at: datetime | None = None
    plan: list[str] = Field(default_factory=list)
    lang: str = "kn"  # the farmer's language for this case; case files from before the language layer are Kannada
    last_message: str | None = None  # the last line said, in the case's language
    last_message_kn: str | None = None  # the same, kept only when that language is Kannada
    last_message_en: str | None = None
    stop_reason: str | None = None
    harvest: dict[str, Any] | None = None  # the latest harvest machine booking on this lot; never moves the state
    # weigh first (BELE_WEIGH_FIRST=1): who is at the field, the weighbridge slip, each side's entry, the agreed weight
    weighing: dict[str, Any] | None = None
    events: list[Event] = Field(default_factory=list)


def fold(case_id: str, farmer_id: str, events: list[Event]) -> CaseView:
    """Rebuild the case from its events. Every state change goes through here, nowhere else."""
    v = CaseView(case_id=case_id, farmer_id=farmer_id)
    for e in events:
        d = e.data
        t = e.type
        if t == "lot_drafted":
            v.lot = Lot(**d["lot"])
            if d.get("dues"):
                v.dues = DuesIn(**d["dues"])
            v.assisted_by = d.get("assisted_by")
            v.payee_name = d.get("payee_name")
            v.lang = d.get("lang") or "kn"
        elif t == "lot_corrected":
            v.lot = Lot(**d["lot"])
            if "dues" in d:  # the farmer's own correction at the read-back; a part-lot split carries no "dues"
                v.dues = DuesIn(**d["dues"]) if d["dues"] else None
        elif t == "approval":
            v.approvals.append(d)
        elif t == "approval_used":
            v.used_approval_ids.append(d["approval_id"])
        elif t == "dues_recorded":
            v.dues = DuesIn(**d["dues"])
        elif t == "bids_invited":
            if d.get("from_storage") or d.get("reauction"):
                # selling the stored crop, or asking again after the offers went stale, is a fresh auction:
                # old bids, choice and slip no longer apply
                v.bids, v.ranking, v.chosen, v.recommendation = [], [], None, None
                v.truck, v.settlement, v.match = None, None, None
                v.picked, v.funds, v.pickup, v.payout_held, v.weighing = None, None, None, False, None
            v.state = State.BIDDING
            v.invite_round = d["round"]
            v.bid_round_closes_at = datetime.fromisoformat(d["closes_at"])
        elif t == "round_rescheduled":
            # prototype only (levels/deal): a person is visiting or has bid, so the close moved; nothing else changes
            v.bid_round_closes_at = datetime.fromisoformat(d["closes_at"])
        elif t == "bid_received":
            # one live bid per buyer per lot: a new bid from the same buyer replaces his earlier one
            v.bids = [b for b in v.bids if b["bid_id"] != d["bid_id"] and b["buyer_id"] != d["buyer_id"]] + [d]
        elif t == "bid_withdrawn":
            v.withdrawn_bid_ids.append(d["bid_id"])
            v.bids = [b for b in v.bids if b["bid_id"] != d["bid_id"]]
        elif t == "ranked":
            v.ranking = d["ranking"]
        elif t == "match_offered":
            v.state = State.MATCH_WINDOW
            v.match_window_closes_at = datetime.fromisoformat(d["closes_at"])
            v.match = {"offered_price": d["best_price"], "status": "open"}
        elif t == "match_answer":
            v.match = {**(v.match or {}), "status": "matched" if d["matched"] else "declined", **d}
        elif t == "options_presented":
            v.state = State.AWAITING_FARMER
            v.recommendation = d["recommendation"]
        elif t == "trader_asked":
            v.state = State.ASK_TRADER
        elif t == "last_look_answer":
            v.last_look = "allowed" if d["allowed"] else "declined"
        elif t == "trader_dues_answer":
            v.trader_dues = d
            if not d["agrees"]:
                v.state = State.DUES_DISPUTE
        elif t == "dues_dispute_settled":
            v.dues = DuesIn(**d["dues"])
            v.trader_dues = {**(v.trader_dues or {}), "settled": d["choice"]}
        elif t == "farmer_picked":
            v.picked = d
        elif t == "pick_cleared":
            v.picked = None
        elif t == "farmer_chose":
            v.chosen = d
            v.picked = None
        elif t == "harvest_scheduled":
            v.state = State.WEIGHING
            v.weighing = {**d, "here": {}, "slip": None, "entries": {}, "agreed_qtl": None, "mismatches": 0}
        elif t == "arrived" and v.weighing is not None:
            v.weighing = {**v.weighing, "here": {**v.weighing["here"], d["who"]: {**d, "at": e.at.isoformat()}}}
        elif t == "weighbridge_slip" and v.weighing is not None:
            v.weighing = {**v.weighing, "slip": d}
        elif t == "weight_entered" and v.weighing is not None:
            v.weighing = {**v.weighing, "entries": {**v.weighing["entries"], d["who"]: float(d["net_qtl"])}}
        elif t == "weight_mismatch" and v.weighing is not None:
            v.weighing = {**v.weighing, "entries": {}, "mismatches": v.weighing["mismatches"] + 1}
        elif t == "weight_agreed" and v.weighing is not None:
            v.weighing = {**v.weighing, "agreed_qtl": float(d["net_qtl"])}
        elif t == "funds_requested":
            v.state = State.AWAITING_FUNDS
            v.funds = {**d, "received": False}
            v.payment_chases = 0
        elif t == "funds_received":
            v.funds = {**(v.funds or {}), **d, "received": True}
        elif t == "funds_refunded":
            v.funds = {**(v.funds or {}), "received": False, "refunded": True}
        elif t == "sale_cancelled":
            v.state = State.AWAITING_FARMER
            v.chosen, v.truck, v.funds, v.picked, v.weighing = None, None, None, None, None
        elif t == "truck_booked":
            v.state = State.SELL_ARRANGING
            v.truck = d
        elif t == "truck_shared":
            # a neighbour's lot joined the same truck before pickup: the trip cost is split again by weight
            v.truck = {**(v.truck or {}), "transport_paise": d["transport_paise"], "shared_with": d["shared_with"]}
        elif t == "truck_accepted":
            # a registered transporter took this booking: the truck is now his (the standby keeps every other one)
            if v.truck and v.truck.get("booking_id") == d["booking_id"]:
                v.truck = {**v.truck, "transporter_id": d["transporter_id"], "transporter_name": d["transporter_name"],
                           "vehicle": d["vehicle"]}
        elif t == "truck_cancelled":
            v.truck = None
        elif t == "picked_up":
            v.state = State.SETTLING
            v.truck = {**(v.truck or {}), "picked_up": True}
            v.pickup = d
            v.picked_up_at = e.at
        elif t == "payment_chased":
            v.payment_chases += 1
        elif t == "settlement_drafted":
            v.settlement = {**(v.settlement or {}), "buyer_paid": True, **d}
            v.state = State.AWAITING_PAYOUT_OK
        elif t == "payout_held":
            v.payout_held = True
        elif t == "paid_out":
            v.settlement = {**(v.settlement or {}), "paid_out": True, **d}
            v.payout_held = False
            v.state = State.PAID
        elif t == "trader_receipt":
            v.trader_receipt = d
        elif t == "warehouse_booked":
            v.state = State.STORE_ARRANGING
            v.warehouse = d
        elif t == "loan_decided":
            v.loan = d
            if d["approved"]:
                v.state = State.AWAITING_LOAN_PAYOUT_OK
        elif t == "loan_paid_out":
            v.loan = {**(v.loan or {}), "paid_out": True, **d}
            v.state = State.STORED
        elif t == "recovery":
            v.recovery_attempts += 1
        elif t == "back_to_farmer":
            v.state = State.AWAITING_FARMER
            v.chosen, v.picked, v.funds, v.weighing = None, None, None, None
            v.recommendation = d.get("recommendation", v.recommendation)
        elif t == "plan":
            v.plan = d["steps"]
        elif t == "said":
            v.last_message = d.get("text", d.get("kn"))
            v.last_message_kn = d.get("kn")
            v.last_message_en = d.get("en")
        elif t == "stopped":
            v.state = State.STOPPED
            v.stop_reason = d["reason"]
        elif t == "harvest_requested":
            # a harvest machine asked for this lot (api/machines.py). Only `harvest` changes: never the state, the
            # plan, the pending question or any money; the hire is paid to the owner outside the slip
            v.harvest = {k: d.get(k) for k in HARVEST_FIELDS} | {"status": "requested"}
        elif t in HARVEST_STATUS:
            if v.harvest and v.harvest.get("booking_id") == d.get("booking_id"):
                v.harvest = {**v.harvest, "status": HARVEST_STATUS[t]}
    v.events = events
    return v
