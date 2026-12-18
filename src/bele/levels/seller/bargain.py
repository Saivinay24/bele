"""Bargaining within the farmer's floor (final spec F2): one counter-ask to the top two bidders.

When: the round has closed and been ranked, the farmer set a floor (his minimum price) or said his own trader's
quote, and the best offer's price is below the higher of the two. Never on a lot with neither (a default lot never
bargains), never on a crop sold from storage, at most once per round.

The ask is computed by code (`ask_price`): the floor rounded up to Rs 5, but never more than BARGAIN_MAX_RAISE_PCT
above that bidder's own price (rounded up to Rs 5), and never his trader's quote to the rupee (Rs 5 less), so the
message never carries the farmer's figure. The model only words the message (wording.py).

A buyer's answer is a revised bid: it must pass the ordinary bid checks (within the bid band around the reference
price, not above what was asked, the same quantity), then it replaces his bid on the case file (event `bid_received`,
as any bid) and the lot is ranked again by code (domain/ranking.py through Agent._rank). The winner is still the top
of that ranking, and every yes still goes through domain/approvals.py.
"""

from __future__ import annotations

import math
from typing import Any

from bele import constants as C
from bele.agent import messages as MSG
from bele.agent.case import CaseView
from bele.lang import en_messages, get
from bele.levels.seller import params as P
from bele.levels.seller import wording as W
from bele.levels.seller.outreach import rounds


def _up(x: float) -> float:
    return float(math.ceil(round(x / P.PRICE_STEP, 9)) * P.PRICE_STEP)


def floor_of(v: CaseView) -> tuple[float, str] | None:
    """The farmer's own floor for this lot: the higher of his minimum price and his trader's quote."""
    c = [(float(x), k) for x, k in ((v.lot.reserve_price_per_qtl, "minimum_price"),
                                    (v.lot.trader_quote_per_qtl, "trader_quote")) if x]
    return max(c) if c else None


def ask_price(price: float, floor: float, quote: float | None) -> float | None:
    """The one ask to a bidder at `price`, or None when there is nothing to ask."""
    ask = min(_up(floor), _up(price * (1 + P.BARGAIN_MAX_RAISE_PCT)))
    if quote is not None and abs(ask - quote) < 0.005:
        ask -= P.PRICE_STEP
    return ask if ask > price else None


def bid_ok(price_book: Any, v: CaseView, bid: dict, new_price: float, ask: float) -> str | None:
    """The ordinary bid checks for a revised price (api/app.py place_bid), plus: never above what was asked."""
    if new_price > ask:
        return "above the price that was asked"
    if bid["quantity_qtl"] > v.lot.quantity_qtl:
        return "more than the lot"
    ref = price_book.reference(v.lot.crop, bid["mandi"]) if price_book is not None else None
    if ref is None:
        return "no reference price for this crop at this mandi"
    lo, hi = C.BID_PRICE_BAND
    if not (lo * ref <= new_price <= hi * ref):
        return "far from the market"
    return None


def already_asked(v: CaseView) -> bool:
    rs = rounds(v)
    return bool(rs) and any(e.type == "bargain_asked" for e in rs[-1][1])


