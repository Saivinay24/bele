"""The case file: one per lot. Event-sourced, so the state is always the fold of what happened, the
audit trail is free, and a restart resumes exactly where the agent was (L3).
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class State(StrEnum):
    DRAFT = "draft"  # lot heard, waiting for the farmer to confirm and consent
    BIDDING = "bidding"  # sealed bid round open
    MATCH_WINDOW = "match_window"  # trader who advanced inputs has a last look
    AWAITING_FARMER = "awaiting_farmer"  # options read out, waiting for his choice
    SELL_ARRANGING = "sell_arranging"  # truck booked, waiting for pickup
    SETTLING = "settling"  # buyer paying into settlement
    AWAITING_PAYOUT_OK = "awaiting_payout_ok"  # settlement slip read out, waiting for yes
    STORE_ARRANGING = "store_arranging"  # warehouse + receipt + loan in progress
    AWAITING_LOAN_PAYOUT_OK = "awaiting_loan_payout_ok"
    STORED = "stored"  # crop in warehouse, trader cleared, waiting for a better price
    PAID = "paid"
    STOPPED = "stopped"  # agent stopped and handed the decision back to the farmer / operator


TERMINAL = {State.PAID, State.STOPPED}


class Lot(BaseModel):
    crop: str
    quantity_qtl: float = Field(gt=0, le=2000)
    ready_date: str | None = None  # ISO date, as the farmer said it
    grade: str | None = None
    home_mandi: str
    village_cluster: str
    reserve_price_per_qtl: float | None = None  # farmer's stated minimum, if any


class DuesIn(BaseModel):
    trader_id: str
    trader_name: str
    principal_rupees: float = Field(ge=0)
    rate_pa: float | None = Field(default=None, ge=0, le=1.2)
    days_outstanding: int = Field(ge=0, le=3650)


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
    last_message_kn: str | None = None
    last_message_en: str | None = None
    stop_reason: str | None = None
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
        elif t == "lot_corrected":
            v.lot = Lot(**d["lot"])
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
            v.state = State.BIDDING
            v.invite_round = d["round"]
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
        elif t == "farmer_chose":
            v.chosen = d
        elif t == "truck_booked":
            v.state = State.SELL_ARRANGING
            v.truck = d
        elif t == "truck_shared":
            # a neighbour's lot joined the same truck before pickup: the trip cost is split again by weight
            v.truck = {**(v.truck or {}), "transport_paise": d["transport_paise"], "shared_with": d["shared_with"]}
        elif t == "truck_cancelled":
            v.truck = None
        elif t == "picked_up":
            v.state = State.SETTLING
            v.truck = {**(v.truck or {}), "picked_up": True}
            v.picked_up_at = e.at
        elif t == "payment_received":
            v.settlement = {**(v.settlement or {}), "buyer_paid": True, **d}
            v.state = State.AWAITING_PAYOUT_OK
        elif t == "payment_chased":
            v.payment_chases += 1
        elif t == "settlement_drafted":
            v.settlement = {**(v.settlement or {}), **d}
        elif t == "paid_out":
            v.settlement = {**(v.settlement or {}), "paid_out": True, **d}
            v.state = State.PAID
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
            v.chosen = None
            v.recommendation = d.get("recommendation", v.recommendation)
        elif t == "plan":
            v.plan = d["steps"]
        elif t == "said":
            v.last_message_kn = d.get("kn")
            v.last_message_en = d.get("en")
        elif t == "stopped":
            v.state = State.STOPPED
            v.stop_reason = d["reason"]
    v.events = events
    return v
