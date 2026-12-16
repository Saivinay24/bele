"""The outreach log (final spec F1): how each invited buyer was reached for this round's sealed bids.

A message first (channel `message`), a call only to a buyer who did not answer it. Simulated and labelled: which
bidder answered the message and which needed a call, whether a non-bidder picked up, and how long each call took are
drawn from this module's own seeded stream (seed, case, round, buyer, "outreach"), so no bid, confirm or payment draw
moves. Whether a buyer bid is not drawn here: it is read from the case file, so the log always agrees with the bids.

The log is written once per round when the round closes (the message went out when the round opened; `sent_at` is
that time). Buyers who bid through their own screen on Bele are listed with channel `app`.
"""

from __future__ import annotations

import hashlib
import random
from typing import Any

from bele.adapters.simulated import BUYERS
from bele.agent import messages as MSG
from bele.agent.case import CaseView
from bele.levels.seller import params as P
from bele.levels.seller import wording as W

NAMES = {b.buyer_id: b.name for b in BUYERS}


def _rng(*parts: object) -> random.Random:
    h = hashlib.sha256("|".join(map(str, parts)).encode()).digest()
    return random.Random(int.from_bytes(h[:8], "big"))


def rounds(v: CaseView) -> list[tuple[Any, list]]:
    """(the bids_invited event, the events after it up to the next one), for every round on the case file."""
    out: list[tuple[Any, list]] = []
    for e in v.events:
        if e.type == "bids_invited":
            out.append((e, []))
        elif out:
            out[-1][1].append(e)
    return out


def unlogged(v: CaseView) -> list[tuple[Any, list]]:
    done = {e.data.get("round") for e in v.events if e.type == "outreach_logged"}
    return [(inv, after) for inv, after in rounds(v) if inv.data["round"] not in done]


def entries_for(seed: int, v: CaseView, inv, after: list) -> tuple[list[dict], dict]:
    r_no = inv.data["round"]
    cooled = {e.data["buyer_id"] for e in after if e.type == "bid_not_invited"}
    bids = [e for e in after if e.type == "bid_received" and e.data.get("bid_id", "").find(f"-r{r_no}-") >= 0
            and not e.data.get("counter_ask")]
    sim_bidders = {e.data["buyer_id"]: e.data for e in bids if e.simulated}
    app_bids = [e.data for e in after if e.type == "bid_received" and not e.simulated and not e.data.get("counter_ask")]
    entries: list[dict] = []
    for b in inv.data.get("invited", []):
        name = NAMES.get(b, b)
        if b in cooled:
            entries.append({"buyer_id": b, "buyer_name": name, "contacted": False, "message_sent": False,
                            "why": "won a lot and did not pay in: not invited while cooling off", "simulated": True})
            continue
        r = _rng(seed, v.case_id, r_no, b, "outreach")
        did_bid = b in sim_bidders
        if did_bid:
            by_message = r.random() < P.OUTREACH_ANSWER_BY_MESSAGE
            call = None if by_message else {"answered": True, "minutes": round(r.uniform(*P.CALL_MINUTES), 1)}
            answered_by = "message" if by_message else "call"
        else:
            picked = r.random() < P.OUTREACH_CALL_PICKED_UP
            call = {"answered": picked, "minutes": round(r.uniform(*P.CALL_MINUTES), 1) if picked else 0.0}
            answered_by = "call" if picked else None
        entries.append({"buyer_id": b, "buyer_name": name, "contacted": True, "channel": "message",
                        "message_sent": True, "answered_by": answered_by, "call": call, "bid": did_bid,
                        "simulated": True})
    for d in app_bids:
        entries.append({"buyer_id": d["buyer_id"], "buyer_name": d.get("buyer_name"), "contacted": False,
                        "channel": "app", "message_sent": False, "answered_by": "app", "call": None, "bid": True,
                        "simulated": False})
    calls = [x["call"] for x in entries if x.get("call")]
    counts = {"invited": len(inv.data.get("invited", [])),
              "messages": sum(1 for x in entries if x["message_sent"]),
              "answered_by_message": sum(1 for x in entries if x.get("answered_by") == "message"),
              "needed_a_call": len(calls),
              "calls_answered": sum(1 for c in calls if c["answered"]),
              "call_minutes": round(sum(c["minutes"] for c in calls), 1),
              "bids": sum(1 for x in entries if x["bid"]),
              "bids_on_app": len(app_bids)}
    return entries, counts


def log_items(seed: int, v: CaseView, ai: Any, canary: dict) -> list[tuple]:
    """One `outreach_logged` event per round not yet logged."""
    items = []
    for inv, after in unlogged(v):
        closes = inv.data.get("closes_at")
        from datetime import datetime

        fill = {"area": v.lot.home_mandi, "crop": MSG.crop_name(v.lot.crop, v.lang), "qty": MSG.qtl(v.lot.quantity_qtl),
                "closes": W.fmt_time(datetime.fromisoformat(closes)) if closes else "-"}
        msg = W.word(ai, v.lang, "seller_outreach_msg", fill, canary, purpose="outreach_message", case_id=v.case_id)
        entries, counts = entries_for(seed, v, inv, after)
        items.append(("outreach_logged", "agent", {"round": inv.data["round"], "sent_at": inv.at.isoformat(),
                                                   "message": msg, "entries": entries, "counts": counts,
                                                   "simulated": True}, True))
    return items
