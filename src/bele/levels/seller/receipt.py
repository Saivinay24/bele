"""The Fair Price Receipt: one page per lot, for the farmer who listed it.

  mandis checked  the research level's store when it is mounted and offers `receipt_markets(ctx, crop, home_mandi)`;
                  otherwise the committed snapshot of real Agmarknet prices (bele/market.py), with its date, its age
                  in days on the server's clock and a note saying which was used
  freight         the truck from his farm to each yard (Bele's truck cost model), and the truck line of each offer
  forecast range  the calibrated range he was read, with the coverage measured on held-out years (file of record)
  quotes          how many buyers were invited, how many answered the message, how many needed a call, how many bid
  ranking         after the round closes only. While a round is open no price of any bid appears anywhere on it
  why this buyer  reason codes from the ranking, and one sentence in his language
  his own trader  the gap between the best offer and his trader's quote, when he said one
  bargaining      the one counter-ask, when there was one: what was asked of whom, and what each answered
  standby         the next best offer, named from his confirm onward
  receipt id      the first 16 hex of SHA-256 over everything above (sorted JSON), so a changed figure changes the id
"""

from __future__ import annotations

import hashlib
import importlib
import json
from datetime import date, timedelta
from typing import Any

from bele import constants as C
from bele.agent import messages as MSG
from bele.agent.case import CaseView, State
from bele.domain.ranking import transport_per_qtl
from bele.lang import en_messages, get
from bele.levels.seller import honesty
from bele.levels.seller.outreach import rounds
from bele.market import FREIGHT_NOTE, farm_to_market_km, load_snapshot

MARKETS_SHOWN = 8


def mandis_checked(ctx: Any, v: CaseView) -> dict[str, Any]:
    note = None
    try:
        research = importlib.import_module("bele.levels.research")
        fn = getattr(research, "receipt_markets", None)
        if fn is None:
            note = "the research level has no receipt_markets(ctx, crop, home_mandi) yet"
    except ImportError:
        fn, note = None, "the research level (bele.levels.research) is not importable in this build"
    if fn is not None:
        try:
            return {"from": "research", **fn(ctx, v.lot.crop, v.lot.home_mandi)}
        except Exception as e:  # noqa: BLE001  the snapshot is the fallback, said out loud
            note = f"the research level failed ({str(e)[:80]})"
    snap = load_snapshot(v.lot.crop)
    used = "so the committed snapshot of real Agmarknet prices in bele/market.py was used"
    if not snap:
        return {"from": "none", "note": f"{note}; there is no snapshot for {v.lot.crop} either", "markets": []}
    rows = []
    for m in snap["markets"]:
        km = round(farm_to_market_km(v.lot.home_mandi, m["market"]), 1)
        fr = round(transport_per_qtl(km, v.lot.quantity_qtl), 2)
        rows.append({"market": m["market"], "modal_price_per_qtl": m["modal_price_per_qtl"],
                     "price_week_of": m["price_week_of"], "distance_km": km, "freight_per_qtl": fr,
                     "net_at_market_per_qtl": round(m["modal_price_per_qtl"] - fr, 2), "estimate": True})
    rows.sort(key=lambda r: (-r["net_at_market_per_qtl"], r["distance_km"], r["market"]))
    age = (ctx.clock.now().date() - date.fromisoformat(snap["week_of"])).days
    return {"from": "snapshot", "source": snap["source"], "real": True, "week_of": snap["week_of"],
            "age_days": age, "checked": len(rows), "markets": rows[:MARKETS_SHOWN],
            "note": f"{note}, {used}. Not today's price: week of {snap['week_of']}, {age} days old.",
            "freight_note": FREIGHT_NOTE}


