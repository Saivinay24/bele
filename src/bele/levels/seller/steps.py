"""Every step the agent took on one lot, in the farmer's language, each tagged by who or what did it:

  ai      the language model or the forecast model did this part (understanding his voice note, wording a message to
          traders when the model was live, the Chronos-2 price range); the figures in it still came from code
  rule    code did it (inviting, ranking, the counter-ask price, gates, the slip, the standby)
  farmer  he said or chose it
  party   someone else did it: a buyer, his lender, the truck, settlement, the warehouse, the bank, the Cafe

Read only from the case events. A line Bele said to him is given as it was said. Internal bookkeeping (the plan) is
left out. Nothing here shows a bid price while the round is open: a bid is "a buyer sent a sealed bid".
"""

from __future__ import annotations

from typing import Any

from bele.agent.case import CaseView, Event
from bele.lang import en_messages, get

SKIP = {"plan"}

KEY = {
    "lot_drafted": "seller_step_listed", "lot_corrected": "seller_step_listed", "approval_used": "seller_step_yes_checked",
    "dues_recorded": "seller_step_dues", "trader_asked": "seller_step_lender", "trader_dues_asked": "seller_step_lender",
    "match_offered": "seller_step_lender", "trader_dues_answer": "seller_step_lender_answer",
    "match_answer": "seller_step_lender_answer", "trader_receipt": "seller_step_lender_answer",
    "demand_seen": "seller_step_demand", "bids_invited": "seller_step_invited", "outreach_logged": "seller_step_outreach",
    "bid_received": "seller_step_bid", "bid_not_invited": "seller_step_other", "bid_withdrawn": "seller_step_bid_gone",
    "ranked": "seller_step_ranked", "quote_gap_logged": "seller_step_quote", "bargain_asked": "seller_step_bargain",
    "bargain_reply": "seller_step_bargain_reply", "options_presented": "seller_step_options",
    "farmer_picked": "seller_step_choice", "farmer_chose": "seller_step_choice", "pick_cleared": "seller_step_choice",
    "last_look_answer": "seller_step_choice", "dues_dispute_settled": "seller_step_choice",
    "funds_requested": "seller_step_money", "payment_chased": "seller_step_money", "funds_received": "seller_step_money_in",
    "funds_refunded": "seller_step_refund", "truck_booked": "seller_step_truck", "truck_shared": "seller_step_truck",
    "truck_accepted": "seller_step_truck", "truck_released": "seller_step_truck_gone",
    "truck_cancelled": "seller_step_truck_gone", "picked_up": "seller_step_weighed", "pickup_refused": "seller_step_weighed",
    "quality_claim": "seller_step_problem", "settlement_drafted": "seller_step_slip", "paid_out": "seller_step_paid",
    "receipt_sent": "seller_step_sms", "warehouse_booked": "seller_step_store", "loan_decided": "seller_step_store",
    "loan_paid_out": "seller_step_store", "recovery": "seller_step_problem", "back_to_farmer": "seller_step_back",
    "sale_cancelled": "seller_step_back", "offers_expired": "seller_step_back", "payout_held": "seller_step_back",
    "standby_promoted": "seller_step_standby", "stopped": "seller_step_stopped",
}


def tag(e: Event) -> tuple[str, str | None]:
    """(tag, ai mode) for one event."""
    a, d = e.actor, e.data
    if a == "farmer":
        return "farmer", None
    if a != "agent":
        return "party", None
    if e.type == "lot_drafted":
        return ("ai", "live") if d.get("utterance") else ("rule", None)
    if e.type == "outreach_logged":
        mode = (d.get("message") or {}).get("mode")
        return ("ai" if mode == "live" else "rule"), mode
    if e.type == "bargain_asked":
        modes = {(x.get("message") or {}).get("mode") for x in d.get("asks", [])}
        return ("ai" if "live" in modes else "rule"), ("live" if "live" in modes else "fallback")
    if e.type == "options_presented":
        return ("ai", "live") if (d.get("recommendation") or {}).get("ranges") else ("rule", None)
    return "rule", None


def _fill(e: Event, v: CaseView, lang: str) -> dict[str, Any]:
    d = e.data
    if e.type in ("lot_drafted", "lot_corrected"):
        lot = d.get("lot") or {}
        return {"crop": get(lang).crops.get(lot.get("crop"), lot.get("crop")), "qty": f"{lot.get('quantity_qtl', 0):g}"}
    if e.type == "bids_invited":
        return {"n": len(d.get("invited", []))}
    if e.type == "outreach_logged":
        c = d.get("counts") or {}
        return {"messages": c.get("messages", 0), "calls": c.get("needed_a_call", 0)}
    return {}


def steps(v: CaseView) -> list[dict[str, Any]]:
    L, en = get(v.lang), en_messages()
    out = []
    for e in v.events:
        if e.type in SKIP:
            continue
        t, mode = tag(e)
        if e.type == "said":
            text, text_en = e.data.get("text", e.data.get("kn")), e.data.get("en")
        elif e.type == "approval":
            # a yes recorded: the farmer's own (tap, voice, call) or the Cafe's witness signature
            text, text_en = L.messages["seller_step_yes"], en["seller_step_yes"]
            t = "farmer" if e.data.get("by") == "farmer" else "party"
        else:
            key = KEY.get(e.type, "seller_step_other")
            fill = _fill(e, v, v.lang)
            text, text_en = L.messages[key].format(**fill), en[key].format(**fill)
        row = {"seq": e.seq, "at": e.at.isoformat(), "type": e.type, "tag": t, "text": text, "en": text_en,
               "lang": v.lang, "simulated": e.simulated}
        if mode is not None:
            row["ai_mode"] = mode
        out.append(row)
    return out