def run(agent: Any, v: CaseView, ai: Any, canary: dict, price_book: Any) -> CaseView:
    if not v.lot or not v.ranking or agent._from_storage(v) or already_asked(v):
        return v
    f = floor_of(v)
    if f is None or v.ranking[0]["price_per_qtl"] >= f[0]:
        return v
    floor, source = f
    quote = v.lot.trader_quote_per_qtl
    asks = []
    for r in [r for r in v.ranking if not r.get("is_match")][:P.BARGAIN_TOP_N]:
        a = ask_price(r["price_per_qtl"], floor, quote)
        if a is not None:
            asks.append((r, a))
    if not asks:
        return v
    sim_bids = {e.data["bid_id"] for e in v.events if e.type == "bid_received" and e.simulated}
    meta = {b["bid_id"]: b for b in v.bids}
    asked, replies, revised = [], [], []
    for r, a in asks:
        fill = {"area": v.lot.home_mandi, "crop": MSG.crop_name(v.lot.crop, v.lang), "qty": MSG.qtl(v.lot.quantity_qtl),
                "ask": MSG.rs(a)}
        msg = W.word(ai, v.lang, "seller_bargain_msg", fill, canary, purpose="counter_ask_message", case_id=v.case_id)
        asked.append({"bid_id": r["bid_id"], "buyer_id": r["buyer_id"], "buyer_name": r["buyer_name"],
                      "from_price_per_qtl": r["price_per_qtl"], "ask_price_per_qtl": a, "message": msg,
                      "rule": (f"min(floor rounded up to Rs {P.PRICE_STEP}, bid + {P.BARGAIN_MAX_RAISE_PCT:.0%} rounded "
                               f"up to Rs {P.PRICE_STEP}); never his trader's quote to the rupee")})
        bid = meta.get(r["bid_id"])
        if msg.get("withheld") or bid is None:
            replies.append(("bargain_reply", f"buyer:{r['buyer_id']}", {
                "bid_id": r["bid_id"], "buyer_id": r["buyer_id"], "ask_price_per_qtl": a, "answer": "not_asked",
                "raised": False, "new_price_per_qtl": r["price_per_qtl"], "revised_bid_id": None,
                "why": "the message could not be sent without a private figure"}, False))
            continue
        if r["bid_id"] not in sim_bids:
            replies.append(("bargain_reply", f"buyer:{r['buyer_id']}", {
                "bid_id": r["bid_id"], "buyer_id": r["buyer_id"], "ask_price_per_qtl": a, "answer": "no_answer",
                "raised": False, "new_price_per_qtl": r["price_per_qtl"], "revised_bid_id": None,
                "why": "a registered buyer answers on his own screen; that answer is not built in the prototype"}, False))
            continue
        ans = agent.sys.network.counter(v.case_id, r["bid_id"], r["price_per_qtl"], a)
        new = float(ans["price_per_qtl"])
        refused = bid_ok(price_book, v, bid, new, a) if ans["raised"] else None
        rid = f"{r['bid_id']}-c" if ans["raised"] and refused is None else None
        replies.append(("bargain_reply", f"buyer:{r['buyer_id']}", {
            "bid_id": r["bid_id"], "buyer_id": r["buyer_id"], "ask_price_per_qtl": a, "answer": ans["answer"],
            "raised": rid is not None, "new_price_per_qtl": new if rid else r["price_per_qtl"], "revised_bid_id": rid,
            "refused": refused, "simulated": True}, True))
        if rid:
            revised.append(("bid_received", f"buyer:{r['buyer_id']}",
                            {**bid, "bid_id": rid, "price_per_qtl": new, "revised_from": r["bid_id"],
                             "counter_ask": True}, True))
    v = agent._emit(v, ("bargain_asked", "agent", {"round": v.invite_round, "floor_per_qtl": floor,
                                                   "floor_from": source, "best_price_per_qtl": v.ranking[0]["price_per_qtl"],
                                                   "asks": asked}),
                    *replies, *revised)
    if revised:
        # the winner is picked again by code, never by the model; an offer under the truck's cost stays out
        # (agent/orchestrator.py _on_bidding)
        ranking = [r for r in agent._rank(v) if r["cash_paise"] > 0]
        v = agent._emit(v, ("ranked", "agent", {"ranking": ranking, "after": "counter_ask"}))
        v = agent._log_quote_gap(v, ranking)
    L = get(v.lang)
    n, raised = len(asked), len(revised)
    told = (L.messages["seller_bargain_told"].format(n=n, raised=raised),
            en_messages()["seller_bargain_told"].format(n=n, raised=raised))
    return agent._emit(v, agent._say(v, told))
