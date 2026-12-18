"""The farmer's own bids page: every bid on his lot as it comes in, as the money that would reach his hand.

Vinay's design of 17 Dec 2026, which replaces the decision of 16 Dec (HONEST_LOG 47) for the farmer's side only:
"sealed" means no BUYER ever sees another buyer's price; the farmer, whose crop it is, sees every bid. Nothing here is
readable by a buyer, a transporter or the Cafe, and the lot's case view (GET /api/cases/{cid}) stays as it was.

Every figure is the engine's own: the bids are the lot's `bid_received` events, and the money is the ranking row the
agent would build from them (orchestrator._rank: sale, less the truck and the commission, less what goes to his lender
first). Nothing is made up here.

One thing is simulated and said so on every row: WHEN a simulated buyer's bid shows. The simulated buyers answer the
invitation at once (their events carry the invitation's own time), so on the page each is shown a little after the
one before it, spread over SIM_ARRIVAL_SPAN_S seconds or the first SIM_ARRIVAL_SHARE of the round, whichever is
shorter. A registered buyer's bid shows at the real time his deposit was paid.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta
from typing import Any

from bele.agent import messages as MSG
from bele.agent.case import CaseView, State

SIM_ARRIVAL_SPAN_S = 40.0
"""[ours] Simulated bids are shown one by one over this many seconds after the invitation."""
SIM_ARRIVAL_SHARE = 0.6
"""[ours] ...but never later than the first 60% of the round, so all are in before it closes."""


def _order(bid_id: str) -> str:
    return hashlib.sha256(bid_id.encode()).hexdigest()


def build(agent: Any, v: CaseView, now: datetime) -> dict[str, Any]:
    invites = [e for e in v.events if e.type == "bids_invited"]
    if not invites:
        return {"case_id": v.case_id, "state": v.state.value, "round": None, "invited": 0, "bids": [], "bids_in": 0,
                "bids_total": 0, "best_in_hand_paise": None, "outcome": None}
    inv = invites[-1]
    opened, closes = inv.at, v.bid_round_closes_at
    open_now = v.state is State.BIDDING and closes is not None and now < closes
    events = {e.data.get("bid_id"): e for e in v.events
              if e.type == "bid_received" and e.seq > inv.seq and not e.data.get("counter_ask")}
    rows = {r["bid_id"]: r for r in (agent._rank(v) if v.bids else [])}
    span = min(SIM_ARRIVAL_SPAN_S, max(1.0, (closes - opened).total_seconds() * SIM_ARRIVAL_SHARE)) if closes else 0.0
    sim = sorted((b for b, e in events.items() if e.simulated), key=_order)
    out = []
    for bid_id, e in events.items():
        r = rows.get(bid_id)
        if r is None:  # withdrawn since: no longer an offer
            continue
        at = opened + timedelta(seconds=span * (sim.index(bid_id) + 1) / len(sim)) if e.simulated else e.at
        if open_now and at > now:
            continue
        out.append({"bid_id": bid_id, "buyer_name": r["buyer_name"],
                    # the name in his script, as the offers in his chat carry it (the ranking row holds only the
                    # English name, so the page showed "Harappanahalli Starch Works" on a Kannada phone)
                    "buyer_name_local": MSG.names(r["buyer_name"], v.lang),
                    "buyer_kind": r.get("buyer_kind"), "mandi": r.get("mandi"), "price_per_qtl": r["price_per_qtl"],
                    "quantity_qtl": min(float(e.data.get("quantity_qtl") or v.lot.quantity_qtl), v.lot.quantity_qtl),
                    "in_hand_paise": r.get("in_hand_paise", r.get("cash_paise")), "truck_paise": r.get("truck_paise", 0),
                    "to_trader_paise": r.get("to_trader_paise", 0), "payment_delay_days": r.get("payment_delay_days", 0),
                    "arrived_at": at.isoformat(timespec="seconds"), "simulated": bool(e.simulated)})
    out.sort(key=lambda b: (-(b["in_hand_paise"] or 0), b["arrived_at"]))
    chosen = (v.chosen or {}).get("bid_id") if isinstance(v.chosen, dict) else None
    outcome = None
    if not open_now and v.state is not State.BIDDING:
        outcome = {"state": v.state.value, "chosen_bid_id": chosen,
                   "recommended": ((v.recommendation or {}).get("action") if isinstance(v.recommendation, dict) else None)}
    return {"case_id": v.case_id, "state": v.state.value,
            "round": {"number": v.invite_round, "open": open_now, "opened_at": opened.isoformat(timespec="seconds"),
                      "closes_at": closes.isoformat(timespec="seconds") if closes else None,
                      "now": now.isoformat(timespec="seconds")},
            "invited": len(inv.data.get("invited", [])), "bids": out, "bids_in": len(out), "bids_total": len(rows),
            "best_in_hand_paise": max((b["in_hand_paise"] or 0 for b in out), default=None),
            "outcome": outcome,
            "sealed_note": "no buyer sees another buyer's price; only you see all of them",
            "simulated_note": ("a simulated buyer's bid is the engine's own; the time it is shown at is simulated"
                               if any(b["simulated"] for b in out) else None)}
