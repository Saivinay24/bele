"""The standby (final spec F3): the second-best quote, named from the farmer's confirm onward.

What the engine already does (agent/orchestrator.py `_recover_buyer`, read before adding this): when the winner backs
out after the farmer's confirm, or never pays in, it records the recovery and the withdrawal, ranks the remaining
offers, sends the case back to the farmer and reads him the remaining options, unless the offers are more than
BID_VALID_HOURS old (then it asks buyers again). Nothing is switched without him.

What this adds, through the agent's `on_buyer_recovery` hook: the best remaining offer is put to him at once as the
named standby (event `standby_promoted`, and one line in his language with the buyer, the price and until when it
holds). His yes is still needed, through the same gates as any sale (domain/approvals.py): this only says it.
The receipt names the standby from the confirm onward without an event (the next offer in the ranking).
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from bele import constants as C
from bele.agent import messages as MSG
from bele.agent.case import CaseView
from bele.lang import en_messages, get
from bele.levels.seller.wording import fmt_time


def promote(agent: Any, v: CaseView, gone: dict) -> CaseView:
    if not v.ranking or v.bid_round_closes_at is None:
        return v
    until = v.bid_round_closes_at + timedelta(hours=C.BID_VALID_HOURS)
    if agent.clock.now() > until:
        return v  # stale: the engine asks buyers again instead
    s = v.ranking[0]
    fill = {"buyer": s["buyer_name"], "price": MSG.rs(s["price_per_qtl"]), "until": fmt_time(until)}
    said = (get(v.lang).messages["seller_standby"].format(**fill), en_messages()["seller_standby"].format(**fill))
    return agent._emit(v, ("standby_promoted", "agent", {
        "bid_id": s["bid_id"], "buyer_id": s["buyer_id"], "buyer_name": s["buyer_name"],
        "price_per_qtl": s["price_per_qtl"], "in_hand_paise": s["in_hand_paise"], "valid_until": until.isoformat(),
        "after": gone["bid_id"], "needs_farmer_yes": True}), agent._say(v, said))
