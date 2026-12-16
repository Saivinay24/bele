"""Buyer reputation and the wider radius: both already exist in the engine. This module only READS them, for the Fair
Price Receipt (L2) and the buyer's own screen. It adds no rule.

What exists (checked 16 Dec 2026 against the code):
  reputation     domain/records.py buyer_standing(): per buyer, lots won, paid on the promised day, paid after a
                 reminder, never paid (and when), read off the case files. agent/orchestrator.py _rank() puts it on
                 every option the farmer hears (`buyer_standing`), without changing the order. records.cooling_off():
                 a buyer who won and never paid in is not invited for NO_PAYIN_COOLDOWN_DAYS (event bid_not_invited).
                 GET /api/buyer/supply shows a buyer his own standing.
  wider radius   agent/orchestrator.py _invite() invites within INVITE_RADIUS_KM; _on_bidding(): when fewer than
                 MIN_BIDS_TO_RANK bids came in, it says so to the farmer (message `widened`) and invites again once at
                 twice the radius; a second thin round stops and hands over. Each round's radius is on its
                 bids_invited event (`radius_km`, `invited`).
"""

from __future__ import annotations

from bele import constants as C
from bele.agent.case import CaseView

STANDING_KEYS = ("won", "paid_on_time", "paid_late", "never_paid")


def rounds_of(v: CaseView) -> list[dict]:
    """Each invitation round of a lot: its radius, how many buyers were invited, whether it was the widened one."""
    return [{"round": e.data["round"], "radius_km": e.data["radius_km"], "invited": len(e.data.get("invited") or []),
             "widened": e.data["radius_km"] > C.INVITE_RADIUS_KM, "at": e.at.isoformat()}
            for e in v.events if e.type == "bids_invited"]


def receipt_inputs(v: CaseView, standing: dict[str, dict]) -> dict:
    """What a receipt needs about the radius and the buyers: the rounds, whether the radius was widened, the buyers
    not invited for a missed pay-in, and the chosen (else top ranked) buyer's standing. No price."""
    pick = (v.chosen or {}).get("bid_id")
    row = next((r for r in v.ranking if r["bid_id"] == pick), v.ranking[0] if v.ranking else None)
    st = standing.get(row["buyer_id"]) if row else None
    return {"rounds": rounds_of(v), "widened": any(r["widened"] for r in rounds_of(v)),
            "base_radius_km": C.INVITE_RADIUS_KM,
            "not_invited_for_missed_payin": sum(1 for e in v.events if e.type == "bid_not_invited"),
            "buyer_standing": {k: st[k] for k in STANDING_KEYS} if st else None}


def own_standing(standing: dict[str, dict], buyer_id: str) -> dict:
    st = standing.get(buyer_id) or {}
    return {k: st.get(k, 0) for k in STANDING_KEYS}