def _forecast(ctx: Any, rec: dict | None, crop: str | None = None) -> dict[str, Any] | None:
    if not rec or not rec.get("ranges"):
        return None
    meta = {k: x for k, x in (rec.get("forecast") or {}).items() if k != "series"}
    rec_of = honesty.forecast_of_record(ctx.evidence)
    cal = {r["horizon_weeks"]: r for r in rec_of.get("by_horizon", [])}
    # with live prices on, the price outlook shows coverage measured on recent prices (2023 on); the receipt must
    # carry the same figure, not the 2015 to 2017 one, or the two screens disagree about one forecast
    from bele.forecast import live
    from bele.forecast.service import recent_coverage

    recent = recent_coverage(ctx.evidence, crop) if (crop and live.enabled()) else None
    if recent:
        cal = {int(w): {"held": c["coverage_calibrated"], "n": c["n"]} for w, c in recent["by_horizon_weeks"].items()}
    return {"ranges": [{**r, "weeks": r["horizon_days"] // 7,
                        "held_out_coverage": (cal.get(r["horizon_days"] // 7) or {}).get("held"),
                        "held_out_n": (cal.get(r["horizon_days"] // 7) or {}).get("n")} for r in rec["ranges"]],
            "model": meta, "calibration_file": rec_of.get("file"), "target": rec_of.get("target"),
            "recommendation": rec.get("action"), "reason": rec.get("reason"), "ai": True,
            "what_is_ai": "the price range (Chronos-2, calibrated); the sell-or-store rule is code"}


def _row(r: dict, i: int, lang: str = "en") -> dict[str, Any]:
    # buyer stays the record's own name; buyer_local is the same name in the farmer's script, for display
    return {"rank": i + 1, "buyer": r["buyer_name"], "buyer_local": MSG.names(r["buyer_name"], lang), "buyer_kind": r["buyer_kind"], "price_per_qtl": r["price_per_qtl"],
            "take_home_per_qtl": r["net_per_qtl"], "truck_rupees": r["truck_paise"] / 100,
            "in_hand_rupees": r["in_hand_paise"] / 100, "pays_in_days": r["payment_delay_days"],
            "pickup_by_buyer": r["pickup_by_buyer"], "distance_km": r["distance_km"],
            **({"is_lender_match": True} if r.get("is_match") else {})}


def build(ctx: Any, v: CaseView) -> dict[str, Any]:
    L, en = get(v.lang), en_messages()
    rs = rounds(v)
    last_inv, after = (rs[-1] if rs else (None, []))
    open_round = v.state is State.BIDDING
    log = next((e.data for e in reversed(after) if e.type == "outreach_logged"), None)
    bids_in = sum(1 for e in after if e.type == "bid_received" and not e.data.get("counter_ask"))
    quotes: dict[str, Any] = {"invited": len(last_inv.data.get("invited", [])) if last_inv else 0, "bids": bids_in,
                              "radius_km": last_inv.data.get("radius_km") if last_inv else None}
    if log:
        c = log["counts"]
        quotes.update({"messages": c["messages"], "answered_by_message": c["answered_by_message"],
                       "needed_a_call": c["needed_a_call"], "calls_answered": c["calls_answered"],
                       "call_minutes": c["call_minutes"], "bids_on_app": c["bids_on_app"], "simulated": True,
                       "message_mode": (log.get("message") or {}).get("mode")})
    else:
        quotes.update({"answered_by_message": None, "needed_a_call": None,
                       "note": ("the round is open: the outreach log is written when it closes" if open_round
                                else "no outreach log on this lot")})
    out: dict[str, Any] = {
        "case_id": v.case_id, "lang": v.lang, "state": v.state.value,
        "lot": {"crop": v.lot.crop, "quantity_qtl": v.lot.quantity_qtl, "home_mandi": v.lot.home_mandi},
        "mandis_checked": mandis_checked(ctx, v), "quotes_collected": quotes,
        "round": {"number": v.invite_round, "open": open_round,
                  "closes_at": v.bid_round_closes_at.isoformat() if v.bid_round_closes_at else None},
    }
    if open_round:
        out.update({"ranking": {"sealed": True, "why": "no price of any bid is shown while the round is open"},
                    "why_this_buyer": None, "own_trader_quote": None, "bargaining": None, "standby": None,
                    "forecast": None})
    else:
        ranking = list(v.ranking)
        rec = v.recommendation
        out["forecast"] = _forecast(ctx, rec, v.lot.crop)
        out["ranking"] = {"sealed": False, "rows": [_row(r, i, v.lang) for i, r in enumerate(ranking)],
                          "rule": "ranked by take-home: price less truck, fees, weighing loss, the wait for payment and spoilage",
                          "freight_note": FREIGHT_NOTE}
        chosen = next((r for r in ranking if v.chosen and r["bid_id"] == v.chosen.get("bid_id")), None)
        top = chosen or (ranking[0] if ranking else None)
        if top:
            codes = []
            if ranking and top["bid_id"] == ranking[0]["bid_id"]:
                codes.append("rank_1_take_home")
            elif chosen:
                codes.append("farmer_chose_another_offer")
            codes.append(f"pays_in_days:{top['payment_delay_days']}")
            if top.get("pickup_by_buyer"):
                codes.append("buyer_sends_own_truck")
            if top.get("is_match"):
                codes.append("lender_beat_best_open_offer")
            st = top.get("buyer_standing")
            if st:
                codes.append(f"paid_on_time_before:{st.get('paid_on_time', 0)}")
            key = "seller_why_match" if top.get("is_match") else "seller_why_best"
            fill = {"buyer": top["buyer_name"], "in_hand": MSG.rs(top["in_hand_paise"] / 100)}
            out["why_this_buyer"] = {"chosen": bool(chosen), "buyer": top["buyer_name"], "reason_codes": codes,
                                     "sentence": MSG.names(L.messages[key].format(**fill), v.lang),
                                     "sentence_en": en[key].format(**fill),
                                     **({} if chosen else {"note": L.messages["seller_why_none"],
                                                            "note_en": en["seller_why_none"]})}
        else:
            out["why_this_buyer"] = None
        gap = next((e.data for e in reversed(after) if e.type == "quote_gap_logged"), None)
        out["own_trader_quote"] = ({"trader_quote_per_qtl": gap["trader_quote_per_qtl"],
                                    "best_offer_per_qtl": gap["best_bid_per_qtl"], "gap_take_home_per_qtl": gap["gap_per_qtl"],
                                    "offers_beat_it": gap["gap_per_qtl"] > 0, "bids_simulated": True} if gap else None)
        ask = next((e for e in after if e.type == "bargain_asked"), None)
        if ask:
            reps = [e.data for e in after if e.type == "bargain_reply"]
            out["bargaining"] = {"floor_from": ask.data["floor_from"], "floor_per_qtl": ask.data["floor_per_qtl"],
                                 "asks": [{"buyer": a["buyer_name"], "buyer_local": MSG.names(a["buyer_name"], v.lang), "from_per_qtl": a["from_price_per_qtl"],
                                           "asked_per_qtl": a["ask_price_per_qtl"],
                                           "message_mode": (a.get("message") or {}).get("mode")} for a in ask.data["asks"]],
                                 "answers": [{"buyer_id": r["buyer_id"], "answer": r["answer"], "raised": r["raised"],
                                              "now_per_qtl": r["new_price_per_qtl"]} for r in reps],
                                 "rule": "one ask to the top two, computed by code; a raise is a revised bid ranked again by code"}
        else:
            out["bargaining"] = None
        promoted = next((e.data for e in reversed(after) if e.type == "standby_promoted"), None)
        if promoted:
            out["standby"] = {"buyer": promoted["buyer_name"], "buyer_local": MSG.names(promoted["buyer_name"], v.lang), "price_per_qtl": promoted["price_per_qtl"],
                              "valid_until": promoted["valid_until"], "promoted": True, "needs_farmer_yes": True}
        elif chosen:
            nxt = next((r for r in ranking if r["bid_id"] != chosen["bid_id"]), None)
            until = (v.bid_round_closes_at + timedelta(hours=C.BID_VALID_HOURS)).isoformat() if v.bid_round_closes_at else None
            out["standby"] = ({"buyer": nxt["buyer_name"], "buyer_local": MSG.names(nxt["buyer_name"], v.lang), "price_per_qtl": nxt["price_per_qtl"], "valid_until": until,
                               "promoted": False, "needs_farmer_yes": True} if nxt else None)
        else:
            out["standby"] = None
    body = json.dumps(out, sort_keys=True, ensure_ascii=False, default=str)
    return {"receipt_id": "FPR-" + hashlib.sha256(body.encode()).hexdigest()[:16], **out}
